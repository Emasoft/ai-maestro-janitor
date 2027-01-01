# XI10BA5D A2 step 4 — the four named gate tests (design doc)

**Card:** design/tasks/TRDD-20260923_224431+0200-XI10BA5D-… (A2, step 4 of the working plan
in reports/board-drain/20260927-XI10BA5D-A2-worker.md). **Deliverable:** design only — no repo
code touched. Rust snippets below are ready-to-paste `#[test]` fns for the `mod tests` in
`scripts/memgrep/src/memory.rs` (all four — tests 1–3 need no harness, test 4 needs that
module's env-var mutex; see the dependency map).

**State this doc was written against** (2026-09-28, 21:23): step 3 LANDED mid-flight —
`scripts/memgrep/src/pre_write.rs` exists with `prepare(dest, proposed)` and
`write_gated(dest, proposed)` (single-page, no id/ocd/lmd rules yet); `cmd_edit_cli` is wired
through `write_gated` (memory.rs ~5004). Step 2's classifier (`write_gate_blocks`,
`write_gate_floors`, `WRITE_GATE_GRANDFATHERED_CODES`) and step 1's `lint_page_text(path, text,
fix)` are in memory.rs. `pub(crate)` items used: `atomic_write_page` (memory.rs:2836),
`lint_page_text` (:6569), `write_gate_blocks` (:7324), `write_gate_floors` (:7329),
`WRITE_GATE_GRANDFATHERED_CODES` (:7353), `Severity` (:5709). Draft-only (scripts_dev, not in
src): `enforce_id_rules`, `verb_retired`, `prepare_batch`, `commit_batch`.

---

## 0. Dependency map — what runs TODAY vs what waits

| # | Test | Needs | Status |
|---|---|---|---|
| 1 | `gate_refuses_a_dropped_atom_id` | id-set rule over old-vs-new batch | **NOT TODAY** — step 5 (`enforce_id_rules` lands from the A2 draft; needs `prepare_batch`/`commit_batch` too, because "dropped" is a BATCH property: an id absent from one page but present on another is not a drop) |
| 2 | `gate_refuses_an_id_reused_with_new_content` | id-reuse (collapsed-body hash) rule | **NOT TODAY** — step 5; also carries the A3 open note (update-mem-atom's same-id body rewrite vs `--body-file`): the test must be written against whichever resolution the owner settles |
| 3 | `gate_refuses_an_ocd_change_on_a_surviving_id` | ocd-immutability rule | **NOT TODAY** — step 5 (pure old-vs-new compare, no batch needed, but it rides the same `enforce_id_rules` entry point) |
| 4 | `gated_write_preserves_the_user_symlink` | nothing new — `write_gated` + `atomic_write_page` + `publish_globally_state` all landed in step 3 / A1 | **TODAY** — compiles and runs against the current tree (env-var harness, `EDIT_ENV_MUTEX`) |

So: step 4 as named in the working plan splits 1+3 — test 4 can land immediately as its own
tiny reviewed commit (it exercises exactly the step-3 surface and the card's symlink-reconcile
rule), and tests 1–3 are the acceptance suite FOR step 5, written now and kept compiling with
`// TODO(step-5):` markers where they call an API that does not exist yet. Below, tests 1–3 are
designed against the A2 draft's `enforce_id_rules(&old, &prepared) -> Result<()>` signature
(scripts_dev/pre_write_rs_draft_XI10BA5D-A2.rs:124) so step 5 lands the fns unchanged; the
markers name the exact symbol each depends on.

Common fixture conventions (reuse, do not reinvent): `EDIT_ENV_MUTEX` (memory.rs:12861) for any
env-var test; `edit_test_tmpdir`/`edit_test_scope` (:12863/:12877) for scratch scope dirs;
`lint_tmpdir` (:10656); `lint_codes(path, text)` (:14026). A "conformant" page below reuses
`FLOOR_CONFORMANT_PAGE`'s shape so the gate's lint floor never fires — every refusal in these
tests must come from the id rule, not from lint, or the test's meaning is lost.

---

## 1. Dropped atom refused

**Rule (card A2 rules block):** "an atom or lesson id that disappears from every page [of the
prepared batch] is refused unless superseded, migrated, merged or deleted by its own verb;
lessons keyed on `id:`, never the `[^N]` label."

