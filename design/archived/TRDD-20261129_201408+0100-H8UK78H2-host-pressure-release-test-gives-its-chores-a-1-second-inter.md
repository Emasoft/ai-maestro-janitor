---
trdd-id: H8UK78H2
title: host-pressure release test gives its chores a 1-second interval, so a loaded run re-runs a released chore
column: complete
status: archived
created: 2026-11-29T20:14:08+0100
updated: 2026-12-26T06:07:41+0100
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
approval-datetime: 2026-11-29T20:14:08+0100
implementation-commits: [a096bbc58]
---

# host-pressure release test gives its chores a 1-second interval, so a loaded run re-runs a released chore

The 3.11.1 release gate failed on tests/test_host_pressure_gate.py::test_the_deferred_chores_come_back_ONE_PER_CALM_PASS with ['chore-a', 'chore-b', 'chore-a'] on the second calm pass. The test builds its chores with daemon.Task(name, 1, ...), and the 1 is interval_s (seconds). A chore released on the first calm pass stamps last-run; when the next pass comes more than one second later, as in the loaded parallel suite of the release gate, it is due again and runs a second time. Measured: the file passes 6 of 6 runs on an idle host. The mechanism is proven by a discriminating test (scratch, not committed); that the release run hit a gap of more than 1 s between passes is inferred, the only explanation consistent with the result: with interval 1, setting the chore-a last-run to 2 s ago between the calm passes reproduces exactly [chore-a, chore-b, chore-a]; with interval 3600 the same step gives [chore-a, chore-b]. Ten other tests in this file use interval_s=1; any that runs two or more passes and asserts exact run counts carries the same race and is worth a look under load. Fix: give the chores an interval of 3600 s with last-run 7200 s in the past, so they are due at the start and a released chore stays not-due for the rest of the test, whatever the pass timing. Test-only; the gate behaviour is unchanged. The local 3.11.1 bump commit was never pushed (atomic push refused); its two local tags were deleted and the commit is dropped, so the fix is planned to ship in 3.11.1.

## Approval log

- 2026-11-29T20:14:08+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:07:41+0100 — COMPLETE by main-agent@ai-maestro-janitor. The release test now uses a 3600 s interval with last-run 7200 s in the past, and the commit is in v3.13.4. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: a096bbc58 is in v3.13.4 and the test uses 3600 s with last-run 7200 s in the past. The card also flagged the other interval-1 tests as worth a look. I read their pass sequences: no released chore can re-run under a second non-gated pass and change an asserted count, because later passes are busy (gated), or re-stamp the chore on purpose, or there is only one calm pass.

## Acceptance

- [x] A released chore cannot become due again on a slow pass: daemon.Task(name, 3600, ...) with last-run = now - 7200
- [x] Test-only change shipped: a096bbc58 touches only the test file and v3.13.4 contains it
