---
trdd-id: 2F745FQ9
title: The wikimem write guard must match only the three wikimem roots
column: todo
status: tasked
created: 2026-11-29T23:55:48+0100
updated: 2026-11-29T23:55:48+0100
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
approval-datetime: 2026-11-29T23:55:48+0100
---

# The wikimem write guard must match only the three wikimem roots

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S12).

scripts/hooks/pre-tool-wikimem-write-path.py:46-50 and :343-350 match any memory/ folder's .md anywhere (for example docs/memory/notes.md) and deny the main agent's writes to it in every project. Fix: anchor the match to the PROJECT, LOCAL and USER wikimem roots.

## Approval log

- 2026-11-29T23:55:48+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