**Fixture.** One conformant page with two atoms; the proposed rewrite removes `ATOM-LOSER-0001`
but keeps `ATOM-KEEPER-0001`. Nothing retires it (no `status:` change) — a caller that edits
page text with the removed atom still in the call is exactly the accidental-loss shape the rule
exists for.

```rust
    // ── TRDD-XI10BA5D A2 step 4, named test 1: the id-set rule ────────────────────────────────
    // TODO(step-5): `enforce_id_rules` + `PageInventory` land with pre_write's batch pipeline;
    // until then this fn does not compile — land it UNCHANGED with step 5.

    /// Dropping an atom from every page of the batch without its own verb retiring it is
    /// refused: the id-set rule is the gate's anti-data-loss floor (the card: "an atom or lesson
    /// id that disappears from every page is refused unless superseded, migrated, merged or
    /// deleted by its own verb"). Both pages are IN the batch, so the id must be judged against
    /// the union of old inventories — losing it from page A while it never existed on page B is
    /// still a loss.
    #[test]
    fn gate_refuses_a_dropped_atom_id() {
        let page_old: &str = &format!(
            "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-KEEPER-0001 [keywords: kw_one kw_two kw_three, desc: \"quoted\", ocd: 2026-01-01, lmd: 2026-01-01]\n\
             keeper body[^1]\n\n\
             ^ATOM-LOSER-0001 [keywords: kw_one kw_two kw_three, desc: \"quoted\", ocd: 2026-01-01, lmd: 2026-01-01]\n\
             loser body\n\n\
             ## Notes and lessons learned\n\n\
             [^1]: [id: ATOM-TEST-L001, status: valid, keywords: lesson_kw, ocd: 2026-01-01, lmd: 2026-01-01] DO NOT drop this, BECAUSE it anchors the fixture. DO keep it.\n"
        );
        let page_new: &str = &format!(
            "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-KEEPER-0001 [keywords: kw_one kw_two kw_three, desc: \"quoted\", ocd: 2026-01-01, lmd: 2026-01-01]\n\
             keeper body[^1]\n\n\
             ## Notes and lessons learned\n\n\
             [^1]: [id: ATOM-TEST-L001, status: valid, keywords: lesson_kw, ocd: 2026-01-01, lmd: 2026-01-01] DO NOT drop this, BECAUSE it anchors the fixture. DO keep it.\n"
        );
        let dir = lint_tmpdir("idset-drop");
        let page = dir.join("memory/p.md");
        std::fs::create_dir_all(page.parent().unwrap()).unwrap();

        let mut old = std::collections::BTreeMap::new();
        old.insert(page.clone(), PageInventory::parse(&page, page_old));
        let mut prepared = std::collections::BTreeMap::new();
        prepared.insert(page.clone(), PageInventory::parse(&page, page_new));

        let err = enforce_id_rules(&old, &prepared).expect_err("a dropped atom id must refuse");
        let msg = err.to_string();
        assert!(msg.contains("ATOM-LOSER-0001"), "the refused id must be named: {msg}");
        // Nothing-written is structural here (prepare never reaches commit), so the assertion is
        // on the message naming the rule, not on disk state.
        assert!(
            msg.contains("superseded") || msg.contains("retire"),
            "the message must name the sanctioned escape (the retirement marker): {msg}"
        );
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// The NEGATIVE half of the same rule, pinned so the refusal cannot be overshot into a
    /// blanket "any removal refuses": a removal its own verb authored (status: superseded on the
    /// removed id in the OLD inventory — `--supersedes`' flow) passes. This is the carve-out the
    /// per-verb audit table below (section 3) exists to keep correct.
    #[test]
    fn gate_allows_a_dropped_atom_that_its_own_verb_retired() {
        let page_old: &str = "---\nname: p\nocd: c\nlmd: l\ndescription: \"d\"\n---\n\
             ^ATOM-GONE-0001 [keywords: kw_one kw_two kw_three, desc: \"q\", status: superseded, superseded-by: ATOM-NEW-0001, ocd: 2026-01-01, lmd: 2026-01-01]\n\
             old body\n\n## Notes and lessons learned\n";
        let page_new: &str = "---\nname: p\nocd: c\nlmd: l\ndescription: \"d\"\n---\n\
             ^ATOM-NEW-0001 [keywords: kw_one kw_two kw_three, desc: \"q\", ocd: 2026-01-01, lmd: 2026-01-01]\n\
             new body\n\n## Notes and lessons learned\n";
        let dir = lint_tmpdir("idset-retired");
        let page = dir.join("memory/p.md");
        std::fs::create_dir_all(page.parent().unwrap()).unwrap();
        let mut old = std::collections::BTreeMap::new();
        old.insert(page.clone(), PageInventory::parse(&page, page_old));
        let mut prepared = std::collections::BTreeMap::new();
        prepared.insert(page.clone(), PageInventory::parse(&page, page_new));
        enforce_id_rules(&old, &prepared)
            .expect("a retirement marker on the removed id sanctions the drop");
        let _ = std::fs::remove_dir_all(&dir);
    }
```

