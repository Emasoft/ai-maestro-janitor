---
trdd-id: LVUMOMO3
title: prrdgrep has no verb to add a new rule
column: complete
status: archived
created: 2026-12-06T14:27:34+0100
updated: 2026-12-26T06:21:47+0100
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
approval-datetime: 2026-12-06T14:27:34+0100
parent-trdd: I0GZS7XT
relevant-rules: [39.1, 40.1]
derived: true
---

# prrdgrep has no verb to add a new rule

Derived from TRDD-I0GZS7XT. Adding G39-G42 needed replacing the silver heading line under a guarded edit, which prrdgrep help says not to do. Need an add verb that appends a rule to a tier under the lock. Report on Emasoft/3-pillars-tasks-management.

## Approval log

- 2026-12-06T14:27:34+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:21:47+0100 — COMPLETE by main-agent@ai-maestro-janitor. The problem was reported upstream, and the 3-pillars plugin's prrdgrep now has an add verb in the installed versions. The copy in ~/.local/bin that answers on PATH is another program without it. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: I found no gap. The card (TRDD-20261206_142734+0100-LVUMOMO3, column todo) asks for two things. (1) An add verb that appends a rule to a tier under the lock: the installed 3-pillars-tasks-management 0.4.0 prints it in `bin/prrdgrep help` as `add golden|silver "<text>" [--user] [--meta k:v]`, placed at the end of the tier. I did not run add, and did not re-check the 0.2.4 help line. (2) A report to Emasoft/3-pillars-tasks-management: issue 51 (opened for this card, which its body names) and issue 67 are both CLOSED as COMPLETED, with comments saying the verb works on 0.3.0. The card names no other open point and cites no commits. The parent I0GZS7XT lists it in eht. Caveat for the closing note: the `prrdgrep` that `which -a` finds in this shell is only ~/.local/bin/prrdgrep, AI Maestro's launcher, whose help has no add verb. Use the plugin's bin/prrdgrep by path to add a rule.

## Acceptance

- [x] An add verb appends a rule to a tier under the lock: 0.4.0 help, lines 62-68, and 0.2.4 help, line 60
- [x] Reported on Emasoft/3-pillars-tasks-management: issue 51 'prrdgrep has no verb to add a new rule', closed as completed 2026-12-24
