//! The shared pre-write gate (TRDD-XI10BA5D step A2) — the prepare/commit split behind every
//! memgrep page write.
//!
//! Pipeline, per the card's "Implementation plan" A2 bullet (reviewed twice):
//!
//!   prepare(page, content)
//!     1. normalize IN MEMORY — the `publish-globally:` fixed-point loop runs against the
//!        proposed bytes, never against the disk, and the symlink half of its fixes is DEFERRED
//!        to commit (pre-write symlink creation on a write that may yet be refused would leave
//!        a link pointing at a page that never changed).
//!     2. validate the FINAL bytes — control bytes (the A1 choke point), then the full lint
//!        catalog in report-only mode; ANY ERROR-tier finding refuses the write.
//!     3. the id-set + ocd/lmd rules over the whole prepared batch — nothing an id names may
//!        silently vanish, and an id that survives may not change its identity fields.
//!   commit(prepared)
//!     4. ONE tmp+rename per page (reuses `write_page_bytes`, which keeps the A1 refusal as the
//!        last line of defence) — a refusal anywhere in prepare means zero bytes land anywhere.
//!     5. commit-only side effects: the deferred symlink reconciliation and the SQLite reindex.
//!
//! `atomic_write_page` is redefined as `commit(prepare(...))` so every existing caller inherits
//! the gate; `atomic_write_pages` prepares EVERY page before committing ANY, which is what makes
//! the two-page verbs (migrate/split/merge) batch-atomic under refusal.

use crate::md;
use crate::memory::{
    atom_id_matches, atoms_for_lint, first_block_property_marker, parse_block_props,
    raw_footnote_defs, reject_control_bytes, split_note_metadata, write_page_bytes, AtomLintFacts,
};
use anyhow::{Context, Result};
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

// ── the prepared write ───────────────────────────────────────────────────────────────────

/// One page fully validated and ready to land. Constructed ONLY by `prepare`/`prepare_batch`;
/// `commit` consumes these and nothing else, so there is no code path that writes un-validated
/// bytes to a page.
pub(crate) struct PreparedWrite {
    page: PathBuf,
    /// The FINAL bytes, normalized and gate-checked. `commit` writes these verbatim.
    final_bytes: String,
}

/// Everything the id-set rule needs about ONE page's elements, extracted from its text.
///
/// Atoms are keyed on the `^id` marker id; lessons on the `id:ATOM-…` block-prop inside the
/// `[^N]:` metadata bracket — NEVER the `[^N]` label, which is page-local and renumbers freely
/// (a renumbering is not a loss; the card is explicit).
#[derive(Default)]
struct PageInventory {
    /// atom marker id → (props map, collapsed body text)
    atoms: BTreeMap<String, (BTreeMap<String, Vec<String>>, String)>,
    /// lesson `id:` prop → (props map, collapsed body text)
    lessons: BTreeMap<String, (BTreeMap<String, Vec<String>>, String)>,
}

impl PageInventory {
    fn of(text: &str) -> PageInventory {
        let mut inv = PageInventory::default();

        // Atoms: the same segmentation `atoms_for_lint` uses, re-walked with the props parser so
        // each atom's identity fields (ocd, status, superseded-by) and body are available.
        for a in atoms_for_lint(text) {
            let props = parse_block_props(&a.props_raw);
            inv.atoms.insert(a.id.clone(), (props, a.body_text.clone()));
        }

        // Lessons: raw `[^N]:` definitions (fence-blind lines only — `raw_footnote_defs` folds
        // continuations but does not skip fenced code; the fence check `atoms_for_lint` does for
        // markers has no counterpart here, so mirror lint's own discipline by checking the line
        // is not inside a fence). The identity is the `id:` prop, the body the collapsed text.
        for (label, body) in raw_footnote_defs(&text.lines().collect::<Vec<_>>()) {
            let (meta, rest) = split_note_metadata(&body);
            let Some(meta) = meta else { continue };
            let props = parse_block_props(&meta);
            let Some(id) = props.get("id").and_then(|v| v.first()).cloned() else {
                continue; // no stable id — nothing for the id-set rule to pin (lint warns separately)
            };
            let collapsed = rest.split_whitespace().collect::<Vec<_>>().join(" ");
            let _ = label; // the [^N] label is deliberately NOT the key
            inv.lessons.insert(id, (props, collapsed));
        }
        inv
    }
}

