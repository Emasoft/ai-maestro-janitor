---
trdd-id: 4G1RJWKK
title: Harvest extracts current facts with a traceable evidence quote instead of mirroring notes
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
---

# Harvest extracts current facts with a traceable evidence quote instead of mirroring notes

Derived from TRDD-11KU12W5 (owner rules PRRD G37.1, G38.2).

scripts/lib/memory_edit_verify.py:591-619 mirror_preservation_ok forbids dropping or rewording lines. Replace it with a check that each extracted atom carries the source note id and a verbatim evidence quote of at least 20 characters found in that note.

## Approval log

- 2026-11-30T00:04:39+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
