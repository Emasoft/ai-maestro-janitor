---
trdd-id: NK0MF1P1
title: Janitor turn-end auto-commit with safety controls and an on-off skill, replacing the autocommit plugin
column: backburner
status: tasked
created: 2026-12-20T17:30:02+0100
updated: 2026-12-20T17:36:00+0100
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
approval-datetime: 2026-12-20T17:30:02+0100
---

# Janitor turn-end auto-commit with safety controls and an on-off skill, replacing the autocommit plugin

Owner order 2026-12-20 (verbatim): "i want the commit to be done at every turn.. so either you integrate the same mod into the janitor (maybe with some controls to avoid problems in certain circumstances where committing would be damaging, and an on/off skill switch) and then uninstall it, or leave it." Main agent decision: integrate, then uninstall the autocommit plugin from the claude-autocommit marketplace (user scope) only after the janitor version is installed and proven. Source plugin: Iliesseu28/claude-autocommit 1.1.0, not Emasoft-owned, read-only study. Controls to design: never during merge/rebase/cherry-pick, no index.lock, skip when staged secrets (shield), never stage by wildcard, honor ubs hook, per-project opt-out, kill switch skill.

## Approval log

- 2026-12-20T17:30:02+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-20 owner addition (verbatim): "i would certainly prefer that the per-turn commit will be under the wise watch of the janitor. and provided with a on/off switch that an agent could decide to use in case it needs to do something that must not be committed." Sent to the mods-expert agent (queued, delivery not confirmed): agent-callable switch per project with auto-expiring pause, status shows who and why, every skipped commit logged.
