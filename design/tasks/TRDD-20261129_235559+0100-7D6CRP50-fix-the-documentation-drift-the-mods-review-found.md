---
trdd-id: 7D6CRP50
title: Fix the documentation drift the mods review found
column: todo
status: tasked
created: 2026-11-29T23:55:59+0100
updated: 2026-11-29T23:55:59+0100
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
approval-datetime: 2026-11-29T23:55:59+0100
---

# Fix the documentation drift the mods review found

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S14 N1).

README:138-140 says the default cron is */5, plugin.json:37 says */15; plugin.json:35 says no auto-tiering while :40-60 define tier options; README:65 cache-warm claim needs fires within 5 minutes; the marketplace entry says no external daemon though one exists; the README has no section for janitor-agent or liveness; scripts/lib/security_helpers.py:602-630 tells users to run /janitor-security-agent, an agent not a command; the manifest field cpv is unknown to validate.

## Approval log

- 2026-11-29T23:55:59+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
