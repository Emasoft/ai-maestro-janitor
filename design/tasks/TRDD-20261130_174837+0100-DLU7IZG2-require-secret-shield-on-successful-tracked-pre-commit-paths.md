---
trdd-id: DLU7IZG2
title: Require Secret Shield on successful tracked pre-commit paths (janitor#400)
column: todo
status: tasked
created: 2026-11-30T17:48:37+0100
updated: 2026-11-30T17:48:37+0100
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
approval-datetime: 2026-11-30T17:48:37+0100
relevant-rules: [28.1, 34.1, 35.1]
---

# Require Secret Shield on successful tracked pre-commit paths (janitor#400)

## Evidence
- [Janitor issue #400](https://github.com/Emasoft/ai-maestro-janitor/issues/400) reports that an installed scanner call can be unreachable on an otherwise successful commit. The reporter observed this in v3.11.1; no independent live reproduction is claimed.
- This concerns scanner reachability, separate from #394 (portable integration) and #399 (ticketless dispatch). PRRD G28.1 protects effective scanning, PRRD G34.1 requires tracking, and PRRD G35.1 preserves owner authority.

## Acceptance
- [ ] Do not modify a tracked hook or report enforcement unless the owner-approved integration establishes that Secret Shield runs before every successful exit.
- [ ] In isolated tests using mocked check outcomes, verify the normal clean commit path runs both checks and scanner failure blocks the commit. A syntax or marker check alone is insufficient.
- [ ] Leave existing enforcement and valid ticket flow intact. Verify delivery before closing the issue.

## Approval log

- 2026-11-30T17:48:37+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
