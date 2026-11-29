---
trdd-id: 8BHYKJLS
title: Compose the three janitor mods into one hooks module that registers each event once
column: todo
status: tasked
created: 2026-11-29T23:55:23+0100
updated: 2026-11-29T23:55:23+0100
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
approval-datetime: 2026-11-29T23:55:23+0100
---

# Compose the three janitor mods into one hooks module that registers each event once

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding B1).

Only one hooks module fits per plugin; liveness, secret-shield and janitor-agent all hook session.start and session.append, so an umbrella that calls each register fails validate (session.start registered twice). Fix: one hooks/register.ts that registers each event once and calls exported per-mod functions taking $; a janitor-agent option error must disable only janitor-agent (log and skip), never the secret shield; add a gate step running claude plugin validate and claude plugin test on the composed module. Files: hooks/liveness/register.ts:34-64, hooks/secret-shield/register.ts:42-62, hooks/janitor-agent/register.ts:206-209, hooks/janitor-agent/logic.ts:31-47, scripts/publish.py:296.

## Approval log

- 2026-11-29T23:55:23+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
