---
trdd-id: Z2C1H1D2
title: The secret shield is slow on a quoted value that starts with many spaces
column: todo
status: tasked
created: 2026-12-25T15:36:03+0100
updated: 2026-12-25T15:36:03+0100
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
approval-datetime: 2026-12-25T15:36:03+0100
---

# The secret shield is slow on a quoted value that starts with many spaces

The library reports it as Emasoft/secrets-shield-core issue 28; the janitor's own copy has the same line. Measured 2026-12-25 on a loaded Mac with bun, best of 3, function redact in hooks/secret-shield/patterns.ts, input a=' plus n spaces plus z: 1,250 spaces 5 ms, 2,500 spaces 19 ms, 5,000 spaces 745 ms. The time grows far faster than the length, so one long padded line in a tool result can hold up a session.
Fix: take the repair of the library (in its v0.4.1, commit b2508060) or an equal one, with the same redactions as today. No pattern gets weaker.
Verify: a timing test for this input at 5,000 and 20,000 spaces, seen red with the old line, and the shield test suites unchanged and green.

## Approval log

- 2026-12-25T15:36:03+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
