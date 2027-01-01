---
trdd-id: 11KU12W5
title: Automatic memory recording must store one fact per atom
column: todo
status: tasked
created: 2026-11-29T23:37:42+0100
updated: 2026-12-27T11:37:04+0100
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
approval-datetime: 2026-11-29T23:37:42+0100
---

# Automatic memory recording must store one fact per atom

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-11-30

- Measured with memgrep lint (the arbiter): PROJECT store has 36 atoms over the 1500-char budget (WMATOM-015), 0 over 3000 (WMATOM-016), largest 2993 chars. The body figures 92 / 457 / 14390 / "6 over 5000" came from a scratch parser that absorbed un-atomized `###` prose into the atom above it; they are SUPERSEDED. ATOM-UWO2-0TIH is 1777 bytes; the large blocks are free prose no atom holds (an atomize job).
- Refuted body claims: "no script calls the write verbs" (scripts/lib/memory_content_precheck.py:1778 runs new-mem-topic); the attribution of the 36 atoms to commit 0fe2c31b2 is inferred, not proven.
- Owner rules: PRRD G37.1 (facts, not history; superseded atoms carry history with a technical lesson) and G38.2 (every atom states a current fact followed by `reason: <explanation>`; `reason: user requirements` only when the owner simply chose it; G38 was G38.1 until its attribution was clarified).
- Plan of record (supersedes the body Work section, reviewed in two rounds): (1) the turn-end memory-distill mod (branch feat/memory-mod-udqlnmwp) first: one settled fact per item, final state only, body = fact paragraph + `reason:` line, evidence from OWNER/TASK/TOOL lines, the "Origin: ... turn on <day>" body text removed, the mod never supersedes (a duplicate with a lesson goes to a supersede queue file in the state dir), no history-word filter (measured: "then"/"first" are mostly current procedure); "reason: user requirements" accepted only when the evidence quote comes from an OWNER line. (2) the rule text in every writer: skills memory-write, memory-update, record-recent, atomize, harvest, consolidate, bootstrap, conflict, retro-lesson, relocate, repair, enrich, split references, project-cld-md-optimizer, scripts/memgrep/SKILL.md, the curator agent, the memorize-nudge text, rules/markdown-memory-recall.md and rules/references/markdown-memory-recall-full.md, with the line between reason (kept) and history (not recorded), an explicit exception to "never delete knowledge" for narratives of how a state was reached, and the turn-end extractor exception to "the janitor never edits a fact".
- The mod part ships only when TRDD-UDQLNMWP merges, which waits on TRDD-5AFVXQKS (column design); this card cannot close before then.
- The design advisor was not consulted: Fable weekly window was exhausted (model-headroom exit 1, 2026-11-29).
- Existing atoms without a `reason:` line: lint reports them; a main agent decides each; the janitor never invents a reason (PRRD G35.1).
- NEXT ACTION: commit the memory-distill change on its branch after review; then the writer rule text (item 2).

## Owner report (verbatim, 2026-11-29)

> "there is an issue with the automatic memory recording. it appears that it will store atom memories of 400 lines or similar big chunks. I have to remind you that memories extracted must be broken down in single facts first, one fact per atom."

## Measured (counts only; read-only measurer scripts_dev/atom_sizes.py, no atom body read out)

- 941 atoms: PROJECT 336, LOCAL 18, USER 587.
- No 400-line atom exists in any store today: largest body is 70 lines (64 non-blank); over 100 lines: 0 in every store; over 40 non-blank lines: PROJECT 5, LOCAL 0, USER 1. The owner's "400 lines" is therefore NOT reproduced by body line count (unverified: atoms may have been split since, or the owner counts differently).
- By the memgrep atom budget (1500 chars) the damage is real: over 1500 chars PROJECT 67, LOCAL 1, USER 24 (92 total); over 3000 chars 10/0/3; over 5000 chars 6/0/1; largest 14390 chars (a 37-line roster of about 79 detectors held as one atom).
- 55 atoms carry ocd 2026-11-19, 36 of them over 1500 chars (median 1806 chars, about 4 lines each), all 36 with a trdd field: one bulk capture, commit 0fe2c31b2 (TRDD-JXEIBU7U), one dense atom per TRDD/change.
- Atoms carry no author/source/verb field (only ocd, lmd, type, trdd, status, claude_mem_ref), so an atom cannot be traced to its writer.

## Culprit writers (no code decomposes content into single facts before a write)

No script calls the write verbs; atoms are written by LLM agents following skill text:
- skills/janitor-memory-record-recent/SKILL.md steps 2-5 (about lines 100-150): works per CHANGE (git log + diff --stat), hands off to /janitor-memory-write and /janitor-memory-update, no step splits a change into facts. Driven by the memorize-nudge detector (scripts/detectors/memorize-nudge.py:411-516, message ~486-496), which only tells the agent to "capture what changed + WHY"; no one-fact instruction.
- skills/janitor-memory-atomize/SKILL.md ("How to atomize ONE page"): marks "a fact [that] may span several paragraphs, a table, a code block" and is additive/byte-identical only, so it cannot split; atom size = prose-section size.
- skills/janitor-memory-harvest/SKILL.md steps 2-4 with scripts/lib/memory_edit_verify.py:591-619 (mirror_preservation_ok): "mirror the text verbatim"; the gate rejects any rewording or decomposition. Observed output so far small (8 atoms, max 1739 chars).
- The repair side exists but is slow: janitor-memory-split chore (scripts/lib/memory_settings.py:53, split_per_day=1; candidates scripts/lib/memory_content_precheck.py:139-181 and 262-336).

