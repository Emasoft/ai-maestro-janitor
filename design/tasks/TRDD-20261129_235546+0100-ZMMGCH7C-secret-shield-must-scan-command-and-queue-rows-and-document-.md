---
trdd-id: ZMMGCH7C
title: secret-shield must scan command and queue rows and document the unrewritable records
column: todo
status: tasked
created: 2026-11-29T23:55:46+0100
updated: 2026-11-29T23:55:46+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: security
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-29T23:55:46+0100
---

# secret-shield must scan command and queue rows and document the unrewritable records

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S7 S8).

hooks/secret-shield/register.ts:108-131 dry-run answers without next so the typed row keeps its arguments; hooks/secret-shield/rows.ts:8 excludes the command and queue doors (and prompt unless secret_shield_redact_prompts). Error results bypass the tool-record rewrite (register.ts:97); session.append cannot change a tool result's structured record; the screen, an SDK stream or Remote Control may show a row before its rewrite. Fix: scan command and queue rows; list the unrewritable records in README and KNOWN-MISSES; probe the error record (TRDD-5KLWOC0U).

## Approval log

- 2026-11-29T23:55:46+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
