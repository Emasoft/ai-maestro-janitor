---
trdd-id: 2LQSWNHW
title: memgrep cannot move an uncited page-level footnote lesson
column: design
status: tasked
created: 2026-11-29T06:12:30+0100
updated: 2026-12-04T04:55:35+0100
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

## Evaluation 2026-12-04

2026-12-04 evaluation of ticket T-69GF2ZXV by a background evaluator session (ticket closed superseded; facts by its report, not re-checked by the main agent): the tombstone half is fixed by 3c83badd4; the move-verb half is still real: memgrep --help lists no verb that moves a bare page-level footnote, and the PROJECT page janitor-has-no-off-switch-but-disarm carries footnotes 2 and 3 that no body line cites. Acceptance proposed: relocate finishes that page (lessons 2 and 3) without a refusal, through a gated way with a loss check. Second question to settle on this card: memory_candidates_cli with intervention relocate and scope PROJECT printed nothing with exit 0 while those footnotes are uncited; candidate causes, none measured: the refusals retiring the 8 pages until their bytes change (stated in the paragraph above), or a silent fail-closed when the lint call fails. Not checked: whether the relocate skill has a link-and-leave fallback. TRDD-1XEWWS7Z, minted 2026-12-04 for the same finding without a duplicate search, is superseded by this card.
2026-12-04 04:55: the paragraph at the top says the owner decides between options a to c. That sentence was written by a repair agent, not by the owner. Under mandate TRDD-S6GX1DHN the main agent decides it when this card is pulled, open to owner veto (main agent reading; the mandate card was not re-read for this line).
