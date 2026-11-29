---
trdd-id: 2LQSWNHW
title: memgrep cannot move an uncited page-level footnote lesson
column: design
status: tasked
created: 2026-11-29T06:12:30+0100
updated: 2026-11-29T06:12:30+0100
current-owner: user
created-by: user
task-type: bugfix
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: user
mandate: true
mandated-by: none
approved: true
approval-judge: user
approval-datetime: 2026-11-29T06:12:30+0100
---

# memgrep cannot move an uncited page-level footnote lesson

Authored by the janitor repair agent for ticket T-69GF2ZXV (agent-reported-tool-fault), not by the user. Symptom: the memory relocate chore of 2026-11-27 refused 8 PROJECT pages whose 11 relocate candidates are bare page-level [^N] lessons that no atom cites (lint rule lesson-uncited). No memgrep verb moves such a lesson: migrate-mem-atom moves atoms only, and update-mem-atom --lesson adds a lesson to an atom. Evidence: reports_dev/janitor-memory-subconscious-agent/20261127_081558+0100-relocate-project.md. Current behaviour is bounded: the refusals retire the 8 pages until their bytes change, so the chore does not re-dispatch in a loop. Decision needed from the owner: (a) add a memgrep verb that moves a page-level lesson to a named target and wires it, (b) add a verb that attaches the lesson to an existing atom, or (c) declare these lessons outside relocate scope and stop the candidate channel from offering them. Options (a) and (b) change the memgrep write surface, so the owner decides first.

## Approval log

- 2026-11-29T06:12:30+0100 — MANDATE issued by user (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
