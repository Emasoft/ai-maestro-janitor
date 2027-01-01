---
trdd-id: UCPUWS0H
title: secret shield flags numeric literals like 2_000_000 as secrets
column: cancelled
status: archived
created: 2026-12-07T12:36:51+0100
updated: 2026-12-26T19:32:24+0100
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
approval-datetime: 2026-12-07T12:36:51+0100
---

# secret shield flags numeric literals like 2_000_000 as secrets

GitHub issue Emasoft/ai-maestro-janitor#410. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: hooks/secret-shield/patterns.ts:164-175 looksSecret passes any value of length 6 or more with a digit; treat numeric, underscore and arithmetic values and glyph-only quoted values as non-secret. The vendored copy is also in secrets-shield-core.

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:51+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T19:32:24+0100 — CANCELLED by main-agent@ai-maestro-janitor. no change: the secret pattern is not loosened; the owner may reverse it.

## Decision 2026-12-26

NO CHANGE. Underscore-grouped numbers and drawing glyphs stay hidden, because a password of that shape would otherwise show. Note for a later decision: the plain spelling 2000000 is already shown today, only the underscores make it hidden (janitor#410).
Decided by the main agent, not by the owner, under the standing orders to decide itself and never to loosen the shield, widen access, spend more or change a default unasked. The owner can reverse it at any time: that would be a new card.
