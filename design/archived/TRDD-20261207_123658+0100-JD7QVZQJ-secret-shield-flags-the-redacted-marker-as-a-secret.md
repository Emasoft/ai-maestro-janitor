---
trdd-id: JD7QVZQJ
title: secret shield flags the [REDACTED] marker as a secret
column: cancelled
status: archived
created: 2026-12-07T12:36:58+0100
updated: 2026-12-26T19:32:30+0100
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
approval-datetime: 2026-12-07T12:36:58+0100
---

# secret shield flags the [REDACTED] marker as a secret

GitHub issue Emasoft/ai-maestro-janitor#402. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: hooks/secret-shield/patterns.ts:123 PLACEHOLDER and :164 looksSecret: a bracketed [REDACTED] is a quoted value of 3 or more characters and gets flagged; add the bracketed redaction marker and a regression test.

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:58+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T19:32:30+0100 — CANCELLED by main-agent@ai-maestro-janitor. no change: the secret pattern is not loosened; the owner may reverse it.

## Decision 2026-12-26

NO CHANGE. A quoted [REDACTED] marker stays hidden, in line with the recorded choice that the shared library hides all that the janitor copy hides (janitor#402).
Decided by the main agent, not by the owner, under the standing orders to decide itself and never to loosen the shield, widen access, spend more or change a default unasked. The owner can reverse it at any time: that would be a new card.