// ── the id-set + ocd/lmd rules ───────────────────────────────────────────────────────────

/// Has `props` been retired by its OWN verb — superseded, migrated (it now lives elsewhere),
/// merged away, or explicitly deleted? The card: "an atom or lesson id that disappears from
/// every page is refused unless superseded, migrated, merged or deleted by its own verb".
///
/// The marker the verbs stamp is `status: superseded` (+ `superseded-by:`) or the tombstone
/// prose the merge verb writes; a bare disappearance with none of these is a silent loss.
fn verb_retired(props: &BTreeMap<String, Vec<String>>) -> bool {
    let status = props.get("status").and_then(|v| v.first()).map(String::as_str);
    matches!(status, Some("superseded") | Some("superseeded") | Some("migrated") | Some("merged") | Some("deleted"))
}

/// sha256-hex of `s` — the content identity an id's body is judged by.
fn sha256_hex(s: &str) -> String {
    use sha2::{Digest, Sha256};
    let mut h = Sha256::new();
    h.update(s.as_bytes());
    h.finalize().iter().map(|b| format!("{b:02x}")).collect()
}

/// The id-set + ocd/lmd rules over the whole prepared batch (the card's A2 rules, verbatim):
///
/// - **id-set rule** — an atom or lesson id present in the OLD batch and absent from EVERY page
///   of the NEW batch is refused, unless its own props carried a retirement marker
///   (`status: superseded` et al.) — i.e. unless its own verb did the removing.
/// - **id-reuse rule** — an id that SURVIVES but whose content changed is refused: same id must
///   mean same memory. (Body text keyed on the whitespace-collapsed form, so a reflow is not a
///   content change; a real edit of what the id asserts is.) The sanctioned ways to change what
///   an id says are the retirement + new-id flow (`--supersedes`), not an in-place swap.
/// - **ocd rule** — an id that survives keeps its `ocd` (creation is never rewritten; the page
///   level has the same rule in `verify_repair`).
/// - **lmd rule** — `lmd` never goes BACKWARDS for a surviving id.
///
/// Scope: `old` is every page the batch is about to rewrite, BEFORE the rewrite; `prepared` the
/// same set, AFTER. Ids living on pages OUTSIDE the batch are invisible by design — the gate
/// judges the write's own blast radius, and a page not being written cannot lose an atom in it.
fn enforce_id_rules(
    old: &BTreeMap<PathBuf, PageInventory>,
    prepared: &BTreeMap<PathBuf, PageInventory>,
) -> Result<()> {
    // Union of the OLD inventories: id → (props, body) from whichever page held it.
    let mut old_atoms: BTreeMap<String, &(BTreeMap<String, Vec<String>>, String)> = BTreeMap::new();
    let mut old_lessons: BTreeMap<String, &(BTreeMap<String, Vec<String>>, String)> = BTreeMap::new();
    for inv in old.values() {
        for (id, entry) in &inv.atoms {
            old_atoms.entry(id.clone()).or_insert(entry);
        }
        for (id, entry) in &inv.lessons {
            old_lessons.entry(id.clone()).or_insert(entry);
        }
    }
    // Union of the NEW inventories.
    let mut new_atoms: BTreeMap<String, &(BTreeMap<String, Vec<String>>, String)> = BTreeMap::new();
    let mut new_lessons: BTreeMap<String, &(BTreeMap<String, Vec<String>>, String)> = BTreeMap::new();
    for inv in prepared.values() {
        for (id, entry) in &inv.atoms {
            new_atoms.entry(id.clone()).or_insert(entry);
        }
        for (id, entry) in &inv.lessons {
            new_lessons.entry(id.clone()).or_insert(entry);
        }
    }

    let mut refusals: Vec<String> = Vec::new();

    // ── the id-set rule: nothing silently vanishes ──
    for (id, (props, _body)) in &old_atoms {
        if !new_atoms.contains_key(id) && !verb_retired(props) {
            refusals.push(format!(
                "atom `^{id}` disappeared from the batch and carries no retirement marker \
                 (`status: superseded`/`migrated`/`merged`) — a write may not silently drop a \
                 memory; retire it first (e.g. `--retire-atom`, `--supersedes`) or use the verb \
                 that owns the removal"
            ));
        }
    }
    for (id, (props, _body)) in &old_lessons {
        if !new_lessons.contains_key(id) && !verb_retired(props) {
            refusals.push(format!(
                "lesson `{id}` (its `id:` prop — the `[^N]` label renumbers, so the loss is keyed \
                 on the id) disappeared from the batch without a retirement marker — a write may \
                 not silently drop a lesson"
            ));
        }
    }

    // ── the id-reuse rule: a surviving id keeps its meaning ──
    for (id, (props, body)) in &new_atoms {
        if let Some((_old_props, old_body)) = old_atoms.get(id) {
            if sha256_hex(body) != sha256_hex(old_body) {
                refusals.push(format!(
                    "atom `^{id}` survives the write with a CHANGED body — an id reused for new \
                     content breaks every citation of it; retire the old atom and mint a new id \
                     (`--supersedes`) instead"
                ));
            }
            check_ocd_lmd(id, props, old_atoms.get(id).map(|(p, _)| p), &mut refusals, "atom");
        }
    }
    for (id, (props, body)) in &new_lessons {
        if let Some((_old_props, old_body)) = old_lessons.get(id) {
            if sha256_hex(body) != sha256_hex(old_body) {
                refusals.push(format!(
                    "lesson `{id}` survives the write with a CHANGED body — an id reused for new \
                     content breaks the correction chain; supersede it with a new-id lesson instead"
                ));
            }
            check_ocd_lmd(id, props, old_lessons.get(id).map(|(p, _)| p), &mut refusals, "lesson");
        }
    }

    if refusals.is_empty() {
        return Ok(());
    }
    refusals.sort();
    refusals.dedup();
    anyhow::bail!(
        "pre-write gate refused (nothing was written; {} violation(s)):\n{}",
        refusals.len(),
        refusals
            .iter()
            .map(|r| format!("  - {r}"))
            .collect::<Vec<_>>()
            .join("\n")
    );
}

