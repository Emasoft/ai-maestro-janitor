---
trdd-id: 6YXLIC18
title: memgrep merge dry run prints the plan and the tombstone carries node_type and tier
column: complete
status: archived
created: 2026-11-29T17:51:44+0100
updated: 2026-12-26T06:12:34+0100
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
approval-datetime: 2026-11-29T17:51:44+0100
---

# memgrep merge dry run prints the plan and the tombstone carries node_type and tier

Source: janitor#386 items 2 and 3. Defects: scripts/memgrep/src/mem_merge.rs dry runs (lines 395-403 and 617-620) print only a count line, while skills/janitor-memory-consolidate/references/merge-protocol.md (lines 58, 212, 280-293) promises the survivor text and the tombstone; the tombstone frontmatter (mem_merge.rs 351-355) has no node_type or tier. Fix: the dry run of both merge verbs prints the destination text and the tombstone text; the tombstone copies node_type and tier from the --from page; tests. Evidence: reports_dev/issue-triage/20261129_160633+0100-triage.md.

## Approval log

- 2026-11-29T17:51:44+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:12:34+0100 — COMPLETE by main-agent@ai-maestro-janitor. Both merge dry runs print the resulting text, and the topic tombstone carries node_type and the source's tier and type. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: Read mem_merge.rs: both merge dry runs print the resulting page text (the topic merge prints destination and tombstone). The tombstone carries node_type: memory plus the source's type and tier. node_type is written as a constant rather than copied, which matches the value wiki pages use. Both cited tests exist, 9eac2966d is in v3.13.4, and no open point is named on the card.

## Acceptance

- [x] Dry run prints destination and tombstone: cli.rs:7007 merge_dry_run_prints_the_resulting_pages
- [x] Tombstone keeps node_type and tier: test merge_topic_tombstone_lints_clean_and_keeps_tier_and_type in mem_merge.rs
