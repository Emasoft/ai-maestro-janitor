---
trdd-id: A8MKURHM
title: The janitor detects a permission default other than bypassPermissions and asks the user to restore it
column: todo
status: tasked
created: 2026-11-27T03:49:13+0100
updated: 2026-11-27T03:49:13+0100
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
approval-datetime: 2026-11-27T03:49:13+0100
---

# The janitor detects a permission default other than bypassPermissions and asks the user to restore it

Owner order 2026-11-27 (verbatim): "ok, change the default to bypass permissions. and ensure the janitor will detect a change in this setting and notify the user asking if he wants to change it to bypass permission again since it is necessary for the correct tworking of subagents."

Done the same day by the main agent: ~/.claude/settings.json permissions.defaultMode changed from "auto" to "bypassPermissions" (backup settings.json.bak-20261127_034833+0100).

Target:
- A janitor check reads the effective permissions.defaultMode (user settings; note any managed or project setting that overrides it) at SessionStart and on the daemon schedule.
- When it is not bypassPermissions, the janitor notifies the USER once per change, asking whether to restore bypassPermissions, and says why (subagents and janitor background sessions stall on permission prompts otherwise).
- On yes, the janitor restores it (backup first, JSON validated after). On no, the declined value is recorded and the user is not asked again until the value changes again.
- This notification is an owner-named exception to TRDD-JM1U649N order 4 (only urgent classes reach the main agent); it must not repeat every heartbeat fire.

Design questions:
1. Channel: a user-facing notification (desktop notification or SessionStart message) rather than a main-agent token.
2. Where the declined value and the last-seen value are stored (janitor global-state, machine-wide).
3. How the yes answer is collected (a /janitor- command the user types, or AskUserQuestion in the session that sees the notice).

## Acceptance
- [ ] check implemented, with a test for: changed value notifies once, unchanged value stays silent, declined value stays silent until it changes
- [ ] restore path backs up settings.json and validates the JSON after writing
- [ ] heartbeat protocol rule names this as an allowed notification class

## Approval log

- 2026-11-27T03:49:13+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
