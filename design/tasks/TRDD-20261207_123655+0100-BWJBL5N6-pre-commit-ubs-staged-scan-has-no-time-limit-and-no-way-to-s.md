---
trdd-id: BWJBL5N6
title: pre-commit ubs staged scan has no time limit and no way to set one
column: todo
status: tasked
created: 2026-12-07T12:36:55+0100
updated: 2026-12-07T12:36:55+0100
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
approval-datetime: 2026-12-07T12:36:55+0100
---

# pre-commit ubs staged scan has no time limit and no way to set one

GitHub issue Emasoft/ai-maestro-janitor#405. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: Partial fix: 00104f52a raised shield_hook.py:61 to 900 s and git-hooks/ubs_partial_gate.py to 1200 s. Still open: git-hooks/pre-commit ubs --staged is unbounded, there is no option or env var for the limit, and no generated-file exemption (same remainder as #409).

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:55+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
