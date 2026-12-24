---
trdd-id: HYHUEHDK
title: Move the prompt, turn end and subagent hooks from Python into the janitor mod
column: dev
status: tasked
created: 2026-12-23T10:29:58+0100
updated: 2026-12-23T22:13:52+0100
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
approval-datetime: 2026-12-23T10:29:58+0100
parent-trdd: WUIN2IGF
derived: true
---

# Move the prompt, turn end and subagent hooks from Python into the janitor mod

Goal: a prompt, a turn end and a subagent start no janitor process. Measured 2026-12-23 over 24 hours: 980 prompts with 4 processes each, 1,328 turn ends with 2 each.

## Scope

- UserPromptSubmit: on-prompt-submit (user presence), on-prompt-submit-user-mem, on-prompt-submit-autorecall, on-prompt-submit-precommit-gate.
- Stop: on-stop (turn-end commit), on-stop-token-meter. StopFailure: on-stop-failure. SubagentStart and SubagentStop: on-subagent-start, on-subagent-stop.
- Folder: `hooks/turns/`.

## Facts

- `classic.UserPromptSubmit` in a mod can add context that Claude reads (probe 2026-12-23, headless session).
- on-stop runs git through `scripts/lib/auto_commit.py`: git is needed there, Python is not. Keep the on/off switch the owner asked for.
- on-stop-failure hands over to the daemon through files. The daemon stays Python, so the file formats stay as they are.
- The user memory commands must keep the text away from Claude, as today.

## Acceptance

- [ ] Same files written and same added context as the Python hooks on a recorded payload set
- [ ] A prompt, a turn end, a failed turn and a subagent start no Python, measured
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

- 2026-12-23T10:29:58+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Result 2026-12-23

The prompt, turn end and subagent group is built on branch feat/mods-migration in hooks/turns/: 248 of 248 recorded cases match, 280 tests pass, not wired in. Report: reports/mods-forge-agent/20261223_173741+0100-turns-mod.md.
Decision: the turn-end commit goes to the daemon. The mod checks and writes a request file, the daemon commits. Until that exists the mod starts the Python worker only when there is something to commit (15 of 49 recorded cases).
Decision: set `_OAUTH_RECOVERY_GRACE_S` in scripts/daemon.py from 120 to 0 in the change that wires the mod, because the child it waits for no longer exists.
Open: a failed turn in a session that ends at once (`claude -p`) left only `rate-limited.flag`, seen once. The daemon must treat a flag without its `since` file as a new failure. Open too: a mod cannot take `pending-agents.lock`, so one update can be lost.
Wiring: the prompt handler must not run inside `contained()`, or a private text reaches Claude after a throw; use the `.catch` named in the report.
Better than today: the private memory commands no longer leave their text in the transcript, and the form with the plugin name in front is blocked too.

## Design of the daemon part 2026-12-23

1. Commit request. The mod writes, in one step, one JSON file per repository in the machine state folder of the daemon (folder commit-requests, name from a hash of the real root path): version, root, session, requested_at. A newer request replaces the older one.
2. A daemon task takes each request, runs auto_commit.run_once for that root in a child process of its own with the time limit of today, and deletes the request. run_once checks every switch, pause and git state again, so a stale request cannot commit something it should not. The task must not hold up the 60 second tasks.
3. The request file is input: accept only an absolute, existing git root whose .janitor folder exists; ignore links, other owners and unknown versions; never put a value of the file into a shell string.
4. Fallback in the mod: when no daemon is alive, when the daemon left a note that it cannot reach that root (macOS can deny a background process an external volume), or when a request is older than 10 minutes, the mod starts the worker as it does now. A commit is never lost silently.
5. _OAUTH_RECOVERY_GRACE_S becomes 0 when the Python StopFailure hook goes, because the child that the grace waits for goes with it.
6. rate-limited.flag without rate-limited-since.ts counts as a failure that starts at the time of the flag file; the daemon writes the missing file and the recovery request once.
7. New task session-upkeep, at daemon start and every 600 seconds: install_rules, install_references, remove_orphaned_rules, ensure_recommended_settings, sync_user_memory_mirror, ensure_janitor_allowed (TRDD-B5EPNXD9). Rules of a project install go to each live project root, passed as a parameter. Under the kill switch it does nothing: a deliberate stop also stops the memory mirror. Accepted.
8. The Python hooks stay and keep working until the mod is wired, so each step can ship alone.
- 2026-12-23T22:13:47+0100: points 1, 2, 3, 6, 7 and the daemon half of 4 are built on feat/mods-migration (70e86fa90), report reports/smart-worker/20261223_214000+0100-daemon-part.md. The mod must read the docstring of scripts/lib/commit_requests.py for file names and for the daemon-alive check (commit-requests.last-run.ts younger than 180 s). Open: three new options need a line in the README; a plugin that is only disabled still gets its upkeep; a --plugin-dir install gets none.
