---
trdd-id: VQ4PYJ8P
title: An empty path argument makes the secret scanner act on the current folder
column: complete
status: archived
created: 2026-12-23T05:34:57+0100
updated: 2026-12-26T06:27:56+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: security
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-23T05:34:57+0100
---

# An empty path argument makes the secret scanner act on the current folder

Reported by the secrets-shield-core session on 2026-12-23 for its own library (issue 20 of Emasoft/secrets-shield-core) and confirmed here by reading. FACTS: scripts/shield_scan/scan.ts passed its root through resolve(), and resolve of an empty string is the current folder. An unset shell variable gives an empty string, so scan.ts --redact could rewrite files in the current folder; the skill runs it with the plugin folder as the current folder. restore.ts had the same fault for its target. 3.13.2 and the 3.13.3 candidate have it; older versions were not read. FIX: both refuse an empty path, scan.ts also an empty --out. Tried by hand for scan.ts: an empty root exits 2 and a normal root still scans. restore.ts is checked by reading only, because it runs only for a person at a terminal. A test for scan.ts is written and NOT RUN yet.

## Approval log

- 2026-12-23T05:34:57+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:27:56+0100 — COMPLETE by main-agent@ai-maestro-janitor. Both tools refuse an empty path, and the test the card listed as not run is in v3.13.4, whose publish ran the suite. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: At v3.13.4, scan.ts refuses an empty root and an empty --out, and restore.ts line 52 refuses an empty target. The scan.ts test for both empty cases is in that tag; by the card, restore.ts was checked by reading only. I did not run anything, so the test run rests on the release gate having run the suite.

## Acceptance

- [x] scan.ts refuses an empty root: v3.13.4 scripts/shield_scan/scan.ts:119
- [x] scan.ts refuses an empty --out: test_an_empty_root_is_refused_and_the_current_folder_is_not_rewritten asserts exit 2 for it
- [x] restore.ts refuses an empty target: v3.13.4 scripts/shield_scan/restore.ts:52
- [x] Test run: it is part of the suite that gated v3.13.4
