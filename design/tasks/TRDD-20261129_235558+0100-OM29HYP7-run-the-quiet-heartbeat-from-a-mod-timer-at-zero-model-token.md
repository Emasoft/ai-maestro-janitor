---
trdd-id: OM29HYP7
title: Run the quiet heartbeat from a mod timer at zero model tokens
column: todo
status: tasked
created: 2026-11-29T23:55:58+0100
updated: 2026-12-23T16:45:05+0100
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
approval-datetime: 2026-11-29T23:55:58+0100
parent-trdd: WUIN2IGF
derived: true
---

# Run the quiet heartbeat from a mod timer at zero model tokens

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S13).

every cron fire is a billed model turn (96 a day per armed session at */15). Proposal: run scripts/dispatcher-stub.py from $.clock.every plus $.process.run and wake the model with $.prompt.submit only on an actionable bare token; ends the 7-day cron renewal. Trade-offs to settle first: fires keep the prompt cache warm (README:65); a delivered fire proves the API answers after a rate limit (README:52-55); $.prompt.submit without asUser adds a sender sentence that would break the bare-token protocol. Depends on the composed hooks module card (B1).

## Approval log

- 2026-11-29T23:55:58+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Design 2026-12-23 (replaces the proposal above)

Count: 611 heartbeat turns in 24 hours in 16 projects on this Mac, each a paid model turn that mostly answers "janitor heartbeat".
Who does what: the daemon runs `scripts/dispatch.py` for every open armed project at the cadence of that project. The mod of each session starts no program: it reads one result file on a timer.
Session card: the daemon cannot see the session. The mod writes one small file per session with the project folder, session id, process id, armed state and the plugin options (a daemon process gets no CLAUDE_PLUGIN_OPTION values), and stamps it on each tick, as hooks/liveness already does. The daemon runs the dispatcher with those values and skips a card whose stamp is old or whose process is gone.
One run per project: when several sessions are open in one project, the detectors run once. The session that worked last gets the result.
Result file: the daemon writes the token lines and the drift lines of a fire as JSON, by atomic rename, with a rising number. The mod keeps the last number it handled.
What the mod does with a result: quiet, nothing. Reload tokens, the harness-command mod already runs those commands. Resume, one prompt through the nudge mod, with its idle rules. Drift lines for the agent, one prompt when the session is idle, at most one waiting. Renew and self-disarm end with the cron.
Security: a prompt from the mod names the janitor as the sender and carries findings as data. The bare-token protocol and its rule file are no longer needed for sessions with the mod.
Prompt cache: today a fire also keeps the cache warm. That stays available as a switch that is off by default: one `$.model.fork` with a one-token answer shortly before the cache ends, only while work is open. The nudge already restarts sessions that have work.
Rate limit: today a fire that arrives proves that the API answers again. The nudge mod sees the failed turn and the plan limits itself (`$.session.usage()`), so it takes that over.
Change over: a session whose mod has written a card gets no cron at arm time and deletes an existing one. A session without the mod keeps the cron until Claude Code versions without mods are dropped.
Needs: TRDD-I6FUQ4SD (the daemon reads session files) becomes part of this card. Order: after TRDD-A42NUWKO, TRDD-HYHUEHDK and TRDD-B5EPNXD9, because the session card is written by the session group.
Start of the daemon: today only the heartbeat starts it (`ensure_daemon_running` in scripts/dispatch.py). When no session runs the dispatcher any more, the mod must do it: on session start and on its timer it reads the daemon stamp, and only when that is old it starts the daemon program once, with the same lock and back-off as today.

## Acceptance

- [ ] An idle armed session uses no model tokens for the heartbeat over one hour, measured from the transcript
- [ ] A detector finding made on purpose reaches the right session once, and a quiet fire reaches none
- [ ] Two sessions in one project: detectors run once per cadence
- [ ] The daemon stopped: the mod says so once and nothing else breaks
- [ ] No session starts a janitor process on a timer, measured
