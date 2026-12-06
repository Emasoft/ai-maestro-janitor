---
trdd-id: 0OSNV8BU
title: Janitor applies the baseline rulesets at every arm
column: todo
status: tasked
created: 2026-12-06T14:27:31+0100
updated: 2026-12-06T14:54:49+0100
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
approval-datetime: 2026-12-06T14:27:31+0100
parent-trdd: I0GZS7XT
relevant-rules: [39.1, 40.1]
derived: true
---

# Janitor applies the baseline rulesets at every arm

Derived from TRDD-I0GZS7XT (PRRD G40.1). On /janitor-arm and SessionStart re-plumb, apply the enforced ruleset set to this project repo idempotently, outside the arm hot path (background), fail-soft, never deleting user rulesets.

## Approval log

- 2026-12-06T14:27:31+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
