---
trdd-id: 2L6723F2
title: Daemon version-update retries every few minutes with no backoff when the update does not advance
column: todo
status: tasked
created: 2026-12-20T11:29:41+0100
updated: 2026-12-20T11:39:14+0100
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
