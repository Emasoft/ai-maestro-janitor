---
trdd-id: 4F0CIP4T
title: memgrep derives the LOCAL root from the cwd even outside a project
column: todo
status: tasked
created: 2026-12-07T12:36:54+0100
updated: 2026-12-07T12:36:54+0100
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
approval-datetime: 2026-12-07T12:36:54+0100
---

# memgrep derives the LOCAL root from the cwd even outside a project

GitHub issue Emasoft/ai-maestro-janitor#407. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/memgrep/src/memory.rs:6655-6673 scope_project_dir falls back to cwd and scope_project_slug derives the LOCAL root from it; refuse when cwd is not a project or is a memory dir, and add --root.

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:54+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
