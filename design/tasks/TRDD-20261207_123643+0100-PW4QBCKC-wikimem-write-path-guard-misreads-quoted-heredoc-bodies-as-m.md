---
trdd-id: PW4QBCKC
title: wikimem write-path guard misreads quoted heredoc bodies as memory writes
column: todo
status: tasked
created: 2026-12-07T12:36:43+0100
updated: 2026-12-07T12:36:43+0100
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
approval-datetime: 2026-12-07T12:36:43+0100
---

# wikimem write-path guard misreads quoted heredoc bodies as memory writes

GitHub issue Emasoft/ai-maestro-janitor#418. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/hooks/pre-tool-wikimem-write-path.py:136 _REDIRECT_RE and :331 _shell_writes_memory_page: drop quoted-heredoc bodies before the segment split. Nearest TRDD-2F745FQ9.

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:43+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
