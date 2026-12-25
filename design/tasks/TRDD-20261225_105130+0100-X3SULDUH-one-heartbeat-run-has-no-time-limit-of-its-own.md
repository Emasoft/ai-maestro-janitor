---
trdd-id: X3SULDUH
title: One heartbeat run has no time limit of its own
column: dev
status: tasked
created: 2026-12-25T10:51:30+0100
updated: 2026-12-25T13:32:29+0100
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
approval-datetime: 2026-12-25T10:51:30+0100
---

# One heartbeat run has no time limit of its own

## Problem
dispatch.py runs the due detectors one after another, each with its own limit of 120 s and no limit for the whole run. The run is cut from outside instead (by the caller, here after 280 s), so the last detectors and the closing lines are lost without a word.

## Measured 2026-12-25 on the installed 3.13.4 (loaded machine)
- trdd-drift used its full 120 s and was killed five times on this day. Fix f841ee45a (one git call for the whole board) is in the release that waits, not in 3.13.4; it measured 232 s down to 15 s.
- Run 10:25: no trdd-drift, still over 273 s. By the last-run stamps: env-secret-on-disk about 80 s, memory-maintenance 75 s, memory-librarian 51 s, plugin-updates 11 s. So that fix alone does not end the problem.
- The heartbeat is skipped above 70% CPU, so runs are hours apart and many detectors are due at once, which makes one run longer.

## Proposal
Give the run a budget (for example 180 s). When it is used up, start no further detector; those stay due and run first next time. The run then ends by itself, says how many were put off, and prints its closing lines. A detector gets at most the time that is left.

## Acceptance
- [ ] A run with slow made-up detectors ends within the budget and names how many were put off, with a test
- [ ] A detector that was put off runs first in the next run, with a test, so none waits for ever
- [ ] Time per detector is written to the log, so a slow one is seen without counting stamps
- [ ] Recovery and stop tokens are never put off, with a test

## Approval log

- 2026-12-25T10:51:30+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-25T13:32:29+0100 — column → dev by main-agent@ai-maestro-janitor. built together with step (a) of OM29HYP7

## STATE

2026-12-25: being built on feat/mods-migration as part of step (a) of TRDD-OM29HYP7, with a limit of 240 s, because a caller was seen cutting a run at 280 s.
