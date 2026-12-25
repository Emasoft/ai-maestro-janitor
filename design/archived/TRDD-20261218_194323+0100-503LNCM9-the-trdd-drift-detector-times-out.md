---
trdd-id: 503LNCM9
title: The trdd-drift detector times out
column: superseded
status: archived
created: 2026-12-18T19:43:23+0100
updated: 2026-12-25T10:52:58+0100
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
approval-datetime: 2026-12-18T19:43:23+0100
superseded-by: [BZWNUYM4]
---

# The trdd-drift detector times out

Heartbeat finding 2026-12-18, HIGH DETECTOR-FAIL: trdd-drift failed 3 passes in a row (error:timeout). The per-detector timeout defaults to 120 s (dispatch.py, _run_detector); a comment in dispatch.py records it at 25 s or more on an earlier measurement. Not timed again yet. Do: time it on the current board at CPU 70 or less, then make it finish within the timeout.

## Approval log

- 2026-12-18T19:43:23+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-25T10:52:58+0100 — SUPERSEDED by main-agent@ai-maestro-janitor. same fault as the older card.
