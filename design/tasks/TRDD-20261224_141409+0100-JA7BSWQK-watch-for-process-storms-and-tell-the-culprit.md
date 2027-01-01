---
trdd-id: JA7BSWQK
title: Watch for process storms and tell the culprit
column: dev
status: tasked
created: 2026-12-24T14:14:09+0100
updated: 2026-12-27T14:48:47+0100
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

## Decisions after the review of the first build

2026-12-24, main agent. First build: reports/smart-worker/20261224_184128+0100-spawn-watch.md (38 tests, 39 guards seen red, not yet run in a live daemon or on Linux). Changed after it (the autocommit plugin had already committed the first build as 76330842d). These lines win over the points above:
- The search for the plugin that holds an inline command gets 15 s per beat in all, and its answers are kept until the installed plugins change. Before: 4 to 10 s per command, again in every beat.
- An inline command with no known source keeps finding and push, as in point 4. A first decision to drop the push was taken back the same day: a cut search could leave a real culprit unnamed, and the owner ordered that an anomaly is always told. A cut search is tried again, longest waiting first.
- A script inside a project (a folder with .janitor and .git) keeps the script limits of point 3, but its finding goes to that project; a push is sent only when there was no heartbeat for an hour. In ledger-to-card, the first storm of the janitor itself opens a repair ticket at the detector's next run; for the other kinds, three storms in a week open one card with their count and the latest five. Before the release: a bug scan of the new files, one live run in the daemon, and a check that the janitor's finding lands in the janitor project wherever the daemon was started.
- Point 4 said that the next heartbeat shows a project its finding. No heartbeat code did that; dispatch.py gets a phase for it.
- Done, was open: (1) Done in 483fd045c: dispatch.py showed only entries newer than the last one shown, so the second of two reports in the same second was lost; it now remembers what was shown in that second. (2) Done 2026-12-25: the unpushed commits from the first build on were rewritten without the made-up value that the secret scan blocks, and the hashes on the cards were corrected. (3) Done 2026-12-25: the scan of the whole unpushed range is clean.
- Before the rewrite the autocommit plugin must be paused or opted out in this worktree, because it commits here by itself.

## Worker result 2026-12-25

Five fixes are in (report reports/sonnet-worker/20261225_020632+0100-spawn-watch-fixes.md). By the report: test_spawn_watch 56 passed, test_ledger_to_card 27, test_dispatch_phases re-run exit 0 after a first run that exited 3 because another worker edited a watched file, linters clean, ubs 0 critical, every new guard turned its test red.
Open: two different commands can share one remembered owner, because the memory key blanks quoted strings, paths and digits, so a finding can name the wrong plugin until the plugin list changes. Three test files ran before the last dispatch.py edit. No live daemon run yet. The sampler test ran 13 times instead of at most twice.

## Open after the build of 2026-12-26

- Code on feat/issues-next-b (last change 8b1c3e108), untested. A command whose bare words change at every run gets a new identity each time, so it still goes ahead of the others and can use up the search time. Only changes in quoted text, paths and numbers are covered.

## Found on 2026-12-27, by main-agent@ai-maestro-janitor

The watch is blind when the computer is overloaded, which is when it matters. At 14:39 the process number counter of macOS moved by 2961 in 20.2 s, 147 starts per second. At 14:40 the same sampler run by hand saw 92 per second with 3034 polls and 7.3 percent of a core. The sample of the daemon at 14:40 said 28 per second with 1 percent of a core, and its two samples before that 16 and 6. Likely cause, not shown: the daemon runs at scheduler priority 20, while 470 of the programs on this machine, every session shell among them, run at 31, so it gets fewer polls and misses short processes. Its log line does not print the number of polls; add that first. The factor is not the same for every source, because short processes are missed more often than long ones. The 147 rests on process numbers being handed out in order.
Second gap: there is no limit for the sum. With about 20 sessions, nine sources between 3 and 11 per second make 92 per second together, and no notice is due for most of them.
Fix, not built yet: (1) take the true total from the process number counter: the number of one process started before the sample and of one started after it, minus the two, with the wrap at 99999 on macOS and /proc/sys/kernel/pid_max on Linux; (2) judge each source by its share of the starts seen times the true total, and print seen, true and polls in the log line; (3) treat a sample that saw less than a tenth of the true total as no sample; (4) one finding for the owner when the true total stays at 100 per second or more for three samples, with the largest five sources. The limit of 100 is a first guess: a night of true totals must be read before it is fixed. Check before building: that process numbers are handed out in order on the macOS in use, and what a second user or a container does to the counter on Linux.
The largest sources of that one sample by hand, starts per second: an unnamed `sh -c` with head and dd 10.9, jev-auto-allow 8.5 (git for-each-ref, git stash), the Herdr mod over9k 8.1 (date, its status line), own commands in ANIME2SVG 6.9 (its to-do script and the bug scanner), the janitor itself 6.5 (hook-run.sh with mktemp and cat). The janitor part belongs to TRDD-WUIN2IGF: a hook that is a mod starts no process.
