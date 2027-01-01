---
trdd-id: 618QK93X
title: A detector that fails for good never gets a repair ticket
column: backburner
status: tasked
created: 2026-12-26T20:44:31+0100
updated: 2026-12-26T20:44:31+0100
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
approval-datetime: 2026-12-26T20:44:31+0100
---

# A detector that fails for good never gets a repair ticket

Found by a reviewer on 2026-12-26, read in the code, not measured. The dispatcher writes one DETECTOR-FAIL row per failure episode, when a detector has failed three times in a row. The detector ledger-to-card opens a ticket only for a finding that repeats: three separate rows, or two at least an hour apart. A detector that breaks and never recovers therefore writes one row, is shown once in the heartbeat, and gets no ticket, while one that breaks, recovers and breaks again gets its ticket. It is so for every detector, and older than the change that brought it up.

## Acceptance

- [ ] one DETECTOR-FAIL row of a janitor detector opens one repair ticket
- [ ] a detector that recovers by itself soon after opens none, or its ticket is closed by the recovery
- [ ] both have a test

## Approval log

- 2026-12-26T20:44:31+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
