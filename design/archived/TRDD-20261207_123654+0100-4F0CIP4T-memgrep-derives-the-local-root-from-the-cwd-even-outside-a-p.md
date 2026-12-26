---
trdd-id: 4F0CIP4T
title: memgrep derives the LOCAL root from the cwd even outside a project
column: complete
status: archived
created: 2026-12-07T12:36:54+0100
updated: 2026-12-26T06:12:07+0100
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
- [x] the fix lands with a regression test
- [x] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:54+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:12:07+0100 — COMPLETE by main-agent@ai-maestro-janitor. Creating a LOCAL page is now refused from inside a memory folder or outside any project. The --root flag from the fix line was deliberately not added, because CLAUDE_PROJECT_DIR already names the project. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Fix with regression test: new_mem_topic_refuses_a_local_root_derived_from_a_non_project_cwd and new_mem_topic_accepts_a_local_root_derived_from_a_git_project
Issue closed after release: #407 CLOSED 2026-12-23
Second agent, by reading only, no tests run by it: local_mem_root_for_write refuses from a memory folder or with no .git ancestor, and both LOCAL create paths use it. Function and both tests are in the v3.13.4 tag, and #407 is CLOSED. One leftover the issue comment names: from a project sub-folder with CLAUDE_PROJECT_DIR unset, the slug still comes from the sub-folder. That has its own card, proposal TRDD-PDN00SEB (option C, awaiting user approval); cite it in the closing.
