---
trdd-id: JD7QVZQJ
title: secret shield flags the [REDACTED] marker as a secret
column: todo
status: tasked
created: 2026-12-07T12:36:58+0100
updated: 2026-12-07T12:36:58+0100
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
