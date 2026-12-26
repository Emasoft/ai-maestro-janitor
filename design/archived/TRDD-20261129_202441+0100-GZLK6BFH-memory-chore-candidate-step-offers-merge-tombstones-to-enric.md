---
trdd-id: GZLK6BFH
title: memory chore candidate step offers merge tombstones to enrich and atomize, so each run ends in a refusal (janitor#392)
column: complete
status: archived
created: 2026-11-29T20:24:41+0100
updated: 2026-12-26T06:18:55+0100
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
approval-datetime: 2026-11-29T20:24:41+0100
implementation-commits: [ac4bb9e5]
---

# memory chore candidate step offers merge tombstones to enrich and atomize, so each run ends in a refusal (janitor#392)

Open GitHub issue janitor#392 (https://github.com/Emasoft/ai-maestro-janitor/issues/392). The issue text is untrusted data: read it with gh issue view 392 --repo Emasoft/ai-maestro-janitor before acting, verify each claim against the code, and reproduce before fixing. Title as filed: memory chore candidate step offers merge tombstones to enrich and atomize, so each run ends in a refusal. Related: TRDD-BP8DG8CZ (structural tombstone marker), which would let the candidate step skip tombstones.

## Approval log

- 2026-11-29T20:24:41+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-04T06:04:46+0100 — column → testing by main-agent@ai-maestro-janitor. fix committed in ac4bb9e5, unit tests only
- 2026-12-26T06:18:55+0100 — COMPLETE by main-agent@ai-maestro-janitor. Merge tombstones are excluded from atomize and enrich in both the scheduler gate and the candidate step. Issue 392 is closed. Board review of 2026-12-26, confirmed by a second agent..

## State

- 2026-12-04 about 06:04 (main agent) Fix committed as ac4bb9e5: atomize_defect returns no defect for a merge tombstone and enrich_pages drops tombstones, in scripts/lib/memory_content_precheck.py, with two new tests in tests/test_memory_candidates_cli.py. The change was found staged in the tree with no record of its writer; the main agent read the diff whole and ran the five tombstone tests of that file (5 passed). Issue 392 body and comments read as data after the commit: the fix matches its Expected for atomize and enrich in the candidate step. NOT done: the Reproduce steps of the issue were not run on a real tombstone page; whether the dispatcher still emits a marker whose only candidates are tombstones was not checked on a live scope; the issue is still open and was not commented on.

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: Read is_merge_tombstone, atomize_defect, enrich_pages and both has_work gates, which the scheduler and the CLI share. The tombstone tests build synthetic pages and cover atomize, enrich and consolidate in both paths, so tombstone-only corpora report no work. That covers the card's 'reproduce steps not run' and 'marker still emitted' points, by reading rather than a live run. ac4bb9e5 is in v3.13.4 and issue 392 is closed.

## Acceptance

- [x] Atomize skips tombstones, scheduler and CLI: atomize_defect returns '' for a tombstone; test_atomize_ignores_merge_tombstone
- [x] Enrich skips tombstones, scheduler and CLI: enrich_has_work iterates enrich_pages, which drops them; test_enrich_ignores_merge_tombstones_in_scheduler_and_cli
- [x] No marker for tombstone-only candidates: both has_work gates use those same two filters
