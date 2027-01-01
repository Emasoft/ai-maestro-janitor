---
trdd-id: GP0DBNDX
title: Report a memory entry that has no text because a heading follows its marker
column: todo
status: tasked
created: 2026-12-27T11:15:06+0100
updated: 2026-12-27T16:12:38+0100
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
approval-datetime: 2026-12-27T11:15:06+0100
---

# Report a memory entry that has no text because a heading follows its marker

A heading ends a memory entry (scripts/memgrep/src/memory.rs, parse_atoms comment). An entry whose marker is followed at once by a heading is therefore empty: recall by its id returns the description and keywords and no text, and nothing reports it. On 2026-12-27 there were 19 of these in 978 entries of the project, user and local memory. All were repaired by turning the heading into bold text (TRDD-755JDVHG).

Work: a lint rule that names an entry with no text and what follows it (a heading, another marker, or the end of the page), as a warning; the same check in the write gate, so a write that would leave an entry empty is refused; and split-mem-topic must not move a marker without the text under it, which TRDD-755JDVHG reports from an agent and nobody has reproduced.

## Acceptance
- [ ] The rule reports each of the three cases on a scratch page and is silent on an entry with text.
- [ ] A write that would leave an entry empty is refused, with the reason.
- [ ] split-mem-topic on such a page is tried on a scratch page and its behaviour is written here; it is fixed if it loses the text.
- [ ] Every new test fails when its check is taken out.

## Approval log

- 2026-12-27T11:15:06+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Notes

2026-12-27, main-agent@ai-maestro-janitor: left over from the repair of today. (1) Text further down can still be cut off: a second heading stands inside ATOM-HTZM-49B5 (janitor-architecture-control-flow), ATOM-R1TO-X6MJ (malicious-github-repos-registry, user memory) and after ATOM-OGIM-TU2J (manager-is-a-guide-not-a-gate, user memory); look whether that text belongs to the entry. (2) ATOM-PHXC-VE71 and ATOM-XRW5-KCG6 sit below a footer heading of janitor-beat-tasks-and-limitations (WMATOM-009, before the repair reported as WMLINK-003); move them above it. (3) Split ATOM-UWO2-0TIH first: it is 14382 characters now.
2026-12-27, main-agent@ai-maestro-janitor: when the two entries of item (2) are above the footer heading, write the link janitor-beat-tasks-and-limitations to janitor-architecture-control-flow as well; it is the last one-sided link of the PROJECT memory, handed over from TRDD-M1TUVX22.
2026-12-27, main-agent@ai-maestro-janitor: item (2) is done. The footer of janitor-beat-tasks-and-limitations now stands below ATOM-PHXC-VE71 and ATOM-XRW5-KCG6 (no line lost, checked line by line), and the page links back to janitor-architecture-control-flow. The PROJECT memory has no link finding left (28 this morning). Items (1) and (3) are open; ATOM-PHXC-VE71 is 5101 characters and also needs a split.
2026-12-27, main-agent@ai-maestro-janitor: taken over from the closed TRDD-Y7Q6KESF. (a) update-mem-atom refuses an entry whose body is empty, so no single verb can repair one; replace-mem-topic can. (b) On bandit-sweep-and-exe-helper, ATOM-YYOJ-3LA3 still has keywords for facts that moved to ATOM-GK67-6BP3. (c) On the same page ATOM-3VL6-B376, ATOM-GK67-6BP3 and the description of ATOM-7WAK-SH7M still name or hint at the deleted pre-compact-handoff.py.
