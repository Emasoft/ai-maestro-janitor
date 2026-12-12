---
trdd-id: Q61IJYBW
title: Test and measurement data cap of 4 GB enforced for the janitor tests and scripts
column: todo
status: tasked
created: 2026-12-12T09:29:44+0100
updated: 2026-12-12T09:29:44+0100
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
approval-datetime: 2026-12-12T09:29:44+0100
---

# Test and measurement data cap of 4 GB enforced for the janitor tests and scripts

Owner rule test-data-cap (2026-11-16): no test, fixture or measurement may create or copy more than 4 GB. MX696QSX scope 3. Check the janitor tests and scripts for copies and fixtures, add a size check before any copy (du -sk against 4194304 KB), and use scripts/test-data-cap.sh where it exists.

## Approval log

- 2026-12-12T09:29:44+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
