---
trdd-id: 9OFH7DLQ
title: fleet_inject field_holds_our_command cannot match a wrapped command
column: complete
status: archived
created: 2026-10-18T11:03:45+0200
updated: 2026-12-26T06:13:14+0100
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
approval-datetime: 2026-10-18T11:03:45+0200
---

# fleet_inject field_holds_our_command cannot match a wrapped command

Found by the measure pass for TRDD-85NZX5RJ (2026-10-18), by reading the code, not by running it on a wrapped capture. scripts/lib/fleet_inject.py:474 field_holds_our_command does its own .strip() and a vocabulary membership test on extract_prompt_field's result, not prompt_field_shows_only, so a command that wraps past one row of the input box reads back with the two-space continuation indent at each wrap and never matches. Not yet shown to bite: fleet commands may all fit one row. TO DO FIRST: list the fleet vocabulary and the longest command; if any can wrap at a realistic pane width, reuse terminal_trigger._norm_wrap_spaces (8dae3e5e) with a real-capture test.

## Approval log

- 2026-10-18T11:03:45+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:13:14+0100 — COMPLETE by main-agent@ai-maestro-janitor. The card's first step answers its question: no command in the fleet vocabulary can wrap at a realistic pane width. The longest is 23 characters, so the existing match already works and no change is needed. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: fleet_inject.py:86-114 and 505-507 give the vocabulary the closing lists. The longest entry is '/reload-plugins --force' at 23 characters, so it cannot wrap at a realistic pane width. field_holds_our_command (510-540) does the exact match, tests/test_fleet_inject.py:561 covers the vocabulary, and the file is identical between v3.13.4 and the release branch.

## Acceptance

- [x] List the fleet vocabulary and the longest command: /janitor-arm, /reload-plugins --force, /janitor-resume, resume, /janitor-disarm, /janitor-pause, /clear, /compact, /reload-skills; the longest is '/reload-plugins --force' at 23 characters (fleet_inject.py:86-114, 505-507).
- [x] Reuse the wrap normalisation only if a command can wrap at a realistic width: a 23-character command needs a pane narrower than about 30 columns to wrap, so the condition is not met; field_holds_our_command (fleet_inject.py:510-540) matches these on one row.
