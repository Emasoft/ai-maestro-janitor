# TRDD-XI10BA5D A2 step 3 — pre_write.rs landed, update-mem-topic wired through the gate

**Date:** 2026-09-28
**Card:** design/tasks/TRDD-20260923_224431+0200-XI10BA5D-memgrep-is-the-only-tool-allowed-to-create-or-edit-wikimem-p.md, A2 step 3 of the 6-step sequence
**Outcome:** DONE. `scripts/memgrep/src/pre_write.rs` landed (prepare/commit, minimal — ONE verb gated); `cmd_edit_cli` (update-mem-topic) wired through `pre_write::write_gated`; cargo check exit 0; Rust suite 318+159 fully green; Python suite 17,659 passed / 3 pre-existing failures proven at HEAD via stash roundtrip. No commits made (main verifies + commits).

## What landed

### 1. `scripts/memgrep/src/pre_write.rs` (new, 100 lines incl. tests)

- `prepare(dest, proposed) -> Result<()>` — runs `lint_page_text` report-only on the PROPOSED final
  bytes, filters through `write_gate_blocks` (step 2's classifier, used as-is over the WHOLE result
  per NOTE-A — no diff-scoped tier added), refuses naming EVERY blocking violation with the count
  and lint's exact `SEV path:line [code] — msg` shape per line (diffable against `memgrep lint`
  output; content-snippet-free by construction, since every lint check already omits snippets).
- `write_gated(dest, proposed) -> Result<()>` — `prepare` then commit through the existing
  `atomic_write_page` (unchanged: control-byte refusal, publish-globally convergence loop,
  junk-symlink sweep). A refusal fires BEFORE commit, so nothing is written and no side effect runs.
- NOT in this step (later steps of the same card, per the reviewed sequence): id-set / ocd / lmd
  rules, one-sided-link refusal, `prepare_batch` batch atomicity, stderr disclosure, sha256 print.
