---
trdd-id: OM29HYP7
title: Run the quiet heartbeat from a mod timer at zero model tokens
column: todo
status: tasked
created: 2026-11-29T23:55:58+0100
updated: 2026-12-23T10:32:24+0100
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
approval-datetime: 2026-11-29T23:55:58+0100
parent-trdd: WUIN2IGF
derived: true
---

# Run the quiet heartbeat from a mod timer at zero model tokens

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S13).

every cron fire is a billed model turn (96 a day per armed session at */15). Proposal: run scripts/dispatcher-stub.py from $.clock.every plus $.process.run and wake the model with $.prompt.submit only on an actionable bare token; ends the 7-day cron renewal. Trade-offs to settle first: fires keep the prompt cache warm (README:65); a delivered fire proves the API answers after a rate limit (README:52-55); $.prompt.submit without asUser adds a sender sentence that would break the bare-token protocol. Depends on the composed hooks module card (B1).

## Approval log

- 2026-11-29T23:55:58+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