## Existing memgrep guard (scripts/memgrep/src/memory.rs)

- Budget MEMGREP_ATOM_MAX_CHARS, default 1500 chars (memory.rs:5806-5811), 0 disables.
- check_new_body_budget (memory.rs:5839-5850) WARNS ONLY and writes anyway; it refused until 2026-08-22 (TRDD-VOWAUVE5) and was relaxed because refusal left facts unwritten. Called only for the new-mem-atom body (memory.rs:2974) and a lesson body (memory.rs:3647); NOT called by update-mem-atom body rewrite, replace-mem-topic, new-mem-topic --content-file, split, merge or migrate.
- Lint WMATOM-015 (INFO, over budget) and WMATOM-016 (WARN, over 2x budget) never block. No multi-fact detection exists, only a character count.
- Related cards: TRDD-VOWAUVE5 (budget gate, complete), TRDD-WN7M829Y (retroactive repair chore, complete), TRDD-Y7Q6KESF (split-mem-atom cannot divide an atom written on one line, todo).

## Work

1. Decompose before any automatic write: record-recent, atomize, harvest and the memorize-nudge text each state the rule "one fact per atom": list the facts first, then one new-mem-atom per fact, each with its own symptom-first desc and at least 10 keywords. A multi-paragraph, table or code-block "fact" in atomize becomes several atoms (relax byte-identical only through a gated split step), a verbatim harvest mirror splits into one atom per fact while keeping the preservation gate satisfiable.
2. Make memgrep write verbs refuse an over-budget or multi-fact atom body (new-mem-atom, update-mem-atom body rewrite, replace-mem-topic, new-mem-topic --content-file, merge): the refusal names the budget and tells the author to split; reconcile with the TRDD-VOWAUVE5 relaxation (refusal there caused unwritten facts) by making the automatic writers decompose first (item 1) so a refusal is rare, and by giving the refusal an exit path (a queued split request) instead of dropping the fact. Decide the multi-fact signal (several bullet/heading/paragraph groups, more than one sentence-level claim) with a measured threshold before coding.
3. Repair the 92 existing oversized atoms with the atomize/split chores (raise split_per_day or run it in a burst), starting with the 6 over 5000 chars and the 14390-char roster atom.
4. Add a writer/source field (for example `src:`) to atoms written by automatic chores so the next measurement can attribute them.

## Approval log

- 2026-11-29T23:37:42+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-30T00:04:27+0100 — column → todo by main-agent@ai-maestro-janitor.

## Owner directive (verbatim, 2026-11-29) — facts, not history

> note also that the wikimem is about facts, not about history. no matter how complex is the process that lead to the final design decision or code architecture or implementation, only the final result matters and should be recorded in the wikimem. the wikimem does not store history, but report the current facts about the project. the only thing that matters after a whole turn of development is the final state, not how such state was reached. The only historical data present in the wikimem pages must be the superseeded atoms. but those are only written when an existing fact recorded in one or more atoms is no more true and needs to be updated. The old version of the atom, the superseeded fact, is stored to track the changes that could make difficult to find the new items that replaced the old. So searching for an old and superseeded fact will still bring results, but those results will be recorded as superseeded atoms that are referenced by the new atom currently true. each superseeded atom version is appended, forming a sequence of versions, but those are references needed to find the new item if one search the old. Each superseeded atom is also accompanied by the lesson learned, a string that is not about the story of how such change happened, but only about the tevhnical reason behind the decision and the why of the new version being better than the old one (or the old one being no more valid due to changed circumstances). So when extracting memories from a turn, the mod must not extract the history, or the intermediate steps, but only the final state. Then the old one (if present) will become a superseeded atom and moved down as a reference note, along with the lesson learned explanation. If we attempted to record the history of every implementation or design choice, the wikimem will become too big very fast, and almost impossible to grep, since atoms representing historical events would surpass by 100x times the number of atoms memories representing the final state reached after all those steps.

## Owner directive (verbatim, 2026-11-29) — every atom states a current fact and its reason

> one additional clarification: atoms must contain facts about the current state of the project and not the history about how such state was reached. but this does not exclude the reasons of the changes. every atom must report a fact about the state of the project, but it should be always accompanied by the reason why. the most common reason would end be of course "reason: user requirements". but if the decision that was behind the choice of that project property/element/state/attribute/module/rule/algorithm/etc. was not just the arbitrary decision of the user but a necessary consequence of some logical or technical or aesthetical constraint, then such reason should be explained and the explanation must be included in the atom text body as "reason: <explanation>".

## Notes

2026-12-27, main-agent@ai-maestro-janitor: the sizes in STATE are out of date. 19 empty entries got their text back today (TRDD-755JDVHG), so memgrep lint now reports 39 PROJECT entries over 1500 characters and 6 over 3000, the largest 14382 (ATOM-UWO2-0TIH). The text was on the pages before, but belonged to no entry.
