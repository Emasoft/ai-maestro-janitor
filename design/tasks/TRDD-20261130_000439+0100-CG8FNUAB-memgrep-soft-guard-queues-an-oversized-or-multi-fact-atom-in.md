---
trdd-id: CG8FNUAB
title: memgrep soft guard queues an oversized or multi-fact atom instead of refusing it
column: todo
status: tasked
created: 2026-11-30T00:04:39+0100
updated: 2026-12-27T11:38:06+0100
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

## Notes

2026-12-27, main-agent@ai-maestro-janitor: the definition measured for TRDD-HFWDDWB5 stands in the lines below. Before the guard is built, read 20 of the 31 entries it flags (three were read so far) and the 6 taken for rosters (none was read).
RULE: leave out the reason line, a title line in bold, code blocks and tables (each belongs to the fact beside it). An entry is multi-fact when it then has two or more top-level list items and is no roster. A roster, a list where most items start with a name in code or a link, is one fact. Paragraphs alone do not trigger the guard, because they also explain one fact; this misses entries: about five of the seven read held a second fact in a paragraph, and 85 more entries have several paragraphs. Lint should list those for reading. The size limit stays a separate signal.
COUNTS on the 344 entries of the PROJECT memory, 2026-12-27, with scripts_dev/multi_fact_atoms.py (local, read-only): 37 have two or more list items, 6 of them rosters, so 31 are flagged. With 'two or more paragraphs' as a second signal 122 would be flagged. Size: memgrep lint reports 39 entries over 1500 characters. The script is a local file outside git, and it counts sizes differently from lint, so use it for list items and paragraphs only.
EVIDENCE is thin: ten flagged entries were read by one agent. All three lists held several facts. Of the seven with paragraphs about five held a second fact, two explained one fact, one of these in four paragraphs. memgrep lint has no such rule, so it could not be the judge.
