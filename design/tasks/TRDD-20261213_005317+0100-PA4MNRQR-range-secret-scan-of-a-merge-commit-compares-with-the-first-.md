---
trdd-id: PA4MNRQR
title: Range secret scan of a merge commit compares with the first parent only
column: todo
status: tasked
created: 2026-12-13T00:53:17+0100
updated: 2026-12-13T00:53:17+0100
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
approval-datetime: 2026-12-13T00:53:17+0100
---

# Range secret scan of a merge commit compares with the first parent only

Follow-up of issue 430 (fix commit 3ba4ad813, staged scan only). scripts/lib/staged_secret_scan.py scan_range diffs a merge commit against parents[0] only, and MERGE_HEAD no longer exists once the merge commit is made, so the pre-push and publish range scans may flag the same lines the staged scan now accepts. Predicted from reading the code, not run. Work: for a commit with several parents, treat a line as pre-existing when the same path holds it in ANY parent; keep the fail-closed rule (an unreadable parent adds no lines); test with a real temp repo and a pushed-range scan of a merge commit; run the 430 tests too. Doable now under TRDD-S6GX1DHN. Not started.

## Approval log

- 2026-12-13T00:53:17+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
