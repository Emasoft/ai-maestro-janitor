---
trdd-id: 980I24VN
title: Janitor job worktrees move inside the project folder
column: todo
status: tasked
created: 2026-12-12T09:29:44+0100
updated: 2026-12-12T09:29:44+0100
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
approval-datetime: 2026-12-12T09:29:44+0100
---

# Janitor job worktrees move inside the project folder

Owner rule 2026-12-09, now in ~/.claude/rules/worktrees_do_not_switch_branchs.md: never create worktrees outside the project folder. bg_launch.worktree_root puts janitor job worktrees under the plugin DATA dir (TRDD-JM1U649N rationale must be re-read; pinned by tests/test_bg_launch.py:77 and tests/test_ticket_launch.py:343). Move them to <project>/.janitor/worktrees/, clean up existing ones, and flag worktrees outside their project in worktree-janitor.

## Approval log

- 2026-12-12T09:29:44+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
