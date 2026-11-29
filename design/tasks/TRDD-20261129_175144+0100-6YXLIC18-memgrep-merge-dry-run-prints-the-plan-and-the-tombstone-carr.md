---
trdd-id: 6YXLIC18
title: memgrep merge dry run prints the plan and the tombstone carries node_type and tier
column: testing
status: tasked
created: 2026-11-29T17:51:44+0100
updated: 2026-11-29T20:07:20+0100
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
implementation-commits: [43e305da8]
---

# memgrep merge dry run prints the plan and the tombstone carries node_type and tier

Source: janitor#386 items 2 and 3. Defects: scripts/memgrep/src/mem_merge.rs dry runs (lines 395-403 and 617-620) print only a count line, while skills/janitor-memory-consolidate/references/merge-protocol.md (lines 58, 212, 280-293) promises the survivor text and the tombstone; the tombstone frontmatter (mem_merge.rs 351-355) has no node_type or tier. Fix: the dry run of both merge verbs prints the destination text and the tombstone text; the tombstone copies node_type and tier from the --from page; tests. Evidence: reports_dev/issue-triage/20261129_160633+0100-triage.md.

## Approval log

- 2026-11-29T17:51:44+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
