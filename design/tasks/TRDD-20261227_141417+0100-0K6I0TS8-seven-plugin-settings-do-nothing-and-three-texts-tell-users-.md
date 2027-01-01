---
trdd-id: 0K6I0TS8
title: Seven plugin settings do nothing and three texts tell users to set one of them
column: backburner
status: tasked
created: 2026-12-27T14:14:17+0100
updated: 2026-12-27T14:18:28+0100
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
approval-datetime: 2026-12-27T14:14:17+0100
---

# Seven plugin settings do nothing and three texts tell users to set one of them

Found on 2026-12-27 by searching scripts, hooks and mods of branch feat/issues-next for every `userConfig` key of .claude-plugin/plugin.json, as written and in capital letters.

## What is wrong

No code reads these seven settings, but the settings screen offers them:

- `heartbeat_cadence_demote_fires`, `heartbeat_cron_fast`, `heartbeat_cron_mid`, `heartbeat_cron_slow`, `heartbeat_cadence_dwell_s`: they steered the adaptive heartbeat, removed by TRDD-BRHJHWW0 in August 2026. The heartbeat has one fixed schedule, `heartbeat_cron`.
- `daemon_user_plugins_update_interval`, `user_plugins_update_interval`: the plugin sweep they timed was removed on 2026-08-20 (TRDD-E39YT9G6).

Three texts send the user to one of them as the way to spend less, with no effect: scripts/global_control_cli.py (the refusal of `maintenance` and `pause`, about line 132), skills/janitor-disarm/SKILL.md (first rule, line 31), and the description of `heartbeat_self_budget` in plugin.json. README.md names three of the seven. The docstring of `_resolve_heartbeat_mode` in scripts/dispatch.py still speaks of "the dynamic cadence tier".

`guard_actions` and `guard_min_severity` are read by no code either; their descriptions say that they exist for later actions. Decide while there: remove them or say plainly that they have no effect today.

## Fix

Remove the seven settings; point the three texts at `heartbeat_cron`; correct README.md and the docstring. A value somebody has stored for a removed setting must do no harm: check what Claude Code does with a stored value for a key the plugin no longer declares before removing.

## Acceptance

- [ ] A test fails when a `userConfig` key is read by no script, hook or mod (with a short list of named exceptions)
- [ ] The three texts name `heartbeat_cron`
- [ ] README.md names no removed setting
- [ ] The effect of a stored value for a removed key is known and written here

## Approval log

- 2026-12-27T14:14:17+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
