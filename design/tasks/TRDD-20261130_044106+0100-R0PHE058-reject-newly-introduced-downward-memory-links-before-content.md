---
trdd-id: R0PHE058
title: Reject newly introduced downward memory links before content writes
column: testing
status: tasked
created: 2026-11-30T04:41:06+0100
updated: 2026-12-04T06:45:00+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: bugfix
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-30T04:41:06+0100
relevant-rules: [34.1]
implementation-commits: [956309d6]
---

# Reject newly introduced downward memory links before content writes

Tracks https://github.com/Emasoft/ai-maestro-janitor/issues/398 under PRRD G34.1. Make content-write preflight enforce the same downward-scope restriction as lint. Check new, replace and update paths. Preserve valid upward links, same-scope reciprocity and the ability to repair old pages. Acceptance requires a focused rejection test with synthetic, isolated memory roots, plus a positive control.

## Approval log

- 2026-11-30T04:41:06+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-04T06:41:46+0100 — column → testing by main-agent@ai-maestro-janitor. gate committed in 956309d6, focused tests only

## State 2026-12-04

2026-12-04 05:06 (main agent): this card sat untracked since 2026-11-30 and was labelled not-mine in session summaries; that label was wrong by the evidence found today: the main session transcript holds the trddgrep new call for this title and fastedit calls on pre_write.rs (transcript line counts only, text not read). Uncommitted work in the main checkout that matches this card, content NOT reviewed and tests NOT run: staged scripts/lib/memory_content_precheck.py (+20 -3) and tests/test_memory_candidates_cli.py (+45), last written 2026-12-01 08:23 and 04:33; unstaged scripts/memgrep/src/memory.rs and scripts/memgrep/src/pre_write.rs (367 insertions, 35 deletions together), last written 2026-12-01 04:37 and 04:38. Whether all four files belong to this card is not established. NEXT: read both diffs whole, split by card, commit what is sound; no memgrep build from the dirty tree until then.
2026-12-04 05:16 CORRECTION to the line above and to the message of commit 5513293e: the two STAGED files do NOT belong to this card. Their staged diff, read whole by the main agent (95 lines), makes atomize_defect and enrich_pages skip merge tombstones (is_merge_tombstone) and adds test_atomize_ignores_merge_tombstone and test_enrich_ignores_merge_tombstones_in_scheduler_and_cli; nothing in it concerns downward links. Their owning card or ticket and their writer are not identified; lineage candidate: commits 3c83badd4 and b89c7ab02 of ticket T-69GF2ZXV. They must not be committed under this card. Only scripts/memgrep/src/memory.rs and scripts/memgrep/src/pre_write.rs remain candidates for this card, by a review lead (a function named refuse_introduced_downward_links), not yet read by the main agent. The claim that this session wrote any of the four files rests on transcript line counts that cannot tell an edit from a read; treat the writer as unknown. This section should become the STATE head block when the card is pulled.
2026-12-04 about 06:41 (main agent) CURRENT STATE, supersedes the two lines above. Committed as 956309d6: scripts/memgrep/src/pre_write.rs (refuse_introduced_downward_links, called in prepare_batch_gated before the one-sided check; 3 downward_gate tests and a scope helper) and scripts/memgrep/src/memory.rs (write_link_snapshots, lint_link_graph, graph_from_notes, resolve_pending, prospective_link_path, canonical_link_path; scope_layer classifies a missing page by its canonical parent). Both diffs read whole by the main agent. Writer of the code not established; the 05:06 line's claim that the four files match this card is retracted (the two Python files went to TRDD-GZLK6BFH, commit ac4bb9e5). Two WHY comments deleted by the change were put back by a worker, reworded to match the new code (comment-only delta checked against the earlier diff). Verified: debug build under /private/tmp compiles; 3 downward_gate tests pass (503 unit and 250 CLI tests filtered out, not run); lint over the real LOCAL, PROJECT and USER stores gives byte-identical output (425 lines) with the clean build of 01:36, meaning no difference on the current corpus only; no file in the LOCAL or USER store changed during the lint runs (mtime); scoped_env overrides are per-thread, so the new tests do not touch process env. OPEN before complete: (a) full memgrep suite, at the pre-push run; (b) tldr impact scope_layer was killed (exit 137) under memory pressure, callers not listed; (c) a fixture with one page name in two scopes to exercise the new name ordering in lint_link_graph; (d) every gated write now reads the three configured stores twice: cost not measured, and gate tests without a scope override walk the real stores; (e) creating a LOCAL or PROJECT page is refused when a wider-scope page holds a dangling link of that name, with a message that names no page: decide whether a memory agent can act on that refusal; (f) acceptance asks to check new, replace and update paths: only write_gated and prepare_batch_gated were exercised by the tests, the three verbs were not run end to end; (g) UBS at commit reported 1 critical, rust.ownership.panic-macro at memory.rs:6584, a line this change does not touch; (h) issue 398 not read.
2026-12-04 about 06:45 (main agent) CORRECTION to the message of commit 956309d6, which calls the comparison read-only lint: memgrep lint WRITES by design (it autofixes publish-globally and symlink drift on every page it visits) unless --no-fix is passed, and both runs (the clean build of 01:36 and the uncommitted debug build) ran without it over the live LOCAL, PROJECT and USER stores. Observed after the runs: no file in the LOCAL or USER store with a modification time after 06:06, and git status clean for the PROJECT store; index or sidecar files outside those folders were not checked. Any later comparison must pass --no-fix.
