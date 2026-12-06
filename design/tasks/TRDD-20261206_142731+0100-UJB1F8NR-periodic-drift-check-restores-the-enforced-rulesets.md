---
trdd-id: UJB1F8NR
title: Periodic drift check restores the enforced rulesets
column: todo
status: tasked
created: 2026-12-06T14:27:31+0100
updated: 2026-12-06T20:43:56+0100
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

# Periodic drift check restores the enforced rulesets

Derived from TRDD-I0GZS7XT (PRRD G40.1). A detector compares live GitHub rulesets and classic protection with the enforced set on a cadence and re-applies or reports drift; an approved custom ruleset is the reference when present.

## Approval log

- 2026-12-06T14:27:31+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Scope findings

Report reports/sonnet-worker/20261206_150327+0100-guard-arm-drift-scope.md: the guard already compares the three live baseline rulesets with the expected content every 6 hours and repairs a difference. Open: (1) plugin.json declares guard_mode_enabled default false while the code treats unset as on, so whether the guard runs on a fresh install is not verified; (2) a failed run still waits the full 6 hours; (3) a repair is only logged.
