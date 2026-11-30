---
trdd-id: JBO9ZQSJ
title: Verify downstream scanner fixes for secrets-shield-core#5
column: todo
status: tasked
created: 2026-11-30T14:14:12+0100
updated: 2026-11-30T14:18:49+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: security
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-30T14:14:12+0100
relevant-rules: [28.1, 34.1]
---

# Verify downstream scanner fixes for secrets-shield-core#5

## Evidence
- [Core issue #5](https://github.com/Emasoft/secrets-shield-core/issues/5) reports 48 hardcoded-secret, 34 secret-comparison, and one sensitive-log finding from UBS 5.5.26 strict on v0.1.2. Those are historical counts, not evidence of the current scan or of live credentials.
- PRRD G34.1 requires tracking. PRRD G28.1 protects effective scanning and redaction. This card tracks downstream verification, not the Core extraction design.

## Acceptance
- [ ] Verify Core has classified genuine findings and inert fixtures against a pinned revision, without storing or posting secret values. Do not change the scanner or disguise values to hide findings.
- [ ] Verify the same strict scanner policy, the upstream release, and the pin Janitor consumes. Preserve the legitimate finder and redactor tests.

## Approval log

- 2026-11-30T14:14:12+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
