---
trdd-id: J1BKBDDN
title: Safe delete moves the .git folder of a nested repository
column: todo
status: tasked
created: 2026-12-25T16:41:14+0100
updated: 2026-12-25T16:41:14+0100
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
approval-datetime: 2026-12-25T16:41:14+0100
---

# Safe delete moves the .git folder of a nested repository

Issue #462. scripts/safe_delete.py compares only with the .git, .claude and .claude-plugin folders of the project root, so inner/.git is moved to the trash and the nested clone or submodule stops working. Wanted: any path part with one of these names below the root is refused. Verify: a test with a nested repository, red without the fix.

## Approval log

- 2026-12-25T16:41:14+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
