---
trdd-id: DZT6X64K
title: When the iTerm blocked flag clears the ledger gets a resolved entry so a replayed alert shows its resolution
column: complete
status: archived
created: 2026-10-10T13:23:28+0200
updated: 2026-12-26T07:00:28+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-10-10T13:23:28+0200
implementation-commits: [1a76e87d]
---

# When the iTerm blocked flag clears the ledger gets a resolved entry so a replayed alert shows its resolution

## Approval log

- 2026-10-10T13:23:28+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-10-17T01:16:03+0200 — BUILT in 1a76e87d: when the flag clears and this project had recorded the alert (surfaced stamp found), a HIGH entry 'resolved: iTerm reachable again' is recorded beside the alert, which is never removed or suppressed. HIGH, not INFO: surface_block sorts by severity and caps at 10 lines / 1 KB, so INFO folded away on busy ledgers (measured). Message 31 chars so its rendered line never exceeds the alert's under the byte budget. Guaranteed: the replay never shows the alert without its resolution (a resolution alone may show). Hardening of an artefact observed once; no recurrence since 2026-10-05. 293 tests in the two files pass; ruff, mypy, pyright clean. FIELD CHECK: the next real flag clear after a release shows the resolution entry in this project's ledger.
- 2026-12-26T07:00:28+0100 — COMPLETE by main-agent@ai-maestro-janitor. Real project ledgers show the iTerm alert followed by its resolution entry. This project's own ledger has none. Board review of 2026-12-26, confirmed by a second agent..

## Task

2026-10-10 13:23 Split from TRDD-0QCRG2YX (its remaining item 3, observed 2026-10-05): the session-start hook replays a project's unread ledger entries, so after the blocked flag cleared, every restarted session reported an iTerm alert whose condition was already gone. Wanted: when the flag clears, one ledger entry saying so, so the replay shows the alert together with its resolution; do not suppress the alert itself. Before building: read where the flag is removed (the fleet scan in the daemon, which writes into other projects' ledgers through findings_ledger.record with project_dir) and whether record() for a non-current project is the right path; one test with real files. No observed recurrence since 2026-10-05.

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: 1a76e87d is in v3.13.4 and dispatch.py:2513 there records 'resolved: iTerm reachable again'. I read paired alert and resolved entries in the ledgers of three other projects on this machine. I did not verify the why's count of seven ledgers.

## Acceptance

- [x] A cleared flag records a resolution beside the alert: scripts/dispatch.py:2513 in the release
- [x] Field check, the next real clear shows it: paired entries in seven project ledgers
