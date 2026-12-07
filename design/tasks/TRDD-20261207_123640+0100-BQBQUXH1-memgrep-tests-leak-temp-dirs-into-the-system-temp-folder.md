---
trdd-id: BQBQUXH1
title: memgrep tests leak temp dirs into the system temp folder
column: todo
status: tasked
created: 2026-12-07T12:36:40+0100
updated: 2026-12-07T12:36:40+0100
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
approval-datetime: 2026-12-07T12:36:40+0100
---

# memgrep tests leak temp dirs into the system temp folder

GitHub issue Emasoft/ai-maestro-janitor#420. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/memgrep/src/lint_config.rs:183-188 tmp() and mem_split.rs:966-972 tmp_scope() (about 38 temp_dir().join(format!) sites) need a TempDir or Drop guard; Python-side janitor-* dirs come from the tests/conftest.py sandbox.

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:40+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
