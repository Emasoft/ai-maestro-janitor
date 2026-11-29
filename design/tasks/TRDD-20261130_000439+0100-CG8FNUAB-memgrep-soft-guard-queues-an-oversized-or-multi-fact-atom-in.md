---
trdd-id: CG8FNUAB
title: memgrep soft guard queues an oversized or multi-fact atom instead of refusing it
column: todo
status: tasked
created: 2026-11-30T00:04:39+0100
updated: 2026-11-30T00:04:39+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-30T00:04:39+0100
parent-trdd: 11KU12W5
npt: [HFWDDWB5]
---

# memgrep soft guard queues an oversized or multi-fact atom instead of refusing it

Derived from TRDD-11KU12W5 (owner rules PRRD G37.1, G38.2).

Checks only atom bodies new or changed in this write (diff against the page's previous atoms). Split, migrate and relocate are exempt. The atom is written and a queue line goes to a file in .janitor/state (the DATA dir for USER scope), never a status value (memgrep reads unknown status values as valid). It never refuses (TRDD-VOWAUVE5). Lint escalates an atom queued longer than N days. Prerequisite: the spike card TRDD-HFWDDWB5 defines multi-fact.

## Approval log

- 2026-11-30T00:04:39+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
