---
trdd-id: 2L6723F2
title: Daemon version-update retries every few minutes with no backoff when the update does not advance
column: todo
status: tasked
created: 2026-12-20T11:29:41+0100
updated: 2026-12-20T11:29:41+0100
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