**Call sequence in production (what this test simulates):** `update-mem-topic` / the step-5
`prepare_batch` path receives a new-page text whose diff deletes `^ATOM-LOSER-0001`;
`enforce_id_rules` compares the old batch inventory to the prepared one and refuses BEFORE
`commit_batch` writes anything — zero bytes on disk either way.

**Assertions:** Err naming `ATOM-LOSER-0001`; the message names the retirement escape; the
retirement-marker twin passes. Expected refusal message shape follows the draft's
`enforce_id_rules` bail wording (`"refused unless superseded, migrated, merged or deleted"`) —
assert on the id substring, never on sentence wording (the message may improve; the id cannot).

---

## 2. Id reused with new content refused

**Rule:** "an id that SURVIVES but whose content changed is refused: same id must mean same
memory" (draft `enforce_id_rules`, whitespace-collapsed body compare). **Open dependency (A3
note, card 2026-09-24):** `update-mem-atom` rewrites a body under the SAME id today — the card
resolves it by "the body is replaced only through an explicit `--body-file` or `--body -`, never
implicitly from stdin". This test pins the GATE side of whichever resolution lands: either
(a) step 5 exempts a body rewrite that arrives through an explicit per-atom body channel, and
the refusal below targets raw page-text edits that swap an id's content; or (b) in-place body
rewrites are refused outright and `--supersedes` is the only sanctioned path. The test as
written asserts (a)'s refusal surface — a plain `update-mem-topic` old/new swap — which is a
refusal under BOTH readings. If the owner lands (b), add the explicit-channel exemption case to
this test rather than weakening it.