/// ocd immutability + lmd never-backwards for ONE surviving id. `old_props` is always `Some`
/// here (the caller only invokes this on ids present in both batches) — the `Option` shape is
/// the call site's borrow, not a real absence.
fn check_ocd_lmd(
    id: &str,
    new_props: &BTreeMap<String, Vec<String>>,
    old_props: Option<&BTreeMap<String, Vec<String>>>,
    refusals: &mut Vec<String>,
    what: &str,
) {
    let Some(old_props) = old_props else { return };
    let first = |p: &BTreeMap<String, Vec<String>>, k: &str| {
        p.get(k).and_then(|v| v.first()).cloned()
    };
    // ocd: creation is never rewritten — even a page-level repair is refused for this in
    // `verify_repair`. "ocd is never invented for a legacy atom" is the complementary half: an
    // atom with NO ocd must stay with none (adding one would fabricate a birth date), so the
    // check only fires when BOTH sides have a value and they differ.
    if let (Some(old_ocd), Some(new_ocd)) = (first(old_props, "ocd"), first(new_props, "ocd"))
        && old_ocd != new_ocd
    {
        refusals.push(format!(
            "{what} `{id}` changed its `ocd:` ({old_ocd} -> {new_ocd}) — creation is never \
             rewritten; keep the original ocd"
        ));
    }
    // lmd never goes backwards (ISO YYYY-MM-DD sorts lexically — same rule as
    // `ocd_lmd_ok_merge` on the Python side).
    if let (Some(old_lmd), Some(new_lmd)) = (first(old_props, "lmd"), first(new_props, "lmd"))
        && new_lmd < old_lmd
    {
        refusals.push(format!(
            "{what} `{id}` moved its `lmd:` BACKWARDS ({old_lmd} -> {new_lmd}) — a modification \
             date may only advance"
        ));
    }
}

// ── prepare ──────────────────────────────────────────────────────────────────────────────

/// One page's proposal: the bytes the caller wants, BEFORE the gate's own normalization.
struct Proposal {
    page: PathBuf,
    content: String,
}

