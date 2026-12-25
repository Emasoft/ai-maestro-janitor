---
trdd-id: OAQADGCC
title: A detector whose script is missing or not executable is never counted as failing
column: todo
status: tasked
created: 2026-12-25T13:23:08+0100
updated: 2026-12-25T13:23:08+0100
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
approval-datetime: 2026-12-25T13:23:08+0100
---

# A detector whose script is missing or not executable is never counted as failing

Split from TRDD-P64SR014. scripts/dispatch.py returns before it records an outcome when the script of a detector is missing or not executable, so the count of failures in a row never starts and no finding is raised. Wanted: that case counts like a crash. Verify: a test with a missing and with a non-executable script reaches the finding at the third pass.

## Approval log

- 2026-12-25T13:23:08+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
