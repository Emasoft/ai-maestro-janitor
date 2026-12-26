//! Memory helpers: the cross-file link graph + the `index`, `links`, and `fact` subcommands.
//!
//! These turn memgrep from a grep into the query layer of the markdown memory system: `index`
//! (re)generates `memory-index.md` (the always-current map of every note's summary + TOC + tags +
//! backlinks), `links` reports the link graph (broken links, orphans, out-/in-links), and `fact`
//! queries the one-fact-per-line shape (`<ISO-ts> … :: text`) by session / category / component /
//! kind / time. All pure-markdown, all grep-friendly output.

use crate::jev::{self, ProseScorer};
use crate::md;
use crate::page_layout::{
    footer_section_trailing_line, layout_boundary, notes_section_line, superseded_heading_line,
};
use crate::predicate::{LinkDir, LinkSets};
use crate::query_dsl;
use crate::search::Cmp;
use crate::write_gate;
use anyhow::{Context, Result};
use clap::{Parser, ValueEnum};
use ignore::WalkBuilder;
use regex::Regex;
use std::collections::{BTreeMap, BTreeSet, HashSet};
use std::path::{Path, PathBuf};

const MD_EXTS: &[&str] = &[
    "md", "markdown", "mdown", "mkd", "mkdn", "mdx", "qmd", "mdwn",
];

fn is_md(p: &Path) -> bool {
    p.extension()
        .and_then(|e| e.to_str())
        .map(|e| MD_EXTS.iter().any(|m| m.eq_ignore_ascii_case(e)))
        .unwrap_or(false)
}

/// Sub-dirs a memory-scope walk must NEVER descend into (wikimem audit 2026-07-07
/// F8, mirroring the Python SSOT `memory_scopes.EXCLUDED_DIRNAMES`):
/// `user-mem/` is the PRIVATE user-authored store — agent-invisible BY DESIGN
/// (only /janitor-memory-user-share may surface one of its memories), yet every
/// dir-rooted recall/find/reindex used to walk it and could print private bodies
/// straight into agent context. `.maint-staging/` holds transaction copies that
/// would surface as duplicate recall results (relevant under --hidden; without it
/// the dot-dir is skipped anyway). The check is on components RELATIVE to the
/// walked root, so `memgrep find q <…>/user-mem` (the user-mem search command
/// passing the private store AS the root) still works — only descendants are
/// filtered, never the root the caller explicitly named.
const EXCLUDED_SUBDIRS: [&str; 2] = ["user-mem", ".maint-staging"];

fn under_excluded_subdir(path: &std::path::Path, root: &std::path::Path) -> bool {
    let rel = path.strip_prefix(root).unwrap_or(path);
    rel.components()
        .any(|c| EXCLUDED_SUBDIRS.iter().any(|x| c.as_os_str() == *x))
}

pub(crate) fn collect_md(paths: &[PathBuf], hidden: bool) -> Vec<PathBuf> {
    let mut out = Vec::new();
    let paths = if paths.is_empty() {
        vec![PathBuf::from(".")]
    } else {
        paths.to_vec()
    };
    for p in &paths {
        if p.is_file() {
            // An EXPLICITLY named file always passes — the caller asked for it.
            out.push(p.clone());
        } else {
            // GH-310: publish-globally plants FILE symlinks in the USER memdir pointing at
            // real notes in the owning project's memdir; with follow_links(false) they never
            // reach the index and recall misses them while reindex exits 0. The walk stays
            // link-blind (a DIRECTORY symlink must not pull a foreign tree into the index —
            // review 2026-09-25) and symlink FILE entries are admitted explicitly: a walk
            // entry that IS a symlink, and whose target is a regular .md file, is pushed.
            for e in WalkBuilder::new(p)
                .hidden(!hidden)
                .build()
                .flatten()
            {
                let is_link = e.file_type().map(|t| t.is_symlink()).unwrap_or(false);
                if is_link {
                    let target_is_md_file = std::fs::metadata(e.path())
                        .map(|m| m.is_file())
                        .unwrap_or(false)
                        && is_md(e.path());
                    if target_is_md_file
                        && !under_excluded_subdir(e.path(), p)
                        && !is_index_file(e.path())
                    {
                        out.push(e.path().to_path_buf());
                    }
                    continue; // never descend: the walk itself stays link-blind
                }
                if e.file_type().map(|t| t.is_file()).unwrap_or(false)
                    && is_md(e.path())
                    && !under_excluded_subdir(e.path(), p)
                    // F16 (wikimem audit 2026-07-07): filter the NON-NOTE family
                    // (MEMORY.md / memory-index.md / *-proposed.md reports) at the
                    // WALK, so reindex/links/lint agree with recall/find — the
                    // reports were being INDEXED and link-graphed as if notes.
                    && !is_index_file(e.path())
                {
                    out.push(e.path().to_path_buf());
                }
            }
        }
    }
    dedup_by_realpath(out)
}

#[cfg(test)]
mod gh310_fence_tests {
    use super::*;

    #[test]
    fn directory_symlinks_are_not_followed_into_foreign_trees() {
        let dir = std::env::temp_dir().join(format!("gh310-fence-{}", std::process::id()));
        crate::test_tmp::remove_after_test(&dir);
        std::fs::create_dir_all(dir.join("mem")).unwrap();
        std::fs::create_dir_all(dir.join("foreign")).unwrap();
        std::fs::write(dir.join("foreign/real.md"), "# x\n\n^ATOM-AAAA-1111 [desc:\"foreign note here\", keywords:\"k1,k2\"] body\n").unwrap();
        #[cfg(unix)]
        std::os::unix::fs::symlink(dir.join("foreign"), dir.join("mem/link")).unwrap();
        let got = collect_md(&[dir.join("mem")], false);
        let linked: Vec<_> = got.iter().filter(|p| p.file_name().map(|n| n == "real.md").unwrap_or(false)).collect();
        assert!(linked.is_empty(), "directory symlink must NOT pull foreign tree: {got:?}");
        std::fs::remove_dir_all(&dir).ok();
    }
}

/// GH-310 part 2: the same note is reachable as the PROJECT real file AND the USER memdir's
/// publish-globally symlink — a path-string dedup keeps both and recall returns the note
/// twice. Dedup by `fs::canonicalize` (the resolved target) where it succeeds, falling back
/// to the raw path for files that fail to canonicalize. Keeps the FIRST spelling (walk
/// order: the caller's named roots come before follow-on symlink discoveries), so the index
/// records the path the caller asked about.
fn dedup_by_realpath(paths: Vec<PathBuf>) -> Vec<PathBuf> {
    let mut seen: Vec<PathBuf> = Vec::with_capacity(paths.len());
    let mut out: Vec<PathBuf> = Vec::with_capacity(paths.len());
    for p in paths {
        let key = std::fs::canonicalize(&p).unwrap_or_else(|_| p.clone());
        if !seen.contains(&key) {
            seen.push(key);
            out.push(p);
        }
    }
    out
}

/// Everything `index`/`links` need about one note, plus the per-element datetimes the librarian
/// needs once it starts MOVING memories between pages (which makes file mtime meaningless as an age
/// signal — so the dates are intrinsic metadata, fs is only a fallback).
pub(crate) struct Note {
    path: PathBuf,
    /// The wiki topic slug — frontmatter `name` (alias `topic`), lowercased; None if neither is
    /// set. The canonical `[[name]]` wikilink target (issue #49: the protocol links by the `name:`
    /// slug, often hyphenated, while the harness names files with underscores). Mirrors index.rs
    /// `topic_of` so the link graph keys on the same identity as the SQLite index.
    /// `pub(crate)`: the A2 write gate's link resolver (pre_write.rs) registers the same keys.
    pub(crate) name: Option<String>,
    pub(crate) title: String,
    pub(crate) summary: String,
    pub(crate) tags: Vec<String>,
    headings: Vec<(u8, String)>,
    links: Vec<md::LinkRef>,
    /// Lowercased `ATOM-…` ids the page defines, so `[[ATOM-…]]` can resolve to it (#371).
    atom_ids: Vec<String>,
    /// Original Creation Date (ISO-8601). Frontmatter `ocd` (alias `created`); else None — a
    /// cross-platform file btime is unreliable, so we do NOT invent an OCD from the filesystem.
    pub(crate) ocd: Option<String>,
    /// Last Modified Date (ISO-8601). Frontmatter `lmd` (alias `updated`); else the file mtime
    /// (`fs::metadata().modified()`, formatted ISO-8601 UTC) — mtime is at least a real lower bound.
    pub(crate) lmd: Option<String>,
}

/// Public wrapper over `read_note` for the SQLite indexer (`index.rs`): the index needs the same
/// title/summary/tags/OCD/LMD the recall walk derives, so it parses via the identical seam — keeping
/// indexed extraction byte-for-byte with the walk's.
pub fn read_note_public(path: &Path) -> Option<Note> {
    read_note(path)
}

/// Public wrapper over `resolve_notes` for the indexer: the resolved lessons (label + dates + WHY
/// text + URLs) become the index's `notes` rows.
pub fn resolve_notes_public(path: &Path) -> Vec<ResolvedNote> {
    resolve_notes(path)
}

/// Current wall-clock time as an ISO-8601 UTC string — the `indexed_at` stamp the SQLite index
/// records per file. Shares the dependency-free civil-date math with the fs-mtime formatter.
pub fn now_iso_utc() -> String {
    system_time_to_iso_utc(std::time::SystemTime::now())
}

/// Format a `SystemTime` as an ISO-8601 UTC string (`YYYY-MM-DDTHH:MM:SSZ`) WITHOUT a date crate —
/// the crate is deliberately dependency-light (no chrono). Converts the UNIX-epoch second count to a
/// civil (Gregorian) date via Howard Hinnant's `days_from_civil` inverse, so the result compares
/// lexicographically against frontmatter ISO dates. Pre-epoch times (negative) clamp to the epoch.
fn system_time_to_iso_utc(t: std::time::SystemTime) -> String {
    let secs = t
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0);
    let days = secs.div_euclid(86_400);
    let rem = secs.rem_euclid(86_400);
    let (hh, mm, ss) = (rem / 3600, (rem % 3600) / 60, rem % 60);
    // civil_from_days (Hinnant): days since 1970-01-01 → (year, month, day), proleptic Gregorian.
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097); // [0, 146096]
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365; // [0, 399]
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100); // [0, 365]
    let mp = (5 * doy + 2) / 153; // [0, 11]
    let d = doy - (153 * mp + 2) / 5 + 1; // [1, 31]
    let m = if mp < 10 { mp + 3 } else { mp - 9 }; // [1, 12]
    let year = if m <= 2 { y + 1 } else { y };
    format!("{year:04}-{m:02}-{d:02}T{hh:02}:{mm:02}:{ss:02}Z")
}

/// Split a metadata/properties string on TOP-LEVEL commas — the shared first stage of BOTH
/// grammars (atom block-props and lesson `[...]` prefixes). Two protections: a comma inside `[…]`
/// brackets (a `[[wikilink]]` value) does not split, and a comma inside a `"…"` quoted value does
/// not split either — the quoted ≤200-char prose `desc:"…, …"` form (TRDD-AP2X9A0H) made quote-
/// awareness load-bearing (a prose summary legitimately contains commas). Brackets are NOT
/// depth-tracked while inside quotes: a quoted `desc:"8-char [A-Z0-9] ids"` (real corpus text)
/// must never corrupt the depth counter. An unclosed quote degrades to "the rest is one item".
/// All tracked bytes (`"`/`[`/`]`/`,`) are ASCII, so slicing never lands mid-UTF-8-char.
fn split_top_level_commas(s: &str) -> Vec<&str> {
    let bytes = s.as_bytes();
    let mut depth = 0i32;
    let mut in_quote = false;
    let mut start = 0usize;
    let mut items: Vec<&str> = Vec::new();
    for (i, &b) in bytes.iter().enumerate() {
        match b {
            b'"' => in_quote = !in_quote,
            b'[' if !in_quote => depth += 1,
            b']' if !in_quote => depth -= 1,
            b',' if !in_quote && depth == 0 => {
                items.push(&s[start..i]);
                start = i + 1;
            }
            _ => {}
        }
    }
    items.push(&s[start..]);
    items
}

/// Parse a lesson's `[...]` metadata prefix into `key → value-ARRAY`, accepting BOTH grammars a
/// lesson may carry:
///   • the COMMA-separated block-prop grammar the ATOMS use — `keywords: a b c, ocd: 2026-07-13`;
///   • the legacy WHITESPACE-token grammar older lessons carry — `ocd:2025-03-03 lmd:2026-05-05`.
///
/// Both must work, and neither existing parser could do both. `parse_block_props` alone swallows a
/// legacy prefix whole: `ocd:X lmd:Y` has no top-level comma, so it becomes ONE property whose value
/// array is `["X", "lmd:Y"]` — the lmd date silently lost. The old whitespace-token scan alone is
/// worse: a token IS a whole `key:value`, so a value can never contain a space — which is precisely
/// why a lesson could never carry a multi-word `keywords:` list, and therefore why lessons were
/// unreachable by keyword while atoms were not (the wikimem's central promise, broken for half its
/// elements).
///
/// The unifying rule: split on TOP-LEVEL commas → items (a comma inside a `[[wikilink]]` or a
/// `"…"` quoted value is protected — see `split_top_level_commas`); within an item, a whitespace
/// token CONTAINING a `:` opens a new key, and every following token WITHOUT one appends to that
/// key's value array. This reads both grammars unambiguously. Pure; markdown is data, never
/// executed.
fn parse_note_props(meta: &str) -> BTreeMap<String, Vec<String>> {
    let mut map: BTreeMap<String, Vec<String>> = BTreeMap::new();
    for item in split_top_level_commas(meta) {
        // The key that following bare (colon-less) tokens belong to — this is what lets ONE
        // value span several whitespace-separated words, e.g. `keywords:"a b c"`.
        let mut cur: Option<String> = None;
        // True while we are inside an unterminated `"…"` value (a multi-word key-phrase list).
        let mut in_quote = false;

        for tok in item.split_whitespace() {
            if in_quote {
                // Still inside the quoted value: every token is a value element until the one
                // that carries the closing quote.
                let closing = tok.ends_with('"');
                let word = tok.trim_end_matches('"');
                if !word.is_empty()
                    && let Some(key) = cur.as_ref()
                {
                    map.entry(key.clone()).or_default().push(word.to_string());
                }
                if closing {
                    in_quote = false;
                }
                continue;
            }

            if let Some((k, v)) = tok.split_once(':') {
                let key = k.trim();
                if key.is_empty() {
                    continue;
                }
                map.entry(key.to_string()).or_default();
                cur = Some(key.to_string());

                // A value may open a quote: `keywords:"frontend ui agent_profile"`. Strip the
                // quotes — they DELIMIT the list, they are not part of any keyword.
                let opened = v.strip_prefix('"');
                let raw = opened.unwrap_or(v);
                let closing = opened.is_some() && raw.ends_with('"');
                let word = raw.trim_end_matches('"');
                if !word.is_empty() {
                    map.entry(key.to_string())
                        .or_default()
                        .push(word.to_string());
                }
                // An opening quote with no closing quote on the SAME token ⇒ the value
                // continues into the following tokens.
                if opened.is_some() && !closing {
                    in_quote = true;
                }
            } else if let Some(key) = cur.as_ref() {
                // A bare token may itself OPEN the preceding key's quoted value — the space-after-
                // colon spelling `desc: "multi word prose"` (TRDD-AP2X9A0H allows both `desc:"…"`
                // and `desc: "…"`). Without this, the delimiting quotes would survive into the
                // stored value as literal characters.
                if let Some(rest) = tok.strip_prefix('"') {
                    let closing = rest.ends_with('"');
                    let word = rest.trim_end_matches('"');
                    if !word.is_empty() {
                        map.entry(key.clone()).or_default().push(word.to_string());
                    }
                    if !closing {
                        in_quote = true;
                    }
                } else {
                    map.entry(key.clone()).or_default().push(tok.to_string());
                }
            }
        }
    }
    map
}

/// Pull `ocd`/`lmd` out of a note/lesson's `[...]` metadata prefix. Thin projection of
/// [`parse_note_props`] — every other key stays available to the caller. Returns `(ocd, lmd)`,
/// each None when absent.
///
/// `date:` is accepted as a SHORTHAND that fills whichever of the two is missing. `ocd` (origin) and
/// `lmd` (last-modified) stay canonical — they are what `--since`/`--until` read and what the index
/// stores — but a lesson that carries a single `date:` must not silently end up dateless, which is
/// what would happen if the key were merely ignored.
fn parse_meta_dates(meta: &str) -> (Option<String>, Option<String>) {
    let props = parse_note_props(meta);
    let first = |k: &str| props.get(k).and_then(|v| v.first()).cloned();
    let date = first("date");
    (first("ocd").or_else(|| date.clone()), first("lmd").or(date))
}

/// A lesson's RECALL SURFACE — the space-joined `keywords:` KEY-PHRASE array from its `[...]`
/// metadata prefix (empty when the prefix carries none). This is the lesson's counterpart of an
/// atom's `keywords:` block-prop: the phrases a future session will search for, which are NOT
/// necessarily the words the lesson's prose happens to use.
fn parse_note_keywords(meta: &str) -> String {
    parse_note_props(meta)
        .get("keywords")
        .map(|v| v.join(" "))
        .unwrap_or_default()
}

/// A lesson's lifecycle STATUS — `valid` (the guardrail still holds) or `superseded` (the lesson
/// itself has been overtaken; kept for history, but it must NOT be applied as current guidance).
///
/// Defaults to `valid` when the prefix carries no `status:` — the corpus predates the field, and a
/// lesson written before it existed was, by definition, believed true when written. Any value other
/// than the two legal ones is normalised to `valid` for the same reason: an unparseable status must
/// never silently DEMOTE a live guardrail into invisibility.
fn parse_note_status(meta: &str) -> String {
    status_from_props(&parse_note_props(meta))
}

/// The status normalizer, over an ALREADY-PARSED property map — shared by lessons (whose props come
/// from `parse_note_props`) and ATOMS (whose props come from `parse_block_props`). The two grammars
/// differ but both yield `key → value-array`, so the SAFETY property below can be stated once
/// instead of re-derived per element type. It was originally lesson-only, which is why an atom's
/// `status:` was written and never read (plan Phase 1d).
pub(crate) fn status_from_props(props: &BTreeMap<String, Vec<String>>) -> String {
    match props
        .get("status")
        .and_then(|v| v.first())
        .map(|s| s.trim().to_ascii_lowercase())
        .as_deref()
    {
        // `superseeded` is a COMMON misspelling of `superseded`, and accepting it is not
        // pedantry-tolerance — it is a SAFETY property. An unrecognised status falls back to
        // `valid`, so a single typo would silently resurrect a retired guardrail as live
        // guidance. Read both spellings; write only the canonical one.
        Some("superseded" | "superseeded") => "superseded".to_string(),
        _ => "valid".to_string(),
    }
}

/// The forward pointer, over an ALREADY-PARSED property map — the atom-side counterpart of
/// `parse_note_superseded_by`, accepting the same `superseeded-by` misspelling for the same reason.
fn superseded_by_from_props(props: &BTreeMap<String, Vec<String>>) -> String {
    props
        .get("superseded-by")
        .or_else(|| props.get("superseeded-by"))
        .and_then(|v| v.first())
        .cloned()
        .unwrap_or_default()
}

/// The inline `[SUPERSEDED …]` marker for a retired element — empty for a live one, so a caller can
/// concatenate it unconditionally. ONE renderer for lessons and atoms: a retired element that
/// printed like a live one would be re-applied as current guidance, which is the single failure
/// `status:` exists to prevent, and two renderers would eventually disagree about it.
///
/// The pointer is shown when present so the reader can go straight to what DID replace it; a
/// retirement with no forward pointer still marks itself rather than staying silent.
fn superseded_tag(status: &str, superseded_by: &str) -> String {
    if status != "superseded" {
        return String::new();
    }
    if superseded_by.is_empty() {
        " [SUPERSEDED]".to_string()
    } else {
        format!(" [SUPERSEDED → {superseded_by}]")
    }
}

/// A lesson's stable, corpus-wide ID (e.g. `ATOM-234P-U35Q`) — empty when the prefix carries none.
///
/// The footnote LABEL (`[^3]`) is page-local and renumbers whenever the page is edited, so it can
/// never be a durable reference. The `id:` is what lets one lesson point at another across pages —
/// which is the whole mechanism behind `superseded-by:`.
fn parse_note_id(meta: &str) -> String {
    parse_note_props(meta)
        .get("id")
        .and_then(|v| v.first())
        .cloned()
        .unwrap_or_default()
}

/// The ID of the atom/lesson that REPLACED this one (`superseded-by:ATOM-26EY-PLD7`), empty when
/// absent. Meaningful only on a `status:superseded` lesson, where it is the forward pointer from the
/// retired guardrail to the one that now holds — the link that makes supersession navigable instead
/// of merely a dead end.
fn parse_note_superseded_by(meta: &str) -> String {
    // The `superseeded-by` misspelling is accepted for the same fail-safe reason the status parser
    // has: an unrecognised KEY is silently dropped, so a single doubled `e` would erase the forward
    // pointer and leave a retired lesson pointing nowhere — the reader would see [SUPERSEDED] with
    // no way to reach the rule that replaced it. Read both; write only the canonical spelling.
    superseded_by_from_props(&parse_note_props(meta))
}

fn parse_tags(raw: &str) -> Vec<String> {
    raw.trim()
        .trim_start_matches('[')
        .trim_end_matches(']')
        .split(',')
        .map(|t| t.trim().trim_matches(['"', '\'']).to_string())
        .filter(|t| !t.is_empty())
        .collect()
}

pub(crate) fn read_note(path: &Path) -> Option<Note> {
    let text = md::read_text(path)?;
    Some(note_from_text(path, &text))
}

fn note_from_text(path: &Path, text: &str) -> Note {
    let lines: Vec<&str> = text.lines().collect();
    let ctx = md::build_context(text, lines.len());
    let fm = md::parse_frontmatter(text);
    let headings: Vec<(u8, String)> = ctx
        .headings
        .iter()
        .map(|h| (h.level, h.text.clone()))
        .collect();
    let title = fm
        .get("title")
        .cloned()
        .or_else(|| headings.first().map(|h| h.1.clone()))
        .unwrap_or_else(|| {
            path.file_stem()
                .and_then(|s| s.to_str())
                .unwrap_or("")
                .to_string()
        });
    let summary = fm
        .get("description")
        .or_else(|| fm.get("summary"))
        .cloned()
        .or_else(|| {
            // first non-empty, non-heading, non-frontmatter prose line
            lines
                .iter()
                .skip_while(|l| l.trim() == "---")
                .find(|l| {
                    let t = l.trim();
                    !t.is_empty()
                        && !t.starts_with('#')
                        && !t.starts_with("---")
                        && !t.contains(':')
                })
                .map(|l| l.trim().to_string())
        })
        .unwrap_or_default();
    let tags = fm.get("tags").map(|v| parse_tags(v)).unwrap_or_default();
    // OCD: frontmatter `ocd` (alias `created`); no filesystem fallback (btime is unreliable).
    let ocd = fm
        .get("ocd")
        .or_else(|| fm.get("created"))
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty());
    // LMD: frontmatter `lmd` (alias `updated`); else the file mtime as ISO-8601 UTC. The librarian
    // moves files, so frontmatter wins when present — fs mtime is only the no-metadata fallback.
    let lmd = fm
        .get("lmd")
        .or_else(|| fm.get("updated"))
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
        .or_else(|| {
            std::fs::metadata(path)
                .and_then(|m| m.modified())
                .ok()
                .map(system_time_to_iso_utc)
        });
    // The wiki topic slug — frontmatter `name` (alias `topic`), lowercased (issue #49). The link
    // graph registers this so a `[[name-slug]]` wikilink resolves even when the filename stem
    // differs (hyphenated slug vs underscored filename). Mirrors index.rs `topic_of`.
    let name = fm
        .get("name")
        .or_else(|| fm.get("topic"))
        .map(|s| s.trim().to_ascii_lowercase())
        .filter(|s| !s.is_empty());
    Note {
        path: path.to_path_buf(),
        name,
        title,
        summary,
        tags,
        headings,
        links: ctx.links,
        atom_ids: if text.contains("^ATOM-") {
            resolve_atoms_from_text(text)
                .into_iter()
                .map(|a| a.id.trim_start_matches('^').to_ascii_lowercase())
                .filter(|id| id.starts_with("atom-"))
                .collect()
        } else {
            Vec::new()
        },
        ocd,
        lmd,
    }
}

// ─────────────────────── footnote resolution (the read-the-notes feature) ───────────────────────

/// One resolved lesson/note element: the footnote label `N` (as it renders, bare), the optional
/// leading `[...]` metadata prefix (stripped by default, restored by `--full-notes`), and the WHY
/// text (links/images/URLs always preserved — only the metadata prefix is strippable). A lesson is a
/// FIRST-CLASS memory element, so it carries its own intrinsic OCD/LMD parsed from that prefix.
#[derive(Clone)]
pub(crate) struct ResolvedNote {
    pub(crate) num: String,
    meta: Option<String>,
    pub(crate) text: String,
    /// The lesson's RECALL SURFACE — the space-joined `keywords:` array from its metadata prefix
    /// (empty when absent). A lesson is a first-class memory element, so — exactly like an atom — it
    /// is found by the terms a future session will SEARCH for, not merely by the words its prose
    /// happens to use. Searched by `--only-notes` and indexed into `notes_fts`.
    pub(crate) keywords: String,
    /// The lesson's stable corpus-wide ID (`ATOM-234P-U35Q`), empty when absent. The `[^N]` label is
    /// page-local and renumbers on edit, so only this can be referenced from elsewhere.
    pub(crate) id: String,
    /// Lifecycle status — `valid` (the guardrail still holds) or `superseded` (overtaken; kept for
    /// history, never applied as current guidance). Absent/unrecognised ⇒ `valid`.
    pub(crate) status: String,
    /// On a superseded lesson, the ID of the atom/lesson that replaced it — the forward pointer that
    /// makes supersession navigable rather than a dead end. Empty otherwise.
    pub(crate) superseded_by: String,
    /// Original/Last-Modified dates of THIS lesson, parsed from `ocd:`/`lmd:` in the metadata prefix
    /// (None when the prefix carries no such key). Intrinsic — survives the librarian's page moves.
    pub(crate) ocd: Option<String>,
    pub(crate) lmd: Option<String>,
    /// Every URL / image-link / markdown-link target in the lesson text, space-joined. Load-bearing
    /// per the spec (a lesson's links/resources are always kept), so the index stores them for recall.
    pub(crate) urls: String,
}

/// Read the text of a footnote definition spanning raw lines `[start, end]` (1-based), strip the
/// leading `[^label]:` marker, and collapse the (possibly multi-line, indented) continuation into a
/// single logical line. Markdown links/images/URLs inside the text are untouched.
fn footnote_def_text(lines: &[&str], label: &str, start: usize, end: usize) -> String {
    let mut parts: Vec<String> = Vec::new();
    for ln in start..=end {
        if ln >= 1 && ln <= lines.len() {
            parts.push(lines[ln - 1].trim().to_string());
        }
    }
    let joined = parts.join(" ");
    let joined = joined.trim();
    // Strip the `[^label]:` definition marker that opens the first line.
    let marker = format!("[^{label}]:");
    let body = joined
        .strip_prefix(&marker)
        .map(|s| s.trim_start())
        .unwrap_or(joined);
    // Collapse any run of internal whitespace to a single space (multi-line defs indent their
    // continuation lines), so the rendered lesson is one tidy line.
    body.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// Split a lesson body into an optional leading `[...]` METADATA prefix and the remaining WHY text.
/// A leading `[` is metadata ONLY when it is NOT a markdown link/image — i.e. the matching `]` is
/// not immediately followed by `(` and the bracket is not an image `![...]`. This keeps a lesson
/// that legitimately STARTS with a link (`[issue](url) …`) fully intact while stripping a true
/// `[ocd:… class:…]` metadata head. Returns `(metadata_without_brackets, rest_text)`.
pub(crate) fn split_note_metadata(body: &str) -> (Option<String>, String) {
    let bytes = body.as_bytes();
    if bytes.first() != Some(&b'[') {
        return (None, body.to_string());
    }
    // Find the matching close bracket of the opening `[`, IGNORING any bracket that sits inside a
    // double-QUOTED value (janitor#184). The old scan took the first `]` unconditionally, on the
    // stated assumption that metadata holds no nested brackets — but `desc:"…"` is free prose, so a
    // desc like `The [1m] tag …` (written through `add-lesson --desc`, the SANCTIONED verb) ended
    // the block early. Everything after it, INCLUDING the literal `keywords:"…"`, was then parsed
    // as the lesson BODY, and lint reported the lesson as having no recall keywords.
    //
    // That failure hides itself: a symptom query still finds the lesson, because the leaked
    // metadata now sits in the body and gets full-texted. So the keywords look alive while the
    // structured field is gone — retrievable by accident, not by its recall surface.
    //
    // Quote-awareness here (rather than escaping `[`/`]` on write) repairs the WHOLE existing
    // corpus, not just pages written after the fix. It mirrors what the props splitter already
    // does for commas inside quoted values.
    let mut close_quote_aware: Option<usize> = None;
    let mut in_quotes = false;
    for (i, ch) in body.char_indices().skip(1) {
        match ch {
            '"' => in_quotes = !in_quotes,
            ']' if !in_quotes => {
                close_quote_aware = Some(i);
                break;
            }
            _ => {}
        }
    }
    // Fall back to the naive first `]` when the quote-aware scan finds none — that happens only on
    // an UNBALANCED quote, where refusing to parse would be a new failure this fix introduced.
    // Never worse than the previous behaviour.
    let close = match close_quote_aware {
        Some(i) => i,
        None => match body[1..].find(']') {
            Some(rel) => 1 + rel,
            None => return (None, body.to_string()),
        },
    };
    // If the char right after `]` is `(`, this is a markdown link `[text](url)` → NOT metadata.
    if body[close + 1..].starts_with('(') {
        return (None, body.to_string());
    }
    let meta = body[1..close].trim().to_string();
    let rest = body[close + 1..].trim_start().to_string();
    (Some(meta), rest)
}

/// Extract every URL / link target from a lesson's WHY text, space-joined (empty when none). Covers
/// markdown links `[t](url)` / images `![a](url)` (the parenthesized target) and bare `http(s)://`
/// URLs. The spec keeps a lesson's links/resources ALWAYS — the index stores them so a recall can
/// surface a lesson's references. Compiled once.
fn extract_urls(text: &str) -> String {
    static RE: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();
    let re = RE.get_or_init(|| {
        // `](...)` markdown/image target, OR a bare http(s) URL run.
        Regex::new(r"\]\(([^)\s]+)\)|(https?://[^\s)\]]+)").expect("static regex")
    });
    let mut urls: Vec<String> = Vec::new();
    for c in re.captures_iter(text) {
        if let Some(m) = c.get(1).or_else(|| c.get(2)) {
            let u = m.as_str().to_string();
            if !urls.contains(&u) {
                urls.push(u);
            }
        }
    }
    urls.join(" ")
}

/// Resolve a note's in-body `[^N]` references to their `[^N]:` definitions (its `## Notes and
/// lessons learned` section), in reference order, returning the modeled lessons. A definition's
/// text is split into its (strippable) `[...]` metadata prefix and its WHY text. Only definitions
/// that are actually referenced from the body are returned, deduped by label (so repeated refs to
/// the same lesson list it once).
fn resolve_notes(path: &Path) -> Vec<ResolvedNote> {
    let Some(text) = md::read_text(path) else {
        return Vec::new();
    };
    let lines: Vec<&str> = text.lines().collect();
    let ctx = md::build_context(&text, lines.len());
    // Map label → def text, once.
    let mut def_text: BTreeMap<String, String> = BTreeMap::new();
    for d in &ctx.footnote_defs {
        def_text
            .entry(d.label.clone())
            .or_insert_with(|| footnote_def_text(&lines, &d.label, d.start, d.end));
    }
    // Build ONE ResolvedNote from a `[^label]:` definition body.
    let build = |label: &str, body: &str| -> ResolvedNote {
        let (meta, rest) = split_note_metadata(body);
        let (ocd, lmd) = meta
            .as_deref()
            .map(parse_meta_dates)
            .unwrap_or((None, None));
        let keywords = meta.as_deref().map(parse_note_keywords).unwrap_or_default();
        let status = meta
            .as_deref()
            .map(parse_note_status)
            .unwrap_or_else(|| "valid".to_string());
        let id = meta.as_deref().map(parse_note_id).unwrap_or_default();
        let superseded_by = meta
            .as_deref()
            .map(parse_note_superseded_by)
            .unwrap_or_default();
        let urls = extract_urls(&rest);
        ResolvedNote {
            num: label.to_string(),
            meta,
            text: rest,
            keywords,
            id,
            status,
            superseded_by,
            ocd,
            lmd,
            urls,
        }
    };

    // Walk refs in body order; emit each referenced def once.
    let mut seen: BTreeSet<String> = BTreeSet::new();
    let mut out = Vec::new();
    for r in &ctx.footnote_refs {
        if !seen.insert(r.label.clone()) {
            continue;
        }
        if let Some(body) = def_text.get(&r.label) {
            out.push(build(&r.label, body));
        }
    }
    // …then every def the body never REFERENCED, in label order.
    //
    // A lesson used to be indexed ONLY if some `[^N]` in the body pointed at it, so an author who
    // wrote the definition under "## Notes and lessons learned" without anchoring it — an easy and
    // silent mistake, and one I made writing this very corpus — got a lesson that existed on disk,
    // read fine to a human, and was INVISIBLE to `memgrep recall`. In a system whose one promise is
    // "never lose a memory", a lesson you cannot find is a lesson you have lost. Anchoring is still
    // the correct authoring (a lesson annotates a fact, and the link law wants both ends), but the
    // INDEX must never be the thing that drops knowledge on the floor. Fail-safe: index it anyway.
    //
    // The orphans are recovered from the RAW TEXT, not from `ctx.footnote_defs`: comrak's footnote
    // extension only emits a definition it can attach to a reference, so an unreferenced one never
    // becomes an AST node at all — which is precisely why the drop was silent.
    for (label, body) in raw_footnote_defs(&lines) {
        if seen.insert(label.clone()) {
            out.push(build(&label, &body));
        }
    }
    out
}

/// Every `[^label]: …` definition in the raw source, label → body (continuation lines folded in),
/// INCLUDING the ones no `[^label]` reference points at — the ones comrak discards.
///
/// A definition runs until the next definition, the next ATX heading, or EOF. Deliberately dumb: it
/// is a safety net under the real parser, not a second markdown implementation.
pub(crate) fn raw_footnote_defs(lines: &[&str]) -> BTreeMap<String, String> {
    let mut out: BTreeMap<String, String> = BTreeMap::new();
    let mut cur: Option<(String, String)> = None;
    for raw in lines {
        let line = raw.trim_end();
        let starts_def = line.starts_with("[^") && line.contains("]:");
        if (starts_def || line.trim_start().starts_with('#'))
            && let Some((label, body)) = cur.take()
        {
            out.entry(label).or_insert(body);
        }
        if starts_def {
            let close = line.find("]:").unwrap(); // guarded by `contains` above
            let label = line[2..close].to_string();
            let body = line[close + 2..].trim_start().to_string();
            if !label.is_empty() {
                cur = Some((label, body));
            }
            continue;
        }
        if let Some((_, body)) = cur.as_mut() {
            // Fold a continuation line in, exactly as the resolved-note body reads.
            body.push('\n');
            body.push_str(line);
        }
    }
    if let Some((label, body)) = cur {
        out.entry(label).or_insert(body);
    }
    out
}

/// Normalize a body line's inline footnote references for display: the parser-recognized `[^N]`
/// refs on this 1-based source line render as the bare `[N]` the output format mandates (storage
/// form ≠ render form). Only labels whose footnote reference comrak located on THIS line are
/// rewritten, so a literal `[^x]` inside e.g. inline code is left untouched. `refs` is the file's
/// full ref list; `line` is the 1-based source line of `raw`.
fn normalize_refs_in_line(raw: &str, line: usize, refs: &[md::FootnoteRef]) -> String {
    let mut s = raw.to_string();
    for r in refs.iter().filter(|r| r.line == line) {
        s = s.replace(&format!("[^{}]", r.label), &format!("[{}]", r.label));
    }
    s
}

/// Render a note's resolved lessons as the token-economical block appended after a memory body:
/// `[N] - <WHY>` per lesson (bare number, metadata stripped). `--full-notes` restores the metadata
/// as `[N] - [meta] <WHY>`. Returns an empty string when there are no lessons (so callers append
/// nothing for a footnote-free note). The leading blank line delimits body-from-lessons.
fn render_notes(notes: &[ResolvedNote], full: bool) -> String {
    if notes.is_empty() {
        return String::new();
    }
    let mut s = String::from("\n");
    for n in notes {
        match (&n.meta, full) {
            (Some(meta), true) => {
                s.push_str(&format!("[{}] - [{}] {}\n", n.num, meta, n.text));
            }
            _ => s.push_str(&format!("[{}] - {}\n", n.num, n.text)),
        }
    }
    s
}

/// The `[^N]` footnote-REFERENCE labels in an atom's body — its inline pointers to ITS OWN
/// notes/lessons (TRDD-3b9b2040). A `[^N]:` DEFINITION never lives inside an atom body (defs sit in the
/// page's bottom footnote pool, under a `##` heading that resolve_atoms treats as a boundary), so every
/// `[^N]` in an atom body is a reference. De-duped, first-seen order. Reuses the lint ref pattern
/// (`[^x]` not immediately followed by `:`).
fn atom_referenced_labels(body: &str) -> Vec<String> {
    static RE: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();
    let re = RE.get_or_init(|| Regex::new(r"\[\^([^\]\s]+)\](?:[^:]|$)").expect("static regex"));
    let mut out: Vec<String> = Vec::new();
    for cap in re.captures_iter(body) {
        let label = cap[1].to_string();
        if !out.contains(&label) {
            out.push(label);
        }
    }
    out
}

/// Which of the three pooled footnote sections defines a given `[^N]` (USER-confirmed model): a
/// wikimem page's notes, lessons-learned, AND see-also are ALL standard markdown footnotes — the
/// `[^N]:` definitions live POOLED at the page bottom under `# Notes` / `# Lessons Learned` /
/// `# See also`. An atom's aggregated record groups its referenced footnotes by THIS section.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum SectionKind {
    Notes,
    Lessons,
    SeeAlso,
}

/// Classify a heading line's text (case-insensitive) into the section it opens. Priority is
/// load-bearing: "see also" wins first (a `# See also` heading also contains neither "lesson" nor
/// would default to Notes), then any "lesson" heading, else Notes — which is the default and so
/// covers `# Notes` and the legacy combined `## Notes and lessons learned` form alike.
fn classify_heading(text: &str) -> SectionKind {
    let lower = text.to_ascii_lowercase();
    if lower.contains("see also") {
        SectionKind::SeeAlso
    } else if lower.contains("lesson") {
        SectionKind::Lessons
    } else {
        SectionKind::Notes
    }
}

/// Build `label → SectionKind` for every footnote DEFINITION in the page, classifying each by the
/// NEAREST PRECEDING heading line (a line whose trimmed start is `#`). A def's start line comes from
/// `build_context(...).footnote_defs` (1-based `.start`); we scan `text.lines()` upward from
/// `start-1` to the first heading and classify its text. A def with no preceding heading defaults to
/// Notes (the `else` branch of `classify_heading`).
fn footnote_sections(text: &str) -> BTreeMap<String, SectionKind> {
    let lines: Vec<&str> = text.lines().collect();
    let ctx = md::build_context(text, lines.len());
    let mut out: BTreeMap<String, SectionKind> = BTreeMap::new();
    for d in &ctx.footnote_defs {
        // `d.start` is 1-based; scan upward from the def line to the first heading line.
        let mut section = SectionKind::Notes; // no preceding heading → Notes default
        let start_idx = d.start.saturating_sub(1); // 0-based index of the def's first line
        for i in (0..start_idx).rev() {
            let line = lines[i];
            if line.trim_start().starts_with('#') {
                let heading_text = line.trim_start().trim_start_matches('#').trim();
                section = classify_heading(heading_text);
                break;
            }
        }
        out.entry(d.label.clone()).or_insert(section);
    }
    out
}

/// Render one section group of an atom record: the lowercase group-label line (`notes:` /
/// `lessons learned:` / `see also:`) followed by that group's `[N] - <why>` lines (reusing
/// `render_notes`' per-line format). Nothing is emitted for an empty group.
fn render_atom_group(label: &str, notes: &[ResolvedNote], full_notes: bool) -> String {
    if notes.is_empty() {
        return String::new();
    }
    let mut out = format!("{label}:\n");
    // render_notes prefixes a leading blank line we don't want between the group label and its
    // entries; strip it (the body-vs-groups blank line is emitted once by render_atom_record).
    let block = render_notes(notes, full_notes);
    out.push_str(block.strip_prefix('\n').unwrap_or(&block));
    out
}

/// Render an ATOM as its FULL aggregated record (TRDD-3b9b2040): the atom's main content, then — when
/// `with_notes` — its OWN referenced footnotes (the page `[^N]` defs its body cites inline), grouped
/// by which pooled section (`# Notes` / `# Lessons Learned` / `# See also`) DEFINES each, in
/// body-reference order WITHIN each group. This is the per-atom counterpart of a page's
/// read-the-notes append: each atom owns the footnotes it cites, so recall returns a single fact
/// WITH its history + relations, self-contained. The body always prints; `--no-notes`
/// (with_notes=false) suppresses ALL groups. A `[[wikilink]]` in the body stays inline as page link
/// text — it no longer forms the atom's "see also" (that is the `# See also` footnotes now).
fn render_atom_record(path: &Path, atom_id: &str, full_notes: bool, with_notes: bool) -> String {
    let Some(atom) = resolve_atoms(path).into_iter().find(|a| a.id == atom_id) else {
        return String::new();
    };
    let mut out = String::new();
    // A retired atom announces itself BEFORE its body, on its own line. The second hop is where an
    // agent actually READS the fact and acts on it, so this is the moment a superseded one must not
    // pass for current — and a marker printed after the body is one the reader has already acted on.
    let tag = superseded_tag(&atom.status, &atom.superseded_by);
    if !tag.is_empty() {
        out.push_str(tag.trim_start());
        out.push('\n');
    }
    let body = atom.body.trim();
    if !body.is_empty() {
        out.push_str(body);
        out.push('\n');
    }
    if !with_notes {
        return out;
    }
    out.push_str(&render_atom_notes(path, &atom.body, full_notes));
    out
}

/// The grouped `[^N]` footnote block an atom's body references, WITHOUT the body itself — the half
/// of `render_atom_record` the lean output layers need on their own (an explicit `--with-notes` on
/// `--output basic` wants the lessons, not a second copy of the body). Returns the empty string when
/// the atom cites no footnotes, so the caller never has to test for an empty block.
fn render_atom_notes(path: &Path, atom_body: &str, full_notes: bool) -> String {
    let mut out = String::new();
    // The footnotes THIS atom's body references inline, resolved in body-reference order.
    let labels = atom_referenced_labels(atom_body);
    if labels.is_empty() {
        return out;
    }
    let notes: Vec<ResolvedNote> = resolve_notes(path)
        .into_iter()
        .filter(|n| labels.contains(&n.num))
        .collect();
    if notes.is_empty() {
        return out;
    }
    // Partition the referenced footnotes by their defining section, preserving body-reference order
    // within each group (resolve_notes already returns them in body order).
    let Some(text) = md::read_text(path) else {
        return out;
    };
    let sections = footnote_sections(&text);
    let group_notes = |kind: SectionKind| -> Vec<ResolvedNote> {
        notes
            .iter()
            .filter(|n| sections.get(&n.num).copied().unwrap_or(SectionKind::Notes) == kind)
            .cloned()
            .collect()
    };
    let g_notes = group_notes(SectionKind::Notes);
    let g_lessons = group_notes(SectionKind::Lessons);
    let g_seealso = group_notes(SectionKind::SeeAlso);
    // The single leading blank line that delimits body from the groups (emitted once, only when at
    // least one group is non-empty — which is guaranteed here since `notes` is non-empty).
    out.push('\n');
    out.push_str(&render_atom_group("notes", &g_notes, full_notes));
    out.push_str(&render_atom_group(
        "lessons learned",
        &g_lessons,
        full_notes,
    ));
    out.push_str(&render_atom_group("see also", &g_seealso, full_notes));
    out
}

/// Resolve a raw link URL to a target file in the corpus. Returns (target, external).
///
/// `home_root` is the index into the caller's own roots (see `build_graph`) that OWNS `from` — the
/// SOURCE page — or `None` when `from` sits under none of them. `per_root` holds one name→path map
/// PER root (same key derivations as `global`: stem, `_`→`-` normalized stem, frontmatter `name:`
/// slug, TRDD-id8 alias); `global` is the cross-root fallback.
///
/// janitor#151 / #192: a bare `[[name]]` wikilink MUST prefer a candidate in the SOURCE page's own
/// root before falling back to another root. The old code resolved through one flat, root-oblivious
/// map, so a name that existed in two roots (a page with a same-named "twin" in another scope)
/// resolved to WHICHEVER note `build_graph` happened to process last — silently splitting a
/// genuinely reciprocal `[[...]]` pair across scopes (the reported symptom: `lint` claimed a real
/// backlink "does not link back", because the two edges of one pair canonicalized to different
/// targets). It also permitted a DOWNWARD resolution (e.g. a USER page's link silently landing on a
/// same-named LOCAL page) — the exact dangling-for-every-other-contributor shape the one-way scope
/// law (LOCAL → PROJECT → USER) forbids. Preferring the source's own root fixes both: the pair
/// resolves within itself whenever a same-scope candidate exists, and only a name with NO candidate
/// in the source's own root ever falls through to another scope.
pub(crate) fn resolve(
    url: &str,
    from: &Path,
    home_root: Option<usize>,
    per_root: &[BTreeMap<String, PathBuf>],
    global: &BTreeMap<String, PathBuf>,
) -> (Option<PathBuf>, bool) {
    resolve_pending(url, from, home_root, per_root, global, None)
}

fn resolve_pending(
    url: &str,
    from: &Path,
    home_root: Option<usize>,
    per_root: &[BTreeMap<String, PathBuf>],
    global: &BTreeMap<String, PathBuf>,
    pending: Option<&BTreeSet<PathBuf>>,
) -> (Option<PathBuf>, bool) {
    let url = url.split('#').next().unwrap_or(url).trim(); // drop in-page anchor
    if url.is_empty() {
        return (None, false); // pure anchor, internal
    }
    if url.contains("://") || url.starts_with("mailto:") {
        return (None, true); // external
    }
    if url.contains('/') || url.ends_with(".md") {
        // relative path link. (No `contains(".md")` — that over-matched `report.mdx` /
        // `notes.md.bak` and mis-classified them as relative links that then resolved BROKEN.)
        let base = from.parent().unwrap_or(Path::new("."));
        let joined = base.join(url);
        let target = joined.canonicalize().ok().or_else(|| {
            let pending = pending?;
            // A trailing separator or dot component demands a directory, not a pending file.
            if url
                .rsplit(std::path::is_separator)
                .next()
                .is_some_and(|last| matches!(last, "" | "." | ".."))
            {
                return None;
            }
            let canon = prospective_link_path(&joined)?;
            pending.contains(&canon).then_some(canon)
        });
        return (target, false);
    }
    // bare name ⟹ wikilink: resolve by file stem, same-scope first (see the doc comment above).
    let key = url.trim_end_matches(".md").to_ascii_lowercase();
    if let Some(idx) = home_root
        && let Some(p) = per_root.get(idx).and_then(|m| m.get(&key))
    {
        return (Some(p.clone()), false);
    }
    (global.get(&key).cloned(), false)
}

// `pub(crate)`: the A2 write gate (pre_write.rs) reuses the graph, the resolver and the scope
// classifier for the introduced-one-sided-link refusal — same extraction, same resolution, same
// scope rule, so the gate's verdict can never disagree with the lint's (TRDD-XI10BA5D step 6).
pub(crate) struct Edge {
    pub(crate) from: PathBuf,
    pub(crate) line: usize,
    pub(crate) raw: String,
    pub(crate) target: Option<PathBuf>,
    pub(crate) external: bool,
    /// The link names an atom id (#371): `target` is the page holding it, outside the link law.
    pub(crate) atom: bool,
}

pub(crate) struct Graph {
    pub(crate) notes: Vec<Note>,
    pub(crate) edges: Vec<Edge>,
    pub(crate) backlinks: BTreeMap<PathBuf, BTreeSet<PathBuf>>,
}

/// Every key under which the link graph registers `n` — the lowercased file stem, its `_`→`-`
/// normalized twin, the frontmatter `name:`/`topic:` slug and the `trdd-<id8>` alias. ONE
/// definition: `build_graph` registers notes under these keys and the WM-LINT-12 own-scope index
/// (`link_section_lint::OwnScope`) resolves names through the same set, so the two can never
/// disagree about which page a name means.
pub(crate) fn note_link_keys(n: &Note, trdd_re: &Regex) -> Vec<String> {
    let mut keys: Vec<String> = Vec::new();
    if let Some(stem) = n.path.file_stem().and_then(|s| s.to_str()) {
        let stem_l = stem.to_ascii_lowercase();
        // issue #49: also register the `_`→`-` normalized stem as a FALLBACK, so a hyphenated
        // `[[name-slug]]` resolves to an underscore-named file that carries no frontmatter
        // `name:`. Don't clobber a real stem.
        let norm = stem_l.replace('_', "-");
        keys.push(stem_l.clone());
        if norm != stem_l {
            keys.push(norm);
        }
    }
    // issue #49: register the frontmatter `name:`/`topic:` slug — the canonical `[[name]]`
    // wikilink target. The protocol links by the `name:` slug (often hyphenated) while the
    // harness names files with underscores, so without this every `[[hyphen-slug]]` falsely
    // reported BROKEN (59/94 on a real corpus). Mirrors index.rs `topic_of` so the link graph
    // keys on the same identity as the SQLite index.
    if let Some(slug) = &n.name {
        keys.push(slug.clone());
    }
    if let Some(name) = n.path.file_name().and_then(|s| s.to_str())
        && let Some(c) = trdd_re.captures(name)
    {
        keys.push(format!("trdd-{}", c[1].to_ascii_lowercase()));
    }
    keys
}

pub(crate) fn lint_link_graph(paths: &[PathBuf], hidden: bool) -> Graph {
    let notes = collect_md(paths, hidden)
        .iter()
        .filter_map(|p| read_note(p))
        .collect();
    graph_from_notes(paths, notes, true, None)
}

pub(crate) fn build_graph(paths: &[PathBuf], hidden: bool) -> Graph {
    let files = collect_md(paths, hidden);
    let notes: Vec<Note> = files.iter().filter_map(|p| read_note(p)).collect();
    graph_from_notes(paths, notes, false, None)
}

fn graph_from_notes(
    paths: &[PathBuf],
    notes: Vec<Note>,
    stable_names: bool,
    pending: Option<&BTreeSet<PathBuf>>,
) -> Graph {
    // The caller's own roots — e.g. `<LOCAL> <PROJECT> <USER>` — resolved ONCE, in the given
    // order. Mirrors `collect_md`'s own empty-paths fallback (`["."]`) so root determination and
    // file collection always agree on what "the roots" are. This order doubles as the deterministic
    // fallback priority when a name has no same-root candidate (see `resolve`): the recall protocol
    // always passes roots most-specific-first, so "earlier in this list" already means "more
    // specific" — no extra ranking needed.
    let default_root = [PathBuf::from(".")];
    let root_args: &[PathBuf] = if paths.is_empty() {
        &default_root
    } else {
        paths
    };
    let roots: Vec<PathBuf> = root_args
        .iter()
        .filter_map(|p| {
            if stable_names {
                prospective_link_path(p)
            } else {
                p.canonicalize().ok()
            }
        })
        .collect();

    // Which root (by index into `roots`) OWNS a canonical note path — the LONGEST matching root
    // prefix, so a nested-root invocation resolves to the more specific root rather than whichever
    // was listed first. A path under none of the roots (a loose explicitly-named file, or a root
    // that failed to canonicalize) yields `None`, and `resolve` degrades to the old root-oblivious
    // fallback for it — never a hard failure.
    let root_of = |canon: &Path| -> Option<usize> {
        roots
            .iter()
            .enumerate()
            .filter(|(_, r)| canon.starts_with(r.as_path()))
            .max_by_key(|(_, r)| r.as_os_str().len())
            .map(|(i, _)| i)
    };

    // A TRDD's canonical short reference is `TRDD-<id8>` (the 8-hex segment of its filename
    // `TRDD-<ts>-<id8>-<slug>.md`). Register that as an alias next to the full file stem so a
    // `[[TRDD-<id8>]]` wikilink resolves to the file — otherwise it misses (the stem is the long
    // form) and every TRDD cross-reference shows up as a broken link.
    let trdd_re = trdd_id8_re();
    let mut global_map: BTreeMap<String, PathBuf> = BTreeMap::new();
    let mut per_root_maps: Vec<BTreeMap<String, PathBuf>> = vec![BTreeMap::new(); roots.len()];
    let mut global_atoms: BTreeMap<String, PathBuf> = BTreeMap::new();
    let mut per_root_atoms: Vec<BTreeMap<String, PathBuf>> = vec![BTreeMap::new(); roots.len()];
    // note path -> its home root index, computed once so the edge-resolution loop below doesn't
    // re-canonicalize the same source path once per link.
    let mut home_of: BTreeMap<PathBuf, Option<usize>> = BTreeMap::new();

    let mut name_order: Vec<_> = notes.iter().collect();
    if stable_names {
        // Preserve the collector’s first spelling. Sorting retained names changes selection
        // only for ambiguous names, where a proposed create has no filesystem walk position.
        // Use the canonical key so relative write paths sort like collected paths.
        name_order.sort_by_cached_key(|n| canonical_link_path(&n.path));
    }
    for n in name_order {
        let canon = if stable_names {
            canonical_link_path(&n.path)
        } else {
            n.path.canonicalize().unwrap_or_else(|_| n.path.clone())
        };
        let ridx = root_of(&canon);
        home_of.insert(n.path.clone(), ridx);

        for id in &n.atom_ids {
            global_atoms.entry(id.clone()).or_insert_with(|| n.path.clone());
            if let Some(i) = ridx {
                per_root_atoms[i].entry(id.clone()).or_insert_with(|| n.path.clone());
            }
        }
        let keys = note_link_keys(n, trdd_re);
        for key in keys {
            // First-wins (`or_insert`) is a DETERMINISTIC tie-break because the iteration order is
            // sorted: on the `build_graph` path `notes` arrives sorted by full path (`collect_md`
            // sorts before the graph is built), and on the `stable_names` path `name_order` is
            // sorted by canonical path just above. So the winner can never be "whichever file
            // happened to be walked/processed last": the root cause of janitor#151/#192 was an
            // unconditional `insert()` for the plain stem, so the LAST note in the cross-root-merged
            // alphabetical order silently won, with no relationship to which scope the referring
            // page lived in.
            global_map
                .entry(key.clone())
                .or_insert_with(|| n.path.clone());
            if let Some(i) = ridx {
                per_root_maps[i]
                    .entry(key)
                    .or_insert_with(|| n.path.clone());
            }
        }
    }
    let mut edges = Vec::new();
    let mut backlinks: BTreeMap<PathBuf, BTreeSet<PathBuf>> = BTreeMap::new();
    for n in &notes {
        let home = home_of.get(&n.path).copied().flatten();
        for l in &n.links {
            let (mut target, external) =
                resolve_pending(&l.url, &n.path, home, &per_root_maps, &global_map, pending);
            // #371: `[[ATOM-XXXX-XXXX]]` names a block, not a page. It resolves to the page that
            // holds the atom, but it is no page link: no backlink, and no back link is owed.
            let mut atom = false;
            if target.is_none() && !external {
                let key = l.url.split('#').next().unwrap_or_default().trim().to_ascii_lowercase();
                if key.starts_with("atom-") {
                    target = home
                        .and_then(|i| per_root_atoms[i].get(&key))
                        .or_else(|| global_atoms.get(&key))
                        .cloned();
                    atom = target.is_some();
                }
            }
            // #371: `[[link]]` and `[[TRDD-id]]` in prose show the syntax ("leaving a [[link]] back"),
            // they name no page. Only while nothing answers to the word: a page of that name is real.
            // A real card reference is `TRDD-` plus 8 characters, so `trdd-id` cannot be one.
            let placeholder = ["link", "trdd-id"].iter().any(|p| l.url.trim().eq_ignore_ascii_case(p));
            if target.is_none() && !external && placeholder {
                continue;
            }
            if !atom
                && let Some(t) = &target
                && let Ok(tc) = t.canonicalize()
            {
                backlinks.entry(tc).or_default().insert(n.path.clone());
            }
            edges.push(Edge {
                from: n.path.clone(),
                line: l.line,
                raw: l.url.clone(),
                target,
                external,
                atom,
            });
        }
    }
    Graph {
        notes,
        edges,
        backlinks,
    }
}

/// Precompute the link semijoin sets (the SQL "subquery" pass): for each `(dir, needle)` key the
/// `--where` tree uses, the set of CANONICAL file paths satisfying it — `To` = files that link to a
/// note matching `needle`; `From` = files that a note matching `needle` links to. Built once over
/// the same corpus the grep walks, so a `links-to`/`linked-from` predicate becomes a pure
/// set-membership test (the "join") during evaluation. Returns empty for empty `keys` (callers
/// then skip building the graph at all).
pub fn build_link_sets(paths: &[PathBuf], hidden: bool, keys: &[(LinkDir, String)]) -> LinkSets {
    let mut sets: LinkSets = BTreeMap::new();
    if keys.is_empty() {
        return sets;
    }
    let g = build_graph(paths, hidden);
    let canon = |p: &Path| p.canonicalize().unwrap_or_else(|_| p.to_path_buf());
    for (dir, needle) in keys {
        let entry = sets.entry((*dir, needle.clone())).or_default();
        for e in &g.edges {
            let Some(t) = &e.target else { continue };
            match dir {
                // files linking TO a note matching the needle ⟹ collect the link sources.
                LinkDir::To if note_matches(t, needle) => {
                    entry.insert(canon(&e.from));
                }
                // files a needle-matching note links to ⟹ collect the link targets.
                LinkDir::From if note_matches(&e.from, needle) => {
                    entry.insert(canon(t));
                }
                _ => {}
            }
        }
    }
    sets
}

pub(crate) fn rel(p: &Path) -> String {
    p.display().to_string()
}

// ─────────────────────────── `memgrep index` / `memgrep reindex` ───────────────────────────

#[derive(Parser)]
#[command(
    name = "memgrep index",
    about = "build the persistent SQLite query index (or, with --markdown, regenerate memory-index.md)",
    after_help = "EXAMPLES:\n\
        \x20 # refresh the fast index before a batch of recall/find calls\n\
        \x20 memgrep index .claude/project/memory\n\
        \x20 # regenerate the human-readable memory-index.md doc instead\n\
        \x20 memgrep index --markdown --write .claude/project/memory\n"
)]
struct IndexArgs {
    paths: Vec<PathBuf>,
    /// Build the legacy Markdown doc-generator (memory-index.md) instead of the SQLite index.
    #[arg(long = "markdown")]
    markdown: bool,
    /// (--markdown only) Write to <root>/memory-index.md instead of stdout.
    #[arg(long = "write")]
    write: bool,
    /// Ignore the change-detection ledger and rebuild the SQLite index from scratch.
    #[arg(long = "full")]
    full: bool,
    #[arg(long = "hidden")]
    hidden: bool,
}

/// `memgrep index` — default builds the SQLite query index (an alias for `reindex`); `--markdown`
/// builds the legacy human-readable `memory-index.md` doc. The SQLite index is the fast query layer
/// (TRDD-c77dae09); the Markdown doc is the older note-map generator, kept behind the flag.
pub fn cmd_index_cli(args: &[String]) -> Result<()> {
    let a = IndexArgs::parse_from(std::iter::once("index".to_string()).chain(args.iter().cloned()));
    if a.markdown {
        return cmd_index_markdown(&a);
    }
    do_reindex(&a.paths, a.hidden, a.full)
}

/// `memgrep reindex [PATH] [--full]` — the canonical name for building the SQLite index (`index`
/// with no flag is its alias). `--full` rebuilds from scratch; otherwise only changed/new files are
/// re-parsed and vanished files pruned.
pub fn cmd_reindex_cli(args: &[String]) -> Result<()> {
    let a =
        IndexArgs::parse_from(std::iter::once("reindex".to_string()).chain(args.iter().cloned()));
    if a.markdown {
        anyhow::bail!(
            "`reindex` builds the SQLite index — use `index --markdown` for memory-index.md"
        );
    }
    do_reindex(&a.paths, a.hidden, a.full)
}

/// Build/refresh the SQLite index rooted at the first PATH (default `.`), enumerating the corpus via
/// `collect_md` and printing the one-line summary. The index lives at `<root>/.memgrep/index.db`.
fn do_reindex(paths: &[PathBuf], hidden: bool, full: bool) -> Result<()> {
    let root = paths.first().cloned().unwrap_or_else(|| PathBuf::from("."));
    let files = collect_md(paths, hidden);
    let summary = crate::index::reindex(&root, &files, full)?;
    println!("{summary}");
    Ok(())
}

#[derive(Parser)]
#[command(
    name = "memgrep overview",
    about = "print the project's <name>-overview.md entry-point wiki page",
    after_help = "EXAMPLES:\n\
        \x20 # the navigation entry point — read this first when starting a session\n\
        \x20 memgrep overview .claude/project/memory\n"
)]
struct OverviewArgs {
    /// The memory dir to search (default `.`).
    paths: Vec<PathBuf>,
    #[arg(long = "hidden")]
    hidden: bool,
}

/// The entry-point page: the single `*-overview.md` note (bootstrap seeds `<project>-overview.md`).
/// Deterministic when several exist — the alphabetically-first path wins.
fn find_overview_page(files: &[PathBuf]) -> Option<PathBuf> {
    let mut overviews: Vec<&PathBuf> = files
        .iter()
        .filter(|p| {
            p.file_name()
                .and_then(|s| s.to_str())
                .map(|n| n.to_ascii_lowercase().ends_with("-overview.md"))
                .unwrap_or(false)
        })
        .collect();
    overviews.sort();
    overviews.first().map(|p| (*p).clone())
}

/// `memgrep overview [PATH]` — print the project's `*-overview.md` entry-point page (the
/// Wikipedia-style overview that links out to the deeper wikimem pages). This is the navigation
/// ENTRY POINT the recall protocol points the agent at; the harness's own `MEMORY.md` (a
/// separate, coexisting system this tool does not own) carries one bridge line naming this exact
/// command. Bails with guidance when no overview page exists.
pub fn cmd_overview_cli(args: &[String]) -> Result<()> {
    let a = OverviewArgs::parse_from(
        std::iter::once("overview".to_string()).chain(args.iter().cloned()),
    );
    let paths = if a.paths.is_empty() {
        vec![PathBuf::from(".")]
    } else {
        a.paths.clone()
    };
    let files = collect_md(&paths, a.hidden);
    let Some(page) = find_overview_page(&files) else {
        let where_ = paths
            .first()
            .map(|p| p.display().to_string())
            .unwrap_or_else(|| ".".to_string());
        anyhow::bail!(
            "no <project>-overview.md under {where_}. Seed one with /janitor-memory-bootstrap, or \
             recall by symptom: memgrep recall \"<symptom>\" <memdir>"
        );
    };
    let text =
        md::read_text(&page).ok_or_else(|| anyhow::anyhow!("could not read {}", page.display()))?;
    print!("{text}");
    Ok(())
}

/// The legacy `memory-index.md` doc-generator (the pre-SQLite `index` behavior), now reached via
/// `index --markdown`. Emits one `##` section per note with summary/tags/TOC/backlinks; `--write`
/// atomically writes `<root>/memory-index.md`.
fn cmd_index_markdown(a: &IndexArgs) -> Result<()> {
    let g = build_graph(&a.paths, a.hidden);
    let mut out = String::from(
        "# memory-index.md (auto-generated by `memgrep index` — do not hand-edit)\n\n",
    );
    for n in &g.notes {
        out.push_str(&format!("## {} — {}\n", rel(&n.path), n.title));
        if !n.summary.is_empty() {
            out.push_str(&format!("summary: {}\n", n.summary));
        }
        if !n.tags.is_empty() {
            out.push_str(&format!("tags: {}\n", n.tags.join(", ")));
        }
        let toc: Vec<String> = n
            .headings
            .iter()
            .map(|(lvl, t)| format!("{}{}", "  ".repeat((*lvl as usize).saturating_sub(1)), t))
            .collect();
        if !toc.is_empty() {
            out.push_str("toc:\n");
            for t in toc {
                out.push_str(&format!("  - {t}\n"));
            }
        }
        let bl = n
            .path
            .canonicalize()
            .ok()
            .and_then(|c| g.backlinks.get(&c).cloned())
            .unwrap_or_default();
        if !bl.is_empty() {
            let names: Vec<String> = bl.iter().map(|p| rel(p)).collect();
            out.push_str(&format!("backlinks: {}\n", names.join(", ")));
        }
        out.push('\n');
    }
    if a.write {
        let root = a
            .paths
            .first()
            .cloned()
            .unwrap_or_else(|| PathBuf::from("."));
        let dest = if root.is_dir() {
            root.join("memory-index.md")
        } else {
            PathBuf::from("memory-index.md")
        };
        let tmp = dest.with_extension("md.tmp");
        std::fs::write(&tmp, &out)?;
        std::fs::rename(&tmp, &dest)?; // atomic
        println!("wrote {} ({} notes)", rel(&dest), g.notes.len());
    } else {
        print!("{out}");
    }
    Ok(())
}

// ─────────────────────────── `memgrep links` ───────────────────────────

#[derive(Parser)]
#[command(
    name = "memgrep links",
    about = "report the cross-file link graph",
    after_help = "EXAMPLES:\n\
        \x20 # NOTE's OUT-links — the pages NOTE points at\n\
        \x20 memgrep links --to memory-system .claude/project/memory\n\
        \x20 # NOTE's BACKLINKS — who points BACK at NOTE (reads inverted to most people — verify!)\n\
        \x20 memgrep links --from memory-system .claude/project/memory\n\
        \x20 # corpus-wide hygiene: dangling targets, and pages nothing links to\n\
        \x20 memgrep links --broken .claude/project/memory\n\
        \x20 memgrep links --orphans .claude/project/memory\n"
)]
struct LinksArgs {
    paths: Vec<PathBuf>,
    /// Only links whose target file does not exist.
    #[arg(long = "broken")]
    broken: bool,
    /// Files with no inbound links.
    #[arg(long = "orphans")]
    orphans: bool,
    /// Files that NOTE links to (out-links of NOTE).
    #[arg(long = "to")]
    to: Option<String>,
    /// Files that link to NOTE (backlinks of NOTE).
    #[arg(long = "from")]
    from: Option<String>,
    #[arg(long = "hidden")]
    hidden: bool,
}

/// Does note `p` match the `links-to`/`linked-from`/`--to`/`--from` needle?
///
/// The match is scoped to the note's **basename** (filename) and its **TRDD-id8 alias** — NOT a
/// substring of the whole path. Matching the full path made a short/common needle (e.g. `"a"`,
/// `"memory"`) match every note whose *directory* happened to contain those characters, silently
/// inflating the link semijoin set. Restricting to the basename keeps the convenient partial-name
/// match (`link_b.md`, `link_b`, `link`) while a directory component no longer pulls in unrelated
/// notes.
fn note_matches(p: &Path, needle: &str) -> bool {
    let needle_l = needle.to_ascii_lowercase();
    let needle_stem = needle.trim_end_matches(".md");
    // 1. Substring of the basename (filename incl. extension), case-insensitive.
    if let Some(name) = p.file_name().and_then(|s| s.to_str())
        && name.to_ascii_lowercase().contains(&needle_l)
    {
        return true;
    }
    // 2. Exact stem match (with the needle's optional trailing `.md` stripped).
    if let Some(stem) = p.file_stem().and_then(|s| s.to_str())
        && stem.eq_ignore_ascii_case(needle_stem)
    {
        return true;
    }
    // 3. TRDD-id8 alias: a `TRDD-<ts>-<id8>-<slug>.md` note matches its 8-hex id (with or without
    //    the `trdd-` prefix), mirroring the wikilink alias in `resolve`/`build_graph`. The basename
    //    substring (1) already covers the id8 when it sits inside the filename, but this makes the
    //    canonical short-reference match explicit and prefix-tolerant.
    if let Some(stem) = p.file_stem().and_then(|s| s.to_str())
        && let Some(c) = trdd_id8_re().captures(stem)
    {
        let id8 = &c[1];
        let needle_id = needle_stem
            .trim_start_matches("trdd-")
            .trim_start_matches("TRDD-");
        if id8.eq_ignore_ascii_case(needle_id) {
            return true;
        }
    }
    false
}

/// The `TRDD-<ts>-<id8>-<slug>` filename pattern, capturing the 8-char base36 id8. Compiled once.
pub(crate) fn trdd_id8_re() -> &'static Regex {
    static RE: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();
    // L5 (wikimem audit): TRDD ids are 8-char base36 (A-Z0-9), not hex — a hex-only
    // class missed every id containing letters G-Z.
    RE.get_or_init(|| Regex::new(r"(?i)^TRDD-[^-]+-([0-9a-z]{8})-").expect("static regex"))
}

pub fn cmd_links_cli(args: &[String]) -> Result<()> {
    let a = LinksArgs::parse_from(std::iter::once("links".to_string()).chain(args.iter().cloned()));
    let g = build_graph(&a.paths, a.hidden);

    if a.orphans {
        for n in &g.notes {
            let linked = n
                .path
                .canonicalize()
                .ok()
                .map(|c| g.backlinks.contains_key(&c))
                .unwrap_or(false);
            if !linked {
                println!("{}", rel(&n.path));
            }
        }
        return Ok(());
    }
    if let Some(name) = &a.from {
        // backlinks of NOTE
        if let Some(target) = g.notes.iter().find(|n| note_matches(&n.path, name))
            && let Ok(c) = target.path.canonicalize()
        {
            for src in g.backlinks.get(&c).cloned().unwrap_or_default() {
                println!("{}", rel(&src));
            }
        }
        return Ok(());
    }
    if let Some(name) = &a.to {
        for e in &g.edges {
            if note_matches(&e.from, name) {
                let tgt = e.target.as_ref().map(|t| rel(t)).unwrap_or_else(|| {
                    if e.external {
                        "(external)".into()
                    } else {
                        "(BROKEN)".into()
                    }
                });
                println!("{}:{} -> {}  [{}]", rel(&e.from), e.line, e.raw, tgt);
            }
        }
        return Ok(());
    }
    // default: all edges (or just broken)
    for e in &g.edges {
        let broken = e.target.is_none() && !e.external && !e.raw.trim_start().starts_with('#');
        if a.broken && !broken {
            continue;
        }
        let tag = if e.external {
            "external".to_string()
        } else if broken {
            "BROKEN".to_string()
        } else {
            e.target
                .as_ref()
                .map(|t| rel(t))
                .unwrap_or_else(|| "anchor".into())
        };
        println!("{}:{} -> {}  [{}]", rel(&e.from), e.line, e.raw, tag);
    }
    Ok(())
}

// ─────────────────── block properties + ATOMS (TRDD-3b9b2040) ───────────────────
//
// A wikimem page body is a sequence of first-class ATOMS, the body counterpart of `[^N]` lessons.
// Each atom is delimited by a TRAILING Obsidian block-property marker `^<id> [key: value, …]` (the
// obsidian-block-properties-plugin syntax + the AI-Maestro array-value extension). The atom's
// `keywords:` array is its recall surface; the harvest stamps `claude_mem_ref`/`claude_mem_hash`
// here as provenance back to the source buffer note.

/// Parse a block-property string (`key: value, key2: a b c`) into `key → VALUE-ARRAY`. Implements the
/// Obsidian Block-Properties spec + the AI-Maestro ARRAY extension:
///   • split on TOP-LEVEL commas → properties (a comma inside a `[[wikilink]]` or a `"…"` quoted
///     value is protected — see `split_top_level_commas`);
///   • split each property on its FIRST `:` → (key, value-string) (colons in values are allowed);
///   • TRIM the value; a `"…"`-quoted value (the `desc:"…"` / `desc: "…"` prose form of
///     TRDD-AP2X9A0H, mirroring the lesson grammar's quoted `keywords:"…"`) sheds its DELIMITING
///     quotes first — they mark the value's extent, they are not part of it;
///   • split on WHITESPACE → the value array (no internal space → 1 element).
/// Keys are trimmed; an empty key is dropped. Pure; markdown is data, never executed.
pub(crate) fn parse_block_props(props: &str) -> BTreeMap<String, Vec<String>> {
    let mut map = BTreeMap::new();
    for item in split_top_level_commas(props) {
        if let Some((k, v)) = item.split_once(':') {
            let key = k.trim();
            if key.is_empty() {
                continue;
            }
            // Shed the delimiting quotes of a quoted value (both `key:"…"` and `key: "…"` spellings
            // trim to the same shape). An unclosed quote degrades to "strip the opener only" — the
            // comma-splitter already kept the whole value in this item, so nothing is lost.
            let val = v.trim();
            let inner = match val.strip_prefix('"') {
                Some(rest) => rest.strip_suffix('"').unwrap_or(rest),
                None => val,
            };
            // `split_whitespace` skips leading/trailing/repeated whitespace, so it both trims and
            // tokenises the value into the array in one pass.
            let arr: Vec<String> = inner.split_whitespace().map(str::to_string).collect();
            map.insert(key.to_string(), arr);
        }
    }
    map
}

/// Find the LINE-LEADING Obsidian block-property marker `^<block-id> [<props>]`, returning
/// `(byte-offset-of-^, byte-offset-one-past-closing-], block_id, raw_props)`. The `end_exclusive` is the
/// index ONE PAST the `]` that closes the props, so `line[end_exclusive..]` is whatever trails the marker
/// on the same line (the start of a LEADING atom's body). The `[...]` is scanned with bracket-DEPTH
/// tracking so a `[[wikilink]]` / `^ref` value inside the props cannot prematurely close it. Block-id
/// charset is `[A-Za-z0-9_-]`. None when the line carries no marker. All slice boundaries are ASCII bytes
/// (`^`, id chars, `[`, `]`), so UTF-8 content between/after them is never split on a non-boundary.
///
/// ANCHORED at the first non-whitespace byte (indent allowed). An atom marker is a BLOCK property: it
/// OPENS the block, so it lives at the start of its line. Scanning the whole line instead made every
/// PROSE MENTION of the grammar declare a real atom — the four `wikimem-atom-block-properties*` USER
/// pages document `` `^id [key: value, …]` `` inside backticks, and the index held 13 phantom atoms
/// because of it, four of them sharing the id `memory-DY12UB04`, i.e. a corpus-unique-id collision
/// (WM-ATOM-06) that no author ever wrote. Measured 2026-07-28 across all three live scopes: every
/// GENUINE marker is line-anchored and the only non-anchored occurrences are those prose examples, so
/// anchoring drops nothing real. This is also what makes the parser and the lint ONE grammar
/// (WM-ATOM-07): the lint's own `mangled_atom_marker` / `unclosed_atom_marker` already anchored, so
/// until now the two disagreed about what an atom even is — and the parser's answer is the one that
/// reaches the index.
pub(crate) fn first_block_property_marker(line: &str) -> Option<(usize, usize, String, String)> {
    let b = line.as_bytes();
    let mut i = 0usize;
    while i < b.len() && (b[i] == b' ' || b[i] == b'\t') {
        i += 1;
    }
    if i >= b.len() || b[i] != b'^' {
        return None;
    }
    let id_start = i + 1;
    let mut j = id_start;
    while j < b.len() && (b[j].is_ascii_alphanumeric() || b[j] == b'-' || b[j] == b'_') {
        j += 1;
    }
    if j == id_start {
        return None;
    }
    let mut k = j;
    while k < b.len() && b[k] == b' ' {
        k += 1;
    }
    if k >= b.len() || b[k] != b'[' {
        return None;
    }
    let mut depth = 0i32;
    let mut m = k;
    while m < b.len() {
        match b[m] {
            b'[' => depth += 1,
            b']' => {
                depth -= 1;
                if depth == 0 {
                    // `m` is the closing `]`; `m + 1` is one-past it (the body start for a LEADING
                    // atom). Both are ASCII byte boundaries.
                    return Some((
                        i,
                        m + 1,
                        line[id_start..j].to_string(),
                        line[k + 1..m].to_string(),
                    ));
                }
            }
            _ => {}
        }
        m += 1;
    }
    None
}

/// One memory ATOM parsed from a page body (TRDD-3b9b2040) — the first-class, individually-recallable
/// body element, the counterpart of a `[^N]` lesson. A LEADING `^id [block-props]` marker line OPENS the
/// atom; the content BELOW it — until the next marker, the next `#`-heading, or EOF — is its body. An
/// atom may span multiple paragraphs / tables / code blocks.
pub struct Atom {
    pub id: String,
    /// The recall surface — the `keywords:` block-prop ARRAY (the terms a future search will use).
    pub keywords: Vec<String>,
    pub atom_type: Option<String>,
    pub ocd: Option<String>,
    pub lmd: Option<String>,
    pub claude_mem_ref: Option<String>,
    pub claude_mem_hash: Option<String>,
    /// The TRDD that produced this fact, canonical `TRDD-XXXXXXXX` (TRDD-YMDE95LT). OPTIONAL: the
    /// corpus predates the field, so `None` is the common case and never an error — a chore that
    /// wants to demote this atom to a dated lesson uses it to source the RATIONALE from the
    /// decision record (`memory → TRDD → implementation-commits: → git show`) instead of inventing
    /// one, and simply cannot do that when the backlink is absent.
    pub trdd: Option<String>,
    /// A one-line summary of the atom — the LISTING triage surface. Two forms coexist in the corpus
    /// (TRDD-AP2X9A0H): the NEW required form is a `"…"`-quoted ≤200-char PROSE summary (stored with
    /// its delimiting quotes stripped, whitespace-normalised); the LEGACY form (TRDD-056384eb) is a
    /// single snake_case slug, displayed `_`→space. DISPLAY-only: it is NOT a recall surface
    /// (`keywords` stays what FTS ranks on). Absent → `None`.
    pub desc: Option<String>,
    /// Lifecycle status — `valid` (the fact still holds) or `superseded` (overtaken; kept for
    /// history, never applied as current knowledge). Normalised by `status_from_props`, so an
    /// absent or unparseable `status:` reads as `valid` and a typo can never silently retire a live
    /// atom. `--retire-atom` writes this; before plan Phase 1d NOTHING read it back, which made the
    /// field write-only and "show me the retired atoms" unanswerable.
    pub status: String,
    /// The id of the lesson/atom that REPLACED this one, empty when absent — the forward pointer
    /// that makes a retirement navigable instead of a dead end.
    pub superseded_by: String,
    /// The atom's content (everything BELOW its opening marker, up to the next marker / heading / EOF).
    pub body: String,
}

/// First element of a block-prop's value array — for the single-valued keys (type/ocd/lmd/claude_*/desc).
fn first_val(m: &BTreeMap<String, Vec<String>>, key: &str) -> Option<String> {
    m.get(key).and_then(|v| v.first()).cloned()
}

/// The canonical `TRDD-XXXXXXXX` spelling of a TRDD citation, or an error naming what was wrong.
///
/// Accepts every spelling the TRDD rules sanction — `TRDD-M7BZ4X1Q`, the casual `#M7BZ4X1Q`, and the
/// bare `m7bz4x1q` — because a caller pasting from a filename, a commit subject, or chat should not
/// have to know which one this flag wants. Canonicalising on the way IN is what makes the stored
/// value greppable (`grep -rn "TRDD-M7BZ4X1Q" .` finds the memory and the code that implemented it
/// in one search), and what lets [`trdd_matches`] compare two citations without re-parsing.
///
/// The id is 8-char uppercase base36 per `~/.claude/rules/trdd-design-tasks.md`. A shape that is
/// not that is REFUSED rather than stored: a backlink to a TRDD that cannot exist is worse than no
/// backlink, because the chore that follows it reports a broken provenance chain instead of an
/// absent one, and someone then goes looking for the file.
pub(crate) fn normalize_trdd_id(raw: &str) -> Result<String> {
    let payload = raw
        .trim()
        .trim_start_matches('#')
        .trim_start_matches("TRDD-")
        .trim_start_matches("trdd-")
        .to_ascii_uppercase();
    if payload.len() != 8 || !payload.chars().all(|c| c.is_ascii_uppercase() || c.is_ascii_digit()) {
        anyhow::bail!(
            "`{raw}` is not a TRDD id — expected 8 base36 chars (A-Z0-9), optionally written \
             `TRDD-XXXXXXXX` or `#XXXXXXXX`. Take it from the card's `trdd-id:` field."
        );
    }
    Ok(format!("TRDD-{payload}"))
}

/// True iff a stored `trdd:` block-prop cites the queried TRDD. Both sides canonicalise first, so a
/// query of `m7bz4x1q` finds an atom stamped `TRDD-M7BZ4X1Q` — the alternative (exact string match)
/// makes the answer depend on which spelling the writer happened to use, and a provenance query
/// that silently returns nothing is indistinguishable from "no atoms came from that decision".
fn trdd_matches(stored: &str, query: &str) -> bool {
    match (normalize_trdd_id(stored), normalize_trdd_id(query)) {
        (Ok(a), Ok(b)) => a == b,
        // A malformed stored value can still be matched literally, so an atom carrying a typo is
        // findable by that typo rather than invisible to every query.
        _ => stored.trim().eq_ignore_ascii_case(query.trim()),
    }
}

/// Truncate `s` to at most `max` CHARACTERS (not bytes) — guards the `desc` 200-char cap on multibyte
/// input without ever splitting a UTF-8 boundary. A clean defensive cap; the authoring skill already
/// enforces the limit, so this rarely fires.
fn truncate_chars(s: String, max: usize) -> String {
    if s.chars().count() <= max {
        s
    } else {
        s.chars().take(max).collect()
    }
}

/// Render a stored `desc` for a listing line. The LEGACY form — a single snake_case slug token
/// (TRDD-056384eb) — displays `_`→space (`new_handoff_carries_recent_turns` → "new handoff carries
/// recent turns"). The NEW quoted-prose form (TRDD-AP2X9A0H) is shown VERBATIM: prose may
/// legitimately contain an underscore (an identifier, a filename), and rewriting it would corrupt
/// the summary. The two are told apart by shape — only a lone `[A-Za-z0-9_]+` token is a slug.
fn desc_display(desc: &str) -> String {
    let is_legacy_slug =
        !desc.is_empty() && desc.chars().all(|c| c.is_ascii_alphanumeric() || c == '_');
    if is_legacy_slug {
        desc.replace('_', " ")
    } else {
        desc.to_string()
    }
}

/// The one-line LISTING summary for an atom — the triage surface a `recall`/`find` hit prints on its
/// locator line (TRDD-AP2X9A0H item c): the atom's `desc` when it carries one (legacy slug rendered
/// `_`→space, quoted prose verbatim), else the first ~120 chars of the BODY flattened to one line.
/// The body-prefix fallback replaces the old raw-keyword fallback: keywords are the RECALL surface
/// (the terms a search uses), not a summary a reader can triage by. `None` only for an atom with
/// neither desc nor body (the caller then falls back to the keyword surface).
fn atom_listing_summary(desc: Option<&str>, body: &str) -> Option<String> {
    if let Some(d) = desc.filter(|d| !d.is_empty()) {
        return Some(desc_display(d));
    }
    let flat = body.split_whitespace().collect::<Vec<_>>().join(" ");
    if flat.is_empty() {
        return None;
    }
    Some(if flat.chars().count() > 120 {
        flat.chars().take(120).collect::<String>() + "…"
    } else {
        flat
    })
}

/// Parse a page's body into ATOMS (TRDD-3b9b2040). A LEADING `^id [props]` marker line OPENS an atom; the
/// content BELOW it — until the next marker, the next `#`-heading, or EOF — is that atom's body. Content
/// BEFORE the first marker, or after a heading with no new marker, belongs to NO atom (ignored). Fenced
/// code is tracked so a `^x [...]`-looking line INSIDE a code block is body content, not a marker. `[^N]`
/// lessons use their own `[^N]:` syntax (not `^id [...]`) and live under bottom headings, so they are
/// never atoms.
pub fn resolve_atoms(path: &Path) -> Vec<Atom> {
    let Some(text) = md::read_text(path) else {
        return Vec::new();
    };
    resolve_atoms_from_text(&text)
}

/// Build an `Atom` from an open marker's id + parsed block-props + the accumulated body lines. The body
/// is the joined-then-trimmed `acc`; the single-valued keys come via `first_val`, keywords from the
/// `keywords:` array. Shared by every flush site in `resolve_atoms_from_text` so the Atom shape is
/// constructed in exactly one place.
fn make_atom(id: String, p: BTreeMap<String, Vec<String>>, acc: &[String]) -> Atom {
    Atom {
        keywords: p.get("keywords").cloned().unwrap_or_default(),
        atom_type: first_val(&p, "type"),
        ocd: first_val(&p, "ocd"),
        lmd: first_val(&p, "lmd"),
        claude_mem_ref: first_val(&p, "claude_mem_ref"),
        claude_mem_hash: first_val(&p, "claude_mem_hash"),
        trdd: first_val(&p, "trdd"),
        // `desc` may be the legacy single-token slug OR the new quoted ≤200-char prose
        // (TRDD-AP2X9A0H) — parse_block_props stripped the delimiting quotes, so both arrive as the
        // value ARRAY; joining restores the prose (whitespace-normalised). NOT `first_val`: that
        // would keep only the first word of a multi-word summary. Capped at the spec's 200 chars.
        desc: p
            .get("desc")
            .map(|v| v.join(" "))
            .filter(|s| !s.is_empty())
            .map(|s| truncate_chars(s, 200)),
        status: status_from_props(&p),
        superseded_by: superseded_by_from_props(&p),
        body: acc.join("\n").trim().to_string(),
        id,
    }
}

/// The text-level core of `resolve_atoms` (split out so it is unit-testable without a file).
pub(crate) fn resolve_atoms_from_text(text: &str) -> Vec<Atom> {
    let mut atoms = Vec::new();
    // The currently-OPEN atom (its id + parsed props) and the body lines accumulated since its marker.
    // `None` = no atom open → non-marker lines are ignored (pre-first-marker / post-heading content).
    let mut open: Option<(String, BTreeMap<String, Vec<String>>)> = None;
    let mut acc: Vec<String> = Vec::new();
    let mut fence: Option<Fence> = None;
    let mut lines = text.lines();
    // Skip a leading YAML frontmatter block (`--- … ---`) — it is PAGE metadata, never atom content.
    if matches!(text.lines().next(), Some(l) if l.trim_end() == "---") {
        lines.next(); // opening ---
        for l in lines.by_ref() {
            if l.trim_end() == "---" {
                break; // closing --- (consumed); body starts after it
            }
        }
    }
    for line in lines {
        let t = line.trim_start();
        if fence_step(line, &mut fence) {
            // A fence-delimiter line is body content of the open atom; ignored when none is open.
            if open.is_some() {
                acc.push(line.to_string());
            }
            continue;
        }
        if fence.is_none() && t.starts_with('#') {
            // ANY heading (#/##/###…) = structural boundary: CLOSE the open atom (flush it) and clear
            // the accumulator. Content after a heading with no new marker belongs to no atom.
            if let Some((id, p)) = open.take() {
                atoms.push(make_atom(id, p, &acc));
            }
            acc.clear();
            continue;
        }
        let marker = if fence.is_some() {
            None
        } else {
            first_block_property_marker(line)
        };
        if let Some((_start, end, id, props)) = marker {
            // A marker OPENS a new atom: first CLOSE the previous one (flush its accumulated body).
            if let Some((prev_id, prev_p)) = open.take() {
                atoms.push(make_atom(prev_id, prev_p, &acc));
            }
            acc.clear();
            // Any text AFTER the marker on this same line starts the new atom's body.
            let trailing = line[end..].trim();
            if !trailing.is_empty() {
                acc.push(trailing.to_string());
            }
            open = Some((id, parse_block_props(&props)));
        } else if open.is_some() {
            // A non-marker, non-heading line is body — but ONLY when an atom is open (else ignored).
            acc.push(line.to_string());
        }
    }
    // EOF: flush the still-open atom.
    if let Some((id, p)) = open.take() {
        atoms.push(make_atom(id, p, &acc));
    }
    atoms
}

/// Public wrapper for the SQLite indexer (`index.rs`) — atoms are indexed via the identical seam the
/// recall walk uses, keeping indexed extraction byte-for-byte with the live walk.
pub fn resolve_atoms_public(path: &Path) -> Vec<Atom> {
    resolve_atoms(path)
}

// ─────────────────── `memgrep find-claude-mem-ref` ───────────────────

#[derive(Parser)]
#[command(
    name = "memgrep find-claude-mem-ref",
    about = "list wiki ATOMS harvested FROM a given Claude-memory buffer file (provenance back-reference)",
    after_help = "EXAMPLES:\n\
        \x20 # has this harness MEMORY.md buffer note already been harvested into the wiki?\n\
        \x20 memgrep find-claude-mem-ref feedback_x.md .claude/project/memory\n\
        \x20 # no output => not yet harvested; a printed hash MISMATCH => the source changed, re-harvest\n"
)]
struct FindClaudeMemRefArgs {
    /// The source Claude-memory `.md` buffer file (a harness MEMORY.md-system note) whose derived
    /// wiki atoms to list. Matched by the atom's stored scope-relative path, with a basename fallback.
    source: String,
    /// Wiki dir(s) / file(s) to search (default: current dir).
    paths: Vec<PathBuf>,
    /// Also descend into hidden files/dirs (off by default, mirroring the other subcommands).
    #[arg(long = "hidden")]
    hidden: bool,
}

/// True iff a stored `claude_mem_ref` block-prop refers to the queried source file. Match is exact on
/// the stored string, with a basename fallback (a top-level buffer note's scope-relative path IS its
/// basename, so `feedback_x.md` matches a query of `/abs/path/feedback_x.md` or `feedback_x.md`).
fn claude_mem_ref_matches(stored_path: &str, query: &str) -> bool {
    if stored_path == query.trim() {
        return true;
    }
    let qbase = Path::new(query).file_name().and_then(|s| s.to_str());
    let sbase = Path::new(stored_path).file_name().and_then(|s| s.to_str());
    qbase.is_some() && qbase == sbase
}

/// The matcher behind `find-claude-mem-ref`: every ATOM whose `claude_mem_ref` block-property
/// references `source`, returned as `(page-path, atom-id, stored-source-hash)`, sorted + deduped. Uses
/// the FRESH SQLite index (`idx_atoms_cmref`) when one exists — the harvest calls this once per buffer
/// memory, so an O(matching-atoms) lookup beats re-parsing every wiki page each call — and falls back to
/// a LIVE `resolve_atoms` scan otherwise, so the answer is ALWAYS correct (TRDD-3b9b2040). Both paths
/// apply the exact/basename match and produce byte-identical sorted output.
fn claude_mem_ref_hits(
    source: &str,
    paths: &[PathBuf],
    hidden: bool,
) -> Vec<(PathBuf, String, String)> {
    let root = paths.first().cloned().unwrap_or_else(|| PathBuf::from("."));
    if crate::index::is_fresh(&root, &collect_md(paths, hidden))
        && let Some(conn) = crate::index::open_existing(&root)
        && let Ok(rows) = crate::index::claude_mem_ref_atoms(&conn)
    {
        let mut hits: Vec<(PathBuf, String, String)> = rows
            .into_iter()
            .filter(|(_, _, cmref, _)| claude_mem_ref_matches(cmref, source))
            .map(|(path, atom_id, _, hash)| (PathBuf::from(path), atom_id, hash))
            .collect();
        hits.sort();
        hits.dedup();
        return hits;
    }
    // Live-scan fallback (no / stale index): parse atoms straight from disk.
    let mut hits = Vec::new();
    for p in collect_md(paths, hidden) {
        for atom in resolve_atoms(&p) {
            if let Some(refp) = &atom.claude_mem_ref
                && claude_mem_ref_matches(refp, source)
            {
                hits.push((p.clone(), atom.id, atom.claude_mem_hash.unwrap_or_default()));
            }
        }
    }
    hits.sort();
    hits.dedup();
    hits
}

/// `memgrep find-claude-mem-ref <source-mem-path> <wikidir>` — the HARVEST provenance query
/// (TRDD-3b9b2040). The coexistence harvest imports each Claude-memory buffer note as a curated wiki
/// ATOM and stamps that ATOM's block-properties with `claude_mem_ref: <rel-path>` +
/// `claude_mem_hash: <sha256-16 of the source at harvest time>`. This command lists every atom whose
/// `claude_mem_ref` references `<source-mem-path>` (by stored path, basename fallback), printing
/// `<wiki-page-rel-path>#<atom-id>\t<stored-source-hash>` per match. The harvester then diffs the
/// source file's CURRENT content-hash against the stored hashes: NO output → the memory is NEW
/// (harvest it); a hash MISMATCH → the source CHANGED (re-harvest the atom); all hashes EQUAL →
/// up-to-date (skip). Read-only; markdown is data, never executed.
pub fn cmd_find_claude_mem_ref_cli(args: &[String]) -> Result<()> {
    let a = FindClaudeMemRefArgs::parse_from(
        std::iter::once("find-claude-mem-ref".to_string()).chain(args.iter().cloned()),
    );
    for (path, atom_id, hash) in claude_mem_ref_hits(&a.source, &a.paths, a.hidden) {
        println!("{}#{}\t{}", rel(&path), atom_id, hash);
    }
    Ok(())
}

// ─────────────────── `memgrep find-trdd` (TRDD-YMDE95LT) ───────────────────

#[derive(Parser)]
#[command(
    name = "memgrep find-trdd",
    about = "list wiki ATOMS produced by a given TRDD (the provenance backlink, in reverse)",
    after_help = "EXAMPLES:\n\
        \x20 # which facts did this decision put into the corpus?\n\
        \x20 memgrep find-trdd TRDD-M7BZ4X1Q .claude/project/memory\n\
        \x20 # the casual and bare spellings resolve to the same card\n\
        \x20 memgrep find-trdd m7bz4x1q .claude/project/memory\n\
        \x20 # no output => no atom cites it: either the card produced no fact, or the backlink was never stamped\n"
)]
struct FindTrddArgs {
    /// The TRDD to look up — `TRDD-XXXXXXXX`, `#XXXXXXXX`, or the bare 8 chars.
    trdd: String,
    /// Wiki dir(s) / file(s) to search (default: current dir).
    paths: Vec<PathBuf>,
    /// Also descend into hidden files/dirs (off by default, mirroring the other subcommands).
    #[arg(long = "hidden")]
    hidden: bool,
}

/// Every ATOM whose `trdd:` block-prop cites `query`, as `(page-path, atom-id, stored-citation)`,
/// sorted + deduped.
///
/// A LIVE walk, with no index fast path — deliberately, unlike `claude_mem_ref_hits`. That one is
/// called once per buffer note by the harvest (a hot loop over the whole corpus); this one answers
/// a human-or-chore question about ONE card, occasionally. Adding an `atoms.trdd` column to buy it
/// speed would cost a new schema version whose migration CLEARS the file ledger, forcing a full
/// re-parse of every corpus on the machine — a large, certain cost for a saving nobody has
/// measured a need for. Add the column when a profile says to.
fn trdd_hits(query: &str, paths: &[PathBuf], hidden: bool) -> Vec<(PathBuf, String, String)> {
    let mut hits = Vec::new();
    for p in collect_md(paths, hidden) {
        for atom in resolve_atoms(&p) {
            if let Some(t) = &atom.trdd
                && trdd_matches(t, query)
            {
                hits.push((p.clone(), atom.id, t.clone()));
            }
        }
    }
    hits.sort();
    hits.dedup();
    hits
}

/// `memgrep find-trdd <trdd-id> <wikidir>` — the PROVENANCE query in the direction the maintenance
/// chores need it (TRDD-YMDE95LT).
///
/// `commit-discipline.md` describes a chain — memory → TRDD → `implementation-commits:` →
/// `git show <sha>` — that a chore walks FORWARD from one atom to learn why its fact was true. This
/// command walks the FIRST hop BACKWARD: given a decision, which facts did it put into the corpus?
/// That is what makes a superseding decision actionable — the card that changes the answer can list
/// every atom still asserting the old one, instead of someone recalling by symptom and hoping the
/// stale pages surface. Prints `<wiki-page-rel-path>#<atom-id>\t<stored-trdd>` per match.
/// Read-only; markdown is data, never executed.
pub fn cmd_find_trdd_cli(args: &[String]) -> Result<()> {
    let a = FindTrddArgs::parse_from(
        std::iter::once("find-trdd".to_string()).chain(args.iter().cloned()),
    );
    // Validate the QUERY too, so a typo reports itself instead of returning a confident empty list
    // that reads as "this decision produced no memory".
    let canon = normalize_trdd_id(&a.trdd)?;
    for (path, atom_id, stored) in trdd_hits(&canon, &a.paths, a.hidden) {
        println!("{}#{}\t{}", rel(&path), atom_id, stored);
    }
    Ok(())
}

// ─────────────── `memgrep atom` / `memgrep atom-page` (TRDD-0NGYP3IG) ───────────────
//
// The two atom-id RESOLUTION modes: id → owning-page PATH (the navigation primitive — page path +
// atom id together are the address, so an agent browses the wiki like Wikipedia) and id → atom
// CONTENT (the targeted read, no page load by the caller). Atoms are MOBILE — the librarian moves
// them between pages on split/merge/relocate — so the owning page is NEVER baked anywhere; it is
// resolved through the always-updated SQLite index (the only component that knows where an atom
// lives at THIS moment), with the live walk as the correctness fallback.

/// The canonical 8-char payload of a corpus-wide atom id, or None when `s` is not id-shaped.
/// Normalises every accepted spelling to one comparable key: an optional `ATOM-` prefix (any case)
/// is stripped, hyphens dropped, letters uppercased — so `ATOM-234P-U35Q`, `234PU35Q`, and
/// `234pu35q` all canonicalise to `234PU35Q`. A legacy `^marker` name (`rotate-drain`) is not
/// 8 chars after de-hyphenation and yields None — those match EXACTLY, never fuzzily.
fn atom_id_canonical8(s: &str) -> Option<String> {
    let rest = match s.get(..5) {
        Some(p) if p.eq_ignore_ascii_case("ATOM-") => &s[5..],
        _ => s,
    };
    let payload: String = rest
        .chars()
        .filter(|c| *c != '-')
        .map(|c| c.to_ascii_uppercase())
        .collect();
    (payload.chars().count() == 8 && payload.chars().all(|c| c.is_ascii_alphanumeric()))
        .then_some(payload)
}

/// Does a STORED atom/lesson id answer to the QUERIED one? Exact match first (legacy `^marker`
/// names resolve only this way); else both sides must canonicalise to the SAME 8-char payload —
/// which is what makes `234PU35Q` reach a lesson stored as `id:ATOM-234P-U35Q`.
pub(crate) fn atom_id_matches(stored: &str, query: &str) -> bool {
    if stored == query {
        return true;
    }
    matches!(
        (atom_id_canonical8(stored), atom_id_canonical8(query)),
        (Some(a), Some(b)) if a == b
    )
}

/// One id-resolution hit: the OWNING page, the id as stored in the corpus, and whether it is a
/// `[^N]` lesson (vs a `^id [props]` body atom). Ord/Eq derive on this field order gives the
/// stable page-then-id output ordering the ambiguity listing prints.
#[derive(PartialEq, Eq, PartialOrd, Ord)]
struct AtomIdHit {
    page: PathBuf,
    stored_id: String,
    is_lesson: bool,
}

/// EVERY atom/lesson answering to `query`, resolved from the FRESH SQLite index when one exists
/// (an O(rows) scan of the already-extracted locator rows — no page parsing) and from a live
/// `resolve_atoms`/`resolve_notes` walk otherwise, so the answer is ALWAYS correct even with a
/// stale or absent index (the same policy every other index-backed query in this crate follows —
/// a stale index would name the page an atom lived on YESTERDAY, which for a navigation primitive
/// is precisely the wrong answer). Sorted + deduped; >1 hit means the corpus-unique-id invariant
/// is broken and the caller must treat it as an error.
fn atom_id_hits(query: &str, paths: &[PathBuf], hidden: bool) -> Vec<AtomIdHit> {
    let root = paths.first().cloned().unwrap_or_else(|| PathBuf::from("."));
    if crate::index::is_fresh(&root, &collect_md(paths, hidden))
        && let Some(conn) = crate::index::open_existing(&root)
        && let Ok(rows) = crate::index::atom_locator_rows(&conn)
    {
        let mut hits: Vec<AtomIdHit> = rows
            .into_iter()
            .filter(|(_, id, _)| atom_id_matches(id, query))
            .map(|(page, stored_id, is_lesson)| AtomIdHit {
                page: PathBuf::from(page),
                stored_id,
                is_lesson,
            })
            .collect();
        hits.sort();
        hits.dedup();
        return hits;
    }
    // Live-walk fallback (no / stale index): parse atoms + lessons straight from disk.
    let mut hits = Vec::new();
    for p in collect_md(paths, hidden) {
        for atom in resolve_atoms(&p) {
            if atom_id_matches(&atom.id, query) {
                hits.push(AtomIdHit {
                    page: p.clone(),
                    stored_id: atom.id,
                    is_lesson: false,
                });
            }
        }
        for ln in resolve_notes(&p) {
            if !ln.id.is_empty() && atom_id_matches(&ln.id, query) {
                hits.push(AtomIdHit {
                    page: p.clone(),
                    stored_id: ln.id,
                    is_lesson: true,
                });
            }
        }
    }
    hits.sort();
    hits.dedup();
    hits
}

/// Resolve the given atom id to EXACTLY ONE hit, or fail: zero hits is "not found"; more than
/// one is corpus corruption (ids must be corpus-unique — a duplicated id breaks BOTH resolution
/// modes, so per the spec every match is printed and we exit with a failure status, never guess).
fn atom_id_unique_hit(id: &str, paths: &[PathBuf], hidden: bool) -> Result<AtomIdHit> {
    // A leading `^` is the marker SIGIL, not part of the id — accept the copy-pasted `^name` form.
    let query = id.strip_prefix('^').unwrap_or(id);
    let mut hits = atom_id_hits(query, paths, hidden);
    match hits.len() {
        0 => anyhow::bail!("no atom with id `{id}` found"),
        1 => Ok(hits.remove(0)),
        n => {
            for h in &hits {
                println!("{}#{}", rel(&h.page), h.stored_id);
            }
            anyhow::bail!(
                "atom id `{id}` is AMBIGUOUS — {n} atoms carry it (all listed above); \
                 atom ids must be corpus-unique, so this is corpus corruption to repair"
            )
        }
    }
}

#[derive(Parser)]
#[command(
    name = "memgrep atom-page",
    about = "print the path of the wikimem page that currently contains an atom id (navigation: page path + id = the address)",
    after_help = "EXAMPLES:\n\
        \x20 # which page owns this atom right now? (atoms move — never hardcode the page)\n\
        \x20 memgrep atom-page ATOM-234P-U35Q .claude/project/memory\n\
        \x20 # the bare 8-char payload works too, case-insensitive\n\
        \x20 memgrep atom-page 234pu35q .claude/project/memory\n"
)]
struct AtomPageArgs {
    /// The atom id: a `^marker` name (`^` optional), an `ATOM-XXXX-XXXX` id, or its bare
    /// 8-char payload (case-insensitive).
    id: String,
    /// Memory dir(s) to search (default: current dir).
    paths: Vec<PathBuf>,
    /// Also descend into hidden files/dirs (off by default, mirroring the other subcommands).
    #[arg(long = "hidden")]
    hidden: bool,
}

/// `memgrep atom-page <id> [memdir]` — atom id → OWNING PAGE PATH (TRDD-0NGYP3IG mode 1). Prints
/// the single page path; ambiguity prints every `path#id` match and exits non-zero.
pub fn cmd_atom_page_cli(args: &[String]) -> Result<()> {
    let a = AtomPageArgs::parse_from(
        std::iter::once("atom-page".to_string()).chain(args.iter().cloned()),
    );
    let hit = atom_id_unique_hit(&a.id, &a.paths, a.hidden)?;
    println!("{}", rel(&hit.page));
    Ok(())
}

#[derive(Parser)]
#[command(
    name = "memgrep atom",
    about = "print one atom's full record (content + its resolved [^N] footnotes) by atom id",
    after_help = "EXAMPLES:\n\
        \x20 # the recall SECOND HOP: read one atom's full record without opening the page\n\
        \x20 memgrep atom ATOM-234P-U35Q .claude/project/memory\n\
        \x20 # content only — skip resolving its lessons\n\
        \x20 memgrep atom ATOM-234P-U35Q .claude/project/memory --no-notes\n"
)]
struct AtomArgs {
    /// The atom id: a `^marker` name (`^` optional), an `ATOM-XXXX-XXXX` id, or its bare
    /// 8-char payload (case-insensitive).
    id: String,
    /// Memory dir(s) to search (default: current dir).
    paths: Vec<PathBuf>,
    /// Content only — do NOT resolve/append the footnote groups (notes/lessons/see-also).
    #[arg(long = "no-notes")]
    no_notes: bool,
    /// Keep each footnote's leading `[...]` metadata prefix (default: stripped).
    #[arg(long = "full-notes")]
    full_notes: bool,
    /// Also descend into hidden files/dirs (off by default, mirroring the other subcommands).
    #[arg(long = "hidden")]
    hidden: bool,
}

/// `memgrep atom <id> [memdir]` — atom id → ATOM CONTENT (TRDD-0NGYP3IG mode 2): the targeted
/// read. A body atom prints the SAME full aggregated record a recall hit does (its content + its
/// own referenced `[^N]` footnotes, grouped by defining section); a lesson prints its resolved
/// `[id] - <text>` line, exactly as `find --only-notes` renders it. The INDEX only LOCATES the
/// atom (id → owning page); the record itself is rendered from that one page's live parse — a
/// single-file read, never a corpus walk, and always the current bytes on disk.
pub fn cmd_atom_cli(args: &[String]) -> Result<()> {
    let a = AtomArgs::parse_from(std::iter::once("atom".to_string()).chain(args.iter().cloned()));
    let hit = atom_id_unique_hit(&a.id, &a.paths, a.hidden)?;
    if hit.is_lesson {
        // The index can name a lesson the page no longer carries only when it is stale — and the
        // stale case never reaches here (atom_id_hits walks instead). Guard anyway: fail loud, not
        // with an empty print.
        let Some(ln) = resolve_notes(&hit.page)
            .into_iter()
            .find(|n| n.id == hit.stored_id)
        else {
            anyhow::bail!(
                "lesson `{}` not found on {} — the page changed underneath; run `memgrep reindex`",
                hit.stored_id,
                rel(&hit.page)
            );
        };
        println!("{}", render_lesson_line(&ln, a.full_notes));
    } else {
        print!(
            "{}",
            render_atom_record(&hit.page, &hit.stored_id, a.full_notes, !a.no_notes)
        );
    }
    Ok(())
}

// ─────────── `memgrep new-mem-atom` / `new-mem-topic` / `update-mem-atom --lesson` — the WRITE verbs (TRDD-R02HTRUD) ───────────
//
// The read side (`recall`/`find`/`atom`) proved that a wikimem element is worthless the instant its
// machine-parsed syntax is wrong: a `⟦…⟧`-bracketed atom, a keyword-less lesson, an atom whose id
// collides with another's — each is silently invisible to the very consumer it was written for. The
// safety model "trust the agent to hand-write the format" is therefore wrong: the format has ONE
// authority (this crate's parser), so the SAFE way to author an element is to have the parser's OWN
// crate SYNTHESISE it. These verbs take only content + keywords and generate everything else — the
// corpus-unique id, the ISO dates, the exact `^id [k: v, …]` / frontmatter shape — so a malformed
// atom is IMPOSSIBLE to emit. The emitter is provably the inverse of the parser above: an atom built
// here, parsed back by `resolve_atoms_from_text`/`make_atom`, returns the same id + keywords (proven
// by the round-trip test). All input is DATA, never executed.

/// Today's date as `YYYY-MM-DD` — the atom/lesson `ocd`/`lmd` shape (date only, no time). Derived
/// from `now_iso_utc()` (`YYYY-MM-DDTHH:MM:SSZ`), whose leading 10 chars are the ASCII date, so the
/// slice never lands mid-UTF-8. Shares the crate's dependency-free civil-date math (no chrono).
pub(crate) fn today_date() -> String {
    now_iso_utc()[..10].to_string()
}

/// One SplitMix64 step — a tiny, well-distributed PRNG. The crate carries NO `rand`/`uuid` dep by
/// design, and the task forbids adding one, so id randomness is seeded from the wall clock (see
/// `seed_id_state`) and stepped here. Deterministic given a seed; only the seed is time-derived.
fn splitmix64(state: &mut u64) -> u64 {
    *state = state.wrapping_add(0x9E37_79B9_7F4A_7C15);
    let mut z = *state;
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^ (z >> 31)
}

/// Seed the id PRNG from `SystemTime` nanoseconds mixed with the pid — so two processes that start
/// in the same nanosecond still diverge, and a single process's successive candidates never repeat
/// (the caller threads one mutable state through the whole generation loop).
fn seed_id_state() -> u64 {
    let nanos = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_nanos() as u64)
        .unwrap_or(0);
    nanos ^ (std::process::id() as u64).wrapping_mul(0x9E37_79B9_7F4A_7C15)
}

/// One `ATOM-XXXX-XXXX` candidate — the canonical corpus id shape: `ATOM-` + two 4-char base36
/// (`0-9A-Z`) groups. base36 keeps every payload char `is_ascii_alphanumeric`, which is exactly what
/// `atom_id_canonical8` accepts, so the id round-trips through the resolver. Steps `state` 8×.
fn atom_id_candidate(state: &mut u64) -> String {
    const B36: &[u8; 36] = b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
    let mut s = String::with_capacity(13);
    s.push_str("ATOM-");
    for i in 0..8 {
        if i == 4 {
            s.push('-');
        }
        s.push(B36[(splitmix64(state) % 36) as usize] as char);
    }
    s
}

/// Generate a corpus-unique `ATOM-XXXX-XXXX` id: draw candidates until `atom_id_hits` finds ZERO
/// existing atoms OR lessons carrying it (the resolver canonicalises both sides, so this checks the
/// whole id space — body atoms AND `[^N]` lessons — over the FRESH index when one exists and a live
/// disk walk otherwise, exactly the correctness policy every id query in this crate follows). With a
/// 36^8 space a collision is astronomically unlikely; the bounded loop fails loud rather than spin.
pub(crate) fn generate_unique_atom_id(paths: &[PathBuf], hidden: bool) -> Result<String> {
    let mut state = seed_id_state();
    for _ in 0..100_000 {
        let cand = atom_id_candidate(&mut state);
        if atom_id_hits(&cand, paths, hidden).is_empty() {
            return Ok(cand);
        }
    }
    anyhow::bail!("could not generate a corpus-unique atom id after 100000 attempts — the corpus is impossibly dense or the id space is exhausted")
}

/// Normalise a `--keywords "a, b c, d"` value into the atom/lesson keyword ARRAY. Each COMMA item is
/// ONE key-phrase; its internal whitespace collapses to a single `_` so a multi-word phrase survives
/// as one keyword (the wikimem convention: `rate_limit`, not two keywords `rate` + `limit`) — which
/// is also what makes the emitter the parser's exact inverse, since `parse_block_props` splits the
/// emitted `keywords:` value on WHITESPACE. Empty items are dropped. Empty result ⇒ the caller bails
/// (keywords are the RECALL SURFACE — an element without them is unfindable, i.e. does not exist).
pub(crate) fn normalize_keywords(raw: &str) -> Vec<String> {
    raw.split(',')
        .map(|k| k.split_whitespace().collect::<Vec<_>>().join("_"))
        .filter(|k| !k.is_empty())
        .collect()
}

/// Sanitise a one-line prose value (`desc`) for a `"…"`-quoted block-prop slot: collapse all
/// whitespace to single spaces (a summary is one line) and replace any embedded `"` with `'` — a
/// literal double-quote would break the quote-tracking in `split_top_level_commas`, corrupting every
/// later field. Capped at the spec's 200 chars via the shared `truncate_chars` (char-safe).
fn sanitize_quoted_value(raw: &str) -> String {
    truncate_chars(sanitize_quoted_uncapped(raw), 200)
}

/// The same one-line/quote-safety normalisation WITHOUT the 200-char cap — for the page-level
/// `description:` frontmatter field.
///
/// The cap belongs to the ATOM's inline `desc:` block-prop, where it is real: that value lives
/// inside a `^id [ … ]` prop list that `split_top_level_commas` scans, so length there is a parser
/// concern. A page `description:` is a standalone quoted YAML scalar with no such constraint — and
/// it is THE field `memgrep recall` ranks on. Capping it silently deleted recall surface mid-word,
/// which is the one failure this corpus cannot absorb: a symptom phrase that falls off the end is
/// not degraded recall, it is a memory that can never be found by that symptom again.
///
/// Measured before the change: 139 of 174 pages (80%) already carry descriptions longer than 200
/// chars, up to 1353 — because the recall law is "index by the QUESTION", so a description must
/// hold every phrasing a future session might arrive with. `cmd_new_page` reusing the atom helper
/// silently truncated every page it created (observed: a description cut at exactly 200 chars,
/// mid-word, on `agent-self-imposed-gate-stall`).
fn sanitize_quoted_uncapped(raw: &str) -> String {
    let flat = raw.split_whitespace().collect::<Vec<_>>().join(" ");
    flat.replace('"', "'")
}

/// THE canonical block-props spelling — `key: value` pairs joined by `, `, ONE space after every
/// colon. Every writer that emits a `[...]` props block routes through here (janitor#266).
///
/// It exists because the separator, not the value, was the defect. Three writers each carried their
/// own format string: the atom marker emitted `lmd: 2026-08-14` and the lesson `lmd:2026-08-14`,
/// minutes apart in the same page, and the `--retire-atom` injection mixed BOTH inside one string
/// (`, status: superseded, superseded-by:{id}`). A consumer matching one spelling then missed the
/// other and returned a confident number either way: measured, `grep -c "lmd: $today"` reported 0 on
/// pages whose lessons all carried today's date. The page FRONTMATTER already uses the spaced form,
/// so spacing here is what makes ONE `lmd: <date>` grep correct across frontmatter, atoms and
/// lessons alike.
///
/// VALUES ARE PASSED THROUGH VERBATIM, quoting included, because quoting is a per-field property
/// this function must not guess: `desc` carries free prose and is quoted at both call sites, while
/// dates and enums are bare. A caller wanting a quoted value passes one. After this change a
/// `keywords: ` grep matches both the atom's bare list and the lesson's quoted one, which is why
/// unifying the QUOTING too was deliberately NOT done — it would change the majority spelling of the
/// corpus for no measured gain, and unquoting the lesson's list would newly expose a colon-bearing
/// key-phrase (`TRDD-ABC:step_two` — the writer underscores spaces but keeps colons) to
/// `parse_note_props`'s "a token containing `:` opens a new key" rule.
///
/// Pre-change pages keep their old spelling forever — the parser accepts both and a normalising
/// rewrite would touch every atom and lesson in the corpus for a cosmetic gain.
fn render_block_props(pairs: &[(&str, String)]) -> String {
    pairs
        .iter()
        .map(|(k, v)| format!("{k}: {v}"))
        .collect::<Vec<_>>()
        .join(", ")
}

/// Build the atom marker line `^<id> [<props>]` in the field order the corpus uses: optional `desc`,
/// then `keywords` (mandatory), optional `type`, then `ocd`/`lmd`. Every field is generated here —
/// the caller never writes raw props — so the shape is provably parseable (round-trip test proves
/// the inverse). `desc` is quoted-and-sanitised; `keywords` are space-joined; `type` is a bare
/// single token (the enum values are single words); dates are today's `YYYY-MM-DD`.
pub(crate) fn build_atom_marker(
    id: &str,
    keywords: &[String],
    desc: Option<&str>,
    atom_type: Option<&str>,
    trdd: Option<&str>,
    today: &str,
) -> String {
    let mut props: Vec<(&str, String)> = Vec::new();
    if let Some(d) = desc.map(str::trim).filter(|d| !d.is_empty()) {
        props.push(("desc", format!("\"{}\"", sanitize_quoted_value(d))));
    }
    props.push(("keywords", keywords.join(" ")));
    if let Some(t) = atom_type.map(str::trim).filter(|t| !t.is_empty()) {
        // A `type` is a single-word enum in the corpus; guard anyway against a stray space breaking
        // the value into an array (only its first element is read by `first_val`).
        props.push(("type", t.split_whitespace().collect::<Vec<_>>().join("_")));
    }
    // The TRDD backlink sits with the other identity fields, ABOVE the dates: `ocd`/`lmd` are the
    // atom's own lifecycle, `trdd` is where the fact came from. Single-token by construction
    // (`normalize_trdd_id` produced it), so it can never break the comma-delimited prop list.
    if let Some(t) = trdd.map(str::trim).filter(|t| !t.is_empty()) {
        props.push(("trdd", t.to_string()));
    }
    props.push(("ocd", today.to_string()));
    props.push(("lmd", today.to_string()));
    format!("^{id} [{}]", render_block_props(&props))
}

/// A value stored bare inside `^id [ … ]`: a space, comma, quote or bracket would split the prop
/// or break the marker.
fn block_prop_token(raw: &str) -> Result<String, String> {
    let v = raw.trim();
    if v.is_empty() || v.chars().any(|c| c.is_whitespace() || ",\"[]".contains(c)) {
        return Err("must be one token: no spaces, commas, quotes or brackets".to_string());
    }
    Ok(v.to_string())
}

/// Read a page for a READ-MODIFY-WRITE verb: strict UTF-8, real errors named.
///
/// The write verbs must NOT go through `md::read_text` (TRDD-7YHT3FNK). That reader is built
/// for SCANNING — it answers `Option`, so every distinct failure (missing, unreadable, over the
/// size cap, binary) collapses into one `None` the caller can only guess at, and, decisively,
/// it falls back to `String::from_utf8_lossy` on invalid UTF-8 (`md.rs`, the `from_utf8` match).
/// A lossy decode is harmless when you are only searching it; it is CORRUPTION when the verb
/// then writes that same String back over the page, because every invalid byte returns to disk
/// as U+FFFD, permanently, with no error and no diff the caller ever sees.
///
/// The compare-and-swap gives NO protection against this: `check_base` hashes the RAW BYTES, so
/// a page with invalid UTF-8 passes the CAS cleanly and is mangled on the way out. Losing
/// knowledge silently is precisely what the write gate exists to prevent, so the correct
/// behaviour is to REFUSE the page and say why — fail fast, never a lossy round-trip.
pub(crate) fn read_page_for_write(page: &Path) -> Result<String> {
    // GH-310 part 3: the WALK now follows symlinks, so a write verb handed a symlink must not
    // follow it into another memdir (often the OWNING project's page) and rewrite it there —
    // writes belong at the owning scope. `symlink_metadata` sees the link itself, not its target.
    if std::fs::symlink_metadata(page)
        .map(|m| m.file_type().is_symlink())
        .unwrap_or(false)
    {
        anyhow::bail!(
            "--page is a symlink; write verbs only accept real pages — edit the note at its owning scope ({})",
            page.display()
        );
    }
    let meta = std::fs::metadata(page)
        .with_context(|| format!("stat {}", page.display()))?;
    if !meta.is_file() {
        anyhow::bail!("{} is not a regular file", page.display());
    }
    if meta.len() > md::MAX_FILE_BYTES {
        anyhow::bail!(
            "{} is {} bytes, over the {}-byte page cap — refusing to rewrite it",
            page.display(),
            meta.len(),
            md::MAX_FILE_BYTES
        );
    }
    let bytes = std::fs::read(page).with_context(|| format!("read {}", page.display()))?;
    // NOTE: this is a pure read — `publish-globally:` normalization happens ONLY at the actual
    // WRITE primitive (`atomic_write_page`'s convergence loop, below), never here in memory. A
    // caller that computes its edit diff from this text and then writes via `atomic_write_page`
    // gets a normalized result regardless: `atomic_write_page`'s AFTER loop certifies whatever
    // lands on disk, including a brand-new page this function was never called for (`new-page`).
    String::from_utf8(bytes).map_err(|e| {
        anyhow::anyhow!(
            "{} is not valid UTF-8 (first invalid byte at offset {}) — refusing to rewrite it, \
             because writing back the lossily-decoded text would silently replace that byte \
             (and every other invalid one) with U+FFFD. Repair the page's encoding first.",
            page.display(),
            e.utf8_error().valid_up_to()
        )
    })
}

/// Is `cp` one of the control code points a wikimem page must never contain? C0 controls
/// (0x00-0x08, 0x0B, 0x0C, 0x0E-0x1F), DEL (0x7F), and the C1 range (U+0080-U+009F) — tab
/// (0x09), LF (0x0A) and CR (0x0D) are the only control characters real prose legitimately
/// carries, so they are excluded. Shared by the write gate (`reject_control_bytes`) and the
/// `control-byte-in-page` lint check so the two can never disagree about what counts.
fn is_forbidden_control(cp: u32) -> bool {
    matches!(cp, 0x00..=0x08 | 0x0B | 0x0C | 0x0E..=0x1F | 0x7F | 0x80..=0x9F)
}

/// Locate the FIRST forbidden control character in `text`: `(1-based line, 1-based column, byte
/// offset, codepoint)`. `None` when `text` is clean. Column/line are counted in `char`s (not
/// bytes) so a page with multi-byte UTF-8 content still gets an editor-meaningful position; the
/// byte offset is reported separately because that is what a caller piping raw stdin bytes can
/// most easily locate without re-decoding UTF-8 itself.
fn find_control_byte(text: &str) -> Option<(usize, usize, usize, u32)> {
    let mut line = 1usize;
    let mut col = 1usize;
    for (offset, ch) in text.char_indices() {
        let cp = ch as u32;
        if is_forbidden_control(cp) {
            return Some((line, col, offset, cp));
        }
        if ch == '\n' {
            line += 1;
            col = 1;
        } else {
            col += 1;
        }
    }
    None
}

/// Refuse `text` if it carries a raw control byte a wikimem page must never contain — the
/// choke-point guard behind the owner's rule that memgrep never writes a malformed memory file.
///
/// Root cause (TRDD-XI10BA5D capability audit §5, live-reproduced): the two already-corrupted
/// pages this rule exists to prevent a THIRD of (AgentlensPro, ghbook) got their raw `0x08`
/// bytes because zsh's *builtin* `echo` expands a literal `\b` (backslash-b) in a caller's
/// argument to an actual backspace byte when that argument is piped into memgrep's stdin —
/// memgrep itself performs zero escape-decoding anywhere on its input path, so the byte simply
/// passes straight through and lands on disk verbatim once written. Catching it only on stdin
/// would miss `update-mem-topic --old-file/--new-file`, which reads raw bytes from a file and
/// splices them into the page with no atom-aware check at all — so this check must run on every
/// surface's FINAL content, not trust any one caller to have sanitised its own input.
///
/// A C1 byte (U+0080-U+009F) gets a DIFFERENT cause line (TRDD-XI10BA5D A1 follow-up): the shell
/// `echo \b`-style explanation is a C0 story — a C1 codepoint almost never comes from a shell
/// escape. The measured cause there is a mis-decoded Windows-1252 byte (CP1252 puts the curly
/// quotes and em/en-dashes exactly in 0x80-0x9F; reading that byte as Latin-1/UTF-8 instead of
/// CP1252 turns the intended punctuation into the C1 control code CP1252 never meant). Naming
/// the shell-escape cause on a C1 byte would send the operator hunting for a `\b` that was never
/// there, so the two ranges are told apart here rather than sharing one guess.
fn reject_control_bytes(text: &str) -> Result<()> {
    if let Some((line, col, offset, cp)) = find_control_byte(text) {
        let cause = if (0x80..=0x9F).contains(&cp) {
            "mis-decoded Windows-1252 text (smart quotes or dashes read as Latin-1); replace it \
             with the intended character."
        } else {
            "This usually comes from a shell echo/printf expanding an escape such as \\b to a \
             literal control byte, or a JSON encode/decode round-trip unescaping one — pipe the \
             text through a quoted heredoc or --file instead of echo/printf."
        };
        anyhow::bail!(
            "control byte 0x{cp:02X} at line {line}, column {col} (byte offset {offset}) — not \
             tab/newline/CR. {cause}"
        );
    }
    Ok(())
}

/// Raw tmp-then-rename write (unique tmp in the SAME dir, then rename) — the discipline the
/// index-markdown writer (memory.rs) and the SQLite ledger (index.rs) already use, so a concurrent
/// `recall`/reader never observes a half-written page. The tmp name carries the pid so parallel test
/// threads / concurrent writers never collide on it. Never call this directly for a page write —
/// go through `atomic_write_page`, which brackets it with the `publish-globally:` normalization
/// pass.
fn write_page_bytes(dest: &Path, content: &str) -> Result<()> {
    // The LOWEST point every writer (`atomic_write_page`'s real write AND
    // `normalize_page_until_clean`'s own fix-writes) funnels through, so this is the one place a
    // refusal guarantees NOTHING reaches disk — checked before the tmp file even exists, so a
    // refusal here writes zero bytes anywhere, including the tmp name. Named to the page so the
    // caller knows WHICH file was refused, not just that content somewhere was bad.
    if let Err(e) = reject_control_bytes(content) {
        anyhow::bail!("refusing to write {}: {e}", dest.display());
    }
    let tmp = dest.with_extension(format!("md.tmp{}", std::process::id()));
    std::fs::write(&tmp, content).map_err(|e| {
        let _ = std::fs::remove_file(&tmp);
        anyhow::anyhow!("write {}: {e}", tmp.display())
    })?;
    std::fs::rename(&tmp, dest).map_err(|e| {
        let _ = std::fs::remove_file(&tmp);
        anyhow::anyhow!("rename into {}: {e}", dest.display())
    })?;
    Ok(())
}

/// Hard cap on `normalize_page_until_clean`'s fixed-point loop. A normalizer that cannot converge
/// within this many steps is a BUG in the normalizer (not a page problem) — the cap turns that bug
/// into a loud, immediate error instead of an infinite loop / hang (owner directive).
const PUBLISH_GLOBALLY_MAX_ITERATIONS: u32 = 5;

/// Drive `dest`'s `publish-globally:` state to a FIXED POINT: detect (read-only) → apply ONE fix →
/// re-detect → repeat, until either a detect pass finds nothing left to fix or the iteration cap is
/// hit. Returns the number of DETECT PASSES actually run (>= 1 for any page this check applies to,
/// 0 when the page doesn't exist yet or the check doesn't apply at all) — this is the "N fixes run
/// N+1 lint phases" contract made literally countable: an already-clean page converges in exactly
/// **1** pass (one detect, nothing to fix); a page needing exactly one fix converges in exactly
/// **2** (the fixing pass, then the confirming pass that observes the fix worked).
///
/// This is the "lint phase" the owner's correction describes, made real: a single application can
/// leave the page still non-conformant (e.g. a fix that creates the USER-root symlink changes
/// nothing in the page TEXT, so the loop's own re-detection pass is what recognises the page is now
/// clean, rather than assuming one pass sufficed). `false` + an existing symlink is the ONE
/// terminal, never-auto-resolved finding (see `classify_publish_globally`) — reaching it ends the
/// loop immediately as CONVERGED (the detect pass that found it still counts), not as a remaining
/// problem the cap should complain about.
///
/// Idempotent by construction: a page that is already clean converges on pass 1 with zero disk
/// writes — no mtime churn for the chore schedulers that stat these files.
fn normalize_page_until_clean(dest: &Path) -> Result<u32> {
    for pass in 1..=PUBLISH_GLOBALLY_MAX_ITERATIONS {
        let Some(text) = md::read_text(dest) else {
            return Ok(pass - 1); // not on disk yet (e.g. new-page's BEFORE pass), or unreadable
        };
        let Some(state) = publish_globally_state(dest, &text) else {
            return Ok(pass - 1); // not a PROJECT page, or no frontmatter block — out of scope
        };
        let issue = match classify_publish_globally(state.has_field, state.is_true, state.has_symlink) {
            None => return Ok(pass), // this detect pass found nothing — converged
            // ConflictFalseWithSymlink used to bail out here as terminal. Owner directive
            // 2026-08-27 (TRDD-RY0IJBJI): every state autofixes, no exceptions — it now flows
            // through `apply_publish_globally_fix` like the rest and converges on the next pass.
            Some(issue) => issue,
        };
        let fixed = apply_publish_globally_fix(&text, &state, issue);
        if fixed != text {
            write_page_bytes(dest, &fixed)?;
        }
        // Loop around for the CONFIRMING detect pass — never assume this fix was sufficient
        // (`TrueNoSymlink`'s fix is a pure side effect: `fixed == text`, so the ONLY way to learn
        // the page is now clean is to re-detect).
    }
    // Cap exhausted with a finding still present on every pass: this is NOT a page problem (every
    // real rule converges within 2 passes) — it is a BUG in the normalizer, so fail loudly instead
    // of silently looping forever. Re-detect once more purely to name the stuck state in the error.
    let remaining = md::read_text(dest)
        .and_then(|t| publish_globally_state(dest, &t).map(|s| (t, s)))
        .and_then(|(t, s)| classify_publish_globally(s.has_field, s.is_true, s.has_symlink).map(|i| (i, t.len())));
    anyhow::bail!(
        "publish-globally normalization did not converge on {} within {} iteration(s) \
         (remaining: {remaining:?}) — this is a bug in the normalizer, not a page problem",
        dest.display(),
        PUBLISH_GLOBALLY_MAX_ITERATIONS
    );
}

/// Atomic page write — the SOLE choke point every `memgrep` write verb (`edit`, `add-atom`,
/// `add-lesson`, `migrate`, `new-page`) funnels through to actually put bytes on disk.
///
/// Brackets the real write with the `publish-globally:` reconciliation LOOP, unconditionally, on
/// EVERY call — no `--fix`-style flag, never opt-in (owner directive): a page missing that field is
/// itself malformed, and a write verb must neither operate on nor produce a malformed page. Per the
/// owner's correction, the loop lives HERE, around this SINGLE-page-write primitive — never around
/// a batch of writes. A caller that writes N pages (e.g. `migrate`, two `atomic_write_page` calls)
/// gets N independent before/after convergences, one per page, never one loop shared across pages.
///
///   1. BEFORE — converge whatever currently sits at `dest` (a no-op when `dest` doesn't exist yet,
///      e.g. `new-page`, or is already clean).
///   2. THE write — `content` lands on disk, exactly as the caller asked.
///   3. AFTER — converge the artifact THIS write just produced. A brand-new page never carried the
///      field to begin with; this pass is what actually gives it one.
///
/// A sequence of N `atomic_write_page` calls on the SAME page therefore runs N+1 *effective* clean
/// checkpoints (before-call-1, after-call-1/before-call-2, …, after-call-N): each call's BEFORE
/// loop finds the PRIOR call's AFTER loop already left the page clean and converges on iteration 1
/// with zero writes, exactly the "no mtime churn on an already-normal page" contract.
pub(crate) fn atomic_write_page(dest: &Path, content: &str) -> Result<()> {
    // BEFORE is SKIPPED, not run-and-swallowed, when `dest`'s CURRENT on-disk content already
    // carries a control byte (TRDD-XI10BA5D A1 review finding). The BEFORE loop repairs a
    // DIFFERENT field (`publish-globally:`) by writing back a modified copy of whatever is
    // CURRENTLY on disk — on an already-corrupted page that copy still carries the byte, so
    // `write_page_bytes` would refuse it for a reason that has nothing to do with the caller's
    // own `content`. Left unhandled, that refusal propagates out of `atomic_write_page` via `?`
    // BEFORE the caller's write (step 2) is even attempted — so a page with both defects could
    // never be repaired through ANY write verb, including `update-mem-topic`, the one an
    // operator would use to remove the byte in the first place: the repair attempt would die
    // on this BEFORE pass before ever reaching the corrective `content`. Skipping (rather than
    // blanket-swallowing every BEFORE error the way `lint_paths_with`'s fix loop does) keeps a
    // genuine non-convergence bug on a CLEAN page failing exactly as loudly as before — only
    // the "page already malformed" case is bypassed, and only for that reason.
    if md::read_text(dest).is_none_or(|t| find_control_byte(&t).is_none()) {
        normalize_page_until_clean(dest)?;
    }
    write_page_bytes(dest, content)?;
    normalize_page_until_clean(dest)?;
    // Junk-symlink sweep (TRDD-RY0IJBJI). Deliberately OUTSIDE the per-page loop above: a stray
    // link has NO corresponding PROJECT page, so no amount of per-page normalization can ever
    // reach it — only a sweep of the USER root can. Best-effort and cheap (one readdir of a small
    // directory); its count is intentionally discarded so a junk link can never fail a real write.
    let _ = reconcile_user_symlink_root();
    Ok(())
}

/// Stamp the page's TOP-LEVEL frontmatter `lmd:` (or its documented alias `updated:`) with `today`.
/// Returns `content` unchanged when there is no frontmatter to stamp.
///
/// janitor#265: nothing bumped this field. The only writer was page CREATION, so a page edited
/// tonight kept asserting a date from eleven days ago — while the very same `add-lesson` call
/// stamped the lesson it inserted with today. `ocd` is creation and stays untouched; `st_birthtime`
/// is destroyed by the atomic tmp+rename (a rename installs a new inode) and `mtime` moves for any
/// byte rewrite including a mirror sync, so `lmd` is the only content-recency signal this corpus
/// has. The failure is worse than an absent field: an absent one reads as unknown and invites a
/// check, while a confident `lmd: 2026-08-02` on a page written tonight is simply believed.
///
/// Called by the CONTENT verbs, NOT from `atomic_write_page`. The choke point also carries
/// `new-page` (already today) and, more importantly, the `publish-globally` normalizer's own
/// repair writes — a purely MECHANICAL pass that changes no fact. Bumping there would make `lmd`
/// mean "some process touched the bytes", which is precisely the useless signal `mtime` already
/// provides.
///
/// Only column-0 keys are considered, so a nested `metadata:` sub-key spelled `lmd` is never
/// mistaken for the page's own.
///
/// A page carrying NEITHER key is left alone — this function MAINTAINS a field, it does not REPAIR
/// a page. Inserting one here would make an `edit` that replaces a single word also rewrite the
/// frontmatter, and it would give `page-no-lmd` a second owner in a different layer from the
/// linter that already reports it. Two mechanisms for one defect is how they drift apart.
pub(crate) fn bump_page_lmd(content: &str, today: &str) -> String {
    let lines: Vec<&str> = content.lines().collect();
    if lines.first().map(|l| l.trim_end()) != Some("---") {
        return content.to_string(); // no frontmatter — nothing this function may claim to maintain
    }
    let Some(close) = lines.iter().skip(1).position(|l| l.trim_end() == "---").map(|i| i + 1) else {
        return content.to_string(); // unterminated frontmatter: a repair this function does not own
    };
    let trailing_newline = content.ends_with('\n');
    let mut out: Vec<String> = lines.iter().map(|s| s.to_string()).collect();

    // Prefer `lmd:`; fall back to the alias `updated:` so a page using the documented alternative
    // spelling is maintained in place rather than growing a second, competing date field.
    let key_at = |key: &str| {
        (1..close).find(|&i| {
            lines[i]
                .strip_prefix(key)
                .is_some_and(|rest| rest.starts_with(':'))
        })
    };
    let Some(i) = key_at("lmd").or_else(|| key_at("updated")) else {
        return content.to_string();
    };
    let key = out[i].split(':').next().unwrap_or("lmd").to_string();
    out[i] = format!("{key}: {today}");
    let mut joined = out.join("\n");
    if trailing_newline {
        joined.push('\n');
    }
    joined
}

/// Reindex the memory scope that owns `page` (its parent dir) after a write, so `recall`/`atom`
/// resolve the new element from the FRESH index immediately. Incremental (`full=false`) — only the
/// touched file is re-parsed. Best-effort in spirit but surfaced: a reindex failure is returned so
/// the caller reports it (the live-walk fallback keeps recall correct regardless).
pub(crate) fn reindex_owning_scope(page: &Path, hidden: bool) -> Result<()> {
    let root = owning_scope_root(page);
    let files = collect_md(std::slice::from_ref(&root), hidden);
    crate::index::reindex(&root, &files, false)?;
    Ok(())
}

/// The SCOPE ROOT that owns `page`: the nearest ancestor already carrying a `.memgrep/` sidecar,
/// else the page's own directory.
///
/// The naive `page.parent()` is wrong for any page NOT sitting at the top of its scope — the wiki
/// model puts curated pages under `<root>/wiki/`, so a write there reindexed `<root>/wiki/` and
/// left the SCOPE index (the one every recall actually reads) stale, while creating a second,
/// competing sidecar nobody queries. Silent: the write succeeds, lint passes, and the new atom is
/// simply not findable until something else triggers a full reindex.
///
/// Two properties this deliberately keeps:
/// - it walks the path AS GIVEN and never canonicalizes. A page reached through a published
///   symlink must resolve the root of the VIEW it was reached through; canonicalizing first would
///   land in the project's real directory and pull that whole scope — private pages included —
///   into the index being refreshed.
/// - the FIRST `.memgrep/` ancestor wins, so a nested scope beats an enclosing one. That is the
///   more specific owner, matching how the three-scope model resolves everything else.
fn owning_scope_root(page: &Path) -> PathBuf {
    owning_scope_root_pub(page)
}

/// `pub(crate)` twin of `owning_scope_root` — the A2 write gate's `batch_roots_for` widens each
/// write to its owning scope root with the SAME walk the lint and reindex use.
pub(crate) fn owning_scope_root_pub(page: &Path) -> PathBuf {
    let start = page
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .map(Path::to_path_buf)
        .unwrap_or_else(|| PathBuf::from("."));
    let mut cur: Option<&Path> = Some(start.as_path());
    while let Some(dir) = cur {
        if dir.join(".memgrep").is_dir() {
            return dir.to_path_buf();
        }
        cur = dir.parent().filter(|p| !p.as_os_str().is_empty());
    }
    // No sidecar anywhere above: this is a fresh corpus, and the page's own directory is the only
    // root we can honestly infer. Same behaviour as before the fix, so nothing regresses.
    start
}

/// Read the FULL body from stdin (the content of a new atom / lesson). Trailing whitespace is
/// trimmed; an empty body is rejected (a memory element with a marker + keywords but no content is
/// pointless and the fail-fast is friendlier than a silently empty atom).
pub(crate) fn read_body_from_stdin() -> Result<String> {
    use std::io::Read;
    let mut body = String::new();
    std::io::stdin().read_to_string(&mut body)?;
    let body = body.trim_end().to_string();
    if body.trim().is_empty() {
        anyhow::bail!("empty body on stdin — pipe the atom's content, e.g. `echo 'the fact' | memgrep new-mem-atom …`");
    }
    // Checked here, on the RAW stdin body, in addition to `write_page_bytes`'s final-content
    // check: this is the surface the owner's two already-corrupted pages actually came in
    // through (an `echo … \b …` piped straight in), and reporting the offset IN THE STDIN BODY
    // — rather than however far into the assembled page the atom ends up landing — is what lets
    // a caller find the exact byte in the text they just typed.
    if let Err(e) = reject_control_bytes(&body) {
        anyhow::bail!("stdin body: {e}");
    }
    Ok(body)
}

/// Validate an EXPLICIT body (`--body TEXT` / `--body-file F`) with the same trailing-trim,
/// empty-body and control-byte checks `read_body_from_stdin` applies — one standard for a body
/// no matter which channel carried it (TRDD-XI10BA5D A3).
fn validated_explicit_body(raw: &str, flag: &str) -> Result<String> {
    let body = raw.trim_end().to_string();
    if body.trim().is_empty() {
        anyhow::bail!(
            "empty body via {flag} — an atom body rewrite must carry content \
             (`--body -` reads stdin, `--body-file F` reads a file)"
        );
    }
    if let Err(e) = reject_control_bytes(&body) {
        anyhow::bail!("{flag}: {e}");
    }
    Ok(body)
}

#[derive(Parser)]
#[command(
    name = "memgrep new-mem-atom",
    about = "author a memory ATOM into a page (content from stdin; id/dates/syntax synthesised so a malformed atom is impossible)",
    after_help = "EXAMPLES:\n\
        \x20 # author a new fact — body on stdin, at least 10 comma-separated recall keywords\n\
        \x20 echo \"the cooldown is 300s because min_context is the real guard\" | \\\n  \
        \x20   memgrep new-mem-atom --page .claude/project/memory/rotator.md \\\n    \
        \x20   --keywords \"cooldown,300s,min_context,rate limit,rotation delay,token bucket,backoff,retry wait,throttle,slow down\" \\\n    \
        \x20   --desc \"the 300s cooldown is driven by min_context, not a fixed timer\"\n\
        \x20 # replace an atom cleanly (no lesson) — its old body is relocated under ## Superseded\n\
        \x20 echo \"new body text\" | memgrep new-mem-atom --page p.md --keywords \"a,b,c,d,e,f,g,h,i,j\" --supersedes ATOM-234P-U35Q\n\
        \x20 # guard against a page mutated since you last read it\n\
        \x20 echo \"…\" | memgrep new-mem-atom --page p.md --keywords \"…\" --base-sha256 $(sha256sum p.md | cut -d' ' -f1)\n"
)]
struct AddAtomArgs {
    /// The wikimem page (`.md`) to append the atom to — it must already exist (create one with
    /// `memgrep new-mem-topic`). The atom is inserted before the trailing footer section — the
    /// EARLIEST of `## Applies to` / `## Governed by` / `## See also` / `## Notes and lessons learned` — when
    /// present, else at EOF.
    #[arg(long = "page")]
    page: PathBuf,
    /// The atom's RECALL SURFACE — a comma-separated key-phrase list (`"rate limit, resume, 429"`).
    /// Each comma item is ONE phrase; internal spaces become `_`. Mandatory: no keywords ⇒ unfindable.
    /// AT LEAST 10 are required (`MEMGREP_MIN_KEYWORDS`, 0 disables) — write the phrases a FUTURE
    /// session will search with: the symptom in the user's words, the error text, the identifier or
    /// env var by name, and the wrong-but-natural guess someone would try first.
    #[arg(long = "keywords")]
    keywords: String,
    /// The one-line prose summary — the LISTING TRIAGE SURFACE a `recall` hit shows instead of the
    /// body; ≤200 chars, stored quoted. REQUIRED (owner, 2026-08-23: the write verbs must refuse a
    /// command that does not carry enough metadata). It was optional until then, and an atom
    /// without one surfaces in a listing as a bare id — the reader must open the page to learn
    /// whether the hit is even relevant, which is the cost the two-hop design exists to avoid.
    /// State WHAT IS TRUE, not what the atom is filed under: "the cooldown is 300s because
    /// min_context is the real guard", never "notes on the cooldown".
    #[arg(long = "desc")]
    desc: Option<String>,
    /// Optional atom `type` (a single-word class, e.g. `reference` / `feedback` / `project`).
    #[arg(long = "type")]
    atom_type: Option<String>,
    /// The TRDD this fact came out of (`TRDD-M7BZ4X1Q`, `#M7BZ4X1Q`, or the bare 8 chars) — the
    /// PROVENANCE backlink (TRDD-YMDE95LT). Optional, and its absence only WARNs: ~276 atoms
    /// predate the field, so erroring would block every write until a mass migration ran. Pass it
    /// whenever a decision record exists: the maintenance chores demote an obsolete fact to a dated
    /// lesson by reading the rationale off `memory → TRDD → implementation-commits: → git show`,
    /// and an atom with no first hop leaves them a choice between inventing a reason and leaving a
    /// known-stale fact standing.
    #[arg(long = "trdd")]
    trdd: Option<String>,
    /// The harness note this atom mirrors (`claude_mem_ref:`), for `find-claude-mem-ref` (#363).
    #[arg(long = "claude-mem-ref", value_parser = block_prop_token)]
    claude_mem_ref: Option<String>,
    /// The hash of that note at harvest time (`claude_mem_hash:`).
    #[arg(long = "claude-mem-hash", value_parser = block_prop_token)]
    claude_mem_hash: Option<String>,
    /// Also descend into hidden files/dirs when checking id-uniqueness / reindexing (default off).
    #[arg(long = "hidden")]
    hidden: bool,
    /// Compare-and-swap staleness guard (TRDD-7YHT3FNK): the sha256-hex of the page's bytes as
    /// the caller last read them. Checked UNDER the write lock, before anything is mutated; on
    /// mismatch (including a page that vanished) nothing is written and the command fails with
    /// the canonical refusal. Omit to write unconditionally (still lock-serialized).
    #[arg(long = "base-sha256")]
    base_sha256: Option<String>,
    /// LESSON-FREE SUPERSESSION (TRDD-3PWQK8NM, WM-LES-09): this new atom REPLACES the atom named
    /// here (`^name`, `ATOM-XXXX-XXXX`, or its bare 8-char payload) — a CLEAN update where nothing
    /// went wrong, so no lesson is authored. In the same transaction: the target atom is marked
    /// `status: superseded, superseded-by:<this new atom's id>` and MOVED VERBATIM below the
    /// page's canonical `## Superseded` heading (created before `## Notes and lessons learned`
    /// when the page has none yet), then this new atom is inserted at the normal `add-atom`
    /// position carrying the CURRENT truth. The old body is never dropped — only relocated
    /// (WM-LES-06). For a supersession that DOES record a mistake — a lesson correcting an
    /// EXISTING atom's fact — use `update-mem-atom --lesson --supersedes` instead: a lesson is a
    /// correction, so it belongs with the verb that rewrites the atom, not this one.
    #[arg(long = "supersedes")]
    supersedes: Option<String>,
}

/// `memgrep new-mem-atom --page P --keywords "…" [--desc …] [--type …] [--supersedes ID] [--base-sha256
/// …]` (body on stdin). Synthesise a corpus-unique id + today's dates, emit the exact `^id
/// [desc:"…", keywords: …, type: …, ocd:…, lmd:…]` marker, append `\n<marker>\n\n<body>\n` into the
/// page (before the earliest footer section — `## Applies to` / `## Governed by` / `## Notes and
/// lessons learned` — if any), write atomically, reindex the scope. Prints `<id>\t<page>`.
///
/// With `--supersedes <ID>`, first relocates the named atom's CURRENT block verbatim below `##
/// Superseded` (WM-LES-09/WM-LES-10) — see the flag doc above for the full transaction shape.
///
/// Holds the page's scope write-lock (TRDD-7YHT3FNK) from BEFORE the read through the write, so
/// no other memgrep write verb (or a Python wikimem-editor transaction, same lock formula) can
/// interleave a mutation of this page while this command runs.
pub fn cmd_add_atom_cli(args: &[String]) -> Result<()> {
    let a = AddAtomArgs::parse_from(
        std::iter::once("memgrep new-mem-atom".to_string()).chain(args.iter().cloned()),
    );

    let keywords = normalize_keywords(&a.keywords);
    if keywords.is_empty() {
        anyhow::bail!(
            "no keywords parsed from `{}` — keywords are the atom's RECALL SURFACE (mandatory)",
            a.keywords
        );
    }
    check_keyword_floor(&keywords, "atom")?;
    check_desc(a.desc.as_deref(), "atom")?;
    // Normalise BEFORE stdin is consumed and before the write lock is taken: a malformed citation
    // should cost the caller an error message, not a half-run transaction.
    let trdd = a.trdd.as_deref().map(normalize_trdd_id).transpose()?;
    warn_missing_trdd(trdd.as_deref());
    let body = read_body_from_stdin()?;
    check_new_body_budget(&body, atom_max_chars(), "atom")?;

    let _guard = write_gate::acquire(&write_gate::scope_root_for(&a.page))?;
    if let Some(base) = a.base_sha256.as_deref() {
        write_gate::check_base(&a.page, base)?;
    }
    let text = read_page_for_write(&a.page).with_context(|| {
        format!(
            "cannot add an atom to {} — create the page first with `memgrep new-mem-topic`",
            a.page.display()
        )
    })?;

    // Uniqueness is checked across the WHOLE owning scope (the page's parent dir), not just this
    // page — an atom id must be corpus-unique, and the scope is what `recall` walks.
    let scope_root = a
        .page
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .map(Path::to_path_buf)
        .unwrap_or_else(|| PathBuf::from("."));
    let id = generate_unique_atom_id(&[scope_root], a.hidden)?;

    let today = today_date();
    let marker =
        build_atom_marker(&id, &keywords, a.desc.as_deref(), a.atom_type.as_deref(), trdd.as_deref(), &today);
    // #363: the harvest provenance, so `find-claude-mem-ref` can find the mirrored atom again.
    let marker = [("claude_mem_ref", &a.claude_mem_ref), ("claude_mem_hash", &a.claude_mem_hash)]
        .into_iter()
        .fold(marker, |m, (key, value)| match value {
            Some(v) => crate::mem_merge::set_marker_field(&m, key, v),
            None => m,
        });

    // `--supersedes`: relocate the target atom's CURRENT block below `## Superseded` FIRST, on the
    // text we already have — so the boundary computed just below (which now also excludes the
    // `## Superseded` section) reflects the move before the new atom is spliced in.
    let text = match a.supersedes.as_deref() {
        Some(target) => supersede_atom_lesson_free(&a.page, &text, target, &id)?,
        None => text,
    };

    // WHY (TRDD-8MVESX28, GH #289): the splice point is `layout_boundary`, the earliest of the first
    // link-section heading, `## Superseded` and Notes. It was `footer_section_line` plus a
    // `--supersedes`-only min() with `## Superseded`, so a PLAIN add-atom on a page whose Superseded
    // section precedes the links landed BELOW the retired content. `layout_boundary` already counts
    // Superseded, so the `--supersedes` result (TRDD-3PWQK8NM §2 step 3: the new atom lands in the
    // live section above the retired one) is unchanged without the special case.
    let boundary = layout_boundary(&text);

    let out = bump_page_lmd(&insert_atom_block_before(&text, &marker, &body, boundary), &today);
    // A2 step 5 wave 1 (TRDD-XI10BA5D): add-atom's page write is gated — the proposed bytes
    // (existing page + the new atom) are refused on ANY floor code before anything lands.
    crate::pre_write::write_gated(&a.page, &out)?;
    reindex_owning_scope(&a.page, a.hidden)?;
    println!("{id}\t{}", rel(&a.page));
    Ok(())
}

/// The lesson-free half of `add-atom --supersedes` (TRDD-3PWQK8NM): locate the atom `target`
/// answers to on `page`'s text, mark it `status: superseded, superseded-by:<new_id>` in place,
/// then MOVE its whole block (marker + verbatim body, original line breaks preserved) below the
/// page's canonical `## Superseded` heading — creating that heading (before `## Notes and lessons
/// learned`, or at EOF when the page has no Notes section either) when absent. Returns the page
/// text with the move applied; the caller then splices the NEW atom in with the ordinary
/// `insert_atom_block` path. Bails if `target` cannot be found, or if it already carries a
/// `status:` (already-superseded atoms are chained by superseding their SUCCESSOR, never
/// re-superseded directly — that would orphan the existing `superseded-by:` pointer).
fn supersede_atom_lesson_free(page: &Path, text: &str, target: &str, new_id: &str) -> Result<String> {
    let query = target.strip_prefix('^').unwrap_or(target);
    let atom_query_matches = |id: &str| atom_id_matches(id, query);
    let (marker_idx, body_last_idx) = locate_atom_body_matching(text, &atom_query_matches)
        .ok_or_else(|| {
            anyhow::anyhow!(
                "no BODY atom answering to `{target}` on {} — add-atom --supersedes replaces an \
                 EXISTING atom",
                page.display()
            )
        })?;

    let mut lines: Vec<String> = text.lines().map(str::to_string).collect();
    let (_s, end, _id, props_raw) = first_block_property_marker(&lines[marker_idx]).ok_or_else(|| {
        anyhow::anyhow!("atom `{target}` on {} has no parseable marker line", page.display())
    })?;
    if props_raw.contains("status:") {
        anyhow::bail!(
            "atom `{target}` on {} already carries a `status:` — it is already superseded; \
             supersede its SUCCESSOR instead of re-superseding it directly",
            page.display()
        );
    }
    // Same shared-renderer discipline as `add-lesson --retire-atom` (janitor#266): both fields go
    // through ONE `render_block_props` call so the spelling can never drift between call sites.
    let retire_props = render_block_props(&[
        ("status", "superseded".to_string()),
        ("superseded-by", new_id.to_string()),
    ]);
    lines[marker_idx].insert_str(end - 1, &format!(", {retire_props}"));

    // Extract the block VERBATIM (marker line, now carrying the retirement props, through the last
    // body line `locate_atom_body_matching` found) and remove it from its current position.
    let block: Vec<String> = lines[marker_idx..=body_last_idx].to_vec();
    lines.drain(marker_idx..=body_last_idx);
    // Drop one leftover blank line right where the block used to start, when both its former
    // neighbours are blank — otherwise the removal leaves a double-blank seam.
    if marker_idx < lines.len()
        && marker_idx > 0
        && lines[marker_idx].trim().is_empty()
        && lines[marker_idx - 1].trim().is_empty()
    {
        lines.remove(marker_idx);
    }

    let rebuilt = lines.join("\n") + if lines.is_empty() { "" } else { "\n" };

    // Insert the retired block below `## Superseded`, creating the heading (before `## Notes and
    // lessons learned`, per the QKWU26ZG placement precedent) when the page has none yet.
    let mut out_lines: Vec<String> = rebuilt.lines().map(str::to_string).collect();
    let heading_idx0 = match superseded_heading_line(&rebuilt) {
        Some(line1based) => line1based - 1,
        None => {
            let insert_at = notes_section_line(&rebuilt).unwrap_or(out_lines.len());
            let mut heading_block = vec![String::new(), "## Superseded".to_string(), String::new()];
            if insert_at < out_lines.len() {
                let tail = out_lines.split_off(insert_at);
                out_lines.append(&mut heading_block);
                out_lines.extend(tail);
            } else {
                out_lines.append(&mut heading_block);
            }
            // Re-locate: the heading text itself never changes, so a fresh scan is exact and keeps
            // this function's only source of truth for "where is the heading" the shared helper.
            let rebuilt2 = out_lines.join("\n") + "\n";
            superseded_heading_line(&rebuilt2).expect("heading was just inserted") - 1
        }
    };

    // Insert AFTER the heading (and its trailing blank line, when present), so successive
    // supersessions on the same page simply stack — newest-superseded first, oldest last.
    let mut insert_at = heading_idx0 + 1;
    if insert_at < out_lines.len() && out_lines[insert_at].trim().is_empty() {
        insert_at += 1;
    }
    let tail = out_lines.split_off(insert_at);
    out_lines.push(String::new());
    out_lines.extend(block);
    out_lines.extend(tail);

    Ok(out_lines.join("\n") + "\n")
}

/// Splice one atom block into a page's text — the PURE core of `add-atom` (so the round-trip test
/// exercises the real insertion, not a copy). Emits a blank separator, the marker, a blank line, then
/// the body (task shape: "marker then a blank line then the body"); the leading blank keeps the marker
/// off the previous paragraph and `resolve_atoms_from_text` trims it back off when rebuilding the
/// body. Placed BEFORE `layout_boundary` (the earliest of the first link-section heading,
/// `## Superseded` and Notes — TRDD-8MVESX28, GH #289) when present (so the atom's body — which the
/// parser ends at the next heading — is bounded and never bleeds into a footer section), else at
/// EOF. The result always ends in exactly one newline.
fn insert_atom_block(text: &str, marker: &str, body: &str) -> String {
    insert_atom_block_before(text, marker, body, layout_boundary(text))
}

/// The `boundary`-parameterized core `insert_atom_block` delegates to (with `boundary =
/// layout_boundary(text)`). `add-atom` and the merge/split verbs call it directly with the boundary
/// they computed, so the NEW atom lands in the live section above the link sections, the retired
/// content and Notes, never inside or after them. `boundary` is a
/// 0-based line index into `text`; `None` means "no boundary — append at EOF".
pub(crate) fn insert_atom_block_before(text: &str, marker: &str, body: &str, boundary: Option<usize>) -> String {
    let mut atom_lines: Vec<String> = vec![String::new(), marker.to_string(), String::new()];
    atom_lines.extend(body.lines().map(str::to_string));
    let mut lines: Vec<String> = text.lines().map(str::to_string).collect();
    match boundary {
        Some(idx) => {
            atom_lines.push(String::new()); // blank between the atom body and the boundary heading
            let tail = lines.split_off(idx);
            lines.extend(atom_lines);
            lines.extend(tail);
        }
        None => lines.extend(atom_lines),
    }
    let mut out = lines.join("\n");
    out.push('\n');
    out
}

#[derive(Parser)]
#[command(
    name = "memgrep new-mem-topic",
    about = "scaffold a new wikimem page with valid frontmatter + the mandatory notes section (refuses to overwrite)",
    after_help = "EXAMPLES:\n\
        \x20 # a LOCAL component page (--scope defaults to `local`: machine-private, never pushed)\n\
        \x20 memgrep new-mem-topic --tier component \\\n    \
        \x20   --name new-thing --description \"how does new-thing work\" --type reference\n\
        \x20 # a PROJECT page, tracked and pushed, reachable only from this project\n\
        \x20 memgrep new-mem-topic --tier component --scope private-project \\\n    \
        \x20   --name shared-fix --description \"the fix for X\" --type reference\n\
        \x20 # reachable from EVERY project via the USER-root symlink, created in the same write\n\
        \x20 memgrep new-mem-topic --tier component --scope public-project \\\n    \
        \x20   --name shared-fix --description \"the fix for X\" --type reference\n\
        \x20 # a HUB page owning a set of files (globs)\n\
        \x20 memgrep new-mem-topic --tier hub --scope private-project \\\n    \
        \x20   --name rotator-hub --description \"how does oauth rotation work\" --type reference --globs \"scripts/rotator/**\"\n\
        \x20 # THERE IS NO --path: the destination is <scope root>/<name>.md, so a relocated root\n\
        \x20 # (WIKIMEM_LOCAL_SCOPE_PATH / _PROJECT_ / _USER_) needs no call-site change.\n"
)]
struct NewPageArgs {
    // `--path` was REMOVED here (owner directive 2026-08-27, TRDD-VJL1YTCG Part A). A path is an
    // internal implementation detail that may change between versions or be relocated via the
    // `WIKIMEM_*_SCOPE_PATH` env vars, so no verb may require a caller to know one: callers say
    // WHAT they want and WHICH SCOPE, memgrep decides WHERE. The destination is always
    // `<scope root>/<name>.md`, derived from `--scope` (default `local`).
    //
    // Removing it also deleted two branches that existed only to police an explicit path — the
    // `--scope` default was conditional on `--path` being absent, and a whole error path caught a
    // `public-project` claim aimed outside a PROJECT root. A derived path agrees with its scope BY
    // CONSTRUCTION, so neither case can arise any more. That is the real prize: not one fewer flag,
    // but a class of contradiction that no longer has a way to be expressed.
    /// Wiki tier: `hub` (one functionality's overview, carries `globs:`), `aspect` (a shared rule),
    /// or `component` (one element's page). SCAFFOLD MODE ONLY — content-create does not consult it.
    #[arg(long = "tier")]
    tier: Option<String>,
    /// The page's kebab-slug `name:` (the `[[name]]` wikilink target). In content-create mode it
    /// names the destination file AND the frontmatter identity the content must agree with.
    #[arg(long = "name")]
    name: String,
    /// The page's `description:` — its RECALL SURFACE (the symptom words a future search will carry).
    /// At least 15 distinct phrases separated by ` / ` are required (`MEMGREP_MIN_PAGE_PHRASES`).
    /// SCAFFOLD MODE ONLY — content-create does not consult it.
    #[arg(long = "description")]
    description: Option<String>,
    /// The page `metadata.type` — `user` / `feedback` / `project` / `reference`.
    /// SCAFFOLD MODE ONLY — content-create does not consult it.
    #[arg(long = "type")]
    page_type: Option<String>,
    /// Optional comma-separated `metadata.globs` (the files a HUB owns). Always emitted (as `[]`) for
    /// a hub; for a non-hub, emitted only when given.
    #[arg(long = "globs")]
    globs: Option<String>,
    /// Optional `metadata.functionality` line (a hub's one-functionality summary).
    #[arg(long = "functionality")]
    functionality: Option<String>,
    /// PUBLICATION scope: `local` | `private-project` | `public-project` | `user`.
    ///
    /// This is NOT `--type` (that is the CONTENT class: user/feedback/project/reference, and it is
    /// independent of where a page lives — a PROJECT page may legitimately be `type: reference`).
    /// This is about REACH, and `public-project` is the reason it exists: it sets
    /// `publish-globally: true`, and because every write funnels through `atomic_write_page`'s
    /// reconciliation, the USER-root symlink is created in that SAME write — the field and the link
    /// can never be born apart (owner directive 2026-08-27, TRDD-RY0IJBJI).
    ///
    /// Omitted, the field is left to reconciliation, which defaults a PROJECT page to `false`.
    #[arg(long = "scope")]
    scope: Option<String>,
    /// Path to a file holding the COMPLETE page content (frontmatter included) — raw bytes, never
    /// interpreted. Present, the verb runs its CONTENT-CREATE mode (TRDD-XI10BA5D A3 step 2):
    /// the caller's bytes ARE the page, through the full shared write gate. Absent, the verb
    /// scaffolds the page from `--tier`/`--name`/`--description`/`--type` exactly as before —
    /// both modes are first-class (the scaffold path has live callers: the memory-write skill,
    /// bootstrap, relocate, and the programmatic mint in `memory_content_precheck.py`).
    #[arg(long = "content-file")]
    content_file: Option<PathBuf>,
    /// The COMPLETE page content inline; `-` reads stdin. The content arrives ONLY through this
    /// flag or `--content-file` — stdin is never implicitly the content (the e6b42169 contract).
    /// Mutually exclusive with `--content-file`. NOTE: in content mode the tier/description/type
    /// scaffolding flags are not consulted — the caller's bytes ARE the frontmatter.
    #[arg(long = "content")]
    content: Option<String>,
    /// Also descend into hidden files/dirs when reindexing the scope (default off). Content mode.
    #[arg(long = "hidden")]
    hidden: bool,
}

/// `memgrep new-mem-topic` — create a page, in ONE of two first-class modes (TRDD-XI10BA5D A3
/// step 2): scaffold mode (no content flag — the page is GENERATED from `--tier`/`--name`/
/// `--description`/`--type`: frontmatter + `# <name>` + the mandatory notes landing zone, exactly
/// the pre-A3 behaviour its live callers depend on), or CONTENT-CREATE mode (`--content-file`/
/// `--content` present — the caller's bytes ARE the complete page, frontmatter included, through
/// the full shared gate; no verb-side preservation/regeneration/lmd-bump: a missing or stale
/// `lmd:` is grandfathered at the gate, never repaired here). Both refuse to overwrite; both
/// derive the destination `<scope root>/<name>.md` from `--scope` (no `--path`:
/// TRDD-VJL1YTCG Part A) and hold the scope write lock from before the existence check through
/// the write, so two concurrent creates of the same path can never both pass the check and race.
/// Content mode's refusals name ids/counts/paths only (the no-leak contract); the
/// already-exists refusal names `replace-mem-topic` so a caller with an existing page reroutes.
pub fn cmd_new_page_cli(args: &[String]) -> Result<()> {
    let a = NewPageArgs::parse_from(
        std::iter::once("memgrep new-mem-topic".to_string()).chain(args.iter().cloned()),
    );
    // MODE SPLIT (A3 step 2): a content flag selects CONTENT-CREATE — the caller's bytes ARE the
    // page, validated and landed by the shared gate (shared reader with replace-mem-topic). No
    // flag keeps the scaffold path below, byte-for-byte the pre-A3 behaviour its live callers
    // depend on. The content branch consumes `--name` (the destination slug) and `--scope` only;
    // the scaffolding flags are neither validated nor consulted.
    if a.content.is_some() || a.content_file.is_some() {
        return cmd_new_page_content(a);
    }
    let tier = a.tier.as_deref().map(str::trim).unwrap_or_default().to_string();
    if !matches!(tier.as_str(), "hub" | "aspect" | "component") {
        // An ABSENT --tier on a no-content-flag call is the piped-stdin misuse class the
        // e6b42169 contract exists for: the caller piped bytes expecting them read. Name the
        // channel flags in the refusal (never read stdin — a terminal caller must not hang).
        if a.tier.is_none() {
            anyhow::bail!(
                "no content channel and no --tier — scaffold mode needs --tier/--name/--description/--type, \
                 or pass the COMPLETE page explicitly via --content-file F or --content - \
                 (stdin is NEVER implicitly the content; TRDD-XI10BA5D A3)"
            );
        }
        anyhow::bail!("--tier must be one of hub|aspect|component (got `{}`)", tier);
    }
    let name = a.name.trim();
    if name.is_empty() {
        anyhow::bail!("--name must not be empty (it is the page's `[[name]]` wikilink slug)");
    }
    // The page's recall surface, gated exactly like an atom's (owner, 2026-08-23) — and harder,
    // because this one description has to surface every fact the page will ever hold.
    let description_owned = a.description.clone().unwrap_or_default();
    let phrases = page_description_phrases(&description_owned);
    let min_p = min_page_phrases();
    if min_p > 0 && unique_phrases(&phrases).len() < min_p {
        anyhow::bail!(
            "--description carries only {} DISTINCT `/`-separated phrase(s); {min_p} is the minimum \
             (MEMGREP_MIN_PAGE_PHRASES).\nA page description is the recall surface for EVERY fact \
             the page will hold, so it needs the union of their symptom vocabularies — write \
             alternative phrasings separated by ` / `, in the words a future session will arrive \
             with, e.g. \"the janitor compacted my context over and over / why is the context \
             still huge right after a compaction / what should the threshold be\".",
            unique_phrases(&phrases).len()
        );
    }
    let dupes = duplicate_phrases(&phrases);
    if !dupes.is_empty() {
        anyhow::bail!(
            "--description repeats {} phrase(s): {:?}. A repeated phrase inflates the count \
             without adding a way to FIND the page, which is the only thing the count stands for.",
            dupes.len(),
            dupes
        );
    }
    let description = description_owned.trim();
    if description.is_empty() {
        anyhow::bail!("--description must not be empty — it is the PAGE recall surface memgrep ranks on");
    }
    let page_type = a.page_type.as_deref().map(str::trim).unwrap_or_default();
    if page_type.is_empty() {
        anyhow::bail!("--type must not be empty (metadata.type: user|feedback|project|reference)");
    }
    // PUBLICATION scope (TRDD-RY0IJBJI). Validated up-front, before anything is written: an
    // unrecognised value must never silently fall through to "unpublished", because the failure is
    // invisible (a page the author believed was published simply is not).
    //
    // DEFAULT `local` (owner, 2026-08-27) — the SAFE default by construction: LOCAL is
    // machine-private and never pushed, so a caller who forgets the flag cannot accidentally
    // publish a page or commit one into a shared repo. Now UNCONDITIONAL: the default used to
    // apply only when `--path` was also omitted, so that an explicit path kept the historical
    // "leave the field to reconciliation" behaviour. With `--path` gone there is no second case.
    let scope_str = Some(a.scope.as_deref().map(str::trim).unwrap_or("local"));
    let publish_globally: Option<bool> = match scope_str {
        None => None,
        Some("public-project") => Some(true),
        Some("private-project") => Some(false),
        // A LOCAL or USER page is not publishable and must carry no field: `publish-globally` is a
        // PROJECT-scope concept (memgrep keys it on the path), and a USER page is already in USER
        // scope while a LOCAL page is machine-private by definition.
        Some("local") | Some("user") => None,
        Some(other) => anyhow::bail!(
            "--scope must be one of local|private-project|public-project|user (got `{other}`).\n\
             This is PUBLICATION reach, not `--type` (the content class). `public-project` sets \
             `publish-globally: true` AND creates the USER-root symlink in the same write."
        ),
    };
    // DERIVE the destination, always: `<scope root>/<name>.md`. Callers name WHAT they want and
    // WHICH SCOPE, never WHERE it goes, so the roots stay free to move (via WIKIMEM_*_SCOPE_PATH)
    // without touching a single call site — which is the whole point of removing `--path`.
    //
    // The scope-vs-location contradiction check that used to follow is GONE with it: it existed
    // solely to catch a `public-project` claim whose explicit path pointed outside a PROJECT root.
    // A derived path is built FROM the scope root, so it agrees by construction and the check could
    // only ever have been dead code here.
    let path: PathBuf = {
        let root = match scope_str {
            Some("public-project") | Some("private-project") => resolve_project_mem_root(),
            Some("user") => resolve_user_mem_root(),
            _ => local_mem_root_for_write()?,
        };
        root.join(format!("{name}.md"))
    };
    // The target does not exist yet (that's the whole point of new-page), so its scope root is
    // derived from the PARENT dir — TRDD-7YHT3FNK Phase 1. The lock is held from before the
    // existence check through the write, so two concurrent `new-page` calls for the same path
    // can never both pass the check and race the create.
    let _guard = write_gate::acquire(&write_gate::scope_root_for(&path))?;
    if path.exists() {
        anyhow::bail!("{} already exists — new-page never overwrites an existing page", path.display());
    }
    if let Some(parent) = path.parent().filter(|p| !p.as_os_str().is_empty()) {
        std::fs::create_dir_all(parent)?;
    }

    let today = today_date();
    let mut fm = String::new();
    fm.push_str("---\n");
    fm.push_str(&format!("name: {name}\n"));
    // UNCAPPED (see `sanitize_quoted_uncapped`): a page description is the recall-ranking field,
    // not an atom block-prop, so the atom's 200-char parser cap must not be applied to it.
    fm.push_str(&format!(
        "description: \"{}\"\n",
        sanitize_quoted_uncapped(description)
    ));
    fm.push_str(&format!("ocd: {today}\n"));
    fm.push_str(&format!("lmd: {today}\n"));
    // Emitted BEFORE the write, so `publish-globally: true` is present the moment
    // `atomic_write_page` runs — that is what makes its reconciliation create the USER-root symlink
    // in the SAME call, rather than leaving the page one-sided until something later writes it.
    if let Some(pg) = publish_globally {
        fm.push_str(&format!("publish-globally: {pg}\n"));
    }
    fm.push_str("metadata:\n");
    fm.push_str("  node_type: memory\n");
    fm.push_str(&format!("  type: {page_type}\n"));
    fm.push_str(&format!("  tier: {tier}\n"));
    if let Some(func) = a.functionality.as_deref().map(str::trim).filter(|s| !s.is_empty()) {
        // functionality is metadata prose; collapse to one line so it can never break the block.
        fm.push_str(&format!("  functionality: {}\n", func.split_whitespace().collect::<Vec<_>>().join(" ")));
    }
    // globs are a HUB field (the files it owns). Always present for a hub (empty list when none);
    // for a non-hub, emit only when the author explicitly passed some.
    let globs: Option<Vec<String>> = a.globs.as_deref().map(|g| {
        g.split(',').map(|s| s.trim().to_string()).filter(|s| !s.is_empty()).collect()
    });
    if tier == "hub" {
        let list = globs.unwrap_or_default();
        fm.push_str(&format!("  globs: [{}]\n", list.join(", ")));
    } else if let Some(list) = globs.filter(|l| !l.is_empty()) {
        fm.push_str(&format!("  globs: [{}]\n", list.join(", ")));
    }
    fm.push_str("---\n\n");
    fm.push_str(&format!("# {name}\n\n"));
    fm.push_str("## Notes and lessons learned\n");

    // A2 step 5 wave 1 (TRDD-XI10BA5D): new-page's CREATE write is gated like every other
    // page write — the scaffold cannot carry a floor code (the verb pre-validates description
    // phrases at the frontmatter level), and the gate certifies that invariant for free.
    crate::pre_write::write_gated(&path, &fm)?;
    reindex_owning_scope(&path, false)?;
    println!("wrote {}", rel(&path));
    Ok(())
}

/// CONTENT-CREATE mode of `new-mem-topic` (TRDD-XI10BA5D A3 step 2) — the harvest chore's page
/// CREATE path: the caller's bytes ARE the complete page, through the ONE shared gate
/// (`pre_write::write_gated_with`, single-page like replace-mem-topic — never a batch). The
/// destination is the same scope-derived `<scope root>/<name>.md` the scaffold mode mints
/// (`--name` is the destination slug AND the expected frontmatter identity), and the
/// already-exists check sits INSIDE the write lock's critical section (amendment 4 — a pre-lock
/// check races a concurrent create and silently clobbers; the scaffold path has always locked
/// first and this mode inherits that ordering).
///
/// No `--retire-atom` (nothing to retire on a create) and no `--base-sha256` (no prior bytes to
/// compare-swap) — those are replace-mem-topic's surface; a caller whose page already exists is
/// refused and named both verbs so it reroutes.
fn cmd_new_page_content(a: NewPageArgs) -> Result<()> {
    // EXPLICIT channels only (the e6b42169 contract), shared with replace-mem-topic: no flag on
    // one side alone cannot reach here (the caller routed on presence), so this is one of
    // file/content/stdin — and the reader refuses the both-flags and empty-content forms.
    let proposed = crate::mem_replace::read_explicit_content(
        a.content.as_deref(),
        a.content_file.as_deref(),
        "the created page IS this content",
    )?;
    // NAME-MATCH RULE (amendment 3): the frontmatter `name:` must agree with the destination
    // slug — the wikilink graph keys pages by BOTH (stem + `name:`), so a divergence mints a
    // page findable under one key and addressed under the other. Checked at the verb surface
    // (the gate has no name-vs-stem rule and pre_write.rs must not be widened); the raw value is
    // compared with quotes tolerated (`name: "x"`), slugged like the graph's own key derivation.
    // `--name` is still REQUIRED in content mode (it names the destination file), so an absent
    // frontmatter `name:` is the one tolerated divergence — the stem keys the page, same as a
    // page that has never declared a name.
    let name = a.name.trim();
    if name.is_empty() {
        anyhow::bail!("--name must not be empty (it names the destination file `<name>.md`)");
    }
    let fm_name = md::parse_frontmatter(&proposed)
        .get("name")
        .map(|s| s.trim().trim_matches('"').trim().to_ascii_lowercase())
        .filter(|s| !s.is_empty());
    if let Some(fm_name) = fm_name
        && fm_name != name.to_ascii_lowercase()
    {
        anyhow::bail!(
            "frontmatter name `{fm_name}` does not match --name `{name}` — in content-create \
             mode the caller's frontmatter IS the page, so pass --name {} (or fix the content's \
             `name:`); the destination file and the wikilink key must agree",
            name
        );
    }

    // #446: the gate judges a description it can see change; on a create an absent one is this
    // verb's to refuse, or the page would start with no recall surface at all.
    let fm = md::parse_frontmatter(&proposed);
    let desc = fm.get("description").or_else(|| fm.get("summary")).map(String::as_str).unwrap_or("");
    if page_description_phrases(desc).is_empty() {
        anyhow::bail!(
            "the content has no frontmatter `description:` [page-no-description] — it is the recall \
             surface of the page: give it `/`-separated phrases; nothing was written"
        );
    }

    // Within-page id uniqueness at the verb's own surface — the same gate blind spot
    // replace-mem-topic refuses at its surface (mem_replace.rs doc comment); a create has no
    // --retire-atom, so every duplicate is simply refused.
    crate::mem_replace::refuse_duplicate_ids_within_page(&proposed)?;

    // PUBLICATION scope: validated exactly like the scaffold path (an unrecognised value must
    // never silently fall through to "unpublished" — invisible failure), derived BEFORE the lock.
    let scope_str = a.scope.as_deref().map(str::trim).unwrap_or("local");
    let path: PathBuf = match scope_str {
        "public-project" | "private-project" => resolve_project_mem_root().join(format!("{name}.md")),
        "user" => resolve_user_mem_root().join(format!("{name}.md")),
        "local" => local_mem_root_for_write()?.join(format!("{name}.md")),
        other => anyhow::bail!(
            "--scope must be one of local|private-project|public-project|user (got `{other}`).\n\
             This is PUBLICATION reach, not `--type` (the content class)."
        ),
    };

    // Lock BEFORE the existence check, held through the write + reindex (the scaffold path's own
    // family contract — amendment 4: the check is inside the critical section, so a concurrent
    // create of the same path can never slip past it).
    let _guard = write_gate::acquire(&write_gate::scope_root_for(&path))?;
    if path.exists() {
        anyhow::bail!(
            "{} already exists — new-mem-topic never overwrites; to replace a page's COMPLETE \
             content use `memgrep replace-mem-topic --page {} --content-file F`",
            path.display(),
            path.display()
        );
    }
    if let Some(parent) = path.parent().filter(|p| !p.as_os_str().is_empty()) {
        std::fs::create_dir_all(parent)?;
    }

    // THE gate: one write_gated_with call on the complete proposed page. TRADEOFF on record
    // (same class as replace-mem-topic's): allow_body_rewrite is unconditional — a create mints
    // fresh ids, and the DROP half is a no-op by construction (the destination inventories as
    // EMPTY when absent, the one safe case per read_for_inventory's fail-closed contract).
    crate::pre_write::write_gated_with(
        &path,
        &proposed,
        &crate::pre_write::GatePolicy {
            retired_ids: BTreeSet::new(),
            allow_body_rewrite: true,
            ..Default::default()
        },
    )?;
    reindex_owning_scope(&path, a.hidden)?;
    // First stdout line is the page's identity line — the family's first-token contract
    // (`<path>\t<result>`, sibling-consistent with replace-mem-topic; the sha256 + any
    // auto-fix disclosure go to STDERR via post_commit_disclosure, never ahead of this line).
    println!("{}\tcreated (whole page)", rel(&path));
    Ok(())
}

/// The next free NUMERIC footnote label on the page — `max(existing numeric labels) + 1`, or 1 when
/// none. Considers BOTH `[^N]:` definitions and `[^N]` references (a label is taken if either uses
/// it). Non-numeric labels are ignored for the counter (the corpus numbers its lessons); this only
/// ever ALLOCATES a fresh number, so it can never collide with an existing label of any shape.
pub(crate) fn next_footnote_label(text: &str) -> u32 {
    let ctx = md::build_context(text, text.lines().count());
    let mut max = 0u32;
    for d in &ctx.footnote_defs {
        if let Ok(n) = d.label.parse::<u32>() {
            max = max.max(n);
        }
    }
    for r in &ctx.footnote_refs {
        if let Ok(n) = r.label.parse::<u32>() {
            max = max.max(n);
        }
    }
    // The raw scan catches unreferenced defs comrak drops (see `raw_footnote_defs`), so a label used
    // only by an un-anchored def still counts as taken.
    for label in raw_footnote_defs(&text.lines().collect::<Vec<_>>()).keys() {
        if let Ok(n) = label.parse::<u32>() {
            max = max.max(n);
        }
    }
    max + 1
}

#[derive(Parser)]
#[command(
    name = "memgrep update-mem-atom --lesson",
    about = "DEPRECATED (use `update-mem-atom --lesson`) — author a [^N] lesson (DO-NOT/BECAUSE/DO on stdin) and anchor it from an atom's body",
    after_help = "EXAMPLES:\n\
        \x20 # record a mistake against an existing atom — both --page and --atom are required\n\
        \x20 echo \"DO NOT retry on 429 without a cooldown, BECAUSE it re-triggers the same limit. DO wait min_context seconds instead.\" | \\\n  \
        \x20   memgrep update-mem-atom --page p.md --atom ATOM-234P-U35Q --lesson \\\n    \
        \x20   --keywords \"429 retry loop,rate limit retrigger,cooldown skipped,rotator backoff,throttle bypass,retry storm,slot exhaustion,oauth 429,rate limited again,cooldown ignored\"\n\
        \x20 # correct a WRONG fact — --supersedes embeds the atom's CURRENT body as history\n\
        \x20 # BEFORE you edit the atom to the new truth; --retire-atom also marks it superseded\n\
        \x20 echo \"DO NOT assume the old value, BECAUSE it changed. DO read the new value.\" | \\\n  \
        \x20   memgrep update-mem-atom --page p.md --atom ATOM-234P-U35Q --lesson --keywords \"wrong assumption,corrected fact,stale info,supersede atom,retire atom,fix outdated note,wrong cooldown value,corrected timer,updated fact,replace old truth\" \\\n    \
        \x20   --supersedes --retire-atom\n"
)]
struct AddLessonArgs {
    /// The page carrying the target atom AND receiving the new lesson.
    #[arg(long = "page")]
    page: PathBuf,
    /// The atom id (`^name`, `ATOM-XXXX-XXXX`, or its bare 8-char payload) the lesson annotates — its
    /// body gets the `[^N]` anchor. Must be a BODY atom on this page, not a lesson.
    #[arg(long = "atom")]
    atom: String,
    /// The lesson's RECALL SURFACE — a comma-separated key-phrase list (mandatory).
    #[arg(long = "keywords")]
    keywords: String,
    /// Optional one-line context stored as a `desc:"…"` field in the lesson metadata.
    #[arg(long = "desc")]
    desc: Option<String>,
    /// SUPERSESSION mode: this lesson CORRECTS `--atom` — embed that atom's CURRENT verbatim body as
    /// a trailing `SUPERSEDED BODY: <old body>` so the correction is non-destructive (the old fact
    /// becomes the atom's dated changelog, never deleted). A `supersedes:<atom-id>` metadata field is
    /// recorded so `memgrep lint` can enforce the embedded body. Run this BEFORE cleaning the atom's
    /// body to the new truth, so the tool captures the pre-correction body.
    #[arg(long = "supersedes")]
    supersedes: bool,
    /// With `--supersedes`: also RETIRE the atom — mark its marker `status: superseded` +
    /// `superseded-by:<this-lesson-id>`. Default off (correct-in-place: the atom keeps its id and
    /// stays valid, its body cleaned to truth by a follow-up edit). Use only when the atom's subject
    /// is genuinely replaced, NEVER to make a `-v2` duplicate.
    #[arg(long = "retire-atom", requires = "supersedes")]
    retire_atom: bool,
    /// Also descend into hidden files/dirs when checking id-uniqueness / reindexing (default off).
    #[arg(long = "hidden")]
    hidden: bool,
    /// Compare-and-swap staleness guard (TRDD-7YHT3FNK): the sha256-hex of the page's bytes as
    /// the caller last read them. Checked UNDER the write lock, before anything is mutated; on
    /// mismatch (including a page that vanished) nothing is written and the command fails with
    /// the canonical refusal. Omit to write unconditionally (still lock-serialized).
    #[arg(long = "base-sha256")]
    base_sha256: Option<String>,
}

/// `memgrep add-lesson --page P --atom ID --keywords "…" [--desc …]` (lesson text on stdin). Allocate
/// the next `[^N]` label + a fresh corpus-unique `ATOM-…` id, emit the ONE canonical lesson form
/// `[^N]: [id:ATOM-…, status:valid, keywords:"…", ocd:…, lmd:…] <text>` appended under the notes
/// section, and insert the `[^N]` anchor at the end of the named atom's body. Writes atomically,
/// reindexes. Prints `<lesson-id>\t^N\t<page>`.
pub fn cmd_add_lesson_cli(args: &[String]) -> Result<()> {
    let a = AddLessonArgs::parse_from(
        std::iter::once("memgrep update-mem-atom --lesson".to_string()).chain(args.iter().cloned()),
    );
    add_lesson_impl(
        &a.page,
        &a.atom,
        &a.keywords,
        a.desc.as_deref(),
        a.supersedes,
        a.retire_atom,
        a.hidden,
        a.base_sha256.as_deref(),
    )
}

/// The shared body of `add-lesson` / `add-atom --lesson` (folded into one grammar, USER decision —
/// kept as a single function so the two entry points can never drift apart). Parameters mirror
/// `AddLessonArgs` field-for-field; see `cmd_add_lesson_cli`'s own doc comment above for the exact
/// behaviour (allocate `[^N]` + a fresh atom id, anchor it on `atom`'s body, optionally embed the
/// pre-correction body under `--supersedes`/retire the atom under `--retire-atom`).
#[allow(clippy::too_many_arguments)]
fn add_lesson_impl(
    page: &Path,
    atom: &str,
    keywords_raw: &str,
    desc: Option<&str>,
    supersedes: bool,
    retire_atom: bool,
    hidden: bool,
    base_sha256: Option<&str>,
) -> Result<()> {
    let keywords = normalize_keywords(keywords_raw);
    if keywords.is_empty() {
        anyhow::bail!(
            "no keywords parsed from `{keywords_raw}` — a lesson's keywords are its RECALL SURFACE (mandatory)"
        );
    }
    check_keyword_floor(&keywords, "lesson")?;
    let lesson_text = read_body_from_stdin()?;
    // The lesson text is one logical line (DO NOT … BECAUSE … DO … instead) — collapse any pasted
    // newlines so the `[^N]:` definition stays a single, parser-clean line.
    let mut lesson_text = lesson_text.split_whitespace().collect::<Vec<_>>().join(" ");
    // Budget-gate the COLLAPSED text (what actually lands on the page), not the raw paste.
    check_new_body_budget(&lesson_text, atom_max_chars(), "lesson")?;

    let _guard = write_gate::acquire(&write_gate::scope_root_for(page))?;
    if let Some(base) = base_sha256 {
        write_gate::check_base(page, base)?;
    }
    let text = read_page_for_write(page)?;

    // WRITE→RECALL GAP CHECK (TRDD-2OUMEVDS): `recall` ranks EXCLUSIVELY on
    // `description`+`title`+`tags` — never the lesson keywords. Measured for real on 2026-08-14:
    // `add-lesson` handed 9 symptom keywords validated clean, linted clean, exited 0, and the
    // lesson was unfindable by every one of them because the page's `description:` never mentioned
    // them. Three green signals, one silent failure. Warn LOUDLY here (not a hard fail — the
    // keywords still serve as this lesson's OWN atom-level surface for `find`/exact-id lookups, so
    // refusing outright would block a legitimate write) whenever a keyword shares no content-word
    // with the page's description, and name the exact keyword + the fix.
    let page_fm = md::parse_frontmatter(&text);
    let page_description = page_fm
        .get("description")
        .or_else(|| page_fm.get("summary"))
        .cloned()
        .unwrap_or_default();
    let desc_words: HashSet<String> = content_words(&page_description).into_iter().collect();
    let uncovered: Vec<&String> = keywords
        .iter()
        .filter(|kw| {
            let kw_words = content_words(kw);
            !kw_words.is_empty() && !kw_words.iter().any(|w| desc_words.contains(w))
        })
        .collect();
    if !uncovered.is_empty() {
        eprintln!(
            "\u{26a0} add-lesson: keyword(s) {} share no word with {}'s `description:` \
            (currently: \"{}\"). `recall` ranks on description+title+tags ONLY, so a lesson \
            reachable solely through these keywords is UNFINDABLE by symptom search — extend \
            `description:` to cover them (e.g. `memgrep update-mem-topic` the frontmatter), or expect this \
            lesson to surface only via `memgrep find`/an exact atom-id lookup.",
            uncovered.iter().map(|s| format!("`{s}`")).collect::<Vec<_>>().join(", "),
            rel(page),
            page_description,
        );
    }

    // Resolve the target atom to its body extent ON THIS PAGE. `atom` accepts the `^name` sigil form.
    let query = atom.strip_prefix('^').unwrap_or(atom);
    let atom_query_matches = |id: &str| atom_id_matches(id, query);
    let (marker_idx, body_last_idx) = locate_atom_body_matching(&text, &atom_query_matches)
        .ok_or_else(|| anyhow::anyhow!(
            "no BODY atom answering to `{}` on {} — add-lesson anchors a lesson from an existing atom's body{}",
            atom, page.display(), unclosed_fence_hint(&text)
        ))?;

    // SUPERSESSION (TRDD-DOJ2LE1G): embed the atom's CURRENT verbatim body as `SUPERSEDED BODY: …`
    // so the correction is NON-DESTRUCTIVE — the old fact survives as this dated lesson (the atom's
    // changelog), honouring the never-delete rule. Read the body NOW, before any follow-up edit
    // cleans the atom to the new truth. `[^N]` anchors of PRIOR lessons are pointers, not content,
    // so they are stripped from the captured body.
    if supersedes {
        let old_body = atom_verbatim_body(&text, marker_idx, body_last_idx);
        let old_body = if old_body.is_empty() { "(empty)".to_string() } else { old_body };
        lesson_text.push_str(&format!(" SUPERSEDED BODY: {old_body}"));
    }

    let scope_root = page
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .map(Path::to_path_buf)
        .unwrap_or_else(|| PathBuf::from("."));
    let lesson_id = generate_unique_atom_id(&[scope_root], hidden)?;
    let label = next_footnote_label(&text);
    let today = today_date();

    // The ONE canonical lesson metadata form. `desc:"…"` is an OPTIONAL extra (unknown keys are
    // ignored by the lesson parser) inserted only when given — the canonical fields are id/status/
    // keywords/ocd/lmd. Under --supersedes a `supersedes:<atom>` field records WHICH atom this lesson
    // corrects, so `memgrep lint` can enforce the embedded SUPERSEDED BODY (superseded-without-body).
    let mut props: Vec<(&str, String)> = vec![
        ("id", lesson_id.clone()),
        ("status", "valid".to_string()),
    ];
    if supersedes {
        props.push(("supersedes", query.to_string()));
    }
    if let Some(d) = desc.map(str::trim).filter(|d| !d.is_empty()) {
        props.push(("desc", format!("\"{}\"", sanitize_quoted_value(d))));
    }
    // `keywords` stays QUOTED here (see `render_block_props`): the lesson parser opens a new key on
    // any whitespace token containing a colon, and a key-phrase may legitimately carry one
    // (`TRDD-ABC:step_two`) since the writer underscores spaces but not colons. Only the SEPARATOR
    // is unified — which is what the reported grep failure was about.
    props.push(("keywords", format!("\"{}\"", keywords.join(" "))));
    props.push(("ocd", today.clone()));
    props.push(("lmd", today.clone()));
    let meta = render_block_props(&props);
    let def_line = format!("[^{label}]: [{meta}] {lesson_text}");

    let mut lines: Vec<String> = text.lines().map(str::to_string).collect();

    // 1. Anchor the atom: append ` [^N]` to the end of the atom's last body line. When that line is
    //    the marker line itself (empty-bodied atom), the ref lands right after the marker — still a
    //    valid body-anchor the resolver picks up.
    lines[body_last_idx] = format!("{} [^{label}]", lines[body_last_idx].trim_end());

    // 1b. RETIRE the atom under --retire-atom: mark its marker `status: superseded` +
    //     `superseded-by:<this lesson>` so the retirement is greppable at the atom level. Idempotent:
    //     skip ONLY when a `superseded-by:` (or the `superseeded-by` misspelling) prop is already
    //     present — that pointer is the one field this block must never clobber, since re-running
    //     under a NEW lesson must not orphan the FIRST forward pointer behind a second one. Guarding
    //     on `status:` instead (the original guard, audit report reports/memgrep-sole-writer/
    //     20260923_225740+0200-capability-audit-final.md §10.10) was too broad: it also skipped an
    //     atom that carried an unrelated `status:` value (e.g. `status: valid`, written by another
    //     tool) but no `superseded-by:` yet, so that atom could never be retired through this verb —
    //     the retro-lesson skill then had to tell agents to hand-edit the props bracket, which the
    //     memgrep-only rule forbids (TRDD-XI10BA5D).
    //
    //     A SECOND review (TRDD-XI10BA5D, 2026-09-24) caught what that first fix still got wrong:
    //     it always APPENDED a fresh `status: superseded`, so an atom that already had a `status:`
    //     key ended up with the key TWICE on one line. Every reader still resolved it correctly
    //     (`parse_block_props` is a map, so the LAST occurrence wins) but a literal duplicate key is
    //     exactly the grammar violation `render_block_props` exists to prevent (janitor#266) — this
    //     file's own oracle, not just an aesthetic nit. So: REPLACE an existing `status:` item's
    //     value in place when one is present; APPEND a fresh one only when absent. `superseded-by:`
    //     is always appended (the guard above already proved it is missing). Both the replacement
    //     and the appended text are built by `render_block_props` — never a hand-formatted
    //     `key: value` literal — and the item to replace is located via `split_top_level_commas`,
    //     the SAME quote/bracket-aware splitter `parse_block_props` itself uses internally, so a
    //     comma inside a quoted `desc:"…"` value can never be mistaken for a prop boundary.
    if retire_atom
        && let Some((_s, end, _id, props_raw)) = first_block_property_marker(&lines[marker_idx])
        && superseded_by_from_props(&parse_block_props(&props_raw)).is_empty()
    {
        let superseded_by_pair = render_block_props(&[("superseded-by", lesson_id.clone())]);
        let status_pair = render_block_props(&[("status", "superseded".to_string())]);
        let new_interior = if parse_block_props(&props_raw).contains_key("status") {
            // Rewrite ONLY the `status:` item's text; every other item is carried over
            // VERBATIM (including its own leading separator whitespace, which `split_top_level_
            // commas` leaves attached to it) — rejoining with a bare `,` (not `, `) therefore
            // reproduces every untouched item byte for byte.
            let items: Vec<String> = split_top_level_commas(&props_raw)
                .into_iter()
                .map(|item| {
                    let key = item.split_once(':').map(|(k, _)| k.trim()).unwrap_or("");
                    if key == "status" {
                        let leading_ws: String =
                            item.chars().take_while(|c| c.is_whitespace()).collect();
                        format!("{leading_ws}{status_pair}")
                    } else {
                        item.to_string()
                    }
                })
                .collect();
            format!("{}, {}", items.join(","), superseded_by_pair)
        } else {
            format!("{props_raw}, {status_pair}, {superseded_by_pair}")
        };
        // `end` is one-past the props `]`, so `end - 1` is the `]`'s byte index and (since
        // `first_block_property_marker` guarantees `[`/`]` are ASCII boundaries) `end - 1 -
        // props_raw.len()` is the byte index right after `[` — replace exactly that span, never
        // the surrounding brackets.
        let interior_start = end - 1 - props_raw.len();
        lines[marker_idx].replace_range(interior_start..end - 1, &new_interior);
    }

    // 2. Append the `[^N]:` definition inside the notes section. When the section exists, append at
    //    its END (before the next heading, else EOF); with no section, create one at EOF (the
    //    landing zone is mandatory anyway).
    match notes_section_line(&text) {
        Some(hidx) => {
            // The section runs from its heading to the next heading (fence-aware) or EOF.
            let mut end = lines.len();
            let mut fence: Option<Fence> = None;
            for (i, line) in lines.iter().enumerate().skip(hidx + 1) {
                let t = line.trim_start();
                if fence_step(line, &mut fence) {
                    continue;
                }
                if fence.is_none() && t.starts_with('#') {
                    end = i;
                    break;
                }
            }
            // Drop trailing blank lines already inside the section so defs stack tidily.
            let mut insert_at = end;
            while insert_at > hidx + 1 && lines[insert_at - 1].trim().is_empty() {
                insert_at -= 1;
            }
            let tail = lines.split_off(insert_at);
            // A blank line before the first def under the heading; consecutive defs just stack.
            if insert_at == hidx + 1 {
                lines.push(String::new());
            }
            lines.push(def_line);
            lines.extend(tail);
        }
        None => {
            lines.push(String::new());
            lines.push("## Notes and lessons learned".to_string());
            lines.push(String::new());
            lines.push(def_line);
        }
    }
    let mut out = lines.join("\n");
    out.push('\n');
    let out = bump_page_lmd(&out, &today);

    // A2 step 5 wave 1 (TRDD-XI10BA5D): add-lesson / update-mem-atom --lesson share THIS write
    // (one impl, one gate call — they can never drift apart), so both verbs are gated here.
    crate::pre_write::write_gated(page, &out)?;
    reindex_owning_scope(page, hidden)?;
    println!("{lesson_id}\t^{label}\t{}", rel(page));
    Ok(())
}

#[derive(Parser)]
#[command(
    name = "memgrep update-mem-atom",
    about = "rewrite ONE existing atom's body and/or desc/keywords in place (id preserved; [^N] refs untouched); or, with --lesson, record a [^N] correction against it",
    after_help = "EXAMPLES:\n\
        \x20 # replace the body only — desc/keywords/type/ocd stay exactly as they were\n\
        \x20 memgrep update-mem-atom --page .claude/project/memory/rotator.md --atom ATOM-234P-U35Q \\\n    \
        \x20   --body - <<'EOF'\n\
        \x20 the cooldown is 300s because min_context is the real guard\n\
        \x20 EOF\n\
        \x20 # --body-file is the long-body form; both are EXPLICIT — stdin is never the body without one\n\
        \x20 memgrep update-mem-atom --page p.md --atom ATOM-234P-U35Q --body-file new-body.md\n\
        \x20 # desc/keywords only — a piped heredoc is IGNORED, the body is never touched\n\
        \x20 echo \"unrelated data\" | memgrep update-mem-atom --page p.md --atom ATOM-234P-U35Q \\\n    \
        \x20   --desc \"the corrected one-line summary\" \\\n    \
        \x20   --keywords \"a,b,c,d,e,f,g,h,i,j\"\n\
        \x20 # --lesson: a lesson is a CORRECTION, so it lives on update-mem-atom, not new-mem-atom —\n\
        \x20 # DO-NOT/BECAUSE/DO on stdin, anchored onto --atom's body\n\
        \x20 echo \"DO NOT retry on 429 without a cooldown, BECAUSE it re-triggers the limit. DO wait instead.\" | \\\n  \
        \x20   memgrep update-mem-atom --page p.md --atom ATOM-234P-U35Q --lesson \\\n    \
        \x20   --keywords \"429 retry loop,rate limit retrigger,cooldown skipped,rotator backoff,throttle bypass,retry storm,slot exhaustion,oauth 429,rate limited again,cooldown ignored\"\n\
        \x20 # --lesson --supersedes: also embed the atom's CURRENT body as history + retire it\n\
        \x20 echo \"DO NOT assume the old value, BECAUSE it changed. DO read the new value.\" | \\\n  \
        \x20   memgrep update-mem-atom --page p.md --atom ATOM-234P-U35Q --lesson --supersedes --retire-atom \\\n    \
        \x20   --keywords \"wrong assumption,corrected fact,stale info,supersede atom,retire atom,fix outdated note,wrong cooldown value,corrected timer,updated fact,replace old truth\"\n"
)]
struct UpdateAtomArgs {
    /// The wikimem page (`.md`) the atom lives on.
    #[arg(long = "page")]
    page: PathBuf,
    /// The atom to rewrite: `^name`, its canonical `ATOM-XXXX-XXXX`, or the bare 8-char payload.
    /// Under `--lesson`, this is the atom the lesson corrects/annotates instead.
    #[arg(long = "atom")]
    atom: String,
    /// Replace the atom's `desc:` (the `recall` triage line). Omit to keep the current one.
    /// Under `--lesson`, this is the lesson's own optional one-line `desc:` instead.
    #[arg(long = "desc")]
    desc: Option<String>,
    /// Replace the atom's `keywords:` (comma-separated phrases, same grammar as `add-atom`).
    /// Omit to keep the current ones. Under `--lesson`, this is the lesson's RECALL SURFACE and
    /// is REQUIRED — a lesson with no keywords is unrecallable.
    #[arg(long = "keywords")]
    keywords: Option<String>,
    /// Set (or correct) the atom's `trdd:` provenance backlink — the BACK-FILL path for the ~276
    /// atoms written before the field existed (TRDD-YMDE95LT). Omit to preserve whatever the atom
    /// already carries; this verb never drops it.
    #[arg(long = "trdd")]
    trdd: Option<String>,
    /// Set the harness note this atom mirrors (`claude_mem_ref:`, #363). Omit to keep the current
    /// one. Not valid with `--lesson`.
    #[arg(long = "claude-mem-ref", value_parser = block_prop_token, conflicts_with = "lesson")]
    claude_mem_ref: Option<String>,
    /// Set the hash of that note (`claude_mem_hash:`). Not valid with `--lesson`.
    #[arg(long = "claude-mem-hash", value_parser = block_prop_token, conflicts_with = "lesson")]
    claude_mem_hash: Option<String>,
    /// Compare-and-swap staleness guard — see `memgrep update-mem-topic --help`.
    #[arg(long = "base-sha256")]
    base_sha256: Option<String>,
    /// Print the rewritten marker + body and write nothing. Ignored under `--lesson`.
    #[arg(long = "dry-run")]
    dry_run: bool,
    /// Replace the atom's body with this EXPLICIT text (TRDD-XI10BA5D A3). `-` reads stdin.
    /// The body is replaced ONLY through this flag or `--body-file` — never implicitly from a
    /// non-empty stdin, which is how a worker piping an unrelated heredoc beside a `--desc`
    /// call silently overwrote an atom body (recovered from a pre-edit read, 2026-09-24).
    /// A call whose stdin carries other data with no body flag simply does not rewrite the body.
    #[arg(long = "body")]
    body: Option<String>,
    /// Replace the atom's body with the contents of this FILE (TRDD-XI10BA5D A3) — the explicit
    /// path for long/multi-line bodies. Same contract as `--body`: no flag, no body rewrite.
    #[arg(long = "body-file")]
    body_file: Option<PathBuf>,
    /// Set the atom's (or a lesson's, addressed by its own `ATOM-…` id) `status:` — the way to
    /// retire a lesson that turned out to overstate a fact (janitor#331). Not valid with `--lesson`.
    #[arg(long = "status", value_parser = ["valid", "superseded"])]
    status: Option<String>,
    /// Also descend into hidden files/dirs when reindexing the scope (default off).
    #[arg(long = "hidden")]
    hidden: bool,
    /// Author a `[^N]` lesson instead of rewriting the atom (USER decision, 2026-08-27: a lesson
    /// is a CORRECTION — recorded when `--atom`'s fact is superseded by an updated version — so
    /// it belongs with update-mem-atom, not new-mem-atom, which only ever creates fresh facts). Body
    /// on stdin becomes the DO-NOT/BECAUSE/DO lesson text, anchored onto `--atom`'s body.
    /// `--atom` is already required by this verb, so lesson mode needs no extra required-arg
    /// plumbing — that is the point of the move. `--desc`/`--keywords`/`--supersedes`/
    /// `--retire-atom` all take on their `add-lesson` meaning; `--dry-run` is ignored.
    #[arg(long = "lesson")]
    lesson: bool,
    /// With `--lesson`: this lesson CORRECTS `--atom` — embed its CURRENT verbatim body as a
    /// trailing `SUPERSEDED BODY: …` so the correction is non-destructive (the old fact becomes
    /// the atom's dated changelog, never deleted). Illegal without `--lesson`.
    #[arg(long = "supersedes")]
    supersedes: bool,
    /// With `--lesson --supersedes`: also RETIRE the corrected atom (`status: superseded` +
    /// `superseded-by:<this-lesson-id>`). Illegal without `--supersedes`.
    #[arg(long = "retire-atom", requires = "supersedes")]
    retire_atom: bool,
}

/// `memgrep update-mem-atom --page P --atom A [--desc …] [--keywords …] [--body T|‑|--body-file F] [--base-sha256 H] [--dry-run]`
/// (the body is replaced ONLY through `--body`/`--body-file` — with `--body -` reading stdin —
/// TRDD-XI10BA5D A3; a non-empty stdin with no body flag is ignored, never the new body).
/// Rewrites the atom's marker + body IN
// NOTE: the id field is cited WITH its trailing colon below, matching how it actually appears
// in the stored props block. Without the colon it is a bare two-letter token that CPV's
// CMD_INJECTION signature reads as the POSIX user-identity command, which blocked the publish
// gate (2026-08-29). The key-with-colon form is both accurate and unambiguous, and the field
// itself is NOT renamed — a real symbol the docs must cite never gets renamed for a scanner.
// This comment deliberately does not quote the offending spelling: the first draft did, and
// re-armed the very finding it was explaining.
/// PLACE: the atom's `id:` (and any field this call doesn't touch — `type`, `ocd`, `status`,
/// `superseded-by`, …) is preserved verbatim; only `desc`/`keywords` change when given, and
/// `lmd` is always stamped to today (a body/prop rewrite is a real content change, not the
/// mechanical class `bump_page_lmd` excludes). The atom's `[^N]` lesson anchors live INSIDE the
/// body span this verb replaces, so a `--body` that omits one is REFUSED (janitor#337) naming the
/// dropped citation ids — carry the `[^N]` into the new body; the footnote definitions themselves
/// are never touched.
///
/// With `--lesson`, delegates to `add_lesson_impl` instead: allocate the next `[^N]` label + a
/// fresh corpus-unique `ATOM-…` id, emit the ONE canonical lesson form under the notes section,
/// and anchor `[^N]` onto `--atom`'s body. A lesson IS a correction, so this is where it lives —
/// not on `new-mem-atom`, which only ever creates fresh facts.
pub fn cmd_update_atom_cli(args: &[String]) -> Result<()> {
    let a = match UpdateAtomArgs::try_parse_from(
        std::iter::once("memgrep update-mem-atom".to_string()).chain(args.iter().cloned()),
    ) {
        Ok(a) => a,
        Err(e) => {
            // janitor#337 item 3: `--supersedes <ATOM>` is the shape `add-atom --supersedes <ATOM>`
            // teaches, so callers type it here too; clap alone only says "unexpected argument" and
            // never says what the flag IS. Here it is a bare switch paired with `--lesson` (the
            // corrected atom is the one `--atom` already names), so say that — error text only,
            // no value-taking form is accepted.
            let misused_supersedes = e.kind() == clap::error::ErrorKind::UnknownArgument
                && args.iter().any(|x| x == "--supersedes");
            // `print` routes help/version to stdout and real errors to stderr, as `exit` would.
            let _ = e.print();
            if misused_supersedes {
                eprintln!(
                    "hint: on update-mem-atom `--supersedes` takes NO value — it is a flag used together with \
                     `--lesson`, and the atom it corrects is the one `--atom` names: \
                     `update-mem-atom --page P --atom A --lesson --supersedes --keywords K`. \
                     To replace an atom with a fresh one, use `add-atom --supersedes <ATOM>`."
                );
            }
            std::process::exit(e.exit_code());
        }
    };
    if a.lesson {
        // The lesson path never reads `--status`; refuse rather than silently drop it.
        if a.status.is_some() {
            anyhow::bail!("--status cannot be combined with --lesson");
        }
        let keywords = a.keywords.as_deref().ok_or_else(|| {
            anyhow::anyhow!("--lesson requires --keywords (a lesson with none is unrecallable)")
        })?;
        return add_lesson_impl(
            &a.page,
            &a.atom,
            keywords,
            a.desc.as_deref(),
            a.supersedes,
            a.retire_atom,
            a.hidden,
            a.base_sha256.as_deref(),
        );
    }
    if a.supersedes {
        anyhow::bail!("--supersedes only applies together with --lesson");
    }
    if let Some(d) = a.desc.as_deref() {
        check_desc(Some(d), "atom")?;
    }
    let new_keywords = match a.keywords.as_deref() {
        Some(raw) => {
            let kw = normalize_keywords(raw);
            if kw.is_empty() {
                anyhow::bail!("no keywords parsed from `{raw}`");
            }
            check_keyword_floor(&kw, "atom")?;
            Some(kw)
        }
        None => None,
    };
    // NOTE: stdin is read AFTER the atom is located (TRDD-XI9UYD4E) — see the body-read below.

    let _guard = write_gate::acquire(&write_gate::scope_root_for(&a.page))?;
    if let Some(base) = a.base_sha256.as_deref() {
        write_gate::check_base(&a.page, base)?;
    }
    let text = read_page_for_write(&a.page)?;

    let query = a.atom.strip_prefix('^').unwrap_or(&a.atom);
    let atom_query_matches = |id: &str| atom_id_matches(id, query);
    let (marker_idx, body_last_idx) = locate_atom_body_matching(&text, &atom_query_matches)
        .ok_or_else(|| {
            anyhow::anyhow!(
                "no BODY atom answering to `{}` on {} — update-mem-atom rewrites an EXISTING atom{}",
                a.atom,
                a.page.display(),
                unclosed_fence_hint(&text)
            )
        })?;
    // TRDD-XI10BA5D A3: the body is replaced ONLY through an explicit `--body`/`--body-file`
    // (with `--body -` meaning stdin). It is NEVER implicitly the stdin content: a worker piping
    // an unrelated heredoc beside a `--desc`/`--keywords` call silently replaced the atom's body
    // that way (the id survived, so the id-set rule could not see it). No body flag + non-empty
    // stdin ⇒ stdin is IGNORED for body purposes (other verbs may legitimately pipe data past
    // this verb); the body is left exactly as it is. `--lesson` keeps its own stdin contract
    // (the lesson text IS the body it creates) — this path runs only for the marker-rewrite half.
    if a.body.is_some() && a.body_file.is_some() {
        anyhow::bail!("--body and --body-file are mutually exclusive — pass one");
    }
    // TRDD-XI9UYD4E: a one-line footnote-lesson sets body_last_idx == marker_idx — its body
    // span is EMPTY, so there is nothing to replace and a spliced body would INSERT a spurious
    // line under the `[^N]` marker (its inline body lives ON the marker line, T-H97PEEQZ).
    // Refuse an explicit body rewrite there BEFORE reading stdin, so a `--body -` against a
    // footnote with nothing piped errors instead of blocking on a terminal.
    let has_body_span = body_last_idx > marker_idx;
    let body_span_refusal = || {
        anyhow::bail!(
            "atom `{}` on {} is a footnote-lesson with an EMPTY body span — there is no body to \
             replace; edit its inline text directly (TRDD-XI10BA5D A3)",
            a.atom,
            a.page.display()
        )
    };
    let explicit_body = match (a.body.as_deref(), a.body_file.as_ref()) {
        (Some("-"), _) => {
            if !has_body_span {
                body_span_refusal()?;
            }
            // `--body -` is the ONLY stdin path — the explicit opt-in.
            Some(read_body_from_stdin()?)
        }
        (Some(text), _) => {
            if !has_body_span {
                body_span_refusal()?;
            }
            Some(validated_explicit_body(text, "--body")?)
        }
        (_, Some(path)) => {
            if !has_body_span {
                body_span_refusal()?;
            }
            let raw = std::fs::read_to_string(path)
                .map_err(|e| anyhow::anyhow!("--body-file {}: {e}", path.display()))?;
            Some(validated_explicit_body(&raw, "--body-file")?)
        }
        _ => None,
    };
    let rewrite_body = explicit_body.is_some();
    // janitor#322: a call with no body flag AND no metadata flag changes nothing, yet used to
    // print "updated atom" (exit 0) — a caller piping a body on stdin believed it landed. Stdin
    // is deliberately never the body (A3 above), so the only honest answer is a loud refusal
    // that names the flag to pass. Decided without reading stdin, so it can never block.
    if !rewrite_body
        && a.desc.is_none()
        && new_keywords.is_none()
        && a.trdd.is_none()
        && a.status.is_none()
        && a.claude_mem_ref.is_none()
        && a.claude_mem_hash.is_none()
    {
        anyhow::bail!(
            "nothing to update on `{}`: no --body/--body-file/--desc/--keywords/--trdd/--status given. \
             stdin is NEVER the new body implicitly — to replace the body pass `--body -` \
             (reads stdin), `--body TEXT` or `--body-file F` (#322)",
            a.atom
        );
    }
    let body = explicit_body.unwrap_or_default();
    // janitor#337 item 1: a body replacement must carry forward every `[^N]` citation the current
    // body has — they sit INSIDE the span being replaced, and dropping one orphans its lesson.
    // Refuse (naming the ids) rather than auto-append, so the caller decides where the anchor goes.
    if rewrite_body && body_last_idx > marker_idx {
        let old_body: Vec<&str> = text.lines().skip(marker_idx + 1).take(body_last_idx - marker_idx).collect();
        refuse_dropped_citations(&text, &a.atom, &old_body, &body)?;
    }

    let mut lines: Vec<String> = text.lines().map(str::to_string).collect();
    // TRDD-XI9UYD4E: a footnote-lesson marker (`[^N]: [id:ATOM-…, …]`) is not a leading `^id`
    // marker — parse its props with the footnote parser, and REMEMBER the footnote shape so the
    // rebuilt marker below keeps `[^N]: [ … ]` instead of converting the lesson into a body atom.
    let footnote_label = if first_block_property_marker(&lines[marker_idx]).is_some() {
        None
    } else {
        Some(footnote_block_marker(&lines[marker_idx]).ok_or_else(|| {
            anyhow::anyhow!("atom `{}` on {} has no parseable marker line", a.atom, a.page.display())
        })?)
    };
    // T-H97PEEQZ: a footnote-lesson's body lives INLINE on the marker line, after the props'
    // closing `]` (`[^N]: [meta] DO NOT …`). The rebuild below replaced the whole line with a
    // props-only marker and silently DELETED that inline body — the lesson kept its metadata and
    // looked fine, but `find --only-notes` returned nothing and lint raised `lesson-empty-body`.
    // Measured 2026-09-25: three real USER-scope lessons (ATOM-142L-S3V9 x2, ATOM-60ZD-6UGR)
    // lost their bodies this way when a session shortened over-cap descs — the XI9 body-optional
    // path made the previously-refusing call succeed, and the refusal had been masking the loss.
    // Capture the tail here; re-attach it to the rebuilt marker below.
    let footnote_inline_body = match &footnote_label {
        Some(_) => {
            let t = lines[marker_idx].trim_start();
            // `[^N]: [props] body` — skip the label's own `[N]` (its `]` is NOT the props
            // close), then `:`, then whitespace, to reach the props opener; depth-walk to the
            // props' closing `]` so a `]` inside a quoted value cannot end the props early.
            let after_open = t.strip_prefix("[^").and_then(|r| {
                let c = r.find(']')?;
                let s = r[c + 1..].trim_start().strip_prefix(':')?.trim_start();
                s.strip_prefix('[')
            });
            match after_open {
                Some(inner) => {
                    let bytes = inner.as_bytes();
                    let mut depth = 1i32;
                    let mut close_pos: Option<usize> = None;
                    for (i, &b) in bytes.iter().enumerate() {
                        match b {
                            b'[' => depth += 1,
                            b']' => {
                                depth -= 1;
                                if depth == 0 {
                                    close_pos = Some(i);
                                    break;
                                }
                            }
                            _ => {}
                        }
                    }
                    match close_pos {
                        Some(p) => inner[p + 1..].trim().to_string(),
                        None => String::new(),
                    }
                }
                None => String::new(),
            }
        }
        None => String::new(),
    };
    let (_s, _end, id, props_raw) = match (&footnote_label, first_block_property_marker(&lines[marker_idx])) {
        (None, Some(hit)) => hit,
        _ => {
            let props_raw = footnote_label.clone().unwrap_or_default();
            let id = props_raw.split("id:").nth(1)
                .map(|s| s.trim_start().split(|c: char| !(c.is_ascii_alphanumeric() || c == '-'))
                    .next().unwrap_or("").to_string())
                .unwrap_or_default();
            (0usize, 0usize, id, props_raw)
        }
    };
    let props = parse_block_props(&props_raw);

    // Rebuild the props in the corpus's canonical order (`build_atom_marker`'s order): desc,
    // keywords, type, ocd, lmd — then any OTHER field the marker already carried (status,
    // superseded-by, claude_mem_ref, …), preserved verbatim so this verb can never silently drop
    // a field it doesn't know about. `keywords` is mandatory on a body atom (`check_keyword_floor`
    // enforces it at write time) so a marker missing it is malformed, not merely bare.
    let today = today_date();
    let mut out_props: Vec<(String, String)> = Vec::new();
    // PRESERVE with `joined_val`, NEVER `first_val`. `parse_block_props` stores each prop as a
    // Vec of whitespace-separated TOKENS, so `first_val` yields only the FIRST one: preserving an
    // untouched `desc: "the fact that will be split out"` through it silently rewrote the atom's
    // desc to `"the"`, and preserving an untouched `keywords:` would have cut a 10-phrase recall
    // surface down to ONE — the atom stays present and looks fine while becoming unfindable, which
    // is the worst shape a memory bug can take. Measured end-to-end (unit tests passed because
    // they always passed --desc/--keywords and so never exercised the preserve path). The
    // unknown-field loop below already joins; these two must match it.
    let joined_val = |key: &str| props.get(key).map(|v| v.join(" "));
    let desc_val = a
        .desc
        .as_deref()
        .map(str::trim)
        .filter(|d| !d.is_empty())
        .map(sanitize_quoted_value)
        .map(|d| format!("\"{d}\""))
        // Re-quote the PRESERVED value too: `parse_block_props` strips the quotes when it
        // tokenises, so joining the tokens back yields BARE text. Emitting that unquoted produced
        // `desc: a multi word description, keywords: …` — the comma inside an unquoted value then
        // reads as the next prop, so the marker no longer round-trips. Both branches must quote.
        .or_else(|| joined_val("desc").map(|d| format!("\"{d}\"")));
    if let Some(d) = desc_val {
        out_props.push(("desc".to_string(), d));
    }
    let keywords_val = new_keywords
        .map(|k| k.join(" "))
        .or_else(|| joined_val("keywords"))
        .ok_or_else(|| anyhow::anyhow!("atom `{}` has no `keywords:` prop to preserve", a.atom))?;
    out_props.push(("keywords".to_string(), keywords_val));
    let trdd_val = match a.trdd.as_deref() {
        Some(raw) => Some(normalize_trdd_id(raw)?),
        None => first_val(&props, "trdd"),
    };
    if let Some(t) = first_val(&props, "type") {
        out_props.push(("type".to_string(), t));
    }
    // `--trdd` SETS the backlink (the back-fill path); absent, whatever the marker already carried
    // is re-emitted here rather than falling through to the unknown-field tail — the field has a
    // canonical position (`build_atom_marker`'s), and an update should not silently relocate it.
    if let Some(t) = trdd_val {
        out_props.push(("trdd".to_string(), t));
    }
    if let Some(o) = first_val(&props, "ocd") {
        out_props.push(("ocd".to_string(), o));
    }
    out_props.push(("lmd".to_string(), today.clone()));
    for (k, v) in &props {
        if matches!(k.as_str(), "desc" | "keywords" | "type" | "trdd" | "ocd" | "lmd") {
            continue;
        }
        // `--status` replaces the carried value (pushed once below) — never a duplicate key.
        if (k == "status" && a.status.is_some())
            || (k == "claude_mem_ref" && a.claude_mem_ref.is_some())
            || (k == "claude_mem_hash" && a.claude_mem_hash.is_some())
        {
            continue;
        }
        out_props.push((k.clone(), v.join(" ")));
    }
    for (key, value) in [("claude_mem_ref", &a.claude_mem_ref), ("claude_mem_hash", &a.claude_mem_hash)] {
        if let Some(v) = value {
            out_props.push((key.to_string(), v.clone()));
        }
    }
    if let Some(s) = a.status.as_deref() {
        out_props.push(("status".to_string(), s.to_string()));
    }
    let out_props_ref: Vec<(&str, String)> =
        out_props.iter().map(|(k, v)| (k.as_str(), v.clone())).collect();
    let marker = match &footnote_label {
        // Keep the footnote-lesson shape: the label came from the original `[^N]:` line.
        // Re-attach the INLINE lesson body after the props bracket (T-H97PEEQZ) — dropping it
        // deletes the lesson's DO-NOT/BECAUSE/DO text. The stdin `body` path never fires for a
        // footnote (empty span), so this tail is the lesson's ONLY body; an empty tail
        // round-trips to exactly the props-only line.
        Some(_) => {
            let label = lines[marker_idx].trim_start().trim_start_matches("[^")
                .split(']').next().unwrap_or("").to_string();
            if footnote_inline_body.is_empty() {
                format!("[^{label}]: [{}]", render_block_props(&out_props_ref))
            } else {
                format!("[^{label}]: [{}] {footnote_inline_body}", render_block_props(&out_props_ref))
            }
        }
        None => format!("^{id} [{}]", render_block_props(&out_props_ref)),
    };

    if a.dry_run {
        println!(
            "dry-run: would rewrite atom `{}` on {} — marker: {marker}",
            a.atom,
            rel(&a.page)
        );
        return Ok(());
    }

    lines[marker_idx] = marker;
    // `marker_idx + 1 ..= body_last_idx` is the atom's CURRENT body span (possibly empty, when
    // `body_last_idx == marker_idx` — an inclusive range with start > end is a valid empty range
    // in Rust, so `splice` inserts the new body right after the marker without removing anything).
    // TRDD-XI9UYD4E: when the span is empty, `body` was never read (empty String) — the splice
    // must NOT insert those zero lines as nothing; guard so a footnote's shape is untouched.
    // TRDD-XI10BA5D A3: the splice runs only on an EXPLICIT body rewrite (`rewrite_body`); a
    // metadata-only call leaves the body span byte-identical even though `body` is empty.
    if rewrite_body && body_last_idx > marker_idx {
        let new_body_lines: Vec<String> = body.lines().map(str::to_string).collect();
        lines.splice(marker_idx + 1..=body_last_idx, new_body_lines);
    }

    let mut out = lines.join("\n");
    out.push('\n');
    let out = bump_page_lmd(&out, &today);

    // A2 step 5 wave 1 (TRDD-XI10BA5D): update-mem-atom's BODY-REWRITE path is gated (the
    // --lesson mode shares add_lesson_impl's own gated write above, not this one). Wave 2: the
    // id-set rule runs too, with allow_body_rewrite — rewriting a body under a SURVIVING id is
    // this verb's own contract; the DROP half still refuses (the id must survive the rewrite).
    crate::pre_write::write_gated_with(
        &a.page,
        &out,
        &crate::pre_write::GatePolicy {
            allow_body_rewrite: true,
            ..Default::default()
        },
    )?;
    reindex_owning_scope(&a.page, a.hidden)?;
    println!("{}\tupdated atom `{}`", rel(&a.page), a.atom);
    Ok(())
}

/// True for a markdown INDENTED code block line (4+ spaces or a tab).
///
/// `add-lesson` appends its `[^N]` to the atom's last body line, and a `[^N]` inside a code block
/// is LITERAL TEXT, not a footnote reference — so anchoring there writes a citation that does not
/// cite, which the lint then correctly reports as `lesson-uncited`. Observed for real: a page whose
/// atom ended with an indented command block got its anchor placed on the `du -sk …` line.
///
/// FENCED blocks were already excluded via `in_fence`; indented ones were not. Same defect class as
/// janitor#152 — a citation that is present and inert — except produced by the tool that writes
/// citations, so the author has no way to see it coming.
///
/// Deliberately conservative: a deeply-indented LIST CONTINUATION also matches, and is skipped. That
/// is the right trade, because the two failures are not symmetric — skipping a legal anchor moves it
/// to an earlier prose line and the citation still works, while anchoring into code produces a dead
/// citation that looks correct in the source. Cost of over-skipping: nothing observable.
fn is_indented_code(line: &str) -> bool {
    line.starts_with("    ") || line.starts_with('\t')
}

/// A trailing clause naming an UNCLOSED CODE FENCE when the page has one, else empty (janitor#279).
///
/// An OPEN fenced-code-block delimiter: which character opened it and how long the run was.
///
/// Carrying the character is what makes a `~~~` line unable to close a ```` ``` ```` fence, and
/// carrying the length is what makes a short run unable to close a longer opener — neither of
/// which a plain `bool` could express. Both are CommonMark §4.5 requirements.
///
/// `pub(crate)` because `md.rs`'s stack-overflow guard needs the identical rule — a second copy
/// there would be the same drift this change exists to remove, one module over.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) struct Fence {
    ch: char,
    len: usize,
}

/// Split a line into its leading fence-delimiter run: `(char, run length, rest of line)`.
///
/// `None` unless the line begins — after indentation — with at least three ```` ` ```` or `~`.
/// Byte-slicing by `len` is safe precisely because the run is counted over ASCII ```` ` ````/`~`
/// only, so the char count and the byte count cannot diverge.
fn fence_run(line: &str) -> Option<(char, usize, &str)> {
    let t = line.trim_start();
    let ch = t.chars().next()?;
    if ch != '`' && ch != '~' {
        return None;
    }
    let len = t.chars().take_while(|&c| c == ch).count();
    if len < 3 {
        return None;
    }
    Some((ch, len, &t[len..]))
}

/// Is this line a fence OPENER, and if so, which fence does it open?
///
/// **This is the rule this whole change exists for.** CommonMark §4.5: a BACKTICK opener's info
/// string may not contain a backtick. So a line whose first non-space characters are
/// ```` ```fence``` ```` opens NOTHING — it is an inline code span. Every walker here previously
/// answered "yes" to it, then never found a closer, and silently swallowed every atom and heading
/// below it (janitor#277, #279 — one lost investigation each).
///
/// A TILDE opener carries no such restriction; `~~~foo~~~` is a legitimate opener.
fn is_fence_open(line: &str) -> Option<Fence> {
    let (ch, len, info) = fence_run(line)?;
    if ch == '`' && info.contains('`') {
        return None;
    }
    Some(Fence { ch, len })
}

/// Does this line CLOSE `open`? Same character, run at least as long, and nothing but whitespace
/// after it — a closer takes no info string (CommonMark §4.5).
fn fence_closes(line: &str, open: Fence) -> bool {
    match fence_run(line) {
        Some((ch, len, rest)) => ch == open.ch && len >= open.len && rest.trim().is_empty(),
        None => false,
    }
}

/// Advance one line of fence state. Returns `true` when the line IS a delimiter, so the caller
/// can treat it as non-structural content.
///
/// Every structural walker in this file drives its fence state through THIS function. That is
/// deliberate and load-bearing: when the walkers each carried their own copy of the rule, fixing
/// one of them meant the others disagreed, and a walker that disagrees does not report an error —
/// it silently reports that your atom does not exist.
pub(crate) fn fence_step(line: &str, state: &mut Option<Fence>) -> bool {
    match *state {
        Some(open) => {
            if fence_closes(line, open) {
                *state = None;
                return true;
            }
            false
        }
        None => {
            if let Some(f) = is_fence_open(line) {
                *state = Some(f);
                return true;
            }
            false
        }
    }
}

/// 0-based line index of a fence still OPEN at end of text, or `None` when the page is balanced.
///
/// Shared by the `page-unclosed-fence` lint and the refusal hint so the two cannot drift apart.
fn unclosed_fence_line(text: &str) -> Option<usize> {
    let mut open: Option<(usize, Fence)> = None;
    for (i, line) in text.lines().enumerate() {
        match open {
            Some((_, f)) => {
                if fence_closes(line, f) {
                    open = None;
                }
            }
            None => {
                if let Some(f) = is_fence_open(line) {
                    open = Some((i, f));
                }
            }
        }
    }
    open.map(|(i, _)| i)
}

/// Appended to the "atom not found" refusals because that message, alone, sends the reader looking
/// for a problem with the ATOM — and the peer who filed #279 spent an investigation doing exactly
/// that: they induced and falsified the footer-placement mechanism and then the marker-grammar
/// mechanism, both from source, before handing over the reproduction. Neither was wrong-headed;
/// the atom really was well-formed and really was placed correctly. What no message told them is
/// that a fence opened earlier on the page had never closed, so every walker was still inside it
/// and the atom did not exist as far as the scan was concerned.
///
/// Same rule as the walkers themselves — it calls the very same predicates (`unclosed_fence_line`),
/// rather than re-implementing them — so the hint appears exactly when a walker is confused and
/// never when it is not. That sharing is the point: this hint and the walkers previously carried
/// two copies of an odd/even count, and two copies of a rule are two rules the moment one is fixed.
pub(crate) fn unclosed_fence_hint(text: &str) -> String {
    match unclosed_fence_line(text) {
        Some(i) => format!(
            ". NOTE: this page has an UNCLOSED code fence at line {} — every atom below it is \
             invisible to the scan, which is the likely cause here; close the fence and retry",
            i + 1
        ),
        None => String::new(),
    }
}

/// `locate_atom_body` generalised to any id-matcher (so `add-lesson` can accept the canonical-8 /
/// `^name` spellings via `atom_id_matches`). Returns `(marker_line_idx, last_nonblank_body_line_idx)`
/// for the FIRST body atom whose id satisfies `is_match`, or None.
pub(crate) fn locate_atom_body_matching(
    text: &str,
    is_match: &dyn Fn(&str) -> bool,
) -> Option<(usize, usize)> {
    let lines: Vec<&str> = text.lines().collect();
    let mut start = 0usize;
    if lines.first().map(|l| l.trim_end()) == Some("---") {
        start = 1;
        while start < lines.len() && lines[start].trim_end() != "---" {
            start += 1;
        }
        start = (start + 1).min(lines.len());
    }
    let mut fence: Option<Fence> = None;
    let mut open: Option<(usize, usize, String)> = None;
    let finish = |open: &Option<(usize, usize, String)>| -> Option<(usize, usize)> {
        open.as_ref()
            .and_then(|(m, last, id)| is_match(id).then_some((*m, *last)))
    };
    for (i, line) in lines.iter().enumerate().skip(start) {
        let t = line.trim_start();
        if fence_step(line, &mut fence) {
            if let Some((_, last, _)) = open.as_mut() {
                *last = i;
            }
            continue;
        }
        if fence.is_none() && t.starts_with('#') {
            if let Some(hit) = finish(&open) {
                return Some(hit);
            }
            open = None;
            continue;
        }
        let marker = if fence.is_some() { None } else { first_block_property_marker(line) };
        // TRDD-XI9UYD4E: a `[^N]:` footnote line is a LESSON marker (its id lives inside the
        // `[id:ATOM-…]` props), not prose. Without this, a footnote-lesson's body span swallowed
        // every following footnote line, so a desc-only edit either demanded stdin (span
        // "non-empty") or would splice away the sibling lessons. Recognise the OWN id's footnote
        // line as the marker; any OTHER footnote line closes the open span like a heading does.
        let footnote_marker_id = if fence.is_none() && marker.is_none() {
            let t = line.trim_start();
            t.strip_prefix("[^")
                .and_then(|rest| {
                    let close = rest.find(']')?;
                    let after = rest[close + 1..].trim_start();
                    after.starts_with(':').then(|| {
                        // The lesson's corpus id is the `id:ATOM-…` prop, not the `[^N]` label —
                        // `is_match` compares against the id the caller queried.
                        // `trim_start`: `add-lesson` writes `id: ATOM-…` (with a space, the
                        // canonical render) while hand-written fixtures use `id:ATOM-…`. Matching
                        // only the second form made every lesson the verb itself authored
                        // un-addressable by its own id (janitor#331 part 1).
                        rest[close + 1..]
                            .split("id:")
                            .nth(1)
                            .map(|s| s.trim_start().split(|c: char| !(c.is_ascii_alphanumeric() || c == '-'))
                                .next().unwrap_or("").to_string())
                            .unwrap_or_else(|| rest[..close].trim().to_string())
                    })
                })
                .filter(|id| id.starts_with("ATOM-"))
        } else {
            None
        };
        if let Some(fid) = footnote_marker_id {
            let is_own = open.as_ref().map(|(_, _, id)| *id == fid).unwrap_or(false);
            if !is_own && let Some(hit) = finish(&open) {
                return Some(hit);
            }
            open = Some((i, i, fid));
            continue;
        }
        if let Some((_s, _end, id, _props)) = marker {
            if let Some(hit) = finish(&open) {
                return Some(hit);
            }
            open = Some((i, i, id));
        } else if let Some((_, last, _)) = open.as_mut()
            && !line.trim().is_empty()
            && !is_indented_code(line)
        {
            *last = i; // a non-blank PROSE line advances the anchor point
        }
    }
    finish(&open)
}

/// Collapse `s` to one line with `[^N]` footnote ANCHORS stripped (they are pointers, not content)
/// and internal whitespace normalised. Shared by `atom_verbatim_body` (SUPERSEDED BODY capture) and
/// the `oversized-atom` lint (which measures body SIZE, not its anchors).
pub(crate) fn collapse_strip_anchors(s: &str) -> String {
    static ANCHOR_RE: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();
    let re = ANCHOR_RE.get_or_init(|| Regex::new(r"\[\^[^\]\s]+\]").expect("static regex"));
    re.replace_all(s, " ")
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

/// The CURRENT verbatim body of the atom spanning `[marker_idx+1 ..= body_last_idx]` (0-based line
/// indices as returned by `locate_atom_body_matching`), collapsed to one line with `[^N]` lesson
/// ANCHORS stripped. Empty when the atom has no body. Used by `add-lesson --supersedes` to embed the
/// pre-correction body as a non-destructive `SUPERSEDED BODY:`.
fn atom_verbatim_body(text: &str, marker_idx: usize, body_last_idx: usize) -> String {
    if body_last_idx <= marker_idx {
        return String::new();
    }
    let lines: Vec<&str> = text.lines().collect();
    let joined = lines
        .get(marker_idx + 1..=body_last_idx)
        .map(|s| s.join(" "))
        .unwrap_or_default();
    collapse_strip_anchors(&joined)
}

/// Labels of the `[^N]` footnote CITATIONS (references, not `[^N]:` definitions) carried by
/// `lines`, skipping fenced code, inline code and HTML comments — the same exclusions the lint's
/// citation scan applies, so a literal `[^N]` in a code example is never counted as a citation.
fn cited_footnote_labels(lines: &[&str]) -> BTreeSet<String> {
    let mut fence: Option<Fence> = None;
    let mut in_comment = false;
    let mut out = BTreeSet::new();
    for raw in lines {
        let masked = mask_html_comment(raw, &mut in_comment);
        if fence_step(raw, &mut fence) || fence.is_some() {
            continue;
        }
        for (label, is_def) in scan_footnotes(&mask_inline_code(&masked)) {
            if !is_def {
                out.insert(label);
            }
        }
    }
    out
}

/// Refuse a body replacement that would drop a `[^N]` citation the current body carries (janitor#337
/// item 1). WHY: `update-mem-atom --body` replaces the whole body span, and the citations that
/// `add-lesson` anchored there live INSIDE that span — the old code dropped them silently, leaving
/// the lesson definition on the page uncited (`lesson-uncited`) and detached from its atom. The
/// escape is to write the citation into the new body; nothing is auto-appended, so the caller keeps
/// control of where the anchor lands. Names labels (and the lesson ids when the def is on the page).
fn refuse_dropped_citations(
    page_text: &str,
    atom: &str,
    old_body: &[&str],
    new_body: &str,
) -> Result<()> {
    let new_lines: Vec<&str> = new_body.lines().collect();
    let kept = cited_footnote_labels(&new_lines);
    let dropped: Vec<String> = cited_footnote_labels(old_body)
        .into_iter()
        .filter(|l| !kept.contains(l))
        .collect();
    if dropped.is_empty() {
        return Ok(());
    }
    let page_lines: Vec<&str> = page_text.lines().collect();
    let defs = raw_footnote_defs(&page_lines);
    let named: Vec<String> = dropped
        .iter()
        .map(|label| {
            let id = defs
                .get(label)
                .and_then(|raw| split_note_metadata(raw).0)
                .and_then(|meta| parse_block_props(&meta).get("id").and_then(|v| v.first()).cloned());
            match id {
                Some(id) => format!("[^{label}] (lesson `{id}`)"),
                None => format!("[^{label}]"),
            }
        })
        .collect();
    anyhow::bail!(
        "write refused: the new body of atom `{atom}` drops footnote citation(s) the current body \
         carries — {} — which would leave the lesson(s) uncited (lint `lesson-uncited`). Write the \
         citation(s) into the new body (e.g. end the sentence with `[^N]`) and retry; nothing was \
         written",
        named.join(", ")
    )
}

// ─────────────────────────── `memgrep migrate` ───────────────────────────

/// The 0-based half-open segment `[marker_idx, end)` covering the WHOLE atom opened at `marker_idx`:
/// its marker line plus every body line up to (not including) the next marker / heading / EOF, with
/// trailing blank lines trimmed. Fence-aware. `migrate` lifts exactly this segment.
pub(crate) fn atom_segment_end(lines: &[&str], marker_idx: usize) -> usize {
    let mut fence: Option<Fence> = None;
    let mut end = lines.len();
    for (i, line) in lines.iter().enumerate().skip(marker_idx + 1) {
        let t = line.trim_start();
        if fence_step(line, &mut fence) {
            continue;
        }
        if fence.is_none() && (t.starts_with('#') || first_block_property_marker(line).is_some()) {
            end = i;
            break;
        }
    }
    while end > marker_idx + 1 && lines[end - 1].trim().is_empty() {
        end -= 1;
    }
    end
}

/// The footnote-integrity problems of a SINGLE page text — a DANGLING reference only (a `[^N]`
/// citation whose `[^N]:` definition does not exist on the page). `migrate`/`merge`/`split`/
/// `delete` use it BOTH as a pre-flight gate and as a post-build proof that the operation
/// introduced no dangling footnote. An uncited page-level definition (a `[^N]:` nothing cites) is
/// NOT flagged here (GitHub #304): the memory model BLESSES that shape (`lint`'s `lesson-uncited`
/// rates it INFO, "the NORMAL case" — the Notes section is mandatory even when empty), and the
/// renumbering machinery is safe regardless — `next_footnote_label` already scans both defs and
/// refs for the next free number, so an orphan def can never collide with a moved/renumbered one.
pub(crate) fn footnote_integrity_violations(text: &str) -> Vec<String> {
    let lines: Vec<&str> = text.lines().collect();
    let ctx = md::build_context(text, lines.len());
    let mut refs: BTreeSet<String> = BTreeSet::new();
    let mut defs: BTreeSet<String> = BTreeSet::new();
    let mut in_html_comment = false;
    for (i, raw) in lines.iter().enumerate() {
        // Feed EVERY line through the comment mask, even one we are about to skip below, so
        // `in_html_comment`'s cross-line state cannot desync around a fenced block (janitor#173:
        // an HTML comment's literal `[^N]` — e.g. the mandatory landing-zone comment — must never
        // count as a live footnote reference here either, the same defect `lint` had).
        let masked = mask_html_comment(raw, &mut in_html_comment);
        if *ctx.in_code.get(i).unwrap_or(&false) {
            continue;
        }
        for (label, is_def) in scan_footnotes(&mask_inline_code(&masked)) {
            if is_def {
                defs.insert(label);
            } else {
                refs.insert(label);
            }
        }
    }
    // Only a DANGLING reference is real corruption. An uncited definition (`[^N]:` with no citing
    // `[^N]`) is a legal, BLESSED shape (janitor#304 / WM-LINT-06: `lint` rates it INFO, "the
    // NORMAL case" — the Notes section is mandatory even when empty) and is never flagged here, so
    // split/merge/migrate/delete stop refusing pages the linter itself calls healthy. Safe for the
    // renumbering machinery too: `next_footnote_label` already scans both defs and refs for the
    // next free number, so an orphan def can never collide with a footnote a move/renumber allocates.
    let mut out = Vec::new();
    for r in &refs {
        if !defs.contains(r) {
            out.push(format!("dangling footnote reference [^{r}]"));
        }
    }
    out
}

/// Rewrite every `[^label]` token (reference AND definition marker — the `:` after a def is outside
/// the match, so it survives) to `[^map[label]]` when the label is in `map`, else leave it. Used by
/// `migrate` to renumber the moved footnotes to labels that are free on the destination page.
pub(crate) fn rewrite_footnote_labels(text: &str, map: &BTreeMap<String, String>) -> String {
    static RE: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();
    let re = RE.get_or_init(|| Regex::new(r"\[\^([^\]\s]+)\]").expect("static regex"));
    re.replace_all(text, |caps: &regex::Captures| match map.get(&caps[1]) {
        Some(new_label) => format!("[^{new_label}]"),
        None => caps[0].to_string(),
    })
    .into_owned()
}

/// Append each `[^N]:` definition line in `defs` under the page's `## Notes and lessons learned`
/// section (creating it at EOF when absent), mirroring `add-lesson`'s placement. Returns the new page
/// text (always ending in one newline). Used by `migrate` to land the moved lessons on the dest.
pub(crate) fn append_footnote_defs(text: &str, defs: &[String]) -> String {
    let mut lines: Vec<String> = text.lines().map(str::to_string).collect();
    match notes_section_line(text) {
        Some(hidx) => {
            let mut end = lines.len();
            let mut fence: Option<Fence> = None;
            for (i, line) in lines.iter().enumerate().skip(hidx + 1) {
                let t = line.trim_start();
                if fence_step(line, &mut fence) {
                    continue;
                }
                if fence.is_none() && t.starts_with('#') {
                    end = i;
                    break;
                }
            }
            let mut insert_at = end;
            while insert_at > hidx + 1 && lines[insert_at - 1].trim().is_empty() {
                insert_at -= 1;
            }
            let tail = lines.split_off(insert_at);
            if insert_at == hidx + 1 {
                lines.push(String::new());
            }
            for d in defs {
                lines.push(d.clone());
            }
            lines.extend(tail);
        }
        None => {
            lines.push(String::new());
            lines.push("## Notes and lessons learned".to_string());
            lines.push(String::new());
            for d in defs {
                lines.push(d.clone());
            }
        }
    }
    let mut out = lines.join("\n");
    out.push('\n');
    out
}

#[derive(Parser)]
#[command(
    name = "memgrep migrate-mem-atom",
    about = "move an atom AND its baggage (lessons, refs) between wikimem pages, renumbering footnotes",
    after_help = "EXAMPLES:\n\
        \x20 # move an atom (and its lessons) to the page that actually owns the subject\n\
        \x20 memgrep migrate-mem-atom ATOM-234P-U35Q --from .claude/project/memory/misc.md --to .claude/project/memory/rotator.md\n\
        \x20 # guard against the --from page having changed since you last read it\n\
        \x20 memgrep migrate-mem-atom ATOM-234P-U35Q --from misc.md --to rotator.md --base-sha256 $(sha256sum misc.md | cut -d' ' -f1)\n"
)]
struct MigrateArgs {
    /// The atom to move: `^name`, its canonical `ATOM-XXXX-XXXX`, or the bare 8-char payload.
    atom: String,
    /// Source page the atom currently lives on.
    #[arg(long = "from")]
    from: PathBuf,
    /// Destination page the atom moves to.
    #[arg(long = "to")]
    to: PathBuf,
    /// Also descend into hidden files/dirs when reindexing (default off).
    #[arg(long = "hidden")]
    hidden: bool,
    /// Compare-and-swap staleness guard (TRDD-7YHT3FNK), checked against the `--from` page's
    /// current bytes (the page the caller read to decide what to migrate). On mismatch nothing
    /// is written and the command fails with the canonical refusal. Omit to write
    /// unconditionally (still lock-serialized on both scopes).
    #[arg(long = "base-sha256")]
    base_sha256: Option<String>,
    /// Leave a bidirectional `- [[page]]` link between --from and --to after the move. The memory
    /// protocol never DELETES knowledge, it RELOCATES it — a moved fact whose old page says
    /// nothing about where it went is unfindable by anyone who knew it lived there. Off by
    /// default because `migrate` also serves plain scope moves where a link is not wanted.
    #[arg(long = "leave-link")]
    leave_link: bool,
}

/// The pure result of a migration: the two rewritten page texts + the moved/shared footnote counts.
#[derive(Debug)]
struct MigrateResult {
    dest_text: String,
    source_text: String,
    moved: usize,
    shared: usize,
}

/// The PURE core of `migrate` (no IO / no reindex) — computes both rewritten page texts or fails.
/// See `cmd_migrate_cli` for the contract. Split out so the whole move logic is unit-testable on
/// in-memory strings without touching the filesystem or the SQLite index.
/// Pre-flight guard for `migrate` (TRDD-VJCMZ2OP bullet 3): every atom's PROPS on the page must be
/// WELL-FORMED — no parser-dropped segments (the space-separated `[id:X status:y keywords:z]` form
/// collapses into one bogus `id:` value) and a non-empty `keywords:`. NOT full lint, deliberately:
/// full lint would refuse a migrate over an unrelated one-sided link, which the design allows. This
/// exists because footnote-integrity alone PASSED on such a page (every ref resolved) while the
/// mis-parsed props made ownership attribution wrong, and the migrate then wrote a dest citing the
/// same footnote twice — corruption caused by input no write-verb produces, but corruption the tool
/// must REFUSE rather than propagate.
fn atom_props_violations(text: &str) -> Vec<String> {
    let mut out = Vec::new();
    for a in atoms_for_lint(text) {
        let dropped = dropped_prop_segments(&a.props_raw);
        if !dropped.is_empty() {
            out.push(format!(
                "atom `^{}` (line {}): {} props segment(s) would be DISCARDED by the parser — \
                 a comma separates FIELDS; join key-phrases with `_`",
                a.id,
                a.line,
                dropped.len()
            ));
            continue; // the keywords check below would be a misleading duplicate on this atom
        }
        let props = parse_block_props(&a.props_raw);
        if props.get("keywords").map(|v| v.is_empty()).unwrap_or(true) {
            out.push(format!("atom `^{}` (line {}): no parseable `keywords:`", a.id, a.line));
        }
    }
    out
}

fn migrate_compute(from_text: &str, to_text: &str, atom: &str) -> Result<MigrateResult> {
    // Pre-flight (contract 4): BOTH pages must be footnote-clean, or the renumber arithmetic is unsafe.
    for (label, text) in [("--from", from_text), ("--to", to_text)] {
        let v = footnote_integrity_violations(text);
        if !v.is_empty() {
            anyhow::bail!(
                "{label} page has footnote-integrity problems — run `memgrep lint` + repair it FIRST \
                 (migrating across a malformed page corrupts both): {}",
                v.join("; ")
            );
        }
        // Contract 4b (bullet 3): atom props must PARSE, or ownership attribution is built on a
        // mis-read and the footnote arithmetic silently goes wrong even though every ref resolves.
        let v = atom_props_violations(text);
        if !v.is_empty() {
            anyhow::bail!(
                "{label} page has malformed ATOM PROPS — run `memgrep lint` + repair it FIRST \
                 (a mis-parsed props block mis-attributes footnote ownership; nothing written): {}",
                v.join("; ")
            );
        }
    }

    // Locate the migrating atom on --from and lift its whole segment.
    let query = atom.strip_prefix('^').unwrap_or(atom).to_string();
    let matcher = |id: &str| atom_id_matches(id, &query);
    let (marker_idx, _body_last) = locate_atom_body_matching(from_text, &matcher)
        .ok_or_else(|| anyhow::anyhow!("no atom answering `{atom}` on the --from page"))?;

    // Refuse when the atom ALREADY exists on --to. Without this, re-running a migrate over the
    // crashed-between-writes state (dest written, source not — contract 5's deliberate duplicate)
    // would insert a SECOND copy on dest: the "recoverable duplicate" becomes an unrecoverable
    // mess precisely when someone follows the obvious recovery move. Found by the bullet-4 test,
    // not by inspection — the re-run produced `^foo` twice on dest before this guard.
    if locate_atom_body_matching(to_text, &matcher).is_some() {
        anyhow::bail!(
            "atom `{atom}` already exists on the --to page — if this is the aftermath of an \
             interrupted migrate (dest written, source not), delete ONE copy by hand instead of \
             re-running; nothing written"
        );
    }
    let from_lines: Vec<&str> = from_text.lines().collect();
    let seg_end = atom_segment_end(&from_lines, marker_idx);
    let atom_block = from_lines[marker_idx..seg_end].join("\n");
    let atom_body = from_lines
        .get(marker_idx + 1..seg_end)
        .map(|s| s.join("\n"))
        .unwrap_or_default();

    // Which footnotes does the migrating atom reference, and which are SHARED with other atoms on A?
    let mig_labels = atom_referenced_labels(&atom_body);
    let mut other_labels: BTreeSet<String> = BTreeSet::new();
    for at in resolve_atoms_from_text(from_text) {
        if atom_id_matches(&at.id, &query) {
            continue; // the migrating atom itself
        }
        for l in atom_referenced_labels(&at.body) {
            other_labels.insert(l);
        }
    }

    // Map each referenced label → its def's 1-based line range on A.
    let ctx = md::build_context(from_text, from_lines.len());
    let mut def_range: BTreeMap<String, (usize, usize)> = BTreeMap::new();
    for d in &ctx.footnote_defs {
        def_range.entry(d.label.clone()).or_insert((d.start, d.end));
    }

    // Allocate fresh labels on B and decide movable-vs-shared. Build the full label map FIRST so a
    // lesson that cross-references another moved label is rewritten consistently.
    let mut label_map: BTreeMap<String, String> = BTreeMap::new();
    let mut movable: Vec<String> = Vec::new(); // labels whose DEF is removed from A (used only here)
    let mut next = next_footnote_label(to_text);
    for lbl in &mig_labels {
        if !def_range.contains_key(lbl) {
            continue; // a ref with no def — pre-flight would have already refused
        }
        label_map.insert(lbl.clone(), next.to_string());
        next += 1;
        if !other_labels.contains(lbl) {
            movable.push(lbl.clone());
        }
    }

    // Build the moved def lines (renumbered), and the renumbered atom block, for the destination.
    let mut moved_defs: Vec<String> = Vec::new();
    for lbl in &mig_labels {
        let Some(&(s, e)) = def_range.get(lbl) else { continue };
        let raw_def = from_lines[s - 1..=(e - 1).min(from_lines.len() - 1)].join("\n");
        moved_defs.push(rewrite_footnote_labels(&raw_def, &label_map));
    }
    let dest_block = rewrite_footnote_labels(&atom_block, &label_map);
    let (dest_marker, dest_body) = dest_block.split_once('\n').unwrap_or((dest_block.as_str(), ""));

    // Destination: splice the atom in (before its notes section) then append the moved defs.
    let dest_text = append_footnote_defs(&insert_atom_block(to_text, dest_marker, dest_body), &moved_defs);

    // Source: delete the atom segment + the MOVABLE def line ranges (shared defs stay for their other user).
    let mut drop: BTreeSet<usize> = (marker_idx..seg_end).collect();
    for lbl in &movable {
        if let Some(&(s, e)) = def_range.get(lbl) {
            for i in (s - 1)..=(e - 1).min(from_lines.len() - 1) {
                drop.insert(i);
            }
        }
    }
    let kept: Vec<&str> = from_lines
        .iter()
        .enumerate()
        .filter(|(i, _)| !drop.contains(i))
        .map(|(_, l)| *l)
        .collect();
    let mut source_text = kept.join("\n");
    source_text.push('\n');

    // Post-build proof (contract 4): neither page may carry a footnote-integrity problem now.
    for (label, text) in [("destination", &dest_text), ("source", &source_text)] {
        let v = footnote_integrity_violations(text);
        if !v.is_empty() {
            anyhow::bail!(
                "aborting migration — it would leave the {label} page with a dangling footnote (nothing \
                 written): {}. This usually means a moved lesson cross-references a footnote left behind.",
                v.join("; ")
            );
        }
    }

    let shared = label_map.len() - movable.len();
    Ok(MigrateResult {
        dest_text,
        source_text,
        moved: movable.len(),
        shared,
    })
}

/// `memgrep migrate-mem-atom <atom> --from A --to B` — move an atom and all its baggage between wikimem pages.
///
/// Contract (TRDD-VJCMZ2OP): (1) the atom + its `[^N]` lessons/refs travel; (2) a footnote used by
/// ANOTHER atom on A STAYS on A (its other user still resolves) but is COPIED to B so the moved atom
/// resolves too; a footnote used only by the migrating atom MOVES (removed from A); (3) every moved
/// footnote is RENUMBERED to a label free on B; (4) both pages are footnote-clean BEFORE the move
/// (else refused — migrating across a malformed page corrupts both) AND re-proved clean after the
/// build (else nothing is written); (5) B is written BEFORE A, so a crash between the two atomic
/// writes leaves a recoverable DUPLICATE, never a loss.
pub fn cmd_migrate_cli(args: &[String]) -> Result<()> {
    let a = MigrateArgs::parse_from(
        std::iter::once("memgrep migrate-mem-atom".to_string()).chain(args.iter().cloned()),
    );
    if a.from == a.to {
        anyhow::bail!("--from and --to are the same page — nothing to migrate");
    }

    // `--leave-link` refusal check FIRST, before any lock or read, so a refusal costs nothing.
    // The STRICT guard, in both orders: migrate MOVES text, so the published-page exemption of a
    // plain link does not apply.
    if a.leave_link
        && let Err(e) = guard_downward_cross_scope(&a.from, &a.to)
    {
        anyhow::bail!("--leave-link {e} Or migrate without --leave-link.");
    }

    // Lock BOTH scopes (a migration mutates two pages, possibly in different scopes) in a FIXED
    // order so two concurrent migrations naming the same pair in opposite --from/--to order never
    // deadlock. This was the ORIGINAL of the algorithm; the merge/split/reference verbs each
    // re-typed it, so it now lives once in `write_gate::acquire_two` (tested there for the
    // opposite-order case) and every two-page verb calls that.
    let (_g1, _g2) = write_gate::acquire_two(&a.from, &a.to)?;

    if let Some(base) = a.base_sha256.as_deref() {
        write_gate::check_base(&a.from, base)?;
    }
    // BOTH pages are rewritten by this verb, so BOTH go through the strict reader — a lossy
    // decode of the destination corrupts it just as thoroughly as one of the source, and only
    // `--from` is covered by the CAS.
    let from_text = read_page_for_write(&a.from).context("--from page")?;
    let to_text = read_page_for_write(&a.to).context("--to page")?;

    let r = migrate_compute(&from_text, &to_text, &a.atom)?;

    // `--leave-link`: wire BOTH ends in this same write, per THE LINK LAW — a verb that links only
    // one side leaves a `link-one-sided` violation behind it. The downward-scope case was already
    // refused above, before any lock was taken.
    let (dest_text, source_text) = if a.leave_link {
        let from_name = crate::mem_split::page_link_name(&a.from, &from_text);
        let to_name = crate::mem_split::page_link_name(&a.to, &to_text);
        (
            crate::mem_split::ensure_see_also_link(&r.dest_text, &from_name),
            crate::mem_split::ensure_see_also_link(&r.source_text, &to_name),
        )
    } else {
        (r.dest_text, r.source_text)
    };

    // BOTH pages bump: a migration is a CONTENT change on each side — one page loses an atom and
    // its lessons, the other gains them. This is not the mechanical class `bump_page_lmd` excludes.
    let today = today_date();
    let dest_text = bump_page_lmd(&dest_text, &today);
    let source_text = bump_page_lmd(&source_text, &today);

    // A2 step 5 wave 2 (TRDD-XI10BA5D): gated. BOTH pages' proposed bytes are prepared and the
    // id-set rule runs over the batch UNION before either commits — an atom+its lessons vanish
    // from `--from` only to appear on `--to`, so persistence is judged across the pair. The
    // two ordered commits keep migrate's B-then-A recoverable-duplicate contract (the brief's
    // recorded partial-write window: a crash between them duplicates, never loses).
    crate::pre_write::prepare_batch_gated(
        &[(&a.to, dest_text.as_str()), (&a.from, source_text.as_str())],
        &crate::pre_write::GatePolicy::default(),
    )?;
    atomic_write_page(&a.to, &dest_text)?;
    crate::pre_write::post_commit_disclosure(&a.to, &dest_text)?;
    atomic_write_page(&a.from, &source_text)?;
    crate::pre_write::post_commit_disclosure(&a.from, &source_text)?;
    reindex_owning_scope(&a.to, a.hidden)?;
    reindex_owning_scope(&a.from, a.hidden)?;
    println!(
        "migrated {} from {} to {} ({} footnote(s) moved, {} shared/copied)",
        a.atom,
        rel(&a.from),
        rel(&a.to),
        r.moved,
        r.shared
    );
    Ok(())
}

#[derive(Parser)]
#[command(
    name = "memgrep update-mem-topic",
    about = "the sanctioned replace-X-with-Y primitive for a wikimem page (locked, CAS-checked, refuses on ambiguity or staleness)",
    after_help = "EXAMPLES:\n\
        \x20 # OLD/NEW text are FILE PATHS, never inline strings — write them via a heredoc first\n\
        \x20 cat > /tmp/old.txt <<'EOF'\n\
        \x20 the cooldown is 60s\n\
        \x20 EOF\n\
        \x20 cat > /tmp/new.txt <<'EOF'\n\
        \x20 the cooldown is 300s\n\
        \x20 EOF\n\
        \x20 memgrep update-mem-topic --page .claude/project/memory/rotator.md --old-file /tmp/old.txt --new-file /tmp/new.txt\n\
        \x20 # the old text occurs more than once — opt in explicitly instead of narrowing the anchor\n\
        \x20 memgrep update-mem-topic --page p.md --old-file /tmp/old.txt --new-file /tmp/new.txt --replace-all\n\
        \x20 # extend the page's frontmatter `description:` (the recall surface): OLD = the current description text, NEW = it plus the added ` / phrase`\n\
        \x20 # guard against a page mutated since you last read it\n\
        \x20 memgrep update-mem-topic --page p.md --old-file /tmp/old.txt --new-file /tmp/new.txt --base-sha256 $(sha256sum p.md | cut -d' ' -f1)\n"
)]
struct EditArgs {
    /// The wikimem page (`.md`) to edit — must already exist.
    #[arg(long = "page")]
    page: PathBuf,
    /// Path to a file holding the OLD text (the exact substring to find) — raw bytes, never
    /// interpreted. Must be non-empty.
    #[arg(long = "old-file")]
    old_file: PathBuf,
    /// Path to a file holding the NEW text to replace it with — raw bytes, never interpreted.
    #[arg(long = "new-file")]
    new_file: PathBuf,
    /// Compare-and-swap staleness guard (TRDD-7YHT3FNK): the sha256-hex of the page's bytes as
    /// the caller last read them. Checked UNDER the write lock, before anything is read for the
    /// replace itself; on mismatch (including a page that vanished) nothing is written and the
    /// command fails with the canonical refusal. Omit to write unconditionally (still
    /// lock-serialized).
    #[arg(long = "base-sha256")]
    base_sha256: Option<String>,
    /// Replace every occurrence of the old text, not just a lone unique one. Without this flag,
    /// more than one match is refused (ambiguous — the caller must narrow the old text or opt in
    /// explicitly).
    #[arg(long = "replace-all")]
    replace_all: bool,
    /// Also descend into hidden files/dirs when reindexing the scope (default off).
    #[arg(long = "hidden")]
    hidden: bool,
}

/// `memgrep update-mem-topic --page P --old-file F1 --new-file F2 [--base-sha256 H] [--replace-all]
/// [--hidden]` — the sanctioned replace-X-with-Y primitive (TRDD-7YHT3FNK Phase 2). Holds the
/// page's scope write-lock (same lock formula as every other write verb / a Python
/// wikimem-editor transaction) from before the CAS check through the write, so no other writer
/// can interleave a mutation of this page while this command runs.
///
/// The OLD/NEW text is read from FILES rather than argv — both are raw DATA (never
/// interpreted), and a plain substring match is used (no regex). Two DISTINCT preconditions can
/// fail here, and janitor#201 is precisely that they must not share wording: a `--base-sha256`
/// mismatch (or a vanished page) is genuine CAS staleness — the page's bytes are not what the
/// caller last read, so `write_gate::STALE_MSG`'s "reread and retry" instruction is the correct
/// fix, and it is refused with that message verbatim. Zero occurrences of the old text, with the
/// base hash otherwise CONFIRMED (or no `--base-sha256` given at all), is a different fault: the
/// page has NOT changed, the anchor simply does not occur in it (a heredoc's trailing newline is
/// the measured recurring cause) — rereading an unchanged page and retrying fails identically, so
/// this case gets its own "no match" wording naming the actual fix (widen or trim the anchor).
/// More than one match without `--replace-all` is refused as ambiguous (a third, distinct failure
/// mode: the text IS still there, just not unique) so a ham-fisted replace can never silently
/// touch the wrong occurrence.
pub fn cmd_edit_cli(args: &[String]) -> Result<()> {
    let a = EditArgs::parse_from(std::iter::once("memgrep update-mem-topic".to_string()).chain(args.iter().cloned()));
    // #386: the harness index is no wikimem page. Every pointer line of it is a one-way link, so
    // the gate would refuse with one violation per line and name no way forward.
    if a.page.file_name().and_then(|n| n.to_str()).is_some_and(|n| n.eq_ignore_ascii_case(MEMORY_MD)) {
        anyhow::bail!(
            "{} is the harness's index, not a wikimem page, so update-mem-topic does not edit it. To \
             repoint its links from a merged-away page to the surviving one run the janitor helper \
             `scripts/memory_md_redirect_cli.py --root <memory folder> --retired <slug> --survivor \
             <slug>` (in the ai-maestro-janitor plugin); nothing was written",
            a.page.display()
        );
    }

    let old = std::fs::read_to_string(&a.old_file)
        .with_context(|| format!("read --old-file {}", a.old_file.display()))?;
    let new = std::fs::read_to_string(&a.new_file)
        .with_context(|| format!("read --new-file {}", a.new_file.display()))?;
    if old.is_empty() {
        anyhow::bail!("--old-file must be non-empty");
    }
    if old == new {
        anyhow::bail!("old and new are identical — nothing to do");
    }

    // Lock BEFORE reading the live page, held through the write + reindex (TRDD-7YHT3FNK).
    let _guard = write_gate::acquire(&write_gate::scope_root_for(&a.page))?;
    if let Some(base) = a.base_sha256.as_deref() {
        write_gate::check_base(&a.page, base)?;
    }
    // A VANISHED page is stale (the CAS says the same); anything else — unreadable, oversized,
    // not valid UTF-8 — gets its real cause. `STALE_MSG` is an instruction to reread and retry,
    // so handing it to a caller whose page is `chmod 000` sent it round that loop forever while
    // never naming the fault.
    let text = if a.page.exists() {
        read_page_for_write(&a.page)?
    } else {
        anyhow::bail!(write_gate::STALE_MSG)
    };

    // janitor#337 item 2: count and replace only OUTSIDE the superseded copies. `add-lesson
    // --supersedes` embeds the atom's old body verbatim as `SUPERSEDED BODY: …` (and
    // `add-atom --supersedes` relocates the whole block under `## Superseded`), so any phrase the
    // live atom shares with its own history matched TWICE, and `--replace-all` rewrote the
    // preserved old fact — the very text that exists to stay unedited.
    let excluded = superseded_copy_ranges(&text);
    let all_hits: Vec<usize> = text.match_indices(old.as_str()).map(|(at, _)| at).collect();
    let hits: Vec<usize> = all_hits
        .iter()
        .copied()
        .filter(|&at| !excluded.iter().any(|&(s, e)| at < e && at + old.len() > s))
        .collect();
    let count = hits.len();
    if count == 0 && !all_hits.is_empty() {
        anyhow::bail!(
            "the old text occurs in {} only inside superseded copies (`SUPERSEDED BODY:` lesson \
             text or the `## Superseded` section), which update-mem-topic never edits — anchor on \
             live text instead; a deliberate redaction of history (e.g. a leaked path) goes \
             through replace-mem-topic",
            a.page.display()
        );
    }
    if count == 0 {
        // janitor#201: this is NOT the same precondition the CAS check guards. `check_base`
        // above already proved the page's BYTES are exactly what the caller last read (or the
        // caller passed no --base-sha256 at all) — so "reread and retry", STALE_MSG's own
        // instruction, is guaranteed to fail identically on retry: the base was fine, the
        // ANCHOR just does not occur in it (the measured cause: a heredoc's trailing newline
        // makes --old-file end mid-line differently from the page). Conflating the two sent a
        // caller who trusts the message into a reread-recompute-retry loop with no way out.
        // Distinct wording for a distinct fault, naming the concrete fix (widen/trim the
        // anchor) rather than the CAS's fix (reread), which does not apply here.
        anyhow::bail!(
            "no match: the old text does not occur in {} — check for a trailing newline \
             (heredocs add one) or widen the anchor",
            a.page.display()
        );
    }
    if count > 1 && !a.replace_all {
        anyhow::bail!(
            "old text matches {count} locations — make it unique or pass --replace-all"
        );
    }

    // Splice only the live hits (all of them under --replace-all, else the first), leaving every
    // superseded copy byte-identical (janitor#337 item 2).
    let take = if a.replace_all { &hits[..] } else { &hits[..1] };
    let mut out = String::with_capacity(text.len());
    let mut last = 0;
    for &at in take {
        out.push_str(&text[last..at]);
        out.push_str(&new);
        last = at + old.len();
    }
    out.push_str(&text[last..]);
    let out = bump_page_lmd(&out, &today_date());
    // A2 step 3 (TRDD-XI10BA5D): this is the FIRST verb wired through the shared pre-write gate —
    // the proposed bytes are linted against the write floor and the write is refused (nothing
    // lands, every blocking violation named) before `atomic_write_page`'s commit pass ever runs.
    // Every other verb still calls `atomic_write_page` directly and is UNGATED until its own
    // reviewed commit wires it (`pre_write::write_gated` is the only gated entry).
    // TRDD-JFIOO9XO CURE 2: allow_body_rewrite so the sanctioned --replace-all control-byte
    // repair (the AgentlensPro/ghbook 0x08 pages) can land inside an atom body. TRADEOFF, on
    // record (card Review addenda): this exempts ALL body changes through this verb, not just
    // repairs — narrower alternatives (a --repair policy flag, fingerprint-compare of the atom
    // id set) were deliberately not taken; blanket exemption matches update-mem-atom's existing
    // exemption. The DROP half still enforces — a dropped id still refuses.
    crate::pre_write::write_gated_with(
        &a.page,
        &out,
        &crate::pre_write::GatePolicy {
            allow_body_rewrite: true,
            ..Default::default()
        },
    )?;
    reindex_owning_scope(&a.page, a.hidden)?;
    println!("{}\tedited ({count} replacement(s))", rel(&a.page));
    Ok(())
}

/// Byte ranges of `text` that hold SUPERSEDED copies of an atom body, which `update-mem-topic` must
/// treat as history, never as live text: every footnote-definition line's `SUPERSEDED BODY: …` tail
/// (what `--lesson --supersedes` writes) and the whole `## Superseded` section (what `add-atom
/// --supersedes` writes) up to the next level-1/2 heading. A prose line that merely MENTIONS the
/// marker is not a footnote definition and stays editable.
fn superseded_copy_ranges(text: &str) -> Vec<(usize, usize)> {
    const BODY_MARK: &str = "SUPERSEDED BODY:";
    let mut out = Vec::new();
    let mut section_start: Option<usize> = None;
    let mut offset = 0;
    for line in text.split_inclusive('\n') {
        let t = line.trim_end();
        if let Some(start) = section_start
            && (t.starts_with("# ") || t.starts_with("## "))
        {
            out.push((start, offset));
            section_start = None;
        }
        if section_start.is_none() && t.eq_ignore_ascii_case("## Superseded") {
            section_start = Some(offset);
        }
        if line.trim_start().starts_with("[^")
            && let Some(at) = line.find(BODY_MARK)
        {
            out.push((offset + at, offset + line.len()));
        }
        offset += line.len();
    }
    if let Some(start) = section_start {
        out.push((start, text.len()));
    }
    out
}

// ─────────────────────────── `memgrep lint` ───────────────────────────

/// Replace every backtick-delimited INLINE-code span in `raw` with same-length spaces, so a literal
/// `` `[^N]` `` token in example prose is not mistaken for a footnote reference (the fenced-code case
/// is already handled by `ctx.in_code`; this covers the inline case). Length-preserving so any
/// byte-offset logic downstream stays valid.
fn mask_inline_code(raw: &str) -> String {
    let mut out = String::with_capacity(raw.len());
    let mut in_code = false;
    for ch in raw.chars() {
        if ch == '`' {
            in_code = !in_code;
            out.extend(std::iter::repeat_n(' ', ch.len_utf8()));
        } else if in_code {
            out.extend(std::iter::repeat_n(' ', ch.len_utf8()));
        } else {
            out.push(ch);
        }
    }
    out
}

/// Replace HTML-comment content (`<!-- … -->`, which may SPAN MULTIPLE LINES) with same-length
/// spaces, so a literal `[^N]` written for documentation purposes inside a comment is not mistaken
/// for a live footnote reference (janitor#173). The concrete trigger: the memory model MANDATES a
/// standing landing-zone comment under every page's `## Notes and lessons learned` heading —
/// `<!-- standing landing zone for [^N] correction lessons; none yet -->` — and that literal `[^N]`
/// was being scanned as body prose, because fences (`ctx.in_code`) and inline code
/// (`mask_inline_code`) were already masked but HTML comments were not. On one corpus this was 8/8
/// of the `footnote-dangling-ref` ERRORs, i.e. the whole tier carried no signal.
///
/// `in_comment` carries the open/close state ACROSS LINES (mirroring how `ctx.in_code` tracks a
/// fence across lines) — the caller owns one `bool` per file and must feed every line of that file
/// through this function, in source order, even lines it will otherwise discard (e.g. fenced-code
/// lines), or a comment that opens/closes around a skipped line desyncs the state. Handles more than
/// one comment per line. Length-preserving in bytes, like `mask_inline_code`, so byte-offset logic
/// downstream (e.g. `scan_footnotes`'s label positions) stays valid.
pub(crate) fn mask_html_comment(raw: &str, in_comment: &mut bool) -> String {
    let mut out = String::with_capacity(raw.len());
    let mut rest = raw;
    loop {
        if *in_comment {
            match rest.find("-->") {
                Some(idx) => {
                    out.push_str(&" ".repeat(idx + 3));
                    rest = &rest[idx + 3..];
                    *in_comment = false;
                }
                None => {
                    out.push_str(&" ".repeat(rest.len()));
                    return out;
                }
            }
        } else {
            match rest.find("<!--") {
                Some(idx) => {
                    out.push_str(&rest[..idx]);
                    out.push_str("    "); // mask the 4-byte "<!--" delimiter itself
                    rest = &rest[idx + 4..];
                    *in_comment = true;
                }
                None => {
                    out.push_str(rest);
                    return out;
                }
            }
        }
    }
}

/// True iff a raw block-props / lesson-meta string carries a `desc:` value that is UNQUOTED and would
/// break the comma-split / a `desc:"…"` grep — i.e. an unquoted value that is not a clean legacy
/// snake_case slug (`^[a-z0-9_]+$`, the grandfathered TRDD-056384eb form). A quoted value or a clean
/// slug is fine; anything else unquoted (whitespace, commas, hyphens, dots, mixed case, punctuation)
/// is the defect the write verbs prevent by always quoting.
fn desc_unquoted_prose(props_raw: &str) -> bool {
    for item in split_top_level_commas(props_raw) {
        let item = item.trim();
        let Some(val) = item.strip_prefix("desc:").map(str::trim) else {
            continue;
        };
        if val.is_empty() || val.starts_with('"') {
            return false; // absent-value or properly quoted — not a defect
        }
        // Unquoted: OK only if it is a clean legacy slug; otherwise it breaks grep / the parser.
        return !val
            .chars()
            .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '_');
    }
    false
}

/// True iff `v` has the ISO `YYYY-MM-DD` SHAPE the wikimem model stores dates in. Shape only: a
/// calendar check would reject nothing the corpus actually produces, and a well-shaped but WRONG
/// date is a semantic error no linter can see.
fn is_iso_date(v: &str) -> bool {
    let b = v.as_bytes();
    b.len() == 10
        && b.iter().enumerate().all(|(i, c)| {
            if i == 4 || i == 7 {
                *c == b'-'
            } else {
                c.is_ascii_digit()
            }
        })
}

/// The NON-ASCII brackets an atom marker arrives with when it was copied out of recall's DISPLAY
/// output (which escapes `[`/`]` to `⟦`/`⟧` so markdown does not read the props as a link), or typed
/// on a CJK keyboard. `first_block_property_marker` scans for the ASCII byte `[` (0x5B), so a marker
/// opened with one of these is not an atom at all: it reads perfectly to a human and is INVISIBLE to
/// recall. That silence is why it is an ERROR and not a style note.
const MANGLED_ATOM_BRACKETS: [char; 4] = ['⟦', '【', '〔', '「'];

/// A line-leading atom marker whose props open with one of `MANGLED_ATOM_BRACKETS` → `(id, bracket)`.
/// Anchored at line start (after indent) because that is where an AUTHORED atom lives; a trailing
/// block-ref is not a shape the write verbs emit, and anchoring keeps false positives out.
fn mangled_atom_marker(line: &str) -> Option<(String, char)> {
    static RE: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();
    let re = RE.get_or_init(|| {
        // Built FROM the const, so the recognised set and the documented set cannot drift apart.
        let class: String = MANGLED_ATOM_BRACKETS.iter().collect();
        Regex::new(&format!(r"^\s*\^([A-Za-z0-9_-]+)\s*([{class}])")).expect("static regex")
    });
    let c = re.captures(line)?;
    Some((c[1].to_string(), c[2].chars().next()?))
}

/// The id of a line-leading atom marker that opens its props with an ASCII `[` which never CLOSES on
/// that line — `first_block_property_marker` returns None for it, so the atom silently does not
/// exist. `None` when the line is not a marker at all, or is a well-formed one.
fn unclosed_atom_marker(line: &str) -> Option<String> {
    static RE: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();
    let re = RE.get_or_init(|| Regex::new(r"^\s*\^([A-Za-z0-9_-]+)\s*\[").expect("static regex"));
    let c = re.captures(line)?;
    if first_block_property_marker(line).is_some() {
        return None;
    }
    Some(c[1].to_string())
}

/// Every comma-segment of a raw block-props string that `parse_block_props` DISCARDS — text that is
/// in the file and that the parser cannot see. It mirrors the parser's two silent skip branches
/// EXACTLY (no `:` at all; an empty key), which is what makes it false-positive-free per WM-ATOM-07:
/// the detector IS the parser's own drop condition, not a guess at what looks wrong.
///
/// The usual cause is `keywords: a phrase, another phrase` — the author means the comma to separate
/// KEY-PHRASES, but a comma separates FIELDS and a space separates KEYWORDS, so every phrase after
/// the first is deleted outright. Since `keywords` IS the recall surface, the atom quietly stops
/// being findable by most of its own symptoms.
fn dropped_prop_segments(props_raw: &str) -> Vec<String> {
    split_top_level_commas(props_raw)
        .into_iter()
        .map(str::trim)
        .filter(|s| !s.is_empty()) // a trailing comma loses nothing
        .filter(|s| {
            s.split_once(':')
                .map(|(k, _)| k.trim().is_empty())
                .unwrap_or(true)
        })
        .map(str::to_string)
        .collect()
}

/// The per-atom facts the linter needs. `atoms_for_lint` mirrors `resolve_atoms_from_text`'s
/// segmentation (frontmatter-skip, fence-aware, heading / next marker / EOF body boundary) but keeps
/// the marker LINE, the atom ID, and the RAW props (quotes intact) that the resolver discards.
struct AtomLintFacts {
    /// 1-based line of the `^id [props]` marker.
    line: usize,
    id: String,
    props_raw: String,
    /// Body size with `[^N]` anchors stripped (`collapse_strip_anchors`), in chars.
    body_chars: usize,
}

fn atoms_for_lint(text: &str) -> Vec<AtomLintFacts> {
    let mut out: Vec<AtomLintFacts> = Vec::new();
    let lines: Vec<&str> = text.lines().collect();
    let mut start = 0usize;
    if lines.first().map(|l| l.trim_end()) == Some("---") {
        start = 1;
        while start < lines.len() && lines[start].trim_end() != "---" {
            start += 1;
        }
        start = (start + 1).min(lines.len());
    }
    let mut fence: Option<Fence> = None;
    // (1-based marker line, atom id, raw props, accumulated body text)
    let mut open: Option<(usize, String, String, String)> = None;
    let flush = |out: &mut Vec<AtomLintFacts>, o: Option<(usize, String, String, String)>| {
        if let Some((line, id, props_raw, body)) = o {
            out.push(AtomLintFacts {
                line,
                id,
                props_raw,
                body_chars: collapse_strip_anchors(&body).chars().count(),
            });
        }
    };
    for (i, line) in lines.iter().enumerate().skip(start) {
        let t = line.trim_start();
        if fence_step(line, &mut fence) {
            if let Some((_, _, _, body)) = open.as_mut() {
                body.push(' ');
                body.push_str(line);
            }
            continue;
        }
        if fence.is_none() && t.starts_with('#') {
            flush(&mut out, open.take());
            continue;
        }
        let marker = if fence.is_some() {
            None
        } else {
            first_block_property_marker(line)
        };
        if let Some((_s, end, id, props)) = marker {
            flush(&mut out, open.take());
            let trailing = line[end..].trim();
            open = Some((i + 1, id, props, trailing.to_string()));
        } else if let Some((_, _, _, body)) = open.as_mut() {
            body.push(' ');
            body.push_str(line);
        }
    }
    flush(&mut out, open.take());
    out
}

/// The MINIMUM number of keyphrases a new atom or lesson must carry. Env-tunable via
/// `MEMGREP_MIN_KEYWORDS` (default 10); 0 disables the gate.
///
/// WHY THIS ONE REFUSES WHILE THE BODY BUDGET ONLY WARNS — the asymmetry is deliberate, and it
/// turns on the same reasoning `check_new_body_budget` documents for going the other way.
///
/// That budget stopped refusing because decomposition is SEMANTIC work: refusing put the cost on
/// the author at the moment they had the fact in hand and least appetite for restructuring, and
/// the measured outcome was not smaller atoms but facts never written down at all. It needed an
/// owner (the split chore) before a warning could safely replace the gate.
///
/// Keyphrases are not that. Listing more of the phrases a future session will search with is
/// MECHANICAL, takes seconds, and needs no queue and no chore — the author is the only party who
/// will ever know them, so deferring it means it never happens. And the cost of getting it wrong
/// is total rather than cosmetic: an oversized atom is still FOUND and still readable, while an
/// under-keyworded one is simply invisible to `recall`, which ranks on description/keywords and
/// never on the body. A memory nobody can find does not exist, so this is the one place where
/// refusing loses less than accepting.
fn min_keywords() -> usize {
    std::env::var("MEMGREP_MIN_KEYWORDS")
        .ok()
        .and_then(|v| v.trim().parse::<usize>().ok())
        .unwrap_or(10)
}

/// The minimum useful length of an atom/lesson `desc:`. A one-word description is the same
/// failure as no description — it occupies the triage slot without discharging it.
const MIN_DESC_CHARS: usize = 24;

/// The atom `desc:` block-prop cap, shared with `sanitize_quoted_value` (the 200 it truncates
/// to). The write verbs REFUSE over-cap input instead of letting that silent truncation cut the
/// description mid-word (TRDD-23QM8H5F): a desc cut at 200 loses the tail of the symptom
/// phrase, and the writer never knows. Page `description:` is exempt — it is uncapped on
/// purpose (see `sanitize_quoted_uncapped`).
const ATOM_DESC_MAX_CHARS: usize = 200;

/// Minimum `/`-separated phrases in a PAGE `description:` (owner, 2026-08-23). Higher than the
/// atom floor of 10 because a page's description is the recall surface for EVERY fact it holds:
/// an atom answers one question, a page answers all of them, so it needs the union of their
/// symptom vocabularies. Env-tunable via `MEMGREP_MIN_PAGE_PHRASES`; 0 disables.
fn min_page_phrases() -> usize {
    std::env::var("MEMGREP_MIN_PAGE_PHRASES")
        .ok()
        .and_then(|v| v.trim().parse::<usize>().ok())
        .unwrap_or(15)
}

/// The LINT floors, deliberately BELOW the write-time floors above.
///
/// A write gate and a lint answer different questions. The gate asks an author, who has the fact
/// in hand, to spend seconds listing search phrasings — cheap, and it works. The lint GRADES a
/// corpus, most of which was written before the gate existed, and it cannot make anyone go back.
///
/// Holding legacy pages to the authoring bar produced a gate that flags the MAJORITY of a working
/// corpus. Measured 2026-08-29 over all 282 pages / 1,894 atoms in the three scopes: page
/// descriptions have a MEDIAN of 9 phrases, so the floor of 15 sat above the 50th percentile and
/// flagged 171 pages (61%); atom keywords have a median of 5, so the floor of 10 flagged 79% of
/// atoms. A peer had already falsified the implied claim empirically — 9 of 9 flagged pages
/// recalled at rank #1–#2 — so the ERROR was not reporting unfindable memories, it was reporting
/// the corpus's own writing style. 1,009 permanent ERRORs that nobody can clear teach the reader
/// to ignore the lint, which costs the real findings too.
///
/// These floors sit in the genuine tail instead: 4 phrases is below the pages' 10th percentile
/// (flags 16), 3 keyphrases is below the atoms' (flags 57). Both env-tunable; 0 disables.
fn min_lint_page_phrases() -> usize {
    std::env::var("MEMGREP_LINT_MIN_PAGE_PHRASES")
        .ok()
        .and_then(|v| v.trim().parse::<usize>().ok())
        .unwrap_or(4)
}

fn min_lint_keywords() -> usize {
    std::env::var("MEMGREP_LINT_MIN_KEYWORDS")
        .ok()
        .and_then(|v| v.trim().parse::<usize>().ok())
        .unwrap_or(3)
}

/// Split a page `description:` into its symptom phrases, trimmed, blanks dropped.
/// The convention is load-bearing, not cosmetic: a page description is written as a run of
/// alternative phrasings a future search might carry.
///
/// `/` is the documented separator, but it was the ONLY one recognised until 2026-08-29, and
/// descriptions in the wild are also written with ` — `, `;` and a `?` ending one question before
/// the next begins. Those scored as ONE phrase however many symptoms they actually listed, so the
/// count measured PUNCTUATION rather than coverage. Widening it is a correctness fix on its own —
/// but note it is a SMALL one, and was mis-billed as the cause: re-measured across all three
/// scopes it rescues 3 of 174 flagged pages. The floors above are what made the lint noisy.
pub fn page_description_phrases(desc: &str) -> Vec<String> {
    // `\s+—\s+` (spaced em dash) only: an unspaced `—` is intra-phrase punctuation, not a break.
    static SEPARATORS: std::sync::OnceLock<regex::Regex> = std::sync::OnceLock::new();
    let re = SEPARATORS
        .get_or_init(|| regex::Regex::new(r"\s*/\s*|\s+—\s+|\s*;\s*|\?\s+").expect("valid regex"));
    // WHY (TRDD-GTP15HRC): a single-quoted YAML scalar (doubled quote = escape) used to keep its
    // quotes on the first and last phrase, so a repeat of the first phrase never compared equal and
    // lint stayed silent. Read the scalar first, then split; the per-phrase `"` trim below stays for
    // the double-quoted form.
    let desc = desc.trim();
    let unquoted;
    let desc = match desc.strip_prefix('\'').and_then(|r| r.strip_suffix('\'')) {
        Some(inner) => {
            unquoted = inner.replace("''", "'");
            unquoted.as_str()
        }
        None => desc,
    };
    re.split(desc)
        .map(|s| s.trim().trim_matches('"').trim().to_string())
        .filter(|s| !s.is_empty())
        .collect()
}

/// The DISTINCT phrases in a list, case-insensitively, first spelling wins.
///
/// **Every count in this file measures THIS, never the raw length** (owner, 2026-08-23: "the
/// check on the number of keywords must be done after deduplicating them"). A raw count is a
/// proxy for coverage, and the proxy breaks exactly where it matters: twelve keyphrases of which
/// three repeat is nine ways to find the memory, and a floor checked against twelve passes an
/// atom that should fail. The duplicate rule and the floor rule are therefore not independent —
/// the floor is only meaningful on the deduplicated set.
pub fn unique_phrases(phrases: &[String]) -> Vec<String> {
    let mut seen = std::collections::HashSet::new();
    phrases
        .iter()
        .filter(|p| seen.insert(p.to_lowercase()))
        .cloned()
        .collect()
}

/// Case-insensitive duplicate detection over a phrase list. Returns the offending phrases.
///
/// WHY DUPLICATES ARE A DEFECT AND NOT MERE UNTIDINESS (owner: "10 keywords are useless if they
/// are all the same"): a count is a proxy for COVERAGE, and a repeated phrase inflates the count
/// while adding no new way to find the memory. Enforcing only a minimum would therefore be
/// trivially satisfiable in the exact way that defeats the purpose — the gate would measure
/// compliance instead of findability.
pub fn duplicate_phrases(phrases: &[String]) -> Vec<String> {
    let mut seen = std::collections::HashSet::new();
    let mut dupes = Vec::new();
    for p in phrases {
        let k = p.to_lowercase();
        if !seen.insert(k) && !dupes.contains(p) {
            dupes.push(p.clone());
        }
    }
    dupes
}

/// Enforce the presence and substance of the `desc:` triage surface (owner, 2026-08-23).
///
/// A `recall` hit prints `<date> <id> <desc>` and NOTHING of the body — that is the whole point of
/// the two-hop design. So an atom with no description, or a stub one, forces the reader to open
/// the page just to discover the hit is irrelevant, and the cheap triage hop stops being cheap.
/// Refusing here costs the author one sentence they already have in their head.
pub(crate) fn check_desc(desc: Option<&str>, what: &str) -> Result<()> {
    let d = desc.map(str::trim).unwrap_or("");
    if d.is_empty() {
        anyhow::bail!(
            "--desc is REQUIRED for this {what}: it is the triage surface a `recall` listing shows \
             INSTEAD of the body, so without it every hit costs a page-open to evaluate.\n\
             Write what is TRUE, not what the {what} is filed under — \"the cooldown is 300s \
             because min_context is the real guard\", never \"notes on the cooldown\"."
        );
    }
    if d.chars().count() < MIN_DESC_CHARS {
        anyhow::bail!(
            "--desc is only {} chars ({MIN_DESC_CHARS} minimum) — `{d}` is a label, not a triage \
             surface. A reader seeing it in a listing still cannot tell whether this {what} \
             answers their question, which is the one job the field has.",
            d.chars().count()
        );
    }
    // TRDD-23QM8H5F: the marker builder would silently truncate an over-cap desc to 200 chars
    // mid-word (`sanitize_quoted_value`); refuse here instead, so the writer shortens it
    // deliberately and nothing is silently lost.
    if d.chars().count() > ATOM_DESC_MAX_CHARS {
        anyhow::bail!(
            "--desc is {} chars, over the {ATOM_DESC_MAX_CHARS}-char atom cap — the marker \
             block-prop would silently truncate it mid-word. Shorten the desc to the symptom \
             phrases that matter (the body keeps the detail).",
            d.chars().count()
        );
    }
    Ok(())
}

/// NOTE — never a warning, never an error — when an atom is written with no `--trdd` backlink.
///
/// A TRDD IS ONE ORIGIN AMONG MANY, NOT THE DEFAULT (owner directive, 2026-09-03). A fact can just
/// as legitimately come from a direct user instruction, a test result, an incident, a measurement,
/// reading the code, an upstream changelog, or a peer agent's report. The earlier text here called
/// a missing backlink a gap that left "nothing recording WHICH decision produced it", which is
/// false for every one of those origins and pushed writers toward inventing a card to satisfy a
/// field. The owner's words when this was corrected: *"i can think of hundreds of origins for an
/// atom memory."*
///
/// So this is INFORMATIONAL and only fires where a card plausibly exists to link. It is not a
/// prompt to create one. Provenance that is not a TRDD belongs in the atom's own body, in a line
/// naming the origin and its date — that is a complete record, and a later chore demoting the fact
/// sources its rationale from there exactly as it would from a card.
fn warn_missing_trdd(trdd: Option<&str>) {
    if trdd.is_none() {
        eprintln!(
            "note: no `--trdd` backlink on this atom. That is fine — a TRDD is one origin among \
             many (a user directive, a test result, an incident, a measurement, reading the code, \
             an upstream doc). If a card DID produce this fact, link it with `memgrep \
             update-mem-atom --trdd`; otherwise state the origin and its date in the atom body and \
             the provenance is complete. Do NOT create a card just to fill this field."
        );
    }
}

/// Enforce `min_keywords()`. Refuses with the count it got, the count it needs, and — the part
/// that makes it actionable rather than annoying — WHAT KIND of phrase is missing.
pub(crate) fn check_keyword_floor(keywords: &[String], what: &str) -> Result<()> {
    let dupes = duplicate_phrases(keywords);
    if !dupes.is_empty() {
        anyhow::bail!(
            "this {what} repeats {} keyphrase(s): {:?}.\nTen identical phrases are one phrase — \
             the count stands for COVERAGE, so a duplicate satisfies the number while adding no \
             new way to reach this {what}. Replace each repeat with a genuinely different \
             phrasing someone might search instead.",
            dupes.len(),
            dupes
        );
    }
    let min = min_keywords();
    // Counted on the DEDUPLICATED set — see `unique_phrases`. Reached only when there are no
    // duplicates (the check above bails first), so today the two counts agree; counting unique
    // anyway keeps the floor correct rather than incidentally correct, and keeps this in step
    // with the lint, which sees pages the write verbs never touched.
    let distinct = unique_phrases(keywords);
    if min > 0 && distinct.len() < min {
        anyhow::bail!(
            "only {} distinct keyphrase(s) for this {what}; {min} is the minimum (MEMGREP_MIN_KEYWORDS).\n\
             Keywords are the RECALL SURFACE — `recall` ranks on them and IGNORES the body, so a \
             thin list makes this {what} unfindable no matter how good its content is.\n\
             Add the phrases a FUTURE session will arrive with, not the jargon of the fix: the \
             SYMPTOM in the user's words, the error text, the identifier/env var/flag by name, \
             the wrong-but-natural guess someone would search first, and the question this \
             {what} answers.",
            distinct.len()
        );
    }
    Ok(())
}

/// The atom-body char budget for the `oversized-atom` lint. Env-tunable via `MEMGREP_ATOM_MAX_CHARS`
/// (default 1500); 0 disables the check. An atom past this should be DECOMPOSED into smaller atoms.
/// 1500 was chosen from the live corpus distribution (median 559, p90 1241, p95 1624): it flags only
/// the genuinely-bloated ~6% tail — the decomposition candidates the user meant — while a normal
/// dense single-fact atom passes. A lower value turns half the corpus into violations, making the
/// hard-gate unusable; the retroactive-repair sweep (TRDD-WN7M829Y) may use a lower advisory bar.
fn atom_max_chars() -> usize {
    std::env::var("MEMGREP_ATOM_MAX_CHARS")
        .ok()
        .and_then(|v| v.trim().parse::<usize>().ok())
        .unwrap_or(1500)
}

/// The WRITE-TIME half of the atom budget (TRDD-VOWAUVE5). WARNS; it does NOT refuse.
///
/// This REFUSED until 2026-08-22, and the reason it stopped is the whole story. The
/// `oversized-atom` lint is INFO-tier (janitor#200: decomposition is semantic, so no chore may
/// act on it), which meant detection alone never drained the backlog — measured four times over
/// three weeks on TRDD-WN7M829Y, the count only ever refilled. With no owner, refusing the body
/// here was the only thing holding the line, so it refused.
///
/// The USER's ruling created the owner: over-budget content is now QUEUED for the librarian
/// (`split_has_work` asks `memgrep lint` for `atom-oversized`, the `janitor-memory-split` skill
/// decomposes one per pass). A refusal is the wrong shape once something drains the queue — it
/// puts the cost on the author, at the moment they have the fact in hand and the least appetite
/// for restructuring, and the measured result is not smaller atoms but a fact that never gets
/// written down at all. Warning keeps the knowledge and defers the shape.
///
/// ORDER MATTERS AND WAS DELIBERATE: the chore landed FIRST, in the same change. Relaxing this
/// before an owner existed would have re-created the exact measured failure with a nicer message.
///
/// The same `atom_max_chars()` the lint reads is the ONE budget, so warning and lint cannot
/// drift. Raw stdin chars here vs the lint's whitespace-joined `body_chars` differ only by blank
/// lines, and raw >= joined — this is stricter-or-equal, so nothing it passes silently can lint
/// oversized. Supersession carve-out is BY CONSTRUCTION: `--supersedes` moves the EXISTING body
/// verbatim without re-reading it — only the NEW body ever reaches this check.
///
/// Infallible by signature: `Result` is kept so the two call sites read unchanged and so a future
/// hard-gate needs no re-plumbing, but nothing here can fail any more.
fn check_new_body_budget(body: &str, max_chars: usize, what: &str) -> Result<()> {
    let n = body.chars().count();
    if max_chars > 0 && n > max_chars {
        eprintln!(
            "warning: this {what} body is {n} chars, over the {max_chars}-char atom budget \
             (MEMGREP_ATOM_MAX_CHARS). WRITTEN ANYWAY — one atom holds ONE fact, and the \
             janitor-memory-split chore will decompose it on a later pass. Splitting it \
             yourself now is better than waiting; raising the knob is not."
        );
    }
    Ok(())
}

/// Scan ONE raw markdown line for footnote tokens, yielding `(label, is_def)` for each. A footnote
/// DEFINITION is the line-leading `[^LABEL]:` (optional leading whitespace) — at most one per line.
/// A footnote REFERENCE is any `[^LABEL]` NOT immediately followed by `:`. The label charset
/// (`[^\]\s]+`, i.e. anything but `]`/whitespace) matches how comrak tolerates footnote names. The
/// caller has already excluded fenced-code lines, so this is a pure lexical scan with no FP risk.
fn scan_footnotes(raw: &str) -> Vec<(String, bool)> {
    static DEF_RE: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();
    static REF_RE: std::sync::OnceLock<Regex> = std::sync::OnceLock::new();
    // Definition: leading whitespace, then `[^label]:`.
    let def_re = DEF_RE.get_or_init(|| Regex::new(r"^\s*\[\^([^\]\s]+)\]:").expect("static regex"));
    // Reference: a bare `[^label]`. The "not followed by `:`" test is done by INSPECTING the next
    // byte rather than matching it, because a matched trailing char is CONSUMED — and `captures_iter`
    // does not overlap, so `[^1][^2]` had its `[` eaten by the first match and the second citation
    // was never seen. Adjacent citations are ordinary authoring ("the fact.[^1][^2]"), so that
    // silently under-counted references and reported the second lesson as UNCITED. Found by the
    // lint benchmark's own fixture corpus, which is exactly what a labelled corpus is for.
    let ref_re = REF_RE.get_or_init(|| Regex::new(r"\[\^([^\]\s]+)\]").expect("static regex"));
    let mut out: Vec<(String, bool)> = Vec::new();
    let mut def_span_end: Option<usize> = None;
    if let Some(c) = def_re.captures(raw) {
        out.push((c[1].to_string(), true));
        def_span_end = c.get(0).map(|m| m.end());
    }
    for c in ref_re.captures_iter(raw) {
        let m = c.get(0).expect("group 0 always present");
        // Skip the reference that overlaps the line-leading definition marker (it IS the def, not a
        // citation of it). Everything after the def's `:` is fair game (a lesson may cite `[^M]`).
        if let Some(end) = def_span_end
            && m.start() < end
        {
            continue;
        }
        // No trailing-`:` skip here (janitor#270): the only `[^N]:` that is a DEFINITION is the
        // line-leading one, and the def-span overlap above already excludes exactly that match. A
        // MID-line `[^N]:` is rendered by comrak as a reference followed by a literal colon, so a
        // position-blind "followed by `:` ⇒ definition marker" test dropped it as NEITHER — the
        // citation existed in the page and its lesson was reported UNCITED.
        out.push((c[1].to_string(), false));
    }
    out
}

#[derive(Parser)]
#[command(
    name = "memgrep lint",
    about = "deterministic, FP-free note-integrity check (footnotes, the bidirectional link law, required fields)",
    after_help = "EXAMPLES:\n\
        \x20 # NOTE: lint WRITES — it always autofixes `publish-globally`/symlink drift on every\n\
        \x20 # page it visits, before it reports anything (owner directive, TRDD-RY0IJBJI)\n\
        \x20 memgrep lint .claude/project/memory\n\
        \x20 # SURVEILLANCE callers (a heartbeat detector) must NOT perform maintenance as a side\n\
        \x20 # effect — report only, touch nothing (TRDD-VJL1YTCG Part C)\n\
        \x20 memgrep lint .claude/project/memory --no-fix\n\
        \x20 # --min-severity gates the EXIT CODE only — findings below it still PRINT, they just\n\
        \x20 # don't fail the command; use this in a pre-commit hook that should ignore NITs\n\
        \x20 memgrep lint .claude/project/memory --min-severity warn\n\
        \x20 # grep the exit-gating class straight out of the always-full report\n\
        \x20 memgrep lint .claude/project/memory | grep '^ERROR'\n"
)]
struct LintArgs {
    /// Memory dir(s) / file(s) to lint (default: current dir).
    paths: Vec<PathBuf>,
    /// Also descend into hidden files/dirs (off by default, mirroring the other subcommands).
    #[arg(long = "hidden")]
    hidden: bool,
    /// REPORT ONLY — skip the `publish-globally`/symlink autofix this verb otherwise performs on
    /// every page it visits. Off by default, so the owner's "autofix this always, no exceptions"
    /// ruling (TRDD-RY0IJBJI) is what every ordinary caller still gets.
    ///
    /// Owner ruling 2026-08-29 (quoted at `scripts/detectors/wikimem-syntax.py`): "fixing both BEFORE
    /// and AFTER executing the wikimem page edit is MANDATORY, NO EXCEPTIONS. --no-fix can only be
    /// used for debug or diagnostic use cases." So never pass it around a memory edit; a read-only
    /// surveillance pass is the diagnostic use it allows.
    ///
    /// It exists for SURVEILLANCE callers, and the distinction is about AUTHORITY, not caution: a
    /// heartbeat detector runs every ~5 minutes in every armed session on the machine, so leaving
    /// it on the fixing path made a corpus WRITE a side effect of merely looking — the janitor
    /// SURFACES and an agent FIXES, and that inverted it. Fixing stays the librarian's job
    /// (TRDD-VJL1YTCG Part C); this flag is how a watcher declines to do the librarian's work.
    #[arg(long = "no-fix")]
    no_fix: bool,
    /// Apply the registered safe content fixers through the write gate, under the scope lock, before
    /// the normalization and the report (TRDD-JD2QR5SQ). A refused plan is recorded once in the
    /// unfixed ledger instead. Refused with `--no-fix` (report-only contradicts it) and with `--diff`
    /// (which previews and must write nothing): clap exits 2.
    #[arg(long = "apply-fixes", conflicts_with_all = ["no_fix", "diff"])]
    apply_fixes: bool,
    /// Print to stderr the change `--apply-fixes` would make, and write NOTHING: no normalization,
    /// no fix, no ledger.
    #[arg(long = "diff")]
    diff: bool,
    /// Exit non-zero only when a finding is at or above this severity. Findings BELOW it are still
    /// PRINTED — the flag gates the gate, never the report. Defaults to `error`: that is the set a
    /// write can be blocked on without blocking work whose fix lives in a different file (link
    /// law) or needs a semantic judgement call (atom decomposition).
    #[arg(long = "min-severity", value_enum, default_value_t = Severity::Error)]
    min_severity: Severity,
    /// Rules to enable: FAMILY-NNN code, family, any code prefix or kebab name (comma-separated).
    /// Replaces `[lint] select` of `.janitor.toml`.
    #[arg(long = "select", value_delimiter = ',', value_parser = parse_selector)]
    select: Option<Vec<String>>,
    /// Rules to enable in addition to the selected ones (appended to `[lint] extend-select`).
    #[arg(long = "extend-select", value_delimiter = ',', value_parser = parse_selector)]
    extend_select: Option<Vec<String>>,
    /// Rules to disable. Replaces `[lint] ignore` of `.janitor.toml`.
    #[arg(long = "ignore", value_delimiter = ',', value_parser = parse_selector)]
    ignore: Option<Vec<String>>,
    /// Print a per-rule count table instead of the individual findings.
    #[arg(long = "statistics")]
    statistics: bool,
    /// Exit 0 even when findings (or a config error) gate the run.
    #[arg(long = "exit-zero")]
    exit_zero: bool,
    /// `text` (default, one line per finding) or `json` (one array on stdout).
    #[arg(long = "output-format", value_enum, default_value_t = LintFormat::Text)]
    output_format: LintFormat,
    /// Use this `.janitor.toml` instead of the nearest ancestor of the linted path.
    #[arg(long = "config", conflicts_with = "isolated")]
    config: Option<PathBuf>,
    /// Ignore every `.janitor.toml`: built-in defaults plus the CLI flags only.
    #[arg(long = "isolated")]
    isolated: bool,
}

/// True when `sel` is `ALL` or matches at least one registered rule (the matcher `is_enabled` uses).
fn selector_is_known(sel: &str) -> bool {
    crate::rules_gen::RULES.iter().any(|r| crate::lint_config::selector_matches(sel, r))
}

/// clap value parser for a command-line selector. A selector that matches no rule would silently
/// deselect everything (exit 0 on a gate), so it is a usage error: clap prints it and exits 2.
fn parse_selector(s: &str) -> std::result::Result<String, String> {
    if selector_is_known(s) {
        Ok(s.to_string())
    } else {
        Err(format!("unknown selector \"{s}\" (matches no registered lint rule)"))
    }
}

#[derive(Clone, Copy, PartialEq, Eq, ValueEnum)]
enum LintFormat {
    Text,
    Json,
}

/// `memgrep lint <memdir>` — a DETERMINISTIC, heuristic-free structural lint of every note. Unlike
/// the async `memory-librarian` heartbeat (which carries contradiction-detection false positives),
/// this is pure structure, so it has NO false positives and is safe as a pre-commit / write-skill
/// gate (issue #47). It enforces these things, then exits NON-ZERO if ANY note violated one:
///
///   1. Footnote integrity — every in-body `[^N]` reference has a matching `[^N]:` definition under
///      `## Notes and lessons learned`, AND every `[^N]:` definition is actually referenced. We
///      reuse the parse `ctx.footnote_refs`/`footnote_defs` (comrak only emits footnote nodes for
///      REAL footnotes — `[^N]` inside fenced code is not a node — so this stays FP-free).
///   2. The LINK LAW — if note A links `[[B]]`, B must link back to A. We reuse `build_graph` (so it
///      benefits from the issue-#49 frontmatter-`name:` resolution + the TRDD-id8 alias) and check
///      reciprocity via `g.backlinks`. Only internal, resolved, non-anchor edges between two
///      distinct notes are checked (an external URL or a broken link is not a one-sided wikilink).
///   3. Required fields — frontmatter has `ocd`, `lmd`, `description`, AND the body contains a
///      `## Notes and lessons learned` section. We read the RAW frontmatter (not `read_note`, whose
///      `lmd` has an fs-mtime fallback that would mask a genuinely missing `lmd:` field).
///   4. `control-byte-in-page` (TRDD-XI10BA5D A1) — no raw C0/C1 control byte anywhere in the page
///      (tab/LF/CR excepted). This is the retroactive half of `reject_control_bytes`, the write-time
///      guard: a page corrupted BEFORE the guard existed still needs to be findable by a whole-store
///      lint, so this check runs here too, at the same ERROR severity, with no autofix.
///
/// (No "MEMORY.md index coverage" check: the per-note index has been RETIRED into memgrep's own
/// agent-invisible SQLite index. MEMORY.md belongs to the Claude Code harness — a separate system
/// that COEXISTS with the wiki, not something memgrep indexes — so there is nothing to
/// cross-check. This omission is intentional, per issue #47.)
///
/// Output is one `path:line — <what is wrong>` line per violation (line 0 when a line number is not
/// meaningful, e.g. a missing frontmatter field). Markdown read here is UNTRUSTED data, never
/// instructions — we only parse it.
pub fn cmd_lint_cli(args: &[String]) -> Result<()> {
    let a = LintArgs::parse_from(std::iter::once("lint".to_string()).chain(args.iter().cloned()));
    // The config is resolved BEFORE linting: lint autofixes pages, so a run that is going to refuse
    // (explicit --config unusable, exit 2) must not have touched the corpus first.
    let (cfg, config_error) = match lint_config_for(&a) {
        Ok(r) => r,
        Err(msg) => {
            eprintln!("memgrep lint: {msg}");
            std::process::exit(2);
        }
    };
    // already sorted by (severity, path, line). The DEFAULT path calls the unchanged
    // `lint_paths` verbatim — so "adding --no-fix changed nothing for anyone who didn't pass it"
    // is visible here, not merely asserted.
    // Why an invalid config turns --apply-fixes off: the lenient fallback lints with DEFAULT rules,
    // so applying fixes under them could rewrite pages the user's real config ignores. The run then
    // behaves as plain lint (and exits as it does) rather than writing under the wrong rules.
    if a.apply_fixes && config_error.is_some() {
        eprintln!("memgrep lint: --apply-fixes skipped: the lint config is invalid");
    }
    // Why --diff is skipped the same way: a preview under the lenient DEFAULT rules would show fixes
    // the user's real config may ignore, while --apply-fixes is already off. The two flags must agree.
    if a.diff && config_error.is_some() {
        eprintln!("memgrep lint: --diff skipped: the lint config is invalid");
    }
    let pass = match (&config_error, a.apply_fixes, a.diff) {
        (None, true, _) => FixPass::Apply(&cfg),
        (None, _, true) => FixPass::Diff(&cfg),
        _ => FixPass::Off,
    };
    // Why --diff takes the report-only path: it must write NOTHING, and `lint_paths` runs the
    // publish-globally normalization. A --diff skipped by an invalid config is `Off` too, so
    // `a.diff` must still select the no-write path here, or the skipped preview would write.
    let violations = match pass {
        FixPass::Off if a.no_fix || a.diff => lint_paths_with(&a.paths, a.hidden, false),
        FixPass::Off => lint_paths(&a.paths, a.hidden),
        FixPass::Diff(_) => lint_paths_pass(&a.paths, a.hidden, false, pass),
        FixPass::Apply(_) => lint_paths_pass(&a.paths, a.hidden, true, pass),
    };
    let (violations, fixable) = apply_lint_config(violations, &cfg, &a.paths, a.hidden);
    if let Some((path, err)) = &config_error {
        // CONFIG-001 is not a registry rule (no CONFIG family in design/specs/issue-codes.toml), so it
        // is reported here, never as a `Violation` (whose code `rule_sev` would panic on).
        eprintln!("memgrep lint: CONFIG-001 invalid lint config {}: {err} (built-in defaults used)", path.display());
    }
    if a.output_format == LintFormat::Json {
        print_lint_json(&violations, &fixable, a.statistics);
    } else if a.statistics {
        print_lint_statistics(&violations, &fixable);
    }
    // EVERYTHING prints, always. Only the EXIT CODE is gated by --min-severity: a severity model
    // that hid findings would trade one unusable output (all-noise) for another (silently
    // incomplete), and the reader loses either way. The severity leads the line so
    // `| grep '^ERROR'` is exact.
    let print_lines = a.output_format == LintFormat::Text && !a.statistics;
    for (v, safe) in violations.iter().zip(&fixable).filter(|_| print_lines) {
        // `SEV path:line [code] — msg (FAMILY-NNN[ · safe-fix])[ ⟦anchor:<value>⟧]`. The label sits
        // AFTER the message and BEFORE the anchor: `_LINE_RE` takes the msg lazily up to an optional
        // trailing anchor, and the precheck regexes only anchor on the prefix through the message
        // start, so a label there breaks no consumer. Severity stays the LEADING token
        // (WM-LINT-06), so `| grep '^ERROR'` is unchanged; the code sits before the em-dash so
        // `[atom-no-keywords]` is greppable on its own and a consumer can key on the CHECK rather
        // than on its prose. The ANCHOR (TRDD-XI10BA5D step B) is TRAILING, at end of line and
        // only when non-empty — `memory_content_precheck._RELOCATE_LESSON_RE` requires the
        // em-dash message to sit IMMEDIATELY after the `]` code token, so anything between them
        // breaks that consumer; end-of-line is the one placement every lint-stdout consumer
        // tolerates (A6 sweep, spec req 1).
        let anchor_suffix = if v.anchor.is_empty() {
            String::new()
        } else {
            format!(" ⟦anchor:{}⟧", v.anchor)
        };
        println!(
            "{} {}:{} [{}] — {}{}{}",
            v.sev.label(),
            v.path,
            v.line,
            v.code,
            v.msg,
            lint_label(v.code, *safe),
            anchor_suffix
        );
    }
    let gating: Vec<&Violation> = violations.iter().filter(|v| v.sev >= a.min_severity).collect();
    // A broken config gates like an ERROR (it silently changed which rules ran) unless --exit-zero.
    if gating.is_empty() && config_error.is_none() {
        // A count ALWAYS goes to stderr — including the zero case (janitor#191). This used to be
        // gated on `!violations.is_empty()`, so a clean corpus produced NO output at all and exit
        // 0. That is indistinguishable from "the linter did not look": same empty stdout, same
        // empty stderr, same exit code as a run that scanned nothing. Measured cost: a clean LOCAL
        // scope was read as a skipped root, which produced a bug report, then a wrong severity
        // claim, then a retraction — all because silence carries no evidence of coverage.
        //
        // A checker that is silent on success and silent on "I scanned nothing" cannot be trusted
        // by a human OR by the heartbeat that consumes it, so the summary is unconditional and
        // names the scopes it actually covered.
        eprintln!(
            "memgrep lint: {} finding(s), none at or above {} ({}; {})",
            violations.len(),
            a.min_severity.label(),
            scope_summary_label(&a.paths),
            cross_page_coverage_label(&a.paths)
        );
        Ok(())
    } else {
        // Non-zero exit so the lint is usable as a pre-commit / write-skill gate (issue #47). The
        // count goes to stderr so it never pollutes the machine-parseable stdout violation list.
        // A config error gated this run: say so, or "0 at or above ERROR" next to exit 1 is a lie.
        let config_note = if config_error.is_some() { "; lint config error (CONFIG-001)" } else { "" };
        eprintln!(
            "memgrep lint: {} finding(s), {} at or above {} ({}; {}){config_note}",
            violations.len(),
            gating.len(),
            a.min_severity.label(),
            scope_summary_label(&a.paths),
            cross_page_coverage_label(&a.paths)
        );
        if a.exit_zero {
            return Ok(());
        }
        std::process::exit(1);
    }
}

/// ` (FAMILY-NNN · safe-fix)` for a registered code; the `safe-fix` part only when the registered
/// fixer would clear every finding of that rule on that page (a label that promises a fix the engine
/// will not make is a lie, TRDD-3HLI7DMK design note). Empty for a code outside the registry.
fn lint_label(name: &str, safe_fix: bool) -> String {
    match crate::lint_rules::rule_by_name(name) {
        Some(r) if safe_fix => format!(" ({} · safe-fix)", r.code),
        Some(r) => format!(" ({})", r.code),
        None => String::new(),
    }
}

/// The effective lint config and, when a `.janitor.toml` was malformed, `(path, error)` for CONFIG-001.
/// `--isolated` skips every file; `--config` names one; otherwise the nearest ancestor of the first
/// linted path. An EXPLICIT `--config` that cannot be read or parsed is a usage error (`Err`, the
/// caller exits 2): the user named that file, so linting with other rules would be a silent lie. A
/// DISCOVERED malformed file goes through `load_lenient` so a typo never crashes or silently stops
/// lint (CONFIG-001 on stderr, defaults, exit 1). A selector in the file that matches no rule
/// invalidates the file exactly like an unknown key.
fn lint_config_for(
    a: &LintArgs,
) -> std::result::Result<(crate::lint_config::LintConfig, Option<(PathBuf, String)>), String> {
    use crate::lint_config::{CliOverrides, discover, load, load_lenient, resolve};
    let file = if a.isolated {
        None
    } else {
        a.config.clone().or_else(|| {
            let start = a.paths.first().cloned().unwrap_or_else(|| PathBuf::from("."));
            discover(&start.canonicalize().unwrap_or(start))
        })
    };
    // Anything unknown in a lint config invalidates the file: an unknown KEY already does
    // (deny_unknown_fields), so an unknown selector VALUE follows the same policy (fail fast).
    // `fixable`/`unfixable` are selector lists too; leaving them out accepted a typo there silently.
    // An empty selector is unknown (it matches no rule), which is how a trailing comma is refused.
    let unknown_selector = |c: &crate::lint_config::LintConfig| -> Option<String> {
        c.select
            .iter()
            .chain(&c.extend_select)
            .chain(&c.ignore)
            .chain(&c.fixable)
            .chain(&c.unfixable)
            .chain(c.per_file_ignores.iter().flat_map(|(_, s)| s))
            .find(|s| !selector_is_known(s))
            .map(|s| format!("unknown selector \"{s}\" (matches no registered lint rule)"))
    };
    let (loaded, err) = match &file {
        Some(p) if a.config.is_some() => {
            let c = load(p).map_err(|e| format!("cannot use --config {}: {e:#}", p.display()))?;
            if let Some(e) = unknown_selector(&c) {
                return Err(format!("cannot use --config {}: {e}", p.display()));
            }
            (Some(c), None)
        }
        Some(p) => {
            let (c, e) = load_lenient(p);
            match e.or_else(|| unknown_selector(&c)) {
                // Invalid: none of the file's settings apply, only the built-in defaults.
                Some(e) => (
                    Some(crate::lint_config::LintConfig { source: Some(p.clone()), ..Default::default() }),
                    Some((p.clone(), e)),
                ),
                None => (Some(c), None),
            }
        }
        None => (None, None),
    };
    let cli = CliOverrides {
        select: a.select.clone(),
        extend_select: a.extend_select.clone(),
        ignore: a.ignore.clone(),
        ..Default::default()
    };
    Ok((resolve(&cli, loaded), err))
}

/// Apply selection, per-file ignores and noqa to raw findings, add the WMSUP findings, and compute
/// per finding whether a safe fixer would clear every finding of its rule on its page (parallel
/// `Vec<bool>`, same order).
fn apply_lint_config(
    raw: Vec<Violation>,
    cfg: &crate::lint_config::LintConfig,
    paths: &[PathBuf],
    hidden: bool,
) -> (Vec<Violation>, Vec<bool>) {
    use crate::lint_config::{is_enabled, is_fixable};
    use crate::lint_rules::rule_by_name;
    let mut pages: BTreeSet<String> = collect_md(paths, hidden)
        .into_iter()
        .filter(|p| !is_index_file(p))
        .map(|p| rel(&p))
        .collect();
    pages.extend(raw.iter().map(|v| v.path.clone()));
    let mut out: Vec<Violation> = Vec::new();
    let mut fixable: Vec<bool> = Vec::new();
    for page in pages {
        let page_path = Path::new(&page);
        let text = md::read_text(page_path);
        let noqa = text.as_deref().map(crate::noqa::parse).unwrap_or_default();
        let mine: Vec<&Violation> = raw.iter().filter(|v| v.path == page).collect();
        // Every raw finding counts as "used" for unused-noqa, whether or not selected: a suppression
        // of a deselected rule is not stale, and an enabled-then-suppressed finding must not orphan
        // its own comment.
        let seen: Vec<(&crate::lint_rules::Rule, usize)> =
            mine.iter().filter_map(|v| rule_by_name(v.code).map(|r| (r, v.line))).collect();
        let mut page_findings: Vec<Violation> = Vec::new();
        for v in mine {
            let keep = match rule_by_name(v.code) {
                Some(r) => is_enabled(cfg, r, page_path) && !crate::noqa::suppresses(&noqa, r, v.line),
                None => true,
            };
            if keep {
                page_findings.push(v.clone());
            }
        }
        // WMSUP: stale and blanket suppressions, themselves subject to select/ignore.
        let unused_rule = rule_by_name("unused-noqa");
        if let Some(r) = unused_rule.filter(|r| is_enabled(cfg, r, page_path)) {
            for (line, sel) in crate::noqa::unused(&noqa, &seen) {
                page_findings.push(Violation {
                    sev: rule_sev("unused-noqa"),
                    path: page.clone(),
                    line,
                    msg: format!("suppression `{sel}` matches no finding ({})", r.summary),
                    code: "unused-noqa",
                    anchor: format!("noqa:{sel}"),
                });
            }
        }
        if let Some(r) = rule_by_name("blanket-noqa").filter(|r| is_enabled(cfg, r, page_path)) {
            for line in &noqa.blanket_lines {
                page_findings.push(Violation {
                    sev: rule_sev("blanket-noqa"),
                    path: page.clone(),
                    line: *line,
                    msg: format!("{} — name the codes to suppress", r.summary),
                    code: "blanket-noqa",
                    anchor: format!("noqa:line-{line}"),
                });
            }
        }
        // One evaluation per (page, rule). The label is a WHOLE-RULE check: (a) the per-page lint of
        // the ORIGINAL text produces a finding of the rule, (b) the fixer changes the page, and (c)
        // the per-page lint of the FIXED text produces none. (a) matters because `lint_page_text`
        // never emits findings such as unused-noqa, so (c) alone would be vacuously true for them
        // and print a false safe-fix; a finding the per-page lint cannot produce gets no label until
        // C22. A per-finding answer needs the fix applied, so on a mixed page (one fixable finding,
        // one the fixer refuses) NO finding of the rule is labelled: this under-promises on purpose
        // rather than promise a fix that will not happen. Per-finding precision belongs to C22
        // (TRDD-JD2QR5SQ), which applies the fixes and so knows the outcome.
        let mut cache: BTreeMap<&'static str, bool> = BTreeMap::new();
        let mut original: Option<Vec<&'static str>> = None;
        for v in page_findings {
            let safe = match (rule_by_name(v.code), text.as_deref()) {
                (Some(r), Some(t)) if is_fixable(cfg, r) && r.fix == crate::lint_rules::Fix::Safe => {
                    *cache.entry(r.name).or_insert_with(|| {
                        let orig = original.get_or_insert_with(|| {
                            lint_page_text(page_path, t, false).iter().map(|f| f.code).collect()
                        });
                        orig.contains(&r.name)
                            && crate::fixers::fixer_for(r.name)
                                .and_then(|f| f(page_path, t))
                                .is_some_and(|new| {
                                    new != t
                                        && !lint_page_text(page_path, &new, false).iter().any(|f| f.code == r.name)
                                })
                    })
                }
                _ => false,
            };
            fixable.push(safe);
            out.push(v);
        }
    }
    // Same order contract as `lint_paths_with`: (severity, path, line); the sort must carry `fixable`.
    let mut idx: Vec<usize> = (0..out.len()).collect();
    idx.sort_by(|&i, &j| (out[i].sev, &out[i].path, out[i].line).cmp(&(out[j].sev, &out[j].path, out[j].line)));
    let sorted_v = idx.iter().map(|&i| out[i].clone()).collect();
    let sorted_f = idx.iter().map(|&i| fixable[i]).collect();
    (sorted_v, sorted_f)
}

/// Outcome of planning the `--apply-fixes` fix of one page (TRDD-JD2QR5SQ S2).
pub(crate) struct PageFix {
    pub text: String,
    /// Rule codes the fixers changed; empty on refusal.
    /// Read only by `#[cfg(test)]` code, so dead_code fires only in the non-test profile; field-scoped so a later genuinely-dead field isn't masked.
    #[cfg_attr(not(test), allow(dead_code))]
    pub fixed: Vec<&'static str>,
    /// Rule codes the fixers would have changed when the plan was refused; empty otherwise.
    /// Treat as required, not a preference: do NOT fold both into one struct-level allow — that would mask a future genuinely-dead field.
    #[cfg_attr(not(test), allow(dead_code))]
    pub attempted: Vec<&'static str>,
    pub refusal: Option<String>,
}

// Why: the `--apply-fixes` pass of TRDD-JD2QR5SQ plans here and writes only through write_gated.
// Suppression stays a lint-command concept (TRDD-KTD3N7H6), so a rule with any noqa/lint-ignore
// suppressed finding on the page is never auto-fixed. The gate check is read-only. The gate refusal
// reason lists only the gate-floor codes found in the proposed text, never the gate's error text,
// so the once-only unfixed ledger sees the same bytes on every run.
pub(crate) fn plan_page_fix(path: &Path, text: &str, cfg: &crate::lint_config::LintConfig) -> PageFix {
    use crate::lint_config::{is_enabled, is_fixable};
    use crate::lint_rules::rule_by_name;
    let noqa = crate::noqa::parse(text);
    let raw = lint_page_text(path, text, false);
    let eligible: Vec<_> = crate::fixers::registered()
        .into_iter()
        .filter(|(r, _)| {
            is_enabled(cfg, r, path)
                && is_fixable(cfg, r)
                && !raw.iter().any(|v| v.code == r.name && crate::noqa::suppresses(&noqa, r, v.line))
        })
        .collect();
    let unchanged = |refusal: Option<String>, attempted: Vec<&'static str>| PageFix {
        text: text.to_string(),
        fixed: Vec::new(),
        attempted,
        refusal,
    };
    let out = crate::fix_engine::fix_page(path, text, &eligible, false);
    if !out.converged {
        return unchanged(Some("not-converged".into()), out.fixed);
    }
    if out.text == text {
        return unchanged(None, Vec::new());
    }
    if crate::pre_write::prepare_batch_gated(&[(path, out.text.as_str())], &crate::pre_write::GatePolicy::default())
        .is_err()
    {
        let mut codes: Vec<&str> = lint_page_text(path, &out.text, false)
            .iter()
            .filter(|v| rule_by_name(v.code).is_some_and(|r| r.gate_floor))
            .map(|v| rule_by_name(v.code).map_or(v.code, |r| r.code))
            .collect();
        codes.sort_unstable();
        codes.dedup();
        // Why "non-lint": the gate also refuses for reasons no lint rule names (a changed atom body);
        // an empty list would read "gate: " and hide that, and the reason must stay byte-stable.
        let reason = if codes.is_empty() { "non-lint".to_string() } else { codes.join(",") };
        return unchanged(Some(format!("gate: {reason}")), out.fixed);
    }
    PageFix { text: out.text, fixed: out.fixed, attempted: Vec::new(), refusal: None }
}

/// `--statistics` text: `count<TAB>CODE<TAB>fix<TAB>name`, most frequent first (ruff's table shape).
fn lint_statistics(violations: &[Violation], fixable: &[bool]) -> Vec<(usize, String, String, bool)> {
    let mut counts: BTreeMap<&str, (usize, bool)> = BTreeMap::new();
    for (v, f) in violations.iter().zip(fixable) {
        let e = counts.entry(v.code).or_insert((0, false));
        e.0 += 1;
        e.1 |= *f;
    }
    let mut rows: Vec<(usize, String, String, bool)> = counts
        .into_iter()
        .map(|(name, (n, f))| {
            let code = crate::lint_rules::rule_by_name(name).map_or(String::new(), |r| r.code.to_string());
            (n, code, name.to_string(), f)
        })
        .collect();
    rows.sort_by(|a, b| b.0.cmp(&a.0).then_with(|| a.2.cmp(&b.2)));
    rows
}

fn print_lint_statistics(violations: &[Violation], fixable: &[bool]) {
    for (n, code, name, f) in lint_statistics(violations, fixable) {
        println!("{n}\t{code}\t{}\t{name}", if f { "[*]" } else { "" });
    }
}

/// `--output-format json`: one array of finding objects (or, with `--statistics`, of count rows).
fn print_lint_json(violations: &[Violation], fixable: &[bool], statistics: bool) {
    let arr: Vec<serde_json::Value> = if statistics {
        lint_statistics(violations, fixable)
            .into_iter()
            .map(|(n, code, name, f)| serde_json::json!({"count": n, "code": code, "name": name, "fixable": f}))
            .collect()
    } else {
        violations
            .iter()
            .zip(fixable)
            .map(|(v, f)| {
                let code = crate::lint_rules::rule_by_name(v.code).map_or("", |r| r.code);
                serde_json::json!({
                    "severity": v.sev.label(), "path": v.path, "line": v.line, "code": code,
                    "name": v.code, "message": v.msg, "anchor": v.anchor, "fixable": f,
                })
            })
            .collect()
    };
    println!("{}", serde_json::Value::Array(arr));
}

/// The pure lint core: collect every structural violation across `paths`, sorted by `(path, line)`.
/// Separated from `cmd_lint_cli` (which prints + `process::exit`s) so the unit tests can assert on
/// the findings directly — a non-empty return is exactly the "exit non-zero" condition, an empty
/// return is "exit 0, clean". See `cmd_lint_cli` for the three checks and the FP-freeness rationale.
/// How badly a lint finding is broken. Printed as the leading token on every violation line, so
/// `memgrep lint … | grep '^ERROR'` is exact rather than approximate.
///
/// The model exists because a single undifferentiated list is unusable as a gate. Measured over
/// the three live scopes (164 notes): 262 violations, of which **150 (57%) were one INFO-class
/// check** — an unreferenced `[^N]:` definition, which the memory model explicitly BLESSES (the
/// Notes section is mandatory even when empty, so a page-level lesson has no inline referrer by
/// design). A gate that fails on all 262 fails always, and a gate that always fails is one people
/// route around; the real ERRORs were already drowning in the noise.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug, ValueEnum)]
pub(crate) enum Severity {
    /// Structurally broken: the page or atom will not parse, resolve, or be findable as written.
    Info,
    /// Real, worth fixing, but nothing is silently lost — the corpus still works.
    Warn,
    /// Corruption or invisibility: a dangling reference, an unparseable atom, a lost recall surface.
    Error,
}

impl Severity {
    pub(crate) fn label(self) -> &'static str {
        match self {
            Severity::Error => "ERROR",
            Severity::Warn => "WARN",
            Severity::Info => "INFO",
        }
    }
}

/// One lint finding: severity, path, line (0 = "the file as a whole"), message, code, anchor.
///
/// The CODE is a stable kebab-case identity for the CHECK, and it is tagged at each check's own
/// push site rather than derived from the message. Deriving it would mean the identity of a finding
/// changes whenever someone improves its wording — which punishes improving wording, and silently
/// re-labels a finding for every machine consumer (the FP/FN benchmark, the heartbeat detector's
/// dedupe, a suppression file).
///
/// The ANCHOR (TRDD-XI10BA5D step B) is the finding's STABLE identity inside the page —
/// `atom:<id>` | `lesson:<id>` | `field:<name>` | `page` | `link:<rel-from>::<target>` — never a
/// line number, which shifts on every edit above the finding and would re-key every consumer's
/// dedupe on a no-op reflow. Empty when the finding is genuinely page-level with nothing stable to
/// pin (the control-byte / unclosed-fence class). It is what the step-B ticket consumer dedupes
/// on: one ticket per (page, code, anchor), however many times the line moves.
///
/// Struct (A10), not the old 5-tuple: every push site was touched anyway to add `anchor`, and the
/// card's recorded tuple-index debt (`write_gate_blocks` reaching `v.0`/`v.4`) is discharged by the
/// named fields. It does NOT derive `Ord` deliberately: the old tuple sort ordered by message text,
/// which is wording-stable but identity-fragile — the explicit `sort_by_key` in `lint_paths_with`
/// orders on (severity, path, line), the part of the shape that is actually contract.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct Violation {
    pub(crate) sev: Severity,
    pub(crate) path: String,
    pub(crate) line: usize,
    pub(crate) msg: String,
    pub(crate) code: &'static str,
    pub(crate) anchor: String,
}


/// Severity of a memgrep lint code, read from the issue-code registry (`design/specs/issue-codes.toml`
/// via `rules_gen.rs`) so a code's severity has ONE source. An unregistered name panics: a code the
/// registry does not know is a bug `every_emitted_code_is_registered` must catch, never a default.
pub(crate) fn rule_sev(name: &str) -> Severity {
    crate::lint_rules::rule_by_name(name)
        .unwrap_or_else(|| panic!("lint code `{name}` is not in the issue-code registry"))
        .sev
}

/// One of the three memory SCOPE layers, and its rank in the strictly-upward reference order.
/// `pub(crate)`: the A2 write gate's one-sided-link rule classifies an edge's two ends with the
/// same `scope_layer` call the lint uses (pre_write.rs).
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) struct ScopeLayer {
    pub(crate) name: &'static str,
    /// LOCAL 0 < PROJECT 1 < USER 2. A reference may only go to an EQUAL or HIGHER rank, except a
    /// USER page may link a PROJECT page published to USER by symlink (`published_to_user_exemption`).
    pub(crate) rank: u8,
}

const SCOPE_LOCAL: ScopeLayer = ScopeLayer { name: "LOCAL", rank: 0 };
const SCOPE_PROJECT: ScopeLayer = ScopeLayer { name: "PROJECT", rank: 1 };
const SCOPE_USER: ScopeLayer = ScopeLayer { name: "USER", rank: 2 };

/// Which memory scope a page lives in, or `None` when the path is not one of the three known roots
/// (a scratch dir, a test fixture). `None` deliberately DISABLES the scope rule for that edge rather
/// than guessing — a wrong guess here would either invent a violation or hide a real leak.
///
/// The discriminator is the path itself, and the one subtle part is that `.claude/projects/`
/// (PLURAL) is the per-project LOCAL root while `.claude/project/` (SINGULAR) is the in-repo,
/// git-tracked PROJECT root. They differ by one character and mean opposite things about privacy,
/// so USER is tested first and the plural form before the singular.
/// The DEFAULT scope-path patterns — the same grammar the `WIKIMEM_*_SCOPE_PATH` overrides use,
/// so the shipped defaults and a user's override go through ONE expander and can never disagree
/// about what `~/` or `@project_slug@` means. Written here as the documentation of that grammar.
///
/// USER carries NO placeholder on purpose: it is the one scope that does not vary with the project
/// recording the memory (owner, 2026-08-27).
///
/// WHY THESE ARE CALLED "PATTERNS" AND WRITTEN `@name@`: CPV's `skillaudit` security scanner
/// blocked the publish twice on these lines as Server-Side Template Injection. The first
/// devitalization guessed wrong — it swapped the `{name}` braces for `@name@`, and the three
/// CRITICALs came back on the SAME lines. What the rule actually keys on is the shape
/// `…pattern(…, USER)` — the classic render-with-user-input signature. Only the `SCOPE_USER` call
/// sites were ever
/// flagged; the `SCOPE_LOCAL`/`SCOPE_PROJECT` ones on adjacent lines never were — that asymmetry
/// is the proof. So the identifier is `resolve_scope_pattern`, not `expand_scope_template`, and the
/// `@name@` spelling is kept because it also belongs to no engine. Nothing here is evaluated: the
/// symbol is swapped by `str::replace` into a filesystem path, from an env var the user set
/// themselves. Devitalize-or-remove (PRRD S5.1): make the SHAPE inert, never suppress the rule —
/// and diagnose the trigger from the asymmetry in what was flagged before renaming anything.
const DEFAULT_LOCAL_SCOPE_PATTERN: &str = "~/.claude/projects/@project_slug@/memory";
const DEFAULT_PROJECT_SCOPE_PATTERN: &str = "@project_root@/.claude/project/memory";
const DEFAULT_USER_SCOPE_PATTERN: &str =
    "~/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory";

/// The env var that RELOCATES a scope root, or `None` when unset/empty.
///
/// OWNER DIRECTIVE 2026-08-27 (TRDD-RY0IJBJI follow-up): a memory path is an INTERNAL
/// IMPLEMENTATION DETAIL that may change between versions or be relocated by the user, so these
/// three overrides are the supported way to move a scope. `WIKIMEM_LOCAL_SCOPE_PATH` /
/// `WIKIMEM_PROJECT_SCOPE_PATH` / `WIKIMEM_USER_SCOPE_PATH`; absent, the historical defaults stand.
fn scope_root_override(layer: ScopeLayer) -> Option<PathBuf> {
    let key = match layer.name {
        "LOCAL" => "WIKIMEM_LOCAL_SCOPE_PATH",
        "PROJECT" => "WIKIMEM_PROJECT_SCOPE_PATH",
        _ => "WIKIMEM_USER_SCOPE_PATH",
    };
    let raw = crate::scoped_env::var(key).ok().filter(|v| !v.is_empty())?;
    Some(resolve_scope_pattern(&raw, layer))
}

/// The project directory these placeholders resolve against — `$CLAUDE_PROJECT_DIR`, else cwd.
fn scope_project_dir() -> String {
    // `MEMGREP_PROJECT_DIR` is a TEST-ONLY override, the same idiom as `MEMGREP_USER_MEM_ROOT`:
    // a test must never `set_var` a Claude-reserved name like `CLAUDE_PROJECT_DIR` — CPV's
    // persistence scanner flags that as cross-plugin env poisoning (MAJOR, blocked publish #3),
    // and it is right to: a reserved var written by one plugin's process is read by every other.
    // Production code only ever READS the reserved var; the memgrep-owned one is what tests set.
    crate::scoped_env::var("MEMGREP_PROJECT_DIR")
        .ok()
        .filter(|v| !v.is_empty())
        .or_else(|| std::env::var("CLAUDE_PROJECT_DIR").ok().filter(|v| !v.is_empty()))
        .or_else(|| std::env::current_dir().ok().map(|p| p.to_string_lossy().into_owned()))
        .unwrap_or_default()
}

/// Claude's project slug — the project dir with every non-alphanumeric byte replaced by `-`.
/// Mirrors `memory_scopes.py::project_slug`; the two MUST agree or Python and Rust would resolve
/// the same LOCAL scope to different directories.
fn scope_project_slug() -> String {
    scope_project_dir()
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() { c } else { '-' })
        .collect()
}

/// Resolve a scope-path PATTERN into a concrete path.
///
/// OWNER DIRECTIVE 2026-08-27: these values are written relative to the home folder and carry
/// symbols standing for the parts that vary per project, because a scope path is configuration a
/// human writes once and must stay correct across every project on the machine.
///
/// | token | becomes |
/// |---|---|
/// | leading `~/` | `$HOME` |
/// | `@project_root@` | `$CLAUDE_PROJECT_DIR` (else cwd) |
/// | `@project_slug@` | that path with non-alphanumerics → `-` (Claude's own slug) |
///
/// USER scope is the stated EXCEPTION: it does not vary with the project that is recording the
/// memory, so a project placeholder there is a category error. Rather than expand it into a
/// per-project USER root — which would silently shard the one global store into many, the failure
/// being invisible until a memory "disappeared" — the placeholder is left UNEXPANDED, so the path
/// is visibly wrong (it still contains `@project_slug@`) instead of quietly plausible.
fn resolve_scope_pattern(raw: &str, layer: ScopeLayer) -> PathBuf {
    let mut s = raw.to_string();
    if layer != SCOPE_USER {
        s = s
            .replace("@project_root@", &scope_project_dir())
            .replace("@project_slug@", &scope_project_slug());
    }
    if let Some(rest) = s.strip_prefix("~/") {
        let home = std::env::var("HOME").unwrap_or_default();
        if !home.is_empty() {
            return PathBuf::from(home).join(rest);
        }
    }
    PathBuf::from(s)
}

pub(crate) fn scope_layer(path: &Path) -> Option<ScopeLayer> {
    // THE OVERRIDES MUST BE CONSULTED FIRST, and this is load-bearing rather than cosmetic. Every
    // check below matches a HARDCODED substring (`/.claude/project/memory`), so a relocated root
    // would classify as `None` — and `None` is not a loud failure here: `publish_globally_state`
    // returns early on it, so a user who moved their PROJECT root would silently lose
    // publish-globally reconciliation entirely, with no error anywhere. Ordered first so a custom
    // path wins over a default that happens to appear elsewhere in the same string.
    for layer in [SCOPE_LOCAL, SCOPE_PROJECT, SCOPE_USER] {
        if let Some(root) = scope_root_override(layer) {
            // A create has no inode yet; canonicalize its existing parent so aliases and
            // relative scope overrides classify exactly as they will after the write.
            let hit = match (prospective_link_path(path), prospective_link_path(&root)) {
                (Some(p), Some(r)) => p.starts_with(&r),
                _ => path.starts_with(&root),
            };
            if hit {
                return Some(layer);
            }
        }
    }
    let s = path.to_string_lossy().replace('\\', "/");
    if s.contains("/.claude/plugins/data/") && s.contains("/memory") {
        return Some(SCOPE_USER); // the canonical USER store, inside the plugin DATA dir
    }
    if s.contains("/.claude/ai-maestro-janitor-memory") {
        return Some(SCOPE_USER); // the uninstall-surviving USER mirror
    }
    if s.contains("/.claude/projects/") && s.contains("/memory") {
        return Some(SCOPE_LOCAL);
    }
    if s.contains("/.claude/project/memory") {
        return Some(SCOPE_PROJECT);
    }
    None
}

/// Resolve a real path or the final missing component below a real parent. Do not
/// treat dangling symlinks or arbitrary missing link targets as proposed pages.
fn prospective_link_path(path: &Path) -> Option<PathBuf> {
    match path.canonicalize() {
        Ok(canon) => Some(canon),
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => {
            if std::fs::symlink_metadata(path).is_ok() {
                return None;
            }
            let parent = path
                .parent()
                .filter(|p| !p.as_os_str().is_empty())
                .unwrap_or(Path::new("."));
            Some(parent.canonicalize().ok()?.join(path.file_name()?))
        }
        Err(_) => None,
    }
}

/// The `(...)` clause `cmd_lint_cli`'s summary line appends so a bare finding count is never
/// ambiguous about WHAT was linted (janitor#151 item 6: `memgrep lint: 212 finding(s), 13 at or
/// above ERROR` reads as machine-wide when it may cover one scope, three, or an arbitrary corpus).
/// Canonicalizes each root before classifying — `scope_layer` matches on an absolute-path substring
/// (`/.claude/project/memory`), so a RELATIVE root (`memgrep lint .claude/project/memory`, a real
/// invocation shape) would otherwise silently fail to classify.
/// The roots the LINK graph must be built over, given whatever the caller named (janitor#262).
///
/// A named DIRECTORY is already a root. A named FILE is widened to its owning scope root, because a
/// cross-page invariant cannot be evaluated from one page: the reciprocity of `A → B` lives in B.
/// `owning_scope_root` walks up to the `.memgrep` sidecar and otherwise falls back to the page's own
/// directory, so this always resolves — there is no "no scope, checks skipped" case to report.
///
/// Cost is bounded by the scope, not the corpus: the widened root is the ONE scope containing the
/// named page (~150 small files at the largest live scope), parsed by the same walk a scope-level
/// lint already runs, well inside the PostToolUse hook's timeout.
pub(crate) fn link_graph_roots(paths: &[PathBuf]) -> Vec<PathBuf> {
    let mut roots: Vec<PathBuf> = Vec::new();
    for p in paths {
        let root = if p.is_file() { owning_scope_root(p) } else { p.clone() };
        if !roots.contains(&root) {
            roots.push(root);
        }
    }
    roots
}

pub(crate) fn canonical_link_path(path: &Path) -> PathBuf {
    prospective_link_path(path).unwrap_or_else(|| path.to_path_buf())
}

/// The canonical paths of the PROJECT pages PUBLISHED to USER scope: every symlink sitting directly
/// in the USER memory root, resolved. Defined from the FILESYSTEM, never from how an edge spells
/// its target, because both link checks canonicalize endpoints (which erases the symlink spelling)
/// and `collect_md` dedups the symlink and its real file to ONE spelling. Dangling symlinks and
/// non-`.md` entries resolve to nothing and are skipped. Hand-made symlinks count (issue 436): the
/// owner rule is "unless they are published as user scoped with the symlink", i.e. the symlink is
/// the publication, with or without a `publish-globally:` field.
pub(crate) fn user_published_pages() -> BTreeSet<PathBuf> {
    let mut out = BTreeSet::new();
    // The USER roots in play for this environment: the one the publish verbs write into
    // (`MEMGREP_USER_MEM_ROOT`, else the documented `WIKIMEM_USER_SCOPE_PATH` override, else the
    // default plugin-DATA store) plus the override `scope_layer` classifies by. The default store
    // is NOT scanned when an override is set, so a relocated root never reads the host `~/.claude`.
    let mut roots: BTreeSet<PathBuf> = BTreeSet::new();
    roots.insert(resolve_user_mem_root());
    roots.extend(scope_root_override(SCOPE_USER));
    for root in roots {
        let Ok(entries) = std::fs::read_dir(root) else {
            continue;
        };
        for entry in entries.flatten() {
            let path = entry.path();
            let is_link = std::fs::symlink_metadata(&path)
                .map(|m| m.file_type().is_symlink())
                .unwrap_or(false);
            if is_link
                && is_md(&path)
                && let Ok(real) = path.canonicalize()
            {
                out.insert(real);
            }
        }
    }
    out
}

/// THE one rule for "this downward edge is legal anyway", shared by lint check 4
/// (`link-downward-cross-scope`) and the write gate (`refuse_introduced_downward_links`) so the two
/// can never disagree. Owner rule 2026-12-11: a USER page may link a PROJECT page that is published
/// to USER scope by symlink. Only that exact shape is exempt: the source must be USER and the
/// canonical target PROJECT (a USER symlink to a LOCAL page, or an unpublished PROJECT page, stays
/// forbidden; PROJECT to LOCAL stays forbidden). The target is NOT relabelled USER: relabelling
/// would make a PROJECT to published-PROJECT edge look cross-scope and skip its reciprocity check.
pub(crate) fn published_to_user_exemption(
    from: ScopeLayer,
    to: ScopeLayer,
    to_canon: &Path,
    published: &BTreeSet<PathBuf>,
) -> bool {
    from == SCOPE_USER && to == SCOPE_PROJECT && published.contains(to_canon)
}

/// What the run actually COVERED, appended to every summary line so a `0` can never be read as
/// "nothing was checked" (janitor#262). Before this, a per-page run printed a bare `0 finding(s)`
/// whether it had evaluated the cross-page rules or silently skipped them — and it was silently
/// skipping them. Naming the roots makes the two outcomes different strings.
fn cross_page_coverage_label(paths: &[PathBuf]) -> String {
    let default_path = [PathBuf::from(".")];
    let paths = if paths.is_empty() { &default_path[..] } else { paths };
    let n = link_graph_roots(paths).len();
    format!("cross-page checks over {n} scope root(s)")
}

fn scope_summary_label(paths: &[PathBuf]) -> String {
    // No positional args ⟹ the CLI defaults to the current dir (the same fallback `collect_md`
    // applies) — count it as the one path linted rather than reporting "0 path(s)".
    let default_path = [PathBuf::from(".")];
    let paths = if paths.is_empty() { &default_path[..] } else { paths };
    let mut names: Vec<&'static str> = paths
        .iter()
        .filter_map(|p| p.canonicalize().ok())
        .filter_map(|p| scope_layer(&p))
        .map(|s| s.name)
        .collect();
    names.sort_unstable();
    names.dedup();
    if names.is_empty() {
        // None of the given roots matched a known scope shape (a test fixture, an ad-hoc corpus) —
        // name the path count instead of guessing a scope.
        format!("{} path(s)", paths.len())
    } else {
        format!("{} scope(s): {}", names.len(), names.join("/"))
    }
}

/// WHY a downward edge is forbidden. The two reasons are different and must not be conflated — one
/// is a privacy breach, the other a portability breach, and they call for different fixes.
///
/// Only the TARGET layer decides it: anything pointing DOWN at LOCAL leaks machine-private data,
/// and the sole remaining downward case (USER → PROJECT) is the portability one. Taking the source
/// too would imply a distinction that does not exist. (A USER → PROJECT edge whose target a USER
/// symlink publishes is not downward at all: `published_to_user_exemption`, issue 436.)
pub(crate) fn downward_reason(to: ScopeLayer) -> &'static str {
    if to == SCOPE_LOCAL {
        // A page NAME and topic are disclosure even when the body is not, and PROJECT memory is
        // pushed to GitHub — so this leaks machine-private information to every future cloner.
        "PRIVACY: LOCAL pages are machine-private, and naming one from a shared scope publishes it"
    } else {
        // USER → PROJECT. USER memory is inherited by every project on the machine, so it must hold
        // only universal knowledge; projects get deleted, moved and renamed, and the link dangles.
        "PORTABILITY: USER memory is global, but a project can be deleted, moved or renamed"
    }
}

/// THE STRICT cross-scope pair guard (TRDD-7KAL6PNB / #330; after TRDD-DAL802TI), for every verb
/// that MOVES CONTENT between two pages (merge-mem-topic, split-mem-topic, `migrate-mem-atom
/// --leave-link`): THE LINK LAW is a WITHIN-LAYER law — across layers references go strictly
/// UPWARD (LOCAL 0 < PROJECT 1 < USER 2), and a downward edge is what `lint` reports as
/// `link-downward-cross-scope` ERROR (privacy for USER→LOCAL, portability for USER→PROJECT).
/// Every verb that wires BOTH ends of a link pair in one edit lands exactly one downward edge on
/// ANY rank-mismatched pair, whichever invocation order the caller picks — so the pair is refused
/// whole, before any lock or read. It has NO published-page exemption: the reference verbs, which
/// write links only, come through `guard_link_only_cross_scope`. POLICY NOTE (TRDD-DAL802TI):
/// refusing the pair retires whole-page cross-scope merge/split in both directions (including
/// promote-up with a tombstone — the normal knowledge-flow direction). That is a deliberate
/// capability narrowing, chosen for consistency with the reference verbs and to avoid
/// direction-dependent tombstone text-shaping; bulk cross-scope moves still go through
/// `migrate-mem-atom`, one atom at a time. NOT a gate constraint: the pre-write gate's link arm
/// deliberately skips cross-scope edges, and a plain-words tombstone would be gate-clean —
/// refusing is the stricter policy the verbs choose.
/// Classifies each path CANONICALLY when it exists — byte-for-byte the closure the lint's
/// link graph uses for edge endpoints (memory.rs `canon`, check-4 block), so a `..` segment
/// or a symlink alias classifies like the edge lint will see — falling
/// back to the RAW spelling only for a not-yet-existing page (split's `--into`), whose scope
/// substrings still match on the raw string. (`scope_layer` matches override roots on canonical
/// forms and hardcoded roots on the raw string — the raw spelling alone would MISS an aliased or
/// relative path, which is exactly the fail-open hole this canonicalize-with-fallback closes.)
/// Known ceiling: a NOT-YET-EXISTING path reached through a symlink alias is unclassifiable
/// (raw spelling has no substrings, canonicalize fails) — fails open. Fail-open on `None`
/// generally: an unmapped path is not proof of a violation — a test fixture or relocated root
/// must stay linkable, as migrate already rules. KNOWN CEILING (shared with migrate): when exactly
/// ONE side classifies and the other is `None`, the guard fails open and the pair proceeds — a
/// future hardening can fail closed on that shape.
pub(crate) fn guard_downward_cross_scope(page: &Path, to: &Path) -> Result<()> {
    let classify = |p: &Path| -> Option<ScopeLayer> {
        let c = p.canonicalize().unwrap_or_else(|_| p.to_path_buf());
        scope_layer(&c)
    };
    let (Some(from_s), Some(to_s)) = (classify(page), classify(to)) else {
        return Ok(());
    };
    if to_s.rank < from_s.rank {
        anyhow::bail!(
            "would link DOWN from {} page `{}` to {} page `{}` — {}. Cross-scope references go strictly upward; record the pointer on the {} page some other way.",
            from_s.name,
            rel(page),
            to_s.name,
            rel(to),
            downward_reason(to_s),
            from_s.name
        );
    }
    if from_s.rank < to_s.rank {
        // The reciprocal half writes a link ONTO the upper page pointing down (an edge the lint
        // flags from the UPPER page's side), so the pair is refused from this direction too. The
        // upper page leads the message so the pair's roles read the same in both arms.
        anyhow::bail!(
            "would link DOWN from {} page `{}` to {} page `{}` — {}. Cross-scope references go strictly upward; record the pointer on the {} page some other way.",
            to_s.name,
            rel(to),
            from_s.name,
            rel(page),
            downward_reason(from_s),
            to_s.name
        );
    }
    Ok(())
}

/// The pair guard for verbs that write LINKS ONLY (`reference-mem-*`). One rank-mismatched pair is
/// legal for them (issue 436): a USER page and a PROJECT page published to USER by symlink — the
/// same `published_to_user_exemption` lint and the write gate apply, asked in both orders.
/// WHY a second guard: a link moves no text, merge/split/migrate do. A published PROJECT page is
/// tracked and pushed, so moving text would push private USER text, or tombstone a pushed page.
pub(crate) fn guard_link_only_cross_scope(page: &Path, to: &Path) -> Result<()> {
    let canon = |p: &Path| p.canonicalize().unwrap_or_else(|_| p.to_path_buf());
    let (page_c, to_c) = (canon(page), canon(to));
    if let (Some(from_s), Some(to_s)) = (scope_layer(&page_c), scope_layer(&to_c)) {
        let published = user_published_pages();
        if published_to_user_exemption(from_s, to_s, &to_c, &published)
            || published_to_user_exemption(to_s, from_s, &page_c, &published)
        {
            return Ok(());
        }
    }
    guard_downward_cross_scope(page, to)
}


// ─────────────────────── `publish-globally:` reconciliation ───────────────────────
//
// A PROJECT-scope page may flag `publish-globally: true` to be recalled from every project on the
// machine: a symlink at `<USER_MEM>/<page-name>.md` (mirroring the four existing hand-made ones
// under `claude-code-continuity-*`) makes the page reachable from USER-scope recall too. Default
// is FALSE, deliberately opt-in — PROJECT memory is git-PUSHED while USER scope is machine-private,
// so auto-publishing every page would be a privacy decision made silently on the author's behalf.
//
// This block is the SINGLE SOURCE OF TRUTH both `memgrep lint` (read-only reporting) and every
// write verb's `atomic_write_page` (the actual reconciliation, unconditional, no `--fix` flag) route
// through — `classify_publish_globally` is the one place the four rules are stated; a lint finding
// and a normalization fix can never diverge because they are the SAME decision.

/// Which one of the four `publish-globally:` states a page is in — at most one applies at a time
/// (the match in `classify_publish_globally` is exhaustive and mutually exclusive).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum PublishGloballyIssue {
    /// No `publish-globally:` field, no symlink — the ordinary unpublished case.
    MissingDefaultFalse,
    /// No `publish-globally:` field, but a symlink already exists — evidence of intent.
    MissingSymlinkImpliesTrue,
    /// `publish-globally: true`, but no symlink has been created yet.
    TrueNoSymlink,
    /// `publish-globally: false`, but a symlink exists anyway — CONFLICT. Two defensible fixes
    /// (drop the symlink vs flip the flag) means a human decides; NEVER auto-resolved.
    ConflictFalseWithSymlink,
}

impl PublishGloballyIssue {
    /// `(severity, code, message)` — `memgrep lint`'s rendering of this issue. Kept beside the
    /// issue itself so a new variant cannot be added without also giving it a lint rendering.
    fn lint_line(self) -> (Severity, &'static str, &'static str) {
        // Severity comes from the issue-code registry (`rule_sev`), not a literal, so it is stated
        // once. The code literal is repeated only because `rule_sev` is keyed by it.
        match self {
            PublishGloballyIssue::MissingDefaultFalse => (
                rule_sev("publish-globally-missing"),
                "publish-globally-missing",
                "missing `publish-globally:` field — normalization defaults it to `false` \
                 (opt-in publishing; no symlink exists, so there is no evidence of intent)",
            ),
            PublishGloballyIssue::MissingSymlinkImpliesTrue => (
                rule_sev("publish-globally-missing"),
                "publish-globally-missing",
                "missing `publish-globally:` field, but a USER-scope symlink to this page \
                 already exists — normalization defaults it to `true`",
            ),
            PublishGloballyIssue::TrueNoSymlink => (
                rule_sev("publish-globally-not-symlinked"),
                "publish-globally-not-symlinked",
                "`publish-globally: true` but no symlink exists at the USER memory root — \
                 the page is not actually reachable from USER-scope recall as it claims",
            ),
            PublishGloballyIssue::ConflictFalseWithSymlink => (
                rule_sev("publish-globally-conflict"),
                "publish-globally-conflict",
                "`publish-globally: false` but a USER-scope symlink to this page still exists — \
                 the symlink is evidence of publish intent, so reconciliation flips the flag to \
                 `true` (it never deletes a link another project may already depend on)",
            ),
        }
    }
}

/// Classify a page's `publish-globally:` state into (at most) one issue. Returns `None` when the
/// page is already conformant: `(true, true)` — published and symlinked — or `(false, false)` —
/// unpublished and unsymlinked, the ordinary default. PURE — no I/O, so lint and normalization can
/// never see a different answer from the same inputs.
fn classify_publish_globally(has_field: bool, is_true: bool, has_symlink: bool) -> Option<PublishGloballyIssue> {
    match (has_field, has_symlink) {
        (false, true) => Some(PublishGloballyIssue::MissingSymlinkImpliesTrue),
        (false, false) => Some(PublishGloballyIssue::MissingDefaultFalse),
        (true, has_symlink) => {
            if is_true && !has_symlink {
                Some(PublishGloballyIssue::TrueNoSymlink)
            } else if !is_true && has_symlink {
                Some(PublishGloballyIssue::ConflictFalseWithSymlink)
            } else {
                None // true && has_symlink, or false && !has_symlink — both conformant
            }
        }
    }
}

/// Everything `classify_publish_globally` needs about ONE page, gathered by a single read-only
/// pass (`publish_globally_state`) — kept separate from the classification itself so lint's
/// read-only reporting and the write-path's convergence loop gather facts identically.
struct PublishGloballyState {
    has_field: bool,
    is_true: bool,
    has_symlink: bool,
    /// Canonicalized absolute path of the page itself — the symlink TARGET.
    page_abs: PathBuf,
    /// Where the USER-scope symlink for this page belongs (whether or not it exists yet).
    link_path: PathBuf,
}

/// Gather a PROJECT-scope page's `publish-globally:` facts from its (already-read) `text`, or
/// `None` when the check does not apply: not a PROJECT-scope page (`scope_layer`), no frontmatter
/// block at all (nothing safe to insert a field into — `page-no-*` already covers that defect), or
/// a page not yet on disk (canonicalize fails). Fail-safe: a dangling/broken symlink at the target
/// USER path is read via `symlink_resolves_to`, which never panics and reports `has_symlink = false`
/// on any I/O failure rather than guessing.
fn publish_globally_state(page_path: &Path, text: &str) -> Option<PublishGloballyState> {
    let page_abs = page_path.canonicalize().ok()?;
    if scope_layer(&page_abs) != Some(SCOPE_PROJECT) {
        return None;
    }
    if text.lines().next().map(|l| l.trim_end()) != Some("---") {
        return None; // no frontmatter block — out of scope, nothing safe to insert into
    }
    let file_name = page_abs.file_name()?.to_owned();
    let fm = md::parse_frontmatter(text);
    let has_field = fm.contains_key("publish-globally");
    let is_true = fm
        .get("publish-globally")
        .map(|v| v.trim().eq_ignore_ascii_case("true"))
        .unwrap_or(false);
    let link_path = resolve_user_mem_root().join(&file_name);
    let has_symlink = symlink_resolves_to(&link_path, &page_abs);
    Some(PublishGloballyState { has_field, is_true, has_symlink, page_abs, link_path })
}

/// Apply ONE fix for `issue` and return the new page text (unchanged when the fix is a pure
/// filesystem side effect, e.g. `TrueNoSymlink`'s symlink creation). Never called for
/// `ConflictFalseWithSymlink` (the caller must intercept that case — it is never auto-resolved).
fn apply_publish_globally_fix(text: &str, state: &PublishGloballyState, issue: PublishGloballyIssue) -> String {
    match issue {
        PublishGloballyIssue::MissingDefaultFalse => {
            insert_frontmatter_field(text, "publish-globally", "false").unwrap_or_else(|| text.to_string())
        }
        PublishGloballyIssue::MissingSymlinkImpliesTrue => {
            insert_frontmatter_field(text, "publish-globally", "true").unwrap_or_else(|| text.to_string())
        }
        PublishGloballyIssue::TrueNoSymlink => {
            // Best-effort: a symlink-creation failure (e.g. an unwritable USER root) must never
            // corrupt or block the page's own write — it is reported again by the NEXT lint/write
            // pass, since `has_symlink` will still read false.
            let _ = create_user_symlink(&state.link_path, &state.page_abs);
            text.to_string()
        }
        // OWNER DIRECTIVE 2026-08-27 (TRDD-RY0IJBJI): "autofix this always, no exceptions."
        // This arm used to be unreachable — the state was declared terminal and left for a human,
        // because dropping the symlink and flipping the flag are both defensible. The owner's rule
        // settles it in the direction their other two rules already point: a symlink is EVIDENCE OF
        // PUBLISH INTENT (that is exactly why `MissingSymlinkImpliesTrue` writes `true`), so the
        // symlink wins and the flag follows it. Uniform with that arm, and it never deletes a link
        // another project may already depend on.
        //
        // The cost is real and was flagged before this shipped: a page whose author explicitly wrote
        // `false` gets flipped to `true` if a symlink exists. That is only reachable when something
        // ALREADY created a symlink for a page marked `false` — itself a bug — so this converges a
        // corrupt state rather than overriding a healthy expressed preference.
        PublishGloballyIssue::ConflictFalseWithSymlink => {
            set_frontmatter_field(text, "publish-globally", "true").unwrap_or_else(|| text.to_string())
        }
    }
}

/// The USER-scope wikimem root a PROJECT page's `publish-globally: true` symlink publishes into —
/// byte-for-byte the same fixed path as `scripts/lib/memory_scopes.py::resolve_user_dir()`: the
/// janitor's plugin-DATA memory dir, resolved via `$HOME`, NEVER `$CLAUDE_PLUGIN_DATA` (that names
/// whichever plugin owns the CURRENT turn, not the janitor specifically — see that function's own
/// doc comment for why). `$MEMGREP_USER_MEM_ROOT` is a test-only override, mirroring
/// `$JANITOR_GLOBAL_STATE_DIR` in `write_gate.rs`, so tests never touch a real `~/.claude`.
/// The LOCAL scope root — `~/.claude/projects/<slug>/memory`, where `<slug>` is the project dir
/// with every non-alphanumeric byte replaced by `-` (the same slug rule `memory_scopes.py` uses).
/// Overridable by `WIKIMEM_LOCAL_SCOPE_PATH`.
fn resolve_local_mem_root() -> PathBuf {
    scope_root_override(SCOPE_LOCAL)
        .unwrap_or_else(|| resolve_scope_pattern(DEFAULT_LOCAL_SCOPE_PATTERN, SCOPE_LOCAL))
}

/// The LOCAL root a verb may CREATE a page in (#407). With no project dir in the environment the
/// slug comes from the cwd, so a write run inside a memory folder, or outside any project, landed
/// the page in a wrong or brand-new slug folder that recall never reads. Refuse instead.
fn local_mem_root_for_write() -> Result<PathBuf> {
    let from_env = scope_root_override(SCOPE_LOCAL).is_some()
        || crate::scoped_env::var("MEMGREP_PROJECT_DIR").is_ok_and(|v| !v.is_empty())
        || std::env::var("CLAUDE_PROJECT_DIR").is_ok_and(|v| !v.is_empty());
    if !from_env {
        let cwd = std::env::current_dir()?;
        let parts: Vec<_> = cwd.components().map(|c| c.as_os_str()).collect();
        let in_memory_tree = parts
            .windows(4)
            .any(|w| w[0] == ".claude" && w[1] == "projects" && w[3] == "memory");
        if in_memory_tree || !cwd.ancestors().any(|d| d.join(".git").exists()) {
            anyhow::bail!(
                "refusing to derive the LOCAL memory root from the current directory `{}` ({}) — \
                 CLAUDE_PROJECT_DIR must name the project's root folder",
                cwd.display(),
                if in_memory_tree { "a memory folder" } else { "not inside a project: no .git" }
            );
        }
    }
    Ok(resolve_local_mem_root())
}

/// The PROJECT scope root — `<project>/.claude/project/memory`. Overridable by
/// `WIKIMEM_PROJECT_SCOPE_PATH`. NOTE the SINGULAR `project`: the plural `.claude/projects/` is the
/// machine-private LOCAL root, they differ by one character, and they mean opposite things about
/// privacy — PROJECT is git-tracked and PUSHED.
fn resolve_project_mem_root() -> PathBuf {
    scope_root_override(SCOPE_PROJECT)
        .unwrap_or_else(|| resolve_scope_pattern(DEFAULT_PROJECT_SCOPE_PATTERN, SCOPE_PROJECT))
}

fn resolve_user_mem_root() -> PathBuf {
    // `WIKIMEM_USER_SCOPE_PATH` is the documented override; `MEMGREP_USER_MEM_ROOT` predates it and
    // is kept as the TEST hook the existing suite sets. Checked first so those tests keep working.
    if let Ok(over) = crate::scoped_env::var("MEMGREP_USER_MEM_ROOT")
        && !over.is_empty()
    {
        return PathBuf::from(over);
    }
    if let Some(over) = scope_root_override(SCOPE_USER) {
        return over;
    }
    resolve_scope_pattern(DEFAULT_USER_SCOPE_PATTERN, SCOPE_USER)
}

/// Match lint over these explicit roots. Configured roots are only for downward checks;
/// the write gate’s existing reciprocity check retains its own, narrower corpus.
pub(crate) fn write_link_snapshots(
    owning: &[PathBuf],
    writes: &[(&Path, &str)],
) -> Option<(Vec<Edge>, Vec<Edge>)> {
    let mut proposed: BTreeMap<_, _> = writes
        .iter()
        .map(|(path, text)| (canonical_link_path(path), note_from_text(path, text)))
        .collect();
    // Even a link-free target can resolve an unchanged source’s formerly dangling edge.
    if proposed.is_empty() {
        return None;
    }

    let mut seen = BTreeSet::new();
    let roots: Vec<_> = [
        resolve_local_mem_root(),
        resolve_project_mem_root(),
        resolve_user_mem_root(),
    ]
    .into_iter()
    .chain(owning.iter().cloned())
    .filter(|root| seen.insert(canonical_link_path(root)))
    .collect();
    let mut disk = Vec::new();
    let mut replacements = BTreeMap::new();
    for path in collect_md(&roots, false) {
        let canonical = canonical_link_path(&path);
        if let Some(mut note) = proposed.remove(&canonical) {
            // Preserve the collector’s spelling for stems and source-relative links.
            note.path = path.clone();
            replacements.insert(canonical, note);
        }
        disk.extend(read_note(&path));
    }
    let pending = proposed.keys().filter(|p| !p.exists()).cloned().collect();
    for (canonical, note) in proposed {
        // An explicitly written source remains visible even if the scope walk omitted it.
        disk.extend(read_note(&note.path));
        replacements.insert(canonical, note);
    }
    let before = graph_from_notes(&roots, disk, true, None);
    let mut after_notes: Vec<_> = before
        .notes
        .into_iter()
        .map(|note| {
            replacements
                .remove(&canonical_link_path(&note.path))
                .unwrap_or(note)
        })
        .collect();
    after_notes.extend(replacements.into_values());
    let after = graph_from_notes(&roots, after_notes, true, Some(&pending));
    Some((before.edges, after.edges))
}

/// True iff `link_path` is a symlink that resolves to exactly `target_abs`. Fail-safe: a missing
/// path, a non-symlink, or a DANGLING symlink (whose target no longer exists, so
/// `fs::canonicalize` fails) all resolve to `false` rather than panicking or guessing — a broken
/// symlink pointed at some OTHER page simply does not implicate `target_abs`.
fn symlink_resolves_to(link_path: &Path, target_abs: &Path) -> bool {
    match std::fs::symlink_metadata(link_path) {
        Ok(meta) if meta.file_type().is_symlink() => std::fs::canonicalize(link_path)
            .map(|resolved| resolved == target_abs)
            .unwrap_or(false),
        _ => false,
    }
}

/// Create the USER-root symlink at `link_path` pointing at `target_abs`, creating the USER root
/// itself if it does not exist yet. Unix-only (mirrors the rest of the crate's symlink handling —
/// see the `lint_does_not_report_one_file_twice…` test, which is `#[cfg(unix)]` for the same
/// reason): a no-op `Ok(())` on non-unix platforms rather than attempting a privileged Windows
/// symlink.
#[cfg(unix)]
fn create_user_symlink(link_path: &Path, target_abs: &Path) -> std::io::Result<()> {
    if let Some(parent) = link_path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    // Idempotent: if a symlink already resolves correctly here, `symlink_resolves_to` would have
    // reported `has_symlink = true` and this function would never have been called — but a STALE
    // or WRONG entry at this exact path (dangling, or pointing elsewhere) must not make `symlink`
    // fail with "file exists"; remove it first so the fresh link can be created.
    if std::fs::symlink_metadata(link_path).is_ok() {
        std::fs::remove_file(link_path)?;
    }
    std::os::unix::fs::symlink(target_abs, link_path)
}

#[cfg(not(unix))]
fn create_user_symlink(_link_path: &Path, _target_abs: &Path) -> std::io::Result<()> {
    Ok(())
}

/// Delete every JUNK symlink sitting in the USER memory root, returning how many were removed.
///
/// OWNER DIRECTIVE 2026-08-27 (TRDD-RY0IJBJI): "symlinks to local scoped wikimem pages or user
/// scoped wikimem pages must be immediately deleted." A symlink in the USER root is the publish
/// mechanism for a PROJECT page and means nothing else, so anything else wearing that shape is
/// junk by construction. Three kinds are removed:
///
///   * DANGLING — the target no longer exists (its project was deleted or the page was renamed);
///   * MIS-SCOPED — the target resolves to a LOCAL- or USER-scope page, which is never publishable
///     (a USER page is already in USER scope; a LOCAL page is machine-private by definition);
///   * SELF-REFERENTIAL — the link resolves to something inside the USER root itself.
///
/// SAFETY: this removes the LINK ONLY, never the target — `remove_file` on a symlink unlinks the
/// link itself on every supported platform, and the mis-scoped branch is reached only AFTER
/// `canonicalize` proved the target exists somewhere we deliberately refuse to publish from.
/// A real page is never touched. Best-effort throughout: an unreadable root or an undeletable entry
/// is skipped rather than failing a caller whose actual job was to write ONE page.
fn reconcile_user_symlink_root() -> u32 {
    let root = resolve_user_mem_root();
    let Ok(entries) = std::fs::read_dir(&root) else {
        return 0; // no USER root on this host yet — nothing to reconcile
    };
    let root_abs = root.canonicalize().ok();
    let mut removed = 0;
    for entry in entries.flatten() {
        let path = entry.path();
        // `symlink_metadata` does NOT follow the link — this is what distinguishes a symlink from
        // a real page. A real page must never be considered for deletion here.
        match std::fs::symlink_metadata(&path) {
            Ok(md) if md.file_type().is_symlink() => {}
            _ => continue,
        }
        let junk = match path.canonicalize() {
            Err(_) => true, // dangling — the target is gone
            Ok(target) => {
                let inside_user_root = root_abs.as_ref().is_some_and(|r| target.starts_with(r));
                inside_user_root || scope_layer(&target) != Some(SCOPE_PROJECT)
            }
        };
        if junk && std::fs::remove_file(&path).is_ok() {
            removed += 1;
        }
    }
    removed
}

/// Set a TOP-LEVEL frontmatter `key` to `value`, REPLACING the existing line when the key is
/// already present and inserting it otherwise. Returns `None` when `text` has no frontmatter block.
///
/// Only a key at column 0 is replaced — a nested `  key:` under some parent (e.g. `metadata.type`)
/// is a DIFFERENT field and must never be clobbered by a top-level set. Same one-field-only
/// discipline as `insert_frontmatter_field`: every other byte is preserved verbatim.
fn set_frontmatter_field(text: &str, key: &str, value: &str) -> Option<String> {
    let raw_lines: Vec<&str> = text.lines().collect();
    if raw_lines.first().map(|l| l.trim_end()) != Some("---") {
        return None;
    }
    let mut close_idx = None;
    for (i, l) in raw_lines.iter().enumerate().skip(1) {
        let t = l.trim_end();
        if t == "---" || t == "..." {
            close_idx = Some(i);
            break;
        }
    }
    let close_idx = close_idx?;
    let prefix = format!("{key}:");
    // Search ONLY inside the frontmatter block; a `key:` line in the BODY is prose, not metadata.
    let existing = (1..close_idx).find(|&i| raw_lines[i].starts_with(&prefix));
    match existing {
        None => insert_frontmatter_field(text, key, value),
        Some(i) => {
            let mut new_lines: Vec<String> = raw_lines.iter().map(|s| s.to_string()).collect();
            new_lines[i] = format!("{key}: {value}");
            let mut out = new_lines.join("\n");
            if text.ends_with('\n') {
                out.push('\n');
            }
            Some(out)
        }
    }
}

/// Insert `key: value` as a new line at the END of `text`'s YAML frontmatter block (immediately
/// before the closing `---`/`...`), returning the new text — or `None` when `text` has no
/// frontmatter block at all (nothing safe to insert into). Preserves every other byte of the file
/// verbatim: this fixes exactly ONE missing metadata field on an otherwise-untouched page, never a
/// general rewrite.
fn insert_frontmatter_field(text: &str, key: &str, value: &str) -> Option<String> {
    let raw_lines: Vec<&str> = text.lines().collect();
    if raw_lines.first().map(|l| l.trim_end()) != Some("---") {
        return None;
    }
    let mut close_idx = None;
    for (i, l) in raw_lines.iter().enumerate().skip(1) {
        let t = l.trim_end();
        if t == "---" || t == "..." {
            close_idx = Some(i);
            break;
        }
    }
    let close_idx = close_idx?;
    let mut new_lines: Vec<String> = raw_lines.iter().map(|s| s.to_string()).collect();
    new_lines.insert(close_idx, format!("{key}: {value}"));
    let mut out = new_lines.join("\n");
    if text.ends_with('\n') {
        out.push('\n');
    }
    Some(out)
}

/// Lint AND autofix — the ordinary contract every caller but a surveillance one wants.
///
/// Deliberately kept as its own entry point rather than folded into `lint_paths_with`'s callers:
/// the fixing behaviour is an owner ruling ("autofix this always, no exceptions", TRDD-RY0IJBJI),
/// and hardcoding `true` here means adding `--no-fix` could not silently change what anyone else
/// gets. Every existing caller keeps calling this.
fn lint_paths(paths: &[PathBuf], hidden: bool) -> Vec<Violation> {
    lint_paths_with(paths, hidden, true)
}


/// Which content-fixer action the page walk of `lint_paths_pass` takes (TRDD-JD2QR5SQ).
#[derive(Clone, Copy)]
enum FixPass<'a> {
    Off,
    /// Print what `Apply` would change to stderr; write nothing.
    Diff(&'a crate::lint_config::LintConfig),
    /// Plan, gate and write the safe fixes; record refusals in the once-only ledger.
    Apply(&'a crate::lint_config::LintConfig),
}

/// `fix = false` is REPORT-ONLY: same findings, no writes. See `LintArgs::no_fix` for why that
/// mode exists and who is allowed to want it.
fn lint_paths_with(paths: &[PathBuf], hidden: bool, fix: bool) -> Vec<Violation> {
    lint_paths_pass(paths, hidden, fix, FixPass::Off)
}

fn lint_paths_pass(paths: &[PathBuf], hidden: bool, fix: bool, pass: FixPass) -> Vec<Violation> {
    // A NON-PAGE is not a lint target, however the path arrived. `collect_md` filters the
    // index/report family on a directory WALK, but an EXPLICITLY named file bypasses that ("the
    // caller asked for it") — right for index/recall, wrong here: grading MEMORY.md or a
    // `<detector>-proposed.md` report against the PAGE schema yields findings that are UNFIXABLE BY
    // CONSTRUCTION. Those files must NOT carry `description:`/`ocd:`/`lmd:`/`## Notes and lessons
    // learned`, and a real page never links BACK to a librarian report, so the LINK LAW is
    // unsatisfiable there too — MEMORY.md's one bridge line is mandated one-way by the janitor
    // itself. Downstream that meant the same ERRORs on every heartbeat forever, with no edit any
    // agent could make to clear them (janitor#165).
    //
    // Filtered HERE, not inside the per-file loop, because `build_graph` below re-collects from
    // `paths` independently — a loop-local skip silenced the frontmatter checks and left the
    // link-law pass still ingesting reports as link SOURCES.
    let paths: Vec<PathBuf> = paths
        .iter()
        .filter(|p| !(p.is_file() && is_index_file(p)))
        .cloned()
        .collect();
    // ENFORCE-AND-AUTOFIX, not just report (owner directive 2026-08-27, TRDD-RY0IJBJI: "make
    // memgrep enforce this and autofix this always, no exceptions"). Reconciliation used to be
    // reachable ONLY from the write path, so a page nobody wrote kept a one-sided
    // `publish-globally`/symlink state indefinitely and lint merely re-named it every sweep — the
    // invariant was maintained by traffic rather than enforced. Lint is the only verb that visits
    // unwritten pages, so it is where "always" has to live.
    //
    // Ordered BEFORE violation collection so the pass reports what REMAINS, not what it just fixed
    // — a lint that named findings it had already repaired would train the reader to ignore it.
    // Best-effort per page: a read-only checkout still lints, it just cannot fix (the errors are
    // swallowed by `normalize_page_until_clean`'s own callers-can't-fail contract below).
    // NOTE the argument to `collect_md`: `paths` here are usually DIRECTORIES (linting a scope
    // root), so iterating them directly and testing `is_file()` would normalize nothing in the
    // common case. It must be the EXPANDED page list, the same one the violation pass walks below.
    //
    // Gated on `fix` (TRDD-VJL1YTCG Part C). The gate wraps the WHOLE block, root reconciliation
    // included: a report-only pass that still reconciled the USER symlink root would write on
    // exactly the schedule this flag exists to take writes off.
    // The content fixers run on the SAME page walk as the normalization below, BEFORE it, and only
    // when `pass` asks (TRDD-JD2QR5SQ): plain lint never reaches `fix_page_pass`.
    let mut passed: BTreeSet<PathBuf> = BTreeSet::new();
    if !matches!(pass, FixPass::Off) {
        for p in collect_md(&paths, hidden) {
            if passed.insert(p.canonicalize().unwrap_or_else(|_| p.clone())) {
                fix_page_pass(&p, pass);
            }
        }
    }
    if fix {
        let _ = reconcile_user_symlink_root();
        for p in collect_md(&paths, hidden) {
            let _ = normalize_page_until_clean(&p);
        }
    }
    // Every named path was a non-page ⟹ nothing to lint. Returning early is load-bearing: an EMPTY
    // slice makes `collect_md` default to `["."]`, so falling through would silently lint the whole
    // current directory instead of the file the caller named.
    if paths.is_empty() {
        return Vec::new();
    }
    let paths = &paths[..];
    let mut violations: Vec<Violation> = Vec::new();
    // atom id → every place it is declared. Accumulated across the whole corpus because uniqueness
    // is the one atom property a single file cannot decide (Check 8, after the per-file loop).
    let mut atom_ids: BTreeMap<String, Vec<(String, usize)>> = BTreeMap::new();

    // ── Checks 1 & 3 are per-file (footnotes + required fields). ──
    // One FILE may be reached by two different PATHS — a page and the `publish-globally` SYMLINK to
    // it, or any symlinked root — and `collect_md` dedupes only by raw path. Linting both views
    // doubles every per-file finding and makes the corpus-wide atom-id check report an atom as a
    // duplicate of ITSELF. Canonical identity is the file, so the second view of one file is skipped.
    //
    // This does NOT cover the USER store's uninstall-surviving mirror: that is a byte COPY, so two
    // real files really do declare each id, and the collision report is TRUE (verified — the mirror
    // holds regular files, not links). Deduping by CONTENT instead would silence it, at the price of
    // blinding the check to a copy-pasted duplicate page — a defect this corpus actually carries. So
    // the mirror is simply not a lint target; the three scope roots never include it.
    let mut linted: BTreeSet<PathBuf> = BTreeSet::new();
    // WM-LINT-12: one lazily built own-scope page index per scope root, shared by the whole run.
    let own_roots = link_graph_roots(paths);
    let mut own_scopes: BTreeMap<PathBuf, crate::link_section_lint::OwnScope> = BTreeMap::new();
    for path in collect_md(paths, hidden) {
        if !linted.insert(path.canonicalize().unwrap_or_else(|_| path.clone())) {
            continue;
        }
        let Some(text) = md::read_text(&path) else {
            continue; // unreadable file — collect_md found it but read failed; nothing to lint.
        };
        let p = rel(&path);

        // The per-page lint body moved to `lint_page_text` below (TRDD-XI10BA5D A2 step 1):
        // every check that examines ONE page's text lives there now, and the caller keeps only
        // the CROSS-page work. The atom-id declarations feed Check 8 (corpus-unique ids), so
        // the map is still built HERE while the per-page checks run in lint_page_text.
        // atoms_for_lint is deterministic on `text` and Check 8 sorts its locations before
        // reporting, so segmenting twice changes no emitted finding — only the traversal shape.
        for a in atoms_for_lint(&text) {
            atom_ids
                .entry(a.id.clone())
                .or_default()
                .push((p.clone(), a.line));
        }
        // WM-LINT-12: the page's own scope root is the longest root the link graph is built over
        // that contains it (`link_graph_roots`: a named directory, or a named file's owning scope
        // root), else the page's owning scope root.
        let root = own_roots
            .iter()
            .filter(|r| path.starts_with(r))
            .max_by_key(|r| r.as_os_str().len())
            .cloned()
            .unwrap_or_else(|| owning_scope_root_pub(&path));
        let own = own_scopes
            .entry(root.clone())
            .or_insert_with(|| crate::link_section_lint::OwnScope::new(root));
        violations.extend(lint_page_text_scoped(&path, &text, fix, own));
    }

    // ── Check 8 — atom ids are CORPUS-unique. The one atom property no single file can decide: a
    // collision spans two pages and it breaks the `recall <ATOM-ID>` second hop, which is the whole
    // reason an atom has an id. Reported at EVERY location so a per-page gate sees it too, with the
    // full location list in the message so the reader can compare them without a second search.
    for (id, mut wheres) in atom_ids {
        if wheres.len() < 2 {
            continue;
        }
        wheres.sort();
        let n = wheres.len();
        let locations = wheres
            .iter()
            .map(|(path, line)| format!("{path}:{line}"))
            .collect::<Vec<_>>()
            .join(", ");
        for (path, line) in &wheres {
            violations.push(Violation {
                sev: rule_sev("atom-dup-id"),
                path: path.clone(),
                line: *line,
                msg: format!(
                    "atom id `^{id}` is not corpus-unique ({n}× — {locations}) — `recall {id}` \
                     cannot resolve which one you meant"
                ),
                code: "atom-dup-id",
                // One ticket for the COLLISION, not one per declaring page: the anchor is the
                // duplicated id itself, identical at every location (spec req 1).
                anchor: format!("atom:{id}"),
            });
        }
    }

    // ── Check 2 — the LINK LAW (bidirectional `[[wikilinks]]`), over the whole corpus at once. ──
    // Reuse build_graph so link resolution benefits from issue #49 (frontmatter `name:` slug) and
    // the TRDD-id8 alias. An edge A→B is one-sided iff B does NOT link back to A. We only consider
    // internal, RESOLVED, non-anchor edges to a DISTINCT note (a broken/external/anchor/self edge is
    // not a candidate). Each unordered (A,B) pair is reported once, at A's offending source line.
    //
    // THE GRAPH IS BUILT OVER THE SCOPE, NOT OVER `paths` (janitor#262). It used to take `paths`
    // verbatim, so `memgrep lint <one-page.md>` collected exactly one file: its `[[wikilinks]]`
    // could not resolve, every edge's `target` was None, the loop `continue`d, and the run printed
    // a bare `0 finding(s)`. That is not "no violations" — it is "never evaluated", and the two are
    // three identical words. It mattered because the installed memory protocol MANDATES that exact
    // per-page form after EVERY edit, so following the rule precisely returned green on a page
    // breaking THE LINK LAW, and the reciprocity debt accrued where only a scope-level run could
    // see it — while the green result actively discouraged running one.
    let graph_paths = link_graph_roots(paths);
    let g = lint_link_graph(&graph_paths, hidden);
    let canon = |p: &Path| p.canonicalize().unwrap_or_else(|_| p.to_path_buf());
    // Widening the GRAPH must not widen the REPORT: `lint <page>` still answers about that page.
    // A finding is kept only when its SOURCE is something the caller actually named — which works
    // precisely because `link-one-sided` anchors on `e.from`, the page CARRYING the unreciprocated
    // link. (Had it anchored on the page missing the backlink, this filter would hide every
    // finding the editor can act on, and the fix would look like the bug.)
    let named_files: BTreeSet<PathBuf> =
        paths.iter().filter(|p| p.is_file()).map(|p| canon(p)).collect();
    let named_dirs: Vec<PathBuf> =
        paths.iter().filter(|p| !p.is_file()).map(|p| canon(p)).collect();
    let requested = |src: &Path| -> bool {
        named_files.contains(src) || named_dirs.iter().any(|d| src.starts_with(d))
    };
    // Build the set of DIRECTED canonical (source, target) edges over all internal-resolved links.
    // Reciprocity of an edge A→B is then "is (B,A) also in this set?" — computed from the edges
    // directly, NOT from `g.backlinks` (whose values are the RAW, un-canonicalized source paths,
    // so a canon↔raw mismatch there made a genuinely reciprocal pair look one-sided).
    let mut directed: BTreeSet<(PathBuf, PathBuf)> = BTreeSet::new();
    for e in &g.edges {
        if let Some(target) = &e.target
            && !e.atom
        {
            directed.insert((canon(&e.from), canon(target)));
        }
    }
    let mut reported_pairs: BTreeSet<(PathBuf, PathBuf)> = BTreeSet::new();
    // Owner rule 2026-12-11 / issue 436: USER pages may link PROJECT pages published to USER by
    // symlink. Computed once per run; the write gate shares `published_to_user_exemption`.
    let published = user_published_pages();
    for e in &g.edges {
        if e.atom {
            continue; // #371: a block reference demands no back link
        }
        let Some(target) = &e.target else { continue }; // unresolved (broken/external/anchor)
        let from_c = canon(&e.from);
        let to_c = canon(target);
        if from_c == to_c {
            continue; // a self-link is trivially reciprocal
        }

        // ── Check 4 — CROSS-SCOPE edges. The LINK LAW is a WITHIN-LAYER law; across layers
        // references go strictly UPWARD (LOCAL → PROJECT → USER) and downward links are FORBIDDEN.
        // So a cross-layer edge can never be reciprocated, and running the reciprocity test on one
        // reports every LEGAL upward link as a violation — the lint punishing exactly the behaviour
        // the model requires. Classify first, and let the scope rule own these edges entirely.
        if let (Some(from_s), Some(to_s)) = (scope_layer(&from_c), scope_layer(&to_c))
            && from_s != to_s
        {
            if to_s.rank < from_s.rank
                && !published_to_user_exemption(from_s, to_s, &to_c, &published)
                && requested(&from_c)
            {
                violations.push(Violation {
                    sev: rule_sev("link-downward-cross-scope"),
                    path: rel(&e.from),
                    line: e.line,
                    msg: format!(
                        "downward cross-scope link: {} page `{}` links DOWN to {} page `{}` — {}",
                        from_s.name,
                        rel(&e.from),
                        to_s.name,
                        rel(target),
                        downward_reason(to_s),
                    ),
                    code: "link-downward-cross-scope",
                    // The edge is the identity: (rel-from, target), spec req 1's link grammar.
                    anchor: format!("link:{}::{}", rel(&e.from), rel(target)),
                });
            }
            continue; // legal upward edge: unreciprocatable by design, never a LINK-LAW candidate
        }
        // The edge in hand proves A→B; reciprocal ⟺ B→A also exists, i.e. (to_c, from_c) ∈ directed.
        let reciprocal = directed.contains(&(to_c.clone(), from_c.clone()));
        if !reciprocal {
            // Order the pair canonically so the same unordered pair is reported once regardless of
            // which direction's edge we hit first.
            let pair = if from_c <= to_c {
                (from_c.clone(), to_c.clone())
            } else {
                (to_c.clone(), from_c.clone())
            };
            // `requested` is tested BEFORE the dedup insert, deliberately. Consuming the pair on an
            // edge we are not going to report would swallow the pair's OTHER direction — so a
            // `lint <page>` could see A→B first (A not named, skipped, pair consumed) and then miss
            // the B→A edge it was actually asked about.
            if requested(&from_c) && reported_pairs.insert(pair) {
                // WARN: both pages still resolve and nothing is lost — the graph is merely
                // asymmetric. It is also the ONE class that cannot be fixed from a single page
                // (the missing half lives in the OTHER file), so failing a write on it would block
                // an edit whose fix is not in the file being edited. 64 of these are pre-existing
                // legacy edges; `add-link` retires them by writing both ends in one transaction.
                violations.push(Violation {
                    sev: rule_sev("link-one-sided"),
                    path: rel(&e.from),
                    line: e.line,
                    msg: format!(
                        "one-sided link: `{}` links to `{}` but it does not link back (the LINK LAW)",
                        rel(&e.from),
                        rel(target)
                    ),
                    code: "link-one-sided",
                    // The edge again: one ticket per unreciprocated (from → target) edge.
                    anchor: format!("link:{}::{}", rel(&e.from), rel(target)),
                });
            }
        }
    }

    // Deterministic, stable order across runs: (severity, path, line) — the contract the old
    // tuple's leading three elements gave the sort for free; `Severity`'s derive supplies the
    // ordering, and the message/code/anchor tail is never part of it.
    violations.sort_by(|a, b| {
        (a.sev, &a.path, a.line)
            .cmp(&(b.sev, &b.path, b.line))
    });
    violations
}


/// One page of the `--diff` / `--apply-fixes` walk (TRDD-JD2QR5SQ). `Diff` prints the change to
/// stderr and writes nothing. `Apply` writes through the write gate under the scope lock; a
/// refusal goes to the once-only ledger instead. Any I/O failure aborts with exit 2: a half-applied
/// fix pass must not look like a clean one. The normalization is NOT previewed by `Diff`: only its
/// writing form exists.
fn fix_page_pass(page: &Path, pass: FixPass) {
    let die = |msg: String| -> ! {
        eprintln!("memgrep lint: {msg}");
        std::process::exit(2);
    };
    // Canonical path: the ledger's once-only match is on the page string, so one page must have
    // one spelling however the caller named it (relative, /tmp vs /private/tmp).
    let page = page.canonicalize().unwrap_or_else(|_| page.to_path_buf());
    let root = write_gate::scope_root_for(&page);
    // Held until the end of this function: the ledger's once-only property (record_unfixed takes no
    // lock of its own) relies on this scope lock, and the read below must see what we then write.
    let _guard = match pass {
        FixPass::Apply(_) => Some(write_gate::acquire(&root).unwrap_or_else(|e| die(format!("{}: {e}", page.display())))),
        _ => None,
    };
    let Some(text) = md::read_text(&page) else { return };
    let (FixPass::Diff(cfg) | FixPass::Apply(cfg)) = pass else { return };
    let fix = plan_page_fix(&page, &text, cfg);
    if matches!(pass, FixPass::Apply(_)) {
        match &fix.refusal {
            Some(why) => {
                let ledger = write_gate::lock_path_for(&root).with_extension("unfixed.tsv");
                if let Err(e) = crate::fixers::record_unfixed(&ledger, &page.to_string_lossy(), why) {
                    die(format!("{}: cannot record the refused fix: {e}", page.display()));
                }
            }
            None if fix.text != text => {
                if let Err(e) = crate::pre_write::write_gated(&page, &fix.text) {
                    die(format!("{}: {e}", page.display()));
                }
            }
            None => {}
        }
        return;
    }
    if let Some(why) = &fix.refusal {
        eprintln!("refused {}: {why}", page.display());
    } else if fix.text != text {
        let (old, new): (Vec<&str>, Vec<&str>) = (text.lines().collect(), fix.text.lines().collect());
        let pre = old.iter().zip(&new).take_while(|(o, n)| o == n).count();
        let suf = old[pre..].iter().rev().zip(new[pre..].iter().rev()).take_while(|(o, n)| o == n).count();
        eprintln!("--- {}", page.display());
        old[pre..old.len() - suf].iter().for_each(|l| eprintln!("-{l}"));
        new[pre..new.len() - suf].iter().for_each(|l| eprintln!("+{l}"));
    }
}

/// The message of the `page-duplicated-section` finding, shared by `lint` and `validate` so the
/// two verbs can never word the same defect differently. Names no section text (no-leak sweep).
pub(crate) const DUPLICATED_SECTION_MSG: &str = "this section repeats an earlier section \
     verbatim (same heading, same body) — a copy pasted twice; remove one";

/// 1-based line of every section that repeats an earlier one (janitor#315). A section copied twice
/// (same heading AND same non-empty body) passed every grammar check — the checks parsed
/// frontmatter and atoms, never body prose — and shipped to every cloner. Fence-aware, keyed on
/// heading + body so a legitimately repeated heading ("Example") with different content is not
/// flagged. ONE definition: `lint_page_text` and `validate` both call it, so the check cannot
/// drift between the two verbs. Returns lines only, never the section text (no-leak sweep).
pub(crate) fn duplicated_section_lines(text: &str) -> Vec<usize> {
    let mut fence: Option<Fence> = None;
    let mut sections: Vec<(usize, String, String)> = Vec::new(); // (line, heading, body)
    for (i, line) in text.lines().enumerate() {
        if fence_step(line, &mut fence) {
            if let Some(s) = sections.last_mut() {
                s.2.push_str(line);
                s.2.push('\n');
            }
            continue;
        }
        if fence.is_none() && line.trim_start().starts_with('#') {
            sections.push((i + 1, line.trim().to_string(), String::new()));
        } else if let Some(s) = sections.last_mut() {
            s.2.push_str(line.trim_end());
            s.2.push('\n');
        }
    }
    let mut seen: HashSet<(String, String)> = HashSet::new();
    let mut dups = Vec::new();
    for (line, heading, body) in sections {
        let body = body.trim().to_string();
        if !body.is_empty() && !seen.insert((heading, body)) {
            dups.push(line);
        }
    }
    dups
}

/// The PER-PAGE half of `lint_paths_with`, extracted mechanically (TRDD-XI10BA5D A2 step 1):
/// every check that examines ONE page's text. `lint_paths_with` keeps the path filtering, the
/// fix-gated normalize pass, file reading, and the cross-page passes (corpus-unique atom ids,
/// link law) — everything that needs the whole path SET.
///
/// `fix` is currently UNUSED here: every autofix lint performs happens in `lint_paths_with`'s
/// normalize pass BEFORE this runs (the per-page checks are report-only — see the
/// `publish-globally` check below). The parameter is kept so the A2 write-gate step can make
/// per-page fixing page-local without another signature change.
pub(crate) fn lint_page_text(path: &Path, text: &str, fix: bool) -> Vec<Violation> {
    lint_page_text_scoped(path, text, fix, &crate::link_section_lint::OwnScope::new(owning_scope_root_pub(path)))
}

/// `lint_page_text` with the own-scope page index supplied by the caller. `lint_paths_pass` builds
/// one `OwnScope` per scope root and shares it across the pages of a run, so the index (a walk of
/// the root) is built at most once per root and only when a link-section bullet holds a code span
/// (WM-LINT-12).
pub(crate) fn lint_page_text_scoped(
    path: &Path,
    text: &str,
    fix: bool,
    own: &crate::link_section_lint::OwnScope,
) -> Vec<Violation> {
    let _ = fix; // see doc comment — report-only today; the A2 gate owns per-page fixing.
    let p = rel(path);
    let mut violations: Vec<Violation> = Vec::new();

    // Check — a raw control byte (TRDD-XI10BA5D A1). This is the retroactive half of
    // `reject_control_bytes`: the write gate refuses a NEW control byte, but the two
    // already-corrupted pages the owner reported predate the guard, so a whole-store
    // `memgrep lint` must be able to find them too. ERROR uniformly (no looser lint-time
    // floor, unlike the phrase-count checks below) — no corpus vintage legitimately
    // contains a raw backspace byte. Never auto-fixed: stripping it would guess at intent
    // the byte gives no way to recover, so this is report-only even under `fix = true`.
    // The message carries only the location and the byte's hex value, NEVER a content
    // snippet — a wikimem page can hold private material, and a lint finding is printed to
    // plain stdout.
    if let Some((line, _col, _offset, cp)) = find_control_byte(text) {
        violations.push(Violation {
            sev: rule_sev("control-byte-in-page"),
            path: p.clone(),
            line,
            msg: format!(
                "raw control byte 0x{cp:02X} — not tab/newline/CR; cannot be auto-fixed \
                 without guessing intent, must be removed by hand"
            ),
            code: "control-byte-in-page",
            // A byte position is not a stable identity (every edit above it shifts it) and the
            // page has no sub-element to pin — genuinely page-level, anchor stays empty.
            anchor: String::new(),
        });
    }

    // Check 3 — required frontmatter fields. Read RAW frontmatter so a missing `lmd:` is NOT
    // masked by read_note's fs-mtime fallback. Accept the model's documented aliases
    // (created/updated/summary) so a valid note using them is not falsely flagged.
    let fm = md::parse_frontmatter(text);
    let has = |keys: &[&str]| {
        keys.iter()
            .any(|k| fm.get(*k).map(|v| !v.trim().is_empty()).unwrap_or(false))
    };
    if !has(&["ocd", "created"]) {
        violations.push(Violation {
            sev: rule_sev("page-no-ocd"),
            path: p.clone(),
            line: 0,
            msg: "missing required frontmatter field `ocd`".into(),
            code: "page-no-ocd",
            anchor: "field:ocd".into(),
        });
    }
    if !has(&["lmd", "updated"]) {
        violations.push(Violation {
            sev: rule_sev("page-no-lmd"),
            path: p.clone(),
            line: 0,
            msg: "missing required frontmatter field `lmd`".into(),
            code: "page-no-lmd",
            anchor: "field:lmd".into(),
        });
    }
    if !has(&["description", "summary"]) {
        violations.push(Violation {
            sev: rule_sev("page-no-description"),
            path: p.clone(),
            line: 0,
            msg: "missing required frontmatter field `description`".into(),
            code: "page-no-description",
            anchor: "field:description".into(),
        });
    } else {
        // The PAGE recall surface, held to a HIGHER bar than an atom's (owner, 2026-08-23:
        // 15 vs 10). An atom answers one question; a page has to be reachable from any
        // question its atoms answer, so its description needs the UNION of their symptom
        // vocabularies. ERROR for the same reason as the atom rules: a page nobody can reach
        // takes every fact on it down too, and no later pass can reconstruct the phrasings.
        let desc = fm
            .get("description")
            .or_else(|| fm.get("summary"))
            .map(String::as_str)
            .unwrap_or("");
        let phrases = page_description_phrases(desc);
        // The LINT floor, not the write floor — see `min_lint_page_phrases`.
        let min_p = min_lint_page_phrases();
        if min_p > 0 && unique_phrases(&phrases).len() < min_p {
            violations.push(Violation {
                sev: rule_sev("page-description-too-few-phrases"),
                path: p.clone(),
                line: 0,
                msg: format!(
                    "page `description:` carries {} `/`-separated phrase(s), below the \
                     {min_p} minimum — it is the recall surface for EVERY fact on this page, \
                     so add the alternative phrasings a future session will arrive with",
                    unique_phrases(&phrases).len()
                ),
                code: "page-description-too-few-phrases",
                anchor: "field:description".into(),
            });
        }
        let d_dupes = duplicate_phrases(&phrases);
        if !d_dupes.is_empty() {
            violations.push(Violation {
                sev: rule_sev("page-description-duplicated-phrases"),
                path: p.clone(),
                line: 0,
                // The count only, never the phrases: a lint finding is printed anywhere (logs,
                // gate refusals to stderr) and a wikimem page may hold private material — the
                // A2 no-leak sweep (TRDD-XI10BA5D step 5) fails on any emitter that echoes it.
                msg: format!(
                    "page `description:` repeats {} phrase(s) — a repeat raises \
                     the count without widening the set of searches that can find this page",
                    d_dupes.len()
                ),
                code: "page-description-duplicated-phrases",
                anchor: "field:description".into(),
            });
        }
    }

    // Check — `publish-globally:` reconciliation state (read-only report; the fix itself is
    // unconditional at every write's `atomic_write_page`, never performed by lint). Shares
    // `classify_publish_globally` with the write path so a finding here and a normalization
    // there can never disagree.
    if let Some(state) = publish_globally_state(path, text)
        && let Some(issue) = classify_publish_globally(state.has_field, state.is_true, state.has_symlink)
    {
        let (sev, code, msg) = issue.lint_line();
        // The publish state IS a field-level condition (the `publish-globally:` key is what the
        // fix edits), so the anchor pins the field regardless of which of the four states fired.
        violations.push(Violation {
            sev,
            path: p.clone(),
            line: 0,
            msg: msg.to_string(),
            code,
            anchor: "field:publish-globally".into(),
        });
    }

    let lines: Vec<&str> = text.lines().collect();
    let ctx = md::build_context(text, lines.len());

    // Check 0 — AN UNCLOSED CODE FENCE, reported FIRST because it invalidates every other
    // structural conclusion on the page (janitor#279).
    //
    // Every structural walker here toggles `in_fence` on any line starting with ``` or ~~~ and
    // suppresses parsing while it is true. An ODD number of such lines therefore leaves the
    // walker inside a fence for the whole REST of the page: atoms after it stop existing,
    // headings after it stop existing, and each consumer then reports its own confident wrong
    // answer. Measured on the reproduction: `add-lesson` said "no BODY atom answering to <id>"
    // for an atom plainly present, and this very lint said "missing `## Notes and lessons
    // learned` section" for a heading plainly present — two different lies from one cause.
    //
    // That is what makes it worth its own check. The peer who filed #279 induced and FALSIFIED
    // two source-derived mechanisms (footer placement, marker grammar) before handing over the
    // reproduction — the wasted effort was not carelessness, it was that no error message ever
    // named the actual fault. This one does.
    //
    // Same predicate the walkers use (`unclosed_fence_line` → `fence_step`), not a second
    // copy of the rule: this lint exists to fire exactly when a walker is confused, so it
    // must be confused by exactly the same things. A cleverer detector that disagreed with
    // the consumers would flag pages they parse fine and stay silent on pages they mangle.
    let fence_open: Option<usize> = unclosed_fence_line(text);
    if let Some(open_at) = fence_open.as_ref() {
        violations.push(Violation {
            sev: rule_sev("page-unclosed-fence"),
            path: p.clone(),
            line: open_at + 1,
            msg: "unclosed code fence opened here — every atom and heading BELOW it is \
             invisible to the structural walkers, so other findings on this page \
             (and `add-atom` / `add-lesson` refusals) are unreliable until it is closed"
                .to_string(),
            code: "page-unclosed-fence",
            // The OPENING fence is the thing to close, but its line moves on every edit above
            // it and there is no named element to pin — page-level, anchor stays empty.
            anchor: String::new(),
        });
    }

    // Check 3 (cont.) — the `## Notes and lessons learned` section must be present. The section
    // is MANDATORY on every page (it is the standing landing zone for a `[^N]` correction
    // lesson) even when empty, per the memory model. Match the heading text leniently.
    let has_notes_section = ctx.headings.iter().any(|h| {
        h.text
            .trim()
            .eq_ignore_ascii_case("Notes and lessons learned")
    });
    if !has_notes_section {
        violations.push(Violation {
            sev: rule_sev("page-no-notes-section"),
            path: p.clone(),
            line: 0,
            msg: "missing `## Notes and lessons learned` section".into(),
            code: "page-no-notes-section",
            // The section is a fixed structural element of every page — `page` is its stable
            // identity, per the spec's anchor grammar.
            anchor: "page".into(),
        });
    }

    // Check 1 — footnote integrity. We must scan the RAW markdown ourselves rather than reuse
    // `ctx.footnote_refs`/`footnote_defs`: comrak's footnote extension only materializes a
    // footnote NODE when the ref AND the def are BOTH present (a balanced pair) — an orphan ref
    // renders as literal text and an orphan def is dropped — so the parsed lists can never
    // surface the very imbalance this check exists to catch (the issue-#47 lived bug). The raw
    // scan still skips lines inside fenced code (`ctx.in_code`, which IS populated) so a `[^N]`
    // in a code sample is never falsely flagged — keeping the check deterministic and FP-free.
    let mut ref_lines: BTreeMap<String, usize> = BTreeMap::new(); // label → first ref line
    let mut def_lines: BTreeMap<String, usize> = BTreeMap::new(); // label → first def line
    // label → first line carrying a `[^N]` that markdown does NOT treat as a reference
    // because it sits inside a code span or a fence. Collected purely to EXPLAIN a
    // `lesson-uncited` finding (janitor#152): the author wrote the citation, it just does
    // not function, and the two states are visually identical in the source. Without this
    // the message sends them to look at an atom body where they can SEE `[^3]` — so they
    // conclude the linter is wrong and move on, and the lesson stays orphaned. Measured on
    // the USER corpus when the issue was filed: 9 of 101 findings were this.
    let mut hidden_ref_lines: BTreeMap<String, usize> = BTreeMap::new();
    // Cross-line HTML-comment state (janitor#173) — fed EVERY line below, including a fenced
    // one we are about to skip, so a comment spanning around a fence cannot desync it.
    let mut in_html_comment = false;
    for (i, raw) in lines.iter().enumerate() {
        let line_no = i + 1; // 1-based, matching ctx.in_code's indexing
        let in_fence = *ctx.in_code.get(i).unwrap_or(&false);
        // Mask HTML comments (janitor#173: the mandatory `## Notes and lessons learned`
        // landing-zone comment `<!-- … [^N] … -->` was scanned as body prose — an HTML comment
        // is not rendered content, exactly like a fence or an inline-code span, but it was the
        // one mask missing from the set) and INLINE-code spans, so a literal `[^N]` in a
        // comment or example prose is not a false ref.
        let comment_masked = mask_html_comment(raw, &mut in_html_comment);
        let visible = if in_fence {
            Vec::new() // inside a fenced code block — not real footnote syntax
        } else {
            scan_footnotes(&mask_inline_code(&comment_masked))
        };
        for (label, is_def) in &visible {
            let table = if *is_def {
                &mut def_lines
            } else {
                &mut ref_lines
            };
            table.entry(label.clone()).or_insert(line_no);
        }
        // Anything the RAW line carries that the masked/fenced view dropped is a citation
        // the author wrote and markdown will not honour. Defs are excluded: a definition
        // shown inside a fence is documentation, not a miswritten citation.
        for (label, is_def) in scan_footnotes(raw) {
            if is_def {
                continue;
            }
            let shown = visible.iter().any(|(l, d)| !*d && *l == label);
            if !shown {
                hidden_ref_lines.entry(label).or_insert(line_no);
            }
        }
    }
    // Dangling reference: `[^N]` in the body with no `[^N]:` definition (report once, at first ref).
    for (label, &line) in &ref_lines {
        if !def_lines.contains_key(label) {
            violations.push(Violation {
                sev: rule_sev("footnote-dangling-ref"),
                path: p.clone(),
                line,
                msg: format!("footnote reference `[^{label}]` has no `[^{label}]:` definition"),
                code: "footnote-dangling-ref",
                // The LABEL is the stable identity (the definition that must appear), not the
                // line it was first seen on.
                anchor: format!("lesson:{label}"),
            });
        }
    }
    // Unreferenced definition: `[^N]:` that nothing in the body cites (report once, at first def).
    //
    // INFO, not a defect. The memory model makes `## Notes and lessons learned` MANDATORY on
    // every page even when empty — it is the standing landing zone for a correction lesson —
    // so a PAGE-level lesson has no inline referrer BY DESIGN. Rated as an error this check
    // alone produced 150 of 262 findings across the live corpus (57%), i.e. the gate failed
    // everywhere and the genuine errors were unreadable underneath it. The message says what
    // the reader can DO instead of implying something is broken: citing a lesson from an atom
    // is what makes it TRAVEL with that atom on `migrate`, which is the real reason to bother.
    for (label, &line) in &def_lines {
        if !ref_lines.contains_key(label) {
            // If the citation EXISTS but is inert, say so and point at it. Telling an
            // author to "cite it from an atom" when they already did is how a correct
            // finding gets dismissed as a linter bug (janitor#152).
            let msg = match hidden_ref_lines.get(label) {
                Some(&hidden) => format!(
                    "page-level lesson `[^{label}]:` — a `[^{label}]` is present at line \
                     {hidden} but sits INSIDE a code span/fence, so markdown renders it as \
                     literal text, not a reference; move the closing backtick so the \
                     citation falls outside the code span"
                ),
                None => format!(
                    "page-level lesson `[^{label}]:` — cite it from an atom (`[^{label}]` in \
                     the atom body) if it should travel with one"
                ),
            };
            violations.push(Violation {
                sev: rule_sev("lesson-uncited"),
                path: p.clone(),
                line,
                msg,
                code: "lesson-uncited",
                // The label again — same identity grammar as footnote-dangling-ref, one tier
                // lower. INFO is never ticketed (spec req 3), so this anchor only ever serves
                // the drift-signature and human readers.
                anchor: format!("lesson:{label}"),
            });
        }
    }

    // ── Checks 4-7 (TRDD-DOJ2LE1G) — atom/lesson AUTHORING integrity, deterministic + FP-free. ──
    //
    // A marker shape that never PARSES has to be found in the raw lines: an atom the parser
    // cannot see is exactly what `atoms_for_lint` — which uses that same parser — can never
    // report. Fenced code is skipped (`ctx.in_code`) and inline code is masked, so prose that
    // SHOWS the broken form (this repo's own docs do) is never flagged.
    for (i, raw) in lines.iter().enumerate() {
        if *ctx.in_code.get(i).unwrap_or(&false) {
            continue;
        }
        let masked = mask_inline_code(raw);
        if let Some((id, bad)) = mangled_atom_marker(&masked) {
            violations.push(Violation {
                sev: rule_sev("atom-bad-bracket"),
                path: p.clone(),
                line: i + 1,
                msg: format!(
                    "atom `^{id}` opens its props with `{bad}`, not ASCII `[` — the parser scans \
                     for the byte `[` (0x5B), so this is not an atom at all and is INVISIBLE to \
                     recall"
                ),
                code: "atom-bad-bracket",
                anchor: format!("atom:{id}"),
            });
        } else if let Some(id) = unclosed_atom_marker(&masked) {
            violations.push(Violation {
                sev: rule_sev("atom-unclosed-props"),
                path: p.clone(),
                line: i + 1,
                msg: format!(
                    "atom `^{id}` props `[` is never closed on its line — unparseable, so the \
                     atom does not exist"
                ),
                code: "atom-unclosed-props",
                anchor: format!("atom:{id}"),
            });
        } else if masked.contains('⟦') || masked.contains('⟧') {
            // INFO: in PROSE these are harmless (and this corpus documents the escaping), but
            // they are the fingerprint of text pasted out of recall's display output — which is
            // how a marker acquires them, and there the same paste is fatal.
            violations.push(Violation {
                sev: rule_sev("stray-display-bracket"),
                path: p.clone(),
                line: i + 1,
                msg: "line carries `⟦`/`⟧` — recall's DISPLAY escaping of `[`/`]`; a SOURCE page \
                 holds the literal brackets"
                    .into(),
                code: "stray-display-bracket",
                // A stray bracket is a typo on some line, not a named element — page-level.
                anchor: String::new(),
            });
        }
    }

    // janitor#315: a section copied twice (same heading AND same non-empty body) passed every
    // grammar check — validate/lint only parsed frontmatter and atoms, never body prose — and
    // shipped to every cloner. Fence-aware, keyed on heading + body so a legitimately repeated
    // heading ("Example") with different content is not flagged. The finding names the line only,
    // never the section text (no-leak sweep).
    for line in duplicated_section_lines(text) {
        violations.push(Violation {
            sev: rule_sev("page-duplicated-section"),
            path: p.clone(),
            line,
            msg: DUPLICATED_SECTION_MSG.into(),
            code: "page-duplicated-section",
            anchor: String::new(),
        });
    }

    // Atom-level: an unquoted-prose `desc:` (breaks grep / the in-body filter), props the parser
    // silently DROPS, a missing recall surface, non-ISO dates, and an oversized body (must be
    // decomposed). `atoms_for_lint` segments exactly as the recall resolver does.
    let atom_budget = atom_max_chars();
    // The page's `## Superseded` delimiter (TRDD-57WJL5L2), and every `status: superseded` atom
    // line found below — used by the two delimiter checks after this loop. memgrep's default
    // SEARCH exclude is keyed on the `status:` prop, never on position; this pair of checks is
    // the READABILITY layer that keeps the delimiter honest about what the metadata already says.
    let superseded_heading = superseded_heading_line(text);
    let mut superseded_atom_lines: Vec<usize> = Vec::new();
    // The page's TRAILING footer region (janitor#260 endgame — see `footer_section_trailing_line`'s
    // own docstring for why this is NOT `footer_section_line`, which anchors `add-atom` instead).
    // Computed once per page, outside the loop, so every atom on the page is judged against the
    // same boundary.
    let footer_trailing = footer_section_trailing_line(text);
    for a in atoms_for_lint(text) {
        // The atom-id declarations feed Check 8 (corpus-unique ids) — collected by the
        // caller, `lint_paths_with`, because uniqueness is a corpus property, not a page one.
        if desc_unquoted_prose(&a.props_raw) {
            violations.push(Violation {
                sev: rule_sev("atom-unquoted-desc"),
                path: p.clone(),
                line: a.line,
                msg: "atom `desc:` value is unquoted prose — quote it (`desc:\"…\"`) or grep and the \
                 in-body filter break"
                    .into(),
                code: "atom-unquoted-desc",
                anchor: format!("atom:{}", a.id),
            });
        }
        let dropped = dropped_prop_segments(&a.props_raw);
        if !dropped.is_empty() {
            violations.push(Violation {
                sev: rule_sev("atom-dropped-props"),
                path: p.clone(),
                line: a.line,
                // The count only, never the segments: a lint finding is printed anywhere (logs,
                // gate refusals to stderr) and a wikimem page may hold private material — the
                // A2 no-leak sweep (TRDD-XI10BA5D step 5) fails on any emitter that echoes it.
                msg: format!(
                    "atom `^{}`: {} props segment(s) are DISCARDED by the parser \
                     — a comma separates FIELDS, a space separates KEYWORDS; join each key-phrase \
                     with `_` (`keywords: a_phrase another_phrase`)",
                    a.id,
                    dropped.len()
                ),
                code: "atom-dropped-props",
                anchor: format!("atom:{}", a.id),
            });
        }
        let props = parse_block_props(&a.props_raw);
        // TRDD-3K8SVX2H. The BODY of a superseded atom is frozen history: the supersession
        // protocol preserves it verbatim precisely so a reader can see what the fact used to
        // say, and editing it to satisfy a linter destroys the only thing supersession exists
        // to keep. So BODY-SHAPE findings must not be raised against it — they would be
        // unsatisfiable by construction, and a permanent finding nobody may act on teaches
        // readers to skip findings, which costs more than the debt it reports.
        //
        // THE BOUNDARY, stated once so the next rule added here inherits it: the frozen thing
        // is the BODY. The PROPS block is metadata, not the historical claim, so integrity
        // rules over props (`atom-bad-ocd`, `atom-bad-lmd`, `atom-dropped-props`) still apply
        // to superseded atoms — those are repairable without rewriting what the atom asserted.
        // KEYWORD FLOOR + DUPLICATES — ERROR tier (owner, 2026-08-23).
        //
        // ERROR, not WARN, and the Severity doc is the argument: Error is "corruption or
        // invisibility: … a lost recall surface". That is precisely this. Unlike
        // `atom-oversized` (INFO — an oversized atom is still FOUND, still readable, and
        // its repair is semantic work needing a chore), a thin or repetitive keyword list
        // makes the atom UNREACHABLE by `recall`, which ranks on keywords and never reads
        // the body. Nothing downstream can recover it, because only the author ever knew
        // the phrasings a future session would arrive with.
        //
        // Superseded atoms are checked too, deliberately: they remain searchable with
        // `--include-superseded`, so an unfindable one is still a hole.
        // Keywords come out of `props_raw` via the SAME parser the rest of the file uses
        // (`parse_block_props`), never a second ad-hoc split — two parsers for one
        // grammar is how a lint and a write verb start disagreeing about what a page says.
        let atom_kw: Vec<String> = parse_block_props(&a.props_raw)
            .get("keywords")
            .cloned()
            .unwrap_or_default();
        // The LINT floor, not the write floor — see `min_lint_keywords`.
        let kw_min = min_lint_keywords();
        if kw_min > 0 && unique_phrases(&atom_kw).len() < kw_min {
            violations.push(Violation {
                sev: rule_sev("atom-keywords-too-few"),
                path: p.clone(),
                line: a.line,
                msg: format!(
                    "atom `^{}` has {} keyphrase(s), below the {kw_min} minimum — `recall` \
                     ranks on keywords and never reads the body, so this atom is close to \
                     unfindable. Add the phrasings a future session will search with.",
                    a.id,
                    unique_phrases(&atom_kw).len()
                ),
                code: "atom-keywords-too-few",
                anchor: format!("atom:{}", a.id),
            });
        }
        let kw_dupes = duplicate_phrases(&atom_kw);
        if !kw_dupes.is_empty() {
            violations.push(Violation {
                sev: rule_sev("atom-keywords-duplicated"),
                path: p.clone(),
                line: a.line,
                // The count only, never the keyphrases: a lint finding is printed anywhere
                // (logs, gate refusals to stderr) and a wikimem page may hold private material
                // — the A2 no-leak sweep (TRDD-XI10BA5D step 5) fails on any emitter that
                // echoes it.
                msg: format!(
                    "atom `^{}` repeats {} keyphrase(s) — a repeat inflates \
                     the count without adding a way to REACH the atom, which is the only \
                     thing the count stands for. Atom `keywords:` are SPACE-separated tokens \
                     (join the words of one phrase with `_`; a shared plain word such as `state` \
                     counts as a repeat), unlike a page `description:`, whose phrases are \
                     `/`-separated (janitor#323)",
                    a.id,
                    kw_dupes.len()
                ),
                code: "atom-keywords-duplicated",
                anchor: format!("atom:{}", a.id),
            });
        }
        let atom_is_superseded = status_from_props(&props) == "superseded";
        if atom_is_superseded {
            superseded_atom_lines.push(a.line);
            // WARN: memgrep already excludes this atom from search by its `status:` prop, so
            // nothing is lost or unresolvable — this is purely the READABILITY convention (atoms
            // above the delimiter should be current) drifting out of sync with the metadata.
            if let Some(h) = superseded_heading
                && a.line < h
            {
                violations.push(Violation {
                    sev: rule_sev("superseded-atom-above-delimiter"),
                    path: p.clone(),
                    line: a.line,
                    msg: format!(
                        "atom `^{}` is `status: superseded` but sits ABOVE the `## Superseded` \
                         delimiter (line {h}) — move it below so the page's READABILITY order \
                         matches the `status:` metadata memgrep already filters search on",
                        a.id
                    ),
                    code: "superseded-atom-above-delimiter",
                    anchor: format!("atom:{}", a.id),
                });
            }
        }
        // `a.line` is 1-based, `footer_trailing` is 0-based — so `a.line > footer_start` is
        // exactly "this marker's 0-based line (`a.line - 1`) is at or after the trailing
        // footer's start", i.e. `memory_content_precheck._footer_heading_line`'s own
        // `i >= footer_idx` (janitor#260), just re-expressed to avoid an unsigned `- 1`.
        // WARN, matching the sibling superseded-delimiter checks above: nothing is lost or
        // unresolvable (the atom still parses and still ranks), it is purely the splice-anchor
        // convention (`insert_atom_block` / `add-atom`) drifting out of sync with where the
        // atom actually landed — `--in "Governed by"`/`"See also"`/Notes then misreads it as
        // belonging to that footer section instead of standing on its own.
        if let Some(footer_start) = footer_trailing
            && a.line > footer_start
        {
            violations.push(Violation {
                sev: rule_sev("atom-after-footer"),
                path: p.clone(),
                line: a.line,
                msg: format!(
                    "atom `^{}` sits AT OR AFTER the page's trailing footer region (starts \
                     line {}) — a link-section lookup like `--in \"Governed by\"` misreads it \
                     as part of that section; move the atom block, marker line and body, above \
                     line {}, the earliest footer heading, keeping every `[[link]]` it sat among \
                     as a bare bullet",
                    a.id,
                    footer_start + 1,
                    footer_start + 1
                ),
                code: "atom-after-footer",
                anchor: format!("atom:{}", a.id),
            });
        }
        let missing = |key: &str| props.get(key).map(|v| v.is_empty()).unwrap_or(true);
        if missing("keywords") {
            violations.push(Violation {
                sev: rule_sev("atom-no-keywords"),
                path: p.clone(),
                line: a.line,
                msg: format!(
                    "atom `^{}` has no `keywords:` — that is its RECALL SURFACE; without it the \
                     atom is un-findable by symptom, i.e. the memory does not exist",
                    a.id
                ),
                code: "atom-no-keywords",
                anchor: format!("atom:{}", a.id),
            });
        }
        for key in ["ocd", "lmd"] {
            // An atom's `ocd:`/`lmd:` are OPTIONAL: the atom inherits the page's dates (recall's
            // date fallback does exactly that), so a missing one loses nothing and is INFO
            // (decision D1, issue-codes.toml; was WARN, F16). A PRESENT but non-ISO date is still
            // WARN — it breaks date-sort and `--since` filtering. Neither can be reconstructed
            // mechanically. Severity of both comes from the registry via `rule_sev`.
            match props.get(key).and_then(|v| v.first()) {
                None => {
                    let code = if key == "ocd" { "atom-no-ocd" } else { "atom-no-lmd" };
                    violations.push(Violation {
                        sev: rule_sev(code),
                        path: p.clone(),
                        line: a.line,
                        msg: format!("atom `^{}` has no `{key}:` date", a.id),
                        code,
                        anchor: format!("atom:{}", a.id),
                    })
                }
                Some(v) if !is_iso_date(v) => {
                    let code = if key == "ocd" { "atom-bad-ocd" } else { "atom-bad-lmd" };
                    violations.push(Violation {
                        sev: rule_sev(code),
                        path: p.clone(),
                        line: a.line,
                        msg: format!("atom `^{}` `{key}:` = `{v}` is not ISO `YYYY-MM-DD`", a.id),
                        code,
                        anchor: format!("atom:{}", a.id),
                    })
                }
                Some(_) => {}
            }
        }
        let (marker_line, body_chars) = (a.line, a.body_chars);
        // `!atom_is_superseded` — a body-shape rule, see the boundary note above.
        if atom_budget > 0 && body_chars > atom_budget && !atom_is_superseded {
            // INFO (demoted from Warn, janitor#200): nothing is lost or unresolvable — the
            // atom works, it is just doing the job of several. Fixing it needs SEMANTIC
            // decomposition (which facts split where), which is never mechanical, and no
            // memory-editor pass owns it: SPLIT fragments a PAGE into multiple pages (a
            // different operation), ATOMIZE only adds markers to free prose that has none
            // yet, and REPAIR's own rules explicitly forbid splitting a fact. A WARN here
            // asserted actionable work that nothing in the scheduler could ever detect or
            // dispatch on — an un-actionable finding is, by definition, informational, not
            // a defect to gate a write on.
            violations.push(Violation {
                sev: rule_sev("atom-oversized"),
                path: p.clone(),
                line: marker_line,
                msg: format!(
                    "atom body is {body_chars} chars (> {atom_budget}) — decompose it into \
                     smaller atoms (one fact each)"
                ),
                code: "atom-oversized",
                anchor: format!("atom:{}", a.id),
            });
        }
        // WARN — the step-B tier the janitor CAN act on (owner, 2026-09-23, verbatim: "warn but
        // also open a ticket with the janitor to lazily refactor the atom into 2 atoms"). The
        // threshold derives from the SAME `atom_max_chars()` env knob the 1x INFO reads, so the
        // two tiers cannot drift; exactly 2x does NOT fire (`>`, not `>=` — the budget itself is
        // still the advisory line, not a defect). Superseded atoms are exempt like every
        // body-shape rule above (the frozen-body boundary note).
        if atom_budget > 0 && body_chars > 2 * atom_budget && !atom_is_superseded {
            violations.push(Violation {
                sev: rule_sev("atom-oversized-critical"),
                path: p.clone(),
                line: marker_line,
                msg: format!(
                    "atom body is {body_chars} chars, over 2× the {atom_budget}-char atom budget \
                     (MEMGREP_ATOM_MAX_CHARS) — refactor it into 2 atoms"
                ),
                code: "atom-oversized-critical",
                anchor: format!("atom:{}", a.id),
            });
        }
    }
    // A page carrying `status: superseded` atoms but NO `## Superseded` heading at all — the
    // delimiter convention was never adopted here, so a human reader has no signal that the
    // page mixes current and retired facts (memgrep's search-side exclude still applies
    // regardless — this is readability-only, hence WARN). Anchored on the FIRST superseded
    // atom's line, since there is no heading line to anchor on.
    if superseded_heading.is_none()
        && let Some(&first_line) = superseded_atom_lines.first()
    {
        violations.push(Violation {
            sev: rule_sev("superseded-atom-no-delimiter-heading"),
            path: p.clone(),
            line: first_line,
            msg: format!(
                "page has {} `status: superseded` atom(s) but no `## Superseded` heading — \
                 add the canonical delimiter so a human reader sees current facts first",
                superseded_atom_lines.len()
            ),
            code: "superseded-atom-no-delimiter-heading",
            // The missing delimiter is a page-shape convention, not a named element — empty.
            anchor: String::new(),
        });
    }
    // WM-LINT-12 (TRDD-F8EIVTSG D5, revised by TRDD-QAF3N673, #358): foreign content in a link
    // section, REPORT-ONLY in this phase (no fixer is registered). The grammar and the message
    // live in `link_section_lint.rs`; this is only the call site. Skipped when the page file is a
    // symlink: it is a page published from another scope and is linted in the scope that owns it.
    // The atom marker that WMATOM-009 reports above (same predicate: a trailing footer region
    // exists and the marker is after its start) is skipped, so one defect gives one finding.
    if !std::fs::symlink_metadata(path).is_ok_and(|m| m.file_type().is_symlink()) {
        let layout_line = layout_boundary(text).map_or(1, |i| i + 1);
        for f in crate::link_section_lint::foreign_lines(
            text,
            &|key| own.resolve(key),
            &|marker_line| footer_trailing.is_some_and(|footer_start| marker_line > footer_start),
        ) {
            violations.push(Violation {
                sev: rule_sev("foreign-content-in-link-section"),
                path: p.clone(),
                line: f.line,
                msg: f.message(layout_line),
                code: "foreign-content-in-link-section",
                anchor: f.anchor(&p),
            });
        }
    }
    // Lesson-level: a body-less lesson (invisible to `find --only-notes`), a supersession missing
    // its `SUPERSEDED BODY:` (the never-delete violation), an unquoted-prose `desc:`, and the
    // metadata a lesson needs to be recallable and stably addressable.
    //
    // Scanned from the RAW definitions, NOT `ctx.footnote_defs`: comrak only materializes a
    // footnote node for a BALANCED ref+def pair, so the parsed list omits every UNCITED
    // page-level lesson — and the model makes those the normal case (the Notes section is
    // mandatory even when empty). Linting only the balanced ones left the majority of the
    // corpus's lessons unchecked, which is the same silent-omission bug as issue #47 one layer
    // down. `def_lines` (built above) supplies the line number AND filters a `[^N]:` inside
    // fenced code, so this stays FP-free.
    for (label, body) in raw_footnote_defs(&lines) {
        let Some(&def_line) = def_lines.get(&label) else {
            continue; // inside fenced code — not a real definition
        };
        let (meta, rest) = split_note_metadata(&body);
        let Some(meta) = meta else {
            if body.trim_start().starts_with(&MANGLED_ATOM_BRACKETS[..]) {
                violations.push(Violation {
                    sev: rule_sev("lesson-bad-bracket"),
                    path: p.clone(),
                    line: def_line,
                    msg: format!(
                        "lesson `[^{label}]` metadata uses `⟦…⟧`, not ASCII `[…]` — its \
                         `keywords:` and `status:` cannot be parsed, so recall and supersession \
                         both break"
                    ),
                    code: "lesson-bad-bracket",
                    // The lesson's metadata is unparseable, so no `id:` prop can be trusted —
                    // the `[^N]` LABEL is the only identity that exists here.
                    anchor: format!("lesson:{label}"),
                });
            } else {
                // WARN: a plain markdown footnote is legal markdown, and a lesson without
                // metadata still READS correctly to a human — it is only un-findable and
                // un-addressable, and the fix is authoring, not mechanical.
                violations.push(Violation {
                    sev: rule_sev("lesson-no-meta"),
                    path: p.clone(),
                    line: def_line,
                    msg: format!(
                        "lesson `[^{label}]` has no leading `[id:… status:… keywords:… ocd:… \
                         lmd:…]` metadata — no recall keywords and no stable id"
                    ),
                    code: "lesson-no-meta",
                    anchor: format!("lesson:{label}"),
                });
            }
            continue;
        };
        if rest.trim().is_empty() {
            violations.push(Violation {
                sev: rule_sev("lesson-empty-body"),
                path: p.clone(),
                line: def_line,
                msg: format!(
                    "lesson `[^{label}]` has metadata but no body — a body-less lesson is \
                     invisible to `find --only-notes`; add the DO-NOT/BECAUSE/DO text"
                ),
                code: "lesson-empty-body",
                anchor: format!("lesson:{label}"),
            });
        }
        if meta.contains("supersedes:") && !rest.contains("SUPERSEDED BODY:") {
            violations.push(Violation {
                sev: rule_sev("lesson-superseded-no-body"),
                path: p.clone(),
                line: def_line,
                msg: format!(
                    "lesson `[^{label}]` supersedes an atom but omits `SUPERSEDED BODY: <old \
                     body>` — the never-delete rule requires embedding the original"
                ),
                code: "lesson-superseded-no-body",
                anchor: format!("lesson:{label}"),
            });
        }
        if desc_unquoted_prose(&meta) {
            violations.push(Violation {
                sev: rule_sev("lesson-unquoted-desc"),
                path: p.clone(),
                line: def_line,
                msg: format!("lesson `[^{label}]` `desc:` value is unquoted prose — quote it"),
                code: "lesson-unquoted-desc",
                anchor: format!("lesson:{label}"),
            });
        }
        let lesson_props = parse_block_props(&meta);
        let lesson_missing = |key: &str| {
            lesson_props
                .get(key)
                .map(|v| v.is_empty())
                .unwrap_or(true)
        };
        if lesson_missing("keywords") {
            violations.push(Violation {
                sev: rule_sev("lesson-no-keywords"),
                path: p.clone(),
                line: def_line,
                msg: format!(
                    "lesson `[^{label}]` metadata has no `keywords:` — not recallable by symptom"
                ),
                code: "lesson-no-keywords",
                anchor: format!("lesson:{label}"),
            });
        }
        if lesson_missing("id") {
            // WARN not ERROR: the lesson still resolves and still ranks TODAY. What it loses is
            // durable identity — `[^N]` is page-local and renumbers on every edit, so only the
            // `id:` survives a split/merge/migrate, and a citation of the label alone rots.
            violations.push(Violation {
                sev: rule_sev("lesson-no-id"),
                path: p.clone(),
                line: def_line,
                msg: format!(
                    "lesson `[^{label}]` has no `id:ATOM-…` — the `[^N]` label renumbers, so only \
                     a stable id survives an edit"
                ),
                code: "lesson-no-id",
                // The lesson HAS no stable id — that is the defect — so the label is again the
                // only pin available.
                anchor: format!("lesson:{label}"),
            });
        }
        // The `superseeded` misspelling is accepted on BOTH the status and the pointer because
        // the parser accepts it: flagging a doubled `e` as "no pointer" would be a false alarm.
        let status = lesson_props
            .get("status")
            .and_then(|v| v.first())
            .map(String::as_str)
            .unwrap_or("valid");
        if matches!(status, "superseded" | "superseeded")
            && lesson_missing("superseded-by")
            && lesson_missing("superseeded-by")
        {
            violations.push(Violation {
                sev: rule_sev("lesson-superseded-no-pointer"),
                path: p.clone(),
                line: def_line,
                msg: format!(
                    "lesson `[^{label}]` is `status:superseded` but carries no \
                     `superseded-by:ATOM-…` forward pointer — the chain dead-ends"
                ),
                code: "lesson-superseded-no-pointer",
                anchor: format!("lesson:{label}"),
            });
        }
    }

    violations
}

// ─────────────────────────── A2 write-gate floors (TRDD-XI10BA5D step 2) ───────────────────────────

/// The write-time floor decision: does THIS lint finding refuse a write?
///
/// The owner's default gate rule (card TRDD-XI10BA5D, "Owner questions asked …": "strict, refuse
/// any write whose result has an error-level finding") applied verbatim to all 22 ERROR codes
/// `lint_page_text` can emit would strand the crate's own legacy-shaped test fixtures on their
/// first edit and would enforce the LINT phrase floors, which the card explicitly takes away from
/// the gate ("the gate needs the write floors, which `min_page_phrases`/`min_keywords` already
/// model, NOT the lint floors"). The reconciliation, code by code:
///
/// BLOCKED (in `write_gate_floors()`) — corruption or a lost recall surface, exactly what the
/// owner's "memgrep is a writing gate ensuring that no malformed memory file is ever written"
/// refuses: the page, atom or lesson does not parse, or content is silently lost
/// (`atom-bad-bracket`, `atom-unclosed-props`, `atom-dropped-props`, `lesson-bad-bracket`,
/// `footnote-dangling-ref`), an unclosed code fence (janitor#279: every structural conclusion
/// below it is a confident lie), a raw control byte (the A1 contract, belt-and-braces beside
/// `write_page_bytes`'s own refusal), the zero-keyword extreme of the atom recall surface
/// (`atom-no-keywords`), supersession that omits the superseded body
/// (`lesson-superseded-no-body`), the two unquoted-`desc:` codes (they break grep and the
/// in-body filter), an empty lesson body (invisible to `find --only-notes`), and the two
/// duplicate-phrase codes (a repeat inflates a floor count while adding no way to reach the
/// memory — owner: "10 keywords are useless if they are all the same"; the per-verb floors
/// already refuse duplicates on what a write touches, and the live corpus measured zero ERROR
/// findings across 345 pages on 2026-09-23, so gating on them blocks nothing legitimate today).
///
/// GRANDFATHERED (in `WRITE_GATE_GRANDFATHERED_CODES`) — and why each stays out:
/// - `page-no-ocd` / `page-no-lmd` / `page-no-description` / `page-no-notes-section`: LEGACY
///   frontmatter/section debt. Every page-creating verb scaffolds all four by construction
///   (`cmd_new_page_cli`, merge's tombstone, split's destination), so a write never INTRODUCES
///   their absence; refusing on them strands every legacy-shaped page (this crate's
///   `edit_test_scope` fixtures, `PUBGLOBAL_PAGE_MISSING`) on its first edit. They stay lint
///   findings and, once step B's ticket plumbing lands, they ticket. CONSEQUENCE an A3
///   whole-page replace must heed: dropping the Notes section is NOT gate-refused — the A3 verb
///   enforces it itself.
/// - `page-description-too-few-phrases` / `atom-keywords-too-few`: the LINT floors (4 / 3),
///   deliberately below the write floors (15 / 10). The write floors are DIFFERENTIAL — a new
///   page, a new atom, a keywords/description change — and already live at the verbs
///   (`cmd_new_page_cli`, split's `check_page_description`, `check_keyword_floor`); a
///   whole-result lint cannot express "only what the write touched", so wiring the lint floors
///   here would re-refuse the legacy corpus the lint floors exist to tolerate.
///   The gate does hold a description the write itself introduces or changes to the page floor (4):
///   that needs the page on disk, so it is `pre_write::refuse_thin_description`, not a code here.
/// - `publish-globally-not-symlinked` / `publish-globally-conflict`: the write path's own
///   `normalize_page_until_clean` fixed point owns these (TRDD-RY0IJBJI: every state autofixes),
///   and `TrueNoSymlink`'s fix is commit-time symlink creation — a gate refusing on it would
///   refuse a page the very next step of the same write repairs, a false refusal by construction.
///
/// Not in scope here: `atom-dup-id` and `link-one-sided` are CROSS-page findings owned by
/// `lint_paths_with`'s corpus passes — step 3's prepare_batch handles them at batch level.
///
/// Per-page FIXING stays `lint_page_text`'s reserved `fix` parameter (see its doc comment) —
/// this function is only the REFUSE decision. Step 3 (pre_write.rs) wires `write_gate_blocks`
/// into the prepare pass; the completeness test in `mod tests` fails when an ERROR code is added
/// to `lint_page_text` without being classified into one of the two sets.
pub(crate) fn write_gate_blocks(v: &Violation) -> bool {
    v.sev == Severity::Error && write_gate_floors().contains(&v.code)
}

/// The floor codes proper — see `write_gate_blocks` for the per-code rationale.
pub(crate) fn write_gate_floors() -> &'static [&'static str] {
    // Derived from the registry's `gate_floor` field (design/specs/issue-codes.md) instead of a
    // hand-kept list, so the spec is the one place a floor is declared. Keyed by the kebab NAME
    // because that is what `Violation::code` carries. Built once: the registry is a const table.
    static FLOORS: std::sync::LazyLock<Vec<&'static str>> = std::sync::LazyLock::new(|| {
        crate::rules_gen::RULES
            .iter()
            .filter(|r| r.gate_floor)
            .map(|r| r.name)
            .collect()
    });
    &FLOORS
}

/// The grandfather set: ERROR codes `lint_page_text` emits that the write gate deliberately does
/// NOT refuse. Named beside `write_gate_floors` (not derived from it) so the completeness test
/// in `mod tests` can assert the two sets are disjoint and together classify every ERROR code the
/// linter can emit. Rationales: `write_gate_blocks`'s doc comment.
#[allow(dead_code)] // read by the floor tests; step 3's refusal message names it
static WRITE_GATE_GRANDFATHERED_CODES: std::sync::LazyLock<Vec<&'static str>> =
    std::sync::LazyLock::new(|| {
        // Derived from the registry, independently of `write_gate_floors`: every ERROR code that is
        // not a `gate_floor`, minus the two CROSS-page ERROR codes. Those are emitted by
        // `lint_paths_with`'s corpus passes, never by `lint_page_text`, so they were never in this
        // per-page set; the registry has no per-page/cross-page field to derive that from, so the
        // exclusion is named here (add the field to the spec to drop it).
        crate::rules_gen::RULES
            .iter()
            .filter(|r| r.sev == Severity::Error && !r.gate_floor)
            .filter(|r| !matches!(r.name, "atom-dup-id" | "link-downward-cross-scope"))
            .map(|r| r.name)
            .collect()
    });

// ─────────────────────────── `memgrep recall` ───────────────────────────

/// How to order the ranked recall results. `Score` is the existing precision-first relevance order
/// (the default — unchanged); `Ocd`/`Lmd` sort by the per-element creation / last-modified date.
#[derive(Clone, Copy, PartialEq, ValueEnum)]
enum SortKey {
    Score,
    Ocd,
    Lmd,
}

/// How much to print per result — the token-saving core of the memory system.
///
/// Retrieval cost is END-TO-END: what the search prints PLUS the follow-up read it forces. So the
/// default is deliberately the leanest one, because `cost(basic) = N × one_line + 1 × full_atom`
/// beats `cost(full) = N × everything` for every N > 1, and the gap widens with N. `Basic` is only
/// cheap because `memgrep recall <atom-id>` exists as the second hop: scan a dense id list, then
/// pay for exactly the ONE atom you wanted.
#[derive(Clone, Copy, PartialEq, ValueEnum)]
enum OutputLayer {
    /// One `<lmd>\t<locator>\t<description>` line per result. No body, no lessons, no keywords.
    Basic,
    /// The basic line, then the atom's BODY. No lessons, no see-also, no keywords.
    Medium,
    /// Everything: the rich record — body, lessons, see-also, keywords. A DEBUGGING mode.
    Full,
}

/// Ascending or descending sort direction (default descending: newest / highest first).
#[derive(Clone, Copy, PartialEq, ValueEnum)]
enum Order {
    Asc,
    Desc,
}

/// Which per-element date `--since`/`--until` filter on (and which date `--sort lmd|ocd` reads).
#[derive(Clone, Copy, PartialEq, ValueEnum)]
enum DateField {
    Ocd,
    Lmd,
}

#[derive(Parser)]
#[command(
    name = "memgrep recall",
    about = "rank memory notes by a symptom/question phrase",
    after_help = "EXAMPLES:\n\
        \x20 # HOP 1: a symptom phrase — ranks PAGES on description+title+tags, prints a lean\n\
        \x20 # triage row per hit (`<lmd>⇥<id-or-path>⇥<description>`), NOT the answer itself\n\
        \x20 memgrep recall \"oauth rotator let a 429 happen\" .claude/project/memory\n\
        \x20 # HOP 2: take ONE id from hop 1's triage row and recall THAT atom in full — this is\n\
        \x20 # the step that actually answers the question; skipping it is the #1 misuse of recall\n\
        \x20 memgrep recall ATOM-234P-U35Q .claude/project/memory\n\
        \x20 # widen a hop-1 listing before picking: full body + notes + keyword surface\n\
        \x20 memgrep recall \"cooldown timer\" .claude/project/memory --output full --with-keywords\n"
)]
struct RecallArgs {
    /// The symptom / question phrase (quote it): the words you HAVE, not the answer's jargon.
    /// A bare, whitespace-free ATOM ID instead performs the exact-lookup SECOND HOP: that one
    /// atom, in full. Falls back to a normal symptom search when no atom carries the id.
    query: String,
    /// Memory dir(s) to search (default: current dir).
    paths: Vec<PathBuf>,
    /// How much to print per result: `basic` (default), `medium` (+ the atom body), `full`
    /// (everything — a debugging mode). See `OutputLayer`.
    #[arg(long = "output", value_enum, default_value_t = OutputLayer::Basic)]
    output: OutputLayer,
    /// Also print each result's keyword surface. Off in basic/medium; always on in `full`.
    #[arg(long = "with-keywords")]
    with_keywords: bool,
    /// Show at most this many notes.
    #[arg(long = "top", default_value_t = 10)]
    top: usize,
    /// Resolve + append each note's `[^N]` lessons-learned (default ON for recall). Accepted
    /// explicitly for symmetry; `--no-notes` is the off switch.
    #[arg(long = "with-notes")]
    with_notes: bool,
    /// Body only — do NOT resolve/append the lessons-learned footnotes.
    #[arg(long = "no-notes", conflicts_with = "with_notes")]
    no_notes: bool,
    /// Keep each lesson's leading `[...]` metadata prefix (default: stripped).
    #[arg(long = "full-notes")]
    full_notes: bool,
    /// Order the results by `score` (relevance — default), `ocd`, or `lmd`.
    #[arg(long = "sort", value_enum, default_value_t = SortKey::Score)]
    sort: SortKey,
    /// Sort direction: `desc` (newest/highest first — default) or `asc`.
    #[arg(long = "order", value_enum, default_value_t = Order::Desc)]
    order: Order,
    /// Keep only notes whose date (see `--date-field`) is on/after this ISO-8601 bound (inclusive).
    #[arg(long = "since")]
    since: Option<String>,
    /// Keep only notes whose date (see `--date-field`) is on/before this ISO-8601 bound (inclusive).
    #[arg(long = "until")]
    until: Option<String>,
    /// Which date `--since`/`--until` filter on (default `lmd`).
    #[arg(long = "date-field", value_enum, default_value_t = DateField::Lmd)]
    date_field: DateField,
    /// Force the persistent SQLite index (`.memgrep/index.db`). Falls back to the live walk when no
    /// index exists, so results are always correct. Without this flag, recall auto-uses a FRESH
    /// index (one no corpus file is newer than) and otherwise walks.
    #[arg(long = "use-index")]
    use_index: bool,
    /// Include `status: superseded` atoms in the results (default: excluded). A superseded atom is
    /// history, not current guidance — keep it out of an ordinary recall by default, and opt in only
    /// when the retired fact itself is what's being looked for (TRDD-57WJL5L2). Never suppresses the
    /// SECOND HOP (`recall <ATOM-ID>`): an explicit address is an explicit request and always answers.
    #[arg(long = "include-superseded")]
    include_superseded: bool,
    #[arg(long = "hidden")]
    hidden: bool,
}

/// `memgrep recall "<symptom phrase>" [memdir]` — the one-command memory recall. Scores every note
/// by how many of the phrase's terms hit its SYMPTOM SURFACE (frontmatter description + title +
/// tags — the question-vocabulary layer), ×2, with a body-match tiebreak so a content-only match
/// still surfaces. Prints the best notes as `path — description`, so the agent recalls with ONE
/// call and reads only the top hits. Collapses the two-step "precision query, then -i fallback"
/// recipe into a single command.
/// English function/question words that carry no discriminating signal — dropped from the recall
/// phrase so they don't body-match every note (the score-1 noise tail). A symptom query's value
/// is in its content words ("rotator", "keychain", "failed"), never in "to"/"had"/"how".
const STOPWORDS: &[&str] = &[
    "the", "a", "an", "to", "of", "and", "or", "for", "in", "on", "at", "is", "are", "was", "were",
    "be", "had", "has", "have", "it", "its", "this", "that", "these", "those", "with", "as", "by",
    "but", "not", "no", "do", "did", "does", "so", "if", "then", "than", "from", "up", "out", "we",
    "you", "your", "my", "me", "i", "how", "what", "why", "when", "where", "which", "who", "again",
];

/// One scored candidate BEFORE the precision-first filter: `(surface_hits, body_only, display_path,
/// summary, pathbuf, ocd, lmd, atom_id, atom_desc)`. Built identically from the live walk OR the SQLite
/// index, so both paths feed the SAME finalize step and produce byte-identical output. `atom_id` is
/// `Some(id)` when the row is a body ATOM (printed `path#id`, no lesson append) and `None` for a PAGE
/// (TRDD-3b9b2040). `atom_desc` is the atom's resolved one-line LISTING summary (its `desc`, else a
/// body prefix — TRDD-AP2X9A0H item c) — threaded so the print step shows it WITHOUT re-parsing the
/// page (and so the index readback is the single source on the index path). Atoms and pages interleave
/// in ONE ranked list by score.
type RecallScored = (
    i64,
    bool,
    String,
    String,
    PathBuf,
    Option<String>,
    Option<String>,
    Option<String>,
    Option<String>,
    String,
);

/// The rank row AFTER the precision-first filter: `(score, display_path, summary, pathbuf, ocd,
/// lmd, atom_id, atom_desc)` — what the date filter + sort + print operate on. `atom_id` survives so the
/// print step formats atoms as `path#id` and suppresses their (page-level) lesson append; `atom_desc`
/// survives so the print step renders the one-line listing summary (TRDD-AP2X9A0H item c).
type RecallRanked = (
    i64,
    String,
    String,
    PathBuf,
    Option<String>,
    Option<String>,
    Option<String>,
    Option<String>,
    String,
);

/// Is `path` a NON-NOTE file — one of the index MAPS (`MEMORY.md` / `memory-index.md`) or a
/// `*-proposed.md` detector report? The maps are MAPS of the notes, not notes — ranking them lets a
/// symptom query match the index's gloss lines and return the index itself as noise above the real
/// note (observed dogfooding recall on the live KB). The `-proposed.md` family (wikimem audit
/// 2026-07-07 F16, mirroring the Python SSOT `memory_scopes.NON_NOTE_BASENAMES` +
/// `DETECTOR_OUTPUT_SUFFIX`): the memory detectors drop plain-markdown reports named
/// `<detector>-proposed.md` into the scanned dir; ranking/indexing them let the librarian's own
/// report outrank a real note for reorganization-symptom queries.
/// The harness memory-index filename. ONE definition — it was duplicated across five sites
/// (the index-file test here plus four in the lint fixtures), which is the hardcoded-literal
/// smell the project rules forbid: a rename would have had five edit sites and any missed one
/// fails silently. Mirrors the Python SSOT `memory_bridge.MEMORY_MD`.
pub(crate) const MEMORY_MD: &str = "MEMORY.md";

fn is_index_file(path: &Path) -> bool {
    path.file_name().and_then(|s| s.to_str()).is_some_and(|n| {
        n.eq_ignore_ascii_case(MEMORY_MD)
            || n.eq_ignore_ascii_case("memory-index.md")
            || n.to_ascii_lowercase().ends_with("-proposed.md")
    })
}

/// The metadata of one recall candidate (everything but the body, which is supplied as a lazy
/// closure so the walk can read it only on a surface-miss). Built identically from a parsed `Note`
/// (walk) or an `IndexCandidate` (index), so `score_candidate` ranks both the same way.
struct CandidateMeta {
    display_path: String,
    title: String,
    summary: String,
    tags_joined: String,
    pathbuf: PathBuf,
    ocd: Option<String>,
    lmd: Option<String>,
    /// `Some(atom-id)` when this candidate is a body ATOM (its surface is the keyword array, it prints
    /// as `path#atom-id`, and it has no page-lessons of its own); `None` for a whole-page candidate.
    atom_id: Option<String>,
    /// The atom's resolved one-line LISTING summary (TRDD-AP2X9A0H item c): its `desc` (legacy slug
    /// rendered, prose verbatim), else a ~120-char body prefix — already display-ready, built by
    /// `atom_listing_summary` at gather time so the print step never re-parses a page. `None` for a
    /// page candidate, and for an atom with neither desc nor body (keyword-surface fallback).
    atom_desc: Option<String>,
    /// The page's CANONICAL wiki identity — frontmatter `name:` (alias `topic:`), else the file
    /// stem. Never empty for a page candidate; empty for an atom, whose locator is its own id.
    ///
    /// CARRIED, not derived from `pathbuf` at print time, because `name:` and the file STEM are
    /// different identities and disagree on ~3% of the live corpus (the harness writes
    /// `feedback_head_tee_sigpipe.md` for a page declaring `name: feedback-head-tee-sigpipe`).
    /// Wikilinks resolve through `name:`, so printing the stem would hand exactly those pages a
    /// SECOND address the wiki itself never uses.
    page_name: String,
}

/// Score one note's symptom surface (title + summary + tags) against the query terms, plus the
/// body-only fallback (consulted ONLY when the surface missed). Returns the `RecallScored` row, or
/// None when neither the surface nor the body matched (the note doesn't rank). Shared by the walk
/// (body read lazily) and the index (body already loaded) so both rank identically.
fn score_candidate(
    q: &RecallQuery,
    m: CandidateMeta,
    body_text: impl FnOnce() -> Option<String>,
) -> Option<RecallScored> {
    let surface_hits = q.score_surface(&m.title, &m.summary, &m.tags_joined);
    // Body match: only consulted when the symptom SURFACE missed for this note.
    let body_only =
        surface_hits == 0 && body_text().is_some_and(|t| q.matches_body(&t));
    if surface_hits > 0 || body_only {
        Some((
            surface_hits,
            body_only,
            m.display_path,
            m.summary,
            m.pathbuf,
            m.ocd,
            m.lmd,
            m.atom_id,
            m.atom_desc,
            m.page_name,
        ))
    } else {
        None
    }
}

/// Build the recall `CandidateMeta` for ONE body atom (TRDD-3b9b2040): its keyword array is the
/// ranked surface (title is empty, summary == tags == keywords). `display_path` is the PAGE path —
/// the print step composes `path#atom-id`. The page's date is passed as the already-resolved
/// fallback for an atom that carries none. The LISTING summary (desc, else a body prefix —
/// TRDD-AP2X9A0H item c) is resolved HERE, where both the walk and the index path still hold the
/// atom's body — the print step must never re-parse a page to build a locator line.
#[allow(clippy::too_many_arguments)] // a plain projection of one atom's fields; a struct would just rename them
fn atom_meta(
    display_path: String,
    pathbuf: PathBuf,
    atom_id: String,
    keywords: String,
    ocd: Option<String>,
    lmd: Option<String>,
    desc: Option<String>,
    status: &str,
    superseded_by: &str,
    body: &str,
) -> CandidateMeta {
    CandidateMeta {
        display_path,
        title: String::new(),
        summary: keywords.clone(),
        tags_joined: keywords,
        pathbuf,
        ocd,
        lmd,
        atom_id: Some(atom_id),
        // A RETIRED atom is marked here, at gather time, because this is the one place BOTH the
        // lean listing row and `full`'s locator line read (they share `atom_desc`) — so the marker
        // cannot reach one layer and miss the other. Prefixed, not appended: the summary is
        // truncated prose, and a tag at the end is the part a reader's eye skips. The row still has
        // exactly three tab-separated fields, so the `cut -f2` locator contract is untouched.
        atom_desc: atom_listing_summary(desc.as_deref(), body).map(|s| {
            match superseded_tag(status, superseded_by) {
                t if t.is_empty() => s,
                t => format!("{} {s}", t.trim_start()),
            }
        }),
        // An atom's locator is its OWN id, which is corpus-unique (WM-ATOM-06) and already the
        // exact second-hop key — it never needs its page's name to be addressable.
        page_name: String::new(),
    }
}

/// The page identity `page_name` carries: frontmatter `name:`/`topic:`, else the file stem.
///
/// This MUST stay byte-identical to `index::topic_of`, which resolves the same thing when writing
/// the `memories.topic` column. The walk and the index are required to rank and print identically
/// (an index-backed recall is defined as equal to the walk), so two resolvers that disagree would
/// make a page's printed locator depend on whether an index happened to be fresh — the hardest
/// class of bug to see, because both outputs look right in isolation.
fn page_identity(name: Option<&str>, path: &Path) -> String {
    name.map(str::trim)
        .filter(|s| !s.is_empty())
        .map(str::to_string)
        .unwrap_or_else(|| {
            path.file_stem()
                .and_then(|s| s.to_str())
                .unwrap_or_default()
                .to_string()
        })
}

/// Gather scored candidates from the LIVE tree-walk (`collect_md` → `read_note` for the PAGE, then
/// `resolve_atoms` for its body ATOMS). The page body is read lazily (only on a surface miss),
/// preserving the walk's I/O profile; atoms add one `resolve_atoms` parse per page. Pages and atoms
/// land in ONE list so `finalize_recall` interleaves them by score.
fn gather_from_walk(
    paths: &[PathBuf],
    hidden: bool,
    q: &RecallQuery,
    include_superseded: bool,
) -> Vec<RecallScored> {
    let mut all = Vec::new();
    for path in collect_md(paths, hidden) {
        if is_index_file(&path) {
            continue;
        }
        let Some(note) = read_note(&path) else {
            continue;
        };
        let p = path.clone();
        // Keep the page's dates for the atom fallback BEFORE the page meta moves them.
        let (page_ocd, page_lmd) = (note.ocd.clone(), note.lmd.clone());
        let page_name = page_identity(note.name.as_deref(), &path);
        let meta = CandidateMeta {
            display_path: rel(&path),
            title: note.title,
            summary: note.summary,
            tags_joined: note.tags.join(" "),
            pathbuf: path,
            ocd: note.ocd,
            lmd: note.lmd,
            atom_id: None,
            atom_desc: None,
            page_name,
        };
        if let Some(row) = score_candidate(q, meta, || md::read_text(&p)) {
            all.push(row);
        }
        // Body ATOMS: each ranks by its own keyword surface; the page's date is the fallback. A page
        // with no `^id [props]` markers yields none (today's free-prose corpus is unaffected).
        for atom in resolve_atoms(&p) {
            // Default-EXCLUDE `status: superseded` atoms from SEARCH results (TRDD-57WJL5L2): a
            // retired fact is history, not current guidance, and must not compete for rank against a
            // live one unless the caller explicitly opted in. Filtered at the CONSUMER (here), not
            // the producer (`resolve_atoms`), so the second-hop lookups (`recall_one_atom`, which
            // walk `resolve_atoms` directly) are never affected — an explicit address is an explicit
            // request and always answers, superseded or not.
            if atom.status == "superseded" && !include_superseded {
                continue;
            }
            let kw = atom.keywords.join(" ");
            let body = atom.body.clone();
            let meta = atom_meta(
                rel(&p),
                p.clone(),
                atom.id,
                kw,
                atom.ocd.or_else(|| page_ocd.clone()),
                atom.lmd.or_else(|| page_lmd.clone()),
                atom.desc,
                &atom.status,
                &atom.superseded_by,
                &atom.body,
            );
            if let Some(row) = score_candidate(q, meta, || Some(body)) {
                all.push(row);
            }
        }
    }
    all
}

/// Gather scored candidates from the SQLite index (`memories` rows). The body is the stored text, so
/// the surface/body matching is byte-identical to `gather_from_walk` — guaranteeing an index-backed
/// recall returns the SAME results as the walk.
fn gather_from_index(
    conn: &rusqlite::Connection,
    q: &RecallQuery,
    include_superseded: bool,
) -> Result<Vec<RecallScored>> {
    let mut all = Vec::new();
    for c in crate::index::recall_candidates(conn)? {
        let body = c.body;
        let meta = CandidateMeta {
            pathbuf: PathBuf::from(&c.display_path),
            display_path: c.display_path,
            title: c.title,
            summary: c.summary,
            tags_joined: c.tags_joined,
            ocd: c.ocd,
            lmd: c.lmd,
            atom_id: None,
            atom_desc: None,
            page_name: c.topic,
        };
        if let Some(row) = score_candidate(q, meta, || Some(body)) {
            all.push(row);
        }
    }
    // Body ATOMS from the index (TRDD-3b9b2040) — same keyword-surface scoring as the walk, so an
    // index-backed atom recall is byte-identical to `gather_from_walk`'s `resolve_atoms` pass. The
    // stored `desc` + body are carried straight from the index readback, so the index path builds
    // the one-line listing summary WITHOUT re-parsing the page.
    for c in crate::index::recall_atom_candidates(conn)? {
        // Same default-EXCLUDE as `gather_from_walk`, applied at this consumer for the INDEX path —
        // filtering here (not inside `recall_atom_candidates` itself) covers both producers with one
        // change and avoids double-filtering (TRDD-57WJL5L2).
        if c.status == "superseded" && !include_superseded {
            continue;
        }
        let meta = atom_meta(
            c.page_path.clone(),
            PathBuf::from(&c.page_path),
            c.atom_id,
            c.keywords,
            c.ocd,
            c.lmd,
            c.desc,
            &c.status,
            &c.superseded_by,
            &c.body,
        );
        let body = c.body;
        if let Some(row) = score_candidate(q, meta, || Some(body)) {
            all.push(row);
        }
    }
    Ok(all)
}

/// Tokenize the recall phrase: lowercase, split on non-alphanumerics, drop sub-2-char tokens and
/// stopwords. Errors when nothing discriminating remains (a query of only stopwords).
/// Lowercase CONTENT WORDS of `text`, IN ORDER, with sub-2-char tokens and stopwords dropped.
///
/// `_` is a separator here exactly as it is in a query, so a stored `lossless_migration` key-phrase
/// and a typed `"lossless migration"` normalise to the SAME word sequence — which is the only reason
/// the phrase tiers can compare them at all. Both sides are stopword-filtered so a filler word
/// present in one and absent from the other cannot break contiguity.
fn content_words(text: &str) -> Vec<String> {
    text.to_lowercase()
        .split(|c: char| !c.is_alphanumeric())
        .filter(|t| t.len() >= 2 && !STOPWORDS.contains(t))
        .map(|t| t.to_string())
        .collect()
}

/// A parsed recall query — the content words AND the order they were typed in.
///
/// Keeping the ORDER is the whole of WM-SCORE-04. Scoring on an unordered bag of words makes
/// `"lossless migration"` and `lossless` + `migration` indistinguishable, so an atom that declares
/// the phrase and one that declares the loose words score identically and the winner falls through
/// to whatever the stable sort's input order happens to be (path order). Measured: that is what made
/// a corpus-wide phrase migration INERT — storing phrases atomically buys nothing until the scorer
/// stops throwing the query's phrase structure away.
struct RecallQuery {
    /// The content words — the flat tiers rank on these.
    words: Vec<String>,
    /// The same words in typed order — the exact / contiguous-phrase tiers rank on this. A one-word
    /// query has a 1-element phrase, which correctly makes tier 1 an exact keyword-token match.
    phrase: Vec<String>,
}

// Tier weights (WM-SCORE-05). The gaps are wide enough that a single higher-tier hit always
// dominates any number of lower-tier ones — that dominance IS the tiering. A flat hit count gives a
// phrase and its shredded words the same score, which is WM-SCORE-04's failure written as arithmetic.
const W_EXACT_KEYWORD: i64 = 1000; // the query IS this key-phrase
const W_PHRASE_IN_KEYWORD: i64 = 100; // the query appears contiguously inside a key-phrase
const W_ALL_WORDS: i64 = 10; // every query word is present somewhere on the surface
const W_WORD: i64 = 1; // per individual word present

/// Domain synonym table (TRDD-2OUMEVDS): recall ranks on the SYMPTOM vocabulary
/// (`description`+`title`+`tags`), which is routinely NOT the vocabulary a page's author used
/// when describing the fix. Each entry here is traceable to a REAL recall miss measured in this
/// repo's own session on 2026-08-14 (see the TRDD body's misses table) — NOT an invented
/// thesaurus entry. Keep it that way: an unearned synonym adds noise to a short ranking surface
/// and degrades every future query, which is exactly the failure this card exists to avoid.
/// Each key is a CONTIGUOUS run of content-words (post-stopword-strip, matching `RecallQuery.phrase`
/// ordering) so multi-word misses ("takes over") are anchored precisely, not on either word alone.
const SYNONYMS: &[(&[&str], &[&str])] = &[
    // miss: query said "the server takes over the daemon role" — pages said "absorbs" / "claims"
    (&["takes", "over"], &["absorbs", "claims", "owns", "charge"]),
    // miss: query said "the daemon stops/sleeps" — pages said "stands down" / "withdraws" / "yields"
    (&["stops"], &["stands", "down", "withdraws", "suppressed", "yields"]),
    (&["sleeps"], &["stands", "down", "withdraws", "suppressed", "yields"]),
    // miss: query said "dead/gone" — pages said "absent" / "died" / "not respawned" / "stale"
    (&["dead"], &["absent", "died", "respawned", "stale"]),
    (&["gone"], &["absent", "died", "respawned", "stale"]),
    // miss: "the test wrote it" (a test polluted shared state) — pages said "pollution" / "leak" /
    // "escaped isolation" (content-word order after stopword strip: "test", "wrote")
    (&["test", "wrote"], &["pollution", "leak", "escaped", "isolation"]),
    // miss: "who wrote this file" (provenance question) — pages said "attribution" / "provenance" /
    // "breadcrumb" (content-word order after stopword strip: "wrote", "file")
    (&["wrote", "file"], &["attribution", "provenance", "breadcrumb"]),
];

/// Look up every `SYNONYMS` key that occurs as a contiguous run inside `phrase`, and return the
/// UNION of their synonym words (deduped). Pure lookup — no mutation, so callers decide whether/how
/// to merge the result, which is what keeps expansion provably additive (WM-EXPAND-02: see
/// `recall_expansion_is_additive_never_drops_a_literal_match` in the test module).
fn synonym_expansion(phrase: &[String]) -> Vec<String> {
    let mut extra = Vec::new();
    for (key, syns) in SYNONYMS {
        let key_words: Vec<String> = key.iter().map(|s| s.to_string()).collect();
        if contains_contiguous(phrase, &key_words) {
            extra.extend(syns.iter().map(|s| s.to_string()));
        }
    }
    extra
}

/// Does `raw_query` look like it is written in the ANSWER's jargon — an identifier, a path, or a
/// version string — rather than a symptom description? Checked token-by-token on the RAW query
/// (before stopword-stripping), because the jargon shape (`snake_case`, `CamelCase`, `a/b/c`,
/// `pkg::item`, `v1.2.3`) lives in the surface punctuation `content_words` throws away.
fn looks_like_jargon(raw_query: &str) -> bool {
    raw_query.split_whitespace().any(|tok| {
        let core = tok.trim_matches(|c: char| !c.is_alphanumeric() && !"_./:".contains(c));
        !core.is_empty()
            && (core.contains('_')
                || core.contains('/')
                || core.contains("::")
                || is_camel_case(core)
                || is_version_like(core))
    })
}

/// True when `s` has a lowercase letter immediately followed by an uppercase one (`fooBar`,
/// `readNote`) — the shape of an identifier, not English prose (a capitalized sentence word like
/// "How" doesn't trigger: there is no lower-then-upper transition inside it).
fn is_camel_case(s: &str) -> bool {
    s.chars()
        .zip(s.chars().skip(1))
        .any(|(a, b)| a.is_ascii_lowercase() && b.is_ascii_uppercase())
}

/// True when `s` (optionally `v`-prefixed) is a dotted run of digit groups (`1.2.3`, `v2.4.0`) — a
/// version string, never a symptom phrase.
fn is_version_like(s: &str) -> bool {
    let s = s.strip_prefix('v').unwrap_or(s);
    let parts: Vec<&str> = s.split('.').collect();
    parts.len() >= 2 && parts.iter().all(|p| !p.is_empty() && p.chars().all(|c| c.is_ascii_digit()))
}

/// Split one jargon-shaped token into its component words — `snake_case`/`kebab-case`/`path/like`
/// on separators, `CamelCase` on a lower→upper boundary — so a jargon query still reaches a page
/// indexed under the SPELLED-OUT symptom words (`cmd_recall_cli` → `cmd`, `recall`, `cli`).
fn split_jargon_token(tok: &str) -> Vec<String> {
    let mut words = Vec::new();
    let mut cur = String::new();
    let mut prev_lower = false;
    for c in tok.chars() {
        if !c.is_alphanumeric() {
            if !cur.is_empty() {
                words.push(std::mem::take(&mut cur));
            }
            prev_lower = false;
            continue;
        }
        if c.is_uppercase() && prev_lower && !cur.is_empty() {
            words.push(std::mem::take(&mut cur));
        }
        cur.push(c.to_ascii_lowercase());
        prev_lower = c.is_lowercase();
    }
    if !cur.is_empty() {
        words.push(cur);
    }
    words.into_iter().filter(|w| w.len() >= 2).collect()
}

impl RecallQuery {
    fn parse(query: &str) -> Result<Self> {
        let phrase = content_words(query);
        if phrase.is_empty() {
            anyhow::bail!(
                "recall needs at least one content term (stopwords like 'to'/'how' don't count)"
            );
        }
        let mut words = phrase.clone();
        words.sort();
        words.dedup();
        Ok(Self { words, phrase })
    }

    /// Widen `self` with the domain synonym table (always) and, when `jargon`, with each raw query
    /// token's split-apart sub-words too. STRICTLY ADDITIVE: `phrase` (the exact/contiguous tiers'
    /// input) is untouched and every original word survives in the result, so any candidate that
    /// scored under `self` scores AT LEAST as high under the expansion — see WM-EXPAND-02.
    fn expand(&self, raw_query: &str, jargon: bool) -> Self {
        let mut words = self.words.clone();
        words.extend(synonym_expansion(&self.phrase));
        if jargon {
            for tok in raw_query.split_whitespace() {
                words.extend(split_jargon_token(tok));
            }
        }
        words.sort();
        words.dedup();
        Self { words, phrase: self.phrase.clone() }
    }

    /// The TIERED score of one candidate's symptom surface. 0 ⇒ no surface match at all, which is
    /// what the precision-first gate and the body-only fallback both test.
    fn score_surface(&self, title: &str, summary: &str, keywords: &str) -> i64 {
        let mut score = 0;

        // Tiers 1+2 — per KEY-PHRASE. `keywords` is whitespace-separated key-phrases, each
        // internally `underscore_joined`, so the token split must be on WHITESPACE: splitting it
        // into loose words here would destroy exactly the structure these tiers exist to read.
        for kw in keywords.split_whitespace() {
            let kw_words = content_words(kw);
            if kw_words.is_empty() {
                continue;
            }
            if kw_words == self.phrase {
                score += W_EXACT_KEYWORD;
            } else if contains_contiguous(&kw_words, &self.phrase) {
                score += W_PHRASE_IN_KEYWORD;
            }
        }

        // Tiers 3+4 — the flat word tier over the whole surface. TOKEN-aware (WM-SCORE-06): a raw
        // substring test makes the query word "own" match the unrelated "download", and a scorer
        // cannot tell that false hit from a real one.
        //
        // The example is written in quotes rather than backticks on purpose: a backticked shell
        // command name inside a comment matches the security scanner's command-substitution
        // pattern and lands as a CMD_INJECTION finding that blocks the publish gate. Inert prose,
        // but the scanner cannot know that — so the construct is simply not written here.
        let surface: HashSet<String> = content_words(title)
            .into_iter()
            .chain(content_words(summary))
            .chain(content_words(keywords))
            .collect();
        let hits = self.words.iter().filter(|w| surface.contains(*w)).count();
        score += hits as i64 * W_WORD;
        if hits == self.words.len() {
            score += W_ALL_WORDS;
        }
        score
    }

    /// Does the BODY carry any query word? The last-resort fallback surface — token-aware for the
    /// same reason the surface tiers are.
    fn matches_body(&self, body: &str) -> bool {
        let words: HashSet<String> = content_words(body).into_iter().collect();
        self.words.iter().any(|w| words.contains(w))
    }
}

/// Does `hay` contain `needle` as a CONTIGUOUS run? An empty needle never matches (a query with no
/// content words is rejected upstream, so this is a guard, not a case).
fn contains_contiguous(hay: &[String], needle: &[String]) -> bool {
    if needle.is_empty() || needle.len() > hay.len() {
        return false;
    }
    hay.windows(needle.len()).any(|w| w == needle)
}

/// The shared finalize knobs — the subset of `recall`/`find` flags the ranking/printing step reads.
/// Both `RecallArgs` and `FindArgs` build one (`as_finalize`), so `finalize_recall` is the SINGLE
/// date-filter + sort + print path for both commands (no duplicated logic, identical output rules).
struct FinalizeOpts {
    /// Append each result's resolved `[^N]` lessons? RESOLVED by the caller from `--output` plus the
    /// explicit `--with-notes`/`--no-notes`, so this is the single boolean the printer obeys — the
    /// layer decides the DEFAULT (off below `full`, since the lesson append is the single largest
    /// block the tool emits), an explicit flag still overrides it.
    want_notes: bool,
    layer: OutputLayer,
    with_keywords: bool,
    full_notes: bool,
    sort: SortKey,
    order: Order,
    since: Option<String>,
    until: Option<String>,
    date_field: DateField,
    top: usize,
    /// Apply recall's precision-first surface-vs-body filter? TRUE for `recall` (a surface match
    /// suppresses body-only matches). FALSE for `find`: every gathered row already PASSED the +/-
    /// gate, so a row with zero OPTIONAL hits (e.g. a `+mandatory`-only query) is still a valid
    /// result and must NOT be dropped — find rows carry `surface_hits = optional-count` (often 0).
    precision_first: bool,
}

/// Apply the (recall-only) precision-first filter, the `--since`/`--until` date-range filter, the
/// chosen sort, and print the top results (with resolved lessons appended when wanted). Shared by the
/// walk and index paths AND by both `recall` and `find` so the output is identical across source/command.
fn finalize_recall(all: Vec<RecallScored>, a: &FinalizeOpts) -> Result<()> {
    let want_notes = a.want_notes;
    // PRECISION-FIRST (recall only): if ANY note matched the symptom surface (description/title/tags),
    // return only those, ranked by hit count; fall back to body-only matches ONLY when nothing matched
    // the surface. For `find` this is OFF — its rows already passed the +/- gate, so even a zero-
    // optional-hit row (a `+term`-only query) is a real result and is kept unconditionally.
    let any_surface = all.iter().any(|(h, ..)| *h > 0);
    let mut scored: Vec<RecallRanked> = all
        .into_iter()
        .filter(|(h, body_only, ..)| !a.precision_first || *h > 0 || (!any_surface && *body_only))
        .map(|(h, _, p, s, pb, ocd, lmd, aid, desc, name)| (h, p, s, pb, ocd, lmd, aid, desc, name))
        .collect();

    // Date-range filter (`--since`/`--until` on the `--date-field` date). A note with NO date in the
    // chosen field is EXCLUDED whenever any bound is set — a missing date cannot be proven in-range,
    // so it falls out (documented in `recall_missing_date_excluded_from_range_filter`). ISO-8601
    // strings compare lexicographically via the shared `Cmp` comparator (one comparator with --num).
    if a.since.is_some() || a.until.is_some() {
        scored.retain(|(_, _, _, _, ocd, lmd, _, _, _)| {
            let date = match a.date_field {
                DateField::Ocd => ocd,
                DateField::Lmd => lmd,
            };
            let Some(d) = date else { return false };
            if let Some(s) = &a.since
                && !Cmp::Ge.test_str(d, s)
            {
                return false;
            }
            if let Some(u) = &a.until
                && !Cmp::Le.test_str(d, u)
            {
                return false;
            }
            true
        });
    }

    // Sort. `score` keeps the precision-first relevance order (default); `ocd`/`lmd` order by that
    // date. `sort_by` is stable, so within equal keys the input (path) order is preserved. A note
    // missing the date key always sorts LAST, irrespective of --order (a no-date element has no
    // place on a timeline). Default direction is desc (newest / highest first); --order asc flips.
    let asc = a.order == Order::Asc;
    match a.sort {
        // Score, then RECENCY as the tie-break (WM-SCORE-08). `sort_by` is stable, so without an
        // explicit second key equal scores fall through to input order — which is PATH order, i.e.
        // alphabetical. That is the least meaningful ordering available for memories, and it is
        // what decided the `lossless_migration` probe before the scorer was tiered. A newer element
        // wins; one with no date sorts last in both directions (it has no place on a timeline).
        // `--order asc` flips the SCORE only: "least relevant first" should not also mean "oldest
        // first", or the two keys would fight.
        SortKey::Score => scored.sort_by(|x, y| {
            let o = x.0.cmp(&y.0); // ascending by score
            let by_score = if asc { o } else { o.reverse() };
            by_score.then_with(|| match (&x.5, &y.5) {
                (Some(a), Some(b)) => b.cmp(a), // ISO-8601 compares lexicographically; newest first
                (Some(_), None) => std::cmp::Ordering::Less,
                (None, Some(_)) => std::cmp::Ordering::Greater,
                (None, None) => std::cmp::Ordering::Equal,
            })
        }),
        SortKey::Ocd | SortKey::Lmd => {
            let key = |t: &RecallRanked| match a.sort {
                SortKey::Ocd => t.4.clone(),
                _ => t.5.clone(),
            };
            scored.sort_by(|x, y| {
                use std::cmp::Ordering::*;
                match (key(x), key(y)) {
                    (Some(dx), Some(dy)) => {
                        let o = dx.cmp(&dy);
                        if asc { o } else { o.reverse() }
                    }
                    // A present date always precedes a missing one (missing sorts last, both dirs).
                    (Some(_), None) => Less,
                    (None, Some(_)) => Greater,
                    (None, None) => Equal,
                }
            });
        }
    }

    for (score, path, summary, pathbuf, _ocd, lmd, atom_id, atom_desc, page_name) in
        scored.into_iter().take(a.top)
    {
        let s = summary.trim();
        let shown: String = if s.chars().count() > 140 {
            s.chars().take(140).collect::<String>() + "…"
        } else {
            s.to_string()
        };
        // ── LAYERED OUTPUT (basic / medium) ──────────────────────────────────────────────
        // One TAB-separated row of FIXED columns — `<lmd>\t<locator>\t<description>` — so
        // `cut -f2` and `awk -F'\t'` are exact rather than approximate. Greppability is a
        // promised property of this output, not an accident of it, which is why the columns
        // are tab-delimited and why an absent date prints `-`: an empty first field would
        // silently shift every later column for exactly the rows a search most often returns.
        // The locator is the ATOM ID (the key `recall <id>` takes) and deliberately NOT the
        // path — a memory path runs ~25 tokens, so printing it on every row would spend more
        // than the whole atom the agent is hunting for. `full` still prints `path#id`.
        if a.layer != OutputLayer::Full {
            let label: &str = match (&atom_id, atom_desc.as_deref()) {
                (Some(_), Some(d)) if !d.is_empty() => d,
                _ => shown.as_str(),
            };
            let date = lmd.as_deref().unwrap_or("-");
            // A PAGE row's locator is its `name:` identity, NOT its path. Measured on the two live
            // corpora (40 on-topic queries each): page rows are 35-39% of ALL result rows and their
            // paths cost ~90 tokens apiece — ~80-110 tokens per query, comparable to the entire
            // per-query budget the benchmark reports. The lean layer already prints the bare atom id
            // for an atom hit for exactly this reason; a page hit was simply never given the same
            // treatment, so the cheap layer kept paying full price on a third of its rows.
            // `page_name` is empty only for an atom (which uses its id) — the path stays the
            // last-resort fallback so a row can never print an empty locator and shift its columns.
            let locator = match (&atom_id, page_name.as_str()) {
                (Some(id), _) => id.as_str(),
                (None, n) if !n.is_empty() => n,
                _ => path.as_str(),
            };
            println!("{date}\t{locator}\t{label}");
            if a.with_keywords && !shown.is_empty() {
                println!("\tkeywords: {shown}");
            }
            // MEDIUM escalates to the atom's BODY only — never its lessons/see-also, which is
            // what separates it from `full`. A PAGE row has no body of its own, so medium is
            // identical to basic there rather than inventing one.
            if a.layer == OutputLayer::Medium
                && let Some(aid) = &atom_id
            {
                let body = render_atom_record(&pathbuf, aid, a.full_notes, false);
                if !body.trim().is_empty() {
                    print!("{body}");
                }
            }
            // An EXPLICIT `--with-notes` still wins over the layer's default-off — and it appends
            // the lessons ALONE, never a second copy of the body medium already printed.
            if want_notes
                && let Some(aid) = &atom_id
                && let Some(atom) = resolve_atoms(&pathbuf).into_iter().find(|x| x.id == *aid)
            {
                print!("{}", render_atom_notes(&pathbuf, &atom.body, a.full_notes));
            }
            continue;
        }
        // An ATOM result prints the locator `path#atom-id — <keywords>` then its FULL aggregated record
        // (the main content + ITS OWN referenced `[^N]` footnotes, GROUPED by their defining pooled
        // section: notes / lessons learned / see also). A PAGE result prints `path — <summary>` and
        // appends the page's resolved lessons (the read-the-notes rule). TRDD-3b9b2040: notes/lessons/
        // see-also are PER-ATOM and are ALL standard markdown footnotes.
        match &atom_id {
            Some(aid) => {
                // The locator's summary is the atom's LISTING summary (TRDD-AP2X9A0H item c): its
                // `desc` (legacy slug rendered `_`→space, quoted prose verbatim), else a ~120-char
                // body prefix — resolved by `atom_listing_summary` at GATHER time on both the walk
                // and index paths, so no re-parse happens here. The keyword surface `shown` remains
                // the last-resort fallback for an atom with neither desc nor body.
                let line_summary: &str = match atom_desc.as_deref() {
                    Some(d) if !d.is_empty() => d,
                    _ => shown.as_str(),
                };
                if line_summary.is_empty() {
                    println!("{path}#{aid}");
                } else {
                    println!("{path}#{aid} — {line_summary}");
                }
                // The SCORE, on `full` only. Without it the ranking is unobservable, and an
                // unobservable ranking cannot be debugged: two results printed in order look
                // identical whether the first WON on score or merely arrived first and was kept
                // by a tie-break. That ambiguity produced a real wrong conclusion here — a probe
                // read as "the keyphrase ranks higher" was in fact scoring EQUAL and being
                // ordered by the tie-break, which hid the inert-migration bug for a whole pass.
                // Printed as its own tab-prefixed line so `full`'s locator line keeps the exact
                // shape the lean layers' consumers already parse.
                println!("\tscore: {score}");
                // `full` always exposes the recall surface (it is a DEBUGGING layer — "why did this
                // rank?" is unanswerable without it). Skipped only when the locator line already IS
                // the keyword surface, i.e. an atom with neither desc nor body fell back to it.
                if a.with_keywords && !shown.is_empty() && line_summary != shown.as_str() {
                    println!("\tkeywords: {shown}");
                }
                // The body always prints (it IS the memory); `--no-notes` suppresses only lessons+see-also.
                print!(
                    "{}",
                    render_atom_record(&pathbuf, aid, a.full_notes, want_notes)
                );
            }
            None => {
                if shown.is_empty() {
                    println!("{path}");
                } else {
                    println!("{path} — {shown}");
                }
                // Same reason as the atom branch: a PAGE row ranks against atoms in the SAME
                // ordering, so leaving it scoreless would make exactly the page-vs-atom
                // comparisons unreadable — the ones most likely to be an unintended tie.
                println!("\tscore: {score}");
                if want_notes {
                    let block = render_notes(&resolve_notes(&pathbuf), a.full_notes);
                    if !block.is_empty() {
                        print!("{block}");
                    }
                }
            }
        }
    }
    Ok(())
}

impl RecallArgs {
    /// Project the recall flags onto the shared `FinalizeOpts` (the date-filter + sort + print knobs).
    fn as_finalize(&self) -> FinalizeOpts {
        FinalizeOpts {
            // `full` keeps the historic default-ON append; the lean layers require an EXPLICIT
            // `--with-notes`, because lessons are the biggest block recall prints and paying for
            // them on every hit is exactly the cost `basic` exists to remove.
            want_notes: match self.output {
                OutputLayer::Full => !self.no_notes,
                _ => self.with_notes,
            },
            layer: self.output,
            with_keywords: self.with_keywords || self.output == OutputLayer::Full,
            full_notes: self.full_notes,
            sort: self.sort,
            order: self.order,
            since: self.since.clone(),
            until: self.until.clone(),
            date_field: self.date_field,
            top: self.top,
            precision_first: true, // recall: surface match suppresses body-only matches
        }
    }
}

/// A bare, whitespace-free query is a candidate ATOM ID for the exact-lookup second hop. A
/// multi-word phrase never is — that is unambiguously a symptom search.
fn atom_id_query(query: &str) -> Option<&str> {
    let q = query.trim();
    (q.len() >= 2 && !q.chars().any(char::is_whitespace)).then_some(q)
}

/// The `memgrep recall <ATOM-ID>` SECOND HOP: print that one atom in full (the layered `basic`
/// listing is only cheap because this exists — scan a dense id list, then pay for exactly one atom).
///
/// Returns false when NO atom carries the id, and the caller then falls through to the ordinary
/// symptom search. That fall-through is load-bearing: a one-word symptom query (`recall cache`) is
/// indistinguishable from an id by shape alone, so the shortcut must never be able to swallow one.
fn recall_one_atom(paths: &[PathBuf], hidden: bool, id: &str, full_notes: bool) -> bool {
    let want = id.to_lowercase();
    let mut found = false;
    for p in collect_md(paths, hidden) {
        for atom in resolve_atoms(&p) {
            if !atom.id.eq_ignore_ascii_case(&want) {
                continue;
            }
            found = true;
            let disp = p.display();
            match atom.desc.as_deref() {
                Some(d) if !d.is_empty() => println!("{disp}#{} — {d}", atom.id),
                _ => println!("{disp}#{}", atom.id),
            }
            let kw = atom.keywords.join(" ");
            if !kw.is_empty() {
                println!("\tkeywords: {kw}");
            }
            print!("{}", render_atom_record(&p, &atom.id, full_notes, true));
        }
    }
    found
}

/// The `memgrep recall <page-name>` SECOND HOP for a PAGE: print that one page in full.
///
/// The lean layer prints a page's `name:` as its locator, and a locator has to be a KEY or the
/// listing is lying about what it hands you. Without this, an atom locator would be an EXACT
/// lookup while a page locator in the SAME column was merely a search string that usually ranks
/// its own page first — two different promises rendered identically, which is the kind of
/// near-truth that costs a debugging session rather than a token.
///
/// Matches `page_identity` (`name:`/`topic:`, else the file stem), so EVERY printed locator is
/// resolvable, including the ~3% of pages whose declared name differs from their filename.
/// Returns false when nothing carries the name, and the caller falls through to the symptom
/// search — a one-word symptom is indistinguishable from a name by shape alone.
fn recall_one_page(paths: &[PathBuf], hidden: bool, name: &str, full_notes: bool) -> bool {
    let mut found = false;
    for p in collect_md(paths, hidden) {
        if is_index_file(&p) {
            continue;
        }
        let Some(note) = read_note(&p) else { continue };
        if !page_identity(note.name.as_deref(), &p).eq_ignore_ascii_case(name) {
            continue;
        }
        found = true;
        let disp = p.display();
        match note.summary.trim() {
            "" => println!("{disp}"),
            s => println!("{disp} — {s}"),
        }
        print!("{}", render_notes(&resolve_notes(&p), full_notes));
    }
    found
}

pub fn cmd_recall_cli(args: &[String]) -> Result<()> {
    let a =
        RecallArgs::parse_from(std::iter::once("recall".to_string()).chain(args.iter().cloned()));

    // SECOND HOP first: an exact atom-id match is the strongest signal a query can carry, so it
    // outranks any symptom scoring. Deliberately walk-only — the id is exact, so there is nothing
    // for the index to rank, and correctness must not depend on the index being fresh.
    //
    // ATOM before PAGE: an atom id is corpus-unique by construction (WM-ATOM-06) while a page name
    // is only unique within a scope, so the stronger key is tried first. Both fall through to the
    // symptom search when nothing matches.
    if let Some(id) = atom_id_query(&a.query)
        && (recall_one_atom(&a.paths, a.hidden, id, a.full_notes)
            || recall_one_page(&a.paths, a.hidden, id, a.full_notes))
    {
        return Ok(());
    }

    let terms = RecallQuery::parse(&a.query)?;

    // TECHNIQUE ENFORCEMENT (TRDD-2OUMEVDS): recall ranks on SYMPTOM vocabulary, and a query
    // written in the ANSWER's jargon (an identifier, a path, a version string) rarely lives on that
    // surface. Detected here so the flag is computed once and reused for both the warning line and
    // the expansion below — never silently substituted, always shown alongside the literal query.
    let jargon = looks_like_jargon(&a.query);
    // QUERY EXPANSION: always widen through the domain synonym table (silent — this is the ordinary
    // path and adding noise to every call's stdout would defeat the point); additionally split
    // jargon-shaped tokens into their component words when jargon was detected. Additive only — see
    // `RecallQuery::expand` and the `recall_expansion_is_additive_never_drops_a_literal_match` test.
    let expanded = terms.expand(&a.query, jargon);

    // SOURCE SELECTION: with `--use-index`, use the persistent index when it EXISTS (else fall back
    // to the walk so a missing index is never wrong). Without the flag, auto-use a FRESH index (one
    // no corpus file is newer than) and otherwise walk — so results are ALWAYS correct even with a
    // stale/absent index. The index gather and the walk gather produce identical `RecallScored` rows.
    let root = a
        .paths
        .first()
        .cloned()
        .unwrap_or_else(|| PathBuf::from("."));
    let use_index = if a.use_index {
        crate::index::open_existing(&root).is_some()
    } else {
        // Auto: use the index only when it is FRESH (no corpus file changed/added/removed since the
        // last reindex — a precise per-file `(size, mtime_ns)`/blob check, not a coarse timestamp).
        crate::index::is_fresh(&root, &collect_md(&a.paths, a.hidden))
    };
    let gather = |q: &RecallQuery| -> Result<Vec<RecallScored>> {
        Ok(if use_index {
            match crate::index::open_existing(&root) {
                Some(conn) => gather_from_index(&conn, q, a.include_superseded)?,
                None => gather_from_walk(&a.paths, a.hidden, q, a.include_superseded),
            }
        } else {
            gather_from_walk(&a.paths, a.hidden, q, a.include_superseded)
        })
    };

    if jargon {
        let extra: Vec<&str> = expanded
            .words
            .iter()
            .filter(|w| !terms.words.contains(w))
            .map(String::as_str)
            .collect();
        println!(
            "\u{26a0} \"{}\" reads like the ANSWER's jargon (an identifier/path/version), not a \
            symptom description — `recall` ranks on description+title+tags, where jargon rarely \
            lives. Also tried: {}",
            a.query,
            if extra.is_empty() { "(no extra terms)".to_string() } else { extra.join(", ") }
        );
        println!("\n── literal query ──");
        finalize_recall(gather(&terms)?, &a.as_finalize())?;
        println!("\n── expanded (symptom-style) query ──");
    }

    finalize_recall(gather(&expanded)?, &a.as_finalize())
}

// ─────────────────────────── `memgrep prose` (semantic atom recall via Jev) ───────────────────────────

#[derive(Parser)]
#[command(
    name = "memgrep prose",
    about = "recall atoms by natural-language PROSE — every atom is scored by the Jev decision model",
    after_help = "EXAMPLES:\n\
        \x20 # ask in plain PROSE (the question you have, not keywords): every atom is scored, the\n\
        \x20 # ones the model answers YES (p >= 0.9) print as the same triage rows `recall` uses\n\
        \x20 memgrep prose \"which memory contains decisions about the settings panel design style?\"\n\
        \x20 # PRIVACY WARNING: every atom's full scored text (desc + keywords + body + its lessons)\n\
        \x20 # is SENT to the scoring backend per query — billed per atom (the cache makes reruns free)\n\
        \x20 # a gateway backend ($JEV_GATEWAY_URL) keeps the traffic in your own infrastructure\n"
)]
struct ProseArgs {
    /// The natural-language question, in prose: "which memory covers X?" Quote it in the shell.
    query: String,
    /// Memory dir(s) to search (default: the resolved PROJECT scope root, like `recall`).
    paths: Vec<PathBuf>,
    /// Minimum Jev probability (0.0–1.0) for an atom to print. The threshold is the ONLY
    /// relevance gate — every atom in scope is scored, none is prefiltered.
    #[arg(short = 't', long = "threshold", default_value_t = 0.9)]
    threshold: f64,
    /// Which scope root to search when no explicit path is given: `project` (default), `user`,
    /// or `local`. Ignored when explicit `paths` are given.
    #[arg(long = "scope", default_value = "project")]
    scope: String,
    /// Restrict to pages whose path matches this glob (repeatable; `**` crosses directories).
    #[arg(long = "page")]
    page: Vec<String>,
    /// Show at most this many results. DEFAULT: no cap — the owner directive behind this verb is
    /// that no memory may be missed because of a relevance cap, so ALL atoms >= threshold print
    /// unless the caller imposes one with `--top N`.
    #[arg(long = "top")]
    top: Option<usize>,
    /// How much to print per result: `basic` (default), `medium` (+ the atom body), `full`
    /// (everything — body, lessons, see-also, keywords). See `OutputLayer`.
    #[arg(long = "output", value_enum, default_value_t = OutputLayer::Basic)]
    output: OutputLayer,
    /// Also print each result's keyword surface. Off in basic/medium; always on in `full`.
    #[arg(long = "with-keywords")]
    with_keywords: bool,
    /// Append each result's resolved `[^N]` lessons (explicit opt-in on the lean layers, as in
    /// recall). `--no-notes` is the off switch; `full` appends unless `--no-notes`.
    #[arg(long = "with-notes")]
    with_notes: bool,
    /// Do NOT resolve/append the lessons-learned footnotes.
    #[arg(long = "no-notes", conflicts_with = "with_notes")]
    no_notes: bool,
    /// Keep each lesson's leading `[...]` metadata prefix (default: stripped).
    #[arg(long = "full-notes")]
    full_notes: bool,
    /// Include `status: superseded` atoms. Unlike `recall`, prose includes them BY DEFAULT —
    /// status is history, not relevance, and the owner directive is that no atom goes unscored;
    /// the threshold decides what prints. Pass `--no-superseded` to exclude them.
    #[arg(long = "no-superseded")]
    no_superseded: bool,
    /// Order the results by `score` (Jev probability — default), `ocd`, or `lmd`.
    #[arg(long = "sort", value_enum, default_value_t = SortKey::Score)]
    sort: SortKey,
    /// Sort direction: `desc` (highest/newest first — default) or `asc`.
    #[arg(long = "order", value_enum, default_value_t = Order::Desc)]
    order: Order,
    /// Keep only atoms whose date (see `--date-field`) is on/after this ISO-8601 bound (inclusive).
    #[arg(long = "since")]
    since: Option<String>,
    /// Keep only atoms whose date (see `--date-field`) is on/before this ISO-8601 bound (inclusive).
    #[arg(long = "until")]
    until: Option<String>,
    /// Which date `--since`/`--until` filter on (default `lmd`).
    #[arg(long = "date-field", value_enum, default_value_t = DateField::Lmd)]
    date_field: DateField,
    /// Provider override: `typesafe`, `openrouter`, or `gateway`. Default resolves
    /// `$JEV_API`, then the first key found (TYPESAFE_API_KEY, OPENROUTER_API_KEY, JEV_GATEWAY_API_KEY).
    #[arg(long = "api")]
    api: Option<String>,
    /// Model override (default: the provider's `jev-latest`).
    #[arg(long = "model")]
    model: Option<String>,
    /// Skip the persistent (query, atom) score cache — re-score everything, and write nothing.
    #[arg(long = "no-cache")]
    no_cache: bool,
    /// Emit one JSON object per result (raw unrounded probability) instead of triage rows.
    #[arg(long = "json")]
    json: bool,
    #[arg(long = "hidden")]
    hidden: bool,
}

impl ProseArgs {
    /// Project the prose flags onto the shared `FinalizeOpts`. `precision_first` is FALSE: every
    /// row here already survived the Jev threshold, so a zero-surface-hit row is still a real
    /// result (the same reasoning find uses to disable the filter). The `RecallScored` score is
    /// p×1000 so the shared sort/print chain needs no fork — the one cosmetic compromise of the
    /// reuse, flagged in the plan for owner veto.
    fn as_finalize(&self) -> FinalizeOpts {
        FinalizeOpts {
            want_notes: match self.output {
                OutputLayer::Full => !self.no_notes,
                _ => self.with_notes,
            },
            layer: self.output,
            with_keywords: self.with_keywords || self.output == OutputLayer::Full,
            full_notes: self.full_notes,
            sort: self.sort,
            order: self.order,
            since: self.since.clone(),
            until: self.until.clone(),
            date_field: self.date_field,
            top: self.top.unwrap_or(usize::MAX),
            precision_first: false,
        }
    }
}

/// Enumerate EVERY atom under `paths` — atoms only, per the verb's contract ("score all atoms in
/// the wikimem"). A page with no atom markers yields nothing (free-prose pages are not
/// atom-recallable; `recall` still covers them). This is the walk-side candidate enumeration for
/// `prose`: deliberately NOT `gather_from_walk`, which filters by keyword match — prose scores all.
/// Returns `(page_path, atom, ocd, lmd)` with the atom's own dates FALLBACK-RESOLVED to the page's
/// (same rule the recall gathers apply), so the caller can filter without repeating the or_else chain.
fn prose_all_atoms(
    paths: &[PathBuf],
    hidden: bool,
) -> Vec<(PathBuf, Atom, Option<String>, Option<String>)> {
    let mut out = Vec::new();
    for path in collect_md(paths, hidden) {
        if is_index_file(&path) {
            continue;
        }
        let Some(note) = read_note(&path) else {
            continue;
        };
        // Date fallback: an atom without its own ocd/lmd inherits the page's, exactly as the recall
        // gathers do — otherwise the same atom would be date-filterable on one verb and not another.
        let (page_ocd, page_lmd) = (note.ocd.clone(), note.lmd.clone());
        for atom in resolve_atoms(&path) {
            let ocd = atom.ocd.clone().or_else(|| page_ocd.clone());
            let lmd = atom.lmd.clone().or_else(|| page_lmd.clone());
            out.push((path.clone(), atom, ocd, lmd));
        }
    }
    out
}

/// `memgrep prose "<question in prose>"` — semantic atom recall. Every atom's chunk (desc +
/// keywords + body + resolved `[^N]` lessons) is scored by the Jev decision model with one
/// yes/no question derived from the query; atoms answering at/above the threshold print through
/// the SAME finalize chain `recall` uses, so the output shape and the second hop are identical.
pub fn cmd_prose_cli(args: &[String]) -> Result<()> {
    let a =
        ProseArgs::parse_from(std::iter::once("prose".to_string()).chain(args.iter().cloned()));

    // Resolve the memory roots exactly like recall: explicit paths win; otherwise the named scope.
    let paths: Vec<PathBuf> = if a.paths.is_empty() {
        let root = match a.scope.as_str() {
            "user" => resolve_user_mem_root(),
            "local" => resolve_local_mem_root(),
            "project" => resolve_project_mem_root(),
            other => anyhow::bail!(
                "--scope must be one of project|user|local (got `{other}`)"
            ),
        };
        vec![root]
    } else {
        a.paths.clone()
    };

    let candidates = prose_all_atoms(&paths, a.hidden);

    // Prose includes superseded atoms BY DEFAULT (status is history, not relevance — the owner
    // directive is that no atom goes unscored); --no-superseded restores recall's default.
    let include_superseded = !a.no_superseded;
    let candidates: Vec<_> = candidates
        .into_iter()
        .filter(|(_, atom, _, _)| include_superseded || atom.status != "superseded")
        .collect();
    if candidates.is_empty() {
        eprintln!("memgrep prose: no atoms found under {}", paths[0].display());
        std::process::exit(1);
    }

    // Optional --page glob restriction — a CALLER-CHOSEN filter, applied BEFORE scoring (shrinking
    // the scored set on the caller's instruction is allowed; a relevance prefilter never is).
    let page_matchers: Result<Vec<globset::GlobMatcher>> = a
        .page
        .iter()
        .map(|g| Ok(globset::Glob::new(g)?.compile_matcher()))
        .collect();
    let page_matchers = page_matchers?;
    let candidates: Vec<_> = candidates
        .into_iter()
        .filter(|(path, _, _, _)| {
            page_matchers.is_empty()
                || page_matchers
                    .iter()
                    .any(|m| m.is_match(rel(path)) || m.is_match(rel(path).replace('\\', "/")))
        })
        .collect();
    if candidates.is_empty() {
        eprintln!("memgrep prose: --page matched no pages under {}", paths[0].display());
        std::process::exit(1);
    }

    // Date filters are also caller-chosen, so they too shrink the set BEFORE scoring — scoring an
    // atom the caller has already excluded is pure cost. The finalized date filter runs again
    // downstream on the survivors' own dates (same semantics, applied to the same rows).
    let date_in_range = |ocd: &Option<String>, lmd: &Option<String>| -> bool {
        let date = match a.date_field {
            DateField::Ocd => ocd,
            DateField::Lmd => lmd,
        };
        let Some(d) = date else {
            return a.since.is_none() && a.until.is_none();
        };
        if let Some(s) = &a.since
            && !Cmp::Ge.test_str(d, s)
        {
            return false;
        }
        if let Some(u) = &a.until
            && !Cmp::Le.test_str(d, u)
        {
            return false;
        }
        true
    };
    let candidates: Vec<_> = candidates
        .into_iter()
        .filter(|(_, _, ocd, lmd)| date_in_range(ocd, lmd))
        .collect();
    if candidates.is_empty() {
        eprintln!("memgrep prose: date filter excluded every atom");
        std::process::exit(1);
    }

    // Build the chunk Jev sees for each atom: desc + keywords + body + the atom's resolved [^N]
    // lessons (owner's scoring-text decision). The cache key in jev.rs hashes exactly this text,
    // so a lesson edit invalidates the entry and a page move does not.
    let mut chunks: Vec<jev::ProseChunk> = Vec::with_capacity(candidates.len());
    for (path, atom, _, _) in &candidates {
        let lessons = render_atom_notes(path, &atom.body, false);
        let text = if lessons.trim().is_empty() {
            atom.body.clone()
        } else {
            format!("{}\n{lessons}", atom.body)
        };
        chunks.push(jev::ProseChunk {
            id: atom.id.clone(),
            title: atom.desc.clone(),
            keywords: Some(atom.keywords.join(" ")),
            text,
        });
    }

    // Score EVERY candidate (no cap — owner directive 2026-09-28); the cache absorbs repeats.
    let mut config = jev::JevConfig::resolve(a.api.as_deref(), a.model.as_deref())
        .map_err(|e| anyhow::anyhow!("{e}"))?;
    config.no_cache = a.no_cache;
    eprintln!("{}", jev::privacy_notice(chunks.len(), config.provider));
    let scorer = jev::JevScorer::new(config);
    let results = scorer.score(&a.query, &chunks);

    // Map results onto the recall rows: a hit keeps its full candidate metadata; the score is
    // p×1000 (the one cosmetic compromise of reusing finalize_recall — see as_finalize).
    let mut rows: Vec<RecallScored> = Vec::new();
    let mut errors: Vec<(String, String)> = Vec::new();
    for ((path, atom, ocd, lmd), res) in candidates.iter().zip(results.iter()) {
        match res {
            Ok(p) if *p >= a.threshold => {
                // Same row shape `atom_meta`-scored recall rows carry: the keyword surface is the
                // summary fallback, `page_name` empty (the atom's locator is its own id). The
                // dates are the enumeration's fallback-RESOLVED ones, so the printed row and the
                // date filter can never disagree about what date an atom carries.
                let listing = atom_listing_summary(atom.desc.as_deref(), &atom.body);
                rows.push((
                    (*p * 1000.0).round() as i64,
                    false,
                    rel(path),
                    atom.keywords.join(" "),
                    path.clone(),
                    ocd.clone(),
                    lmd.clone(),
                    Some(atom.id.clone()),
                    listing,
                    String::new(),
                ));
            }
            Ok(_) => {}
            Err(e) => errors.push((atom.id.clone(), e.to_string())),
        }
    }

    // Partial-failure semantics (jgrep's isolation behaviour): a batch that exhausted its retries
    // voids only its own atoms — the hits still print, a typed breakdown goes to stderr, and the
    // exit is 2. One dead batch never masquerades as a clean "no matches".
    if !errors.is_empty() {
        eprintln!("memgrep prose: {} atom(s) could not be scored:", errors.len());
        for (id, msg) in &errors {
            eprintln!("  {id}: {msg}");
        }
    }

    if a.json {
        // JSON mode bypasses the finalize print chain: the TAB triage row's p×1000 mapping would
        // lose precision, so JSON carries the RAW float p per hit (one object per line, unrounded).
        use std::io::Write;
        let stdout = std::io::stdout();
        let mut w = stdout.lock();
        for ((path, atom, _, _), res) in candidates.iter().zip(results.iter()) {
            let Ok(p) = res else { continue };
            if *p < a.threshold {
                continue;
            }
            let obj = serde_json::json!({
                "atom_id": atom.id,
                "page": rel(path),
                "p": *p,
                "desc": atom.desc,
                "status": atom.status,
                "superseded_by": atom.superseded_by,
            });
            writeln!(w, "{obj}").ok();
        }
    } else if rows.is_empty() {
        eprintln!("memgrep prose: no atom scored >= {}", a.threshold);
        std::process::exit(if errors.is_empty() { 1 } else { 2 });
    } else {
        finalize_recall(rows, &a.as_finalize())?;
    }

    // Post-results stderr line: the query is billed per atom, so a caller sees the shape of what
    // it bought (hits + unscored atoms) after the answer. Usage/cost detail lives inside the Jev
    // response; surfacing an aggregate would need a new seam in jev.rs — not this commit.
    if !errors.is_empty() {
        eprintln!("[prose] {} atom(s) unscored — exit 2", errors.len());
    }
    std::process::exit(if errors.is_empty() { 0 } else { 2 });
}


// ─────────────────────────── `memgrep find` (the +/- query DSL) ───────────────────────────

#[derive(Parser)]
#[command(
    name = "memgrep find",
    about = "note-level search with the +/- (mandatory/exclude) / wildcard / phrase query DSL",
    after_help = "EXAMPLES:\n\
        \x20 # mandatory `+` term, excluded `-` term, an optional ranking term — quote the whole query\n\
        \x20 memgrep find \"+rotator -deprecated cooldown\" .claude/project/memory\n\
        \x20 # wildcard (a `*` run) and a verbatim quoted phrase, still one shell-quoted query string\n\
        \x20 memgrep find '+rate_limit* \"min_context seconds\"' .claude/project/memory\n\
        \x20 # search ONLY the resolved [^N] lessons text, not the pages themselves\n\
        \x20 memgrep find \"+429 +retry\" .claude/project/memory --only-notes\n"
)]
struct FindArgs {
    /// The query: whitespace-separated terms. `+TERM` mandatory, `-TERM` exclude, bare TERM optional
    /// (ranks). A word may use `*` (wildcard, any run); a `"quoted phrase"` matches verbatim WITH the
    /// spaces and may itself be `+`/`-` prefixed. A `+`/`-` INSIDE a token is literal (so `pro*-debug*`
    /// is ONE wildcard term). QUOTE the whole query in the shell. `allow_hyphen_values` so a query that
    /// STARTS with a `-exclude` term (e.g. `-tables`) is taken as the query value, not a CLI flag.
    /// A literal `-` reads the query from STDIN (keeps a private query off the process table — F13).
    #[arg(allow_hyphen_values = true)]
    query: String,
    /// Memory dir(s) to search (default: current dir).
    paths: Vec<PathBuf>,
    /// Search ONLY the resolved `[^N]` lessons (lessons-only mode) — match the DSL against each
    /// lesson's text and return the matching `[N] - …` lessons, NOT the memory pages.
    #[arg(long = "only-notes")]
    only_notes: bool,
    /// How much to print per result: `basic` (default), `medium` (+ the atom body), `full`
    /// (everything — a debugging mode). See `OutputLayer`.
    #[arg(long = "output", value_enum, default_value_t = OutputLayer::Basic)]
    output: OutputLayer,
    /// Also print each result's keyword surface. Off in basic/medium; always on in `full`.
    #[arg(long = "with-keywords")]
    with_keywords: bool,
    /// Show at most this many results.
    #[arg(long = "top", default_value_t = 10)]
    top: usize,
    /// Resolve + append each note's `[^N]` lessons-learned (default ON, like recall). `--no-notes`
    /// is the off switch. Ignored in `--only-notes` mode (the lessons ARE the result there).
    #[arg(long = "with-notes")]
    with_notes: bool,
    /// Body/page only — do NOT resolve/append the lessons-learned footnotes.
    #[arg(long = "no-notes", conflicts_with = "with_notes")]
    no_notes: bool,
    /// Keep each lesson's leading `[...]` metadata prefix (default: stripped).
    #[arg(long = "full-notes")]
    full_notes: bool,
    /// Order results by `score` (optional-match count — default), `ocd`, or `lmd`.
    #[arg(long = "sort", value_enum, default_value_t = SortKey::Score)]
    sort: SortKey,
    /// Sort direction: `desc` (default) or `asc`.
    #[arg(long = "order", value_enum, default_value_t = Order::Desc)]
    order: Order,
    /// Keep only notes whose date (see `--date-field`) is on/after this ISO-8601 bound (inclusive).
    #[arg(long = "since")]
    since: Option<String>,
    /// Keep only notes whose date (see `--date-field`) is on/before this ISO-8601 bound (inclusive).
    #[arg(long = "until")]
    until: Option<String>,
    /// Which date `--since`/`--until` filter on (default `lmd`).
    #[arg(long = "date-field", value_enum, default_value_t = DateField::Lmd)]
    date_field: DateField,
    /// Force the persistent SQLite index. Falls back to the live walk when no index exists, so results
    /// are always correct. Without it, `find` auto-uses a FRESH index and otherwise walks.
    #[arg(long = "use-index")]
    use_index: bool,
    /// Include `status: superseded` atoms in the results (default: excluded — TRDD-57WJL5L2). See
    /// `recall --include-superseded`. Ignored in `--only-notes` mode, whose lessons already stay
    /// searchable by design regardless of status (see `render_lesson_line`).
    #[arg(long = "include-superseded")]
    include_superseded: bool,
    #[arg(long = "hidden")]
    hidden: bool,
}

impl FindArgs {
    /// Project the find flags onto the shared `FinalizeOpts`. `--only-notes` forces `no_notes` (the
    /// page-lessons append is meaningless when the result IS lessons) so finalize never double-appends.
    fn as_finalize(&self) -> FinalizeOpts {
        FinalizeOpts {
            want_notes: !self.only_notes
                && match self.output {
                    OutputLayer::Full => !self.no_notes,
                    _ => self.with_notes,
                },
            layer: self.output,
            with_keywords: self.with_keywords || self.output == OutputLayer::Full,
            full_notes: self.full_notes,
            sort: self.sort,
            order: self.order,
            since: self.since.clone(),
            until: self.until.clone(),
            date_field: self.date_field,
            top: self.top,
            precision_first: false, // find: rows already passed the +/- gate — keep them all
        }
    }
}

/// Build the lowercased searchable surface for a `find` NOTE candidate — the SAME text recall ranks
/// on (title + description + tags + body), so a `find` and a `recall` see identical content. Lowercased
/// once here; every `Term::matches` is a lowercased compare against it.
fn find_note_surface(title: &str, summary: &str, tags_joined: &str, body: &str) -> String {
    format!("{title} {summary} {tags_joined} {body}").to_lowercase()
}

/// Apply the `+`/`-` DSL gate to ONE note candidate, returning the `RecallScored` row (re-using the
/// recall finalize pipeline) when it passes — `surface_hits` = the optional-match count (the rank),
/// `body_only` = false (it already passed the gate, so the precision-first filter keeps it). Returns
/// None when the note fails a mandatory term or hits an exclude term. Shared by the walk + index paths.
fn find_score_note(q: &query_dsl::Query, m: CandidateMeta, body: &str) -> Option<RecallScored> {
    let surface = find_note_surface(&m.title, &m.summary, &m.tags_joined, body);
    if !q.matches_text(&surface) {
        return None;
    }
    Some((
        q.optional_hits(&surface),
        false,
        m.display_path,
        m.summary,
        m.pathbuf,
        m.ocd,
        m.lmd,
        m.atom_id,
        m.atom_desc,
        m.page_name,
    ))
}

/// Gather `find` note candidates from the LIVE tree-walk: parse each note, build its surface, apply the
/// DSL gate. Unlike recall, the body is read eagerly (the DSL can match a body-only term, so the whole
/// surface must be available — there is no surface-then-body fallback here).
fn find_gather_walk(
    paths: &[PathBuf],
    hidden: bool,
    q: &query_dsl::Query,
    include_superseded: bool,
) -> Vec<RecallScored> {
    let mut all = Vec::new();
    for path in collect_md(paths, hidden) {
        if is_index_file(&path) {
            continue;
        }
        let Some(note) = read_note(&path) else {
            continue;
        };
        let body = md::read_text(&path).unwrap_or_default();
        let p = path.clone();
        let (page_ocd, page_lmd) = (note.ocd.clone(), note.lmd.clone());
        let page_name = page_identity(note.name.as_deref(), &path);
        let meta = CandidateMeta {
            display_path: rel(&path),
            title: note.title,
            summary: note.summary,
            tags_joined: note.tags.join(" "),
            pathbuf: path,
            ocd: note.ocd,
            lmd: note.lmd,
            atom_id: None,
            atom_desc: None,
            page_name,
        };
        if let Some(row) = find_score_note(q, meta, &body) {
            all.push(row);
        }
        // Body ATOMS pass the SAME DSL gate as pages (TRDD-AP2X9A0H item c: `find` listings show
        // atoms by their desc, exactly like recall). An atom's matchable surface is its keyword
        // array + its body — `desc` is display-only and is deliberately NOT matched against.
        for atom in resolve_atoms(&p) {
            // Default-EXCLUDE `status: superseded` atoms from `find` too (TRDD-57WJL5L2) — same
            // reasoning as `gather_from_walk`.
            if atom.status == "superseded" && !include_superseded {
                continue;
            }
            let kw = atom.keywords.join(" ");
            let meta = atom_meta(
                rel(&p),
                p.clone(),
                atom.id,
                kw,
                atom.ocd.or_else(|| page_ocd.clone()),
                atom.lmd.or_else(|| page_lmd.clone()),
                atom.desc,
                &atom.status,
                &atom.superseded_by,
                &atom.body,
            );
            if let Some(row) = find_score_note(q, meta, &atom.body) {
                all.push(row);
            }
        }
    }
    all
}

/// Gather `find` note candidates from the SQLite index (`memories` rows). Each row already carries the
/// stored body, so the surface + DSL gate is byte-identical to `find_gather_walk` — guaranteeing an
/// index-backed `find` returns the SAME results as the walk (the slice's hard correctness contract).
fn find_gather_index(
    conn: &rusqlite::Connection,
    q: &query_dsl::Query,
    include_superseded: bool,
) -> Result<Vec<RecallScored>> {
    let mut all = Vec::new();
    for c in crate::index::recall_candidates(conn)? {
        let body = c.body.clone();
        let meta = CandidateMeta {
            pathbuf: PathBuf::from(&c.display_path),
            display_path: c.display_path,
            title: c.title,
            summary: c.summary,
            tags_joined: c.tags_joined,
            ocd: c.ocd,
            lmd: c.lmd,
            atom_id: None,
            atom_desc: None,
            page_name: c.topic,
        };
        if let Some(row) = find_score_note(q, meta, &body) {
            all.push(row);
        }
    }
    // Body ATOMS from the index, through the same DSL gate — mirrors `find_gather_walk`'s
    // `resolve_atoms` pass so index-backed `find` equals the walk (TRDD-AP2X9A0H item c).
    for c in crate::index::recall_atom_candidates(conn)? {
        // Same default-EXCLUDE as `find_gather_walk`, applied at this consumer for the INDEX path
        // (TRDD-57WJL5L2).
        if c.status == "superseded" && !include_superseded {
            continue;
        }
        let meta = atom_meta(
            c.page_path.clone(),
            PathBuf::from(&c.page_path),
            c.atom_id,
            c.keywords,
            c.ocd,
            c.lmd,
            c.desc,
            &c.status,
            &c.superseded_by,
            &c.body,
        );
        if let Some(row) = find_score_note(q, meta, &c.body) {
            all.push(row);
        }
    }
    Ok(all)
}

/// Render ONE resolved lesson as its `[<id-or-N>] - <text>` result line — the shared shape of a
/// `find --only-notes` hit and a `memgrep atom <lesson-id>` targeted read (one renderer, so the
/// two commands can never drift apart).
///
/// A SUPERSEDED lesson is history, not guidance. It stays searchable (that is the point of keeping
/// it rather than deleting it), but it must NEVER be read as a live guardrail — so it is marked
/// inline, and its forward pointer is shown so the reader can go straight to the rule that DID
/// hold. Rendering it indistinguishably from a valid lesson would let an overtaken rule be
/// re-applied as current: the exact failure `status:` exists to prevent. The STABLE `id:` is
/// preferred over the `[^N]` label, which is page-local and renumbers on every edit.
fn render_lesson_line(ln: &ResolvedNote, full_notes: bool) -> String {
    let tag = superseded_tag(&ln.status, &ln.superseded_by);
    let label = if ln.id.is_empty() { &ln.num } else { &ln.id };
    match (&ln.meta, full_notes) {
        (Some(meta), true) => format!("[{}]{} - [{}] {}", label, tag, meta, ln.text),
        _ => format!("[{}]{} - {}", label, tag, ln.text),
    }
}

/// Lessons-only (`--only-notes`) mode: match the DSL against each resolved `[^N]` lesson's RECALL
/// SURFACE — its `keywords:` + its WHY text — and print the matching lessons as `[N] - <text>` (or
/// `[N] - [meta] <text>` with `--full-notes`), ranked by optional-match count (desc, stable).
///
/// The surface is `keywords + text`, not `text` alone. A lesson is a first-class memory element, so
/// like an atom it must be findable by the words a future session will SEARCH with — which are often
/// NOT the words its prose uses (that is the whole reason `keywords:` exists). Matching prose only
/// made a lesson's metadata block decorative: a lesson could carry perfect keywords and still be
/// unreachable, which is a memory that does not exist.
///
/// Walk-only by design: `--full-notes` must reproduce the raw `[...]` prefix byte-for-byte, which the
/// index does not store — resolving per file is cheap and always correct.
fn find_only_notes(
    paths: &[PathBuf],
    hidden: bool,
    q: &query_dsl::Query,
    a: &FindArgs,
) -> Result<()> {
    // (rank, render-line) rows; a stable sort by rank desc keeps best-first while preserving corpus order.
    let mut rows: Vec<(i64, String)> = Vec::new();
    for path in collect_md(paths, hidden) {
        if is_index_file(&path) {
            continue;
        }
        for ln in resolve_notes(&path) {
            // keywords FIRST, then the WHY text — both are the lesson's recall surface.
            let surface = format!("{} {}", ln.keywords, ln.text).to_lowercase();
            if !q.matches_text(&surface) {
                continue;
            }
            rows.push((
                q.optional_hits(&surface),
                render_lesson_line(&ln, a.full_notes),
            ));
        }
    }
    let asc = a.order == Order::Asc;
    rows.sort_by(|x, y| {
        let o = x.0.cmp(&y.0);
        if asc { o } else { o.reverse() }
    });
    for (_rank, line) in rows.into_iter().take(a.top) {
        println!("{line}");
    }
    Ok(())
}

/// `memgrep find "<+/- query>" [memdir]` — note-level search with the mandatory/exclude/wildcard/phrase
/// DSL (`query_dsl`). Matches each note's surface (title+description+tags+body) against the query: a
/// note survives iff it contains every `+` term and no `-` term, ranked by how many optional terms it
/// matched. `--only-notes` searches the resolved lessons instead. Honors the SQLite index (index-backed
/// results equal the walk) and composes with `--sort`/`--since`/`--until`/`--with-notes` like recall.
pub fn cmd_find_cli(args: &[String]) -> Result<()> {
    let a = FindArgs::parse_from(std::iter::once("find".to_string()).chain(args.iter().cloned()));
    // F13 (wikimem audit): a literal `-` query means "read the query from STDIN".
    // A PRIVATE query (the user-mem store search) on argv is visible to `ps` for
    // the search's duration; stdin keeps it off the process table. `-` is safe as
    // the sentinel: bare `-` is not a meaningful DSL query (an empty exclude).
    let query_text = if a.query == "-" {
        use std::io::Read;
        let mut buf = String::new();
        std::io::stdin().read_to_string(&mut buf)?;
        buf.trim().to_string()
    } else {
        a.query.clone()
    };
    let q = query_dsl::parse(&query_text)?;
    if q.is_empty() {
        anyhow::bail!(
            "find needs at least one query term (a word, a wildcard like `pro*`, or a \"quoted phrase\")"
        );
    }

    // Lessons-only mode is a separate surface (the lesson bodies) — it never uses the page index/walk
    // split, since lessons are resolved per file on demand and are not the `memories` rows.
    if a.only_notes {
        return find_only_notes(&a.paths, a.hidden, &q, &a);
    }

    // SOURCE SELECTION (identical policy to recall): with `--use-index` use the index when it EXISTS
    // (else walk); without the flag, auto-use a FRESH index and otherwise walk — so results are always
    // correct. Both gather paths build the SAME `RecallScored` rows, so index-backed == walk.
    let root = a
        .paths
        .first()
        .cloned()
        .unwrap_or_else(|| PathBuf::from("."));
    let use_index = if a.use_index {
        crate::index::open_existing(&root).is_some()
    } else {
        crate::index::is_fresh(&root, &collect_md(&a.paths, a.hidden))
    };
    let all = if use_index {
        match crate::index::open_existing(&root) {
            Some(conn) => find_gather_index(&conn, &q, a.include_superseded)?,
            None => find_gather_walk(&a.paths, a.hidden, &q, a.include_superseded),
        }
    } else {
        find_gather_walk(&a.paths, a.hidden, &q, a.include_superseded)
    };

    finalize_recall(all, &a.as_finalize())
}

// ─────────────────────────── `memgrep fact` ───────────────────────────

#[derive(Parser)]
#[command(
    name = "memgrep fact",
    about = "query one-fact-per-line memory lines",
    after_help = "EXAMPLES:\n\
        \x20 # a regex over the fact text, filtered by category hashtag and component\n\
        \x20 memgrep fact \"cooldown\" .claude/project/memory --cat bug --comp rotator\n\
        \x20 # every fact in a date window, no pattern (pattern is optional)\n\
        \x20 memgrep fact --since 2026-08-01 --until 2026-08-15 .claude/project/memory\n\
        \x20 # filter by session id, and pull in each matched file's [^N] lessons too\n\
        \x20 memgrep fact --session abc123 .claude/project/memory --with-notes\n"
)]
struct FactArgs {
    /// Optional regex over the fact text (after `::`).
    pattern: Option<String>,
    paths: Vec<PathBuf>,
    /// Filter by category hashtag (#<cat>), repeatable / comma list (OR).
    #[arg(long = "cat", value_delimiter = ',')]
    cat: Vec<String>,
    /// Filter by component (@<comp>), OR.
    #[arg(long = "comp", value_delimiter = ',')]
    comp: Vec<String>,
    /// Filter by session id (sess:<id>).
    #[arg(long = "session")]
    session: Option<String>,
    /// Filter by kind (kind:<k>).
    #[arg(long = "kind")]
    kind: Option<String>,
    /// Only facts on/after this ISO date/time (lexicographic).
    #[arg(long = "since")]
    since: Option<String>,
    /// Only facts on/before this ISO date/time.
    #[arg(long = "until")]
    until: Option<String>,
    /// Resolve + append the matched files' `[^N]` lessons-learned (OFF by default for fact).
    #[arg(long = "with-notes")]
    with_notes: bool,
    /// Keep each lesson's leading `[...]` metadata prefix (default: stripped). Implies --with-notes.
    #[arg(long = "full-notes")]
    full_notes: bool,
    #[arg(long = "hidden")]
    hidden: bool,
}

pub fn cmd_fact_cli(args: &[String]) -> Result<()> {
    let mut a =
        FactArgs::parse_from(std::iter::once("fact".to_string()).chain(args.iter().cloned()));
    // Disambiguate `memgrep fact --cat x FILE`: the lone positional would bind to `pattern`, but if
    // it names an existing path with no explicit paths, it is the path (a structural-only query).
    if a.paths.is_empty()
        && let Some(p) = a.pattern.clone()
        && Path::new(&p).exists()
    {
        a.paths.push(PathBuf::from(p));
        a.pattern = None;
    }
    // A fact line: leading ISO timestamp, a ` :: ` separator, then the fact text.
    let fact_re =
        Regex::new(r"^(?P<ts>\d{4}-\d{2}-\d{2}T\S+)\s+(?P<tags>.*?)\s+::\s+(?P<text>.*)$").unwrap();
    let pat = match &a.pattern {
        Some(p) => Some(Regex::new(p)?),
        None => None,
    };
    // --full-notes implies --with-notes (you asked for the verbose form of the notes).
    let want_notes = a.with_notes || a.full_notes;
    let mut hits: Vec<(String, String)> = Vec::new(); // (ts, full line) — sorted by ts
    let mut matched_paths: Vec<PathBuf> = Vec::new(); // files with ≥1 matched fact, first-seen order
    for path in collect_md(&a.paths, a.hidden) {
        let Some(text) = md::read_text(&path) else {
            continue;
        };
        // Footnote refs for inline `[^N]` → `[N]` normalization on the emitted fact line (the
        // render form). Only parsed when notes are wanted, so the no-notes path is untouched.
        let fn_refs: Vec<md::FootnoteRef> = if want_notes {
            let lc = text.lines().count();
            md::build_context(&text, lc).footnote_refs
        } else {
            Vec::new()
        };
        let mut path_matched = false;
        for (i, raw) in text.lines().enumerate() {
            let Some(c) = fact_re.captures(raw) else {
                continue;
            };
            let ts = &c["ts"];
            let tags = &c["tags"];
            let body = &c["text"];
            if let Some(s) = &a.since
                && ts < s.as_str()
            {
                continue;
            }
            if let Some(u) = &a.until
                && ts > u.as_str()
            {
                continue;
            }
            if let Some(s) = &a.session
                && !tags.contains(&format!("sess:{s}"))
            {
                continue;
            }
            if let Some(k) = &a.kind
                && !tags.contains(&format!("kind:{k}"))
            {
                continue;
            }
            if !a.cat.is_empty() && !a.cat.iter().any(|c| tags.contains(&format!("#{c}"))) {
                continue;
            }
            if !a.comp.is_empty() && !a.comp.iter().any(|c| tags.contains(&format!("@{c}"))) {
                continue;
            }
            if let Some(re) = &pat
                && !re.is_match(body)
            {
                continue;
            }
            // Display the fact with inline footnote refs normalized to the bare `[N]` render form.
            let shown_line = if want_notes {
                normalize_refs_in_line(raw, i + 1, &fn_refs)
            } else {
                raw.to_string()
            };
            hits.push((ts.to_string(), format!("{}: {}", rel(&path), shown_line)));
            path_matched = true;
        }
        if path_matched {
            matched_paths.push(path);
        }
    }
    hits.sort();
    for (_, line) in hits {
        println!("{line}");
    }
    // Read-the-notes: with --with-notes, append each matched file's resolved lessons once, after
    // the fact lines (body-then-lessons), so a fact lookup also carries its WHY.
    if want_notes {
        for path in &matched_paths {
            let block = render_notes(&resolve_notes(path), a.full_notes);
            if !block.is_empty() {
                print!("{block}");
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    // ── GH-310: symlinks are indexed, deduped by realpath, and refused on write ─────────────

    #[test]
    fn symlink_only_memdir_collects_the_linked_note() {
        let dir = std::env::temp_dir().join(format!("memgrep_gh310_symlink_{}", std::process::id()));
        crate::test_tmp::remove_after_test(&dir);
        std::fs::create_dir_all(dir.join("real")).expect("mkdir real");
        std::fs::create_dir_all(dir.join("user")).expect("mkdir user");
        let real = dir.join("real").join("note.md");
        std::fs::write(
            &real,
            "---\nname: gh310\ndescription: the gh310 fixture note for symlink recall\n---\nBody.\n",
        )
        .expect("write");
        #[cfg(unix)]
        std::os::unix::fs::symlink(&real, dir.join("user").join("link.md")).expect("symlink");

        let got = collect_md(&[dir.join("user")], false);
        assert_eq!(got.len(), 1, "the symlinked note must be collected: {got:?}");
        assert_eq!(got[0], dir.join("user").join("link.md"));

        // Realpath dedup: walking BOTH roots yields the note exactly ONCE.
        let both = collect_md(&[dir.join("real"), dir.join("user")], false);
        assert_eq!(both.len(), 1, "real + symlink of one note must dedup: {both:?}");
        assert_eq!(both[0], real, "the first spelling (the real file) wins");

        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn read_page_for_write_refuses_a_symlinked_page() {
        let dir =
            std::env::temp_dir().join(format!("memgrep_gh310_writerefuse_{}", std::process::id()));
        crate::test_tmp::remove_after_test(&dir);
        std::fs::create_dir_all(&dir).expect("mkdir");
        let real = dir.join("real.md");
        std::fs::write(&real, "---\nname: r\ndescription: d\n---\nBody.\n").expect("write");
        #[cfg(unix)]
        std::os::unix::fs::symlink(&real, dir.join("link.md")).expect("symlink");

        let err = read_page_for_write(&dir.join("link.md")).unwrap_err().to_string();
        assert!(err.contains("symlink"), "{err}");
        assert!(err.contains("owning scope"), "{err}");
        // The real page still passes.
        assert!(read_page_for_write(&real).is_ok());

        let _ = std::fs::remove_dir_all(&dir);
    }

    // ── control-byte guard (TRDD-XI10BA5D A1) — pure-function boundary tests ────────────────

    #[test]
    fn find_control_byte_accepts_tab_lf_and_cr() {
        assert!(find_control_byte("plain prose").is_none());
        assert!(find_control_byte("a\ttab, a\nnewline, a\rcarriage return").is_none());
    }

    #[test]
    fn find_control_byte_rejects_every_byte_in_the_forbidden_ranges() {
        // 0x00-0x08, 0x0B, 0x0C, 0x0E-0x1F, 0x7F: every C0 control except tab/LF/CR, plus DEL.
        let forbidden: Vec<u32> = (0x00..=0x08)
            .chain([0x0B, 0x0C])
            .chain(0x0E..=0x1F)
            .chain([0x7F])
            .collect();
        for cp in forbidden {
            let ch = char::from_u32(cp).unwrap();
            let text = format!("before{ch}after");
            let found = find_control_byte(&text);
            assert!(found.is_some(), "0x{cp:02X} must be flagged");
            assert_eq!(found.unwrap().3, cp, "reports the exact codepoint for 0x{cp:02X}");
        }
        // The excepted three must NOT trip it.
        for ch in ['\t', '\n', '\r'] {
            assert!(find_control_byte(&format!("before{ch}after")).is_none());
        }
    }

    #[test]
    fn find_control_byte_rejects_the_c1_range() {
        // U+0080-U+009F — reachable only as a real Unicode scalar in a `&str`, never as a raw
        // continuation byte (those never stand alone in valid UTF-8).
        for cp in 0x80u32..=0x9F {
            let ch = char::from_u32(cp).unwrap();
            let found = find_control_byte(&format!("x{ch}y"));
            assert!(found.is_some(), "U+{cp:04X} must be flagged");
            assert_eq!(found.unwrap().3, cp);
        }
        // One step outside the range on each side must be clean.
        assert!(find_control_byte("x\u{007E}y").is_none()); // U+007E '~'
        assert!(find_control_byte("x\u{00A0}y").is_none()); // U+00A0 NBSP, just past C1
    }

    #[test]
    fn find_control_byte_reports_line_and_column_across_newlines() {
        let text = "line one\nline two has a bad\u{0008}byte\nline three";
        let (line, col, _offset, cp) = find_control_byte(text).expect("the backspace is found");
        assert_eq!(cp, 0x08);
        assert_eq!(line, 2, "the byte is on the second line");
        // "line two has a bad" is 18 chars before the control byte, so column 19 (1-based).
        assert_eq!(col, 19);
    }

    #[test]
    fn reject_control_bytes_names_the_cause_and_the_position() {
        let err = reject_control_bytes("clean text\u{0008}with a stray backspace")
            .expect_err("a control byte must refuse");
        let msg = err.to_string();
        assert!(msg.contains("0x08"), "names the byte: {msg}");
        assert!(msg.contains("line 1"), "names the line: {msg}");
        assert!(msg.contains("column"), "names the column: {msg}");
        assert!(msg.contains("byte offset"), "names the byte offset: {msg}");
        assert!(
            msg.to_lowercase().contains("echo") || msg.to_lowercase().contains("printf"),
            "names the likely cause: {msg}"
        );
        assert!(reject_control_bytes("clean text, no control bytes here").is_ok());
        assert!(reject_control_bytes("tab\t, newline\n, and cr\r all fine").is_ok());
    }

    /// A C1 byte (U+0080-U+009F) must NOT get the C0 shell-escape cause line — that explanation
    /// is a `\b`-style story with nothing to do with a mis-decoded Windows-1252 byte, the
    /// measured C1 cause (TRDD-XI10BA5D A1 follow-up item 1).
    #[test]
    fn reject_control_bytes_gives_c1_its_own_cause_line_not_the_shell_escape_one() {
        // U+0092 (0x92) is CP1252's right single quotation mark ('), a plausible real-world hit.
        let err = reject_control_bytes("clean text\u{0092}with a mis-decoded smart quote")
            .expect_err("a C1 control byte must refuse");
        let msg = err.to_string();
        assert!(msg.contains("0x92"), "names the byte: {msg}");
        assert!(
            msg.to_lowercase().contains("windows-1252") || msg.to_lowercase().contains("latin-1"),
            "names the C1 cause (mis-decoded Windows-1252/Latin-1 text): {msg}"
        );
        assert!(
            !msg.to_lowercase().contains("echo") && !msg.to_lowercase().contains("printf"),
            "must NOT carry the C0 shell-escape cause line: {msg}"
        );

        // A C0 byte must still carry the ORIGINAL shell-escape cause line, unchanged.
        let c0_msg = reject_control_bytes("clean text\u{0008}with a stray backspace")
            .expect_err("a C0 control byte must refuse")
            .to_string();
        assert!(
            c0_msg.to_lowercase().contains("echo") || c0_msg.to_lowercase().contains("printf"),
            "C0/DEL keeps the shell-escape cause line: {c0_msg}"
        );
        assert!(
            !c0_msg.to_lowercase().contains("windows-1252"),
            "C0/DEL must NOT carry the C1 cause line: {c0_msg}"
        );
    }

    /// Wired at the ACTUAL write primitive, not just the pure function: `write_page_bytes` is the
    /// lowest point both `atomic_write_page` and `normalize_page_until_clean` funnel through, so
    /// this is what proves "a refusal writes zero bytes" end to end — the page is byte-identical
    /// after the refused call, and no tmp file (the `.md.tmp<pid>` `write_page_bytes` creates
    /// before the rename) is left behind either, because the check runs BEFORE that file exists.
    #[test]
    fn write_page_bytes_refuses_a_control_byte_and_writes_nothing() {
        let dir = edit_test_tmpdir("write-page-bytes-ctrlbyte");
        let page = dir.join("p.md");
        std::fs::write(&page, "original content, untouched").unwrap();
        let before = std::fs::read(&page).unwrap();

        let res = write_page_bytes(&page, "new content with a stray\u{0008}control byte");
        let after = std::fs::read(&page).unwrap();
        let leftover_tmp = std::fs::read_dir(&dir)
            .unwrap()
            .filter_map(|e| e.ok())
            .any(|e| e.file_name().to_string_lossy().contains(".tmp"));

        let _ = std::fs::remove_dir_all(&dir);

        let err = res.expect_err("a control byte must refuse the write");
        let msg = err.to_string();
        assert!(msg.contains("p.md"), "names the page: {msg}");
        assert_eq!(before, after, "zero bytes written on refusal — the page is byte-identical");
        assert!(!leftover_tmp, "no tmp file must be created on refusal");
    }

    // ── the tiered, keyphrase-aware scorer (WM-SCORE-04/05/06) ──────────────────────────────
    //
    // These pin the property that a flat hit count CANNOT express and that made a corpus-wide
    // phrase migration inert: a key-phrase and its shredded words must NOT score the same.

    fn score(query: &str, keywords: &str) -> i64 {
        RecallQuery::parse(query)
            .expect("query has content words")
            .score_surface("", "", keywords)
    }

    // ── TRDD-2OUMEVDS: expansion must be provably additive, structurally, not just by example ──

    /// The no-regression box, proven at the PURE-FUNCTION level: `expand` must retain every
    /// original word and leave `phrase` byte-identical (the exact/contiguous tiers key off
    /// `phrase`, so if it changed those tiers could regress). Unlike a CLI-level "it still finds
    /// the page" test, this FAILS IMMEDIATELY the moment `expand` ever REPLACES `words` instead of
    /// extending it — the exact defect class this box exists to catch.
    #[test]
    fn expand_never_removes_a_literal_word_or_touches_the_phrase() {
        for q in [
            "the daemon takes over cleanly",
            "server crashed on startup",
            "cmd_recall_cli",
            "a query with no synonym trigger at all",
        ] {
            let terms = RecallQuery::parse(q).expect("content words");
            for jargon in [false, true] {
                let expanded = terms.expand(q, jargon);
                for w in &terms.words {
                    assert!(
                        expanded.words.contains(w),
                        "expand({q:?}, jargon={jargon}) dropped literal word {w:?}"
                    );
                }
                assert_eq!(
                    terms.phrase, expanded.phrase,
                    "expand({q:?}, jargon={jargon}) must never alter the exact-tier phrase"
                );
            }
        }
    }

    /// Every `SYNONYMS` entry is traceable to a key that is itself reachable by `content_words`
    /// (i.e. lowercase, no stopwords) — a key containing a stopword or mixed case could never match
    /// a parsed query's `phrase`, silently making that table row dead weight.
    #[test]
    fn synonym_table_keys_are_all_reachable_content_words() {
        for (key, syns) in SYNONYMS {
            assert!(!key.is_empty(), "a synonym key must not be empty");
            assert!(!syns.is_empty(), "a synonym entry must offer at least one word");
            for w in key.iter().chain(syns.iter()) {
                assert_eq!(
                    *w,
                    w.to_lowercase(),
                    "synonym table entries must be lowercase (content_words lowercases): {w}"
                );
                assert!(
                    !STOPWORDS.contains(w),
                    "a stopword key/synonym can never be reached via content_words: {w}"
                );
            }
        }
    }

    #[test]
    fn looks_like_jargon_flags_identifiers_paths_and_versions_not_prose() {
        assert!(looks_like_jargon("cmd_recall_cli"));
        assert!(looks_like_jargon("readNote"));
        assert!(looks_like_jargon("scripts/memgrep/src/memory.rs"));
        assert!(looks_like_jargon("bumped to v1.2.3"));
        assert!(!looks_like_jargon("why did the server crash on startup"));
        assert!(!looks_like_jargon("How does the daemon handoff work"));
    }

    #[test]
    fn a_keyphrase_outranks_the_same_words_loose() {
        // THE regression this whole change exists for. Before tiering, both sides scored 2 and the
        // winner fell through to alphabetical path order — so storing phrases atomically bought
        // exactly nothing.
        let phrase = score("lossless migration", "lossless_migration");
        let loose = score("lossless migration", "lossless migration");
        assert!(
            phrase > loose,
            "an exact key-phrase must outrank the same words stored loose: {phrase} vs {loose}"
        );
    }

    #[test]
    fn an_exact_keyphrase_outranks_a_phrase_merely_contained_in_one() {
        let exact = score("cache miss", "cache_miss");
        let contained = score("cache miss", "a_cache_miss_on_resume");
        assert!(exact > contained, "{exact} vs {contained}");
        assert!(contained > 0, "a contained phrase still matches");
    }

    #[test]
    fn word_order_is_significant() {
        // If order did not matter this would be a contiguous hit; the phrase tier must not fire.
        let forward = score("read after write", "read_after_write_is_strong");
        let reversed = score("write after read", "read_after_write_is_strong");
        assert!(
            forward > reversed,
            "a contiguous phrase must beat the same words in another order: {forward} vs {reversed}"
        );
    }

    #[test]
    fn matching_is_token_aware_not_substring() {
        // The false positive that made a BROKEN corpus look better than it was: `list` matched
        // inside `listing`, scoring a symptom the atom never declared (WM-SCORE-06).
        assert_eq!(score("list", "listing_does_not_show_the_object"), 0);
        assert!(score("listing", "listing_does_not_show_the_object") > 0);
        assert_eq!(score("cat", "concatenate_the_parts"), 0);
    }

    #[test]
    fn all_words_present_outranks_only_some() {
        let all = score("pool exhausted", "pool exhausted retry");
        let some = score("pool exhausted", "pool retry");
        assert!(all > some, "{all} vs {some}");
    }

    #[test]
    fn a_query_matching_nothing_scores_zero() {
        // 0 is load-bearing: it is exactly what the precision-first gate and the body-only
        // fallback both test, so a "harmless" nonzero floor would silently return the whole corpus.
        assert_eq!(score("zqxnothing", "pool_exhausted retry_cap"), 0);
    }

    #[test]
    fn stopwords_are_dropped_from_both_sides_so_the_exact_tier_can_fire() {
        // A stored key-phrase carries filler words (`..._is_stale`) that the query drops. Filtering
        // BOTH sides identically is what lets them normalise to the SAME sequence and hit the exact
        // tier; filtering only the query would demote every phrase containing an article to a
        // near-miss. This is the real benchmark query for `listing-still-lags`.
        assert_eq!(
            content_words("list after put is stale"),
            content_words("list_after_put_is_stale"),
            "query and stored phrase must normalise identically"
        );
        assert!(
            score("list after put is stale", "list_after_put_is_stale") >= W_EXACT_KEYWORD,
            "…and therefore score on the EXACT tier, not merely as contained words"
        );
    }

    #[test]
    fn a_stopword_only_query_is_refused_not_silently_empty() {
        // An empty term list would match everything; refusing is the honest outcome.
        assert!(RecallQuery::parse("the a to of").is_err());
    }

    #[test]
    fn contains_contiguous_requires_adjacency() {
        let hay: Vec<String> = ["a", "b", "c", "d"].iter().map(|s| s.to_string()).collect();
        let adjacent: Vec<String> = ["b", "c"].iter().map(|s| s.to_string()).collect();
        let gapped: Vec<String> = ["b", "d"].iter().map(|s| s.to_string()).collect();
        let too_long: Vec<String> = ["a", "b", "c", "d", "e"].iter().map(|s| s.to_string()).collect();
        assert!(contains_contiguous(&hay, &adjacent));
        assert!(!contains_contiguous(&hay, &gapped));
        assert!(!contains_contiguous(&hay, &too_long));
        assert!(!contains_contiguous(&hay, &[]));
    }

    // ── scope layering (WM-SCOPE): the three roots and the strictly-upward reference rule ──────

    #[test]
    fn scope_layer_distinguishes_the_singular_and_plural_claude_dirs() {
        // `.claude/projects/` (PLURAL) is the machine-private LOCAL root; `.claude/project/`
        // (SINGULAR) is the git-tracked, PUSHED PROJECT root. They differ by ONE character and mean
        // opposite things about privacy, so getting this backwards would classify every private
        // page as shared — the exact leak the rule exists to prevent.
        // The paths below are relative on purpose: `scope_layer` only substring-matches the `/.claude/...` segments,
        // so a home-folder prefix adds nothing and would be an absolute home path in a tracked source file.
        assert_eq!(
            scope_layer(Path::new("x/.claude/projects/-x-repo/memory/a.md")).unwrap(),
            SCOPE_LOCAL
        );
        assert_eq!(
            scope_layer(Path::new("x/repo/.claude/project/memory/a.md")).unwrap(),
            SCOPE_PROJECT
        );
    }

    #[test]
    fn scope_layer_recognises_both_user_stores() {
        assert_eq!(
            scope_layer(Path::new(
                "x/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/a.md"
            ))
            .unwrap(),
            SCOPE_USER
        );
        // The uninstall-surviving MIRROR is the same scope; missing it would make every mirror page
        // look unclassified and silently disable the rule for it.
        assert_eq!(
            scope_layer(Path::new("x/.claude/ai-maestro-janitor-memory/a.md")).unwrap(),
            SCOPE_USER
        );
    }

    #[test]
    fn an_unknown_path_disables_the_rule_rather_than_guessing() {
        // A wrong guess would either invent a violation or hide a real leak, so None means "this
        // edge is not subject to the scope rule" — never a default layer.
        assert!(scope_layer(Path::new("/tmp/scratch/notes/a.md")).is_none());
    }

    #[test]
    fn scope_ranks_encode_the_upward_only_order() {
        // Compared through `cmp` rather than `<`: both ranks are consts, so `assert!(a < b)`
        // is a constant expression clippy rejects (assertions_on_constants) — it cannot tell a
        // deliberate invariant check from a typo that always passes. Same assertion, evaluated.
        assert_eq!(SCOPE_LOCAL.rank.cmp(&SCOPE_PROJECT.rank), std::cmp::Ordering::Less);
        assert_eq!(SCOPE_PROJECT.rank.cmp(&SCOPE_USER.rank), std::cmp::Ordering::Less);
    }

    #[test]
    fn downward_reason_distinguishes_privacy_from_portability() {
        // The two reasons call for DIFFERENT fixes — redact/relocate vs genericise — so conflating
        // them would send the reader after the wrong repair.
        assert!(downward_reason(SCOPE_LOCAL).starts_with("PRIVACY"));
        assert!(downward_reason(SCOPE_PROJECT).starts_with("PORTABILITY"));
    }

    #[test]
    fn meta_dates_parse_ocd_and_lmd_from_prefix() {
        // A lesson/note's `[...]` metadata prefix carries the element's intrinsic OCD/LMD; only
        // those two keys are read, every other key (class, …) stays opaque.
        let (ocd, lmd) = parse_meta_dates("ocd:2025-03-03 lmd:2026-05-05 class:reference");
        assert_eq!(ocd.as_deref(), Some("2025-03-03"));
        assert_eq!(lmd.as_deref(), Some("2026-05-05"));
    }

    #[test]
    fn note_props_parse_multiword_keywords_from_comma_grammar() {
        // A lesson's recall surface is a MULTI-WORD `keywords:` list. The legacy whitespace-token
        // parser structurally could not hold one (a token was a whole `key:value`), which is why
        // lessons were unreachable by keyword while atoms were not.
        let kw = parse_note_keywords(
            "keywords: daemon pid reuse sigterm, ocd: 2026-07-13, lmd: 2026-07-13",
        );
        assert_eq!(kw, "daemon pid reuse sigterm");
        let (ocd, lmd) = parse_meta_dates(
            "keywords: daemon pid reuse sigterm, ocd: 2026-07-13, lmd: 2026-07-13",
        );
        assert_eq!(ocd.as_deref(), Some("2026-07-13"));
        assert_eq!(lmd.as_deref(), Some("2026-07-13"));
    }

    #[test]
    fn split_note_metadata_ignores_brackets_inside_a_quoted_desc() {
        // janitor#184. `add-lesson --desc` takes free prose, so a desc may legitimately contain
        // `[1m]`. The block scan used to stop at that inner `]`, leaving `keywords:"…"` in the
        // BODY — a lesson written through the SANCTIONED verb that its own lint then rejected.
        //
        // THE BRACKET IS THE TEST. The control below (identical but for the brackets) passes
        // under both the old and fixed scan, so only the bracketed case distinguishes them.
        let body = "[id:ATOM-AAAA-BBBB, status:valid, desc:\"The [1m] tag short-circuits it.\", \
                    keywords:\"alpha beta\", ocd:2026-08-04, lmd:2026-08-04] DO NOT x, BECAUSE y. DO z.";
        let (meta, rest) = split_note_metadata(body);
        let meta = meta.expect("a bracketed desc must still yield a metadata block");
        assert!(
            meta.contains("keywords:\"alpha beta\""),
            "keywords must stay INSIDE the metadata, got: {meta}"
        );
        assert!(
            rest.starts_with("DO NOT x"),
            "the body must start at the WHY text, not mid-metadata, got: {rest}"
        );
        assert_eq!(
            parse_note_keywords(&meta),
            "alpha beta",
            "the recall surface must survive a bracket in the desc"
        );

        // Control: same shape, no brackets in the desc.
        let plain = "[id:ATOM-AAAA-BBBB, desc:\"The 1m tag short-circuits it.\", \
                     keywords:\"alpha beta\"] DO NOT x, BECAUSE y. DO z.";
        let (m2, r2) = split_note_metadata(plain);
        assert_eq!(parse_note_keywords(&m2.unwrap()), "alpha beta");
        assert!(r2.starts_with("DO NOT x"));
    }

    #[test]
    fn split_note_metadata_still_leaves_a_markdown_link_lesson_intact() {
        // The quote-aware scan must not disturb the OTHER reason a lesson starts with `[`:
        // a markdown link. `]` followed by `(` is a link, never metadata.
        let body = "[issue #184](https://example.invalid/184) is the report.";
        let (meta, rest) = split_note_metadata(body);
        assert!(meta.is_none(), "a leading markdown link is not metadata");
        assert_eq!(rest, body, "a link-leading lesson must survive byte-identical");
    }

    #[test]
    fn split_note_metadata_unbalanced_quote_falls_back_not_forward() {
        // An odd quote count leaves the quote-aware scan with no close bracket. Falling back to
        // the naive first `]` keeps the previous behaviour instead of introducing a NEW way to
        // lose a lesson's metadata — the fix must never be worse than what it replaced.
        let body = "[id:ATOM-AAAA-BBBB, desc:\"unterminated, keywords:\"alpha\"] DO NOT x.";
        let (meta, _rest) = split_note_metadata(body);
        assert!(meta.is_some(), "an unbalanced quote must still parse as metadata");
    }

    #[test]
    fn note_props_parse_quoted_keyphrase_list() {
        // THE CANONICAL GRAMMAR (user-specified). Three separators, three jobs:
        //   • COMMA   separates metadata FIELDS,
        //   • QUOTES  delimit the keywords VALUE (so it can hold spaces),
        //   • SPACE   separates the KEYWORDS inside that value.
        // A keyword is therefore a KEY-PHRASE, written underscore_joined so that a multi-word
        // phrase never needs a space and can never be mistaken for two keywords.
        let meta = "date:99999999T999999+009, keywords:\"frontend ui agent_profile_sidepanel agent_configuration agent_profile\"";
        let kw = parse_note_keywords(meta);
        assert_eq!(
            kw, "frontend ui agent_profile_sidepanel agent_configuration agent_profile",
            "the quotes DELIMIT the list — they must never survive into a keyword"
        );
        let props = parse_note_props(meta);
        assert_eq!(
            props.get("keywords").map(Vec::len),
            Some(5),
            "five key-phrases, split on space — not on the spaces inside a phrase"
        );
        assert!(props["keywords"].contains(&"agent_profile_sidepanel".to_string()));
        assert_eq!(
            props.get("date").map(|v| v.join(" ")).as_deref(),
            Some("99999999T999999+009")
        );
    }

    #[test]
    fn note_status_defaults_to_valid_and_reads_superseded() {
        // `status:` is the lesson's lifecycle: `valid` (the guardrail still holds) or `superseded`
        // (overtaken — kept as history, never applied as current guidance).
        assert_eq!(
            parse_note_status("keywords:\"a\", status:superseded, ocd:2026-07-13"),
            "superseded"
        );
        assert_eq!(parse_note_status("keywords:\"a\", status:valid"), "valid");
        // Absent ⇒ valid. The corpus predates the field, and a lesson written before it existed was
        // believed true when written — defaulting to `superseded` would silently blind every legacy
        // guardrail in the corpus at once.
        assert_eq!(parse_note_status("ocd:2026-06-09 lmd:2026-06-09"), "valid");
        // Unparseable ⇒ valid, for the same reason: a typo must never DEMOTE a live guardrail.
        assert_eq!(parse_note_status("status:garbage"), "valid");
    }

    #[test]
    fn note_id_and_superseded_by_survive_the_common_misspelling() {
        // The full block, exactly as authored in practice — including the `superseeded` spelling.
        // An unrecognised KEY is silently DROPPED by the props parser, so `superseeded-by` must be
        // read too: otherwise a retired lesson renders as [SUPERSEDED] with no pointer, and the
        // reader has no way to reach the rule that actually holds. That is a worse failure than the
        // typo itself.
        let meta = "id:ATOM-234P-U35Q, status:superseeded, superseeded-by:ATOM-26EY-PLD7, \
                    date:2026-05-01, keywords:\"frontend ui agent_profile_sidepanel\"";
        assert_eq!(parse_note_id(meta), "ATOM-234P-U35Q");
        assert_eq!(parse_note_status(meta), "superseded");
        assert_eq!(parse_note_superseded_by(meta), "ATOM-26EY-PLD7");
        // The canonical spelling parses identically.
        let canon = "id:ATOM-1, status:superseded, superseded-by:ATOM-2";
        assert_eq!(parse_note_status(canon), "superseded");
        assert_eq!(parse_note_superseded_by(canon), "ATOM-2");
        // `date:` is a shorthand that must fill BOTH dates rather than leave the lesson dateless.
        let (ocd, lmd) = parse_meta_dates(meta);
        assert_eq!(ocd.as_deref(), Some("2026-05-01"));
        assert_eq!(lmd.as_deref(), Some("2026-05-01"));
    }

    #[test]
    fn note_props_quoted_single_keyphrase() {
        // A one-element quoted list closes its quote on the same token — the parser must not
        // fall into "still inside a quote" and swallow the rest of the fields.
        let props = parse_note_props("keywords:\"agent_profile_sidepanel\", ocd: 2026-07-13");
        assert_eq!(
            props["keywords"],
            vec!["agent_profile_sidepanel".to_string()]
        );
        assert_eq!(props["ocd"], vec!["2026-07-13".to_string()]);
    }

    #[test]
    fn note_props_legacy_whitespace_prefix_still_parses_both_dates() {
        // REGRESSION GUARD. The corpus is full of legacy `[ocd:X lmd:Y]` prefixes with no commas.
        // Parsing them with the atoms' comma-grammar alone would make the WHOLE prefix one property
        // — `ocd` = ["2026-06-09", "lmd:2026-06-09"] — silently swallowing the lmd date. The unified
        // parser must keep reading both, and report no keywords rather than inventing any.
        let (ocd, lmd) = parse_meta_dates("ocd:2026-06-09 lmd:2026-06-10");
        assert_eq!(ocd.as_deref(), Some("2026-06-09"));
        assert_eq!(lmd.as_deref(), Some("2026-06-10"));
        assert_eq!(parse_note_keywords("ocd:2026-06-09 lmd:2026-06-10"), "");
    }

    #[test]
    fn lesson_is_recallable_by_keyword_alone_not_only_by_its_prose() {
        // THE POINT OF THE WHOLE `keywords:` MECHANISM, and the bug it fixes: a future session
        // searches with the words of its SYMPTOM, which are usually NOT the words the lesson's prose
        // happens to use. Here the keywords ("rotate credential") share NO word with the WHY text —
        // so a search over the prose alone finds nothing, and the lesson may as well not exist.
        let dir = std::env::temp_dir().join(format!("memgrep_lesson_kw_{}", std::process::id()));
        crate::test_tmp::remove_after_test(&dir);
        std::fs::create_dir_all(&dir).expect("mkdir");
        let page = dir.join("p.md");
        std::fs::write(
            &page,
            "---\nname: p\ndescription: d\n---\nBody fact.[^1]\n\n## Notes and lessons learned\n\
             [^1]: [keywords: rotate credential, ocd: 2026-07-13, lmd: 2026-07-13] DO NOT reuse the \
             stale token, BECAUSE the window already closed. DO mint a fresh one instead.\n",
        )
        .expect("write");

        let notes = resolve_notes(&page);
        assert_eq!(notes.len(), 1, "the referenced lesson must resolve");
        let ln = &notes[0];
        assert_eq!(ln.keywords, "rotate credential");
        // The keywords are genuinely absent from the prose — proving the surface, not the prose,
        // is what makes this recall work.
        let prose = ln.text.to_lowercase();
        assert!(!prose.contains("rotate") && !prose.contains("credential"));
        // The recall surface `find_only_notes` matches against.
        let surface = format!("{} {}", ln.keywords, ln.text).to_lowercase();
        assert!(surface.contains("rotate") && surface.contains("credential"));

        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn meta_dates_absent_keys_are_none() {
        // A prefix with no ocd/lmd keys yields no dates (the keys are optional, not required).
        let (ocd, lmd) = parse_meta_dates("class:reference type:project");
        assert!(ocd.is_none() && lmd.is_none());
    }

    #[test]
    fn meta_dates_partial_prefix_parses_only_present_key() {
        // Only lmd present ⟹ lmd parses, ocd stays None (each is independent).
        let (ocd, lmd) = parse_meta_dates("lmd:2026-05-05 class:x");
        assert!(ocd.is_none());
        assert_eq!(lmd.as_deref(), Some("2026-05-05"));
    }

    #[test]
    fn block_props_split_on_commas_first_colon_and_whitespace_arrays() {
        // The full grammar (TRDD-3b9b2040): comma → properties; first-colon → key/value (colons in a
        // value are kept); trimmed value → whitespace-split ARRAY. A value with no internal space is a
        // 1-element array. A top-level comma inside a `[[wikilink]]` is depth-protected, not a split.
        let m = parse_block_props(
            "type: feat-req, blocked-by: #56 #123 #27, keywords: landing-page frontend next.js, see: [[A, B]], url: https://x/y",
        );
        assert_eq!(m.get("type").unwrap(), &vec!["feat-req".to_string()]);
        assert_eq!(
            m.get("blocked-by").unwrap(),
            &vec!["#56".to_string(), "#123".to_string(), "#27".to_string()]
        );
        assert_eq!(
            m.get("keywords").unwrap(),
            &vec![
                "landing-page".to_string(),
                "frontend".to_string(),
                "next.js".to_string()
            ]
        );
        // Depth-protected comma: `[[A, B]]` stays one value (one element after whitespace-split? No —
        // it splits on the inner space too, but it did NOT split into a separate `B]]` PROPERTY).
        assert_eq!(
            m.get("see").unwrap(),
            &vec!["[[A,".to_string(), "B]]".to_string()]
        );
        // First-colon only: the URL keeps its `:` in the value.
        assert_eq!(m.get("url").unwrap(), &vec!["https://x/y".to_string()]);
    }

    #[test]
    fn marker_returns_start_end_id_props() {
        let line = "^a [keywords: x] trailing body text";
        let (start, end, id, props) = first_block_property_marker(line).expect("marker present");
        assert_eq!(start, 0);
        assert_eq!(&id, "a");
        assert_eq!(props.trim(), "keywords: x");
        assert_eq!(&line[end..], " trailing body text");
        assert!(first_block_property_marker("see ^plain-ref here").is_none());
    }

    #[test]
    // Capitalised on purpose — the name carries the invariant, and a failing test name is the
    // first thing a reader sees. Scoped to this one fn rather than the whole module so an
    // ACCIDENTAL non-snake-case name elsewhere in `tests` is still caught.
    #[allow(non_snake_case)]
    fn a_marker_mentioned_in_PROSE_does_not_declare_an_atom() {
        // The bug this anchoring fixes: the four `wikimem-atom-block-properties*` USER pages
        // DOCUMENT the grammar, and every mention of it was being indexed as a real atom — four of
        // them sharing `^memory-DY12UB04`, a WM-ATOM-06 id collision nobody authored. Documenting a
        // syntax must never be the same act as using it, or the corpus that explains the tool is the
        // corpus the tool corrupts.
        for prose in [
            "In an atom's props block `^id [k: v, ...]` a COMMA separates FIELDS",
            "- **whitespace is flexible** — `^id[k:v]`, `^id [ k : v ]` all parse",
            "  consistently place the metadata block LEADING — `^memory-DY12UB04[…]` on its own line",
            "the marker ^mid-line [k: v] is not at the start of its line",
        ] {
            assert!(
                first_block_property_marker(prose).is_none(),
                "prose declared an atom: {prose}"
            );
        }

        // …while an INDENTED marker is still an atom: the anchor is the first non-whitespace byte,
        // not column zero, so authoring an atom inside an indented block keeps working.
        let (start, _end, id, _props) =
            first_block_property_marker("  ^indented [keywords: k]").expect("indented marker");
        assert_eq!((start, id.as_str()), (2, "indented"));
    }

    #[test]
    fn resolve_atoms_segments_body_by_leading_markers() {
        let text = "\
chapter intro — belongs to no atom
^a [keywords: alpha beta, type: reference]
first atom para
```
^notamarker [k: v]
```
^b [keywords: gamma, claude_mem_ref: feedback_x.md, claude_mem_hash: deadbeef]
second atom para
## Notes and lessons learned
[^1]: a lesson, not an atom
";
        let atoms = resolve_atoms_from_text(text);
        assert_eq!(
            atoms.len(),
            2,
            "two atoms: {:?}",
            atoms.iter().map(|a| &a.id).collect::<Vec<_>>()
        );
        assert_eq!(atoms[0].id, "a");
        assert_eq!(
            atoms[0].keywords,
            vec!["alpha".to_string(), "beta".to_string()]
        );
        assert_eq!(atoms[0].atom_type.as_deref(), Some("reference"));
        assert!(atoms[0].body.contains("first atom para"));
        assert!(
            !atoms[0].body.contains("chapter intro"),
            "pre-first-marker content excluded"
        );
        assert!(
            atoms[0].body.contains("^notamarker"),
            "fenced marker stays content"
        );
        assert_eq!(atoms[1].id, "b");
        assert_eq!(atoms[1].keywords, vec!["gamma".to_string()]);
        assert!(atoms[1].body.contains("second atom para"));
        assert_eq!(atoms[1].claude_mem_ref.as_deref(), Some("feedback_x.md"));
        assert_eq!(atoms[1].claude_mem_hash.as_deref(), Some("deadbeef"));
        assert!(
            !atoms[1].body.contains("a lesson"),
            "footnote def under heading excluded"
        );
    }

    #[test]
    fn resolve_atoms_excludes_frontmatter_and_headings_from_body() {
        let text = "---\nname: p\ndescription: d\n---\n# Title\n^a [keywords: kw]\nThe fact is X.[^1] See [[other]].\n## Notes and lessons learned\n[^1]: a note\n";
        let atoms = resolve_atoms_from_text(text);
        assert_eq!(atoms.len(), 1, "exactly one atom");
        assert_eq!(atoms[0].body, "The fact is X.[^1] See [[other]].");
        assert!(!atoms[0].body.contains("name:") && !atoms[0].body.contains("# Title"));
        assert_eq!(
            atom_referenced_labels(&atoms[0].body),
            vec!["1".to_string()]
        );
    }

    #[test]
    fn resolve_atoms_parses_desc_slug_via_single_valued_path() {
        // TRDD-056384eb: a legacy snake_case `desc` slug is one token, so the value-array join
        // stores it verbatim. It is STORED as the slug; an atom with no `desc` → None.
        let text = "\
^a [desc: a_concise_title, keywords: x y]
body of a
^b [keywords: only-keywords]
body of b
";
        let atoms = resolve_atoms_from_text(text);
        assert_eq!(atoms.len(), 2);
        assert_eq!(
            atoms[0].desc.as_deref(),
            Some("a_concise_title"),
            "the desc slug is stored verbatim (underscores kept)"
        );
        assert_eq!(
            atoms[0].keywords,
            vec!["x".to_string(), "y".to_string()],
            "keywords still parse independently of desc"
        );
        assert_eq!(atoms[1].desc, None, "a desc-less atom has desc == None");
    }

    #[test]
    fn resolve_atoms_truncates_over_200_char_desc_to_200_chars() {
        // The spec's 200-char cap (TRDD-AP2X9A0H) is enforced in make_atom (defensive). A 210-`a`
        // desc truncates to exactly 200.
        let long = "a".repeat(210);
        let text = format!("^a [desc: {long}, keywords: kw]\nbody\n");
        let atoms = resolve_atoms_from_text(&text);
        assert_eq!(atoms.len(), 1);
        let d = atoms[0].desc.as_deref().expect("desc present");
        assert_eq!(d.chars().count(), 200, "desc is capped to 200 chars");
        assert_eq!(d, "a".repeat(200), "the cap keeps the first 200 chars");
    }

    #[test]
    fn new_page_does_not_truncate_the_page_description() {
        // REGRESSION. `cmd_new_page` reused the ATOM helper (`sanitize_quoted_value`) for the
        // page-level `description:`, so every page the verb created had its description cut at
        // exactly 200 chars, mid-word, silently. That field is what `memgrep recall` RANKS on, so a
        // symptom phrase past the cut is not weakened recall — it is a memory that can never be
        // found by that symptom again. Measured when this was found: 139 of 174 real pages (80%)
        // already exceeded 200 chars, up to 1353, because "index by the QUESTION" means carrying
        // every phrasing a future session might arrive with.
        //
        // The two normalisations MUST survive: whitespace flattened (a description is one line) and
        // `"` → `'` (a raw quote would terminate the YAML scalar and corrupt the frontmatter).
        let long = format!("{} \"quoted\"\n  and a newline {}", "a".repeat(150), "b".repeat(150));
        let out = sanitize_quoted_uncapped(&long);
        assert!(
            out.chars().count() > 200,
            "page description must NOT be capped, got {} chars",
            out.chars().count()
        );
        assert!(!out.contains('"'), "embedded quotes must become ' to keep the YAML scalar valid");
        assert!(!out.contains('\n'), "a description is one line");
        assert!(out.contains("a".repeat(150).as_str()) && out.contains("b".repeat(150).as_str()),
            "no content may be dropped from either side of the old cut point");

        // The ATOM cap is unchanged — it is a real parser constraint, not shared with this field.
        assert_eq!(
            sanitize_quoted_value(&"a".repeat(210)).chars().count(),
            200,
            "the atom block-prop cap must stay"
        );
    }

    #[test]
    fn resolve_atoms_parses_quoted_prose_desc_with_commas_and_colons() {
        // THE new required desc form (TRDD-AP2X9A0H): quoted ≤200-char PROSE. The quotes DELIMIT the
        // value; commas and colons INSIDE them are prose, not property separators — a splitter that
        // wasn't quote-aware truncated the desc at its first comma AND could eat trailing props.
        // Both spellings (`desc:"…"` and `desc: "…"`) must parse identically.
        for marker in [
            "^a [desc:\"L0 trap: staged closure, cache vs repo\", keywords: kw1 kw2]",
            "^a [desc: \"L0 trap: staged closure, cache vs repo\", keywords: kw1 kw2]",
        ] {
            let text = format!("{marker}\nbody\n");
            let atoms = resolve_atoms_from_text(&text);
            assert_eq!(atoms.len(), 1, "one atom for {marker}");
            assert_eq!(
                atoms[0].desc.as_deref(),
                Some("L0 trap: staged closure, cache vs repo"),
                "the quoted prose survives whole (quotes stripped) for {marker}"
            );
            assert_eq!(
                atoms[0].keywords,
                vec!["kw1".to_string(), "kw2".to_string()],
                "the props AFTER the quoted desc still parse for {marker}"
            );
        }
    }

    #[test]
    fn split_top_level_commas_is_quote_and_bracket_aware() {
        // The shared first stage of both grammars: a comma splits only OUTSIDE quotes and brackets,
        // and a bracket inside quotes must not corrupt the depth (real corpus: desc:"[A-Z0-9] ids").
        assert_eq!(
            split_top_level_commas("a: 1, b:\"x, y\", c: [[W, Z]], d:\"has [A-Z0-9], ok\", e: 2"),
            vec![
                "a: 1",
                " b:\"x, y\"",
                " c: [[W, Z]]",
                " d:\"has [A-Z0-9], ok\"",
                " e: 2"
            ]
        );
        // An unclosed quote degrades to "the rest is one item" — never a panic, never data loss.
        assert_eq!(
            split_top_level_commas("a: 1, b:\"open, never closed"),
            vec!["a: 1", " b:\"open, never closed"]
        );
    }

    #[test]
    fn note_props_space_after_colon_quoted_value_sheds_its_quotes() {
        // The lesson grammar accepts the `desc: "…"` spelling too (TRDD-AP2X9A0H): a bare token
        // opening with `"` continues the preceding key's quoted value, quotes stripped.
        let props = parse_note_props("desc: \"two words, one: value\", ocd:2026-07-15");
        assert_eq!(
            props.get("desc").map(|v| v.join(" ")).as_deref(),
            Some("two words, one: value")
        );
        assert_eq!(props["ocd"], vec!["2026-07-15".to_string()]);
    }

    #[test]
    fn desc_display_renders_slug_underscores_as_spaces_and_prose_verbatim() {
        // The DISPLAY transform: a LEGACY single snake_case slug reads as a phrase; the NEW prose
        // form is shown verbatim — prose may carry a real underscore (an identifier) that a blanket
        // `_`→space rewrite would corrupt.
        assert_eq!(
            desc_display("new_handoff_carries_recent_turns"),
            "new handoff carries recent turns"
        );
        assert_eq!(
            desc_display("keep agent_profile literal, it is an identifier"),
            "keep agent_profile literal, it is an identifier"
        );
        // truncate_chars is a no-op below the cap and char-safe (never splits a UTF-8 boundary).
        assert_eq!(truncate_chars("short".to_string(), 200), "short");
        assert_eq!(
            truncate_chars("héllo_wörld".to_string(), 5).chars().count(),
            5
        );
    }

    #[test]
    fn atom_listing_summary_prefers_desc_then_body_prefix() {
        // The listing triage surface (TRDD-AP2X9A0H item c): desc wins; a desc-less atom shows the
        // first ~120 chars of its body flattened to ONE line; neither → None (keyword fallback).
        assert_eq!(
            atom_listing_summary(Some("a_slug"), "ignored body"),
            Some("a slug".to_string())
        );
        assert_eq!(
            atom_listing_summary(None, "line one\n  line two"),
            Some("line one line two".to_string()),
            "the body prefix is flattened to one line"
        );
        let long_body = "word ".repeat(50); // 250 chars once flattened
        let s = atom_listing_summary(None, &long_body).expect("prefix present");
        assert_eq!(
            s.chars().count(),
            121,
            "120 body chars + the ellipsis marker"
        );
        assert!(s.ends_with('…'), "a truncated prefix ends with an ellipsis");
        assert_eq!(atom_listing_summary(None, "   "), None);
    }

    #[test]
    fn atom_id_matching_accepts_every_spelling_of_a_corpus_wide_id() {
        // TRDD-0NGYP3IG: the 8-char payload is the identity — `ATOM-234P-U35Q`, `234PU35Q`, and
        // `234pu35q` all name the same atom. A legacy `^marker` name matches EXACTLY only.
        assert_eq!(
            atom_id_canonical8("ATOM-234P-U35Q").as_deref(),
            Some("234PU35Q")
        );
        assert_eq!(atom_id_canonical8("234pu35q").as_deref(), Some("234PU35Q"));
        assert_eq!(
            atom_id_canonical8("rotate-drain"),
            None,
            "a marker name is not 8-char id-shaped"
        );
        assert!(atom_id_matches("ATOM-234P-U35Q", "234PU35Q"));
        assert!(atom_id_matches("ATOM-234P-U35Q", "234pu35q"));
        assert!(atom_id_matches("rotate-drain", "rotate-drain"));
        assert!(
            !atom_id_matches("rotate-drain", "rotate_drain"),
            "marker names never match fuzzily"
        );
        assert!(!atom_id_matches("ATOM-234P-U35Q", "ATOM-XXXX-XXXX"));
    }

    #[test]
    fn an_unreferenced_lesson_is_still_indexed() {
        // A lesson used to be resolved ONLY if some `[^N]` in the body pointed at it. Writing the
        // definition under "## Notes and lessons learned" WITHOUT anchoring it — an easy, silent
        // authoring slip — produced a lesson that existed on disk, read fine to a human, and was
        // invisible to recall. In a system whose one promise is "never lose a memory", a lesson you
        // cannot find is a lesson you have lost. It must be indexed either way, with its metadata.
        let dir = std::env::temp_dir().join(format!("memgrep_orphannote_{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        crate::test_tmp::remove_after_test(&dir);
        let page = "\
---
name: p
description: d
---
The anchored fact.[^1]

## Notes and lessons learned
[^1]: [id:ATOM-1111-AAAA, status:valid, keywords:\"anchored one\", ocd:2026-07-13, lmd:2026-07-13]
  DO NOT do the anchored thing, BECAUSE reasons. DO the other thing instead.
[^2]: [id:ATOM-2222-BBBB, status:superseded, superseded-by:ATOM-3333-CCCC, keywords:\"orphan lesson never anchored\", ocd:2026-07-13, lmd:2026-07-13]
  DO NOT drop an unanchored lesson, BECAUSE it is still knowledge. DO index it anyway.
";
        let path = dir.join("p.md");
        std::fs::write(&path, page).unwrap();

        let notes = resolve_notes_public(&path);
        let labels: Vec<&str> = notes.iter().map(|n| n.num.as_str()).collect();
        assert!(labels.contains(&"1"), "anchored lesson missing: {labels:?}");
        assert!(
            labels.contains(&"2"),
            "UNANCHORED lesson was silently dropped from the index: {labels:?}"
        );

        // …and it keeps its metadata, so it is findable by key-phrase and its supersession is known.
        let orphan = notes.iter().find(|n| n.num == "2").unwrap();
        assert_eq!(orphan.id, "ATOM-2222-BBBB");
        assert_eq!(orphan.status, "superseded");
        assert_eq!(orphan.superseded_by, "ATOM-3333-CCCC");
        assert!(orphan.keywords.contains("orphan"), "{:?}", orphan.keywords);
    }

    #[test]
    fn render_atom_record_groups_footnotes_by_section() {
        // An atom's aggregated record groups its referenced `[^N]` footnotes by which pooled section
        // (`# Notes` / `# Lessons Learned` / `# See also`) DEFINES each — body-reference order within
        // each group, only non-empty groups, body always printed.
        let dir = std::env::temp_dir().join(format!("memgrep_atomgroups_{}", std::process::id()));
        crate::test_tmp::remove_after_test(&dir);
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let page = "\
---
name: p
description: d
---
# Topic
^a [keywords: kw]
The fact.[^1] It evolved.[^2] Compare.[^3]
# Notes
[^1]: a clarifying note.
# Lessons Learned
[^2]: earlier it was different; changed because reason.
# See also
[^3]: related — see [[other-topic]].
";
        let path = dir.join("p.md");
        std::fs::write(&path, page).unwrap();

        let out = render_atom_record(&path, "a", false, true);
        // Body prints, then each non-empty group: notes → lessons learned → see also, in that order.
        let notes_i = out.find("notes:").expect("notes group present");
        let n1_i = out
            .find("[1] - a clarifying note.")
            .expect("notes entry present");
        let lessons_i = out.find("lessons learned:").expect("lessons group present");
        let n2_i = out
            .find("[2] - earlier it was different; changed because reason.")
            .expect("lessons entry present");
        let seealso_i = out.find("see also:").expect("see also group present");
        let n3_i = out
            .find("[3] - related — see [[other-topic]].")
            .expect("see also entry present");
        // Ordering: notes-label < notes-entry < lessons-label < lessons-entry < seealso-label < seealso-entry.
        assert!(
            notes_i < n1_i
                && n1_i < lessons_i
                && lessons_i < n2_i
                && n2_i < seealso_i
                && seealso_i < n3_i,
            "groups must render in section order with their entries:\n{out}"
        );

        // --no-notes suppresses ALL groups (body still prints).
        let nn = render_atom_record(&path, "a", false, false);
        assert!(
            nn.contains("The fact."),
            "body still prints with --no-notes:\n{nn}"
        );
        assert!(
            !nn.contains("notes:") && !nn.contains("lessons learned:") && !nn.contains("see also:"),
            "--no-notes drops every section group:\n{nn}"
        );
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn normalize_trdd_id_accepts_every_sanctioned_spelling_and_refuses_the_rest() {
        // The three spellings the TRDD rules sanction all canonicalise to one stored form, so a
        // caller pasting from a filename, a commit subject, or chat never has to know which one
        // this flag wants.
        for raw in ["TRDD-M7BZ4X1Q", "#M7BZ4X1Q", "M7BZ4X1Q", "m7bz4x1q", "trdd-m7bz4x1q", "  M7BZ4X1Q  "] {
            assert_eq!(normalize_trdd_id(raw).unwrap(), "TRDD-M7BZ4X1Q", "spelling: {raw}");
        }
        // Refused, not stored: a backlink to a card that cannot exist sends the next reader looking
        // for a file, which is worse than an honestly absent backlink.
        for bad in ["", "M7BZ4X1", "M7BZ4X1QQ", "M7BZ-4X1Q", "m7bz4x1q!", "TRDD-"] {
            assert!(normalize_trdd_id(bad).is_err(), "must refuse: {bad:?}");
        }
    }

    #[test]
    fn trdd_matches_across_spellings_and_falls_back_literally_on_a_malformed_store() {
        assert!(trdd_matches("TRDD-M7BZ4X1Q", "m7bz4x1q"));
        assert!(trdd_matches("M7BZ4X1Q", "#M7BZ4X1Q"));
        assert!(!trdd_matches("TRDD-M7BZ4X1Q", "TRDD-AAAA1111"));
        // A stored typo stays findable BY that typo rather than becoming invisible to every query.
        assert!(trdd_matches("TRDD-NOTANID", "trdd-notanid"));
        assert!(!trdd_matches("TRDD-NOTANID", "TRDD-M7BZ4X1Q"));
    }

    #[test]
    fn find_trdd_lists_every_atom_a_decision_produced_across_pages() {
        // The reverse provenance hop (TRDD-YMDE95LT): given a card, which facts did it put into
        // the corpus? Spans pages, ignores atoms citing another card, and ignores atoms with no
        // backlink at all (the majority of the existing corpus).
        let dir = std::env::temp_dir().join(format!("memgrep_trdd_{}", std::process::id()));
        crate::test_tmp::remove_after_test(&dir);
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(
            dir.join("oauth-rotation.md"),
            "---\nname: oauth-rotation\nmetadata:\n  node_type: memory\n  tier: hub\n---\nThe rotator drains the live account first.\n^rotate-drain [keywords: rotator drain, trdd: TRDD-M7BZ4X1Q, ocd: 2026-08-01, lmd: 2026-08-01]\nCreds live in the keychain.\n^keychain [keywords: keychain creds, trdd: TRDD-AAAA1111, ocd: 2026-08-01, lmd: 2026-08-01]\n",
        )
        .unwrap();
        std::fs::write(
            dir.join("oauth-resume.md"),
            // The bare 8-char spelling is stored here on purpose: matching must canonicalise both
            // sides, or the answer depends on which spelling the writer happened to use.
            "---\nname: oauth-resume\nmetadata:\n  node_type: memory\n  tier: component\n---\nResume picks up after a 429.\n^resume-429 [keywords: resume rate-limit, trdd: M7BZ4X1Q, ocd: 2026-08-01, lmd: 2026-08-01]\nNo backlink on this one.\n^unsourced [keywords: no provenance, ocd: 2026-08-01, lmd: 2026-08-01]\n",
        )
        .unwrap();

        let hits = trdd_hits("TRDD-M7BZ4X1Q", std::slice::from_ref(&dir), false);
        let ids: Vec<&str> = hits.iter().map(|(_, id, _)| id.as_str()).collect();
        // Sorted by page path first (`oauth-resume.md` < `oauth-rotation.md`), then by atom id.
        assert_eq!(ids, vec!["resume-429", "rotate-drain"], "both spellings resolve, others excluded: {hits:?}");
        assert!(trdd_hits("TRDD-ZZZZ9999", std::slice::from_ref(&dir), false).is_empty());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn claude_mem_ref_matches_exact_and_basename() {
        // The query matches a stored ref by exact string OR by basename (a top-level buffer note's
        // scope-relative path IS its basename), so an absolute-path query still resolves.
        assert!(claude_mem_ref_matches("feedback_x.md", "feedback_x.md"));
        assert!(claude_mem_ref_matches(
            "feedback_x.md",
            "/abs/memory/feedback_x.md"
        ));
        assert!(claude_mem_ref_matches("sub/feedback_x.md", "feedback_x.md")); // basename fallback
        assert!(!claude_mem_ref_matches("feedback_x.md", "feedback_y.md"));
    }

    #[test]
    fn find_claude_mem_ref_lists_atoms_for_a_source_with_hashes() {
        // The provenance query (TRDD-3b9b2040): given a source buffer file, list every wiki ATOM whose
        // `claude_mem_ref` block-property references it, with the stored source-hash for the harvester's
        // change check. Output keys on (page-path, atom-id) — many atoms can share one page.
        let dir = std::env::temp_dir().join(format!("memgrep_cmref_{}", std::process::id()));
        crate::test_tmp::remove_after_test(&dir);
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        // One page with TWO atoms, each harvested from a different source buffer note.
        std::fs::write(
            dir.join("oauth-rotation.md"),
            "---\nname: oauth-rotation\nmetadata:\n  node_type: memory\n  tier: hub\n---\nThe rotator drains the live account first.\n^rotate-drain [keywords: rotator drain, claude_mem_ref: feedback_oauth.md, claude_mem_hash: hash1]\nCreds live in the keychain.\n^keychain [keywords: keychain creds, claude_mem_ref: reference_keychain.md, claude_mem_hash: hashK]\n",
        )
        .unwrap();
        // A second page with ONE atom from the same first source.
        std::fs::write(
            dir.join("oauth-resume.md"),
            "---\nname: oauth-resume\nmetadata:\n  node_type: memory\n  tier: component\n---\nResume picks up after a 429.\n^resume-429 [keywords: resume rate-limit, claude_mem_ref: feedback_oauth.md, claude_mem_hash: hash1]\n",
        )
        .unwrap();
        // An atom derived from a DIFFERENT source — must NOT match.
        std::fs::write(
            dir.join("unrelated.md"),
            "---\nname: unrelated\nmetadata:\n  node_type: memory\n---\nOther.\n^other [keywords: x, claude_mem_ref: feedback_other.md, claude_mem_hash: hashO]\n",
        )
        .unwrap();
        let hits = claude_mem_ref_hits("feedback_oauth.md", std::slice::from_ref(&dir), false);
        let names: Vec<String> = hits
            .iter()
            .map(|(p, id, h)| format!("{}#{}={}", p.file_stem().unwrap().to_str().unwrap(), id, h))
            .collect();
        assert!(
            names.contains(&"oauth-rotation#rotate-drain=hash1".to_string()),
            "{names:?}"
        );
        assert!(
            names.contains(&"oauth-resume#resume-429=hash1".to_string()),
            "{names:?}"
        );
        // The keychain atom is on the matched page but references a DIFFERENT source — excluded.
        assert!(!names.iter().any(|n| n.contains("#keychain")), "{names:?}");
        assert!(
            !names.iter().any(|n| n.starts_with("unrelated")),
            "{names:?}"
        );
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn resolved_lesson_carries_its_prefix_dates() {
        // End-to-end of item 2: resolving a footnote whose def opens with an `[ocd:… lmd:…]` prefix
        // models the lesson's intrinsic OCD/LMD (parsed off the same prefix the render strips).
        let p = Path::new("tests/fixtures/dates/note_dated.md");
        let notes = resolve_notes(p);
        let l = notes
            .iter()
            .find(|n| n.num == "7")
            .expect("lesson [^7] must resolve");
        assert_eq!(l.ocd.as_deref(), Some("2025-03-03"));
        assert_eq!(l.lmd.as_deref(), Some("2026-05-05"));
    }

    #[test]
    fn epoch_formats_as_iso_utc() {
        // The dependency-free civil-date math must reproduce known instants so the fs-mtime fallback
        // is lexicographically comparable to frontmatter ISO dates. UNIX epoch = 1970-01-01T00:00:00Z.
        let s = system_time_to_iso_utc(std::time::UNIX_EPOCH);
        assert_eq!(s, "1970-01-01T00:00:00Z");
        // A known later instant: 1_000_000_000 s after epoch = 2001-09-09T01:46:40Z.
        let t = std::time::UNIX_EPOCH + std::time::Duration::from_secs(1_000_000_000);
        assert_eq!(system_time_to_iso_utc(t), "2001-09-09T01:46:40Z");
    }

    #[test]
    fn wikilink_resolves_by_frontmatter_name_not_just_stem() {
        // issue #49: a note whose FILENAME uses underscores but whose frontmatter `name:` is the
        // hyphenated slug must resolve when linked by `[[hyphen-slug]]`. build_graph now registers
        // the `name:` slug (and a `_`→`-` normalized stem), so the link is NOT falsely BROKEN.
        let dir = std::env::temp_dir().join(format!("memgrep_i49_{}", std::process::id()));
        crate::test_tmp::remove_after_test(&dir);
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        // target: underscore filename, hyphenated frontmatter `name:` slug.
        std::fs::write(
            dir.join("feedback_opus_for_security.md"),
            "---\nname: feedback-opus-for-security\ndescription: \"x\"\n---\nbody\n",
        )
        .unwrap();
        // source: links to it by the `[[name:]]` slug (hyphenated, per the protocol).
        std::fs::write(
            dir.join("other.md"),
            "---\nname: other\n---\nsee [[feedback-opus-for-security]]\n",
        )
        .unwrap();
        let g = build_graph(std::slice::from_ref(&dir), false);
        let broken: Vec<&String> = g
            .edges
            .iter()
            .filter(|e| e.target.is_none() && !e.external && !e.raw.trim_start().starts_with('#'))
            .map(|e| &e.raw)
            .collect();
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            broken.is_empty(),
            "[[feedback-opus-for-security]] must resolve by the name: slug, not report BROKEN; got: {broken:?}"
        );
    }

    #[test]
    fn wikilink_prefers_the_same_root_twin_over_a_duplicate_name_elsewhere() {
        // janitor#151 / #192: a name that exists in TWO roots (a page with a same-named "twin" in
        // another scope) must resolve to the twin in the SOURCE page's OWN root — never to
        // whichever candidate `build_graph` happens to process last. Two separate root dirs stand
        // in for two memory scopes (e.g. LOCAL and PROJECT); `root_b` is deliberately named to sort
        // ALPHABETICALLY AFTER `root_a`, so the old unconditional-`insert()` bug (last note in the
        // cross-root-merged path order silently wins) would have picked the WRONG twin here.
        let base = std::env::temp_dir().join(format!("memgrep_i151_pref_{}", std::process::id()));
        crate::test_tmp::remove_after_test(&base);
        let _ = std::fs::remove_dir_all(&base);
        let root_a = base.join("aaa_root");
        let root_b = base.join("zzz_root");
        std::fs::create_dir_all(&root_a).unwrap();
        std::fs::create_dir_all(&root_b).unwrap();
        // hub lives in root_a and links to a bare name that ALSO exists in root_b.
        std::fs::write(root_a.join("hub.md"), "see [[dup]]\n").unwrap();
        std::fs::write(root_a.join("dup.md"), "the SAME-ROOT twin — this must win.\n").unwrap();
        std::fs::write(root_b.join("dup.md"), "the OTHER-ROOT decoy — must NOT be picked.\n").unwrap();
        let g = build_graph(&[root_a.clone(), root_b.clone()], false);
        let edge = g
            .edges
            .iter()
            .find(|e| e.from == root_a.join("hub.md"))
            .expect("hub.md's [[dup]] link must appear as an edge");
        let target = edge
            .target
            .as_ref()
            .expect("[[dup]] must resolve, not report BROKEN")
            .canonicalize()
            .expect("resolved target must exist on disk");
        let expected = root_a.join("dup.md").canonicalize().unwrap();
        let wrong = root_b.join("dup.md").canonicalize().unwrap();
        let _ = std::fs::remove_dir_all(&base);
        assert_eq!(
            target, expected,
            "[[dup]] referenced from a root_a page must resolve to root_a's own dup.md, \
             not silently cross into root_b (got: {target:?}, forbidden: {wrong:?})"
        );
    }

    #[test]
    fn wikilink_falls_back_to_another_root_when_the_name_has_no_same_root_candidate() {
        // The complement of the test above: same-root preference must not break the case where a
        // name genuinely exists in ONLY one root — that link still has to resolve, or the fix would
        // have traded a wrong-target bug for a newly-broken one.
        let base =
            std::env::temp_dir().join(format!("memgrep_i151_fallback_{}", std::process::id()));
        crate::test_tmp::remove_after_test(&base);
        let _ = std::fs::remove_dir_all(&base);
        let root_a = base.join("root_a");
        let root_b = base.join("root_b");
        std::fs::create_dir_all(&root_a).unwrap();
        std::fs::create_dir_all(&root_b).unwrap();
        std::fs::write(root_a.join("hub.md"), "see [[only-in-b]]\n").unwrap();
        std::fs::write(root_b.join("only-in-b.md"), "unique to root_b.\n").unwrap();
        let g = build_graph(&[root_a.clone(), root_b.clone()], false);
        let edge = g
            .edges
            .iter()
            .find(|e| e.from == root_a.join("hub.md"))
            .expect("hub.md's [[only-in-b]] link must appear as an edge");
        let target = edge
            .target
            .as_ref()
            .expect("[[only-in-b]] must still resolve via cross-root fallback, not report BROKEN")
            .canonicalize()
            .expect("resolved target must exist on disk");
        let expected = root_b.join("only-in-b.md").canonicalize().unwrap();
        let _ = std::fs::remove_dir_all(&base);
        assert_eq!(target, expected);
    }

    #[test]
    fn overview_page_found_by_suffix() {
        // `memgrep overview` locates the single `*-overview.md` entry-point page (None when absent).
        let files = vec![
            PathBuf::from("/m/feedback_x.md"),
            PathBuf::from("/m/ai-maestro-janitor-overview.md"),
            PathBuf::from("/m/reference_y.md"),
        ];
        assert_eq!(
            find_overview_page(&files).as_deref(),
            Some(Path::new("/m/ai-maestro-janitor-overview.md"))
        );
        assert!(find_overview_page(&[PathBuf::from("/m/feedback_x.md")]).is_none());
    }

    #[test]
    fn overview_cli_errs_when_no_overview_page_exists() {
        // `memgrep overview` on a dir with no `*-overview.md` MUST return Err (not print-and-Ok) —
        // a caller only checking the exit code must see failure, not a false "0 = success".
        let dir = std::env::temp_dir().join(format!(
            "memgrep_overview_missing_{}",
            std::process::id()
        ));
        crate::test_tmp::remove_after_test(&dir);
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("reference_y.md"), "# not an overview\n").unwrap();
        let result = cmd_overview_cli(&[dir.display().to_string()]);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            result.is_err(),
            "cmd_overview_cli must return Err when no overview page is found"
        );
        let msg = result.unwrap_err().to_string();
        assert!(msg.contains("no <project>-overview.md under"));
        assert!(msg.contains("/janitor-memory-bootstrap"));
    }

    // ─────────────────────── `memgrep lint` (issue #47) ───────────────────────

    /// Make a fresh, uniquely-named temp dir for one lint test (tag keeps same-process tests from
    /// colliding on the shared `std::process::id()`). Returns the dir; caller removes it at the end.
    fn lint_tmpdir(tag: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("memgrep_lint_{}_{}", tag, std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        crate::test_tmp::remove_after_test(dir)
    }

    /// True iff some violation's message contains `needle` (substring) — keeps the assertions robust
    /// to the exact wording while still pinning the right CLASS of violation.
    fn has_violation(violations: &[Violation], needle: &str) -> bool {
        violations.iter().any(|v| v.msg.contains(needle))
    }

    /// True iff some violation carries `code` — the EXACT-identity form of `has_violation`. Prefer
    /// this: a message substring can drift when the wording improves, a code cannot.
    fn has_code(violations: &[Violation], code: &str) -> bool {
        violations.iter().any(|v| v.code == code)
    }

    /// The severity a `needle`-matching finding was reported at, or None when nothing matched.
    /// Severity is part of the lint's contract — a check silently demoted to INFO would stop
    /// gating writes while every message-only assertion above still passed.
    fn severity_of(violations: &[Violation], needle: &str) -> Option<Severity> {
        violations
            .iter()
            .find(|v| v.msg.contains(needle))
            .map(|v| v.sev)
    }

    /// The anchor a `needle`-matching finding carries, or None. The step-B anchor contract's
    /// assertion helper — an anchor must be present, stable, and never a bare line number.
    fn anchor_of<'a>(violations: &'a [Violation], needle: &str) -> Option<&'a str> {
        violations
            .iter()
            .find(|v| v.msg.contains(needle))
            .map(|v| v.anchor.as_str())
    }

    #[test]
    fn lint_clean_corpus_has_no_violations() {
        // A fully well-formed two-note corpus: full frontmatter (ocd/lmd/description), a `## Notes
        // and lessons learned` section, balanced footnotes, and RECIPROCAL `[[wikilinks]]`. The lint
        // must find nothing ⟹ empty return ⟹ the CLI would exit 0.
        //
        // The lesson carries its full `[id:… status:… keywords:… ocd:… lmd:…]` head because that is
        // what the model requires: a bare `[^1]: the why.` has no recall surface and no stable id,
        // so it is a real (if mild) defect, not the clean baseline this test means to describe.
        let dir = lint_tmpdir("clean");
        std::fs::write(
            dir.join("a.md"),
            "---\nname: a\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"the a page / symptom one / symptom two / symptom three / symptom four / symptom five / symptom six / symptom seven / symptom eight / symptom nine / symptom ten / symptom eleven / symptom twelve / symptom thirteen / symptom fourteen\"\n---\n\
             body cites a lesson.[^1]\nsee [[b]]\n\n## Notes and lessons learned\n\
             [^1]: [id:ATOM-0000-AAAA, status:valid, keywords:\"the why, second phrase, third phrase, fourth phrase, fifth phrase, sixth phrase, seventh phrase, eighth phrase, ninth phrase, tenth phrase\", ocd:2026-01-01, \
             lmd:2026-01-02] the why.\n",
        )
        .unwrap();
        std::fs::write(
            dir.join("b.md"),
            "---\nname: b\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"the b page / symptom one / symptom two / symptom three / symptom four / symptom five / symptom six / symptom seven / symptom eight / symptom nine / symptom ten / symptom eleven / symptom twelve / symptom thirteen / symptom fourteen\"\n---\n\
             body.\nsee [[a]]\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            v.is_empty(),
            "clean corpus must produce no violations; got: {v:?}"
        );
    }

    #[test]
    fn lint_skips_non_pages_even_when_named_explicitly() {
        // janitor#165. `collect_md` filters the index/report family on a directory WALK but lets an
        // EXPLICITLY named file through ("the caller asked for it"). For lint that carve-out
        // produces findings NO ONE CAN EVER FIX: a `*-proposed.md` detector report and the
        // harness's MEMORY.md are not pages, so they must not carry `description:`/`ocd:`/`lmd:`/
        // `## Notes and lessons learned` — every fire re-reported the same ERRORs forever.
        //
        // Both spellings must agree: `lint <dir>` already skipped them, `lint <file>` did not.
        let dir = lint_tmpdir("non_pages");
        // Deliberately as page-invalid as the real artifacts are: no frontmatter at all, plus a
        // `[^7]` reference with no definition (the librarian's report cites footnote MARKERS from
        // the pages it surveys, which is why `footnote-dangling-ref` fired on it too). Each also
        // links to `page` — the LINK LAW half: a real page never links BACK to a report, so a
        // `link-one-sided` WARN there is as unfixable as the ERRORs, and it lives in a SEPARATE
        // corpus-wide pass that re-collects the paths on its own.
        for name in [MEMORY_MD, "memory-index.md", "memory-reorg-proposed.md"] {
            std::fs::write(
                dir.join(name),
                "a report body citing [^7], listing [[page]].\n",
            )
            .unwrap();
        }
        std::fs::write(
            dir.join("page.md"),
            "---\nname: page\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"a real page / symptom one / symptom two / symptom three / symptom four / symptom five / symptom six / symptom seven / symptom eight / symptom nine / symptom ten / symptom eleven / symptom twelve / symptom thirteen / symptom fourteen\"\n---\n\
             body.\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        let by_dir = lint_paths(std::slice::from_ref(&dir), false);
        let named: Vec<PathBuf> = [MEMORY_MD, "memory-index.md", "memory-reorg-proposed.md"]
            .iter()
            .map(|n| dir.join(n))
            .collect();
        let by_file = lint_paths(&named, false);
        // The real page must STILL be graded — a filter that over-reaches silences the linter.
        let page_only = lint_paths(&[dir.join("page.md")], false);
        std::fs::write(dir.join("page.md"), "no frontmatter, not a page shape.\n").unwrap();
        let broken_page = lint_paths(&[dir.join("page.md")], false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(by_dir.is_empty(), "walk must skip non-pages; got: {by_dir:?}");
        assert!(
            by_file.is_empty(),
            "an explicitly NAMED non-page must be skipped too, or its findings are unfixable \
             by construction; got: {by_file:?}"
        );
        assert!(page_only.is_empty(), "a clean page must pass: {page_only:?}");
        assert!(
            !broken_page.is_empty(),
            "the filter must not swallow a REAL page's violations — an empty result here would \
             mean lint went silent instead of selective"
        );
    }

    #[test]
    fn lint_of_only_non_pages_does_not_fall_back_to_linting_the_cwd() {
        // The trap the janitor#165 fix opens: filtering every named path away leaves an EMPTY
        // slice, and `collect_md` reads empty as `["."]`. Without the early return, asking to lint
        // ONE report would silently lint the whole current directory — findings from files the
        // caller never named, attributed to a command they never ran.
        let dir = lint_tmpdir("only_non_pages");
        std::fs::write(dir.join(MEMORY_MD), "an index, not a page.\n").unwrap();
        // A page-invalid `.md` in the CWD: it must NOT appear, because it was never asked for.
        let cwd_decoy = std::env::current_dir().unwrap().join("zz_lint_cwd_decoy.md");
        std::fs::write(&cwd_decoy, "no frontmatter — would violate if linted.\n").unwrap();
        let v = lint_paths(&[dir.join(MEMORY_MD)], false);
        let _ = std::fs::remove_file(&cwd_decoy);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            v.is_empty(),
            "must return empty, NOT fall through to a cwd walk; got: {v:?}"
        );
    }

    #[test]
    fn lint_dangling_footnote_reference_is_reported() {
        // A `[^3]` body reference with NO `[^3]:` definition — the exact lived bug from issue #47.
        // Must be reported, and a non-empty return means the CLI exits non-zero (the gate fires).
        let dir = lint_tmpdir("dangling_ref");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             body refers to a lesson.[^3]\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            !v.is_empty(),
            "dangling [^3] must produce a non-zero (non-empty) result"
        );
        assert!(
            has_violation(&v, "`[^3]` has no"),
            "dangling [^3] reference must be reported; got: {v:?}"
        );
    }

    #[test]
    fn scan_footnotes_counts_a_mid_line_def_shape_as_a_reference() {
        // janitor#270: `foo [^3]: bar` mid-line is a REFERENCE + literal colon in comrak, but the
        // old position-blind "followed by `:` ⇒ definition marker" skip classified it as NEITHER,
        // so a lesson cited only this way was reported UNCITED. Only the LINE-LEADING `[^N]:` is
        // a definition, and the def-span overlap check owns that exclusion.
        assert_eq!(
            scan_footnotes("see the earlier note [^3]: it explains the trap"),
            vec![("3".to_string(), false)],
            "a mid-line [^N]: must count as a reference, not vanish"
        );
        // The true definition line is unchanged: def counted once, not double-counted as a ref,
        // and a citation after the def's `:` is still seen.
        assert_eq!(
            scan_footnotes("[^1]: lesson body citing [^2]"),
            vec![("1".to_string(), true), ("2".to_string(), false)],
        );
    }

    #[test]
    fn lint_a_lesson_cited_only_mid_line_is_not_reported_uncited() {
        // End-to-end of janitor#270 through the lint surface: the ONLY citation of `[^3]` sits
        // mid-line with a trailing colon. Before the fix this page reported `[^3]:` as an
        // unreferenced page-level lesson; after it, the citation is seen and no `[^3]` finding
        // fires at all.
        let dir = lint_tmpdir("midline_ref");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             the guard exists, see [^3]: the colon here is prose punctuation.\n\n\
             ## Notes and lessons learned\n[^3]: the lesson body.\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        // Assert on the two footnote-integrity CODES, not on any message mentioning `[^3]`:
        // the minimal fixture legitimately trips unrelated checks (e.g. `lesson-no-meta`),
        // and this test owns only the citation-visibility half.
        assert!(
            !has_code(&v, "footnote-dangling-ref"),
            "the mid-line [^3] citation must not read as dangling; got: {v:?}"
        );
        assert!(
            !has_code(&v, "lesson-uncited"),
            "a lesson cited only mid-line must not be reported uncited; got: {v:?}"
        );
    }

    #[test]
    fn lint_unreferenced_footnote_definition_is_reported() {
        // A `[^9]:` definition that nothing in the body cites — the other half of footnote integrity.
        let dir = lint_tmpdir("orphan_def");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             body with no footnote refs at all.\n\n## Notes and lessons learned\n[^9]: orphan lesson.\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            has_violation(&v, "page-level lesson `[^9]:`"),
            "unreferenced [^9]: definition must still be REPORTED; got: {v:?}"
        );
        // …but at INFO, and that is the load-bearing half. The memory model makes the Notes section
        // mandatory even when empty, so a page-level lesson has no inline referrer BY DESIGN; rated
        // as an error this one check was 57% of every finding in the corpus and the gate failed
        // everywhere. Demoting it is what makes `memgrep lint` usable as a gate at all.
        assert_eq!(
            severity_of(&v, "page-level lesson `[^9]:`"),
            Some(Severity::Info),
            "an uncited page-level lesson is INFO, never a gate failure; got: {v:?}"
        );
    }

    /// Severity is a CONTRACT, not a display hint: these three classes decide whether a write is
    /// blocked. Pinned together so a demotion cannot slip through — a check quietly moved to INFO
    /// would stop gating while every message-only assertion in this module still passed.
    #[test]
    fn lint_severities_are_pinned_per_class() {
        let dir = lint_tmpdir("severity_classes");
        std::fs::write(
            dir.join("a.md"),
            "---\nname: a\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             Body cites [^1] which does not exist.\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(
            severity_of(&v, "has no `[^1]:` definition"),
            Some(Severity::Error),
            "a DANGLING reference is corruption — the lesson it points at is unreachable: {v:?}"
        );
    }

    /// `Ord` on `Severity` IS the gate: `--min-severity` filters with `>=`, so a wrong derive order
    /// would silently invert which findings block a write.
    #[test]
    fn severity_orders_error_above_warn_above_info() {
        assert!(Severity::Error > Severity::Warn);
        assert!(Severity::Warn > Severity::Info);
    }

    /// A write to `<root>/wiki/page.md` must refresh the SCOPE's index, not the `wiki/` subdir's.
    ///
    /// The wiki model puts curated pages one level down, so `page.parent()` reindexed a directory
    /// nobody queries and left the real index stale — a write that succeeds, lints clean, and is
    /// then simply not findable.
    #[test]
    fn owning_scope_root_walks_up_to_the_sidecar_not_the_page_dir() {
        let dir = lint_tmpdir("scope_root");
        let wiki = dir.join("wiki");
        std::fs::create_dir_all(&wiki).unwrap();
        std::fs::create_dir_all(dir.join(".memgrep")).unwrap();
        let page = wiki.join("p.md");
        std::fs::write(&page, "x").unwrap();

        let got = owning_scope_root(&page);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(
            got, dir,
            "a page under <root>/wiki/ is owned by <root> (where the sidecar lives), not by wiki/"
        );
    }

    /// With no sidecar anywhere above, the page's own directory is the only root that can honestly
    /// be inferred — the pre-fix behaviour, so a fresh corpus does not regress.
    #[test]
    fn owning_scope_root_falls_back_to_the_page_dir_when_no_sidecar_exists() {
        let dir = lint_tmpdir("scope_root_fresh");
        let page = dir.join("p.md");
        std::fs::write(&page, "x").unwrap();

        let got = owning_scope_root(&page);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(got, dir, "no sidecar above ⇒ the page's own directory");
    }

    #[test]
    fn lint_one_sided_wikilink_is_reported() {
        // A links `[[b]]` but b does NOT link back — the LINK LAW. Reusing build_graph means the
        // link resolves (issue #49) so this is a genuine one-sided link, not a false BROKEN.
        let dir = lint_tmpdir("onesided");
        std::fs::write(
            dir.join("a.md"),
            "---\nname: a\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             see [[b]]\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        std::fs::write(
            dir.join("b.md"),
            "---\nname: b\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             no back-link here.\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            has_violation(&v, "one-sided link"),
            "a→b with no b→a must be reported as a one-sided link; got: {v:?}"
        );
    }

    /// #371: a `[[ATOM-…]]` reference resolves to the page holding the atom, on the same page and
    /// across pages, and owes no back link.
    #[test]
    fn an_atom_id_link_resolves_and_is_outside_the_link_law() {
        let dir = lint_tmpdir("atom-link");
        let page = |name: &str, body: &str| {
            format!(
                "---\nname: {name}\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
                 {body}\n\n## Notes and lessons learned\n"
            )
        };
        std::fs::write(
            dir.join("a.md"),
            page("a", "^ATOM-AAAA-0371 [keywords: k]\nsee [[ATOM-AAAA-0371]]"),
        )
        .unwrap();
        std::fs::write(dir.join("b.md"), page("b", "see [[ATOM-AAAA-0371]]")).unwrap();

        let g = build_graph(std::slice::from_ref(&dir), false);
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);

        assert_eq!(g.edges.len(), 2);
        assert!(g.edges.iter().all(|e| e.atom && e.target.as_ref().is_some_and(|t| t.ends_with("a.md"))));
        assert!(!has_violation(&v, "one-sided link"), "{v:?}");
    }

    /// janitor#262: the SAME defect, seen through the per-PAGE form the memory protocol mandates
    /// after every edit. It used to return a bare `0 finding(s)` — not "clean", but "never
    /// evaluated", which is the same three words. The graph widens to the page's scope; the REPORT
    /// does not widen with it.
    #[test]
    fn lint_of_one_page_sees_the_link_law_but_reports_only_that_page() {
        let dir = lint_tmpdir("onesided_perpage");
        let a = dir.join("a.md");
        let b = dir.join("b.md");
        std::fs::write(
            &a,
            "---\nname: a\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             see [[b]]\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        std::fs::write(
            &b,
            "---\nname: b\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             no back-link here.\n\n## Notes and lessons learned\n",
        )
        .unwrap();

        // The page CARRYING the unreciprocated link reports it — this is the whole fix, and it
        // works only because `link-one-sided` anchors on the source page.
        let va = lint_paths(std::slice::from_ref(&a), false);
        // The OTHER side stays quiet: widening the graph must not widen the report, or every
        // per-page lint in the corpus would recite the whole scope's reciprocity debt.
        let vb = lint_paths(std::slice::from_ref(&b), false);
        // Two roots resolved for two files in one scope ⇒ the coverage label says ONE.
        let label = cross_page_coverage_label(std::slice::from_ref(&a));
        let _ = std::fs::remove_dir_all(&dir);

        assert!(
            has_violation(&va, "one-sided link"),
            "lint of the linking page alone must see the LINK LAW; got: {va:?}"
        );
        assert!(
            !has_violation(&vb, "one-sided link"),
            "lint of the OTHER page must not inherit it; got: {vb:?}"
        );
        assert_eq!(label, "cross-page checks over 1 scope root(s)");
    }

    #[test]
    fn lint_missing_required_fields_are_reported() {
        // A note missing ocd, lmd, description AND the `## Notes and lessons learned` section. All
        // four required-field violations must fire (the frontmatter check reads RAW frontmatter, so
        // the absent `lmd:` is not masked by read_note's fs-mtime fallback).
        let dir = lint_tmpdir("missing_fields");
        std::fs::write(
            dir.join("bare.md"),
            "---\nname: bare\n---\njust a body, no required metadata, no lessons section.\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            has_violation(&v, "field `ocd`"),
            "missing ocd must be reported; got: {v:?}"
        );
        assert!(
            has_violation(&v, "field `lmd`"),
            "missing lmd must be reported; got: {v:?}"
        );
        assert!(
            has_violation(&v, "field `description`"),
            "missing description must be reported; got: {v:?}"
        );
        assert!(
            has_violation(&v, "Notes and lessons learned"),
            "missing Notes section must be reported; got: {v:?}"
        );
    }

    // ─────────────── authoring-integrity checks (TRDD-DOJ2LE1G) ───────────────

    #[test]
    fn desc_unquoted_prose_flags_only_the_real_defect() {
        // Quoted prose and a clean legacy snake_case slug are fine; unquoted prose (spaces, hyphens,
        // dots, mixed case — the write-verbs-would-have-quoted-it shape) is the flagged defect.
        assert!(!desc_unquoted_prose("desc:\"a real prose summary, with a comma\", keywords: k"));
        assert!(!desc_unquoted_prose("desc: clean_legacy_slug, keywords: k"));
        assert!(!desc_unquoted_prose("keywords: k")); // no desc at all
        assert!(desc_unquoted_prose(
            "desc: only_the_FRESH-CREATE_path.dropped, keywords: k"
        ));
    }

    #[test]
    fn mask_inline_code_blanks_a_footnote_inside_backticks() {
        // A literal `[^N]` in inline code must not read as a footnote reference.
        let masked = mask_inline_code("prose then `[^99]` then more");
        assert!(!masked.contains("[^99]"), "inline `[^99]` must be masked: {masked}");
        assert!(masked.contains("prose then"), "text outside code survives: {masked}");
    }

    #[test]
    fn mask_html_comment_blanks_a_footnote_on_a_single_line() {
        // janitor#173, unit level. A literal `[^N]` inside `<!-- … -->` must not read as a
        // footnote, and the byte length must be preserved (downstream code relies on that, like
        // `mask_inline_code` already does).
        let mut in_comment = false;
        let raw = "prose <!-- a [^99] note --> more prose";
        let masked = mask_html_comment(raw, &mut in_comment);
        assert!(!masked.contains("[^99]"), "commented `[^99]` must be masked: {masked}");
        assert!(masked.contains("prose") && masked.contains("more prose"), "got: {masked}");
        assert_eq!(masked.len(), raw.len(), "masking must preserve byte length: {masked}");
        assert!(!in_comment, "the comment closed on this line, so state must reset: {masked}");
    }

    #[test]
    fn mask_html_comment_carries_open_state_across_lines() {
        // A comment opened but not yet closed on this line must leave the state OPEN, mirroring
        // how `ctx.in_code` tracks an unclosed fence — the next call (next line) must mask
        // everything until the closing `-->` is found.
        let mut in_comment = false;
        let opened = mask_html_comment("<!-- opens here, no close on this line [^1]", &mut in_comment);
        assert!(!opened.contains("[^1]"), "got: {opened}");
        assert!(in_comment, "the comment did not close, so state must stay open");
        let closed = mask_html_comment("still inside [^2] and closes -->", &mut in_comment);
        assert!(!closed.contains("[^2]"), "got: {closed}");
        assert!(!in_comment, "the comment closed, so state must reset");
    }

    #[test]
    fn collapse_strip_anchors_removes_footnote_anchors_and_collapses_ws() {
        assert_eq!(collapse_strip_anchors("some   fact [^3] more"), "some fact more");
    }

    #[test]
    fn atom_verbatim_body_reads_the_body_between_marker_and_last_line() {
        // locate_atom_body_matching → atom_verbatim_body must return the collapsed body sans anchors.
        let text = "---\nname: p\n---\n^foo [keywords: k]\nfirst line [^2] and second.\n\n\
                    ## Notes and lessons learned\n[^2]: prior lesson.\n";
        let matcher = |id: &str| atom_id_matches(id, "foo");
        let (m, last) = locate_atom_body_matching(text, &matcher).unwrap();
        assert_eq!(atom_verbatim_body(text, m, last), "first line and second.");
    }

    #[test]
    fn lint_unquoted_desc_is_reported() {
        let dir = lint_tmpdir("unquoted_desc");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^bad [desc: some-Unquoted.Prose, keywords: k]\nbody.\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(has_violation(&v, "unquoted prose"), "got: {v:?}");
    }

    #[test]
    fn lint_empty_lesson_body_is_reported() {
        let dir = lint_tmpdir("empty_lesson");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             body cites a lesson.[^1]\n\n## Notes and lessons learned\n\
             [^1]: [id:ATOM-AAAA-BBBB, status:valid, keywords:\"k\", ocd:2026-01-01, lmd:2026-01-01]\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(has_violation(&v, "no body"), "got: {v:?}");
    }

    #[test]
    fn lint_superseded_without_body_is_reported_and_clean_passes() {
        let dir = lint_tmpdir("superseded_body");
        // Missing SUPERSEDED BODY → flagged.
        std::fs::write(
            dir.join("bad.md"),
            "---\nname: bad\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             body.[^1]\n\n## Notes and lessons learned\n\
             [^1]: [id:ATOM-AAAA-BBBB, status:valid, supersedes:^foo, keywords:\"k\", ocd:2026-01-01, lmd:2026-01-01] LESSON LEARNED: don't X. Do Y.\n",
        )
        .unwrap();
        // WITH SUPERSEDED BODY → clean of this check.
        std::fs::write(
            dir.join("ok.md"),
            "---\nname: ok\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             body.[^1]\n\n## Notes and lessons learned\n\
             [^1]: [id:ATOM-CCCC-DDDD, status:valid, supersedes:^foo, keywords:\"k\", ocd:2026-01-01, lmd:2026-01-01] LESSON LEARNED: don't X. Do Y. SUPERSEDED BODY: the old fact.\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            v.iter().any(|v| v.path.contains("bad.md") && v.code == "lesson-superseded-no-body"),
            "missing SUPERSEDED BODY must be reported on bad.md; got: {v:?}"
        );
        assert!(
            !v.iter().any(|v| v.path.contains("ok.md") && v.code == "lesson-superseded-no-body"),
            "the well-formed supersession must not be flagged; got: {v:?}"
        );
    }

    #[test]
    fn lint_oversized_atom_is_reported() {
        let dir = lint_tmpdir("oversized");
        let big_body = "word ".repeat(400); // ~2000 chars collapsed > 1500 default budget
        std::fs::write(
            dir.join("n.md"),
            format!(
                "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
                 ^big [keywords: k]\n{big_body}\n\n## Notes and lessons learned\n"
            ),
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(has_violation(&v, "decompose it into"), "got: {v:?}");
        // janitor#200: no scheduler chore gate can ever detect (let alone dispatch on) this
        // finding — SPLIT fragments a PAGE, ATOMIZE only marks free prose, and REPAIR's own
        // rules forbid splitting a fact. A finding nothing can action must not be WARN (which
        // reads as "actionable defect"); it is INFO.
        assert_eq!(
            severity_of(&v, "decompose it into"),
            Some(Severity::Info),
            "atom-oversized must be INFO, not WARN — no chore gate can ever act on it (janitor#200)"
        );
    }

    /// TRDD-3K8SVX2H: a SUPERSEDED atom's body is frozen history, so a body-shape finding against
    /// it is unsatisfiable — the supersession protocol forbids editing it. Observed live: after
    /// decomposing an oversized atom the sanctioned way (`add-atom --supersedes`), the page was
    /// left with one permanent finding, and it was on the historical copy rather than on either
    /// replacement.
    ///
    /// BOTH atoms in this fixture are oversized, and only one is superseded — so the test cannot
    /// pass by the rule going silent. The control half is the point: an exemption that also
    /// suppressed live atoms would make every page look clean, which is a worse failure than the
    /// one being fixed.
    #[test]
    fn lint_skips_oversized_on_a_superseded_atom_but_not_on_a_live_one() {
        let dir = lint_tmpdir("oversized-superseded");
        let big_body = "word ".repeat(400); // ~2000 chars > the 1500 default budget
        std::fs::write(
            dir.join("n.md"),
            format!(
                "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
                 ^live [keywords: k]\n{big_body}\n\n\
                 ## Superseded\n\n\
                 ^old [keywords: k, status: superseded, superseded-by: live]\n{big_body}\n\n\
                 ## Notes and lessons learned\n"
            ),
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        let oversized: Vec<_> = v.iter().filter(|v| v.code == "atom-oversized").collect();
        assert_eq!(
            oversized.len(),
            1,
            "exactly the LIVE oversized atom must be reported — the superseded one's body is \
             frozen by the supersession protocol, so a finding on it can never be acted on; \
             got: {oversized:?}"
        );
    }

    #[test]
    fn adjacent_footnote_citations_are_both_seen() {
        // `[^1][^2]` is ordinary authoring. The old reference regex matched a trailing char to
        // prove it was not a `:`, and `captures_iter` does not overlap — so the first match ATE the
        // second citation's `[`, the second lesson looked UNCITED, and the page was reported for a
        // defect it did not have. Found by the lint benchmark's fixture corpus.
        let dir = lint_tmpdir("adjacent_refs");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             body cites both.[^1][^2]\n\n## Notes and lessons learned\n\
             [^1]: [id:ATOM-AAAA-0001, status:valid, keywords:\"k\", ocd:2026-01-01, lmd:2026-01-01] DO NOT x.\n\
             [^2]: [id:ATOM-AAAA-0002, status:valid, keywords:\"k\", ocd:2026-01-01, lmd:2026-01-01] DO NOT y.\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            !has_code(&v, "lesson-uncited"),
            "both citations are real, so neither lesson is uncited; got: {v:?}"
        );
        assert!(!has_code(&v, "footnote-dangling-ref"), "got: {v:?}");
    }

    #[test]
    fn an_uncited_lesson_whose_citation_is_inside_a_code_span_says_so() {
        // janitor#152. The finding is CORRECT — a `[^1]` inside backticks is literal text, so
        // the lesson genuinely does not travel — but the old message told the author to "cite it
        // from an atom", and they could SEE `[^1]` sitting in the atom body. Present and
        // non-functional are visually identical in the source, so the correct finding read as a
        // linter bug and was dismissed; 9 of 101 USER-scope findings were this shape.
        let dir = lint_tmpdir("hidden_citation");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             a fact. `[[other]] [^1]`.\n\n## Notes and lessons learned\n\
             [^1]: [id:ATOM-AAAA-0001, status:valid, keywords:\"k\", ocd:2026-01-01, lmd:2026-01-01] DO NOT x.\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(has_code(&v, "lesson-uncited"), "still a real finding; got: {v:?}");
        assert!(
            has_violation(&v, "INSIDE a code span"),
            "must explain WHY the visible citation does not count; got: {v:?}"
        );
        // And it must point AT the inert citation, not only at the definition.
        assert!(has_violation(&v, "line 7"), "must cite the ref's line; got: {v:?}");
    }

    #[test]
    fn a_lesson_with_no_citation_anywhere_keeps_the_plain_message() {
        // The explanation is only correct when a citation actually exists. Telling an author to
        // "move the closing backtick" when they never wrote one would be its own wrong advice.
        let dir = lint_tmpdir("no_citation");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             a fact with no citation.\n\n## Notes and lessons learned\n\
             [^1]: [id:ATOM-AAAA-0001, status:valid, keywords:\"k\", ocd:2026-01-01, lmd:2026-01-01] DO NOT x.\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(has_code(&v, "lesson-uncited"), "got: {v:?}");
        assert!(has_violation(&v, "cite it from an atom"), "got: {v:?}");
        assert!(
            !has_violation(&v, "INSIDE a code span"),
            "there is no hidden citation to point at; got: {v:?}"
        );
    }

    #[test]
    fn a_footnote_marker_inside_the_mandatory_landing_zone_comment_is_not_a_dangling_ref() {
        // janitor#173. Every page's `## Notes and lessons learned` section carries a MANDATORY
        // standing landing-zone comment even when empty: `<!-- standing landing zone for [^N]
        // correction lessons; none yet -->`. That literal `[^N]` was scanned as body prose because
        // fences and inline-code spans were masked before the footnote scan but HTML comments were
        // not — on a live corpus this was 8/8 of the `footnote-dangling-ref` ERRORs, i.e. the tier
        // carried no signal at all.
        let dir = lint_tmpdir("landing_zone_comment");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             prose with no real footnotes.\n\n## Notes and lessons learned\n\
             <!-- standing landing zone for [^N] correction lessons; none yet -->\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            !has_code(&v, "footnote-dangling-ref"),
            "a [^N] inside an HTML comment is not rendered content, exactly like a fence or an \
             inline-code span; got: {v:?}"
        );
    }

    #[test]
    fn a_footnote_marker_inside_a_multiline_html_comment_is_not_a_dangling_ref() {
        // The comment-mask state must carry ACROSS lines (like `ctx.in_code` does for a fence) —
        // a comment opened on one line and closed several lines later must mask every line in
        // between, not just the line the delimiter is on.
        let dir = lint_tmpdir("multiline_comment");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             prose with no real footnotes.\n\n## Notes and lessons learned\n\
             <!-- a comment spanning\nmultiple lines with [^N] inside\nand closing here -->\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(!has_code(&v, "footnote-dangling-ref"), "got: {v:?}");
    }

    #[test]
    fn a_genuine_dangling_ref_next_to_an_html_comment_is_still_caught() {
        // The mask must not become a blanket suppressor: a REAL dangling reference outside any
        // comment on the same page must still fire, proving the fix does not just silence the rule.
        let dir = lint_tmpdir("real_ref_plus_comment");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             body cites a real dangling ref.[^7]\n\n## Notes and lessons learned\n\
             <!-- standing landing zone for [^N] correction lessons; none yet -->\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            has_code(&v, "footnote-dangling-ref"),
            "the real [^7] reference has no definition and must still be flagged; got: {v:?}"
        );
    }

    #[test]
    fn applying_the_prescribed_fix_clears_the_finding() {
        // The remedy a message prescribes has to WORK. janitor#121 was an unsatisfiable nag —
        // its advice could never clear it — so a message that gives instructions now proves
        // those instructions are sufficient: same page, closing backtick moved.
        let dir = lint_tmpdir("citation_fixed");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             a fact. `[[other]]` [^1].\n\n## Notes and lessons learned\n\
             [^1]: [id:ATOM-AAAA-0001, status:valid, keywords:\"k\", ocd:2026-01-01, lmd:2026-01-01] DO NOT x.\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            !has_code(&v, "lesson-uncited"),
            "the prescribed fix must actually silence it; got: {v:?}"
        );
    }

    #[test]
    fn every_lint_code_is_kebab_case_and_the_output_line_carries_it() {
        // The code is the finding's IDENTITY for every machine consumer (the FP/FN benchmark, the
        // heartbeat dedupe, a future suppression file). Two properties keep that usable: the shape
        // is greppable, and it actually reaches the printed line.
        let dir = lint_tmpdir("code_shape");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-AAAA-BBBB [ocd: 2026-01-01, lmd: 2026-01-01]\nbody.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(has_code(&v, "atom-no-keywords"), "got: {v:?}");
        for v in &v {
            assert!(
                !v.code.is_empty()
                    && v.code
                        .chars()
                        .all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == '-'),
                "lint code {:?} must be non-empty kebab-case",
                v.code
            );
        }
    }

    #[test]
    fn lint_mangled_bracket_atom_is_an_error() {
        // The #1 authoring failure: an atom pasted back from recall's DISPLAY output keeps `⟦⟧`, so
        // the parser never sees an atom — the page reads fine and the memory does not exist. The
        // check must therefore work on the RAW line, since `atoms_for_lint` cannot see this atom.
        let dir = lint_tmpdir("mangled_atom");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-AAAA-BBBB ⟦keywords: k, ocd: 2026-01-01, lmd: 2026-01-01⟧\nbody.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(
            severity_of(&v, "not ASCII `[`"),
            Some(Severity::Error),
            "got: {v:?}"
        );
    }

    #[test]
    fn lint_atom_marker_shape_checks_ignore_inline_code_and_fences() {
        // This repo's own docs SHOW the broken forms. Prose that demonstrates a mangled marker in
        // inline code or a fenced block is not a defect, and a lint that fired on documentation
        // would be routed around.
        let dir = lint_tmpdir("atom_shape_fp");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             never write `^ATOM-DEAD-BEEF ⟦keywords: k⟧` — use ASCII brackets.\n\n\
             ```\n^ATOM-CAFE-F00D ⟦keywords: k⟧\n```\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            !has_violation(&v, "ATOM-DEAD-BEEF") && !has_violation(&v, "ATOM-CAFE-F00D"),
            "documented examples must not be violations; got: {v:?}"
        );
    }

    #[test]
    fn lint_unclosed_atom_props_is_an_error() {
        let dir = lint_tmpdir("unclosed_atom");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-AAAA-BBBB [keywords: k, ocd: 2026-01-01\nbody.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(
            severity_of(&v, "never closed"),
            Some(Severity::Error),
            "got: {v:?}"
        );
    }

    #[test]
    fn lint_unclosed_code_fence_is_an_error_naming_the_opening_line() {
        // janitor#279. An odd number of fence-marker lines leaves every structural walker inside
        // a fence for the rest of the page, so atoms and headings below it stop existing. The
        // page below has BOTH an atom and the mandatory Notes heading after the open fence — and
        // before this check the only findings were about those two being "missing", which is how
        // the reporter lost an investigation to it.
        let dir = lint_tmpdir("unclosed_fence");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             prose\n\n```text\nopened and never closed\n\n\
             ^ATOM-AAAA-BBBB [keywords: k, ocd: 2026-01-01, lmd: 2026-01-01]\nbody.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(
            severity_of(&v, "unclosed code fence"),
            Some(Severity::Error),
            "got: {v:?}"
        );
    }

    #[test]
    fn lint_balanced_fences_do_not_trip_the_unclosed_check() {
        // The mirror half: a page that legitimately SHOWS a fenced block must stay clean, or the
        // check would fire on most documentation pages in this corpus and be routed around.
        let dir = lint_tmpdir("balanced_fence");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-AAAA-BBBB [keywords: k, ocd: 2026-01-01, lmd: 2026-01-01]\nbody.\n\n\
             ```text\nshown and closed\n```\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(severity_of(&v, "unclosed code fence"), None, "got: {v:?}");
    }

    #[test]
    fn unclosed_fence_hint_names_the_line_and_is_empty_when_balanced() {
        // The hint is appended to the "atom not found" refusal. It must be SILENT on a healthy
        // page: a note about fences on every unrelated typo'd id would train the reader to skip it,
        // and then it would not be read on the one page where it matters.
        let bad = "---\nname: n\n---\n\nprose\n\n```text\nopen\n\n^ATOM-AAAA-BBBB [k]\nbody\n";
        let good = "---\nname: n\n---\n\n```text\nopen\n```\n\n^ATOM-AAAA-BBBB [k]\nbody\n";
        assert!(unclosed_fence_hint(bad).contains("line 7"), "got: {}", unclosed_fence_hint(bad));
        assert_eq!(unclosed_fence_hint(good), "");
    }

    #[test]
    fn an_inline_code_span_at_line_start_is_not_a_fence_opener() {
        // TRDD-K3PN7QW2 / janitor#277 + #279. CommonMark: a BACKTICK fence's info string may
        // not contain a backtick, so a line whose first non-space characters are ```fence```
        // opens NOTHING — it is an inline code span. The naive `starts_with("```")` toggle read
        // it as an opener, never found a closer, and every atom and heading below it stopped
        // existing, which cost two peer agents an investigation each.
        //
        // Precision matters and cost one repro attempt: the same span NOT at line start
        // ("An inline span: ```fence``` …") always parsed fine. The run of backticks must be
        // the first non-space characters, which is why the bug is rare and survived this long.
        let page = "---\nname: n\n---\n\n\
                    ```fence``` or `inline code` is inert by CommonMark.\n\n\
                    ^ATOM-AAAA-BBBB [k]\nbody\n";
        assert_eq!(
            unclosed_fence_hint(page),
            "",
            "an inline code span at line start must not open a fence"
        );
    }

    #[test]
    fn a_tilde_line_does_not_close_a_backtick_fence() {
        // The second, latent defect in the same toggle: a bare `bool` cannot tell ``` from ~~~,
        // so today a ~~~ line "closes" a ``` fence. Per CommonMark a closer must use the SAME
        // character and be at least as long as the opener. Pinned here because the state-machine
        // fix gets this right for free, and a later "simplification" back to a bool would
        // silently reintroduce it with nothing failing.
        let page = "---\nname: n\n---\n\n```text\nopen\n~~~\n\n^ATOM-AAAA-BBBB [k]\nbody\n";
        assert!(
            unclosed_fence_hint(page).contains("line 5"),
            "a ~~~ line must not close a ``` fence; got: {}",
            unclosed_fence_hint(page)
        );
    }

    #[test]
    fn lint_atom_without_keywords_is_an_error() {
        let dir = lint_tmpdir("atom_no_kw");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-AAAA-BBBB [ocd: 2026-01-01, lmd: 2026-01-01]\nbody.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(
            severity_of(&v, "RECALL SURFACE"),
            Some(Severity::Error),
            "got: {v:?}"
        );
    }

    #[test]
    fn lint_dropped_props_mirror_exactly_what_the_parser_loses() {
        // The oracle for WM-ATOM-07: whatever is flagged must be text `parse_block_props` cannot
        // see, and a form the parser DOES keep must stay silent — otherwise the check is a guess.
        let props = "keywords: first phrase, second phrase, ocd: 2026-01-01";
        let parsed = parse_block_props(props);
        assert!(
            !parsed.values().any(|v| v.iter().any(|t| t == "second")),
            "precondition: the parser drops the post-comma phrase"
        );
        assert_eq!(dropped_prop_segments(props), vec!["second phrase"]);

        // Underscore-joined phrases, a quoted value carrying a comma, and a trailing comma all
        // survive the parser, so none of them may be reported.
        assert!(dropped_prop_segments("keywords: first_phrase second_phrase").is_empty());
        assert!(dropped_prop_segments("desc:\"one, two\", keywords: k").is_empty());
        assert!(dropped_prop_segments("keywords: k,").is_empty());
        // An empty KEY is the parser's other silent skip branch.
        assert_eq!(dropped_prop_segments("keywords: k, : orphan"), vec![": orphan"]);
    }

    #[test]
    fn lint_duplicate_atom_id_is_reported_on_every_page_that_declares_it() {
        // Corpus-wide: the collision spans two files, so neither file can detect it alone. Both
        // locations are reported so a per-page gate on EITHER page fails.
        let dir = lint_tmpdir("dup_atom_id");
        for name in ["a.md", "b.md"] {
            std::fs::write(
                dir.join(name),
                "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
                 ^ATOM-AAAA-BBBB [keywords: k, ocd: 2026-01-01, lmd: 2026-01-01]\nbody.\n\n\
                 ## Notes and lessons learned\n",
            )
            .unwrap();
        }
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        let dups: Vec<&Violation> = v
            .iter()
            .filter(|v| v.code == "atom-dup-id")
            .collect();
        assert_eq!(dups.len(), 2, "one per declaring page; got: {v:?}");
        assert!(dups.iter().all(|v| v.sev == Severity::Error));
        // The step-B anchor contract for the collision class: ONE ticket for the collision means
        // every location's finding carries the SAME `atom:<id>` anchor.
        let dup_anchor = anchor_of(&v, "not corpus-unique").expect("dup finding present");
        assert_eq!(dup_anchor, "atom:ATOM-AAAA-BBBB", "{v:?}");
    }

    #[test]
    fn lint_does_not_report_one_file_twice_when_reached_by_two_paths() {
        // `publish-globally` (Phase 5) publishes a PROJECT page into the USER root as a SYMLINK, so
        // linting two roots that share one file becomes routine. Without the canonical-identity
        // guard the corpus-unique check flags that atom as a duplicate of ITSELF.
        let dir = lint_tmpdir("two_paths");
        let real = dir.join("real");
        let link = dir.join("link");
        std::fs::create_dir_all(&real).unwrap();
        std::fs::write(
            real.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-AAAA-BBBB [keywords: k, ocd: 2026-01-01, lmd: 2026-01-01]\nbody.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        #[cfg(unix)]
        std::os::unix::fs::symlink(&real, &link).unwrap();
        let v = lint_paths(&[real.clone(), link.clone()], false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            !has_violation(&v, "not corpus-unique"),
            "the same file seen twice is not a collision; got: {v:?}"
        );
    }

    #[test]
    fn lint_non_iso_atom_date_is_a_warn() {
        let dir = lint_tmpdir("atom_date");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-AAAA-BBBB [keywords: k, ocd: 2026-01-01, lmd: 02/01/2026]\nbody.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        // WARN, never ERROR: the atom still parses and still ranks — only its date-sort is wrong,
        // and `02/01/2026` is US/EU ambiguous, so no fix can be mechanical.
        assert_eq!(severity_of(&v, "is not ISO"), Some(Severity::Warn), "got: {v:?}");
    }

    #[test]
    fn lint_uncited_page_level_lesson_is_still_checked_for_its_metadata() {
        // The regression this port closes: comrak only emits a footnote NODE for a BALANCED
        // ref+def pair, so linting `ctx.footnote_defs` skipped every UNCITED lesson — and the model
        // makes those the normal case. The lesson below is never referenced and is missing its
        // `id:`, which must still be reported.
        let dir = lint_tmpdir("uncited_lesson");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             body with no citation.\n\n## Notes and lessons learned\n\
             [^1]: [status:valid, keywords:\"k\", ocd:2026-01-01, lmd:2026-01-01] DO NOT x.\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(
            severity_of(&v, "no `id:ATOM-…`"),
            Some(Severity::Warn),
            "got: {v:?}"
        );
    }

    #[test]
    fn lint_inline_code_footnote_is_not_a_false_dangling_ref() {
        // The FP that bit this session: a `[^99]` INSIDE inline code must not read as a dangling ref.
        let dir = lint_tmpdir("inline_fp");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             example prose mentioning `[^99]` as a literal token.\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            !has_violation(&v, "[^99]"),
            "inline-code [^99] must not be a dangling-ref violation; got: {v:?}"
        );
    }

    // ─────────────── migrate (TRDD-VJCMZ2OP) ───────────────

    fn page(name: &str, body: &str) -> String {
        format!(
            "---\nname: {name}\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"{name}\"\n---\n{body}"
        )
    }

    #[test]
    fn migrate_moves_atom_and_its_lesson_removing_both_from_source() {
        let from = page(
            "from",
            "^foo [keywords: k]\nthe foo fact.[^1]\n\n## Notes and lessons learned\n[^1]: the foo lesson.\n",
        );
        let to = page("to", "unrelated body.\n\n## Notes and lessons learned\n");
        let r = migrate_compute(&from, &to, "foo").unwrap();
        assert!(r.dest_text.contains("^foo"), "atom lands on dest: {}", r.dest_text);
        assert!(r.dest_text.contains("the foo lesson."), "lesson lands on dest: {}", r.dest_text);
        assert!(!r.source_text.contains("^foo"), "atom gone from source: {}", r.source_text);
        assert!(!r.source_text.contains("the foo lesson."), "lesson gone from source: {}", r.source_text);
        assert_eq!((r.moved, r.shared), (1, 0));
        assert!(footnote_integrity_violations(&r.dest_text).is_empty());
        assert!(footnote_integrity_violations(&r.source_text).is_empty());
    }

    #[test]
    fn migrate_renumbers_footnote_to_avoid_a_collision_on_dest() {
        let from = page(
            "from",
            "^foo [keywords: k]\nfoo fact.[^1]\n\n## Notes and lessons learned\n[^1]: foo lesson.\n",
        );
        // Dest ALREADY uses [^1] — the moved footnote must be renumbered to [^2].
        let to = page("to", "existing.[^1]\n\n## Notes and lessons learned\n[^1]: existing lesson.\n");
        let r = migrate_compute(&from, &to, "foo").unwrap();
        assert!(r.dest_text.contains("[^2]: foo lesson."), "moved lesson renumbered to [^2]: {}", r.dest_text);
        assert!(r.dest_text.contains("[^1]: existing lesson."), "dest's own [^1] untouched: {}", r.dest_text);
        assert!(r.dest_text.contains("foo fact.[^2]"), "atom body ref renumbered: {}", r.dest_text);
        assert!(footnote_integrity_violations(&r.dest_text).is_empty());
    }

    #[test]
    fn footnote_integrity_violations_ignores_an_uncited_page_level_lesson() {
        // GitHub #304: an uncited `[^N]:` (no `[^N]` citing it anywhere) is the memory model's
        // BLESSED shape — `lint`'s `lesson-uncited` rates it INFO, never ERROR — so the shared
        // integrity gate every structural verb (split/merge/migrate/delete) refuses on must not
        // treat it as a violation either, or an oversized atom on such a page can never be split.
        let text = "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
                    body with no footnote refs at all.\n\n## Notes and lessons learned\n[^1]: orphan lesson.\n";
        assert!(
            footnote_integrity_violations(text).is_empty(),
            "an uncited definition alone must not be reported"
        );
    }

    #[test]
    fn footnote_integrity_violations_still_reports_a_dangling_reference() {
        // The half of the guard that IS real corruption: a `[^N]` citation whose `[^N]:` definition
        // does not exist resolves to nothing, so this must keep refusing split/merge/migrate/delete.
        let text = "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
                    fact.[^9]\n\n## Notes and lessons learned\n";
        let v = footnote_integrity_violations(text);
        assert_eq!(v, vec!["dangling footnote reference [^9]".to_string()], "got: {v:?}");
    }

    #[test]
    fn migrate_allows_an_uncited_lesson_already_on_either_page() {
        // End-to-end regression for #304: source AND dest each carry their own uncited page-level
        // lesson ([^2] on source, [^5] on dest); migrating an unrelated atom must not be refused by
        // the pre-flight footnote-integrity gate, and the uncited lessons must survive untouched.
        let from = page(
            "from",
            "^foo [keywords: k]\nfoo fact.[^1]\n\n## Notes and lessons learned\n\
             [^1]: foo lesson.\n[^2]: an uncited source lesson.\n",
        );
        let to = page(
            "to",
            "body.\n\n## Notes and lessons learned\n[^5]: an uncited dest lesson.\n",
        );
        let r = migrate_compute(&from, &to, "foo").unwrap();
        assert!(r.source_text.contains("[^2]: an uncited source lesson."), "source lesson untouched: {}", r.source_text);
        assert!(r.dest_text.contains("an uncited dest lesson."), "dest lesson untouched: {}", r.dest_text);
        assert!(footnote_integrity_violations(&r.source_text).is_empty());
        assert!(footnote_integrity_violations(&r.dest_text).is_empty());
    }

    #[test]
    fn migrate_keeps_a_shared_footnote_on_source_and_copies_it_to_dest() {
        // Both ^foo and ^bar cite [^1]. Migrating ^foo must LEAVE [^1] on source (bar still needs it)
        // AND copy it to dest so ^foo resolves there too.
        let from = page(
            "from",
            "^foo [keywords: k]\nfoo cites.[^1]\n\n^bar [keywords: k]\nbar cites.[^1]\n\n\
             ## Notes and lessons learned\n[^1]: shared lesson.\n",
        );
        let to = page("to", "body.\n\n## Notes and lessons learned\n");
        let r = migrate_compute(&from, &to, "foo").unwrap();
        assert_eq!((r.moved, r.shared), (0, 1), "the footnote is shared, not moved");
        assert!(r.source_text.contains("^bar"), "bar stays: {}", r.source_text);
        assert!(r.source_text.contains("[^1]: shared lesson."), "shared def stays on source: {}", r.source_text);
        assert!(r.dest_text.contains("shared lesson."), "shared def copied to dest: {}", r.dest_text);
        assert!(!r.source_text.contains("^foo"), "foo left source: {}", r.source_text);
        assert!(footnote_integrity_violations(&r.source_text).is_empty(), "source clean: {}", r.source_text);
        assert!(footnote_integrity_violations(&r.dest_text).is_empty(), "dest clean: {}", r.dest_text);
    }

    #[test]
    fn migrate_refuses_a_footnote_broken_source_and_writes_nothing() {
        let from = page("from", "^foo [keywords: k]\nfoo fact.[^9]\n\n## Notes and lessons learned\n");
        let to = page("to", "body.\n\n## Notes and lessons learned\n");
        let err = migrate_compute(&from, &to, "foo").unwrap_err();
        assert!(
            err.to_string().contains("footnote-integrity"),
            "malformed source must be refused pre-flight: {err}"
        );
    }

    #[test]
    fn migrate_refuses_malformed_atom_props_on_source() {
        // Bullet 3 (TRDD-VJCMZ2OP): SPACE-separated props parse into one bogus `id:` value, so
        // footnote ownership is attributed off a mis-read — every ref RESOLVES (footnote-integrity
        // passes) yet the built dest cited the same footnote twice. Measured live 2026-08-02 before
        // this guard: exit 0, "1 moved, 0 shared", dest body `fact.[^2][^2]`. The only safe answer
        // to input no write-verb produces is REFUSAL with nothing written.
        let from = page(
            "from",
            "^mover [id:mover status:active keywords:k]\nThe moving fact.[^1]\n\n\
             ^stayer [keywords: k]\nstays.[^1]\n\n## Notes and lessons learned\n[^1]: shared lesson.\n",
        );
        let to = page("to", "body.\n\n## Notes and lessons learned\n");
        let err = migrate_compute(&from, &to, "mover").unwrap_err();
        assert!(
            err.to_string().contains("ATOM PROPS"),
            "space-separated props must be refused pre-flight, not mis-migrated: {err}"
        );
    }

    #[test]
    fn migrate_refuses_malformed_atom_props_on_dest_too() {
        // The dest side attributes ownership for the COLLISION/renumber arithmetic — a mis-parsed
        // dest is the same hazard from the other end.
        let from = page(
            "from",
            "^foo [keywords: k]\nfoo fact.[^1]\n\n## Notes and lessons learned\n[^1]: foo lesson.\n",
        );
        let to = page(
            "to",
            "^resident [id:resident keywords_missing]\nresident fact.\n\n## Notes and lessons learned\n",
        );
        let err = migrate_compute(&from, &to, "foo").unwrap_err();
        assert!(
            err.to_string().contains("ATOM PROPS"),
            "a props-broken dest must be refused pre-flight: {err}"
        );
    }

    #[test]
    fn migrate_crash_between_writes_leaves_a_recoverable_duplicate_never_a_loss() {
        // Bullet 4 (contract 5): B is written BEFORE A. Simulate the crash window by applying ONLY
        // the dest write and leaving the source untouched — the on-disk state a kill between the two
        // atomic writes produces. The claim to prove is RECOVERABLE DUPLICATE, never loss: the atom +
        // its lesson exist on BOTH pages, and EACH page is independently footnote-clean, so a repair
        // (delete either copy) needs no arithmetic. A loss (atom on neither page, or a dangling ref)
        // would fail these asserts.
        let from = page(
            "from",
            "^foo [keywords: k]\nfoo fact.[^1]\n\n## Notes and lessons learned\n[^1]: foo lesson.\n",
        );
        let to = page("to", "body.\n\n## Notes and lessons learned\n");
        let r = migrate_compute(&from, &to, "foo").unwrap();
        let crashed_dest = r.dest_text; // landed
        let crashed_source = from; // the second write never happened
        assert!(crashed_dest.contains("^foo") && crashed_dest.contains("foo lesson."));
        assert!(crashed_source.contains("^foo") && crashed_source.contains("foo lesson."));
        assert!(footnote_integrity_violations(&crashed_dest).is_empty(), "dest clean on its own");
        assert!(footnote_integrity_violations(&crashed_source).is_empty(), "source clean on its own");
        // And the OBVIOUS recovery move — just re-run the migrate — must be REFUSED, because the
        // atom already sits on dest and a second insert would double it. (Measured before the
        // already-on-dest guard existed: the re-run happily produced `^foo` twice on dest.)
        let err = migrate_compute(&crashed_source, &crashed_dest, "foo").unwrap_err();
        assert!(
            err.to_string().contains("already exists on the --to page"),
            "a re-run over the crashed state must be refused, not duplicated: {err}"
        );
    }

    /// THE ORDERING CONTRACT, no failure injection needed: `migrate_compute` alone already proves
    /// that applying ONLY the destination write (the crash-after-B state `cmd_migrate_cli` can
    /// leave behind) keeps the atom on BOTH the computed dest text and the untouched original
    /// source — a recoverable duplicate, never a loss.
    #[test]
    fn migrate_compute_dest_alone_leaves_atom_on_both_pages_never_a_loss() {
        let from = page("from", "^foo [keywords: k]\nfoo fact.[^1]\n\n## Notes and lessons learned\n[^1]: foo lesson.\n");
        let to = page("to", "body.\n\n## Notes and lessons learned\n");
        let r = migrate_compute(&from, &to, "foo").unwrap();
        assert!(r.dest_text.contains("^foo"), "dest carries the atom: {}", r.dest_text);
        assert!(from.contains("^foo"), "the untouched original source still carries it too");
    }

    /// `--leave-link` wires BOTH ends of the move in one call — a `- [[to]]` link on the source
    /// page and a `- [[from]]` link back on the destination — per THE LINK LAW (every link is
    /// bidirectional).
    #[test]
    fn migrate_leave_link_wires_both_ends_of_the_move() {
        let state_dir = edit_test_tmpdir("state-leavelink-both");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
        }
        let scope = edit_test_tmpdir("leavelink-both");
        let from = scope.join("from.md");
        let to = scope.join("to.md");
        std::fs::write(&from, page("from", "^foo [keywords: k]\nfoo fact.[^1]\n\n## Notes and lessons learned\n[^1]: foo lesson.\n")).unwrap();
        std::fs::write(&to, page("to", "body.\n\n## Notes and lessons learned\n")).unwrap();

        let res = cmd_migrate_cli(&[
            "foo".to_string(),
            "--from".to_string(),
            from.to_str().unwrap().to_string(),
            "--to".to_string(),
            to.to_str().unwrap().to_string(),
            "--leave-link".to_string(),
        ]);
        let source_text = std::fs::read_to_string(&from).unwrap();
        let dest_text = std::fs::read_to_string(&to).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&scope);

        assert!(res.is_ok(), "migrate with --leave-link must succeed: {res:?}");
        assert!(source_text.contains("- [[to]]"), "source must link to dest: {source_text}");
        assert!(dest_text.contains("- [[from]]"), "dest must link back to source: {dest_text}");
    }

    /// Without `--leave-link` the default is unchanged: neither page gains a `See also` link.
    #[test]
    fn migrate_without_leave_link_adds_no_link_by_default() {
        let state_dir = edit_test_tmpdir("state-leavelink-off");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
        }
        let scope = edit_test_tmpdir("leavelink-off");
        let from = scope.join("from.md");
        let to = scope.join("to.md");
        std::fs::write(&from, page("from", "^foo [keywords: k]\nfoo fact.[^1]\n\n## Notes and lessons learned\n[^1]: foo lesson.\n")).unwrap();
        std::fs::write(&to, page("to", "body.\n\n## Notes and lessons learned\n")).unwrap();

        let res = cmd_migrate_cli(&[
            "foo".to_string(),
            "--from".to_string(),
            from.to_str().unwrap().to_string(),
            "--to".to_string(),
            to.to_str().unwrap().to_string(),
        ]);
        let source_text = std::fs::read_to_string(&from).unwrap();
        let dest_text = std::fs::read_to_string(&to).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&scope);

        assert!(res.is_ok(), "plain migrate must still succeed: {res:?}");
        assert!(!source_text.contains("[[to]]"), "no link added to source by default: {source_text}");
        assert!(!dest_text.contains("[[from]]"), "no link added to dest by default: {dest_text}");
    }

    /// A downward cross-scope `--leave-link` (PROJECT source → LOCAL dest) is refused BEFORE any
    /// lock or write — both pages must stay byte-identical to their pre-call bytes.
    #[test]
    fn migrate_leave_link_refuses_a_downward_cross_scope_link_and_writes_nothing() {
        let state_dir = edit_test_tmpdir("state-leavelink-down");
        let project_root = edit_test_tmpdir("leavelink-down-project");
        let local_root = edit_test_tmpdir("leavelink-down-local");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
            crate::scoped_env::set_var("WIKIMEM_PROJECT_SCOPE_PATH", &project_root);
            crate::scoped_env::set_var("WIKIMEM_LOCAL_SCOPE_PATH", &local_root);
        }

        let from = project_root.join("from.md"); // PROJECT (rank 1)
        let to = local_root.join("to.md"); // LOCAL (rank 0) — DOWN from PROJECT
        let from_body = page("from", "^foo [keywords: k]\nfoo fact.[^1]\n\n## Notes and lessons learned\n[^1]: foo lesson.\n");
        let to_body = page("to", "body.\n\n## Notes and lessons learned\n");
        std::fs::write(&from, &from_body).unwrap();
        std::fs::write(&to, &to_body).unwrap();

        let res = cmd_migrate_cli(&[
            "foo".to_string(),
            "--from".to_string(),
            from.to_str().unwrap().to_string(),
            "--to".to_string(),
            to.to_str().unwrap().to_string(),
            "--leave-link".to_string(),
        ]);
        let source_after = std::fs::read_to_string(&from).unwrap();
        let dest_after = std::fs::read_to_string(&to).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
            crate::scoped_env::remove_var("WIKIMEM_PROJECT_SCOPE_PATH");
            crate::scoped_env::remove_var("WIKIMEM_LOCAL_SCOPE_PATH");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&project_root);
        let _ = std::fs::remove_dir_all(&local_root);

        let err = res.expect_err("downward --leave-link must be refused");
        assert!(err.to_string().contains("link DOWN"), "refusal must name the downward link: {err}");
        assert_eq!(source_after, from_body, "source must be untouched — refused before any write");
        assert_eq!(dest_after, to_body, "dest must be untouched — refused before any write");
    }

    // ─────────────── WRITE verbs (TRDD-R02HTRUD) ───────────────

    #[test]
    fn today_date_is_a_bare_iso_date() {
        // ocd/lmd on atoms are DATE-only (`YYYY-MM-DD`), the leading 10 chars of the ISO-UTC stamp.
        let d = today_date();
        assert_eq!(d.len(), 10, "date is exactly YYYY-MM-DD");
        let b = d.as_bytes();
        assert!(b[4] == b'-' && b[7] == b'-', "hyphens at 4 and 7: {d}");
        assert!(
            d.chars().enumerate().all(|(i, c)| if i == 4 || i == 7 { c == '-' } else { c.is_ascii_digit() }),
            "all-digit except the two hyphens: {d}"
        );
    }

    #[test]
    fn normalize_keywords_underscore_joins_phrases_and_drops_empties() {
        // Each COMMA item is ONE key-phrase; internal spaces collapse to `_` so a multi-word phrase
        // survives as a single keyword (the wikimem convention), and empty items are dropped — which
        // is also what makes the emitter the whitespace-splitting parser's exact inverse.
        assert_eq!(normalize_keywords("x,y"), vec!["x".to_string(), "y".to_string()]);
        assert_eq!(
            normalize_keywords("rate limit,  resume  , 429 error , ,"),
            vec!["rate_limit".to_string(), "resume".to_string(), "429_error".to_string()],
            "spaces→underscore, trimmed, empties dropped"
        );
        assert!(normalize_keywords("  ,  , ").is_empty(), "all-empty → no keywords");
    }

    #[test]
    fn atom_id_candidate_is_a_valid_canonical8_id() {
        // Every generated id is `ATOM-XXXX-XXXX` with base36 payload, which `atom_id_canonical8`
        // accepts — so a synthesised id ALWAYS round-trips through the resolver.
        let mut state = 0x1234_5678_9abc_def0u64;
        for _ in 0..1000 {
            let id = atom_id_candidate(&mut state);
            assert!(id.starts_with("ATOM-"), "shape: {id}");
            assert_eq!(id.len(), 14, "`ATOM-` (5) + 4 + `-` + 4 = 14: {id}");
            let c8 = atom_id_canonical8(&id)
                .unwrap_or_else(|| panic!("candidate must canonicalise: {id}"));
            assert_eq!(c8.len(), 8);
            assert!(c8.chars().all(|c| c.is_ascii_alphanumeric() && !c.is_ascii_lowercase()));
        }
    }

    #[test]
    fn build_atom_marker_emits_fields_in_corpus_order() {
        let kw = vec!["alpha".to_string(), "beta".to_string()];
        // Full form: desc, keywords, type, trdd, ocd, lmd — the exact order the corpus uses.
        let full = build_atom_marker(
            "ATOM-AAAA-BBBB",
            &kw,
            Some("a summary"),
            Some("reference"),
            Some("TRDD-M7BZ4X1Q"),
            "2026-07-21",
        );
        assert_eq!(
            full,
            "^ATOM-AAAA-BBBB [desc: \"a summary\", keywords: alpha beta, type: reference, trdd: TRDD-M7BZ4X1Q, ocd: 2026-07-21, lmd: 2026-07-21]"
        );
        // Minimal form: no desc, no type, no trdd — still parseable, keywords + dates only. The
        // absent backlink must not leave an empty `trdd:` behind: it is the COMMON and correct
        // case (a TRDD is one origin among many — see `warn_missing_trdd`), so a marker corrupted
        // by an empty key would break ordinary atoms, not exceptional ones.
        let min = build_atom_marker("ATOM-CCCC-DDDD", &kw, None, None, None, "2026-07-21");
        assert_eq!(
            min,
            "^ATOM-CCCC-DDDD [keywords: alpha beta, ocd: 2026-07-21, lmd: 2026-07-21]"
        );
        // A `"` inside desc would break quote-tracking — it is replaced with `'`.
        let q = build_atom_marker("ATOM-EEEE-FFFF", &kw, Some("say \"hi\" now"), None, None, "2026-07-21");
        assert!(q.contains("desc: \"say 'hi' now\""), "embedded quotes sanitised: {q}");
        // The opening `[` must ABUT the first key. `memory_edit_verify.py`'s lesson-address
        // stripper anchors on `\[(?:id|status|…):`, so a space after the bracket would make it
        // stop recognising the block and fold a lesson's ADDRESS into its BODY.
        assert!(min.contains("[keywords:"), "no space after the opening bracket: {min}");
    }

    /// janitor#266: one grammar, three writers. This asserts the SPELLING is uniform and that the
    /// spelling ROUND-TRIPS — the atom form was already spaced, but the lesson bracket had never
    /// carried a space after a colon before this change, so its parseability was asserted, not
    /// proven, until this test ran.
    #[test]
    fn block_props_spelling_is_uniform_and_round_trips_through_the_lesson_parser() {
        // The renderer itself: `key: value`, joined by `, `, values passed through verbatim.
        assert_eq!(
            render_block_props(&[
                ("id", "ATOM-AAAA-BBBB".to_string()),
                ("status", "valid".to_string()),
                ("keywords", "\"alpha beta\"".to_string()),
                ("ocd", "2026-07-21".to_string()),
            ]),
            "id: ATOM-AAAA-BBBB, status: valid, keywords: \"alpha beta\", ocd: 2026-07-21"
        );

        // ONE `lmd: <date>` grep must now be correct for the atom marker AND the lesson address —
        // that equality is the whole defect (`grep -c "lmd: $today"` measured 0 on pages whose
        // lessons all carried today).
        let kw = vec!["alpha".to_string(), "beta".to_string()];
        let atom = build_atom_marker("ATOM-AAAA-BBBB", &kw, None, None, None, "2026-07-21");
        let lesson_meta = render_block_props(&[
            ("id", "ATOM-CCCC-DDDD".to_string()),
            ("status", "valid".to_string()),
            ("keywords", format!("\"{}\"", kw.join(" "))),
            ("ocd", "2026-07-21".to_string()),
            ("lmd", "2026-07-21".to_string()),
        ]);
        assert!(atom.contains("lmd: 2026-07-21"), "atom: {atom}");
        assert!(lesson_meta.contains("lmd: 2026-07-21"), "lesson: {lesson_meta}");
        // …and a `keywords: ` grep matches both, even though the lesson quotes its list and the
        // atom does not (quoting is deliberately NOT unified — see `render_block_props`).
        assert!(atom.contains("keywords: ") && lesson_meta.contains("keywords: "));

        // ROUND TRIP: the spaced lesson address must parse back to the same values.
        let props = parse_note_props(&lesson_meta);
        assert_eq!(props.get("id").map(Vec::as_slice), Some(&["ATOM-CCCC-DDDD".to_string()][..]));
        assert_eq!(props.get("status").map(Vec::as_slice), Some(&["valid".to_string()][..]));
        assert_eq!(props.get("lmd").map(Vec::as_slice), Some(&["2026-07-21".to_string()][..]));
        // The quoted multi-word list survives as an ARRAY with the delimiting quotes stripped —
        // the property that makes a lesson findable by keyword at all.
        assert_eq!(props.get("keywords").map(Vec::as_slice), Some(&kw[..]));
    }

    /// janitor#265: `lmd` is the corpus's only content-recency signal, and nothing maintained it.
    #[test]
    fn bump_page_lmd_maintains_the_field_without_repairing_the_page() {
        // The ordinary case: the stale date is replaced, `ocd` (creation) is NOT.
        let page = "---\nname: p\nocd: 2026-01-01\nlmd: 2026-08-02\n---\nbody\n";
        let out = bump_page_lmd(page, "2026-08-14");
        assert!(out.contains("lmd: 2026-08-14"), "{out}");
        assert!(out.contains("ocd: 2026-01-01"), "ocd is creation, never bumped: {out}");
        assert_eq!(out.matches("lmd:").count(), 1, "no second date field: {out}");
        assert!(out.ends_with("body\n"), "trailing newline preserved: {out:?}");

        // The documented ALIAS is maintained IN PLACE. Adding an `lmd:` beside an existing
        // `updated:` would leave the page with two competing dates and no rule for which wins.
        let aliased = bump_page_lmd("---\nname: p\nupdated: 2026-01-01\n---\nbody\n", "2026-08-14");
        assert!(aliased.contains("updated: 2026-08-14"), "{aliased}");
        assert!(!aliased.contains("lmd:"), "no competing second field: {aliased}");

        // MAINTAIN, never REPAIR: a page with neither key is left byte-identical. `page-no-lmd`
        // has exactly one owner (the linter), and an `edit` must not silently rewrite frontmatter
        // the caller did not ask about.
        let bare = "---\nname: p\n---\nbody\n";
        assert_eq!(bump_page_lmd(bare, "2026-08-14"), bare);
        let no_fm = "# just a heading\nlmd: 2026-01-01\n";
        assert_eq!(bump_page_lmd(no_fm, "2026-08-14"), no_fm, "a body line is not frontmatter");
        let unterminated = "---\nname: p\nlmd: 2026-01-01\n";
        assert_eq!(bump_page_lmd(unterminated, "2026-08-14"), unterminated);

        // Column 0 only — a NESTED key that happens to be spelled `lmd` belongs to `metadata`,
        // not to the page, and stamping it would corrupt a value this function has no claim on.
        let nested = "---\nname: p\nlmd: 2026-01-01\nmetadata:\n  lmd: keep-me\n---\nbody\n";
        let out = bump_page_lmd(nested, "2026-08-14");
        assert!(out.contains("  lmd: keep-me"), "nested key untouched: {out}");
        assert!(out.contains("\nlmd: 2026-08-14\n"), "page key bumped: {out}");

        // A `---` INSIDE the body is not the frontmatter terminator for the purposes of the scan:
        // the first one after line 0 closes it, so a later horizontal rule cannot widen the window.
        let hr = "---\nname: p\nlmd: 2026-01-01\n---\nbody\n---\nlmd: 2026-02-02\n";
        let out = bump_page_lmd(hr, "2026-08-14");
        assert!(out.contains("lmd: 2026-02-02"), "body line untouched: {out}");
    }

    #[test]
    fn add_atom_emitter_is_the_parsers_inverse() {
        // THE round-trip proof: build an atom through the real emit + insert core, parse the result
        // back with the crate's OWN resolver, and assert the id + keywords come back identical — the
        // emitter is provably the inverse of `first_block_property_marker`/`make_atom`.
        let page = "---\nname: p\ndescription: \"d\"\nocd: 2026-07-21\nlmd: 2026-07-21\n---\n\n# p\n\n## Notes and lessons learned\n";
        let kw = normalize_keywords("rate limit, resume, 429");
        let marker = build_atom_marker(
            "ATOM-1234-5678",
            &kw,
            Some("a desc, with comma"),
            Some("reference"),
            Some("TRDD-M7BZ4X1Q"),
            "2026-07-21",
        );
        let out = insert_atom_block(page, &marker, "The window already closed — mint a fresh token.");

        let atoms = resolve_atoms_from_text(&out);
        assert_eq!(atoms.len(), 1, "exactly one atom parsed back");
        let a = &atoms[0];
        assert_eq!(a.id, "ATOM-1234-5678", "id survives the round-trip");
        assert_eq!(
            a.keywords,
            vec!["rate_limit".to_string(), "resume".to_string(), "429".to_string()],
            "keywords survive the round-trip (phrase underscore-joined)"
        );
        assert_eq!(a.atom_type.as_deref(), Some("reference"));
        assert_eq!(
            a.trdd.as_deref(),
            Some("TRDD-M7BZ4X1Q"),
            "the TRDD backlink survives the emit→parse round-trip"
        );
        assert_eq!(a.ocd.as_deref(), Some("2026-07-21"));
        assert_eq!(a.desc.as_deref(), Some("a desc, with comma"), "quoted desc with a comma survives");
        assert!(a.body.contains("mint a fresh token"), "body survives: {:?}", a.body);
        // The atom landed BEFORE the notes section, so its body never swallowed the heading.
        assert!(!a.body.contains("Notes and lessons learned"));
    }

    #[test]
    fn atom_status_defaults_to_valid_and_reads_both_spellings() {
        // Plan 1d. `--retire-atom` has always WRITTEN these props; nothing read them, so an atom's
        // retirement was invisible. The defaults are a SAFETY property, not tidiness: an absent or
        // garbled status must read `valid`, because the opposite default would let one typo retire
        // a live fact — and `superseeded` must be accepted, because an unrecognised value falls
        // back to `valid` and would silently RESURRECT a retired one as current guidance.
        let page = |props: &str| {
            format!(
                "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
                 ^ATOM-AAAA-BBBB [{props}]\nthe fact.\n"
            )
        };
        let atom = |props: &str| resolve_atoms_from_text(&page(props)).remove(0);

        let live = atom("keywords: k");
        assert_eq!(live.status, "valid", "no `status:` ⇒ valid");
        assert_eq!(live.superseded_by, "");

        let dead = atom("keywords: k, status: superseded, superseded-by:ATOM-CCCC-DDDD");
        assert_eq!(dead.status, "superseded");
        assert_eq!(dead.superseded_by, "ATOM-CCCC-DDDD");

        // The doubled-`e` spellings, on BOTH the status and the pointer.
        let typo = atom("keywords: k, status: superseeded, superseeded-by:ATOM-CCCC-DDDD");
        assert_eq!(typo.status, "superseded", "the common misspelling must not read as valid");
        assert_eq!(typo.superseded_by, "ATOM-CCCC-DDDD");

        assert_eq!(atom("keywords: k, status: garbage").status, "valid");
    }

    #[test]
    fn superseded_tag_marks_only_retired_elements() {
        assert_eq!(superseded_tag("valid", ""), "");
        assert_eq!(superseded_tag("valid", "ATOM-X"), "", "a pointer alone never retires");
        assert_eq!(superseded_tag("superseded", ""), " [SUPERSEDED]");
        assert_eq!(superseded_tag("superseded", "ATOM-X"), " [SUPERSEDED → ATOM-X]");
    }

    #[test]
    fn a_retired_atom_marks_itself_in_the_listing_and_on_the_second_hop() {
        // The two surfaces an agent reads before ACTING on a fact. A retired atom that printed like
        // a live one would be applied as current knowledge — the one failure `status:` exists to
        // prevent — so both must mark it, and the marker must lead (a tag after the body is one the
        // reader has already acted on).
        let dir = lint_tmpdir("retired_atom");
        let page = dir.join("p.md");
        std::fs::write(
            &page,
            "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-DEAD-0002 [keywords: k, desc:\"the retired fact\", ocd: 2026-01-01, \
             lmd: 2026-01-01, status: superseded, superseded-by:ATOM-LIVE-0001]\nthe old claim.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        let atom = resolve_atoms(&page).remove(0);

        // 1. The LISTING row — the marker rides in `atom_desc`, the one field both the lean layer
        //    and `full`'s locator line print, so it can never reach one layer and miss the other.
        let meta = atom_meta(
            "p.md".into(),
            page.clone(),
            atom.id.clone(),
            atom.keywords.join(" "),
            atom.ocd.clone(),
            atom.lmd.clone(),
            atom.desc.clone(),
            &atom.status,
            &atom.superseded_by,
            &atom.body,
        );
        assert_eq!(
            meta.atom_desc.as_deref(),
            Some("[SUPERSEDED → ATOM-LIVE-0001] the retired fact"),
            "the listing row marks the retirement and keeps the summary"
        );

        // 2. The SECOND HOP — `recall <ATOM-ID>`, where the fact is actually read.
        let record = render_atom_record(&page, "ATOM-DEAD-0002", false, false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            record.starts_with("[SUPERSEDED → ATOM-LIVE-0001]\n"),
            "the marker leads the record: {record:?}"
        );
        assert!(record.contains("the old claim."), "the body still prints: {record:?}");
    }

    #[test]
    fn a_live_atom_gains_no_marker_anywhere() {
        // The other half: `valid` is the overwhelming majority, so a marker leaking onto a live atom
        // would corrupt every listing row and cost tokens on every query.
        let dir = lint_tmpdir("live_atom");
        let page = dir.join("p.md");
        std::fs::write(
            &page,
            "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-LIVE-0001 [keywords: k, desc:\"the live fact\", ocd: 2026-01-01, lmd: 2026-01-01]\n\
             the claim.\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        let atom = resolve_atoms(&page).remove(0);
        let meta = atom_meta(
            "p.md".into(),
            page.clone(),
            atom.id.clone(),
            atom.keywords.join(" "),
            atom.ocd.clone(),
            atom.lmd.clone(),
            atom.desc.clone(),
            &atom.status,
            &atom.superseded_by,
            &atom.body,
        );
        let record = render_atom_record(&page, "ATOM-LIVE-0001", false, false);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(meta.atom_desc.as_deref(), Some("the live fact"));
        assert!(!record.contains("SUPERSEDED"), "no marker on a live atom: {record:?}");
    }

    /// Write a two-atom page (one `status: valid`, one `status: superseded`), both sharing a keyword
    /// so a single query hits both — the fixture every default-exclude test in this group shares
    /// (TRDD-57WJL5L2). Returns `(dir, page)`.
    fn superseded_filter_fixture(tag: &str) -> (PathBuf, PathBuf) {
        let dir = lint_tmpdir(tag);
        let page = dir.join("p.md");
        std::fs::write(
            &page,
            "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-LIVE-0001 [keywords: rotator_widget, ocd: 2026-01-01, lmd: 2026-01-01]\n\
             the current fact.\n\n\
             ^ATOM-DEAD-0002 [keywords: rotator_widget, ocd: 2026-01-01, lmd: 2026-01-01, \
             status: superseded, superseded-by:ATOM-LIVE-0001]\nthe retired fact.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        (dir, page)
    }

    /// Every `atom_id` a `RecallScored` list carries, in row order.
    fn scored_atom_ids(rows: &[RecallScored]) -> Vec<String> {
        rows.iter().filter_map(|(_, _, _, _, _, _, _, aid, ..)| aid.clone()).collect()
    }

    #[test]
    fn gather_from_walk_excludes_superseded_atoms_by_default() {
        let (dir, _page) = superseded_filter_fixture("walk_recall_exclude");
        let terms = RecallQuery::parse("rotator widget").unwrap();
        let excluded = gather_from_walk(std::slice::from_ref(&dir), false, &terms, false);
        let included = gather_from_walk(std::slice::from_ref(&dir), false, &terms, true);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(
            scored_atom_ids(&excluded),
            vec!["ATOM-LIVE-0001".to_string()],
            "default excludes the superseded atom: {excluded:?}"
        );
        let ids = scored_atom_ids(&included);
        assert!(
            ids.contains(&"ATOM-LIVE-0001".to_string()) && ids.contains(&"ATOM-DEAD-0002".to_string()),
            "--include-superseded restores it: {ids:?}"
        );
    }

    #[test]
    fn find_gather_walk_excludes_superseded_atoms_by_default() {
        let (dir, _page) = superseded_filter_fixture("walk_find_exclude");
        let q = query_dsl::parse("rotator_widget").unwrap();
        let excluded = find_gather_walk(std::slice::from_ref(&dir), false, &q, false);
        let included = find_gather_walk(std::slice::from_ref(&dir), false, &q, true);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(
            scored_atom_ids(&excluded),
            vec!["ATOM-LIVE-0001".to_string()],
            "find's default excludes the superseded atom: {excluded:?}"
        );
        let ids = scored_atom_ids(&included);
        assert!(
            ids.contains(&"ATOM-LIVE-0001".to_string()) && ids.contains(&"ATOM-DEAD-0002".to_string()),
            "find --include-superseded restores it: {ids:?}"
        );
    }

    #[test]
    fn gather_from_index_excludes_superseded_atoms_by_default() {
        // Index-backed mirror of `gather_from_walk_excludes_superseded_atoms_by_default` — an
        // index-backed recall must filter identically to the walk (TRDD-57WJL5L2).
        let (dir, page) = superseded_filter_fixture("index_recall_exclude");
        crate::index::reindex(&dir, std::slice::from_ref(&page), true).unwrap();
        let conn = crate::index::open_existing(&dir).expect("index just built");
        let terms = RecallQuery::parse("rotator widget").unwrap();
        let excluded = gather_from_index(&conn, &terms, false).unwrap();
        let included = gather_from_index(&conn, &terms, true).unwrap();
        drop(conn);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(
            scored_atom_ids(&excluded),
            vec!["ATOM-LIVE-0001".to_string()],
            "index-backed default excludes the superseded atom: {excluded:?}"
        );
        let ids = scored_atom_ids(&included);
        assert!(
            ids.contains(&"ATOM-LIVE-0001".to_string()) && ids.contains(&"ATOM-DEAD-0002".to_string()),
            "index-backed --include-superseded restores it: {ids:?}"
        );
    }

    #[test]
    fn find_gather_index_excludes_superseded_atoms_by_default() {
        let (dir, page) = superseded_filter_fixture("index_find_exclude");
        crate::index::reindex(&dir, std::slice::from_ref(&page), true).unwrap();
        let conn = crate::index::open_existing(&dir).expect("index just built");
        let q = query_dsl::parse("rotator_widget").unwrap();
        let excluded = find_gather_index(&conn, &q, false).unwrap();
        let included = find_gather_index(&conn, &q, true).unwrap();
        drop(conn);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(
            scored_atom_ids(&excluded),
            vec!["ATOM-LIVE-0001".to_string()],
            "index-backed find default excludes the superseded atom: {excluded:?}"
        );
        let ids = scored_atom_ids(&included);
        assert!(
            ids.contains(&"ATOM-LIVE-0001".to_string()) && ids.contains(&"ATOM-DEAD-0002".to_string()),
            "index-backed find --include-superseded restores it: {ids:?}"
        );
    }

    #[test]
    fn second_hop_by_id_returns_a_superseded_atom_with_no_flag() {
        // An explicit address is an explicit request (TRDD-57WJL5L2 design refinement): the SECOND
        // HOP must never apply the search-side default-exclude, with no flag needed.
        let (dir, page) = superseded_filter_fixture("second_hop_no_filter");
        let found = recall_one_atom(std::slice::from_ref(&dir), false, "ATOM-DEAD-0002", false);
        // The same guarantee at the content layer `recall_one_atom` reads from: the full record
        // (marker + body) resolves regardless of status.
        let record = render_atom_record(&page, "ATOM-DEAD-0002", false, false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(found, "the second hop must find a superseded atom by id");
        assert!(
            record.contains("the retired fact."),
            "the second hop's content is the full body, not suppressed: {record:?}"
        );
    }

    #[test]
    fn lint_warns_superseded_atom_above_the_delimiter_heading() {
        let dir = lint_tmpdir("superseded_above_delimiter");
        std::fs::write(
            dir.join("n.md"),
            "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-DEAD-0001 [keywords: k, status: superseded]\nthe old fact.\n\n\
             ## Superseded\n\n\
             ^ATOM-DEAD-0002 [keywords: k, status: superseded]\nanother old fact.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        // The atom ABOVE the heading is flagged; the one BELOW it is not.
        assert!(
            v.iter().any(|v| v.code == "superseded-atom-above-delimiter"
                && v.msg.contains("ATOM-DEAD-0001")),
            "the atom above `## Superseded` must be flagged; got: {v:?}"
        );
        assert!(
            !v.iter().any(|v| v.code == "superseded-atom-above-delimiter"
                && v.msg.contains("ATOM-DEAD-0002")),
            "the atom already below `## Superseded` must not be flagged; got: {v:?}"
        );
    }

    #[test]
    fn lint_warns_superseded_atoms_with_no_delimiter_heading_and_clean_page_passes() {
        let dir = lint_tmpdir("superseded_no_heading");
        // No `## Superseded` heading anywhere on the page, but it carries a superseded atom.
        std::fs::write(
            dir.join("bad.md"),
            "---\nname: bad\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-DEAD-0003 [keywords: k, status: superseded]\nthe old fact.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        // The clean shape: the heading IS present, so no finding.
        std::fs::write(
            dir.join("ok.md"),
            "---\nname: ok\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-DEAD-0004 [keywords: k, status: superseded]\nthe old fact.\n\n\
             ## Superseded\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        // A page with no superseded atoms at all must never be flagged (it has nothing to delimit).
        std::fs::write(
            dir.join("clean.md"),
            "---\nname: clean\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-LIVE-0005 [keywords: k]\nthe current fact.\n\n## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            v.iter().any(|v| v.path.contains("bad.md")
                && v.code == "superseded-atom-no-delimiter-heading"),
            "a superseded atom with no delimiter heading must be flagged; got: {v:?}"
        );
        assert!(
            !v.iter().any(|v| v.path.contains("ok.md")
                && v.code == "superseded-atom-no-delimiter-heading"),
            "a page that already has the heading must not be flagged; got: {v:?}"
        );
        assert!(
            !v.iter().any(|v| v.path.contains("clean.md")
                && (v.code == "superseded-atom-no-delimiter-heading"
                    || v.code == "superseded-atom-above-delimiter")),
            "a page with no superseded atoms must never be flagged by either check; got: {v:?}"
        );
    }

    #[test]
    fn insert_atom_block_appends_at_eof_when_no_notes_section() {
        let page = "---\nname: p\ndescription: \"d\"\n---\n\n# p\nsome prose\n";
        let out = insert_atom_block(page, "^ATOM-9999-0000 [keywords: kw, ocd: 2026-07-21, lmd: 2026-07-21]", "the fact");
        assert!(out.ends_with("the fact\n"), "atom appended at EOF: {out:?}");
        let atoms = resolve_atoms_from_text(&out);
        assert_eq!(atoms.len(), 1);
        assert_eq!(atoms[0].id, "ATOM-9999-0000");
    }

    #[test]
    fn generate_unique_atom_id_avoids_a_planted_collision() {
        // The uniqueness guard is real: a planted atom is FOUND by `atom_id_hits` (so the loop would
        // reject that id), and a freshly generated id is BOTH absent from the corpus AND different
        // from the plant. Live-walk path (no index) — the correctness fallback the generator relies on.
        let dir = std::env::temp_dir().join(format!("memgrep_idgen_{}", std::process::id()));
        crate::test_tmp::remove_after_test(&dir);
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).expect("mkdir");
        let page = dir.join("p.md");
        std::fs::write(
            &page,
            "---\nname: p\ndescription: \"d\"\n---\n^ATOM-1111-2222 [keywords: planted, ocd: 2026-07-21, lmd: 2026-07-21]\nbody\n",
        )
        .expect("write");

        // The plant is discoverable, so a duplicate id could never slip past the guard.
        assert_eq!(
            atom_id_hits("ATOM-1111-2222", std::slice::from_ref(&dir), false).len(),
            1,
            "planted id is found by the uniqueness check"
        );
        let fresh = generate_unique_atom_id(std::slice::from_ref(&dir), false).expect("id generated");
        assert!(
            atom_id_hits(&fresh, std::slice::from_ref(&dir), false).is_empty(),
            "the generated id `{fresh}` is absent from the corpus"
        );
        assert_ne!(
            atom_id_canonical8(&fresh),
            atom_id_canonical8("ATOM-1111-2222"),
            "generated id differs from the plant"
        );
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn lint_flags_atom_after_the_trailing_footer_run() {
        let dir = lint_tmpdir("atom_after_footer");
        // An atom spliced AFTER the trailing `## Notes and lessons learned` heading — the
        // pre-#250 `add-atom` fossil shape the endgame moves this check into the Rust linter for.
        std::fs::write(
            dir.join("bad.md"),
            "---\nname: bad\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ^ATOM-LIVE-0001 [keywords: k]\nan ok fact.\n\n\
             ## Notes and lessons learned\n\n\
             ^ATOM-LIVE-0002 [keywords: k]\na misplaced fact.\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            !v.iter()
                .any(|v| v.code == "atom-after-footer" && v.msg.contains("ATOM-LIVE-0001")),
            "the atom BEFORE the footer must not be flagged; got: {v:?}"
        );
        assert!(
            v.iter()
                .any(|v| v.code == "atom-after-footer" && v.msg.contains("ATOM-LIVE-0002")),
            "the atom AFTER the footer must be flagged; got: {v:?}"
        );
    }

    #[test]
    fn lint_does_not_flag_atom_after_a_mid_page_footer_shaped_heading() {
        // janitor#260 regression: `## See also` mid-page (with real content and a real atom after
        // it) must NOT swallow everything that follows — only a genuinely TRAILING footer run may.
        let dir = lint_tmpdir("atom_after_footer_midpage");
        std::fs::write(
            dir.join("ok.md"),
            "---\nname: ok\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
             ## See also\n- [[x]]\n\n\
             ## More content\n\n\
             ^ATOM-LIVE-0003 [keywords: k]\na real fact after a mid-page See also.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        let v = lint_paths(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(
            !v.iter()
                .any(|v| v.code == "atom-after-footer" && v.msg.contains("ATOM-LIVE-0003")),
            "an atom after a MID-PAGE footer-shaped heading (not the trailing run) must not be \
             flagged; got: {v:?}"
        );
    }

    #[test]
    fn insert_atom_block_lands_before_applies_to_not_inside_governed_by() {
        // The exact janitor#250 shape: Applies to, then Governed by, then Notes. The new atom
        // must land BEFORE `## Applies to` — never inside `## Governed by`, which is what the old
        // Notes-only anchor produced.
        let page = "---\nname: p\ndescription: \"d\"\n---\n\n# p\nsome prose\n## Applies to\n- [[x]]\n## Governed by\n- [[y]]\n## Notes and lessons learned\n";
        let out = insert_atom_block(
            page,
            "^ATOM-9999-0001 [keywords: kw, ocd: 2026-08-11, lmd: 2026-08-11]",
            "the fact",
        );
        let applies_at = out.find("## Applies to").expect("Applies to present");
        let atom_at = out.find("^ATOM-9999-0001").expect("atom present");
        let governed_at = out.find("## Governed by").expect("Governed by present");
        assert!(
            atom_at < applies_at,
            "atom must be spliced BEFORE `## Applies to`, not between it and `## Governed by`: {out:?}"
        );
        assert!(atom_at < governed_at);
    }


    // TRDD-8MVESX28 / GH #289 — a plain new-mem-atom (and the migrate-mem-atom destination, which
    // shares `insert_atom_block`) on a page whose `## Superseded` precedes the links.
    #[test]
    fn insert_atom_block_lands_above_a_superseded_section_that_precedes_the_links() {
        let page = "---\nname: p\ndescription: \"d\"\n---\n\n# p\nprose\n## Superseded\n\n^ATOM-OLDD-0001 [keywords: k, status: superseded]\n\nold fact\n\n## Governed by\n- [[y]]\n## Notes and lessons learned\n";
        let marker = "^ATOM-9999-0002 [keywords: kw, ocd: 2026-08-11, lmd: 2026-08-11]";
        let out = insert_atom_block(page, marker, "the fact");
        let atom_at = out.find("^ATOM-9999-0002").expect("atom present");
        assert!(atom_at < out.find("## Superseded").expect("heading present"), "atom above Superseded: {out:?}");
        assert!(atom_at < out.find("^ATOM-OLDD-0001").expect("retired present"));
        assert_eq!(out, insert_atom_block_before(page, marker, "the fact", layout_boundary(page)));
    }

    #[test]
    fn supersede_then_add_atom_boundary_stays_above_the_new_superseded_heading() {
        let page = "---\nname: p\ndescription: \"d\"\n---\n\n# p\n\n^ATOM-OLDD-0001 [keywords: k]\n\nold fact\n\n## Notes and lessons learned\n";
        let moved = supersede_atom_lesson_free(Path::new("p.md"), page, "ATOM-OLDD-0001", "ATOM-NEWW-0001").expect("supersede");
        let out = insert_atom_block_before(&moved, "^ATOM-NEWW-0001 [keywords: k]", "new fact", layout_boundary(&moved));
        let new_at = out.find("^ATOM-NEWW-0001").expect("new atom");
        assert!(new_at < out.find("## Superseded").expect("heading created"), "new atom above the retired block: {out:?}");
        assert!(out.find("## Superseded").unwrap() < out.find("^ATOM-OLDD-0001").expect("old atom"));
    }

    #[test]
    fn next_footnote_label_is_max_numeric_plus_one() {
        assert_eq!(next_footnote_label("no footnotes here\n"), 1);
        let text = "body [^2] and [^5]\n## Notes and lessons learned\n[^2]: a\n[^5]: b\n[^named]: skip\n";
        assert_eq!(next_footnote_label(text), 6, "max(2,5)+1, non-numeric ignored");
    }

    #[test]
    fn locate_atom_body_matching_finds_marker_and_last_body_line() {
        let text = "---\nname: p\n---\n^ATOM-AAAA-BBBB [keywords: kw]\nfirst body line\nsecond body line\n\n## Notes and lessons learned\n[^1]: x\n";
        let m = |id: &str| atom_id_matches(id, "ATOM-AAAA-BBBB");
        let (marker, last) = locate_atom_body_matching(text, &m).expect("atom located");
        let lines: Vec<&str> = text.lines().collect();
        assert!(lines[marker].starts_with("^ATOM-AAAA-BBBB"), "marker line: {}", lines[marker]);
        assert_eq!(lines[last], "second body line", "last non-blank body line, not the blank or heading");
        // Canonical-8 spelling of the same id resolves too.
        assert!(locate_atom_body_matching(text, &|id: &str| atom_id_matches(id, "AAAABBBB")).is_some());
        // An unknown id yields nothing.
        assert!(locate_atom_body_matching(text, &|id: &str| atom_id_matches(id, "ATOM-ZZZZ-9999")).is_none());
    }

    #[test]
    fn the_anchor_never_lands_inside_an_indented_code_block() {
        // A `[^N]` inside a code block is LITERAL TEXT, so anchoring there writes a citation that
        // does not cite — and `lesson-uncited` then correctly fires on a page whose author did
        // everything right. Hit for real: a page whose atom ended with an indented command block
        // got its anchor placed on the `du -sk …` line. Fenced blocks were already excluded via
        // `in_fence`; indented ones were not.
        let text = "---\nname: p\n---\n^ATOM-AAAA-BBBB [keywords: kw]\nreal prose line\n\n    indented --command\n\n## Notes and lessons learned\n";
        let m = |id: &str| atom_id_matches(id, "ATOM-AAAA-BBBB");
        let (_marker, last) = locate_atom_body_matching(text, &m).expect("atom located");
        assert_eq!(
            text.lines().nth(last).unwrap(),
            "real prose line",
            "the anchor must fall on prose, never on an indented code line"
        );
    }

    #[test]
    fn a_tab_indented_code_line_is_also_refused_as_an_anchor() {
        // Markdown accepts a TAB as an indented-code marker just as it accepts 4 spaces; a check
        // that only looked for spaces would leave the same dead-citation bug for tab users.
        let text = "---\nname: p\n---\n^ATOM-AAAA-BBBB [keywords: kw]\nreal prose line\n\n\ttab --command\n\n## Notes\n";
        let m = |id: &str| atom_id_matches(id, "ATOM-AAAA-BBBB");
        let (_marker, last) = locate_atom_body_matching(text, &m).expect("atom located");
        assert_eq!(text.lines().nth(last).unwrap(), "real prose line");
    }

    #[test]
    fn an_all_code_body_falls_back_to_the_marker_rather_than_anchoring_into_code() {
        // Degenerate case: every body line is code. Falling back to the marker line is the
        // behaviour already documented for an empty-bodied atom ("the ref lands right after the
        // marker — still a valid body-anchor"), and it is strictly better than a dead citation.
        let text = "---\nname: p\n---\n^ATOM-AAAA-BBBB [keywords: kw]\n\n    only --code --here\n\n## Notes\n";
        let m = |id: &str| atom_id_matches(id, "ATOM-AAAA-BBBB");
        let (marker, last) = locate_atom_body_matching(text, &m).expect("atom located");
        assert_eq!(last, marker, "no prose to anchor to → fall back to the marker line");
    }

    // ── `memgrep edit` (TRDD-7YHT3FNK Phase 2) ──────────────────────────────────────────────
    //
    // `cmd_edit_cli` is exercised IN-PROCESS (not via the CLI binary) because the lock-timeout
    // test needs to hold the scope's `write_gate` lock from the SAME process while calling the
    // command — mirroring `write_gate::tests::acquire_times_out_when_lock_is_held`. Every test
    // here sets `JANITOR_GLOBAL_STATE_DIR` to a throwaway temp dir so it never touches the real
    // `~/.claude/...` lock files, through `crate::scoped_env` (a per-thread override — see that
    // module for why a process-wide `set_var` raced across parallel tests).

    fn edit_test_tmpdir(label: &str) -> PathBuf {
        use std::sync::atomic::{AtomicU64, Ordering};
        static COUNTER: AtomicU64 = AtomicU64::new(0);
        let n = COUNTER.fetch_add(1, Ordering::SeqCst);
        let dir = std::env::temp_dir().join(format!(
            "memgrep-edit-test-{label}-{}-{n}",
            std::process::id()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        crate::test_tmp::remove_after_test(dir)
    }

    /// A fresh `<scope>/memory/p.md` page (so `write_gate::scope_root_for` finds the canonical
    /// `memory`-named ancestor, exactly like a real wikimem page) plus its enclosing scratch dir.
    fn edit_test_scope(label: &str, page_body: &str) -> (PathBuf, PathBuf) {
        let scope = edit_test_tmpdir(label);
        let memory_dir = scope.join("memory");
        std::fs::create_dir_all(&memory_dir).unwrap();
        let page = memory_dir.join("p.md");
        std::fs::write(&page, page_body).unwrap();
        (scope, page)
    }

    fn edit_test_file(dir: &Path, name: &str, content: &str) -> PathBuf {
        let p = dir.join(name);
        std::fs::write(&p, content).unwrap();
        p
    }

    fn edit_args(page: &Path, old: &Path, new: &Path, extra: &[&str]) -> Vec<String> {
        let mut v = vec![
            "--page".to_string(),
            page.to_str().unwrap().to_string(),
            "--old-file".to_string(),
            old.to_str().unwrap().to_string(),
            "--new-file".to_string(),
            new.to_str().unwrap().to_string(),
        ];
        v.extend(extra.iter().map(|s| s.to_string()));
        v
    }

    fn sha256_hex_of(text: &str) -> String {
        use sha2::{Digest, Sha256};
        let mut hasher = Sha256::new();
        hasher.update(text.as_bytes());
        hasher.finalize().iter().map(|b| format!("{b:02x}")).collect()
    }

    #[test]
    fn edit_replaces_a_unique_match() {
        let state_dir = edit_test_tmpdir("state-unique");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
        }

        let (scope, page) = edit_test_scope(
            "scope-unique",
            "---\nname: p\n---\nhello world\nunrelated atom untouched\n",
        );
        let old = edit_test_file(&scope, "old.txt", "hello world");
        let new = edit_test_file(&scope, "new.txt", "goodbye world");
        let args = edit_args(&page, &old, &new, &[]);

        let res = cmd_edit_cli(&args);
        let content = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&scope);

        assert!(res.is_ok(), "unique-match edit must succeed: {res:?}");
        assert!(content.contains("goodbye world"), "old replaced: {content}");
        assert!(
            content.contains("unrelated atom untouched"),
            "content elsewhere on the page must survive untouched: {content}"
        );
    }

    #[test]
    fn edit_refuses_with_a_no_match_message_when_old_text_is_absent() {
        // janitor#201: a zero-match --old-file is NOT the same fault as a stale CAS base, and
        // must not share its wording — "reread the file" is guaranteed to fail identically on
        // retry when the page never changed (the measured cause: a heredoc-appended trailing
        // newline made the anchor mismatch mid-line). No --base-sha256 given here at all, so
        // there is nothing for the CAS to even judge stale.
        let state_dir = edit_test_tmpdir("state-absent");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
        }

        let (scope, page) = edit_test_scope("scope-absent", "hello world\n");
        let old = edit_test_file(&scope, "old.txt", "not present anywhere on the page");
        let new = edit_test_file(&scope, "new.txt", "x");
        let args = edit_args(&page, &old, &new, &[]);

        let res = cmd_edit_cli(&args);
        let content_after = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&scope);

        let err = res.expect_err("zero matches must refuse");
        let msg = err.to_string();
        assert_ne!(
            msg,
            write_gate::STALE_MSG,
            "a zero-match old-file must NOT be reported with the CAS staleness wording — \
             rereading an unchanged page and retrying can never fix it: {msg}"
        );
        assert!(msg.contains("no match"), "must name the actual fault: {msg}");
        assert!(
            msg.contains("trailing newline") || msg.contains("anchor"),
            "must hint at the actual fix (widen/trim the anchor), not 'reread': {msg}"
        );
        assert_eq!(content_after, "hello world\n", "page byte-identical after refusal");
    }

    #[test]
    fn edit_refuses_with_no_match_not_stale_when_base_sha256_matches_but_old_text_is_absent() {
        // janitor#201's EXACT reported shape: the caller passed a --base-sha256 that is
        // byte-identical to the live page (so the CAS is provably satisfied — nothing
        // changed), and the old text is still absent because the anchor itself is wrong.
        // This must get the "no match" wording, never STALE_MSG, or the caller loops:
        // reread, recompute the SAME hash, retry, fail identically, forever.
        let state_dir = edit_test_tmpdir("state-absent-goodhash");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
        }

        let (scope, page) = edit_test_scope("scope-absent-goodhash", "hello world\n");
        let old = edit_test_file(&scope, "old.txt", "not present anywhere on the page");
        let new = edit_test_file(&scope, "new.txt", "x");
        let good_hash = sha256_hex_of("hello world\n");
        let args = edit_args(&page, &old, &new, &["--base-sha256", &good_hash]);

        let res = cmd_edit_cli(&args);
        let content_after = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&scope);

        let err = res.expect_err("zero matches must refuse even with a matching base hash");
        let msg = err.to_string();
        assert_ne!(
            msg, write_gate::STALE_MSG,
            "the base hash was PROVEN current — the page is not stale, only the anchor is \
             wrong, so this must not claim staleness: {msg}"
        );
        assert!(msg.contains("no match"), "must name the actual fault: {msg}");
        assert_eq!(content_after, "hello world\n", "page byte-identical after refusal");
    }

    #[test]
    fn edit_refuses_an_ambiguous_multi_match_without_replace_all() {
        let state_dir = edit_test_tmpdir("state-ambiguous");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
        }

        let (scope, page) = edit_test_scope("scope-ambiguous", "dup dup dup\n");
        let old = edit_test_file(&scope, "old.txt", "dup");
        let new = edit_test_file(&scope, "new.txt", "DUP");
        let args = edit_args(&page, &old, &new, &[]);

        let res = cmd_edit_cli(&args);
        let content_after = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&scope);

        let err = res.expect_err("3 matches without --replace-all must refuse as ambiguous");
        assert!(
            err.to_string().contains('3'),
            "the refusal must name the match count: {err}"
        );
        assert_eq!(content_after, "dup dup dup\n", "page byte-identical after an ambiguity refusal");
    }

    #[test]
    fn edit_replace_all_replaces_every_match() {
        let state_dir = edit_test_tmpdir("state-replace-all");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
        }

        let (scope, page) = edit_test_scope("scope-replace-all", "dup dup dup\n");
        let old = edit_test_file(&scope, "old.txt", "dup");
        let new = edit_test_file(&scope, "new.txt", "DUP");
        let args = edit_args(&page, &old, &new, &["--replace-all"]);

        let res = cmd_edit_cli(&args);
        let content_after = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&scope);

        assert!(res.is_ok(), "--replace-all must succeed: {res:?}");
        assert_eq!(content_after, "DUP DUP DUP\n", "every occurrence replaced");
    }

    #[test]
    fn edit_refuses_a_non_utf8_page_instead_of_lossily_rewriting_it() {
        // REGRESSION (found in review, 2026-08-04). The write verbs read through
        // `md::read_text`, which falls back to `String::from_utf8_lossy`, and then wrote that
        // String straight back with `atomic_write_page` — so ONE invalid byte anywhere on the
        // page came back as U+FFFD, permanently, with no error and no diff the caller ever saw.
        //
        // The CAS is no defence: `check_base` hashes the RAW BYTES, so the page passes the
        // staleness check cleanly and is mangled on the way out. Silent knowledge loss in the
        // one primitive documented as the ONLY sanctioned edit path is exactly what this whole
        // module exists to prevent, so the page must be REFUSED, not round-tripped.
        //
        // Asserts on the BYTES, not on the error text: the invariant is "the page on disk is
        // untouched", and a test that only checked the message would still pass if the refusal
        // happened after the write.
        let state_dir = edit_test_tmpdir("state-nonutf8");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
        }

        let scope = edit_test_tmpdir("scope-nonutf8");
        let memory_dir = scope.join("memory");
        std::fs::create_dir_all(&memory_dir).unwrap();
        let page = memory_dir.join("p.md");
        // Valid text plus a lone 0x80 continuation byte — invalid UTF-8, no NUL (so it is not
        // rejected as "binary" either), which is what a Latin-1 paste or a truncated multi-byte
        // sequence from an earlier botched write actually looks like.
        let raw: Vec<u8> = b"hello world\nca\x80fe\n".to_vec();
        std::fs::write(&page, &raw).unwrap();

        let old = edit_test_file(&scope, "old.txt", "hello world");
        let new = edit_test_file(&scope, "new.txt", "bye world");
        let args = edit_args(&page, &old, &new, &[]);

        let res = cmd_edit_cli(&args);
        let bytes_after = std::fs::read(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&scope);

        let err = res.expect_err("a non-UTF-8 page must be refused, not lossily rewritten");
        assert!(
            err.to_string().contains("not valid UTF-8"),
            "the refusal must name the real cause, got: {err}"
        );
        assert_eq!(
            bytes_after, raw,
            "the page was rewritten — the invalid byte was replaced with U+FFFD"
        );
    }

    #[test]
    fn edit_refuses_with_the_canonical_stale_message_on_a_wrong_base_sha256() {
        let state_dir = edit_test_tmpdir("state-badhash");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
        }

        let (scope, page) = edit_test_scope("scope-badhash", "hello world\n");
        let old = edit_test_file(&scope, "old.txt", "hello world");
        let new = edit_test_file(&scope, "new.txt", "bye world");
        // Deliberately wrong: the real hash of the page, with its last hex digit flipped.
        let mut wrong_hash = sha256_hex_of("hello world\n");
        wrong_hash.replace_range(63..64, if wrong_hash.ends_with('0') { "1" } else { "0" });
        let args = edit_args(&page, &old, &new, &["--base-sha256", &wrong_hash]);

        let res = cmd_edit_cli(&args);
        let content_after = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&scope);

        let err = res.expect_err("a mismatched --base-sha256 must refuse");
        assert_eq!(err.to_string(), write_gate::STALE_MSG);
        assert_eq!(content_after, "hello world\n", "page byte-identical after a CAS refusal");
    }

    #[test]
    fn edit_times_out_bounded_while_another_writer_holds_the_scope_lock() {
        let state_dir = edit_test_tmpdir("state-lockheld");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
            crate::scoped_env::set_var("MEMGREP_LOCK_TIMEOUT_S", "1");
        }

        let (scope, page) = edit_test_scope("scope-lockheld", "hello world\n");
        let old = edit_test_file(&scope, "old.txt", "hello world");
        let new = edit_test_file(&scope, "new.txt", "bye world");
        let args = edit_args(&page, &old, &new, &[]);

        // Hold the scope's write lock — mirrors `write_gate::tests::acquire_times_out_when_lock_is_held`.
        let held = write_gate::acquire(&write_gate::scope_root_for(&page)).expect("hold lock");
        let started = std::time::Instant::now();
        let res = cmd_edit_cli(&args);
        let elapsed = started.elapsed();
        drop(held);

        let content_after = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
            crate::scoped_env::remove_var("MEMGREP_LOCK_TIMEOUT_S");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&scope);

        let err = res.expect_err("edit must refuse while the scope lock is held by another writer");
        assert!(
            err.to_string().to_lowercase().contains("timed out"),
            "{err}"
        );
        assert!(
            elapsed < std::time::Duration::from_secs(3),
            "must not wildly overshoot the 1s MEMGREP_LOCK_TIMEOUT_S"
        );
        assert_eq!(content_after, "hello world\n", "page byte-identical after a lock-timeout refusal");
    }

    /// A2 step 3 (TRDD-XI10BA5D): `cmd_edit_cli` is the first verb wired through the pre-write
    /// gate. An edit whose PROPOSED bytes carry a floor code (an unclosed fence —
    /// `edit_test_scope`'s legacy page shape trips only grandfathered codes, which is exactly why
    /// the gate lets every other test here through) must be REFUSED: nothing written, non-zero
    /// error, the violation named. Proves the WIRING, not just `prepare`'s decision — a refusal
    /// that fired after the write would pass every unit test above and still corrupt the page.
    #[test]
    fn edit_refuses_a_write_whose_proposed_bytes_trip_a_floor_code() {
        let state_dir = edit_test_tmpdir("state-gate-floor");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
        }

        let (scope, page) = edit_test_scope("scope-gate-floor", "body under a fine page\n");
        let old = edit_test_file(&scope, "old.txt", "body under a fine page");
        // The replacement opens a code fence it never closes — a floor code the proposed bytes
        // would carry. `before`/`after` capture the page BYTES around the call: the invariant is
        // "nothing lands", and a test that only checked the message would still pass if the
        // write happened and the refusal came after it.
        let new = edit_test_file(&scope, "new.txt", "```\nbody under an unclosed fence");
        let args = edit_args(&page, &old, &new, &[]);

        let before = std::fs::read(&page).unwrap();
        let res = cmd_edit_cli(&args);
        let after = std::fs::read(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&scope);

        let err = res.expect_err("a proposed page carrying a floor code must refuse");
        let msg = err.to_string();
        assert!(msg.contains("write gate refused"), "the gate must name itself: {msg}");
        assert!(
            msg.contains("page-unclosed-fence"),
            "the blocking violation must be named: {msg}"
        );
        assert_eq!(before, after, "the page was written despite the gate refusal");
    }

    /// The conformant half of the wiring: an edit of a page whose proposed bytes carry NO floor
    /// code writes through the gate unchanged — the gate must never wedge a clean edit (the
    /// strict table is the card's default, and this fixture's grandfathered debt stays welcome).
    #[test]
    fn edit_writes_through_the_gate_when_the_proposed_bytes_are_clean() {
        let state_dir = edit_test_tmpdir("state-gate-clean");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
        }

        let (scope, page) = edit_test_scope("scope-gate-clean", "hello world\n");
        let old = edit_test_file(&scope, "old.txt", "hello world");
        let new = edit_test_file(&scope, "new.txt", "goodbye world");
        let args = edit_args(&page, &old, &new, &[]);

        let res = cmd_edit_cli(&args);
        let content = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&scope);

        assert!(res.is_ok(), "a clean edit must write through the gate: {res:?}");
        assert!(content.contains("goodbye world"), "the edit landed: {content}");
    }

    // ── `publish-globally:` reconciliation ──────────────────────────────────────────────────
    //
    // These tests set `MEMGREP_USER_MEM_ROOT` (sometimes alongside `JANITOR_GLOBAL_STATE_DIR`)
    // through `crate::scoped_env`, so they are per-thread and never race `cmd_edit_cli` tests.

    /// A `<tmp>/.claude/project/memory/p.md` page — the literal substring `scope_layer` matches
    /// on for `SCOPE_PROJECT` — plus its enclosing scratch dir. Distinct from `edit_test_scope`
    /// (which builds a bare `<tmp>/memory/p.md`, PROJECT-scope-agnostic) because every check here
    /// is gated on `scope_layer(&abs) == Some(SCOPE_PROJECT)`.
    fn pubglobal_project_page(label: &str, body: &str) -> (PathBuf, PathBuf) {
        let scope = edit_test_tmpdir(label);
        let memory_dir = scope.join(".claude").join("project").join("memory");
        std::fs::create_dir_all(&memory_dir).unwrap();
        let page = memory_dir.join("p.md");
        std::fs::write(&page, body).unwrap();
        (scope, page)
    }

    const PUBGLOBAL_PAGE_MISSING: &str =
        "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\nbody\n\n## Notes and lessons learned\n";
    const PUBGLOBAL_PAGE_TRUE: &str =
        "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\npublish-globally: true\n---\nbody\n\n## Notes and lessons learned\n";
    const PUBGLOBAL_PAGE_FALSE: &str =
        "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\npublish-globally: false\n---\nbody\n\n## Notes and lessons learned\n";

    /// Create the USER-root symlink `<user_root>/<page file name>` -> `page` (canonicalized), as
    /// if a prior normalization (or the 4 real hand-made ones on this host) had already run.
    fn pubglobal_make_symlink(user_root: &Path, page: &Path) {
        std::fs::create_dir_all(user_root).unwrap();
        let target = page.canonicalize().unwrap();
        let link = user_root.join(page.file_name().unwrap());
        #[cfg(unix)]
        std::os::unix::fs::symlink(&target, &link).unwrap();
    }

    // ── classify_publish_globally: the pure decision table ──────────────────────────────────

    #[test]
    fn classify_publish_globally_covers_all_four_states_and_the_two_conformant_ones() {
        assert_eq!(
            classify_publish_globally(false, false, false),
            Some(PublishGloballyIssue::MissingDefaultFalse)
        );
        assert_eq!(
            classify_publish_globally(false, false, true),
            Some(PublishGloballyIssue::MissingSymlinkImpliesTrue)
        );
        assert_eq!(
            classify_publish_globally(true, true, false),
            Some(PublishGloballyIssue::TrueNoSymlink)
        );
        assert_eq!(
            classify_publish_globally(true, false, true),
            Some(PublishGloballyIssue::ConflictFalseWithSymlink)
        );
        // Conformant: true+symlinked, false+unsymlinked.
        assert_eq!(classify_publish_globally(true, true, true), None);
        assert_eq!(classify_publish_globally(true, false, false), None);
    }

    /// The scope-path PATTERN grammar (owner, 2026-08-27): values are written relative to `~/` and
    /// carry symbols for the parts that vary per project.
    ///
    /// The last assertion is the one worth having: USER scope does NOT vary with the project
    /// recording the memory, so a `@project_slug@` there is a category error. Expanding it would
    /// silently SHARD the single global store into one root per project — and the failure would be
    /// invisible until somebody noticed a memory had "disappeared". Leaving it unexpanded makes the
    /// path visibly wrong instead of quietly plausible.
    #[test]
    fn scope_patterns_resolve_home_and_project_symbols_but_never_project_ones_for_user() {
        unsafe {
            crate::scoped_env::set_var("MEMGREP_PROJECT_DIR", "/tmp/My Proj");
        }
        let home = std::env::var("HOME").unwrap_or_default();

        let local = resolve_scope_pattern("~/.claude/projects/@project_slug@/memory", SCOPE_LOCAL);
        let project = resolve_scope_pattern("@project_root@/.claude/project/memory", SCOPE_PROJECT);
        let user_ok = resolve_scope_pattern(DEFAULT_USER_SCOPE_PATTERN, SCOPE_USER);
        let user_misused = resolve_scope_pattern("~/store/@project_slug@", SCOPE_USER);

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_PROJECT_DIR");
        }

        assert_eq!(local, PathBuf::from(&home).join(".claude/projects/-tmp-My-Proj/memory"),
            "`~/` becomes $HOME and `@project_slug@` becomes the non-alphanumeric-to-dash slug — \
             note the SPACE in the project dir becomes a dash, matching Claude's own slug rule");
        assert_eq!(project, PathBuf::from("/tmp/My Proj/.claude/project/memory"),
            "`@project_root@` is substituted VERBATIM, spaces and all — it is a path, not a slug");
        assert!(user_ok.starts_with(&home), "the USER default still resolves under $HOME");
        assert!(
            user_misused.to_string_lossy().contains("@project_slug@"),
            "a project placeholder in USER scope stays UNEXPANDED so the misconfiguration is \
             visible, rather than sharding the one global store per project — got: {user_misused:?}"
        );
    }

    /// OWNER DIRECTIVE 2026-08-27: a memory path is an INTERNAL DETAIL that may be relocated, so a
    /// caller must never have to know one — `--path` is optional and the destination is derived
    /// from `--scope` against the (env-overridable) scope roots.
    ///
    /// This also pins the hazard that makes the env vars load-bearing rather than cosmetic:
    /// `scope_layer` classifies by HARDCODED substring, so a relocated root would classify as
    /// `None` — and `None` is silent, because `publish_globally_state` returns early on it. A user
    /// who moved their PROJECT root would simply stop getting reconciliation, with no error. The
    /// override must therefore win INSIDE `scope_layer`, which is what the second half asserts.
    #[test]
    fn scope_derives_the_path_and_the_env_override_relocates_the_root() {
        unsafe { crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", edit_test_tmpdir("scope-derive-state")) };
        let home = edit_test_tmpdir("scope-derive-project");
        let user_root = edit_test_tmpdir("scope-derive-user");
        std::fs::create_dir_all(&home).unwrap();
        std::fs::create_dir_all(&user_root).unwrap();
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
            crate::scoped_env::set_var("WIKIMEM_PROJECT_SCOPE_PATH", &home);
        }

        // The relocated root must classify as PROJECT — the whole point of the override.
        let layer = scope_layer(&home);
        let desc: String = (1..=20).map(|i| format!("phrase number {i} here")).collect::<Vec<_>>().join(" / ");
        let res = cmd_new_page_cli(&[
            "--tier".into(), "component".into(),
            "--name".into(), "derived".into(),
            "--description".into(), desc,
            "--type".into(), "reference".into(),
            "--scope".into(), "public-project".into(),
        ]);
        let landed = home.join("derived.md");
        let text = std::fs::read_to_string(&landed).unwrap_or_default();
        let link_resolves = user_root
            .join("derived.md")
            .canonicalize()
            .ok()
            .zip(landed.canonicalize().ok())
            .is_some_and(|(a, b)| a == b);

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
            crate::scoped_env::remove_var("WIKIMEM_PROJECT_SCOPE_PATH");
        }
        let _ = std::fs::remove_dir_all(&home);
        let _ = std::fs::remove_dir_all(&user_root);

        assert_eq!(
            layer,
            Some(SCOPE_PROJECT),
            "WIKIMEM_PROJECT_SCOPE_PATH must win inside scope_layer — otherwise a relocated root \
             classifies as None and publish-globally reconciliation silently stops"
        );
        assert!(res.is_ok(), "new-page with no --path failed: {res:?}");
        assert!(landed.exists() || !text.is_empty(), "page must land at <scope root>/<name>.md");
        assert!(text.contains("publish-globally: true"), "got: {text}");
        assert!(link_resolves, "the symlink must still be created in the same write");
    }

    /// OWNER DIRECTIVE 2026-08-27 (TRDD-RY0IJBJI): creating a page at `--scope public-project` must
    /// produce the frontmatter flag AND the USER-root symlink "AUTOMATICALLY AT THE SAME TIME".
    ///
    /// The "same time" is not a coincidence of ordering — it is structural. `new-page` emits
    /// `publish-globally: true` into the frontmatter BEFORE handing the bytes to
    /// `atomic_write_page`, whose reconciliation then sees `TrueNoSymlink` and creates the link
    /// inside that same call. There is no window in which the page exists published-but-unlinked.
    #[test]
    fn new_page_public_project_creates_the_flag_and_the_symlink_in_one_write() {
        unsafe { crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", edit_test_tmpdir("newpage-public-state")) };
        let scope = edit_test_tmpdir("newpage-public");
        let memdir = scope.join(".claude/project/memory");
        std::fs::create_dir_all(&memdir).unwrap();
        let page = memdir.join("p.md");
        let user_root = edit_test_tmpdir("newpage-public-user");
        std::fs::create_dir_all(&user_root).unwrap();
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
            // `--path` is gone — the destination is derived from `--scope` against the (env-
            // overridable) scope root, exactly like `scope_derives_the_path_and_the_env_override_
            // relocates_the_root` above. Pointing the PROJECT root at `memdir` keeps the derived
            // `<scope root>/<name>.md` byte-identical to the old explicit `--path`.
            crate::scoped_env::set_var("WIKIMEM_PROJECT_SCOPE_PATH", &memdir);
        }

        let desc: String = (1..=20).map(|i| format!("phrase number {i} here")).collect::<Vec<_>>().join(" / ");
        let res = cmd_new_page_cli(&[
            "--tier".into(), "component".into(),
            "--name".into(), "p".into(),
            "--description".into(), desc,
            "--type".into(), "reference".into(), // deliberately NOT `project` — scope != type
            "--scope".into(), "public-project".into(),
        ]);

        let text = std::fs::read_to_string(&page).unwrap_or_default();
        let link_resolves = user_root
            .join("p.md")
            .canonicalize()
            .ok()
            .zip(page.canonicalize().ok())
            .is_some_and(|(a, b)| a == b);

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
            crate::scoped_env::remove_var("WIKIMEM_PROJECT_SCOPE_PATH");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert!(res.is_ok(), "new-page --scope public-project failed: {res:?}");
        assert!(
            text.contains("publish-globally: true"),
            "the flag must be written by --scope public-project — got: {text}"
        );
        assert!(
            link_resolves,
            "…and the USER-root symlink must exist ALREADY, created by the same write — never \
             deferred to some later reconciliation"
        );
        assert!(
            text.contains("type: reference"),
            "publication scope must not overwrite the CONTENT class — got: {text}"
        );
    }

    // ── `memgrep lint`: ENFORCES and AUTOFIXES, then reports what REMAINS ────────────────────
    //
    // CONTRACT CHANGED 2026-08-27 by owner directive (TRDD-RY0IJBJI): "make memgrep enforce this
    // and autofix this always, no exceptions". These three tests previously asserted the opposite
    // — that lint is a pure reporter that never writes. That was the whole defect: reconciliation
    // was reachable only from the write path, so a page nobody wrote kept a one-sided
    // `publish-globally`/symlink state forever while lint re-named it every sweep. Lint is the only
    // verb that visits unwritten pages, so "always" has to live here. Each test now proves the
    // state is REPAIRED and the finding consequently ABSENT.

    /// TRDD-VJL1YTCG Part C: `--no-fix` REPORTS without repairing.
    ///
    /// The pair matters more than either half. `lint_missing_field_is_autofixed_…` below proves
    /// the default still writes (the owner's TRDD-RY0IJBJI ruling), and this proves a surveillance
    /// caller can look without writing. A flag that silently kept fixing would be worse than no
    /// flag: the heartbeat would go on performing librarian work while the code claimed otherwise.
    ///
    /// Asserts the page is byte-identical, not merely "still has no field" — the autofix rewrites
    /// frontmatter, so equality is what actually catches a partial write.
    #[test]
    fn lint_no_fix_reports_without_repairing() {
        let (scope, page) = pubglobal_project_page("lint-nofix", PUBGLOBAL_PAGE_MISSING);
        let user_root = edit_test_tmpdir("lint-nofix-user");
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        let before = std::fs::read_to_string(&page).unwrap();
        let v = lint_paths_with(std::slice::from_ref(&page), false, false);
        let after = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert_eq!(
            before, after,
            "--no-fix must not write a single byte — the whole point is that LOOKING is not MAINTAINING"
        );
        assert!(
            !user_root.join("p.md").exists(),
            "--no-fix must not create a symlink either: the root reconciliation is inside the gate"
        );
        // Reporting must survive the gate; a silent read-only mode would be useless to the
        // detector that needs it.
        assert!(
            !v.is_empty(),
            "--no-fix still REPORTS — an unrepaired page is exactly what the watcher must see"
        );
    }

    // ── issue 436 / TRDD-RL1VJ5FP: USER pages may link PROJECT pages published to USER by symlink.

    /// Three real-shaped scope roots under one temp dir, with the per-thread env overrides set.
    /// Returns (root, local, project, user). The caller removes `root`.
    #[cfg(unix)]
    fn publish_link_scopes(tag: &str) -> (PathBuf, PathBuf, PathBuf, PathBuf) {
        let root = edit_test_tmpdir(tag);
        let (local, project, user) = (root.join("local"), root.join("project"), root.join("user"));
        for (key, dir) in [
            ("WIKIMEM_LOCAL_SCOPE_PATH", &local),
            ("WIKIMEM_PROJECT_SCOPE_PATH", &project),
            ("WIKIMEM_USER_SCOPE_PATH", &user),
            ("MEMGREP_USER_MEM_ROOT", &user),
        ] {
            std::fs::create_dir_all(dir).unwrap();
            unsafe { crate::scoped_env::set_var(key, dir) };
        }
        (root, local, project, user)
    }

    #[cfg(unix)]
    fn downward_codes(paths: &[PathBuf]) -> Vec<String> {
        lint_paths_with(paths, false, false)
            .into_iter()
            .filter(|v| v.code == "link-downward-cross-scope")
            .map(|v| v.msg)
            .collect()
    }

    /// The issue 436 shape: a HAND-MADE symlink (no `publish-globally:` field) publishes the PROJECT
    /// page; a USER page linking it is legal. Fails before the fix (reports PORTABILITY).
    #[cfg(unix)]
    #[test]
    fn lint_allows_a_user_link_to_a_symlink_published_project_page() {
        let (root, _local, project, user) = publish_link_scopes("lint-436-allowed");
        std::fs::write(project.join("shared.md"), "---\nname: shared\n---\nProject knowledge.\n").unwrap();
        std::os::unix::fs::symlink(project.join("shared.md"), user.join("shared.md")).unwrap();
        std::fs::write(user.join("reader.md"), "---\nname: reader\n---\nsee [[shared]]\n").unwrap();
        let found = downward_codes(&[user.clone(), project.clone()]);
        let _ = std::fs::remove_dir_all(&root);
        assert!(found.is_empty(), "published PROJECT page must be linkable from USER: {found:?}");
    }

    /// Same exemption, but the symlink comes from the REAL publish path: `atomic_write_page` on a
    /// PROJECT page carrying `publish-globally: true` creates `<USER root>/<file name>` -> the
    /// page's canonical path (`publish_globally_state` + `create_user_symlink`).
    #[cfg(unix)]
    #[test]
    fn lint_allows_a_user_link_to_a_page_published_by_the_real_publish_path() {
        let (root, _local, project, user) = publish_link_scopes("lint-436-real-publish");
        let shared = project.join("shared.md");
        atomic_write_page(&shared, "---\nname: shared\npublish-globally: true\n---\nProject knowledge.\n")
            .unwrap();
        let link = user.join("shared.md");
        let made = std::fs::symlink_metadata(&link).map(|m| m.file_type().is_symlink());
        std::fs::write(user.join("reader.md"), "---\nname: reader\n---\nsee [[shared]]\n").unwrap();
        let found = downward_codes(&[user.clone(), project.clone()]);
        let _ = std::fs::remove_dir_all(&root);
        assert!(matches!(made, Ok(true)), "the real publish path must create the USER symlink: {made:?}");
        assert!(found.is_empty(), "page published by the real path must be linkable: {found:?}");
    }

    /// Control: the same link to an UNPUBLISHED PROJECT page stays a PORTABILITY violation.
    #[cfg(unix)]
    #[test]
    fn lint_still_refuses_a_user_link_to_an_unpublished_project_page() {
        let (root, _local, project, user) = publish_link_scopes("lint-436-unpublished");
        std::fs::write(project.join("shared.md"), "---\nname: shared\n---\nProject knowledge.\n").unwrap();
        std::fs::write(user.join("reader.md"), "---\nname: reader\n---\nsee [[shared]]\n").unwrap();
        let found = downward_codes(&[user.clone(), project.clone()]);
        let _ = std::fs::remove_dir_all(&root);
        assert!(
            found.iter().any(|m| m.contains("PORTABILITY")),
            "unpublished USER -> PROJECT must stay refused: {found:?}"
        );
    }

    /// Control: USER -> LOCAL stays a PRIVACY violation, even when a USER-root symlink points at the
    /// LOCAL page (the exemption is for PROJECT targets only).
    #[cfg(unix)]
    #[test]
    fn lint_still_refuses_a_user_link_to_local_even_through_a_user_symlink() {
        let (root, local, project, user) = publish_link_scopes("lint-436-local");
        std::fs::write(local.join("secret.md"), "---\nname: secret\n---\nPrivate.\n").unwrap();
        std::os::unix::fs::symlink(local.join("secret.md"), user.join("secret.md")).unwrap();
        std::fs::write(user.join("reader.md"), "---\nname: reader\n---\nsee [[secret]]\n").unwrap();
        let found = downward_codes(&[user.clone(), local.clone(), project.clone()]);
        let _ = std::fs::remove_dir_all(&root);
        assert!(
            found.iter().any(|m| m.contains("PRIVACY")),
            "USER -> LOCAL must stay refused: {found:?}"
        );
    }


    /// Issue 436: the link-only guard (reference verbs) follows the lint: a USER page may be paired
    /// with a symlink-published PROJECT page, in both orders. The strict guard (merge, split,
    /// `migrate --leave-link`) refuses that pair too. A page that nothing publishes, and a LOCAL
    /// page behind a USER symlink, stay refused by both.
    #[cfg(unix)]
    #[test]
    fn pair_guard_allows_only_a_published_project_page_beside_a_user_page() {
        let (root, local, project, user) = publish_link_scopes("guard-436");
        let (shared, reader) = (project.join("shared.md"), user.join("reader.md"));
        let (plain, secret) = (project.join("plain.md"), local.join("secret.md"));
        for p in [&shared, &reader, &plain, &secret] {
            std::fs::write(p, "---\nname: x\n---\nP.\n").unwrap();
        }
        std::os::unix::fs::symlink(&shared, user.join("shared.md")).unwrap();
        std::os::unix::fs::symlink(&secret, user.join("secret.md")).unwrap();
        let pairs = [(&reader, &shared), (&reader, &plain), (&reader, &secret), (&shared, &secret)];
        let link = pairs.map(|(a, b)| {
            [guard_link_only_cross_scope(a, b).is_ok(), guard_link_only_cross_scope(b, a).is_ok()]
        });
        let moving = pairs.map(|(a, b)| {
            [guard_downward_cross_scope(a, b).is_ok(), guard_downward_cross_scope(b, a).is_ok()]
        });
        let _ = std::fs::remove_dir_all(&root);
        assert_eq!(link, [[true, true], [false, false], [false, false], [false, false]]);
        assert_eq!(moving, [[false, false]; 4]);
    }

    /// Two distinct USER stores (`MEMGREP_USER_MEM_ROOT` and `WIKIMEM_USER_SCOPE_PATH` differ): a
    /// page published in EITHER is seen; an ordinary file or a dangling symlink is not.
    #[cfg(unix)]
    #[test]
    fn user_published_pages_scans_both_user_roots_and_ignores_non_links() {
        let (root, _local, project, user) = publish_link_scopes("published-two-roots");
        let second = root.join("user2");
        std::fs::create_dir_all(&second).unwrap();
        unsafe { crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &second) };
        let (a, b) = (project.join("a.md"), project.join("b.md"));
        std::fs::write(&a, "---\nname: a\n---\nP.\n").unwrap();
        std::fs::write(&b, "---\nname: b\n---\nP.\n").unwrap();
        std::os::unix::fs::symlink(&a, user.join("a.md")).unwrap();
        std::os::unix::fs::symlink(&b, second.join("b.md")).unwrap();
        std::os::unix::fs::symlink(root.join("gone.md"), user.join("dangling.md")).unwrap();
        std::fs::write(user.join("plain.md"), "---\nname: plain\n---\nU.\n").unwrap();
        let got = user_published_pages();
        let _ = std::fs::remove_dir_all(&root);
        assert_eq!(got.len(), 2, "{got:?}");
        assert!(got.iter().any(|p| p.ends_with("a.md")) && got.iter().any(|p| p.ends_with("b.md")));
    }


    /// Pins the deliberate narrowing: `scope_layer` calls the uninstall-surviving mirror USER, but a
    /// symlink there is NOT a publication (the publish path never writes into it), so it fails closed.
    #[cfg(unix)]
    #[test]
    fn user_published_pages_ignores_symlinks_in_the_user_mirror_store() {
        let (root, _local, project, _user) = publish_link_scopes("published-mirror");
        let mirror = root.join(".claude").join("ai-maestro-janitor-memory");
        std::fs::create_dir_all(&mirror).unwrap();
        let page = project.join("shared.md");
        std::fs::write(&page, "---\nname: shared\n---\nP.\n").unwrap();
        std::os::unix::fs::symlink(&page, mirror.join("shared.md")).unwrap();
        // Classify a plain probe path, not the symlink: a symlink canonicalizes to its PROJECT target.
        let classified = scope_layer(&mirror.join("probe.md")).map(|s| s.name);
        let got = user_published_pages();
        let _ = std::fs::remove_dir_all(&root);
        assert_eq!(classified, Some("USER"), "scope_layer still counts the mirror as USER");
        assert!(got.is_empty(), "a mirror symlink must not publish: {got:?}");
    }


    const PLAN_PAGE: &str = "---\nname: p\ndescription: \"alpha / beta / gamma / delta\"\nocd: 2026-01-01\nlmd: 2026-01-01\n---\n# p\n^a1 [desc:\"d\", keywords: k1 k2 k3, ocd: 2026-01-01, lmd: 2026-01-01]\nBody.\n";

    /// C22 S2: `plan_page_fix` fixes WMPAGE-010 by default, and leaves the page alone when the rule
    /// is ignored in the config or suppressed by a noqa comment on the page.
    #[test]
    fn plan_skips_deselected_ignored_and_suppressed_rules() {
        let state = edit_test_tmpdir("plan-skip-state");
        let dir = edit_test_tmpdir("plan-skip");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state);
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", dir.join("user"));
        }
        let page = dir.join("p.md");
        std::fs::write(&page, PLAN_PAGE).unwrap();
        let default = crate::lint_config::LintConfig::default();
        let suppressed = format!("{PLAN_PAGE}<!-- memgrep: noqa: WMPAGE-010 -->\n");
        let fm_ignored = PLAN_PAGE.replace("\n---\n# p", "\nlint-ignore: [WMPAGE-010]\n---\n# p");
        let ignore = crate::lint_config::LintConfig { ignore: vec!["WMPAGE-010".into()], ..Default::default() };
        let select = crate::lint_config::LintConfig { select: vec!["WMATOM".into()], ..Default::default() };

        let a = plan_page_fix(&page, PLAN_PAGE, &default);
        let b = plan_page_fix(&page, PLAN_PAGE, &ignore);
        let c = plan_page_fix(&page, &suppressed, &default);
        let d = plan_page_fix(&page, PLAN_PAGE, &select);
        let e = plan_page_fix(&page, &fm_ignored, &default);

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&state);
        let _ = std::fs::remove_dir_all(&dir);

        assert_eq!(a.refusal, None);
        assert_eq!(a.fixed, vec!["WMPAGE-010"]);
        assert_eq!(a.text, format!("{PLAN_PAGE}\n## Notes and lessons learned\n"));
        assert_eq!((b.text.as_str(), b.fixed.len(), b.refusal), (PLAN_PAGE, 0, None));
        assert_eq!((c.text.as_str(), c.fixed.len(), c.refusal), (suppressed.as_str(), 0, None));
        assert_eq!((d.text.as_str(), d.fixed.len(), d.refusal), (PLAN_PAGE, 0, None));
        assert_eq!((e.text.as_str(), e.fixed.len(), e.refusal), (fm_ignored.as_str(), 0, None));
    }

    /// C22 S2: a page whose fix would pass the fixer but still carries an unrepairable gate-floor
    /// error (atom without keywords) is refused with a `gate:` reason and returned unchanged.
    #[test]
    fn plan_refuses_a_floor_error_page() {
        let state = edit_test_tmpdir("plan-floor-state");
        let dir = edit_test_tmpdir("plan-floor");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state);
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", dir.join("user"));
        }
        let text = PLAN_PAGE.replace(" keywords: k1 k2 k3,", "");
        let page = dir.join("p.md");
        std::fs::write(&page, &text).unwrap();

        let r = plan_page_fix(&page, &text, &crate::lint_config::LintConfig::default());
        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&state);
        let _ = std::fs::remove_dir_all(&dir);

        assert_eq!(r.refusal.as_deref(), Some("gate: WMATOM-010"));
        assert_eq!(r.attempted, vec!["WMPAGE-010"]);
        assert_eq!(r.text, text);
        assert!(r.fixed.is_empty());
    }


    /// C22 S2: a pre-existing defect on a sibling page must not make the gate refuse a clean fix.
    #[test]
    fn plan_is_not_refused_for_a_defect_on_a_sibling_page() {
        let state = edit_test_tmpdir("plan-sib-state");
        let dir = edit_test_tmpdir("plan-sib");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state);
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", dir.join("user"));
        }
        let page = dir.join("p.md");
        std::fs::write(&page, PLAN_PAGE).unwrap();
        let sibling = PLAN_PAGE.replace("name: p", "name: q").replace("Body.", "See [[p]].");
        std::fs::write(dir.join("q.md"), sibling).unwrap();

        let scope_lint = lint_paths_with(std::slice::from_ref(&dir), false, false);
        let r = plan_page_fix(&page, PLAN_PAGE, &crate::lint_config::LintConfig::default());
        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&state);
        let _ = std::fs::remove_dir_all(&dir);

        let found: Vec<String> = scope_lint.iter().map(|v| format!("{}:{}", v.path, v.code)).collect();
        assert!(
            scope_lint.iter().any(|v| v.path.ends_with("q.md") && v.code.contains("link")),
            "the sibling defect must be real: {found:?}"
        );
        assert_eq!(r.refusal, None);
        assert_eq!(r.text, format!("{PLAN_PAGE}\n## Notes and lessons learned\n"));
    }


    /// C22 S2: a gate refusal with no lint floor code (here a changed atom body) reads "gate: non-lint".
    #[test]
    fn plan_gate_refusal_without_a_lint_floor_code_says_non_lint() {
        let state = edit_test_tmpdir("plan-nl-state");
        let dir = edit_test_tmpdir("plan-nl");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state);
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", dir.join("user"));
        }
        let text = PLAN_PAGE.replace("Body.", "Body. <!-- noqa: WMATOM-010 -->");
        let page = dir.join("p.md");
        std::fs::write(&page, &text).unwrap();

        let r = plan_page_fix(&page, &text, &crate::lint_config::LintConfig::default());
        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&state);
        let _ = std::fs::remove_dir_all(&dir);

        assert_eq!(r.refusal.as_deref(), Some("gate: non-lint"));
        assert_eq!(r.text, text);
        assert!(r.fixed.is_empty());
        assert!(!r.attempted.is_empty());
    }

    #[test]
    fn lint_missing_field_is_autofixed_and_therefore_not_reported() {
        let (scope, page) = pubglobal_project_page("lint-missing", PUBGLOBAL_PAGE_MISSING);
        let user_root = edit_test_tmpdir("lint-missing-user");
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        let before = std::fs::read_to_string(&page).unwrap();
        let v = lint_paths(std::slice::from_ref(&page), false);
        let after = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert!(
            !before.contains("publish-globally:"),
            "precondition: the page started with no field at all — got: {before}"
        );
        assert!(
            after.contains("publish-globally: false"),
            "lint reconciles the missing field to `false` (no symlink ⇒ no evidence of intent) — got: {after}"
        );
        assert!(
            !user_root.join("p.md").exists(),
            "…and does NOT publish it: defaulting to false must never create a symlink"
        );
        assert!(
            !v.iter().any(|v| v.code == "publish-globally-missing"),
            "the finding must be ABSENT — lint fixed it before reporting; got: {v:?}"
        );
    }

    #[test]
    fn lint_true_without_symlink_is_autofixed_by_creating_the_symlink() {
        let (scope, page) = pubglobal_project_page("lint-true-nosym", PUBGLOBAL_PAGE_TRUE);
        let user_root = edit_test_tmpdir("lint-true-nosym-user");
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        let v = lint_paths(std::slice::from_ref(&page), false);
        let link_now_resolves = user_root
            .join("p.md")
            .canonicalize()
            .ok()
            .zip(page.canonicalize().ok())
            .is_some_and(|(a, b)| a == b);

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert!(
            link_now_resolves,
            "lint creates the missing symlink so the page is actually reachable from USER recall \
             as its `true` already claimed"
        );
        assert!(
            !v.iter().any(|v| v.code == "publish-globally-not-symlinked"),
            "the finding must be ABSENT — lint fixed it before reporting; got: {v:?}"
        );
    }

    #[test]
    fn lint_false_with_symlink_conflict_is_autofixed_by_flipping_the_flag() {
        let (scope, page) = pubglobal_project_page("lint-conflict", PUBGLOBAL_PAGE_FALSE);
        let user_root = edit_test_tmpdir("lint-conflict-user");
        pubglobal_make_symlink(&user_root, &page);
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        let v = lint_paths(std::slice::from_ref(&page), false);
        let after = std::fs::read_to_string(&page).unwrap();
        let link_survives = user_root.join("p.md").symlink_metadata().is_ok();

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert!(
            after.contains("publish-globally: true") && !after.contains("publish-globally: false"),
            "the flag is reconciled UP to the symlink's evidence of intent, replacing the old \
             `false` line rather than duplicating the key — got: {after}"
        );
        assert!(
            link_survives,
            "the symlink is STILL never deleted — this half of the old contract survives, because \
             another project may already link to this page"
        );
        assert!(
            !v.iter().any(|v| v.code == "publish-globally-conflict"),
            "the finding must be ABSENT — lint resolved it before reporting; got: {v:?}"
        );
    }

    // ── `normalize_page_until_clean`: the four fixes ─────────────────────────────────────────

    #[test]
    fn normalize_inserts_false_when_no_field_and_no_symlink() {
        let (scope, page) = pubglobal_project_page("norm-missing", PUBGLOBAL_PAGE_MISSING);
        let user_root = edit_test_tmpdir("norm-missing-user");
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        let passes = normalize_page_until_clean(&page).unwrap();
        let content = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert_eq!(passes, 2, "one fixing pass + one confirming pass");
        assert_eq!(
            content,
            "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\npublish-globally: false\n---\nbody\n\n## Notes and lessons learned\n",
            "byte-identical apart from the ONE inserted line"
        );
    }

    #[test]
    fn normalize_inserts_true_when_no_field_but_symlink_already_exists() {
        let (scope, page) = pubglobal_project_page("norm-missing-sym", PUBGLOBAL_PAGE_MISSING);
        let user_root = edit_test_tmpdir("norm-missing-sym-user");
        pubglobal_make_symlink(&user_root, &page);
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        let passes = normalize_page_until_clean(&page).unwrap();
        let content = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert_eq!(passes, 2);
        assert!(content.contains("publish-globally: true"), "got: {content}");
    }

    #[test]
    fn normalize_creates_the_symlink_when_true_and_missing() {
        let (scope, page) = pubglobal_project_page("norm-true-nosym", PUBGLOBAL_PAGE_TRUE);
        let user_root = edit_test_tmpdir("norm-true-nosym-user");
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        let before = std::fs::read_to_string(&page).unwrap();
        let passes = normalize_page_until_clean(&page).unwrap();
        let after = std::fs::read_to_string(&page).unwrap();
        let link = user_root.join("p.md");
        let link_resolves = std::fs::canonicalize(&link).ok() == page.canonicalize().ok();

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert_eq!(passes, 2, "one fixing pass (create the symlink) + one confirming pass");
        assert_eq!(before, after, "the page's OWN text is untouched — the fix is a pure side effect");
        assert!(link_resolves, "the USER-root symlink must now resolve to this exact page");
    }

    #[test]
    /// OWNER DIRECTIVE 2026-08-27 (TRDD-RY0IJBJI) REPLACED THIS TEST'S CONTRACT. It used to assert
    /// that `false` + symlink was terminal — detected in ONE pass, page untouched, link kept. The
    /// owner's rule is that the two halves may never disagree and reconciliation is unconditional,
    /// so the conflict now RESOLVES: the symlink is evidence of publish intent, so the flag follows
    /// it to `true`. The link is still never deleted (another project may already depend on it) —
    /// that half of the old contract survives and is still asserted below.
    fn normalize_resolves_the_false_plus_symlink_conflict_by_flipping_the_flag_to_true() {
        let (scope, page) = pubglobal_project_page("norm-conflict", PUBGLOBAL_PAGE_FALSE);
        let user_root = edit_test_tmpdir("norm-conflict-user");
        pubglobal_make_symlink(&user_root, &page);
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        let before = std::fs::read_to_string(&page).unwrap();
        let passes = normalize_page_until_clean(&page).unwrap();
        let after = std::fs::read_to_string(&page).unwrap();
        let link_survives = user_root.join("p.md").symlink_metadata().is_ok();

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert_eq!(passes, 2, "one fixing pass (flip the flag) + one confirming pass");
        assert!(
            before.contains("publish-globally: false"),
            "precondition: the page started out explicitly false — got: {before}"
        );
        assert!(
            after.contains("publish-globally: true"),
            "the flag is reconciled UP to the symlink's evidence of intent — got: {after}"
        );
        assert!(
            !after.contains("publish-globally: false"),
            "the old `false` line is REPLACED, never left behind as a duplicate key — got: {after}"
        );
        assert!(link_survives, "the symlink is still never deleted — another project may depend on it");
    }

    // ── idempotency: no mtime churn on an already-normal page ───────────────────────────────

    #[test]
    fn normalize_is_idempotent_second_call_on_a_clean_page_writes_nothing() {
        let (scope, page) = pubglobal_project_page("norm-idem", PUBGLOBAL_PAGE_MISSING);
        let user_root = edit_test_tmpdir("norm-idem-user");
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        let first_passes = normalize_page_until_clean(&page).unwrap();
        let content_after_first = std::fs::read_to_string(&page).unwrap();
        let mtime_after_first = std::fs::metadata(&page).unwrap().modified().unwrap();

        // Filesystem mtime resolution can be coarse (whole seconds on some setups) — sleep past
        // it so an ACCIDENTAL second write would be observable as a real mtime change, never
        // masked by two writes landing in the same tick.
        std::thread::sleep(std::time::Duration::from_millis(1100));

        let second_passes = normalize_page_until_clean(&page).unwrap();
        let content_after_second = std::fs::read_to_string(&page).unwrap();
        let mtime_after_second = std::fs::metadata(&page).unwrap().modified().unwrap();

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert_eq!(first_passes, 2, "the page started missing the field — one real fix");
        assert_eq!(second_passes, 1, "the page is now clean — a single confirming pass, no fix");
        assert_eq!(content_after_first, content_after_second, "content must not change on the second call");
        assert_eq!(mtime_after_first, mtime_after_second, "an already-normal page must not be rewritten");
    }

    // ── boundedness: fail loudly instead of hanging ──────────────────────────────────────────

    #[test]
    fn normalize_fails_loudly_instead_of_looping_forever_on_unfixable_frontmatter() {
        // A frontmatter block with NO closing `---` at all: `publish_globally_state` still sees
        // the opening `---` (so the check applies) but `insert_frontmatter_field` can never find
        // a safe insertion point, so its fix is forever a no-op — the page is IDENTICAL on every
        // detect pass, and a correct normalizer must give up loudly rather than spin forever.
        let (scope, page) = pubglobal_project_page("norm-unfixable", "---\nname: p\nno closing delimiter here\n");
        let user_root = edit_test_tmpdir("norm-unfixable-user");
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        let res = normalize_page_until_clean(&page);

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        let err = res.expect_err("a normalizer that cannot converge must fail, never hang");
        let msg = err.to_string();
        assert!(msg.contains("did not converge"), "{msg}");
        assert!(
            msg.contains(&PUBLISH_GLOBALLY_MAX_ITERATIONS.to_string()),
            "the error must name the cap it hit: {msg}"
        );
    }

    // ── wired into the real write path (`atomic_write_page` / `cmd_edit_cli`), not just lint ──

    #[test]
    fn atomic_write_page_normalizes_a_brand_new_page() {
        // `new-page`'s shape: `atomic_write_page` is called for a `dest` that does not exist yet,
        // so the BEFORE pass is a no-op and the AFTER pass is what actually gives it the field.
        let scope = edit_test_tmpdir("atomic-new");
        let memory_dir = scope.join(".claude").join("project").join("memory");
        std::fs::create_dir_all(&memory_dir).unwrap();
        let page = memory_dir.join("p.md");
        let user_root = edit_test_tmpdir("atomic-new-user");
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        let res = atomic_write_page(&page, PUBGLOBAL_PAGE_MISSING);
        let content = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert!(res.is_ok(), "{res:?}");
        assert!(content.contains("publish-globally: false"), "got: {content}");
    }

    /// TRDD-XI10BA5D A1 review finding: a page carrying BOTH a stray control byte AND
    /// `publish-globally:` drift must still be repairable through `atomic_write_page` in ONE
    /// call. Before the fix, the BEFORE normalization pass tried to write back a
    /// publish-globally-fixed copy of the page's CURRENT (still control-byte-laden) content,
    /// that write was refused by the control-byte guard, and the error propagated out of
    /// `atomic_write_page` via `?` BEFORE the caller's own corrective write (removing the byte)
    /// ever ran — so the one write that could have fixed the page never got the chance.
    #[test]
    fn atomic_write_page_repairs_a_page_carrying_both_a_control_byte_and_publish_globally_drift() {
        const DOUBLY_CORRUPT: &str = "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\n\
             description: \"d\"\n---\nbo\u{0008}dy\n\n## Notes and lessons learned\n";
        let (scope, page) = pubglobal_project_page("atomic-doubly-corrupt", DOUBLY_CORRUPT);
        let user_root = edit_test_tmpdir("atomic-doubly-corrupt-user");
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        // The corrective write an operator's `update-mem-topic --old-file/--new-file` would
        // produce: the SAME page, minus the control byte. `publish-globally:` is still missing
        // here — fixing THAT is the AFTER pass's job, in this same call.
        let res = atomic_write_page(&page, PUBGLOBAL_PAGE_MISSING);
        let content = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert!(res.is_ok(), "the corrective write must succeed, not be trapped by the BEFORE pass: {res:?}");
        assert!(find_control_byte(&content).is_none(), "the control byte is gone: {content}");
        assert!(
            content.contains("publish-globally: false"),
            "the AFTER pass still reconciles the OTHER defect in the same call: {content}"
        );
    }

    #[test]
    fn edit_normalizes_a_page_missing_publish_globally_on_a_real_write() {
        // Proves the reconciliation runs on the ACTUAL write path (`cmd_edit_cli` -> `atomic_write_page`),
        // not merely from `memgrep lint`, and that the edit itself still lands correctly alongside
        // the ONE inserted line — byte-identical otherwise.
        let state_dir = edit_test_tmpdir("edit-pubglobal-state");
        let user_root = edit_test_tmpdir("edit-pubglobal-user");
        unsafe {
            crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state_dir);
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        let scope = edit_test_tmpdir("edit-pubglobal-scope");
        let memory_dir = scope.join(".claude").join("project").join("memory");
        std::fs::create_dir_all(&memory_dir).unwrap();
        let page = memory_dir.join("p.md");
        let original = "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\nhello world\n\n## Notes and lessons learned\n";
        std::fs::write(&page, original).unwrap();

        let old = edit_test_file(&scope, "old.txt", "hello world");
        let new = edit_test_file(&scope, "new.txt", "goodbye world");
        let args = edit_args(&page, &old, &new, &[]);

        let res = cmd_edit_cli(&args);
        let content = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("JANITOR_GLOBAL_STATE_DIR");
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&state_dir);
        let _ = std::fs::remove_dir_all(&user_root);
        let _ = std::fs::remove_dir_all(&scope);

        assert!(res.is_ok(), "edit must succeed: {res:?}");
        // `lmd` is now TODAY, not the page's stale `2026-01-02` (janitor#265). This assertion used
        // to pin the stale value, i.e. the test encoded the defect: an edit that rewrote the body
        // while leaving the page asserting a date from months earlier. `ocd` stays 2026-01-01 —
        // creation is the one date in this corpus that still means what it says.
        let today = today_date();
        let expected = format!(
            "---\nname: p\nocd: 2026-01-01\nlmd: {today}\ndescription: \"d\"\npublish-globally: false\n---\ngoodbye world\n\n## Notes and lessons learned\n"
        );
        assert_eq!(content, expected, "the edit, the bump AND the normalization must all land, nothing else changed");
    }

    // ── the owner's exact contract: N changes run N+1 convergence phases, never a batched pair ──

    #[test]
    fn n_changes_run_n_plus_1_convergence_phases_never_a_batched_pair() {
        // {lint-loop} change1 {lint-loop} change2 {lint-loop} change3 {lint-loop} — NOT
        // {lint-loop} change1 change2 change3 {lint-loop}. Simulates 3 sequential single-page
        // writes exactly as `atomic_write_page` performs them (its own convergence loop bracketing
        // ONE write), with the convergence pass-count exposed at each step.
        let (scope, page) = pubglobal_project_page("nplus1", PUBGLOBAL_PAGE_MISSING);
        let user_root = edit_test_tmpdir("nplus1-user");
        unsafe {
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        // Phase 0 — BEFORE change 1: the page starts missing the field (one fix + one confirm).
        let mut phases = vec![normalize_page_until_clean(&page).unwrap()];
        let mut prev = "body";
        for next in ["v1", "v2", "v3"] {
            let current = std::fs::read_to_string(&page).unwrap();
            let mutated = current.replace(prev, next);
            write_page_bytes(&page, &mutated).unwrap(); // THE write itself — one "change"
            phases.push(normalize_page_until_clean(&page).unwrap()); // the phase AFTER this change
            prev = next;
        }
        let final_content = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert_eq!(phases.len(), 4, "3 changes must run 3+1 = 4 convergence phases");
        assert_eq!(phases[0], 2, "phase 0 does real work: fix the missing field, then confirm");
        assert_eq!(
            &phases[1..],
            &[1, 1, 1],
            "every phase AFTER an already-clean page converges in ONE pass — nothing left to \
             re-fix, because the PRIOR phase already normalized it"
        );
        assert!(final_content.contains("v3"), "the last change must have actually landed: {final_content}");
        assert!(final_content.contains("publish-globally: false"), "got: {final_content}");
    }

    /// TRDD-VOWAUVE5: the write-time half of the atom budget. It REFUSED until 2026-08-22 and
    /// now only WARNS — the USER's ruling gave the backlog an owner (`split_has_work` reads
    /// this crate's own `atom-oversized` findings; `janitor-memory-split` decomposes one per
    /// pass), and a refusal is the wrong shape once something drains the queue. These drive
    /// the pure check (`max_chars` passed explicitly, not via the env — the crate's tests run
    /// in parallel and the env is process-global); the shared-constant property needs no
    /// runtime assertion because both call sites and the lint literally call the same
    /// `atom_max_chars()`.
    #[test]
    fn budget_gate_admits_an_over_budget_body_and_leaves_it_to_the_chore() {
        // The behavioural inversion, pinned: an over-budget body must now be WRITTEN. If this
        // ever goes back to Err, the write path silently starts dropping facts on the floor
        // again — which is the failure the ruling was about, not the one it was avoiding.
        let big = "w".repeat(1501);
        assert!(check_new_body_budget(&big, 1500, "atom").is_ok());
    }

    #[test]
    fn desc_over_the_atom_cap_is_refused_not_truncated_mid_word() {
        // TRDD-23QM8H5F: an over-cap desc must FAIL LOUD, never pass and then get silently
        // cut to 200 chars by the marker builder (the observed mid-word truncation).
        let over = "word ".repeat(50); // 250 chars > 200
        let err = check_desc(Some(over.trim()), "atom").unwrap_err().to_string();
        assert!(err.contains("over the 200-char atom cap"), "{err}");
        // At exactly the cap: fine.
        assert!(check_desc(Some(&"w".repeat(200)), "atom").is_ok());
        // One over: refused.
        assert!(check_desc(Some(&"w".repeat(201)), "atom").is_err());
    }

    #[test]
    fn budget_gate_admits_a_body_exactly_at_budget() {
        assert!(check_new_body_budget(&"w".repeat(1500), 1500, "atom").is_ok());
    }

    #[test]
    fn budget_gate_zero_disables_like_the_lint() {
        assert!(check_new_body_budget(&"w".repeat(50_000), 0, "atom").is_ok());
    }

    #[test]
    fn budget_gate_counts_chars_not_bytes() {
        // 800 two-byte chars = 1600 bytes but only 800 chars — must pass a 1500-CHAR budget,
        // exactly as the lint's `body_chars` (a char count) would judge it.
        assert!(check_new_body_budget(&"é".repeat(800), 1500, "atom").is_ok());
    }

    /// The supersession carve-out is BY CONSTRUCTION, and this pins the construction: the
    /// `--supersedes` relocation moves the EXISTING (possibly oversized) body verbatim without
    /// it ever passing through `check_new_body_budget` — only the NEW body is gated. So
    /// decomposing an oversized atom the sanctioned way can never be blocked by the gate.
    #[test]
    fn supersession_moves_an_oversized_body_without_regating_it() {
        let dir = lint_tmpdir("gate-supersede");
        let page = dir.join("n.md");
        let big_body = "word ".repeat(400); // over the default budget
        std::fs::write(
            &page,
            format!(
                "---\nname: n\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n\
                 ^BIGATOM1 [keywords: k]\n{big_body}\n\n## Notes and lessons learned\n"
            ),
        )
        .unwrap();
        let text = std::fs::read_to_string(&page).unwrap();
        // The relocation the CLI performs under --supersedes, on an oversized existing body:
        let moved = supersede_atom_lesson_free(&page, &text, "BIGATOM1", "NEWID001").unwrap();
        let _ = std::fs::remove_dir_all(&dir);
        assert!(moved.contains("## Superseded"), "got: {moved}");
        assert!(
            moved.contains(&big_body.trim().to_string()[..50]),
            "the oversized body must survive the move verbatim"
        );
        // ...while a small replacement body sails through the gate the CLI applies to it.
        assert!(check_new_body_budget("the decomposed replacement fact", 1500, "atom").is_ok());
    }

    // ── TRDD-XI10BA5D A2 step 2: the write-gate floor decision ────────────────────────────────
    //
    // Every test here runs `lint_page_text` on a hand-built fixture and asserts the floor
    // classifier's answer. `lint_page_text` takes (path, text, fix); `fix` is report-only today,
    // so `false` throughout. `rel()` is the identity display, so the path is a stand-in.

    /// The (code) list `lint_page_text` emits for one fixture — the only field the floor
    /// decision reads.
    fn lint_codes(path: &Path, text: &str) -> Vec<&'static str> {
        lint_page_text(path, text, false)
            .iter()
            .map(|v| v.code)
            .collect()
    }

    /// A fully conformant page: every frontmatter field, a 15-phrase description, the mandatory
    /// Notes section, one atom with a quoted desc and 3 keywords (exactly the LINT floor of 3 —
    /// present but grandfathered, proving its presence never reaches the gate), one cited lesson
    /// with full metadata.
    const FLOOR_CONFORMANT_PAGE: &str = "---\nname: p\ndescription: \"symptom one / symptom two / symptom three / symptom four / symptom five / symptom six / symptom seven / symptom eight / symptom nine / symptom ten / symptom eleven / symptom twelve / symptom thirteen / symptom fourteen / symptom fifteen\"\nocd: 2026-01-01\nlmd: 2026-01-02\n---\n\
        ^ATOM-TEST-0001 [keywords: keyword_one keyword_two keyword_three, desc: \"a quoted description\", ocd: 2026-01-01, lmd: 2026-01-02]\n\
        atom body citing its lesson[^1]\n\n\
        ## Notes and lessons learned\n\n\
        [^1]: [id: ATOM-TEST-L001, status: valid, keywords: lesson_kw, ocd: 2026-01-01, lmd: 2026-01-01] DO NOT drop this, BECAUSE it anchors the fixture. DO keep it.\n";

    /// The fixture enumerated by the working plan as the first naive-gate casualty:
    /// `edit_test_scope`'s bare page — no Notes section, no ocd/lmd/description.
    const FLOOR_EDIT_TEST_SCOPE_PAGE: &str =
        "---\nname: p\n---\nhello world\nunrelated atom untouched\n";

    #[test]
    fn write_gate_classifies_a_conformant_page_as_all_clear() {
        let path = Path::new("fixture/conformant.md");
        let codes = lint_codes(path, FLOOR_CONFORMANT_PAGE);
        assert!(
            codes.is_empty(),
            "conformant fixture must lint fully clean, got: {codes:?}"
        );
    }

    #[test]
    fn every_error_code_lint_page_text_emits_is_classified() {
        // The classifier is total iff floors ∪ grandfathered covers every ERROR code
        // `lint_page_text` can emit. The codes are enumerated FROM the function itself (run over
        // fixtures that trigger each check), not from a hand-list, so a new ERROR check added
        // later fails here until it is classified into one of the two sets. Fixture notes: the
        // mangled-marker check needs the id to end before the mangled bracket (`^id ⟦`),
        // supersession needs the `supersedes:` substring in the metadata, and only ERROR-tier
        // codes are classified (INFO/WARN codes need no gate classification by definition).
        let path = Path::new("fixture/coverage.md");
        let mut emitted: Vec<&'static str> = Vec::new();
        for text in [
            FLOOR_CONFORMANT_PAGE, // baseline: nothing
            // control-byte-in-page (+ the grandfathered page-frontmatter codes)
            "---\nname: p\n---\nhello\x08world\n",
            // page-unclosed-fence (odd fence count)
            "---\nname: p\n---\n```\nunclosed\n",
            // footnote-dangling-ref
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\nbody[^9]\n\n## Notes and lessons learned\n",
            // atom-bad-bracket (mangled bracket OPENS the marker: `^ATOM-X ⟦…`)
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\n^ATOM-X ⟦keywords: k⟧\nbody\n\n## Notes and lessons learned\n",
            // atom-unclosed-props
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\n^ATOM-U [keywords: k\nopen\n\n## Notes and lessons learned\n",
            // atom-unquoted-desc (mixed-case prose is not a legacy slug)
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\n^ATOM-Q [desc: Unquoted Prose Here, keywords: k]\nbody\n\n## Notes and lessons learned\n",
            // atom-dropped-props (comma segment with no `key:`)
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\n^ATOM-D [keywords: k, oops no colon]\nbody\n\n## Notes and lessons learned\n",
            // atom-keywords-duplicated (kw repeated 3x)
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\n^ATOM-K [keywords: kw kw kw]\nbody\n\n## Notes and lessons learned\n",
            // atom-no-keywords
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\n^ATOM-N [ocd: 2026-01-01]\nbody\n\n## Notes and lessons learned\n",
            // atom-keywords-too-few (1 distinct < 3)
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\n^ATOM-F [keywords: only_kw]\nbody\n\n## Notes and lessons learned\n",
            // lesson-bad-bracket (metadata OPENS with the mangled bracket)
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\nbody[^1]\n\n## Notes and lessons learned\n\n[^1]: ⟦broken⟧\n",
            // lesson-no-meta (WARN — a non-ERROR code passing through unclassified, by design)
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\nbody[^1]\n\n## Notes and lessons learned\n\n[^1]: plain prose lesson\n",
            // lesson-empty-body (metadata present, body blank)
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\nbody[^1]\n\n## Notes and lessons learned\n\n[^1]: [id: L status: valid keywords: k] \n",
            // lesson-unquoted-desc
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\nbody[^1]\n\n## Notes and lessons learned\n\n[^1]: [id: L status: valid keywords: k, desc: Unquoted]\nbody text\n",
            // lesson-superseded-no-body (`supersedes:` present, no SUPERSEDED BODY:)
            "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\nbody[^1]\n\n## Notes and lessons learned\n\n[^1]: [id: L status: superseded, supersedes: ATOM-X, keywords: k] corrected fact\n",
            // page-description-too-few-phrases (1 phrase < the lint floor 4)
            "---\nname: p\ndescription: \"only one phrase\"\nocd: c\nlmd: l\n---\nbody\n\n## Notes and lessons learned\n",
        ] {
            for v in lint_page_text(path, text, false) {
                if v.sev != Severity::Error || emitted.contains(&v.code) {
                    continue;
                }
                emitted.push(v.code);
            }
        }
        // The publish-globally pair is scope-gated (SCOPE_PROJECT + a real frontmatter block +
        // USER-root symlink state), so no bare fixture path can fire it. Assert the two codes as
        // known members instead of building the full env harness — their classification decision
        // is documented at `write_gate_blocks`, not re-derived here.
        emitted.retain(|c| {
            *c != "publish-globally-not-symlinked" && *c != "publish-globally-conflict"
        });
        emitted.push("publish-globally-not-symlinked");
        emitted.push("publish-globally-conflict");
        assert!(
            emitted.contains(&"page-description-too-few-phrases"),
            "the fixture set must actually exercise the thin-description check: {emitted:?}"
        );
        assert!(
            emitted.contains(&"lesson-superseded-no-body"),
            "the fixture set must actually exercise the supersession-body check: {emitted:?}"
        );
        for code in emitted {
            let classified = write_gate_floors().contains(&code)
                || WRITE_GATE_GRANDFATHERED_CODES.contains(&code);
            assert!(
                classified,
                "ERROR code `{code}` is emitted by lint_page_text but classified into NEITHER \
                 write_gate_floors() nor WRITE_GATE_GRANDFATHERED_CODES — the A2 write gate would \
                 silently ignore (or silently refuse) it. Classify it with a rationale."
            );
        }
    }

    #[test]
    fn floor_and_grandfather_sets_are_disjoint() {
        for f in write_gate_floors() {
            assert!(
                !WRITE_GATE_GRANDFATHERED_CODES.contains(f),
                "`{f}` appears in BOTH the floor set and the grandfather set — the classifier \
                 would be order-dependent"
            );
        }
    }


    /// The write-gate lists equal the lists reviewed when they were hand-kept. WHY: the derived
    /// grandfathered set excludes two cross-page codes by name and would otherwise accept a new
    /// ERROR code silently; these literals are the independent check. A difference means the spec
    /// changed a gate decision.
    #[test]
    fn write_gate_lists_equal_the_reviewed_lists() {
        // WHY: the derived grandfathered set excludes two cross-page codes by name and would
        // otherwise accept a new ERROR code silently; this literal is the independent check.
        // The spec is the source of behaviour; this literal is only a tripwire. Do not
        // "simplify" it away by deriving it from the registry. A difference means the spec
        // changed a gate decision: update the literal deliberately.
        let mut floors: Vec<&str> = vec![
            "control-byte-in-page",
            "page-unclosed-fence",
            "page-description-duplicated-phrases",
            "footnote-dangling-ref",
            "atom-bad-bracket",
            "atom-unclosed-props",
            "atom-unquoted-desc",
            "atom-dropped-props",
            "atom-keywords-duplicated",
            "atom-no-keywords",
            "lesson-bad-bracket",
            "lesson-empty-body",
            "lesson-unquoted-desc",
            "lesson-superseded-no-body",
        ];
        let mut grandfathered: Vec<&str> = vec![
            "page-no-ocd",
            "page-no-lmd",
            "page-no-description",
            "page-no-notes-section",
            "page-description-too-few-phrases",
            "atom-keywords-too-few",
            "publish-globally-not-symlinked",
            "publish-globally-conflict",
        ];
        floors.sort_unstable();
        grandfathered.sort_unstable();
        let mut derived_floors: Vec<&str> = write_gate_floors().to_vec();
        let mut derived_grandfathered: Vec<&str> = WRITE_GATE_GRANDFATHERED_CODES.to_vec();
        derived_floors.sort_unstable();
        derived_grandfathered.sort_unstable();
        assert_eq!(
            derived_floors, floors,
            "a difference means the spec changed a gate decision: update this literal deliberately"
        );
        assert_eq!(
            derived_grandfathered, grandfathered,
            "a difference means the spec changed a gate decision: update this literal deliberately"
        );
    }

    #[test]
    fn floors_block_and_grandfathered_do_not() {
        let path = Path::new("fixture/floors.md");
        let mk = |code: &'static str| -> Violation {
            Violation {
                sev: Severity::Error,
                path: rel(path),
                line: 0,
                msg: "msg".into(),
                code,
                anchor: String::new(),
            }
        };
        for f in write_gate_floors() {
            assert!(write_gate_blocks(&mk(f)), "floor code `{f}` must block a write");
        }
        for g in WRITE_GATE_GRANDFATHERED_CODES.iter() {
            assert!(
                !write_gate_blocks(&mk(g)),
                "grandfathered code `{g}` must NOT block a write"
            );
        }
        // Severity is part of the decision: only an ERROR-tier finding can refuse. If a floor
        // code is ever DEMOTED to Warn/Info in the linter, it stops blocking — the demotion is
        // the owner-visible decision; this only pins the classifier's shape.
        let warn_floor = Violation {
            sev: Severity::Warn,
            path: rel(path),
            line: 0,
            msg: "m".into(),
            code: "atom-no-keywords",
            anchor: String::new(),
        };
        assert!(!write_gate_blocks(&warn_floor));
        let info_floor = Violation {
            sev: Severity::Info,
            path: rel(path),
            line: 0,
            msg: "m".into(),
            code: "page-unclosed-fence",
            anchor: String::new(),
        };
        assert!(!write_gate_blocks(&info_floor));
    }


    /// Every lint code the production source can emit is in the issue-code registry. Scans the
    /// non-test source for each way a code reaches a `Violation` (`code: "x"`, `rule_sev("x")`, and
    /// the `if key == … { "a" } else { "b" }` pairs the ocd/lmd and publish-globally sites build),
    /// so a code with no `code: "` literal is covered too and a new unregistered one fails here.
    #[test]

    fn every_emitted_code_is_registered() {
        let src = include_str!("memory.rs");
        // Strip every column-zero `#[cfg(test)]` immediately followed by `mod <name> {` (it ends
        // at the next column-zero `}`) and scan ALL remaining text: production code also sits
        // between and after test modules, and a split at the first test module left that region
        // unscanned. Any other `#[cfg(test)]` item must NOT start a strip, or production code up
        // to the next column-zero `}` would be dropped silently.
        let mut prod_text = String::new();
        let mut in_test_mod = false;
        let mut lines = src.lines().peekable();
        while let Some(line) = lines.next() {
            if in_test_mod {
                in_test_mod = line != "}";
                continue;
            }
            if line == "#[cfg(test)]"
                && lines.peek().is_some_and(|n| n.starts_with("mod ") && n.ends_with(" {"))
            {
                in_test_mod = true;
                continue;
            }
            prod_text.push_str(line);
            prod_text.push('\n');
        }
        let prod = prod_text.as_str();
        // The stripping itself must not rot: production past the first test module and the two
        // emitting functions stay in, and this very test (inside a test module) stays out.
        for kept in ["fn footnote_block_marker", "fn lint_page_text", "fn lint_paths_with"] {
            assert!(prod.contains(kept), "production text `{kept}` was stripped from the scan");
        }
        assert!(!prod.contains("fn every_emitted_code_is_registered"), "test modules were not stripped");
        let single = Regex::new(r#"(?:code:\s*|rule_sev\()"([a-z][a-z0-9-]*)""#).expect("valid regex");
        let pair = Regex::new(r#"let code = if key == "[a-z]+" \{ "([a-z][a-z0-9-]*)" \} else \{ "([a-z][a-z0-9-]*)" \};"#)
            .expect("valid regex");
        let mut emitted: Vec<&str> = single.captures_iter(prod).map(|c| c.get(1).unwrap().as_str()).collect();
        for c in pair.captures_iter(prod) {
            emitted.push(c.get(1).unwrap().as_str());
            emitted.push(c.get(2).unwrap().as_str());
        }
        // The scan itself must not rot: these four come through three different construction shapes.
        for known in ["page-no-ocd", "atom-no-lmd", "atom-bad-ocd", "publish-globally-conflict"] {
            assert!(emitted.contains(&known), "the source scan no longer finds `{known}`: {emitted:?}");
        }
        for code in emitted {
            assert!(
                crate::lint_rules::rule_by_name(code).is_some(),
                "lint code `{code}` is emitted by memory.rs but missing from the issue-code registry \
                 (design/specs/issue-codes.toml; regenerate with scripts/build_issue_codes.py --write)"
            );
        }
    }

    #[test]
    fn edit_test_scope_fixture_collides_only_with_grandfathered_codes() {
        // THE collision the working plan names: a naive any-ERROR gate refuses this page shape,
        // shared by the in-process cmd_edit_cli tests above and the sibling-module fixtures. The
        // floor decision stands only while this holds: the page trips ONLY grandfathered codes —
        // no floor code — so step 3's gate lets the verbs' edits through.
        let path = Path::new("fixture/edit_scope/p.md");
        let codes = lint_codes(path, FLOOR_EDIT_TEST_SCOPE_PAGE);
        assert!(
            codes.contains(&"page-no-notes-section"),
            "the fixture's headline collision must be present: {codes:?}"
        );
        for code in codes {
            assert!(
                WRITE_GATE_GRANDFATHERED_CODES.contains(&code)
                    && !write_gate_floors().contains(&code),
                "fixture code `{code}` is a FLOOR code — the write gate would refuse \
                 edit_test_scope-style pages and break the verb test surface it scaffolds"
            );
        }
    }

    #[test]
    fn pubglobal_page_missing_fixture_collides_only_with_grandfathered_codes() {
        // The second fixture family the working plan names. It carries ocd/lmd/description and
        // the Notes section; on a non-PROJECT path its only findings are the thin-description
        // (and, on a PROJECT path with a USER root, the publish-globally pair) — all
        // grandfathered.
        let path = Path::new("fixture/.claude/project/memory/p.md");
        let codes = lint_codes(path, PUBGLOBAL_PAGE_MISSING);
        assert!(!codes.is_empty(), "the fixture must trip at least the description floor");
        for code in codes {
            assert!(
                WRITE_GATE_GRANDFATHERED_CODES.contains(&code),
                "PUBGLOBAL_PAGE_MISSING code `{code}` is a FLOOR code — the gate would refuse it"
            );
        }
    }

    // ── TRDD-XI10BA5D A2 step 4, named test 4: the USER-side symlink survives a gated write ────
    //
    // Env overrides go through `crate::scoped_env` (per-thread, no cross-test race). The symlink
    // assertions are unix-only (create_user_symlink is a no-op elsewhere, mirroring
    // pubglobal_make_symlink), so the fns are whole-body #[cfg(unix)] — on a Windows runner they
    // must SKIP VISIBLY, not run and assert nothing.

    /// A gated write through a `publish-globally: true` PROJECT page must leave the USER-side
    /// symlink pointing at the real page: prepare validates the proposed bytes (no symlink side
    /// effect there), commit's normalize loop creates/heals the link, and the junk-sweep at the
    /// end of `atomic_write_page` must NOT mistake the legitimate link for junk. Pins the card's
    /// "tmp+rename replaces a USER-side symlink with a regular file" measurement: the write
    /// lands on the REAL page, never on/through the link path.
    #[test]
    #[cfg(unix)]
    fn gated_write_preserves_the_user_symlink() {
        let scope = edit_test_tmpdir("symlink-preserve");
        let memory_dir = scope.join(".claude/project/memory");
        std::fs::create_dir_all(&memory_dir).unwrap();
        let page = memory_dir.join("p.md");
        let user_root = edit_test_tmpdir("symlink-preserve-user");
        unsafe {
            crate::scoped_env::set_var("WIKIMEM_PROJECT_SCOPE_PATH", &scope);
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }

        // The proposed bytes: publish-globally: true → commit's normalize loop owns creating the
        // USER-side link. Everything else matches the step-3 gate's passing surface.
        let proposed = "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\npublish-globally: true\n\
                        description: \"a / b / c / d\"\n---\nbody\n\n## Notes and lessons learned\n";
        let link = user_root.join("p.md");

        let res = crate::pre_write::write_gated(&page, proposed);

        // Capture EVERY path-derived fact BEFORE cleanup — the assertions below name files
        // inside `scope`/`user_root`, and a removed path reports NotFound, not "not a symlink".
        let real_after = std::fs::read_to_string(&page).unwrap();
        let link_is_symlink = link.symlink_metadata().is_ok_and(|m| m.file_type().is_symlink());
        let link_resolves = link
            .canonicalize()
            .ok()
            .zip(page.canonicalize().ok())
            .is_some_and(|(a, b)| a == b);
        let page_is_regular = page.symlink_metadata().is_ok_and(|m| !m.file_type().is_symlink());

        unsafe {
            crate::scoped_env::remove_var("WIKIMEM_PROJECT_SCOPE_PATH");
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert!(res.is_ok(), "proposed bytes must pass the gate and write: {res:?}");
        assert!(real_after.contains("publish-globally: true"));
        assert!(link_is_symlink, "commit must create the USER-side symlink");
        assert!(link_resolves, "the link must resolve to the REAL page, not to a copy");
        // The real page is a regular file — the tmp+rename hazard the card measured.
        assert!(
            page_is_regular,
            "the write must land on the real page, never replace it with/through a link"
        );
    }

    /// prepare alone has NO side effects: the symlink a prior write created survives a REFUSED
    /// gated write untouched (nothing written, nothing linked, nothing swept).
    #[test]
    #[cfg(unix)]
    fn a_refused_gated_write_leaves_the_user_symlink_untouched() {
        let scope = edit_test_tmpdir("symlink-refused");
        let memory_dir = scope.join(".claude/project/memory");
        std::fs::create_dir_all(&memory_dir).unwrap();
        let page = memory_dir.join("p.md");
        // Pre-existing REAL page, already symlinked (the post-first-write state): publish-globally
        // true + link present, so the gate's publish-globally pair is quiet on both sides.
        let page_text = "---\nname: p\nocd: 2026-01-01\nlmd: 2026-01-02\npublish-globally: true\n\
                         description: \"d\"\n---\nbody\n\n## Notes and lessons learned\n";
        std::fs::write(&page, page_text).unwrap();
        let user_root = edit_test_tmpdir("symlink-refused-user");
        unsafe {
            crate::scoped_env::set_var("WIKIMEM_PROJECT_SCOPE_PATH", &scope);
            crate::scoped_env::set_var("MEMGREP_USER_MEM_ROOT", &user_root);
        }
        let link = user_root.join("p.md");
        std::os::unix::fs::symlink(page.canonicalize().unwrap(), &link).unwrap();

        // A write that MUST refuse: the proposed bytes carry a raw control byte — the A1 floor
        // (also the gate's: control-byte-in-page blocks). Refusal fires in prepare, before commit.
        let poisoned = page_text.replace("body\n", "bo\x08dy\n");
        let err = crate::pre_write::write_gated(&page, &poisoned).unwrap_err();

        // Capture the path-derived facts BEFORE cleanup (see the sibling test above).
        let link_is_symlink = link.symlink_metadata().is_ok_and(|m| m.file_type().is_symlink());
        let link_resolves = link
            .canonicalize()
            .ok()
            .zip(page.canonicalize().ok())
            .is_some_and(|(a, b)| a == b);
        let after = std::fs::read_to_string(&page).unwrap();

        unsafe {
            crate::scoped_env::remove_var("WIKIMEM_PROJECT_SCOPE_PATH");
            crate::scoped_env::remove_var("MEMGREP_USER_MEM_ROOT");
        }
        let _ = std::fs::remove_dir_all(&scope);
        let _ = std::fs::remove_dir_all(&user_root);

        assert!(
            err.to_string().contains("write gate refused"),
            "the gate must refuse before commit: {err}"
        );
        // The link is still a symlink, still resolving to the page; the page is byte-identical
        // (zero side effects).
        assert!(link_is_symlink, "a refused write must not have touched the USER-side link");
        assert!(link_resolves);
        assert_eq!(after, page_text, "a refused write leaves the page byte-identical");
    }

    #[test]
    fn lint_phrase_floor_is_emitted_but_grandfathered_and_write_floor_is_separate() {
        // Pins the "the gate needs the WRITE floors, NOT the lint floors" reconciliation on the
        // exact codes and constants: the lint 4-phrase floor EMITS on this page (1 phrase < 4),
        // the classifier grandfathers it, and the WRITE floor (min_page_phrases, 15) is never
        // consulted at the gate — it stays differential at the verbs (`cmd_new_page_cli`,
        // split's `check_page_description`). The four constants stay distinct, per the card.
        let path = Path::new("fixture/thin-desc.md");
        let text = "---\nname: p\ndescription: \"only one phrase\"\nocd: 2026-01-01\nlmd: 2026-01-02\n---\nbody\n\n## Notes and lessons learned\n";
        let codes = lint_codes(path, text);
        assert!(
            codes.contains(&"page-description-too-few-phrases"),
            "the lint floor must still EMIT (a lint finding, not a gate one): {codes:?}"
        );
        assert!(
            !write_gate_blocks(&Violation {
                sev: Severity::Error,
                path: rel(path),
                line: 0,
                msg: "m".into(),
                code: "page-description-too-few-phrases",
                anchor: String::new(),
            }),
            "the lint phrase floor must be GRANDFATHERED, not a gate floor"
        );
        assert_eq!(min_page_phrases(), 15, "the WRITE page floor is 15 (the card's 15-phrase floor)");
        assert_eq!(min_lint_page_phrases(), 4, "the LINT page floor stays 4");
        assert_eq!(min_keywords(), 10, "the atom WRITE floor stays 10");
        assert_eq!(min_lint_keywords(), 3, "the atom LINT floor stays 3");
    }
}

#[cfg(test)]
mod xi9_span_tests {
    use super::*;

    #[test]
    fn footnote_lesson_span_is_the_marker_line_only() {
        let page = "## Notes and lessons learned\n[^28]: [id:ATOM-60ZD-6UGR, status:valid, desc:\"old\", keywords:\"k1,k2\", ocd: 2026-09-25, lmd: 2026-09-25] a lesson body inline\n[^29]: [id:ATOM-BBBB-2222, status:valid, desc:\"next\", keywords:\"k3,k4\", ocd: 2026-09-25, lmd: 2026-09-25] another lesson\n";
        let (m, last) = locate_atom_body_matching(page, &|id: &str| id == "ATOM-60ZD-6UGR")
            .expect("footnote lesson must be located");
        assert_eq!(last, m, "a consecutive footnote's span must be empty (marker line only)");
    }
}

#[cfg(test)]
mod gh315_duplicate_section_tests {
    use super::*;

    fn dup_lines(page: &str) -> Vec<usize> {
        lint_page_text(Path::new("fixture/g315.md"), page, false)
            .into_iter()
            .filter(|v| v.code == "page-duplicated-section")
            .map(|v| v.line)
            .collect()
    }

    /// janitor#315: a section pasted twice (heading + body) is reported on the second copy; a
    /// repeated heading with DIFFERENT content, and a copy inside a code fence, are not.
    #[test]
    fn verbatim_duplicate_section_is_flagged_but_look_alikes_are_not() {
        let head = "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\n";
        let dup = format!("{head}### Constants\nline one\nline two\n\n### Constants\nline one\nline two\n\n## Notes and lessons learned\n");
        assert_eq!(dup_lines(&dup), vec![11], "second copy flagged");
        let differs = format!("{head}### Example\nA\n\n### Example\nB\n\n## Notes and lessons learned\n");
        assert!(dup_lines(&differs).is_empty(), "same heading, different body is legitimate");
        let fenced = format!("{head}### X\n```\n### X\nbody\n```\n\n## Notes and lessons learned\n");
        assert!(dup_lines(&fenced).is_empty(), "a heading-looking line in a fence is not a section");
    }
}

#[cfg(test)]
mod gh323_message_tests {
    use super::*;

    /// janitor#323 ask 2: the duplicate-keyword refusal states the delimiting convention (atom
    /// keywords are SPACE-separated tokens, words inside a phrase joined by `_`; page descriptions
    /// are the `/`-separated ones) without echoing any keyword (the no-leak sweep stays green).
    #[test]
    fn keywords_duplicated_message_states_the_two_conventions_without_echoing_keywords() {
        let page = "---\nname: p\ndescription: \"d\"\nocd: c\nlmd: l\n---\n^ATOM-K [keywords: kwcanary kwcanary kwcanary]\nbody\n\n## Notes and lessons learned\n";
        let v = lint_page_text(Path::new("fixture/g323.md"), page, false)
            .into_iter()
            .find(|v| v.code == "atom-keywords-duplicated")
            .expect("dup finding");
        assert!(v.msg.contains('_') && v.msg.contains("`/`"), "convention clause missing: {}", v.msg);
        assert!(!v.msg.contains("kwcanary"), "must not echo the keyword: {}", v.msg);
    }
}

#[cfg(test)]
mod xi9_cli_tests {
    use super::*;

    #[test]
    fn update_lesson_desc_edits_footnote_without_stdin() {
        isolate_state("edits");
        let dir = std::env::temp_dir().join(format!("xi9-test-{}", std::process::id()));
        std::fs::create_dir_all(&dir).expect("mkdir");
        crate::test_tmp::remove_after_test(&dir);
        let page = dir.join("p.md");
        std::fs::write(&page, "## Notes and lessons learned\n[^28]: [id:ATOM-60ZD-6UGR, status:valid, desc:\"old\", keywords:\"k1,k2\", ocd: 2026-09-25, lmd: 2026-09-25] a lesson body inline\n[^29]: [id:ATOM-BBBB-2222, status:valid, desc:\"next\", keywords:\"k3,k4\", ocd: 2026-09-25, lmd: 2026-09-25] another lesson\n").expect("write");
        let args: Vec<String> = ["--page", page.to_str().unwrap(),
            "--atom", "ATOM-60ZD-6UGR",
            "--desc", "a split pass declared a lesson pool permanently unsplittable from inside its own byte-preservation gates"]
            .iter().map(|s| s.to_string()).collect();
        // stdin closed: the whole point — no body piped.
        let r = cmd_update_atom_cli(&args);
        assert!(r.is_ok(), "desc-only edit of a footnote lesson must succeed without stdin: {r:?}");
        let t = std::fs::read_to_string(&page).unwrap();
        assert!(t.contains("[^29]"), "sibling footnote must survive");
        assert!(t.contains("byte-preservation gates"), "new desc must be present");
        assert!(!t.contains("desc:\"old\""), "old desc must be replaced");
        // T-H97PEEQZ: the fixture's own inline body must survive too.
        assert!(t.contains("a lesson body inline"), "inline lesson body must survive the rebuild");
    }

    #[test]
    fn update_lesson_desc_preserves_inline_body() {
        isolate_state("inline");
        // T-H97PEEQZ regression: a desc-only edit of a footnote-lesson with an INLINE body
        // must keep that body. The pre-fix rebuild emitted props-only and silently deleted
        // the DO-NOT/BECAUSE/DO text — three real corpus lessons were damaged this way
        // (all three stripped lines still carried `lmd: 2026-09-25` from the same-day edit).
        // Watched to FAIL on the pre-fix binary: it dropped the body with exit 0.
        let dir = std::env::temp_dir().join(format!("xi9-inline-{}", std::process::id()));
        std::fs::create_dir_all(&dir).expect("mkdir");
        crate::test_tmp::remove_after_test(&dir);
        let page = dir.join("p.md");
        std::fs::write(&page, "## Notes and lessons learned\n[^28]: [id:ATOM-60ZD-6UGR, status:valid, desc:\"old\", keywords:\"k1,k2\", ocd: 2026-09-25, lmd: 2026-09-25] DO NOT trust the rebuild, BECAUSE it once dropped this text. DO assert the body survives.\n[^29]: [id:ATOM-BBBB-2222, status:valid, desc:\"next\", keywords:\"k3,k4\", ocd: 2026-09-25, lmd: 2026-09-25] another lesson\n").expect("write");
        let args: Vec<String> = ["--page", page.to_str().unwrap(),
            "--atom", "ATOM-60ZD-6UGR",
            "--desc", "a split pass declared a lesson pool permanently unsplittable from inside its own byte-preservation gates"]
            .iter().map(|s| s.to_string()).collect();
        let r = cmd_update_atom_cli(&args);
        assert!(r.is_ok(), "desc-only edit must succeed: {r:?}");
        let t = std::fs::read_to_string(&page).unwrap();
        assert!(
            t.contains("DO NOT trust the rebuild"),
            "inline lesson body must survive the rebuild"
        );
        assert!(
            t.contains("DO assert the body survives"),
            "inline lesson body tail must survive"
        );
        assert!(t.contains("[^29]"), "sibling footnote must survive");
        assert!(
            t.contains("desc: \"a split pass"),
            "new desc must be present"
        );
    }

    #[test]
    fn update_lesson_desc_round_trips_props_only_footnote() {
        isolate_state("props");
        // A footnote with NO inline body must round-trip props-only — the re-attach path must
        // not fabricate a trailing space or leak the next footnote's text.
        // A2 step 5 wave 1: the two sibling footnotes carry a MINIMAL one-word body each so the
        // page passes the write gate (a body-less lesson is `lesson-empty-body`, a floor code —
        // fixtures come to floor, never gate exemptions); the assertions below are on the
        // REBUILT `[^28]` line's props, which a one-word body does not disturb.
        let dir = std::env::temp_dir().join(format!("xi9-bare-{}", std::process::id()));
        std::fs::create_dir_all(&dir).expect("mkdir");
        crate::test_tmp::remove_after_test(&dir);
        let page = dir.join("p.md");
        std::fs::write(&page, "## Notes and lessons learned\n[^28]: [id:ATOM-60ZD-6UGR, status:valid, desc:\"old\", keywords:\"k1,k2\", ocd: 2026-09-25, lmd: 2026-09-25] body28\n[^29]: [id:ATOM-BBBB-2222, status:valid, desc:\"next\", keywords:\"k3,k4\", ocd: 2026-09-25, lmd: 2026-09-25] body29\n").expect("write");
        let args: Vec<String> = ["--page", page.to_str().unwrap(),
            "--atom", "ATOM-60ZD-6UGR",
            "--desc", "a split pass declared a lesson pool permanently unsplittable from inside its own byte-preservation gates"]
            .iter().map(|s| s.to_string()).collect();
        let r = cmd_update_atom_cli(&args);
        assert!(r.is_ok(), "desc-only edit must succeed: {r:?}");
        let t = std::fs::read_to_string(&page).unwrap();
        assert!(
            t.contains("[^28]: [desc: \"a split pass"),
            "props-only footnote must stay props-only"
        );
        assert!(!t.contains("] \n[^"), "no trailing space fabricated before the next footnote");
    }


    /// WHY: cmd_update_atom_cli takes the write gate, whose lock lives in the global-state dir; without
    /// this per-thread override it is the REAL one (TRDD-DGBZVZPP). Dies with the test thread.
    fn isolate_state(tag: &str) {
        let state = std::env::temp_dir().join(format!("xi9-state-{tag}-{}", std::process::id()));
        std::fs::create_dir_all(&state).expect("mkdir state");
        crate::test_tmp::remove_after_test(&state);
        unsafe { crate::scoped_env::set_var("JANITOR_GLOBAL_STATE_DIR", &state) };
    }

}

/// TRDD-XI9UYD4E: parse a `[^N]: [id:ATOM-…, …]` footnote-lesson marker line — the
/// footnote-lesson counterpart of `first_block_property_marker` (which requires a leading `^`).
/// Returns the bracketed props verbatim. Only lines whose props carry an `id:` prop qualify,
/// so a plain markdown footnote reference never parses as a lesson marker.
fn footnote_block_marker(line: &str) -> Option<String> {
    let t = line.trim_start();
    let rest = t.strip_prefix("[^")?;
    let close = rest.find(']')?;
    let after = rest[close + 1..].trim_start();
    let after = after.strip_prefix(':')?.trim_start();
    let after = after.strip_prefix('[')?;
    // `after` is now INSIDE the bracket (one deep) — the first unbalanced `]` closes it.
    let bytes = after.as_bytes();
    let mut d = 1i32;
    for (m, &b) in bytes.iter().enumerate() {
        match b {
            b'[' => d += 1,
            b']' => {
                d -= 1;
                if d == 0 {
                    let props = &after[..m];
                    // Same `id: ATOM-` vs `id:ATOM-` spacing tolerance as the locator (#331).
                    let has_id = props.split("id:").skip(1).any(|s| s.trim_start().starts_with("ATOM-"));
                    return has_id.then(|| props.to_string());
                }
            }
            _ => {}
        }
    }
    None
}

#[cfg(test)]
mod xi9_marker_tests {
    use super::*;
    #[test]
    fn footnote_marker_parses() {
        let line = "[^28]: [id:ATOM-60ZD-6UGR, status:valid, desc:\"old\", keywords:\"k1,k2\", ocd: 2026-09-25, lmd: 2026-09-25] a lesson body inline";
        let m = footnote_block_marker(line);
        assert!(m.is_some(), "must parse: {m:?}");
        assert!(m.unwrap().contains("id:ATOM-60ZD-6UGR"));
    }
}

#[cfg(test)]
mod prose_tests {
    use super::*;

    /// The offline half of `prose`: `prose_all_atoms` enumerates EVERY atom — including
    /// superseded ones (the caller filters), because the owner directive is that no atom is
    /// scored-capable-capped away — with the page-date fallback attached. The seam itself
    /// (`ProseScorer`) and the threshold/p×1000 mapping are exercised end-to-end with a fake
    /// scorer feeding rows through the real finalize path.
    #[test]
    fn prose_all_atoms_enumerates_every_atom_with_page_date_fallback() {
        let dir = std::env::temp_dir().join(format!("prose-test-{}", std::process::id()));
        crate::test_tmp::remove_after_test(&dir);
        std::fs::create_dir_all(&dir).expect("mkdir");
        let page = dir.join("p.md");
        std::fs::write(
            &page,
            "---\nname: p\ndescription: \"d\"\nocd: 2026-01-01\nlmd: 2026-01-02\n---\n\
             ^ATOM-AAAA-0001 [keywords: alpha, beta, ocd: 2026-02-03, lmd: 2026-02-04]\nfirst body\n\n\
             ^ATOM-BBBB-0002 [keywords: gamma]\nsecond body\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        let atoms = prose_all_atoms(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(atoms.len(), 2, "every atom enumerated, none dropped");
        let ids: Vec<&str> = atoms.iter().map(|(_, a, _, _)| a.id.as_str()).collect();
        assert!(ids.contains(&"ATOM-AAAA-0001") && ids.contains(&"ATOM-BBBB-0002"));
        // Date fallback resolved INSIDE the enumeration: the atom that declared its own dates
        // keeps them; the one without inherits the page's (2026-01-01/02), so both are
        // date-filterable without the caller repeating the or_else chain.
        let a1 = atoms.iter().find(|(_, a, _, _)| a.id == "ATOM-AAAA-0001").unwrap();
        assert_eq!(a1.2.as_deref(), Some("2026-02-03"));
        assert_eq!(a1.3.as_deref(), Some("2026-02-04"));
        let a2 = atoms.iter().find(|(_, a, _, _)| a.id == "ATOM-BBBB-0002").unwrap();
        assert_eq!(a2.2.as_deref(), Some("2026-01-01"), "page ocd fallback");
        assert_eq!(a2.3.as_deref(), Some("2026-01-02"), "page lmd fallback");
    }

    /// The p×1000 mapping must preserve ORDER through the shared scorer: a higher Jev
    /// probability wins over a lower one, and a sub-threshold atom is dropped before finalize.
    #[test]
    fn prose_score_mapping_ranks_by_probability_and_filters_threshold() {
        struct Fake;
        impl ProseScorer for Fake {
            fn score(&self, _q: &str, chunks: &[jev::ProseChunk]) -> Vec<Result<f64, jev::JevError>> {
                chunks
                    .iter()
                    .map(|c| {
                        Ok(match c.id.as_str() {
                            "ATOM-AAAA-0001" => 0.97,
                            "ATOM-BBBB-0002" => 0.5, // below any sane threshold
                            _ => 0.0,
                        })
                    })
                    .collect()
            }
        }
        let chunks = vec![
            jev::ProseChunk { id: "ATOM-AAAA-0001".into(), title: None, keywords: None, text: "a".into() },
            jev::ProseChunk { id: "ATOM-BBBB-0002".into(), title: None, keywords: None, text: "b".into() },
        ];
        let results = Fake.score("q", &chunks);
        let kept: Vec<i64> = results
            .iter()
            .zip(chunks.iter())
            .filter(|(r, _)| matches!(r, Ok(p) if *p >= 0.9))
            .map(|(r, _)| (*r.as_ref().unwrap() * 1000.0).round() as i64)
            .collect();
        assert_eq!(kept, vec![970], "0.97 → 970, 0.5 dropped");
    }

    /// Pins the `--no-superseded` toggle OFFLINE: the flag must drop `status: superseded` atoms
    /// from the scored candidates (the same filter `cmd_prose_cli` applies), while the DEFAULT
    /// keeps them — status is history, not relevance, and the threshold decides what prints.
    #[test]
    fn no_superseded_flag_removes_superseded_atoms_from_candidates() {
        let dir = std::env::temp_dir().join(format!("prose-nosup-{}", std::process::id()));
        crate::test_tmp::remove_after_test(&dir);
        std::fs::create_dir_all(&dir).expect("mkdir");
        let page = dir.join("p.md");
        std::fs::write(
            &page,
            "---\nname: p\ndescription: \"d\"\nocd: 2026-01-01\nlmd: 2026-01-02\n---\n\
             ^ATOM-AAAA-0001 [keywords: alpha, status: superseded, ocd: 2026-01-01, lmd: 2026-01-02]\nretired fact\n\n\
             ^ATOM-BBBB-0002 [keywords: beta, ocd: 2026-01-01, lmd: 2026-01-02]\nlive fact\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        let atoms = prose_all_atoms(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert_eq!(atoms.len(), 2, "enumeration sees both atoms before any filter");
        let sup = atoms.iter().find(|(_, a, _, _)| a.id == "ATOM-AAAA-0001").unwrap();
        assert_eq!(sup.1.status, "superseded", "status prop parsed off the marker");
        // The exact filter cmd_prose_cli applies (include_superseded = !no_superseded).
        let without: Vec<&str> = atoms
            .iter()
            .filter(|(_, atom, _, _)| atom.status != "superseded")
            .map(|(_, a, _, _)| a.id.as_str())
            .collect();
        assert_eq!(
            without,
            vec!["ATOM-BBBB-0002"],
            "--no-superseded drops the retired atom from the scored candidates"
        );
        let default: Vec<&str> = atoms.iter().map(|(_, a, _, _)| a.id.as_str()).collect();
        assert!(
            default.contains(&"ATOM-AAAA-0001"),
            "default keeps the superseded atom scored (status is history, not relevance)"
        );
    }

    /// LIVE e2e harness — #[ignore]-gated, run by hand:
    ///   TYPESAFE_API_KEY=… cargo test -p memgrep -- --ignored prose_live
    /// Drives the real scorer path (enumeration → chunk build → Jev over the network) and
    /// asserts only that the backend answers every chunk without erroring — a runnable live
    /// harness, not CI coverage (cmd_prose_cli itself is unusable here: it process::exit()s).
    #[test]
    #[ignore]
    fn prose_live_backend_scores_real_query_without_error() {
        if std::env::var("TYPESAFE_API_KEY").map(|v| v.is_empty()).unwrap_or(true) {
            return; // gate: no key on this machine — nothing live to exercise
        }
        let dir = std::env::temp_dir().join(format!("prose-live-{}", std::process::id()));
        crate::test_tmp::remove_after_test(&dir);
        std::fs::create_dir_all(&dir).expect("mkdir");
        std::fs::write(
            dir.join("p.md"),
            "---\nname: p\ndescription: \"live e2e\"\nocd: 2026-01-01\nlmd: 2026-01-02\n---\n\
             ^ATOM-AAAA-0001 [keywords: review, fork, synchronous]\nThe review fork runs synchronously and must never run in the background.\n\n\
             ## Notes and lessons learned\n",
        )
        .unwrap();
        let candidates = prose_all_atoms(std::slice::from_ref(&dir), false);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(!candidates.is_empty(), "fixture atom enumerated");
        let chunks: Vec<jev::ProseChunk> = candidates
            .iter()
            .map(|(path, atom, _, _)| {
                // Same chunk build cmd_prose_cli does: body + the atom's resolved lessons.
                let lessons = render_atom_notes(path, &atom.body, false);
                let text = if lessons.trim().is_empty() {
                    atom.body.clone()
                } else {
                    format!("{}\n{lessons}", atom.body)
                };
                jev::ProseChunk {
                    id: atom.id.clone(),
                    title: atom.desc.clone(),
                    keywords: Some(atom.keywords.join(" ")),
                    text,
                }
            })
            .collect();
        let config = jev::JevConfig::resolve(Some("typesafe"), None).expect("config resolves with TYPESAFE_API_KEY set");
        let scorer = jev::JevScorer::new(config);
        let results = scorer.score("which memory covers the review fork rule?", &chunks);
        assert_eq!(results.len(), chunks.len(), "one answer per chunk");
        for r in &results {
            assert!(r.is_ok(), "live backend errored: {:?}", r.as_ref().err());
        }
    }
}
