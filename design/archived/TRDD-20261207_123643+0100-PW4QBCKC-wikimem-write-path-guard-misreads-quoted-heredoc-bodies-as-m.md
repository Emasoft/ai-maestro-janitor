---
trdd-id: PW4QBCKC
title: wikimem write-path guard misreads quoted heredoc bodies as memory writes
column: complete
status: archived
created: 2026-12-07T12:36:43+0100
updated: 2026-12-26T06:26:12+0100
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
- [x] the fix lands with a regression test
- [x] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:43+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:26:12+0100 — COMPLETE by main-agent@ai-maestro-janitor. Quoted heredoc bodies are stripped before the write-path guard splits the command, unless a shell or interpreter consumes them. The mod port on W (hooks/guards/wikimem-path.ts) carries the same heredoc handling. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Fix with regression test: de1ff914f, test_quoted_heredoc_body_arrow_text_is_not_a_redirect
Issue closed after release: #418 CLOSED 2026-12-23
Second agent, by reading only, no tests run by it: Read _strip_quoted_heredoc_bodies and its call in _shell_writes_memory_page. de1ff914f is in v3.13.4, the test is in the tag, and issue #418 is CLOSED. W hooks/guards/wikimem-path.ts has the same opener regex, quote check and consumer check.
