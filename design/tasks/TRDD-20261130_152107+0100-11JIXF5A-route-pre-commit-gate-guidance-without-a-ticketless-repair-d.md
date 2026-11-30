---
trdd-id: 11JIXF5A
title: Route pre-commit gate guidance without a ticketless repair dispatch (janitor#399)
column: todo
status: tasked
created: 2026-11-30T15:21:07+0100
updated: 2026-11-30T15:21:08+0100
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
approval-datetime: 2026-11-30T15:21:07+0100
relevant-rules: [28.1, 34.1]
---

# Route pre-commit gate guidance without a ticketless repair dispatch (janitor#399)

## Evidence
- [Janitor issue #399](https://github.com/Emasoft/ai-maestro-janitor/issues/399) reports a non-ticket repair prompt sent to a ticket-only agent on v3.11.1. The reporter restored the tracked hook. Do not infer the writer or repeat the dispatch in their checkout.
- This concerns dispatch authority, not the tracked hook line covered by #394. PRRD G34.1 requires tracking; PRRD G28.1 protects the effective secret scan.

## Acceptance
- [ ] Verify emitted guidance and worker entry-point contract against source and release. Remove unsupported ticketless repair dispatch.
- [ ] Require a valid authorized entry point before mutation. An invalid dispatch must leave repository files and hook state unchanged.
- [ ] Verify the regression with isolated fixtures. Preserve ticketed repair and live scanner requirements. Close only after verified delivery.

## Approval log

- 2026-11-30T15:21:07+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