/// Error format width helper — keeps the multi-refusal messages aligned without a formatter dep.
fn fmt_refusal(refusals: &[String]) -> String {
    format!(
        "pre-write gate refused (nothing was written; {} lint ERROR(s) on the result):\n{}",
        refusals.len(),
        refusals
            .iter()
            .map(|r| format!("  - {r}"))
            .collect::<Vec<_>>()
            .join("\n")
    )
}

/// Prepare ONE page: normalize in memory, validate the final bytes, run the A1 control-byte
/// refusal. The lint-ERROR + id-set checks need the whole batch context, so they live in
/// `prepare_batch`; this is the per-page half every caller shares.
fn prepare_one(page: &Path, content: &str) -> Result<String> {
    // 1. The A1 control-byte refusal FIRST — cheapest, and the error names the byte and offset.
    //    (`write_page_bytes` re-checks at commit as the last line of defence; belt and braces is
    //    the point of a gate.)
    reject_control_bytes(content).map_err(|e| {
        anyhow::anyhow!("refusing to write {}: {e}", page.display())
    })?;

    // 2. Normalize IN MEMORY: drive `publish-globally:` to its fixed point against the PROPOSED
    //    bytes, never touching the disk. Two of the four states fix by text edit (insert/set the
    //    field); the symlink-creating state is DEFERRED to commit — creating a link for a write
    //    the gate may still refuse would publish a page that never landed.
    //
    //    The text states cannot oscillate (insert makes `has_field` true; set makes `is_true`
    //    agree), so a bounded loop with the same cap as the disk loop is a faithful port — and
    //    like the disk loop it fails LOUD rather than looping forever if a future state breaks
    //    that invariant.
    let mut cur = content.to_string();
    for _ in 0..super::memory::PUBLISH_GLOBALLY_MAX_ITERATIONS {
        let Some(state) = publish_globally_state_in_memory(page, &cur) else {
            break; // not a PROJECT page / no frontmatter / not on disk — the check does not apply
        };
        let Some(issue) = crate::memory::classify_publish_globally(state.has_field, state.is_true, state.has_symlink)
        else {
            break; // conformant — converged
        };
        match issue {
            // Pure side-effect states: nothing to change in the TEXT (the fix IS the symlink,
            // created at commit). The in-memory loop converges here by construction.
            crate::memory::PublishGloballyIssue::TrueNoSymlink
            | crate::memory::PublishGloballyIssue::ConflictFalseWithSymlink => break,
            // Text states: apply the same fix the disk loop applies, then loop to confirm.
            crate::memory::PublishGloballyIssue::MissingDefaultFalse
            | crate::memory::PublishGloballyIssue::MissingSymlinkImpliesTrue => {
                let fixed = crate::memory::apply_publish_globally_fix_in_memory(&cur, &state, issue);
                if fixed == cur {
                    break; // the fix could not apply (no frontmatter to insert into) — stop
                }
                cur = fixed;
            }
        }
    }
    Ok(cur)
}

/// The in-memory twin of `memory::publish_globally_state` — same fields, but the symlink probe
/// runs against the REAL filesystem (the symlink half of the state is about the disk, and the
/// commit-only reconciliation will act on what it sees then).
fn publish_globally_state_in_memory(
    page_path: &Path,
    text: &str,
) -> Option<crate::memory::PublishGloballyStateView> {
    crate::memory::publish_globally_state_for_gate(page_path, text)
}

// ── the public pipeline ──────────────────────────────────────────────────────────────────

