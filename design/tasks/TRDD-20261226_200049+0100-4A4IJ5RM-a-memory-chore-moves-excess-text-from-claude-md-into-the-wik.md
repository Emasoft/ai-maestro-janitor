---
trdd-id: 4A4IJ5RM
title: A memory chore moves excess text from CLAUDE.md into the wiki
column: todo
status: tasked
created: 2026-12-26T20:00:49+0100
updated: 2026-12-26T20:07:46+0100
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
approval-datetime: 2026-12-26T20:00:49+0100
relevant-rules: [7.3, 8.3, 10.3]
---

# A memory chore moves excess text from CLAUDE.md into the wiki

What is left of TRDD-LFSWY0C6, which had grown to 860 lines, most of them overtaken. Rule: PRRD G8.3 (text added to CLAUDE.md outside its four elements moves into the wiki page that owns the subject, automatically).

## What exists

- claudemd_slim.py plan lists the blocks that do not belong there; claudemd_slim.py apply removes them. Apply refuses unless the wiki already holds every fact of a block, a block is really excess, and both generated fences stay byte for byte the same.
- The detector project-map-drift tells an agent when the file breaks its limits. That is only a notice.

## What is missing

1. A memory chore of the janitor's own background agent that writes the text into the owning page (search first; a new page only when none fits) and then runs apply.
2. What starts it: claudemd_slim check reports excess text. The pause between two runs, the kill switches and the off switch for editing project memory hold as for every memory chore.
3. A decision about the limit: today text counts as excess only when all of it exceeds 8192 bytes, while the rule allows none.

## Facts that overtake the old card

- The queue and its write after a compaction are gone (janitor#374, TRDD-5AFVXQKS): there is no such moment any more.
- An edit of CLAUDE.md in the middle of a session does not break the prompt cache. Measured 2026-08-26 on 307 edits: the largest cache write after one was 65,923 tokens, against 598,351 after other turns.
- CLAUDE.md belongs to the user too: read it again right before writing, and give up when it changed.
- Project memory may be written by the chores unless the user switched edit_project_scope off. That stays so; where it is off, only the notice remains.

## Acceptance

- [ ] a file over its limit that also holds all permitted elements: only the excess text moves, and each moved fact is found by a search for its symptom
- [ ] with no fitting page a new one is made at the right level, never a page of another subject used
- [ ] a write that cannot prove that every fact survived changes nothing and is reported
- [ ] with edit_project_scope off, nothing is written
- [ ] seen working once on a copy of a real project
- [ ] the wiki index in CLAUDE.md is refreshed in the same run, and claudemd_slim check exits 0 afterwards

## Approval log

- 2026-12-26T20:00:49+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T20:03:24+0100 — column → todo by main-agent@ai-maestro-janitor. ready to build; every fact it needs is on the card
- 2026-12-26T20:06:34+0100 — column → design by main-agent@ai-maestro-janitor. waits for the owner's answer on edit_project_scope against G8.3
- 2026-12-26T20:07:46+0100 — column → todo by main-agent@ai-maestro-janitor. the setting is on by default, so nothing waits for the owner

## CORRECTION 2026-12-26 20:06

- Checked in the code (memory_settings.py): edit_project_scope is on by default today, and a user can switch it off. The old card said the opposite. So there is no conflict with PRRD G8.3 and no question for the owner; only where the user switched it off does the notice remain.
- The limit is settled by golden rule G7.3: no excess at all, not 8192 bytes.
- The cache cost is disputed, not settled. For: the measurement of 2026-08-26 above, which did not check whether an edited file is read again in the same session. Against: the owner in G7.3 (an edit invalidates the cache) and TRDD-IJ94O8YD (150,824 tokens written). Until it is settled, batch the writes and make them rare.
- The removal of the queue is on feat/issues-next-b only, not merged yet.
