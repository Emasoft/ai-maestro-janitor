---
trdd-id: 29J7QYDT
title: Say when a second auto-commit plugin commits past the commit check
column: todo
status: tasked
created: 2026-12-25T16:41:19+0100
updated: 2026-12-25T16:41:19+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-25T16:41:19+0100
---

# Say when a second auto-commit plugin commits past the commit check

Issue #460. The plugin autocommit of claude-autocommit commits with the hooks of the repository off, so it lands files that our commit check refused. scripts/lib/auto_commit.py other_autocommitters() already detects it. Wanted: one finding that says the check does not cover its commits. The other plugin is not ours to change. Verify: a test with and without the plugin.

## Approval log

- 2026-12-25T16:41:19+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
