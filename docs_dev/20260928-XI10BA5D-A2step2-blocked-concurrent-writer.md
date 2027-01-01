# XI10BA5D A2 step 2 (write-floor reconciliation) — BLOCKED: concurrent writer on memory.rs

**Date:** 2026-09-28 20:00-20:15 CEST
**Dispatch premise:** "tree is clean, nothing landed, you start fresh" — **FALSE at dispatch time.**
**Outcome:** No edits made to `scripts/memgrep/`. BLOCKED before writing any code.

## Why blocked

`scripts/memgrep/src/memory.rs` was actively modified by another process during my run:

| time (CEST) | evidence |
|---|---|
| 20:02 | file mtime; `git diff` showed 284 uncommitted insertions, section header `A2 write-gate floors (TRDD-XI10BA5D step 2)` at memory.rs:7267 — exactly my assignment |
| 20:04→20:06 | md5 `d83e0802…` → `e1893b58…`; size 738,648 → 711,338 |
| 20:06→20:10 | md5 → `4b788383…`; size 711,338 → 721,254 |

Three distinct hashes in ~8 minutes on a file I never touched. The content is structured step-2 work (a floor-set doc comment + table), not autosave noise — an agent is mid-flight on this task right now. Two writers on one 14k-line file corrupts it, and stomping their uncommitted work violates RULE 0. HEAD had also moved past the conversation snapshot (now `2bc25def`, memory-wording commits unknown to the snapshot).

Preserved for the main agent (no deletions, moves only into gitignored docs_dev/):
- `docs_dev/20260928-XI10BA5D-A2step2-uncommitted.patch` — the other writer's diff as of 20:02 (526 lines, the 20:02 state).
- `docs_dev/20260928-XI10BA5D-A2step2-memoryrs-uncommitted-backup.rs` — full memory.rs copy at the 20:02 state.

## What I completed anyway (read pass; reusable by the next dispatch or the live writer)

### The floor model already exists in code — the gate must NOT re-enforce it

- WRITE floors: `min_page_phrases()` = 15 (`MEMGREP_MIN_PAGE_PHRASES`, memory.rs:5276) and `min_keywords()` = 10 (`MEMGREP_MIN_KEYWORDS`, memory.rs:5254).
- LINT floors: `min_lint_page_phrases()` = 4 and `min_lint_keywords()` = 3 (memory.rs:5300-5312), with the rationale doc (measured corpus: floor 15 flagged 61% of pages).
- The write floors are ALREADY enforced per-verb at mint time: `cmd_new_page_cli` bails below 15 phrases / on dupes (memory.rs:3365-3388); `check_keyword_floor` refuses below 10 / on dupes for every atom+lesson write (memory.rs:5437-5468, `pub(crate)`).

Consequence: `page-description-too-few-phrases` and `atom-keywords-too-few` (the ERROR-tier LINT-floor codes) must be **excluded from the gate's floor set** — the card's rule "a new page meets the 15-phrase floor… a body-only change keeps the lint floor" means the gate refuses on them never; mint-time per-verb checks own that. Re-refusing them at the gate would block body-only edits of legacy pages below the write floor — defects the write did not introduce.

### Floor decision table (derived from the card; ready to apply)

Full per-page ERROR catalog of `lint_page_text` (memory.rs:6564-7263, 20 per-page codes) + cross-page codes from `lint_paths_with`:

**BLOCK-ALWAYS — corruption or silent loss; the owner's "no malformed memory file is ever written" set (15 codes):**
`control-byte-in-page`, `page-unclosed-fence` (janitor#279: everything below it is a confident lie), `footnote-dangling-ref`, `atom-bad-bracket`, `atom-unclosed-props`, `atom-dropped-props` (parser silently discards props), `atom-unquoted-desc`, `atom-no-keywords` (recall surface absent — the zero extreme, distinct from the 10-floor), `atom-keywords-duplicated`, `lesson-bad-bracket`, `lesson-empty-body`, `lesson-superseded-no-body` (never-delete rule), `lesson-unquoted-desc`, plus cross-page `atom-dup-id` (Check 8) and `link-downward-cross-scope`.

**GRANDFATHERED — never block a write; step-B tickets own them (4 codes):**
`page-no-notes-section`, `page-no-ocd`, `page-no-lmd`, `page-no-description`. Legacy-shape, not corruption: every real write path emits them (new-page template carries ocd/lmd/description/Notes at memory.rs:3456/3485), so a gate refusal is redundant for introduced cases and fatal for pre-existing ones. This is the fixture-collision set — see below.

**FLOOR-SPLIT — excluded from gate floors, owned per-verb at mint (2 codes):**
`page-description-too-few-phrases`, `atom-keywords-too-few` (rationale above).

**AUTO-FIXED UPSTREAM — cannot reach the gate on a healthy path:**
`publish-globally-not-symlinked`, `publish-globally-conflict` (ERROR-tier, but `normalize_page_until_clean` autofixes every publish-globally state inside `atomic_write_page` before any gate check; still-present = broken normalizer → refusing is the correct loud failure. Keep blocking as belt-and-braces or exclude — either defensible; recommend keep-blocking).

### Fixture collisions enumerated (the "naive any-ERROR gate breaks these" list)

- `memory.rs` `edit_test_scope` bodies (memory.rs:12779+, used by ~12 edit tests): `"hello world\n"`, `"---\nname: p\n---\nhello world\nunrelated atom untouched\n"`, `"dup dup dup\n"` → trip all four GRANDFATHERED codes.
- `PUBGLOBAL_PAGE_MISSING` (memory.rs:13131): has ocd/lmd/description/Notes; `description: "d"` = 1 phrase → would trip `page-description-too-few-phrases` (lint floor 4) — excluded from gate floors anyway.
- Sibling fixtures: `mem_reference.rs:365` (`description: "test page {name}"` ≈ 3 phrases), `mem_merge.rs:334/602/612/634/649/683/689/725`, `mem_split.rs:77` — all carry short descriptions and some lack Notes → the same grandfather/floor-split coverage handles them.

## Open questions for the owner

None blocking derived from the card: the strict-default was ratified by the advisor's 0-ERROR measurement across 345 pages (card, "SUPERSEDED 2026-09-23" note), and the grandfather set falls out of "refuse only defects the write ITSELF introduces". The one judgment call (publish-globally codes: keep vs exclude at the gate) is recorded above with a recommendation; step 3's wiring can defer it since normalization makes both branches unreachable in practice.

## Verification status

- No edits by me under `scripts/memgrep/` — `cargo check`/`cargo test` not run (the tree is a moving target; testing another writer's in-flight state proves nothing).
- The other writer's diff was NOT compile-verified by me either.

## Recommendation to orchestrator

Do not re-dispatch step 2 until the live writer is confirmed dead or done; then reconcile its uncommitted work against this decision table before committing. My table is independent of their implementation — if theirs matches, only the commit remains.
