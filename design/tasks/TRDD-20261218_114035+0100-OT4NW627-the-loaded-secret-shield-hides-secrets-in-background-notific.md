---
trdd-id: OT4NW627
title: The loaded secret shield hides secrets in background notifications
column: todo
status: tasked
created: 2026-12-18T11:40:35+0100
updated: 2026-12-18T11:51:28+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: security
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-18T11:40:35+0100
---

# The loaded secret shield hides secrets in background notifications

Owner order 2026-12-18 on TRDD-RYFF7ZZR. prompt.submit cannot rewrite a notification that starts a turn, the stored row's door is only inferred (delivery or prompt), and the prompt door is scanned only with an off-by-default option (reports_dev/shield-unify/mechanism.md section 4.5). Probe which door a task notification uses, make the shield rewrite it, and show with a built fake token that the model-facing row is masked. Blocks wiring (TRDD-2V7OAUPE).

## Approval log

- 2026-12-18T11:40:35+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Notes

- Accepted outcomes: the notification is rewritten, or, if the probe shows no mechanism can rewrite it, dropped or withheld, shown by test.
