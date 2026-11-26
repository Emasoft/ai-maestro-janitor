---
trdd-id: 3OJZYD3F
title: trddgrep new writes created-by user when --author is omitted, so agent-written cards claim the user's authority
column: todo
status: tasked
created: 2026-11-26T21:36:09+0100
updated: 2026-11-26T21:36:09+0100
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
approval-datetime: 2026-11-26T21:36:09+0100
---

# trddgrep new writes created-by user when --author is omitted, so agent-written cards claim the user's authority

Observed twice: ADIFHEC5 (2026-11-22, written by a worker) and KKG72Q8Y (2026-11-26, written by the janitor repair agent) both carry created-by: user, approval-judge: user and an Approval log line 'MANDATE issued by user', although no user wrote or approved them. Both agents ran trddgrep new without --author. created-by is write-once, so trddgrep refuses the correction and the card has to leave project scope. The default turns an omitted flag into a false claim of the user's authority.

trddgrep is a 3-pillars tool, not janitor code. Fix belongs in its own repo: refuse trddgrep new without --author (or default to the calling agent's identity, never user). Until then, every agent prompt that may mint a card must pass --author explicitly.

## Acceptance
- [ ] defect filed on the repo that owns trddgrep
- [ ] janitor agent prompts and skills that mint cards pass --author
- [ ] trddgrep new no longer writes created-by: user unless the user runs it

## Approval log

- 2026-11-26T21:36:09+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