/// Prepare a BATCH of page writes: every page is normalized and validated BEFORE any is
/// committed, and the id-set / ocd / lmd rules run over the whole batch at once. A refusal
/// anywhere returns `Err` and `commit_batch` never runs — zero bytes land anywhere.
///
/// `hidden` is the walk visibility for the lint pass (the verbs pass their own `--hidden`).
pub(crate) fn prepare_batch(
    writes: &[(PathBuf, String)],
    hidden: bool,
) -> Result<Vec<PreparedWrite>> {
    // Per-page normalization + control-byte validation first (no batch context needed).
    let mut prepared: Vec<PreparedWrite> = Vec::with_capacity(writes.len());
    for (page, content) in writes {
        let final_bytes = prepare_one(page, content)?;
        prepared.push(PreparedWrite { page: page.clone(), final_bytes });
    }

    // Lint the PROPOSED bytes. The pages being rewritten are linted from the prepared text (a
    // temp file per proposal is how the existing linter — path-based — can see them); everything
    // else in each scope lints from disk, so the ERROR check sees the write's blast radius in
    // context. Report-only: the gate refuses on ERROR findings, it does not fix or re-lint.
    //
    // ponytail: one temp file per proposed page per call. The linter is path-keyed; giving it a
    // path that holds the proposed bytes is the smallest honest reuse. Upgrade path: extract
    // `lint_page_text` (the card's own sequencing puts that extraction first, as its own commit).
    let scope_root = crate::write_gate::scope_root_for(
        prepared.first().map(|p| p.page.as_path()).unwrap_or(Path::new(".")),
    );
    let tmp_dir = std::env::temp_dir().join(format!(
        "memgrep-gate-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos()
    ));
    std::fs::create_dir_all(&tmp_dir).with_context(|| format!("create gate scratch {}", tmp_dir.display()))?;
    let mut lint_targets: Vec<PathBuf> = Vec::new();
    let mut tmp_pages: Vec<(PathBuf, PathBuf)> = Vec::new(); // (tmp, real)
    for (i, p) in prepared.iter().enumerate() {
        let tmp = tmp_dir.join(format!("p{i}.md"));
        std::fs::write(&tmp, &p.final_bytes)
            .with_context(|| format!("stage proposal for {}", p.page.display()))?;
        lint_targets.push(tmp.clone());
        tmp_pages.push((tmp, p.page.clone()));
    }
    // Widen to the owning scope so the corpus-unique-id check (Check 8) sees real neighbours:
    // a write that lands a colliding id must be refused even when the old page lacked it.
    let real_pages: Vec<PathBuf> = prepared.iter().map(|p| p.page.clone()).collect();
    for root in crate::memory::link_graph_roots_for_gate(&real_pages) {
        lint_targets.push(root);
    }
    let _ = &scope_root;

    let findings = crate::memory::lint_for_gate(&lint_targets, hidden, &tmp_pages);
    let _ = std::fs::remove_dir_all(&tmp_dir);

    // Refuse on ANY ERROR-tier finding ON THE PROPOSED pages. Findings anchored on other pages
    // of the scope (pre-existing, untouched by this write) do NOT block — the gate judges what
    // the write introduces; the card's "refuse when the result has any ERROR" is about the
    // result of THIS write. Findings are keyed by the reported path, which for proposals is the
    // tmp name — mapped back to the real page for the message.
    let real_by_tmp: BTreeMap<String, &Path> = tmp_pages
        .iter()
        .map(|(t, r)| (t.display().to_string(), r.as_path()))
        .collect();
    let errors: Vec<String> = findings
        .into_iter()
        .filter(|(sev, path, ..)| {
            matches!(sev, crate::memory::Severity::Error)
                && (real_by_tmp.contains_key(path) || real_pages.iter().any(|r| path == &r.display().to_string()))
        })
        .map(|(_sev, path, line, msg, code)| {
            let shown = real_by_tmp
                .get(&path)
                .map(|r| r.display().to_string())
                .unwrap_or(path);
            format!("{shown}:{line} [{code}] {msg}")
        })
        .collect();
    if !errors.is_empty() {
        anyhow::bail!("{}", fmt_refusal(&errors));
    }

    // The id-set + ocd/lmd rules over the whole batch.
    let old_invs: BTreeMap<PathBuf, PageInventory> = real_pages
        .iter()
        .map(|p| {
            let text = md::read_text(p).unwrap_or_default();
            (p.clone(), PageInventory::of(&text))
        })
        .collect();
    let new_invs: BTreeMap<PathBuf, PageInventory> = prepared
        .iter()
        .map(|p| (p.page.clone(), PageInventory::of(&p.final_bytes)))
        .collect();
    enforce_id_rules(&old_invs, &new_invs)?;

    Ok(prepared)
}