```rust
    // ── TRDD-XI10BA5D A2 step 4, named test 2: the id-reuse rule ─────────────────────────────
    // TODO(step-5): `enforce_id_rules` + `PageInventory` (as test 1). The A3 body-channel
    // resolution may add one exemption case here; the refusal below holds under either reading.

    /// The same id carrying a DIFFERENT assertion is refused: ids are recall anchors — silently
    /// swapping what `^ATOM-X` says turns every [[link]] and `memgrep recall` hit into a lie
    /// while the id (and its index row) looks untouched. Content is the whitespace-collapsed
    /// body, so a reflow is not a content change (asserted by the sibling case below).
    #[test]
    fn gate_refuses_an_id_reused_with_new_content() {
        let body_old = "the deploy fails when the lock file is stale";
        let body_new = "the deploy fails when the lock file is FRESH and must be deleted";
        let mk = |body: &str| {
            format!(
                "---\nname: p\nocd: c\nlmd: l\ndescription: \"d\"\n---\n\
                 ^ATOM-SWAP-0001 [keywords: kw_one kw_two kw_three, desc: \"q\", ocd: 2026-01-01, lmd: 2026-01-01]\n\
                 {body}\n\n## Notes and lessons learned\n"
            )
        };
        let dir = lint_tmpdir("idset-reuse");
        let page = dir.join("memory/p.md");
        std::fs::create_dir_all(page.parent().unwrap()).unwrap();
        let mut old = std::collections::BTreeMap::new();
        old.insert(page.clone(), PageInventory::parse(&page, &mk(body_old)));
        let mut prepared = std::collections::BTreeMap::new();
        prepared.insert(page.clone(), PageInventory::parse(&page, &mk(body_new)));

        let err = enforce_id_rules(&old, &prepared).expect_err("same id + new content must refuse");
        assert!(err.to_string().contains("ATOM-SWAP-0001"), "{}", err);
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// Whitespace-only reflow under the same id is NOT a content change (the rule keys on the
    /// collapsed body) — this is what distinguishes the id-reuse rule from a naive byte compare
    /// and is the case a formatter would otherwise trip.
    #[test]
    fn gate_allows_a_whitespace_reflow_under_the_same_id() {
        let page_old = "---\nname: p\nocd: c\nlmd: l\ndescription: \"d\"\n---\n\
             ^ATOM-FLOW-0001 [keywords: kw_one kw_two kw_three, desc: \"q\", ocd: 2026-01-01, lmd: 2026-01-01]\n\
             one two three four\n\n## Notes and lessons learned\n";
        let page_new = "---\nname: p\nocd: c\nlmd: l\ndescription: \"d\"\n---\n\
             ^ATOM-FLOW-0001 [keywords: kw_one kw_two kw_three, desc: \"q\", ocd: 2026-01-01, lmd: 2026-01-01]\n\
             one  two\nthree   four\n\n## Notes and lessons learned\n";
        let dir = lint_tmpdir("idset-flow");
        let page = dir.join("memory/p.md");
        std::fs::create_dir_all(page.parent().unwrap()).unwrap();
        let mut old = std::collections::BTreeMap::new();
        old.insert(page.clone(), PageInventory::parse(&page, page_old));
        let mut prepared = std::collections::BTreeMap::new();
        prepared.insert(page.clone(), PageInventory::parse(&page, page_new));
        enforce_id_rules(&old, &prepared)
            .expect("a whitespace reflow must not count as a content change");
        let _ = std::fs::remove_dir_all(&dir);
    }
```

**Call sequence:** a `memgrep update-mem-topic --page p.md --old-file old.md --new-file new.md`
whose replacement swaps the text under a surviving `^ATOM-SWAP-0001` marker. Step 5's
`enforce_id_rules` (inside `prepare_batch`, before `commit_batch`) refuses; nothing written;
the CLI exit is non-zero naming the id.

**Assertions:** Err naming `ATOM-SWAP-0001` on a real content change; Ok on a collapsed-equal
reflow. Marker: depends only on step-5 symbols (`PageInventory::parse`, `enforce_id_rules`) —
no lint/env harness needed.

---

## 3. ocd change refused

