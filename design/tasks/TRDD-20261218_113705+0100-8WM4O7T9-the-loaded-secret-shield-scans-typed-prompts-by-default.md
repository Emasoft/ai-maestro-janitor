---
trdd-id: 8WM4O7T9
title: The loaded secret shield scans typed prompts by default
column: todo
status: tasked
created: 2026-12-18T11:37:05+0100
updated: 2026-12-18T11:37:05+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: security
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-18T11:37:05+0100
---

# The loaded secret shield scans typed prompts by default

Owner order 2026-12-18 on TRDD-RYFF7ZZR asks for all secrets to be redacted before agents read them. secret_shield_redact_prompts is false by default, so typed and queued prompts pass raw. Turn it on by default and show by test that a prompt holding a built fake token is masked.

## Approval log

- 2026-12-18T11:37:05+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
