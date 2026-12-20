---
trdd-id: 2L6723F2
title: Daemon version-update retries every few minutes with no backoff when the update does not advance
column: todo
status: tasked
created: 2026-12-20T11:29:41+0100
updated: 2026-12-20T12:30:50+0100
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
approval-datetime: 2026-12-20T11:29:41+0100
---

# Daemon version-update retries every few minutes with no backoff when the update does not advance

Found 2026-12-20 in daemon-version-update.log: 237 or more consecutive 'auto-update reported success but the user-scope registry and the cache version did not advance' outcomes, one every 2 to 10 minutes for hours, each one refreshing the marketplace clone and running claude plugin update for two scopes. Cause of the no-advance was the stale online marketplace entry (3.11.1), but the daemon has no backoff, so any permanent no-advance condition becomes a loop that clones the marketplace and loads the host. version-update.failcount stayed 0 through all of it, so the failure counter does not count this outcome. Fix: count a no-advance outcome as a failure, back off exponentially with a cap, and file one finding after N in a row. Verify with a test that feeds N no-advance outcomes and asserts the gap between attempts grows.

## Approval log

- 2026-12-20T11:29:41+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-20 agent note (main agent, not the owner's words): correction read after the card was written (scripts/daemon.py _consume_version_update_request, scripts/lib/version_update_lib.py do_auto_update_if_needed). The daemon DOES have failcount and backoff supervision in Task, so 'no backoff' in the body is wrong as worded. What is true: (1) do_auto_update_if_needed returns (False, ...) on a no-advance outcome instead of raising, so Task sees a normal run and failcount stays 0; (2) a session version-update detector re-raises the request flag about every 5 minutes while the cache is behind, and the consume path forces a run past the 6 h cadence; its docstring accepts that cadence as the bound for a persistently failing update, but nothing caps the streak. Fix target: count a no-advance outcome as a failure, or add a streak counter with a growing gap and one finding after N. Not verified: whether the gaps come from one detector or from several sessions raising the flag.
2026-12-20 agent note (main agent, not the owner's words): fix committed on release/janitor-next, NOT released: d0df137f0 and c52064ce1 (count an attempted update that did not advance as a failure; skip the forced run while backing off), 469bc8ee8 (forced run blocked only from the 3rd consecutive failure, so one transient failure no longer delays a release update by 6 h), 97a49a059 (docstring). Read from daemon.py: from the 3rd consecutive failure the Task is quarantined, its next run pushed out by interval * 2**(fails-3) capped, and one DAEMON-002 harness ticket opens per streak. Consequence not changed: a persistent outage of 3 forced retries (about 15 min) quarantines the chore for 6 h or more; no-CLI and no-detected-scope now also count as failures. My own run: tests/test_version_update_backoff.py and tests/test_release_triggered_self_update.py, 33 passed. Full suite not run; it runs inside publish.py.
2026-12-20 agent note (main agent, not the owner's words): OPEN OWNER DECISION, not a closed item. From the 3rd consecutive failed update the version-update chore is quarantined (next run pushed out by interval * 2**(fails-3), 6 h or more) and one DAEMON-002 ticket opens, so about 15 minutes of GitHub or network outage can pause self-updates for 6 h or more. Options: (a) keep, (b) exempt version-update from quarantine growth with a fixed 10 min gap, (c) lower-cost retry that does not count network errors as failures. Also not read yet: what the DAEMON-002 ticket tells the repair agent when the cause is a missing claude CLI or an undetected install scope (both now count as failures). Evidence level: the failcount growth through Task.run is covered by tests/test_version_update_backoff.py (test_task_version_update_no_advance_increments_failcount, drives task_version_update through Task.run); the 5 min retry for the first 2 failures rests on the rule's unit tests only, no end-to-end daemon run.
