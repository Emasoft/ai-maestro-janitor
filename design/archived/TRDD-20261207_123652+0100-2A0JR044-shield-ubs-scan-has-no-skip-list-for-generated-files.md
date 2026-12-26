---
trdd-id: 2A0JR044
title: shield ubs scan has no skip list for generated files
column: superseded
status: archived
created: 2026-12-07T12:36:52+0100
updated: 2026-12-26T05:50:08+0100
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
approval-datetime: 2026-12-07T12:36:52+0100
superseded-by: [U6A408A2]
---

# shield ubs scan has no skip list for generated files

GitHub issue Emasoft/ai-maestro-janitor#409. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/shield_hook.py near :518 files filter in _ubs_scan: add a generated-file skip list read from the index, print what was skipped, and keep the secret scan on every file.

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:52+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T05:50:08+0100 — SUPERSEDED by main-agent@ai-maestro-janitor. U6A408A2 is the later open card with the decided design for the same UBS-only exclusion: a per-project glob list, skipped files printed, secret scan on every file. Building it must also close #409. Verdict of the board review of 2026-12-26, confirmed by a second agent against v3.13.4..
