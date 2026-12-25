---
trdd-id: 8JXKG489
title: A detector that keeps failing is announced once and never again
column: todo
status: tasked
created: 2026-12-25T13:23:14+0100
updated: 2026-12-25T13:23:14+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-25T13:23:14+0100
---

# A detector that keeps failing is announced once and never again

Split from TRDD-P64SR014. The HIGH finding is raised once per episode, at the third failure in a row. A detector that never recovers stays silent after that, and the one finding can scroll out of the block shown at session start. To decide first: how often to repeat, for example once a day, without new noise. Verify: a test in which a detector fails across two days gives one more finding on the second day and none in between.

## Approval log

- 2026-12-25T13:23:14+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
