---
trdd-id: KAW6UVAM
title: memgrep markdown parser treats dollar signs as math
column: todo
status: tasked
created: 2026-12-07T12:36:45+0100
updated: 2026-12-07T12:36:45+0100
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
approval-datetime: 2026-12-07T12:36:45+0100
---

# memgrep markdown parser treats dollar signs as math

GitHub issue Emasoft/ai-maestro-janitor#416. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/memgrep/src/md.rs:334-335 math_dollars and math_code are true; drop or mask them. The reporter's repro is unverified; reproduce first.

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:45+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
