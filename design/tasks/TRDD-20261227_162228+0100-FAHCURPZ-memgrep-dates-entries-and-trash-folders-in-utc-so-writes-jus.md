---
trdd-id: FAHCURPZ
title: memgrep dates entries and trash folders in UTC, so writes just after local midnight carry the day before
column: backburner
status: tasked
created: 2026-12-27T16:22:28+0100
updated: 2026-12-27T16:33:29+0100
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
approval-datetime: 2026-12-27T16:22:28+0100
---

# memgrep dates entries and trash folders in UTC, so writes just after local midnight carry the day before

Taken over from TRDD-8MVESX28, which saw it on 2026-11-15: an entry written at 00:40 local time got the date of the day before. Seen again on 2026-12-27: a page retired at 13:54 local time went to a folder named 20261227_125442.

`today_date` in scripts/memgrep/src/memory.rs (line 2416 on feat/issues-next) cuts the day from `now_iso_utc`, and about 16 places use it for `ocd` and `lmd`. The cards and reports of this project use local time with an offset, so one evening gives two different days for the same work.

## Fix

Take the local date. The crate has no date library; check first whether the standard library is enough through a call that is already used, before adding a dependency. The trash folder name carries the offset, as the report names do.

## Acceptance

- [ ] With the time zone set to one ahead of UTC and a clock just after local midnight, `ocd` and `lmd` show the local day
- [ ] A test covers a zone ahead of UTC and one behind it
- [ ] The trash folder name carries the offset, and a restore from an old folder name still works

## Approval log

- 2026-12-27T16:22:28+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
