---
trdd-id: DCAE3039
title: Auto-install a blocking pre-commit gate running UBS and the secret shield in every project repo
column: todo
status: tasked
created: 2026-11-28T15:24:50+0100
updated: 2026-11-28T15:24:50+0100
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
approval-datetime: 2026-11-28T15:24:50+0100
---

# Auto-install a blocking pre-commit gate running UBS and the secret shield in every project repo

OWNER, 2026-11-28 (verbatim): "make sure that the new janitor plugin will always automatically setup the pre-commit hook that will run both the universal bugs scanner and the secrets-shield scanner as gates. even if it has to install the ubs because is not installed."

Starting point: scripts/shield_hook.py already installs a chained pre-commit (secret shield on staged blobs, blocking) but only on demand via /janitor-secrets-shield-scan --install-hook; it has no UBS step.

To design: (1) where the auto-install runs (SessionStart per git repo, idempotent, chained with any existing hook); (2) the UBS step on staged files as a hard gate, run from the main checkout only (shared module cache, see the ultimate-bug-scanner skill); (3) installing UBS when missing — the official installer and its supply-chain risk; (4) how a false positive is handled (ubs:ignore on the line), since a hard gate blocks the commit; (5) opt-out and uninstall; (6) tests with real repos.

## Approval log

- 2026-11-28T15:24:50+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
