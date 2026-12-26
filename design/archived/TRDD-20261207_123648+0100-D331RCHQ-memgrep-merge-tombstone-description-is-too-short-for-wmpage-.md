---
trdd-id: D331RCHQ
title: memgrep merge tombstone description is too short for WMPAGE-004
column: complete
status: archived
created: 2026-12-07T12:36:48+0100
updated: 2026-12-26T06:13:59+0100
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
approval-datetime: 2026-12-07T12:36:48+0100
---

# memgrep merge tombstone description is too short for WMPAGE-004

GitHub issue Emasoft/ai-maestro-janitor#414. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/memgrep/src/mem_merge.rs merge_topic_compute: the tombstone description needs at least 4 phrases (WMPAGE-004); add a regression test. Nearest TRDD-6YXLIC18.

## Acceptance
- [x] the fix lands with a regression test
- [x] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:48+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:13:59+0100 — COMPLETE by main-agent@ai-maestro-janitor. The merge tombstone now gets four description phrases and keeps node_type, type and tier. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Fix with regression test: merge_topic_tombstone_lints_clean_and_keeps_tier_and_type
Issue closed after release: #414 CLOSED 2026-12-23
Second agent, by reading only, no tests run by it: merge_topic_compute writes four distinct description phrases and keeps node_type, type and tier. The regression test is in the tag and checks the phrase-count lint. 9eac2966d is in v3.13.4 and #414 is CLOSED.