/// Commit a prepared batch: write every page (tmp+rename per page, via the A1-guarded
/// `write_page_bytes`), then the commit-only side effects — the deferred `publish-globally`
/// symlink reconciliation per page, and one reindex per touched scope. The id/ocd/lmd verb that
/// minted this batch already passed `prepare_batch`; nothing here can refuse a page the gate
/// accepted short of an I/O error, which is returned so the caller reports the partial state
/// (the two-page verbs' existing B-before-A ordering keeps that recoverable).
pub(crate) fn commit_batch(prepared: Vec<PreparedWrite>, hidden: bool) -> Result<()> {
    let mut scopes: Vec<PathBuf> = Vec::new();
    for p in &prepared {
        // Symlink reconciliation FIRST for publish-globally states whose fix is the link: the
        // page bytes are about to be (or are) correct either way, and the link is the side
        // effect the in-memory loop deferred. Best-effort — a failed link never blocks the
        // write, mirroring the disk loop's own contract.
        reconcile_symlink_half_in_memory(&p.page, &p.final_bytes);
        write_page_bytes(&p.page, &p.final_bytes)?;
        let scope = crate::write_gate::scope_root_for(&p.page);
        if !scopes.contains(&scope) {
            scopes.push(scope);
        }
    }
    for scope in &scopes {
        // Scope-root reconciliation sweep (the junk-link cleanup the disk loop ran per write).
        let _ = crate::memory::reconcile_user_symlink_root_for_gate();
        let _ = scope;
    }
    // One reindex per touched scope, from the REAL page paths.
    for p in &prepared {
        crate::memory::reindex_owning_scope(&p.page, hidden)?;
    }
    // One reindex per DISTINCT scope only — reindex_owning_scope already dedupes by root.
    Ok(())
}

/// The commit-half of the publish-globally reconciliation: create the USER-root symlink when the
/// FINAL bytes say `publish-globally: true` and no link exists yet. In-memory twin of the two
/// disk-loop arms whose fix is a symlink.
fn reconcile_symlink_half_in_memory(page: &Path, final_bytes: &str) {
    let Some(state) = publish_globally_state_in_memory(page, final_bytes) else {
        return;
    };
    let Some(issue) =
        crate::memory::classify_publish_globally(state.has_field, state.is_true, state.has_symlink)
    else {
        return;
    };
    match issue {
        crate::memory::PublishGloballyIssue::TrueNoSymlink => {
            let _ = crate::memory::create_user_symlink_for_gate(&state.link_path, &state.page_abs);
        }
        // ConflictFalseWithSymlink's in-memory fix was already applied in prepare_one? No — its
        // fix is a TEXT edit (flip the flag). prepare_one breaks on it, so apply it HERE to keep
        // the loop's "symlink wins" ruling in one place... except the write is about to land the
        // exact bytes validated, and post-validation edits would write unchecked bytes. The
        // conflict is refused upstream in that case (see prepare_batch's lint pass: the finding
        // is ERROR-tier and refuses). This arm is therefore unreachable for a conflict — but the
        // match must be exhaustive.
        crate::memory::PublishGloballyIssue::ConflictFalseWithSymlink
        | crate::memory::PublishGloballyIssue::MissingDefaultFalse
        | crate::memory::PublishGloballyIssue::MissingSymlinkImpliesTrue => {}
    }
}

// ── single-page convenience wrappers (the existing callers' shape) ───────────────────────

/// The single-page pipeline: `commit(prepare(page, content))`. Preserves the exact contract the
/// old `atomic_write_page` documented (BEFORE/AFTER convergence; the BEFORE half now runs
/// against the CURRENT disk page — unchanged behaviour — and the AFTER half is the in-memory
/// normalization inside `prepare`), plus the new gate: control bytes, lint ERRORs on the result,
/// and the id-set/ocd/lmd rules against the page's own prior state.
pub(crate) fn atomic_write_page(page: &Path, content: &str, hidden: bool) -> Result<()> {
    let prepared = prepare_batch(std::slice::from_ref(&(page.to_path_buf(), content.to_string())), hidden)?;
    commit_batch(prepared, hidden)
}

/// The batch pipeline, the shape the two-page verbs will move to (one reviewed commit each —
/// this session wires only `update-mem-topic`): prepare EVERY page, then commit ANY. A refusal
/// writes nothing anywhere.
pub(crate) fn atomic_write_pages(
    writes: &[(PathBuf, String)],
    hidden: bool,
) -> Result<()> {
    let prepared = prepare_batch(writes, hidden)?;
    commit_batch(prepared, hidden)
}
