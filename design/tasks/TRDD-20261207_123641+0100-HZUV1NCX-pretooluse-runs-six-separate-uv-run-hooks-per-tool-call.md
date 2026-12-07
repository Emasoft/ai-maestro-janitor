---
trdd-id: HZUV1NCX
title: PreToolUse runs six separate uv run hooks per tool call
column: todo
status: tasked
created: 2026-12-07T12:36:41+0100
updated: 2026-12-07T12:36:41+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: refactor
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-07T12:36:41+0100
---

# PreToolUse runs six separate uv run hooks per tool call

GitHub issue Emasoft/ai-maestro-janitor#419. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: hooks/hooks.json PreToolUse: 6 scripts plus token-budget each go through hook-run.sh to uv run. Move to one dispatcher per event and cut janitor-control rewrites. Related TRDD-XFU1ACK1.

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:41+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
