---
trdd-id: 712RJSZ7
title: One process name that is not valid UTF-8 blinds or crashes the janitor
column: testing
status: tasked
created: 2026-12-23T02:58:46+0100
updated: 2026-12-23T02:58:46+0100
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
approval-datetime: 2026-12-23T02:58:46+0100
---

# One process name that is not valid UTF-8 blinds or crashes the janitor

## Problem
Found 2026-12-23 when release 3.13.3 (run 18, try 1) stopped: ps printed a byte that is not UTF-8 and git_utils._gather_ps_snapshot raised UnicodeDecodeError. It is a ValueError, so the except for OSError and SubprocessError does not catch it. A ps command line cut inside a multi-byte character would do this; that cause is inferred, and three listings taken minutes later held no such byte. The same strict decoding was in 18 calls. In fleet_scan the error became an empty text, so the scan saw no session at all; in runaway_guard, memory_guard, the login rotator and state.run_subprocess it went up as an exception.
This may also be the real cause of the fleet-status test that missed its session six times (10b4e8fee blames a slow ps; that was inferred). Not established.

## Done
Every ps and lsof call decodes with errors=replace; temp_sweep uses surrogateescape, because its paths are compared with paths from the file system and a changed one would make a held file look free. tests/test_undecodable_process_output.py fails on the old code and has a search that fails when a new strict call appears.

## Left
scripts/publish.py has two such calls (lines 1120 and 1890). It cannot be edited while the ubs scanner cannot finish on it.

## Approval log

- 2026-12-23T02:58:46+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
