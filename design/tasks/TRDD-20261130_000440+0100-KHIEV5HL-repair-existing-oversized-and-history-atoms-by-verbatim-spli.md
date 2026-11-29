---
trdd-id: KHIEV5HL
title: Repair existing oversized and history atoms by verbatim split and flagging
column: todo
status: tasked
created: 2026-11-30T00:04:40+0100
updated: 2026-11-30T00:04:40+0100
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
approval-datetime: 2026-11-30T00:04:40+0100
parent-trdd: 11KU12W5
npt: [Y7Q6KESF]
---

# Repair existing oversized and history atoms by verbatim split and flagging

Derived from TRDD-11KU12W5 (owner rules PRRD G37.1, G38.2).

The split chore drains its queue first (today pages over 36000 bytes always go first and split_per_day is 1). Split verbatim only. History-shaped atoms and atoms without a reason line are flagged for a main agent who decides (PRRD G35.1). A removal in LOCAL or USER moves the text to an archive under the janitor DATA dir, discarding nothing. Excluded: superseded atoms, methodology lessons, worktree copies. Other projects are repaired only through their own janitor. Log, archive and session-diary pages are listed. Measure the cost per split and set a hard cap per run first. Correct the stale roster line about reports-gitignore in the roster page. Prerequisite: TRDD-Y7Q6KESF (split-mem-atom cannot divide a one-line atom).

## Approval log

- 2026-11-30T00:04:40+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
