---
trdd-id: 2LQSWNHW
title: memgrep cannot move an uncited page-level footnote lesson
column: design
status: tasked
created: 2026-11-29T06:12:30+0100
updated: 2026-12-04T06:54:08+0100
current-owner: main-agent@ai-maestro-janitor
created-by: user
task-type: bugfix
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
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

## Decision 2026-12-04

2026-12-04 about 06:54 DECISION by the main agent under mandate TRDD-S6GX1DHN, open to owner veto: option (c) in a narrowed form. No new memgrep verb; options (a) and (b) are not taken. EVIDENCE, read by the main agent: all 11 candidate lessons of the 2026-11-27 pass, whole. Nine are about the subject of their own page and should stay where they are: janitor-has-no-off-switch-but-disarm 2 and 3, janitor-architecture-detectors-and-resilience 5 and 13, janitor-detector-and-hook-roster-list 2 and 3, janitor-publish-pipeline-gate-sequence 10, oauth-rotator-keychain-latch-false-positive-under-load 1, three-pillars-rules-ownership 3 (roster 3 and oauth 1 also state a general principle, but are written about their own page's incident). Two are transferable test-design rules: janitor-compaction-floor-gate-triggers 4 (build a fixture from the full side-effect set, prove the test fails before the fix) and janitor-fleet-control-plane 3 (add a coincident-paths test when a path moves). The refusal ledger for relocate PROJECT holds 8 rows from that pass; the agent's own reasons already say that most lessons stay, and every row ends by asking for a human. WHY (c): lesson-uncited is an INFO finding that means page-level, not off-topic; the relocate skill offers only MOVE, LINK or refuse, so a lesson that belongs on its page can only be refused, again and again. For the two general lessons the existing verbs are enough: write the general form on the owning methodology page (USER scope debugging-methodology pages; a PROJECT to USER link goes upward and is allowed) with new-mem-atom or update-mem-atom --lesson, link with reference-mem-topic, and leave the case lesson in place. The 2026-11-27 pass refused that only because it held itself to PROJECT scope. PREMISE CORRECTION: the card says migrate-mem-atom moves atoms only. Tested on scratch copies with installed memgrep 0.3.0 (e92f82c): given the lesson id ATOM-NOSW-9RMV it did not reject the id; it built a write that dropped two lesson ids of the destination page (ATOM-QK7M-0001, ATOM-QK7M-0003) and the id-set gate refused it, nothing written. So the verb neither rejects a lesson id cleanly nor moves the lesson: a separate memgrep defect, one test, not yet carded. WORK that follows (a later proposal turn and a worker, not done here): 1. skills/janitor-memory-relocate gets a KEEP verdict for a lesson about its own page, and no refusal reason asks for a human; 2. the relocate candidate step does not offer a page again after KEEP until its bytes change; 3. the skill allows the upward write for a general lesson whose owning page is in a wider scope; 4. migrate-mem-atom rejects a lesson id with a clear message. ACCEPTANCE (replaces the evaluator wording above, which assumed lessons 2 and 3 must move): a relocate pass over PROJECT ends with no refusal that asks for a human; the nine on-topic lessons get KEEP and are not offered again until their page changes; the two general lessons end with their general form on the owning page and a link from the case page; no lesson text is lost. REACH: the running janitor is installed 3.11.1 and publish is blocked, so a fix here does not change the weekly re-offer on this machine until a publish. NOT VERIFIED: the refusal expiry (the skill says 7 days and bytes-change; the ledger list still shows a 59-day-old row; expiry code not read), so the card's sentence that current behaviour is bounded is unproven; the second question above (empty relocate candidate list for PROJECT) is settled by rerunning the candidate step after 2026-12-04 08:15, when a 7-day expiry of the 2026-11-27 rows would lapse: rows back means the ledger was the cause.
