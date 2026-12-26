---
trdd-id: SPD2I3RV
title: memgrep help states the page description phrase minimum
column: testing
status: tasked
created: 2026-11-29T17:51:45+0100
updated: 2026-12-26T21:31:04+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: docs
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-29T17:51:45+0100
---

# memgrep help states the page description phrase minimum

Source: janitor#388. The --description doc of memgrep new-mem-topic (scripts/memgrep/src/memory.rs:3193-3196) does not state the 15-distinct-phrase floor that the refusal at memory.rs:3283-3293 enforces (MEMGREP_MIN_PAGE_PHRASES; also mem_split.rs:43,60). Fix: state the floor, the separator and the env override in the --description doc of every verb that enforces it and next to MEMGREP_MIN_KEYWORDS in the main.rs footer; rebuild memgrep and check --help. Evidence: reports_dev/issue-triage/20261129_160633+0100-triage.md.

## Approval log

- 2026-11-29T17:51:45+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-26, main-agent@ai-maestro-janitor: both --description flags state the minimum since v3.13.4. The help footer line is written on feat/issues-next-b (the release after 3.13.6); not compiled yet.
- 2026-12-26T21:31:04+0100 — column → testing by main-agent@ai-maestro-janitor. written, waits for the build
