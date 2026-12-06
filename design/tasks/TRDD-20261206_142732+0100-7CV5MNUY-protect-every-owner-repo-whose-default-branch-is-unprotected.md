---
trdd-id: 7CV5MNUY
title: Protect every owner repo whose default branch is unprotected
column: todo
status: tasked
created: 2026-12-06T14:27:32+0100
updated: 2026-12-06T14:54:50+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: infra
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-06T14:27:32+0100
parent-trdd: I0GZS7XT
relevant-rules: [39.1, 40.1]
derived: true
---

# Protect every owner repo whose default branch is unprotected

Derived from TRDD-I0GZS7XT (PRRD G40.1). Fleet dry run first: list owner repos without the enforced rulesets, report, then apply. Outward-facing; report the plan before applying beyond this repo.

## Approval log

- 2026-12-06T14:27:32+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Description

2026-12-06: 3 repos return HTTP 403 for rulesets and protection on the current plan (claude-auto-allow, desktop-tutorial, GoModel); out of reach until made public or the plan changes.
