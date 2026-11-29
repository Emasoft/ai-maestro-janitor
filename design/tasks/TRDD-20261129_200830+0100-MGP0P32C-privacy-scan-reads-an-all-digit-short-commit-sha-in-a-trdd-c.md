---
trdd-id: MGP0P32C
title: privacy scan reads an all-digit short commit SHA in a TRDD card as a US social security number
column: backburner
status: tasked
created: 2026-11-29T20:08:30+0100
updated: 2026-11-29T20:08:30+0100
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
approval-datetime: 2026-11-29T20:08:30+0100
---

# privacy scan reads an all-digit short commit SHA in a TRDD card as a US social security number

Found 2026-11-29: committing a card whose implementation-commits list held a 9-character short commit id made only of digits was blocked by the pre-commit privacy scan with [pii-us_ssn] on that line. The id was the short form of a real commit of this repository (a 12-character prefix of the same commit contains letters and passes). Worked around with a longer prefix that contains a letter. Fix: do not report pii-us_ssn for a 9-digit run inside a known commit-id field (implementation-commits:, commits:, a [hex, ...] list), or when it parses as a reachable commit of the repository; the 9-digit plain run with no separators is also a weak SSN signal on its own. A test with an all-digit short SHA in a card proves it.

## Approval log

- 2026-11-29T20:08:30+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
