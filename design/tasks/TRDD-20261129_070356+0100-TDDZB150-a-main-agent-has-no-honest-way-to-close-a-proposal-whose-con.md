---
trdd-id: TDDZB150
title: A main agent has no honest way to close a proposal whose condition cleared
column: todo
status: tasked
created: 2026-11-29T07:03:56+0100
updated: 2026-11-29T07:04:05+0100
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
approval-datetime: 2026-11-29T07:03:56+0100
---

# A main agent has no honest way to close a proposal whose condition cleared

## Approval log

- 2026-11-29T07:03:56+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-29T07:04:05+0100 — column → todo by main-agent@ai-maestro-janitor. open GitHub issue 372, owner order 2026-11-29 to answer every issue

## STATE

Source: GitHub issue 372 (filed by the report-sanitizer session).
Measured 2026-11-29: ticket_proposal.retract() withdraws a proposal only when a detector calls it through issue_catalog.reconcile(), and ledger-to-card proposals have no such caller; cards_for_key() reads only design/proposals/. A main agent can only hand-edit the card (the WITHDRAWN BY THE JANITOR line plus column refused), as the fastedit session did on 2026-11-29.
Fix: a CLI verb (for example ticket_cli.py withdraw <TRDD-id> --reason) that calls retract() after re-checking the finding is gone, so the withdrawal is recorded the same way a detector records it; tests on a real proposals folder; then answer issue 372.