- Two unit tests: refusal names every blocking violation (two-code fixture — note: the atom must
  come BEFORE the unclosed fence, because the fence check deliberately suppresses findings below
  it); grandfathered-only findings pass prepare (proves the classifier is wired, not "any ERROR
  refuses", the reading step 2's reconciliation deliberately replaced).

### 2. `cmd_edit_cli` wired (memory.rs)

The one `atomic_write_page(&a.page, &out)` call became `crate::pre_write::write_gated(&a.page, &out)?`,
with a comment naming it the FIRST gated verb and that every other verb stays ungated until its own
reviewed commit. `atomic_write_page` itself is UNTOUCHED — the other verbs keep calling it directly,
so no shared-helper coupling forced wider wiring (the STOP condition in the dispatch prompt did not
trigger).

### 3. Visibility changes in memory.rs (mechanical)

`Severity` enum, `Severity::label`, `lint_page_text`, `write_gate_blocks`, `write_gate_floors` made
`pub(crate)`; the two `#[allow(dead_code)]` attributes on the gate fns removed (their production
caller now exists). `WRITE_GATE_GRANDFATHERED_CODES` stays private (only memory.rs tests read it).
No behavior change in any step-1/2 code.

## Tests

### New (4)

| Test | Where | What it pins |
|---|---|---|
| `prepare_names_every_blocking_violation_not_just_the_first` | pre_write.rs | refusal names count + both codes |
| `prepare_does_not_refuse_grandfathered_findings` | pre_write.rs | grandfathered debt passes prepare |
| `edit_refuses_a_write_whose_proposed_bytes_trip_a_floor_code` | memory.rs | gate WIRING: proposed floor code → non-zero, violation named, page BYTES byte-identical |
| `edit_writes_through_the_gate_when_the_proposed_bytes_are_clean` | memory.rs | conformance pass-through: a clean edit writes |

### The named test-inventory items from the working plan

- 9 `edit_*` tests: all pass UNCHANGED. Their fixtures (`edit_test_scope` bare pages, `PUBGLOBAL_*`)
  trip only grandfathered codes — exactly what step 2's `edit_test_scope_fixture_collides_only_with_
  grandfathered_codes` / `pubglobal_page_missing_fixture_collides_only_with_grandfathered_codes`
  predicted. No fixture content was modified; no gate exemption was added.
- 2 `atomic_write_page` direct tests + `n_changes_run_n_plus_1_convergence_phases_never_a_batched_pair`:
  all pass unchanged (they exercise the commit primitive, which is untouched).
- {dropped-atom, id-reuse, ocd-change, symlink-preserved}: correctly OMITTED — the first three are
  id-set/ocd rules that do not exist until later steps; symlink-preservation is `read_page_for_write`'s
  pre-existing refusal (a symlinked page never reaches the gate), so `cmd_edit_cli`'s current behavior
  does not naturally exercise it through the gate. Not forced, per dispatch instructions.

### Verification

- `cargo check` exit 0.
- `cargo test`: 318 passed + 1 ignored (bin), 159 passed (lib). 314 at HEAD + 4 new.
- `uv run pytest -q`: **17,659 passed, 2 skipped, 3 FAILED** — the 3 failures
  (`test_detector_roster_completeness.py::test_every_registered_detector_is_named_in_the_roster`,
  `test_git_optional_locks_guard.py::test_every_readonly_git_invocation_under_scripts_is_protected`,
  `test_wikimem_spec_drift.py::test_dispatch_list_matches_the_verbs_this_test_checks`) were proven
  PRE-EXISTING at HEAD: `git stash push -u -- scripts/memgrep/src/`, reran the 3 → identical
  failures, `git stash pop`, reran full Rust suite → green again. (The spec-drift one: a `prose`
  verb was added to main.rs's dispatch without updating the test's VERBS set — not from this pass;
  this pass's only main.rs change is the `mod pre_write;` line.)

## Deviations from the reference draft (scripts_dev/pre_write_rs_draft_XI10BA5D-A2.rs)

The draft was NOT sanctioned and was deliberately not followed wholesale. This step's module is
~100 lines vs the draft's ~517: no `PreparedWrite`/`PageInventory` types, no id-rule engine, no
in-memory publish-globally fixed point. Rationale for the last point: the auto-fix half of the
owner's pipeline already lives at commit (`atomic_write_page`'s convergence loop), and the findings
commit fixes are exactly the codes the gate GRANDFATHERS (`publish-globally-*`) — so prepare never
refuses what commit is about to repair, and an in-memory normalize twin would duplicate the loop
the card says lives at the single-page primitive. When per-page fixing is added (the reserved `fix`
param of `lint_page_text`), it slots into `prepare`.

## Quality notes for the reviewer (step-2 review follow-ups)

- **Named-field access on Violation:** not applicable — `Violation` is a tuple type alias
  `(Severity, String, usize, String, &'static str)` with no named fields; "where the signature
  allows" it doesn't. `prepare` destructures by position with named local bindings (`for (sev, _p,
  line, m, code)`), the clearest tuple access available. Converting the alias to a named struct is
  a cross-cutting lint-code change, out of this step's scope.
- **Demotion risk (observed, NOT introduced):** the gate's decision reads `v.0 == Severity::Error`
  via `write_gate_blocks`, and `every_error_code_lint_page_text_emits_is_classified` only iterates
  ERROR-tier codes. If a future change DEMOTES a floor code to WARN, the gate silently stops
  blocking it AND the completeness test stops seeing the code at all — `write_gate_floors()` would
  carry a stale entry with nothing failing. Risk is pre-existing (step 2's shape); a cheap future
  guard would assert every `write_gate_floors()` code is still EMITTED at ERROR by the fixture set.
  Flagged per dispatch instructions; not fixed here (step 3's code contains no demotion).
- Fixture collision tests (step 2) held in practice: zero fixture edits were needed to keep the
  suite green under the live gate.

## Tree state

```
modified:   scripts/memgrep/src/main.rs    (1 line: mod pre_write;)
modified:   scripts/memgrep/src/memory.rs  (pub(crate) x5, allow removals x2, gate call + comment, +2 tests)
new file:   scripts/memgrep/src/pre_write.rs
```

Uncommitted, per dispatch constraints (main verifies + commits).
