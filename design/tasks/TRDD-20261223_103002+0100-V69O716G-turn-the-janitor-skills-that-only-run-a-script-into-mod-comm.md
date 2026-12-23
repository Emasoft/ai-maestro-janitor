---
trdd-id: V69O716G
title: Turn the janitor skills that only run a script into mod commands and tools
column: todo
status: tasked
created: 2026-12-23T10:30:02+0100
updated: 2026-12-23T10:32:34+0100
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
approval-datetime: 2026-12-23T10:30:02+0100
parent-trdd: WUIN2IGF
derived: true
---

# Turn the janitor skills that only run a script into mod commands and tools

Goal: a janitor command does its work in the mod. Owner, earlier order (verbatim): "why all your skills to send harness commands ... convert them all!"

## Scope

64 skills, 50 of them call a script under `scripts/` (count 2026-12-23). First step is a table: each skill with what it runs, and one decision with its reason.
- On, off and status switches, arm, disarm, pause, reload, resume, findings, tickets, status and token reports: mod commands (and a tool where Claude must call them).
- Skills that are instructions for judgement (memory writing, audits, repairs): stay skills.
- Work that scans files or the machine for long: the daemon does it on request, the command shows the result.

## Acceptance

- [ ] The table is in this card and covers all 64 skills
- [ ] Each skill marked for conversion is a mod command or tool with a test, and its script is gone when nothing else uses it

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

- 2026-12-23T10:30:02+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
