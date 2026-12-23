---
trdd-id: A42NUWKO
title: Move the tool-call guards and checks from Python hooks into the janitor mod
column: dev
status: tasked
created: 2026-12-23T10:29:57+0100
updated: 2026-12-23T22:52:48+0100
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
approval-datetime: 2026-12-23T10:29:57+0100
parent-trdd: WUIN2IGF
derived: true
---

# Move the tool-call guards and checks from Python hooks into the janitor mod

Goal: a tool call starts no janitor process. Measured 2026-12-23 on this Mac over 24 hours: 23,795 tool calls; release 3.13.3 starts about 157,000 processes for them, the next one about 24,000.

## Scope

- PreToolUse, now `scripts/hooks/pre-tool-dispatch.py` with seven guards: pre-bash-safety, pre-tool-wikimem-write-path, pre-tool-agent-generator-guard, pre-tool-publish-lock, pre-tool-pkg-guard, pre-tool-token-budget, pre-tool-release-age-guard.
- PostToolUse: post-edit-safety, post-edit-memory-correction, post-edit-wikimem-lint, post-mcp-response-sanitizer, scripts/gh_issues_monitor/gh_register_hook.py.
- Folder: `hooks/guards/`.

## Facts

- Probe 2026-12-23 on Claude Code 2.1.354 (`tests_dev/probe-guard-mod`): a `classic.PreToolUse` mod hook refuses a Bash command in a `claude -p` session and inside its subagent. Not tested: a `claude --bg` session. Test it before the Python guards go.
- The event holds the tool input as its own fields plus `tool` and `tool_use_id`. It has no `cwd`, `session_id` or `transcript_path`: take them from `$.session`.
- A mod has no YAML or TOML parser and no signal call. pkg-guard needs only a few top-level keys. publish-lock needs to know whether a process id is alive: run `kill -0` only when the lock file exists.
- token-budget keeps its last tier in a file; in a mod it can live in memory for the session. It reads the running turn's usage from the transcript; `turn.step` gives the same numbers directly.

## Acceptance

- [ ] Same decision, reason and added context as the Python guards on the recorded payload set, with every guard speaking at least once
- [ ] A guard refuses in an interactive, a headless and a background session, and in a subagent
- [ ] A tool call starts no janitor process, measured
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

- 2026-12-23T10:29:57+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Result 2026-12-23

The guard group is built on branch feat/mods-migration in hooks/guards/: 2,026 of 2,026 recorded calls match the Python hooks; it refuses in an interactive, a headless and a background session and in their subagents. It is not wired in. Report: reports/mods-forge-agent/20261223_173400+0100-guards-mod.md.
Decision: the upload pattern of the Python guard for curl never matches a host without http:// or https://, so a secret file piped to `curl -d @- host` passes. The mod fixes this: refuse it, with a test. This is a stricter rule than Python, on purpose.
Open, for a fresh builder: that curl rule; the few invalid bunfig.toml and pnpm-workspace.yaml texts where the mod stays silent and Python denies (fix each one where Python is right); a second full mutant run (22 of 218 survived the first); a type check of the final code.

## Notes 2026-12-23

- False positive of the Bash guards: they refuse a here-document that only writes a test file with a guarded text in it (package manager and environment rules). Two builders met it and wrote the files with Write or Edit instead. The files hold the text as test data only. The owner allowed that way for test files on 2026-12-23 (below). The guard also refuses a shell command that writes a note with such a text quoted in it; that is outside the permission. A fix in the guard would judge the text of a here-document only when it goes to an interpreter, not when it goes to a file.
- Open gap of the release-age guard: a version tag such as latest is not resolved for uv packages (the guards builder keeps the Python behaviour there). npm tags and scoped names are being added.
- Owner decision 2026-12-23, verbatim: "yes you can do it in these cases". The question was whether agents may use Edit or Write for test files that hold dangerous-looking text when a Bash guard refuses to write them. Limits as asked: test files only, and every case is reported.
- The seven gaps are closed on feat/mods-migration, report reports/mods-forge-agent/20261223_220700+0100-guards-gaps.md. Random inputs: 24,000 rows, 797 differ from Python and are not listed cases, none weaker. The real Python hooks were asked for 2,297 of the rows (the 797 and 1,500 others): none weaker by decision; the texts were not compared, and the 98 cases changed on purpose were not part of it. The main agent read the curl, environment and memory rows of one run: each names a real secret, dump or page. The red runs are accepted. One accepted weaker case: a = [install] in bunfig.toml, which Bun reads as text. The rule for unreadable YAML files comes with the wiring (TRDD-WUIN2IGF).
