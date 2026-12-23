---
trdd-id: VQ4PYJ8P
title: An empty path argument makes the secret scanner act on the current folder
column: testing
status: tasked
created: 2026-12-23T05:34:57+0100
updated: 2026-12-23T05:34:57+0100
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
approval-datetime: 2026-12-23T05:34:57+0100
---

# An empty path argument makes the secret scanner act on the current folder

Reported by the secrets-shield-core session on 2026-12-23 for its own library (issue 20 of Emasoft/secrets-shield-core) and confirmed here by reading. FACTS: scripts/shield_scan/scan.ts passed its root through resolve(), and resolve of an empty string is the current folder. An unset shell variable gives an empty string, so scan.ts --redact could rewrite files in the current folder; the skill runs it with the plugin folder as the current folder. restore.ts had the same fault for its target. 3.13.2 and the 3.13.3 candidate have it; older versions were not read. FIX: both refuse an empty path, scan.ts also an empty --out. Tried by hand for scan.ts: an empty root exits 2 and a normal root still scans. restore.ts is checked by reading only, because it runs only for a person at a terminal. A test for scan.ts is written and NOT RUN yet.

## Approval log

- 2026-12-23T05:34:57+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
