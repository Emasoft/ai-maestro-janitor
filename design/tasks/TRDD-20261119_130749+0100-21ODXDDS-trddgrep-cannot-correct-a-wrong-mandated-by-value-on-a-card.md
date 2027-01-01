---
trdd-id: 21ODXDDS
title: trddgrep cannot correct a wrong mandated-by value on a card
column: blocked
status: tasked
created: 2026-11-19T13:07:49+0100
updated: 2026-12-27T10:40:44+0100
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
approval-datetime: 2026-11-19T13:07:49+0100
relevant-rules: [34]
unblock-when: [issue:Emasoft/3-pillars-tasks-management#77 closed]
blocked-by: [gh:Emasoft/3-pillars-tasks-management#77]
pre-block-column: todo
blocker-probe: [gh, issue, view, 77, --repo, Emasoft/3-pillars-tasks-management, --json, state]
blocker-holds-if: match:OPEN
blocker-probe-canary: match:state
---

# trddgrep cannot correct a wrong mandated-by value on a card

## Symptom
Card TRDD-6IFL3OXG was created with `mandated-by: manager` although no manager exists in that session; `trddgrep set` and `trddgrep edit` both refuse the field ("written only by the create/approve code paths"), so the wrong value is now in committed history (c4834cb9). trddgrep is an ai-maestro tool: the fix belongs in the ai-maestro repo (filing there needs explicit owner approval); this card tracks it on the janitor side.

## Done means
- [ ] A sanctioned path exists to correct mandated-by, and 6IFL3OXG is corrected through it.

Filed under PRRD G34.1 (every issue becomes a ticket or a TRDD).

## Approval log

- 2026-11-19T13:07:49+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-26, main-agent@ai-maestro-janitor: reproduced with version 0.5.0 and reported as Emasoft/3-pillars-tasks-management#77. This card waits for that command; then correct TRDD-6IFL3OXG with it.
- 2026-12-27T10:39:47+0100 — column → blocked by main-agent@ai-maestro-janitor. waits for the command asked for in Emasoft/3-pillars-tasks-management issue 77
