---
trdd-id: GASOJLQG
title: janitor-agent must clamp a child launch to its parent's permission and keep cwd inside the session root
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

# janitor-agent must clamp a child launch to its parent's permission and keep cwd inside the session root

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S10 S11).

hooks/janitor-agent/register.ts:226-236 and logic.ts:228-247 let a launch's own mode beat an inherited dontAsk (only the global cap is checked); logic.ts:164-210 accepts any cwd from model input, new reach the native Agent tool lacks. Fix: clamp a child to its parent's enforcement; require cwd inside $.session.root() unless the cap is raised.

## Approval log

- 2026-11-29T23:55:47+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
