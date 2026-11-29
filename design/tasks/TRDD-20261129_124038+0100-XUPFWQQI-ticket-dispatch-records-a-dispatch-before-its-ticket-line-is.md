---
trdd-id: XUPFWQQI
title: ticket-dispatch records a dispatch before its ticket line is printed, so a lost line spends an attempt
column: todo
status: tasked
created: 2026-11-29T12:40:38+0100
updated: 2026-11-29T12:40:38+0100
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
approval-datetime: 2026-11-29T12:40:38+0100
---

# ticket-dispatch records a dispatch before its ticket line is printed, so a lost line spends an attempt

From the review of the janitor#381 fix. scripts/detectors/ticket-dispatch.py:140-148 records the dispatch (status dispatched, dispatch ledger, daily budget) before the T-XXXXXXXX payload line reaches stdout. When that line is lost, no agent starts, and the stale reclaim (scripts/lib/tickets.py:232-269, TICKET_STALE_S 3600 s) spends one of the 3 attempts after about 1 h; after 3 losses the ticket is needs_human. The #381 fix stops the drift filter from folding the line and prints a visible notice when a ticket token has none, but the record-before-print order is unchanged. Fix: record the dispatch only once the line is printed, or have the dispatcher confirm it.

## Approval log

- 2026-11-29T12:40:38+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
