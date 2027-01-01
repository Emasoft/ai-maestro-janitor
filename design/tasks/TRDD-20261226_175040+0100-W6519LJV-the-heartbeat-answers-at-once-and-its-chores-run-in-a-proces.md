---
trdd-id: W6519LJV
title: The heartbeat answers at once and its chores run in a process of their own
column: dev
status: tasked
created: 2026-12-26T17:50:40+0100
updated: 2026-12-26T18:07:28+0100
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
approval-datetime: 2026-12-26T17:50:40+0100
---

# The heartbeat answers at once and its chores run in a process of their own

The owner request, the findings, the design and the acceptance list are in the sections below.

## Approval log

- 2026-12-26T17:50:40+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Notes

Undelivered results of an ended session go to the next session of the project after 6 h, without the markers. The CI smoke step uses --sync. Measured 2026-12-26 at load about 90 on dispatch.py itself, in an empty project, chores not started: 0.11 to 0.27 s. Still to measure: the whole command through dispatcher-stub.py with the chores really starting.

## Owner request

Owner, 2026-12-26 (verbatim): "why i have to wait everytime 6 minutes idle while the janitor run its heartbeat dispatcher??? what kind of task it must do that is so slow??? rewrite it in rust or integrate it into a mod, but make it istantaneous! chores are asynch after all, they run as separate parallel processes.. why the wait?" (a stub call was shown running for 6m 3s)

## Cause

`scripts/dispatch.py` main() runs its phases and then about 80 detectors one after the other, in the foreground, each allowed up to 120 s. The session waits for the sum. The language is not the cause: the time goes to the detectors and to the load of the machine.

## Design

1. `dispatch.py` without arguments becomes the FRONT: it does only what is quick and must be timely, prints, and ends. In order: background-session check, fire stamp, kill switch (`[janitor-self-disarm]`), rate-limit recovery (`[janitor-resume]`, alone), the stored output of the last finished chores run, and `[janitor-quiet]` when there is none.
2. The front starts `dispatch.py --chores` detached, unless one is still running for this session. That run is today's main(). Its stdout goes to a temporary file that is renamed when the run ends, so the front never prints half a result.
3. Output and lock are kept per session, because some markers (`[janitor-reload]`, `[janitor-renew]`) are for one session.
4. A result is delivered exactly once: it is renamed before it is printed. It is never dropped for its age, because the detectors have already noted it as told.
5. The chores run has a total time limit; after it, it ends itself and says so in the log (TRDD-X3SULDUH).
6. `dispatch.py --sync` keeps the old one-process behaviour for tests, the CI smoke step and for looking by hand.
A result reaches the session one heartbeat later than today (5 minutes by default). Nothing that must be timely waits.

## Acceptance

- [ ] a fire returns in under 2 s on an idle machine, whatever the detectors do (a detector that sleeps does not delay it)
- [ ] what a chores run printed comes out at the next fire, once
- [ ] rate-limit recovery and the kill switch still act in the same fire
- [ ] a second fire while the chores still run starts no second run
- [ ] a chores run that is killed delivers nothing and does not block the next one
- [ ] measured on this machine under load, before and after
