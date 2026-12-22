---
trdd-id: NT83M6Y0
title: Secret shield leaves a complete provider key visible when it is glued to a number or x run as an unquoted JSON value
column: todo
status: tasked
created: 2026-12-22T17:04:11+0100
updated: 2026-12-22T19:31:26+0100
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
approval-datetime: 2026-12-22T17:04:11+0100
---

# Secret shield leaves a complete provider key visible when it is glued to a number or x run as an unquoted JSON value

Found 2026-12-22 by the worker test of secrets-shield-core v0.5.0-rc2 (reports/sonnet-worker/20261222_162853+0100-v050-rc2-consumer-checks.md, not rerun by me). The janitor's own copy, rc1 and rc2 all leave it visible: a complete provider key glued without separator to a number, a product or an x run, as an unquoted JSON value under a password-like name. ghp and sk-ant keys: run before the key; AKIA and npm keys: either side. The unquoted assignment, quoted, JSON string and YAML forms hide it. Same report, janitor copy only: secrets after a terminal colour code are mostly visible, which the library fixes. Order of work: the owner wants one shield code base (TRDD-RYFF7ZZR), so fix it in the library first and adopt; fix the janitor copy only if adoption is delayed. Reported to the library session. Done when a test with made-up keys in that form is hidden, in both orders.

## Approval log

- 2026-12-22T17:04:11+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-22 not planned in secrets-shield-core 0.5.0; the janitor copy is to be patched after release 3.13.3.
