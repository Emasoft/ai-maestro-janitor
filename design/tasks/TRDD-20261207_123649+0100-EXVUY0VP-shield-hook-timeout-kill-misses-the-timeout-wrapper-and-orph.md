---
trdd-id: EXVUY0VP
title: shield hook timeout kill misses the timeout wrapper and orphans ubs-js
column: todo
status: tasked
created: 2026-12-07T12:36:49+0100
updated: 2026-12-07T12:36:49+0100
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
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:49+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
