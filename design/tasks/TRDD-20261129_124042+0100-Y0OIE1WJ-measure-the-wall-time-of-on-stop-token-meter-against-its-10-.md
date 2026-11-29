---
trdd-id: Y0OIE1WJ
title: Measure the wall time of on-stop-token-meter against its 10 s hook budget
column: todo
status: tasked
created: 2026-11-29T12:40:42+0100
updated: 2026-11-29T12:40:42+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: spike
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-29T12:40:42+0100
---

# Measure the wall time of on-stop-token-meter against its 10 s hook budget

janitor#382 point (c). The hook was killed at 10519 ms and 11409 ms on 2026-11-19 and 2026-11-20 (BI14VF95), while its measured work is 0.09-0.14 s with p99 2.8 s over 5652 Stops (TRDD-Q4V1NDS8). Measure where the wall time goes (uv start-up through hooks/hook-run.sh, host stalls under load) and decide the budget or the launch path; no budget change before the measurement.

## Approval log

- 2026-11-29T12:40:42+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
