---
trdd-id: AEDUJQCT
title: ledger-to-card cards routine daily advisories as recurring defects
column: backburner
status: tasked
created: 2026-11-27T03:11:25+0100
updated: 2026-11-27T03:11:25+0100
current-owner: user
created-by: user
task-type: bugfix
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: user
mandate: true
mandated-by: none
approved: true
approval-judge: user
approval-datetime: 2026-11-27T03:11:25+0100
---

# ledger-to-card cards routine daily advisories as recurring defects

Found while working T-A6K0ZP8Y (LEDGER-001, ADVISORY-REPORTS-PURGE). The producer's receipt is fixed in commit 6e2c68f9c (reports-purge no longer prints the routine seen-file trim). The systemic defect remains: ledger-to-card REPEAT_SPAN_S (3600 s) rule cards any advisory with two entries a day apart, so any daily detector whose routine output lands in the ledger becomes a ticket after two runs. Decision needed (owner): raise the span rule for non-hourly detectors, or exclude routine receipts at the quiet filter (dispatch._quiet_filter). Lead, not verified: trdd-state-reconciliation-seen.txt gained about 50 to 160 keys per day (trim receipts 2026-11-15 to 2026-11-26), so producers may re-emit keys trimmed out of the seen-file. Not investigated here.

## Approval log

- 2026-11-27T03:11:25+0100 — MANDATE issued by user (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