**Rule:** "an existing id keeps its `ocd` (creation is never rewritten)" and "ocd is never
invented for a legacy atom (missing ocd stays a warning and a ticket)" — the second half means
the compare is BOTH-SIDES-PRESENT only: old has ocd, new changed it → refuse; old missing ocd,
new missing → pass (warning stays lint's job); old missing, new has → the card is silent; the
draft chose never-invent-never-refuse (pass + disclose). Test pins all three.

```rust
    // ── TRDD-XI10BA5D A2 step 4, named test 3: ocd immutability ──────────────────────────────
    // TODO(step-5): `enforce_id_rules` + `PageInventory` (as tests 1–2).

    /// A surviving id whose `ocd:` changed is refused — ocd records CREATION, and rewriting it
    /// falsifies every age-based conclusion a reader can draw (the same rule the page level
    /// enforces in `verify_repair`).
    #[test]
    fn gate_refuses_an_ocd_change_on_a_surviving_id() {
        let mk = |ocd: &str| {
            format!(
                "---\nname: p\nocd: c\nlmd: l\ndescription: \"d\"\n---\n\
                 ^ATOM-TIME-0001 [keywords: kw_one kw_two kw_three, desc: \"q\", ocd: {ocd}, lmd: 2026-01-01]\n\
                 body unchanged\n\n## Notes and lessons learned\n"
            )
        };
        let dir = lint_tmpdir("ocd-change");
        let page = dir.join("memory/p.md");
        std::fs::create_dir_all(page.parent().unwrap()).unwrap();
        let mut old = std::collections::BTreeMap::new();
        old.insert(page.clone(), PageInventory::parse(&page, &mk("2026-01-01")));
        let mut prepared = std::collections::BTreeMap::new();
        prepared.insert(page.clone(), PageInventory::parse(&page, &mk("2026-06-01")));
        let err = enforce_id_rules(&old, &prepared).expect_err("an ocd change must refuse");
        assert!(err.to_string().contains("ATOM-TIME-0001"), "{}", err);
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// Legacy atoms: missing ocd on BOTH sides passes (never invented, never refused — the
    /// warning-and-ticket path owns it), and old-missing → new-present passes too (the draft's
    /// both-sides-present compare). Pin both so "never invented" cannot silently grow teeth.
    #[test]
    fn gate_passes_a_legacy_atom_whose_ocd_is_missing_and_one_where_it_appears() {
        let legacy = "---\nname: p\nocd: c\nlmd: l\ndescription: \"d\"\n---\n\
             ^ATOM-OLD-0001 [keywords: kw_one kw_two kw_three, desc: \"q\"]\n\
             body\n\n## Notes and lessons learned\n";
        let enriched = legacy.replace("[keywords: kw_one kw_two kw_three, desc: \"q\"]",
            "[keywords: kw_one kw_two kw_three, desc: \"q\", ocd: 2026-01-01]");
        let dir = lint_tmpdir("ocd-legacy");
        let page = dir.join("memory/p.md");
        std::fs::create_dir_all(page.parent().unwrap()).unwrap();
        let mut old = std::collections::BTreeMap::new();
        old.insert(page.clone(), PageInventory::parse(&page, legacy));
        let mut prepared = std::collections::BTreeMap::new();
        prepared.insert(page.clone(), PageInventory::parse(&page, &enriched));
        enforce_id_rules(&old, &prepared)
            .expect("missing→missing (and missing→present) ocd must pass");
        let _ = std::fs::remove_dir_all(&dir);
    }
```

**Call sequence:** same as test 2 — a page-text edit through a write verb; step 5's
`enforce_id_rules` compares per-id props between old and prepared inventories.

**Assertions:** Err naming `ATOM-TIME-0001` when a surviving id's ocd changed; Ok for the
legacy pair. No env harness, no disk read — pure in-memory compare.

---

## 4. USER-side symlink preserved

**The rule being tested (card A2 rules block):** "prepare resolves symlinks to the real page
(measured: tmp+rename replaces a USER-side symlink with a regular file) and locks the real
scope; symlink creation and SQLite reindex only in commit."

**Mechanism today (verified in source):** `write_page_bytes` (memory.rs:2735) writes `dest` via
`dest.with_extension("md.tmp<pid>")` then `std::fs::rename(&tmp, dest)` — a rename ONTO an
existing symlink **replaces the link with a regular file** on Unix; a write to the SYMLINK PATH
would therefore destroy the link. The reconciliation that heals/creates the link lives in
`atomic_write_page` → `reconcile_user_symlink_root` (memory.rs:6220), which (a) creates the
USER-root link via the publish-globally fixed-point loop's `TrueNoSymlink` fix and (b) sweeps
JUNK links (dangling, pointing inside the USER root, or not PROJECT-scope). A correct gated
write therefore goes to the REAL PROJECT page, and the USER-side symlink keeps resolving to it
through the whole write. The test must prove three things: (i) the link exists before and
resolves to the same real page after; (ii) a `publish-globally: true` page gains its link in
COMMIT (not prepare — prepare must refuse before creating anything if the content is bad);
(iii) the junk-sweep never removes the legitimate link.

**Harness.** `publish_globally_state` (memory.rs:6072) applies only when `scope_layer(page) ==
Some(SCOPE_PROJECT)` — the real `.claude/project/memory` substring, or the `WIKIMEM_PROJECT_SCOPE_PATH`
override (`scope_root_override` is consulted FIRST at memory.rs:5863) — and the link lives under
`MEMGREP_USER_MEM_ROOT` (the `resolve_user_mem_root` override). Both overrides are process-wide
→ hold `EDIT_ENV_MUTEX` for the whole test, same as `scope_derives_the_path_and_the_env_override_relocates_the_root`.

```rust
    // ── TRDD-XI10BA5D A2 step 4, named test 4: the USER-side symlink survives a gated write ──
    // Runs TODAY against the step-3 surface (pre_write::write_gated + atomic_write_page).
    // Env overrides are process-wide: hold EDIT_ENV_MUTEX for the whole body (same reasoning as
    // scope_derives_the_path_and_the_env_override_relocates_the_root). Land BOTH fns below in
    // memory.rs's mod tests — that module already owns the EDIT_ENV_MUTEX / edit_test_tmpdir
    // harness; pre_write.rs's tests do not and should not.

    /// A gated write through a `publish-globally: true` PROJECT page must leave the USER-side
    /// symlink pointing at the real page: prepare validates the proposed bytes (no symlink side
    /// effect there), commit's normalize loop creates/heals the link, and the junk-sweep at the
    /// end of `atomic_write_page` must NOT mistake the legitimate link for junk. Pins the card's
    /// "tmp+rename replaces a USER-side symlink with a regular file" measurement: the write
    /// lands on the REAL page, never on the link path.
    #[test]
    fn gated_write_preserves_the_user_symlink() {
        let _env = EDIT_ENV_MUTEX.lock().unwrap();
        let scope = edit_test_tmpdir("symlink-preserve");
        let memory_dir = scope.join("memory");
        std::fs::create_dir_all(&memory_dir).unwrap();
        let page = memory_dir.join("p.md");
        let user_root = edit_test_tmpdir("symlink-preserve-user");
        unsafe {
            std::env::set_var("WIKIMEM_PROJECT_SCOPE_PATH", &scope);
            std::env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        // The proposed bytes: publish-globally: true → commit's normalize loop owns creating the
        // USER-side link. Everything else matches the step-3 gate's passing surface (thin
        // description etc. are grandfathered — no floor finding on this shape).
        let proposed = "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\npublish-globally: true\n\
                        description: \"d\"\n---\nbody\n\n## Notes and lessons learned\n";
        let link = user_root.join("p.md");

        crate::pre_write::write_gated(&page, proposed).expect("proposed bytes must pass");

        unsafe {
            std::env::remove_var("WIKIMEM_PROJECT_SCOPE_PATH");
            std::env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let real_after = std::fs::read_to_string(&page).unwrap();
        assert!(real_after.contains("publish-globally: true"));
        assert!(
            link.symlink_metadata().is_some_and(|m| m.file_type().is_symlink()),
            "commit must create the USER-side symlink"
        );
        assert_eq!(
            link.canonicalize().zip(page.canonicalize()).map(|(a, b)| a == b),
            Some(true),
            "the link must resolve to the REAL page, not to a copy"
        );
        // The real page is a regular file — the tmp+rename hazard the card measured.
        assert!(
            page.symlink_metadata().is_some_and(|m| !m.file_type().is_symlink()),
            "the write must land on the real page, never replace it with/through a link"
        );
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);
    }

    /// prepare alone has NO side effects: the symlink a prior write created survives a REFUSED
    /// gated write untouched (nothing written, nothing linked, nothing swept).
    #[test]
    fn a_refused_gated_write_leaves_the_user_symlink_untouched() {
        let _env = EDIT_ENV_MUTEX.lock().unwrap();
        let scope = edit_test_tmpdir("symlink-refused");
        let memory_dir = scope.join("memory");
        std::fs::create_dir_all(&memory_dir).unwrap();
        let page = memory_dir.join("p.md");
        // Pre-existing REAL page, already symlinked (the post-first-write state): publish-globally
        // true + link present, so the gate's publish-globally pair is quiet on both sides.
        let page_text = "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\npublish-globally: true\n\
                         description: \"d\"\n---\nbody\n\n## Notes and lessons learned\n";
        std::fs::write(&page, page_text).unwrap();
        let user_root = edit_test_tmpdir("symlink-refused-user");
        unsafe {
            std::env::set_var("WIKIMEM_PROJECT_SCOPE_PATH", &scope);
            std::env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }
        let link = user_root.join("p.md");
        #[cfg(unix)]
        std::os::unix::fs::symlink(page.canonicalize().unwrap(), &link).unwrap();

        // A write that MUST refuse: the proposed bytes carry a raw control byte — the A1 floor
        // (also the gate's: control-byte-in-page blocks). Refusal fires in prepare, before commit.
        let poisoned = page_text.replace("body\n", "bo\x08dy\n");
        let err = crate::pre_write::write_gated(&page, &poisoned).unwrap_err();
        assert!(err.to_string().contains("write gate refused"), "{err}");

        // The link is still a symlink, still resolving to the page; the page is byte-identical
        // (zero side effects), and NOT a regular file (the tmp+rename hazard did not fire).
        unsafe {
            std::env::remove_var("WIKIMEM_PROJECT_SCOPE_PATH");
            std::env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        assert!(link.symlink_metadata().is_some_and(|m| m.file_type().is_symlink()),
            "a refused write must not have touched the USER-side link");
        assert_eq!(link.canonicalize().zip(page.canonicalize()).map(|(a, b)| a == b), Some(true));
        let after = std::fs::read_to_string(&page).unwrap();
        assert_eq!(after, page_text, "a refused write leaves the page byte-identical");
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);
    }
```

**Assertions:** link is a symlink after the write; it canonicalizes to the real page; the real
page is a regular file (not itself a link); in the refused variant the page is byte-identical
to before. **Caveat to carry into the commit:** on a non-Unix host the symlink half is
`#[cfg(unix)]`-gated (same as `pubglobal_make_symlink`); the CI matrix runs Linux/macOS so the
fn is fine, but mark the cfg so a future Windows runner does not silently skip nothing.

---

## 5. Per-verb retirement-marker audit (step 5 prep)

For each verb the working plan item 5 names: does its removal of an id come with a marker the
id-set rule can carve out, and what carve-out does the rule need? Verified by reading the verb
implementations (grep + scoped reads; file:line per row).

| Verb | Source | Id fate | Marker on removal? | Carve-out the id-set rule needs |
|---|---|---|---|---|
| `new-page` (alias of new-mem-topic) | main.rs:456, `cmd_new_page_cli` | ADDS ids only (scaffold + 15-phrase floor) | n/a | **RETAINS** — no carve-out; the batch's old inventory just has no page at that path. Gate sees: no old → no comparison → pass. |
| `add-atom` (new-mem-atom) | main.rs:457 | ADDS one atom | n/a | **RETAINS** — no carve-out. |
| `add-lesson` | main.rs:441, `add_lesson_impl` | ADDS one `[^N]: [id: …]` (may renumber OTHER labels — but `id:` props travel) | n/a | **RETAINS** — carve-out needed for the `[id: …]` PROP block surviving a `[^N]` LABEL renumber: the rule must key on `id:`, never `[^N]` (card verbatim). The lesson-keyed compare must match old/new by the `id:` value, not by position. |
| `update-mem-atom` | main.rs:462, `cmd_update_atom_cli` memory.rs:3928 | KEEPS the id; rewrites body/desc/keywords in place | none (id survives) | **RETAINS + CONFLICT**: same-id body rewrite trips the id-reuse rule. Needs the A3 resolution (explicit `--body-file`/`--body -` channel exempted, or in-place rewrite refused in favor of `--supersedes`). Also `--retire-atom` (A1's 4a2082a7 stamps `superseded-by:`) → **RETIRE** path. |
| `update-mem-atom --retire-atom` | memory.rs `supersede_atom_lesson_free` | Old id REMOVED from main body, moved under `## Superseded` with `status: superseded` + `superseded-by:` | **YES — marker present** (4a2082a7 stamps it whenever missing) | **RETIRE** — `verb_retired` matches `status: superseded`; note the id may still be PRESENT in the new page (under Superseded), so the rule sees retain-with-marker, not a drop. No carve-out needed beyond matching the marker. |
| `migrate-mem-atom` | memory.rs:4646 `migrate_compute` (tests :11731 "moves atom and its lesson REMOVING both from source") | Atom + lessons move; ids RETAINED on dest, label renumbered | none — but the id-set rule is BATCH-scoped: id gone from page A, present on page B | **RETAINS (cross-page)** — the rule MUST compare old∪prepared across the WHOLE batch (union of pages), not per-page, or migrate looks like a drop. This is exactly why tests 1–3 need `prepare_batch`, not per-page prepare. Lesson `id:` travels with the footnote renumber (same carve-out as add-lesson). |
| `merge-mem-topic` | mem_merge.rs:342 ("EVERY atom (+ its lessons) from A to B, then tombstone A"), :333 tombstone = name + `Merged into [[…]]`, no atoms | Source ids move to dest = **RETAINED**; source page's own frontmatter/name **RETIRES** (page-level, not id-level) | atoms: none needed (they survive on B); page: the tombstone text IS the marker but carries no id | **RETAINS (cross-page, same union requirement as migrate)** + one page-level carve-out: the tombstone loses the source page's description/atoms — the id-set rule only judges ATOM/LESSON ids, so nothing to do; but if the rule ever grows page-level ids, the tombstone needs a `status: merged` style marker. |
| `split-mem-topic` | mem_split.rs:889 ("moved atom leaves the source page", "the orphaned lesson leaves the source page too") | Atom + orphaned lessons move to the new page = **RETAINED** cross-page; ids kept verbatim | none (ids survive) | **RETAINS (cross-page)** — identical to migrate: union-of-batch compare. Lessons renumber labels; `id:` props travel (carve-out as add-lesson). Source keeps untouched atoms (:891) — a partial move must not be read as dropping the MOVED ids (they are on the dest page in the same batch). |
| `reference-mem-topic` / `reference-mem-atom` | mem_reference.rs (`cmd_reference_topic_cli`, `cmd_reference_atom_cli`) | Adds wikilinks only — touches no ids | n/a | **RETAINS** — no carve-out. (The one-sided-link refusal is step 6, not this audit.) |
| `delete-mem-atom` | mem_delete.rs:423 `cmd_delete_atom_cli` → `compute_atom_delete` (:283) removes the atom segment; `--with-lessons` removes owned lesson defs, `--keep-lessons` leaves them | **RETIRES** ids — no marker written, the id simply vanishes | **NO marker** — deliberate: deletion is the verb's explicit contract (RULE 0 trashcan for pages; for atoms the CLI's `deleted atom …` line + `--base-sha256` CAS) | **DELETED carve-out**: the id-set rule needs verb-identity, not a props marker — i.e. `enforce_id_rules` must be called with a per-batch `retired_ids: &BTreeSet<String>` the DELETE verb populates (the draft's `verb_retired` props check cannot fire because nothing carries `status: deleted`). This is the one verb the draft's design does NOT yet cover; step 5 must add the set. Same for lesson defs removed under `--with-lessons`. `--keep-lessons` needs NO carve-out (ids survive). |

**Audit conclusions for step 5:**

1. The rule's default must be: compare `old ∪ prepared` ACROSS the whole batch (migrate/split/
   merge all pass with zero carve-outs under a union compare) — a per-page compare would
   refuse three of the six removal verbs.
2. Prop-carried markers (`status: superseded|migrated|merged|deleted`) cover exactly ONE verb:
   `--retire-atom`. Every other removal either keeps the id (no compare problem) or is
   `delete-mem-atom`, which needs an explicit `retired_ids` set passed into `enforce_id_rules`.
3. Lessons are keyed on `id:` props, never `[^N]` labels — add-lesson/migrate/split renumber
   labels freely and the rule must not notice.
4. ocd/lmd: `bump_page_lmd` (used by delete at mem_delete.rs:455 and every other verb) only
   touches PAGE-level `lmd:`; atom-level lmd is stamped on change by the verbs (never
   backwards is enforced by the compare, not the writers). ocd is only ever copied from the
   old inventory — no verb rewrites it except update-mem-atom's props path, which test 3
   refuses.

---

## 6. Where each test lives and its marker

| Test | File | Marker |
|---|---|---|
| 1 drop + retire twin | `memory.rs` `mod tests` (after the step-2 floor tests, ~:14208) | `// TODO(step-5): enforce_id_rules + PageInventory` |
| 2 reuse + reflow twin | same | same |
| 3 ocd change + legacy twin | same | same |
| 4 symlink preserve (+ refused variant) | `memory.rs` `mod tests` (next to the env-var harness tests ~:11925) | **none — compiles today**; lives in memory.rs because `EDIT_ENV_MUTEX` + `edit_test_tmpdir` are private to that module's tests and the fns need both |

Check command once landed: `cargo test --manifest-path scripts/memgrep/Cargo.toml symlink`
and `cargo test --manifest-path scripts/memgrep/Cargo.toml gate_` (test 1–3 names all start
`gate_`).
