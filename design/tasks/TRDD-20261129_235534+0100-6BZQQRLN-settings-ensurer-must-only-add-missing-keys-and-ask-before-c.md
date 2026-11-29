---
trdd-id: 6BZQQRLN
title: Settings ensurer must only add missing keys and ask before changing a value the user set
column: todo
status: tasked
created: 2026-11-29T23:55:34+0100
updated: 2026-11-29T23:55:34+0100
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
approval-datetime: 2026-11-29T23:55:34+0100
---

# Settings ensurer must only add missing keys and ask before changing a value the user set

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S1).

scripts/lib/settings_ensurer.py:48-57 adds 8 env keys; :63-65 with :109-115 overwrites askUserQuestionTimeout when it differs; option ensure_settings_enabled defaults true. An overwrite of the user's own value is not "adding a standard entry" (PRRD G35.1). Fix: add-only for every key; never overwrite an existing value; consider default off outside the owner's machines.

## Approval log

- 2026-11-29T23:55:34+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
