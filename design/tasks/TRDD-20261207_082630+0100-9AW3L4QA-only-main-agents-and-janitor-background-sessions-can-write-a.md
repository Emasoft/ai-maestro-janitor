---
trdd-id: 9AW3L4QA
title: Only main agents and janitor background sessions can write a design folder
column: todo
status: tasked
created: 2026-12-07T08:26:30+0100
updated: 2026-12-07T08:33:18+0100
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
approval-datetime: 2026-12-07T08:26:30+0100
parent-trdd: EMCR753E
derived: true
---

# Only main agents and janitor background sessions can write a design folder

Derived from TRDD-EMCR753E; the owner's words, scope and limits are in its body and in its section Scope and derived cards.

## Approval log

- 2026-12-07T08:26:30+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Requirements

- Owner order (TRDD-EMCR753E): only main agents and janitor background sessions write a design/ folder; every subagent, janitor ones included, is refused. The background-session signal must be one a subagent cannot set (JANITOR_BG_SESSION is forgeable). Done when: a guard refuses a design/ write from a subagent, allows it from a janitor background session, and tests prove both.
