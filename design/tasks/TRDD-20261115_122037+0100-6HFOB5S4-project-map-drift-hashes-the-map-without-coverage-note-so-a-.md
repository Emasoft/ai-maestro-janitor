---
trdd-id: 6HFOB5S4
title: project-map-drift hashes the map without coverage_note so a repo with a coverage note may nudge stale forever
column: backburner
status: tasked
created: 2026-11-15T12:20:37+0100
updated: 2026-12-27T15:14:31+0100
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
approval-datetime: 2026-11-15T12:20:37+0100
parent-trdd: FADYLSQB
pre-block-column: testing
unblock-when: [date:>=2027-01-26]
review-after: 2027-01-26
---

# project-map-drift hashes the map without coverage_note so a repo with a coverage note may nudge stale forever

## Problem

scripts/detectors/project-map-drift.py:182 calls structure_hash(maps). scripts/repomap_generate.py:563 and :629 call structure_hash(maps, coverage_note=...). Inferred effect (not yet reproduced): when the coverage note is non-empty the detector's hash never equals the writer's hash, so the STALE nudge fires perpetually.

## Plan

Reproduce FIRST on the current code with a failing test. TRDD-FADYLSQB increment 3 then moves writer and detector onto one shared hash helper. Close this card as fixed by increment 3, keeping the reproducing test. No separate fix lands.

## Approval log

- 2026-11-15T12:20:37+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-15T12:58:35+0100 — FIXED by TRDD-FADYLSQB increment 3 (4511cb20): the detector now hashes through current_map_sha with the header methods flag and the generator coverage note; a test reproduced the mismatch on the old detector (legacy-fence form) before the rewrite; the kept test runs on PROJECT_MAP.md and its sensitivity was shown by a mutation check (dropping coverage_note makes it fail). Field check after the release that ships 2b and 3.
- 2026-12-26T07:38:22+0100 — column → blocked by main-agent@ai-maestro-janitor. waits for a live event, see Parked 2026-12-26; re-check 2027-01-26
- 2026-12-27T15:14:31+0100 — column → backburner by main-agent@ai-maestro-janitor. waits for a date and a live event, not for a blocker; see Parked 2026-12-26, look again on 2027-01-26

## Parked 2026-12-26

No work is left here; one real event is missing: In a repo with the map opt-in flag whose PROJECT_MAP.md contains the coverage note, make a comment-only commit and let one heartbeat run: no '[project-map-drift] PROJECT_MAP.md is STALE' line should appear. Check with: grep -c 'Python-only extractor' PROJECT_MAP.md; grep -r 'project-map-drift' .janitor/logs .janitor/state/project-map-drift.seen Look again on 2027-01-26, or earlier when the event is seen.
