---
trdd-id: 7ETGLR7I
title: secret-shield type errors and the Bun script inside the module tree
column: todo
status: tasked
created: 2026-11-29T23:55:46+0100
updated: 2026-11-29T23:55:46+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: bugfix
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-29T23:55:46+0100
---

# secret-shield type errors and the Bun script inside the module tree

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S6).

tsc reports 124 errors, 19 in non-test files: hooks/secret-shield/cards.ts:92-96, patterns.ts:373,381,482,641 (641 uses a string method missing from es2023), redact_bridge.ts (a Bun script with Bun and process globals). Fix: move redact_bridge.ts to scripts/, fix unchecked-index sites, feature-test the string method, gate on tsc and validate of the assembled mod.

## Approval log

- 2026-11-29T23:55:46+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
