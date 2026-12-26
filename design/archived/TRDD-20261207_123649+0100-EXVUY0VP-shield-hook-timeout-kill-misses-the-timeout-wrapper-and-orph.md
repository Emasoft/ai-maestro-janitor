---
trdd-id: EXVUY0VP
title: shield hook timeout kill misses the timeout wrapper and orphans ubs-js
column: complete
status: archived
created: 2026-12-07T12:36:49+0100
updated: 2026-12-26T06:17:06+0100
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
approval-datetime: 2026-12-07T12:36:49+0100
---

# shield hook timeout kill misses the timeout wrapper and orphans ubs-js

GitHub issue Emasoft/ai-maestro-janitor#412. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/shield_hook.py near :535 os.killpg(proc.pid) misses the group of the timeout wrapper; kill every descendant. The 900 s limit already landed in 00104f52a.

## Acceptance
- [x] the fix lands with a regression test
- [x] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:49+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:17:06+0100 — COMPLETE by main-agent@ai-maestro-janitor. On a UBS timeout the hook now kills the process group and every descendant, including those in their own group. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Fix with regression test: test_the_timeout_kill_reaches_a_child_in_its_own_process_group
Issue closed after release: #412 CLOSED 2026-12-23
Second agent, by reading only, no tests run by it: _kill_tree kills the group and every listed descendant, and _ubs_scan calls it on timeout. It is present in the v3.13.4 file, the test is in the tag, and #412 is CLOSED. Side note outside this card: a 2026-12-25 comment on #438 says killing git commit during a scan (not a timeout) left the UBS process group running. I saw no card naming that case, so it is worth adding to TRDD-SJY9HDRX or a new card.
