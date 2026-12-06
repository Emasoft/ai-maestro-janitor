---
trdd-id: 0OSNV8BU
title: Janitor applies the baseline rulesets at every arm
column: ai_review
status: tasked
created: 2026-12-06T14:27:31+0100
updated: 2026-12-06T21:06:34+0100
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
implementation-commits: [0fbffa910]
---

# Janitor applies the baseline rulesets at every arm

Derived from TRDD-I0GZS7XT (PRRD G40.1). On /janitor-arm and SessionStart re-plumb, apply the enforced ruleset set to this project repo idempotently, outside the arm hot path (background), fail-soft, never deleting user rulesets.

## Approval log

- 2026-12-06T14:27:31+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Findings

0fbffa910: a completed arm makes the guard due on the next heartbeat. A new session is asked to run janitor-arm when no heartbeat cron exists. Unchecked: a resumed session that keeps its session id gets no such request (on-session-start.py _cron_liveness_nudge), so whether it re-arms is not verified.
Resolved: a resumed session is covered. In an armed install, on-session-start.py main asks for the full janitor-arm steps on source startup or resume, with no session id dedupe; only clear and compact skip it, because the live cron survives those. Takes effect only after the release (TRDD-TX003W3X).
Correction: source fork also skips that branch, not only clear and compact. A fork relies on the separate heartbeat self-check line in _cron_liveness_nudge. Background sessions and a machine-wide stop return earlier.
