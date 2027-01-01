# XI10BA5D A2 step 4 — gate tests landed (worker report)

**Date:** 2026-09-28. **Scope:** tests only + one TODO comment; no production code changed, nothing committed (per constraints).

## Verification

- `cargo check --manifest-path scripts/memgrep/Cargo.toml` → exit 0.
- Full suite: `cargo test` → **333 unit passed, 159 CLI passed, 0 failed, 1 ignored** (the pre-existing `#[ignore]`-gated live-e2e `prose_live_backend_scores_real_query_without_error`). No pre-existing failures, so no stash roundtrip was needed.
- The four new tests by name: all 4 pass.

## Landed

### 1. The two owed step-3 review tests (binding) — `scripts/memgrep/src/pre_write.rs` `mod tests`

- **`gate_verdict_tracks_the_proposed_bytes_not_the_disk_state`** (dest-purity). The two hypotheses predict opposite refusals: the page ON DISK carries only an unclosed fence (`page-unclosed-fence`), the PROPOSED bytes carry only a keyword-less atom (`atom-no-keywords`). Asserts the refusal names the proposed violation and NEVER mentions the disk one, then writes the proposed bytes to a second file and asserts the refusal's `[code]` set equals a fresh `lint_page_text`+`write_gate_blocks` pass over what landed.
- **`refusal_message_carries_no_page_body_content`** (no-leak). Fixture carries three canaries where page text lives (body prose, atom `desc:` props, inside a fenced block); asserts none appears in the refusal message. The atom ID is deliberately canary-free — naming ids in refusals is the design (step-5 id-set rule must name them).

### 2. Named test 4 (the one runnable TODAY) — `scripts/memgrep/src/memory.rs` `mod tests`

- **`gated_write_preserves_the_user_symlink`** and **`a_refused_gated_write_leaves_the_user_symlink_untouched`**, per the design doc's §4 with three deviations:
  1. Both fns are whole-body `#[cfg(unix)]` (design doc asked for the marker; `create_user_symlink` is a non-unix no-op, so the assertions would be vacuous elsewhere).
  2. The scope dir is `<tmp>/.claude/project/memory` (doc's snippet used bare `<tmp>/memory` — that is not the `scope_layer` PROJECT substring; the sibling `pubglobal_project_page` harness shape was reused).
  3. All path-derived facts (symlink-ness, canonicalize resolution, page bytes) are captured BEFORE the temp dirs are removed, matching the module's house convention; the doc's snippet asserted after cleanup, which reports NotFound instead of "not a symlink" — first run proved it (32-test poison cascade, fixed before any further landing; see Deviations).

### 3. The JEV TODO line — `scripts/memgrep/src/jev.rs`

One line at the fallback re-issue site (inside `score`, just above the fresh-breaker fallback `score_pass` call, where a timeout-straggler/chain-flip concern actually attaches):

```rust
// TODO(test): timeout-straggler re-spend + chain-flip stderr note — review of 1daced30
```

Nothing else in jev.rs (diff: +1 line).

### Tests 1–3 (id-set) — NOT landed, left in the design doc

`PageInventory` / `enforce_id_rules` do not exist in the tree (grep-verified across `scripts/memgrep/src/*.rs`), so the doc's fns do not compile against the current surface. Per the constraint ("otherwise leave them in the doc — do not force"), they were NOT added as `#[ignore]` stubs; the doc's §6 markers stand as the step-5 landing instructions. No TODO marker was left in source — the doc is the single home for them, and an `#[ignore]` fn that cannot even be written without its symbols would be dead weight.

## Deviations / notes for the committer

- **Fixed mid-flight, worth one glance in review:** the doc's cleanup order (remove dirs → assert on paths inside them) panicked in the first parallel run and poisoned `EDIT_ENV_MUTEX`, cascading to 31 unrelated env-var tests. Root cause was the doc snippet, not the gate; the fix is the capture-before-cleanup shape every neighboring test already uses. No production code touched by this.
- The doc's `is_some_and`/`Result::zip` snippets didn't compile against the real `std::fs` API (`symlink_metadata`/`canonicalize` return `Result`); adjusted to the module's existing `.is_ok_and(...)` / `.canonicalize().ok().zip(...)` idiom (cf. `new_page_public_project_creates_the_flag_and_the_symlink_in_one_write`).
- dest-purity's second half lints the written file with its own just-read content (`landed`) — that is the exact shape the design doc specified ("write a fixture to a temp file … compare against lint_page_text on the written file"); the discriminating half is the first (disk/proposed diverge), which stands alone if the second is ever questioned.
- `updated:` on the TRDD card was NOT bumped — the card is `design/tasks/*`, explicitly out of my scope.
- Diff: `scripts/memgrep/src/pre_write.rs` +92, `scripts/memgrep/src/memory.rs` +121, `scripts/memgrep/src/jev.rs` +1. No fixture files touched.
