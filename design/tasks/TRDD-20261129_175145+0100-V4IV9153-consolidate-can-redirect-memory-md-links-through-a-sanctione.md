---
trdd-id: V4IV9153
title: Consolidate can redirect MEMORY.md links through a sanctioned command
column: testing
status: tasked
created: 2026-11-29T17:51:45+0100
updated: 2026-11-29T20:08:23+0100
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
approval-datetime: 2026-11-29T17:51:45+0100
implementation-commits: [43e305da8, 1760380683ae]
---

# Consolidate can redirect MEMORY.md links through a sanctioned command

Source: janitor#386 item 1. merge-protocol.md (lines 344-365) calls the MEMORY.md redirect mandatory and names scripts/lib/memory_edit_verify.py redirect_memory_md_links, which has no CLI; memgrep update-mem-topic on MEMORY.md is refused by the one-sided-link gate (pre_write.rs:464) with a message that does not say what to do, so a verb-only chore agent cannot follow its protocol. Fix: a small CLI (or a memory_txn_cli verb) that calls redirect_memory_md_links; the update-mem-topic refusal on a MEMORY.md target names it; merge-protocol.md and the consolidate SKILL.md document the call. Evidence: reports_dev/issue-triage/20261129_160633+0100-triage.md.

## Approval log

- 2026-11-29T17:51:45+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
