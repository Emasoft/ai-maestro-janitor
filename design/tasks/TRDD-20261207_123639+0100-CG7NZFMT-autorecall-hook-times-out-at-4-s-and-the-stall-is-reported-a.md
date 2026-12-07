---
trdd-id: CG7NZFMT
title: autorecall hook times out at 4 s and the stall is reported as HOOK-003
column: todo
status: tasked
created: 2026-12-07T12:36:39+0100
updated: 2026-12-07T12:36:39+0100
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
approval-datetime: 2026-12-07T12:36:39+0100
---

# autorecall hook times out at 4 s and the stall is reported as HOOK-003

GitHub issue Emasoft/ai-maestro-janitor#421. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/hooks/on-prompt-submit-autorecall.py:43 _TIMEOUT_S = 4.0. Raise or retry, record the stall apart from HOOK-003, pass the dir root so the index is used (main() near :196). Related TRDD-7Q0I1HAC.

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:39+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
