---
trdd-id: 6B7SA9VO
title: Stop hook runs the oauth beacon restamp inline, so its keychain read and roles call can exceed the 10 s hook budget
column: backburner
status: tasked
created: 2026-11-27T01:01:23+0100
updated: 2026-11-27T01:01:23+0100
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
approval-datetime: 2026-11-27T01:01:23+0100
---

# Stop hook runs the oauth beacon restamp inline, so its keychain read and roles call can exceed the 10 s hook budget

Found while working ticket T-E8DZWVDN (HOOK-002, on-stop-token-meter.py at 80 percent or more of its 10 s budget). The ticket condition is gone: no HOOK-002 since 2026-11-20 06:00 +0100 (.janitor/state/hook-timeout-scan-seen.txt), detector outcome ok at 2026-11-27 01:00. The Nov 20 events coincided with host load 68-88 (.janitor/logs/host-load.log). Latent defect: scripts/hooks/on-stop-token-meter.py main() calls rotator.refresh_beacon_if_stale_throttled() inline. That path can run _read_primary_macos_keychain (security find-generic-password -w, timeout=10, scripts/oauth_rotator/rotator.py ~line 830), then write_live_identity_beacon (its docstring says callers run it detached because of a roles network call of about 1 s), then mirror_live_to_livebak (timeout=5). A single keychain timeout alone equals the whole 10 s hook budget. Decision needed: detach the beacon restamp from the Stop hook, or lower the Stop-path timeouts below the budget. Not decided here.

## Approval log

- 2026-11-27T01:01:23+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
