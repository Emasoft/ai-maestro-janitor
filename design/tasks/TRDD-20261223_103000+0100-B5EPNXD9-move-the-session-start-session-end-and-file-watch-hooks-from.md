---
trdd-id: B5EPNXD9
title: Move the session start, session end and file watch hooks from Python into the janitor mod
column: dev
status: tasked
created: 2026-12-23T10:30:00+0100
updated: 2026-12-23T16:45:01+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: refactor
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-23T10:30:00+0100
parent-trdd: WUIN2IGF
derived: true
---

# Move the session start, session end and file watch hooks from Python into the janitor mod

Goal: a session start, a session end, a settings change and a watched file change start no janitor process, except the check that keeps the daemon alive.

## Scope

- SessionStart: on-session-start, on-session-start-trdd-state, on-session-start-watchpaths. SessionEnd: on-session-end. ConfigChange: on-config-change. FileChanged: on-file-changed.
- Folder: `hooks/sessions/`.

## Facts

- `classic.SessionStart` can return `additionalContext` and `watchPaths`. The mod event `session.start` does not fire again after /clear or /resume; the classic event does.
- All `session.end` work of all mods together has 1.5 seconds.
- on-session-start also starts or checks the daemon. Starting that Python program stays; everything around it moves.

## Acceptance

- [ ] Same added context, watch paths and files as the Python hooks on a recorded payload set (startup, resume, clear, compact)
- [ ] The only process a session start may launch is the daemon check, git or memgrep, measured
- [ ] The Python hooks, their entries in hooks.json and their Python tests are gone

## Contract shared by the migration cards (parent TRDD-WUIN2IGF)

- One hooks module: `hooks/janitor-mods.ts`. Each group lives in its own folder (`hooks/<group>/logic.ts` pure, `hooks/<group>/register.ts` exported handlers that take `$`), and only the entry file calls `on`.
- Use the `classic.<Event>` events: they carry the same data and take the same answers as the settings hooks they replace.
- No external process where the mod API can do the job (`$.fs`, `$.http.fetch`, `$.store`, `$.state`, `$.session`). `$.process.run` only for a program that holds the data (git, gh, memgrep), and only after a cheap check says it is needed. Never start Python or uv from the mod on a path that runs for every tool call, prompt or turn.
- Same decisions as today. Before the Python file goes, record its answers for a payload set as a JSON fixture and prove that the mod gives the same decision, reason and added context for each. The fixture stays as the test.
- A handler that throws or times out is reported once in the debug log and the event goes on (today's behaviour).
- Every existing option switch keeps its name and default. Options come from `register(on, options)`.
- Data that Python code still needs (pattern lists, thresholds) has one source: a JSON file read by both sides, or a generator like `scripts/build_issue_codes.py`. No second hand-kept copy.
- When parity is proven: remove the entry from `hooks/hooks.json`, delete the Python hook and its Python tests, and sweep docs, detector rosters and manifests for the old name.
- Heavy runs one after another through `bash <worktree>/reports_dev/main-agent/calm.sh <command>`. No full test suite.

## Approval log

- 2026-12-23T10:30:00+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Result 2026-12-23

The session group is built on branch feat/mods-migration in hooks/sessions/: 59 recorded cases match, 86 tests pass, a live check in a headless session passed. It is not wired in.
Correction: on-session-start.py neither starts nor checks the daemon. Only `scripts/dispatch.py` does (`ensure_daemon_running`), that is, the heartbeat (checked in the code).
Before the Python hooks go, the daemon needs one task, at its start and about every 10 minutes: install_rules, install_references, remove_orphaned_rules, ensure_recommended_settings, sync_user_memory_mirror, ensure_janitor_allowed. rules_installer needs the project as a parameter.
Wiring: the four classic events in hooks/janitor-mods.ts, the event list in hooks/tests/janitor-mods.test.ts, tests/test_secret_shield_wiring_gate.py, scripts/run_secret_shield_tests.py, tests/test_memory_candidates_cli.py line 219.
Minimum Claude Code version for this group: 2.1.353 (`$.vcs.detect`).
Two old Python faults found on the way: sync_local_design_mirror copies the old LOCAL design folder back after the move, and probe_option_delivery looks for the options one level too high, so it never reports. Neither is carried into the mod.
Not tested: /clear and fork in a real session, two sessions that start at once in one project, Windows and Linux, managed accounts.
Accepted for now: a card file that is a symbolic link is no longer named at session start.
