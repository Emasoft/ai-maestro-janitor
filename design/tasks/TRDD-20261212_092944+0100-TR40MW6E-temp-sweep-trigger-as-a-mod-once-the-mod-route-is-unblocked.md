---
trdd-id: TR40MW6E
title: Temp sweep trigger as a mod once the mod route is unblocked
column: backburner
status: tasked
created: 2026-12-12T09:29:44+0100
updated: 2026-12-12T09:29:44+0100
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
approval-datetime: 2026-12-12T09:29:44+0100
---

# Temp sweep trigger as a mod once the mod route is unblocked

A hooks/temp-sweep/register.ts plus hooks/index.ts calling the temp sweep CLI every 15 minutes with a non-blocking flock; the daemon stays the fallback when no session is open. Blocked until TRDD-0Y3UW1NF, TRDD-TEP6F3A3 and TRDD-2V7OAUPE allow a modules key in hooks.json (tests/test_secret_shield_wiring_gate.py enforces it). Parent: TRDD-MX696QSX plan.

## Approval log

- 2026-12-12T09:29:44+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
