---
trdd-id: HFWDDWB5
title: Define a multi-fact atom with memgrep lint before any guard
column: complete
status: archived
created: 2026-11-30T00:04:32+0100
updated: 2026-12-27T11:36:58+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: spike
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-30T00:04:32+0100
parent-trdd: 11KU12W5
---

# Define a multi-fact atom with memgrep lint before any guard

Derived from TRDD-11KU12W5 (owner rules PRRD G37.1, G38.2).

Measure on the PROJECT store only (never send LOCAL or USER atoms to an outside model). Decide what counts as one fact for rosters, tables and code blocks, using memgrep lint as the arbiter. Output: a measured threshold or rule that card (b) can implement.

## Approval log

- 2026-11-30T00:04:32+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-27T11:36:58+0100 — COMPLETE by main-agent@ai-maestro-janitor. rule measured and written for TRDD-CG8FNUAB.

## Acceptance

- [x] One fact is defined for lists, rosters, tables, code blocks and paragraphs, with counts from the PROJECT memory only.
- [x] memgrep lint has no rule for this, so it could not be the judge; ten entries were read instead, and the result says so.
