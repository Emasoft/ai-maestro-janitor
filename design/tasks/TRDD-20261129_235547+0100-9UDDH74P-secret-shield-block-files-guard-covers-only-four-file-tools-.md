---
trdd-id: 9UDDH74P
title: secret-shield block-files guard covers only four file tools while its deny text claims more
column: todo
status: tasked
created: 2026-11-29T23:55:47+0100
updated: 2026-11-29T23:55:47+0100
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
approval-datetime: 2026-11-29T23:55:47+0100
---

# secret-shield block-files guard covers only four file tools while its deny text claims more

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S9).

hooks/secret-shield/register.ts:68-81 misses MultiEdit, Grep, Bash reads and MCP file tools. Fix: add MultiEdit and Grep's path; narrow the deny text to the file tools it covers.

## Approval log

- 2026-11-29T23:55:47+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
