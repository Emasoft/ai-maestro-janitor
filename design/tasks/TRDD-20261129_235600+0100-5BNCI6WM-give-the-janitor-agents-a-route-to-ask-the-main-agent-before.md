---
trdd-id: 5BNCI6WM
title: Give the janitor agents a route to ask the main agent before filling a decision void
column: todo
status: tasked
created: 2026-11-29T23:56:00+0100
updated: 2026-11-29T23:56:00+0100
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
approval-datetime: 2026-11-29T23:56:00+0100
---

# Give the janitor agents a route to ask the main agent before filling a decision void

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding G-1).

PRRD G35.1 requires a decision void be taken to the main agent by SendMessage. None of the three agents lists SendMessage in tools; the repair agent writes a TRDD and closes, the security agent flags for a human, the curator abstains. Fix: add SendMessage to the three agents and change each void rule to ask the main agent first. Related: TRDD-YC9O9Y16 (the rule in every agent and skill).

## Approval log

- 2026-11-29T23:56:00+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
