---
trdd-id: JA7BSWQK
title: Watch for process storms and tell the culprit
column: dev
status: tasked
created: 2026-12-24T14:14:09+0100
updated: 2026-12-24T14:14:09+0100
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
approval-datetime: 2026-12-24T14:14:09+0100
---

# Watch for process storms and tell the culprit

OWNER 2026-12-24 (verbatim): "500 git logprocesses per run??? you must stop this immediately and fix! use any means necessary! use sendmessage to coordinate with other claude code instances! especially Herdr-supervisor (i suspect the herdr mods are doing similar things too). the janitor must always detect such anomalies and notify the culprit! and if possible, open an issue about them on the culprit project repo (if is a Emasoft owned project), of fix it directly if the culprit is the janitor itself or a system configuration issue!"

Measured 2026-12-24 with reports_dev/main-agent/spawn_probe.py (polls the pid list every 3 ms, macOS, no root): 6,923 process starts in 40 s. Largest sources: the status line of the Herdr mod over9k (2,060, fixed the same day by its owner session: 105 to 125 after), the snapshot of jev-auto-allow before each Bash command (542, Emasoft/jev-auto-allow#109), the transcript reader of rest-in-pid 1.0.5 (316, not an Emasoft repository). `ps` in a loop saw only a fifth of the starts, so the watch must poll the pid list through libproc (macOS) or /proc (Linux).

WHAT TO BUILD: a daemon chore `spawn-watch`.
1. Sample 20 s every 15 minutes, on its own thread and exempt from the pressure gate, because a storm is what causes the pressure. Its own cost stays under 20 percent of one core while it samples.
2. Attribute every start to its culprit: the outermost ancestor below a claude process, the daemon, Herdr or launchd. A culprit is a plugin or mod (script path under the plugin cache or the Herdr mods folder, or an inline shell text found in an installed plugin), a system script (any other script path), or a session's own command (a test run, a build), named by the project folder.
3. A storm is 8 starts per second or more from one plugin, mod or script, seen in two samples in a row. A session's own command counts as a storm only from 40 per second and in three samples in a row, because a test suite is not an anomaly.
4. Tell the culprit: the janitor itself gives a HIGH finding in the janitor project; a plugin whose source repository belongs to the authenticated GitHub user gets one issue through lib/cross_project_issue.py (which already refuses other owners, repeats and mentions); a session's own command gives a finding in that project's ledger, so its next heartbeat shows it; everything else (foreign plugin, system script) gives one finding and one push to the owner.
5. One notice per culprit and version in 7 days; a storm that ended and comes back after a day counts as new.
6. The text says: who, starts per second, share of all starts, the command shape with paths shortened and no argument values (arguments can hold secrets), and the sample times.
7. Never kills anything.

## Approval log

- 2026-12-24T14:14:09+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
