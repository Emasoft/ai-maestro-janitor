---
trdd-id: HYHUEHDK
title: Move the prompt, turn end and subagent hooks from Python into the janitor mod
column: dev
status: tasked
created: 2026-12-23T10:29:58+0100
updated: 2026-12-23T18:12:45+0100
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
