---
trdd-id: NK0MF1P1
title: Janitor turn-end auto-commit with safety controls and an on-off skill, replacing the autocommit plugin
column: backburner
status: tasked
created: 2026-12-20T17:30:02+0100
updated: 2026-12-20T19:12:51+0100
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
approval-datetime: 2026-12-20T17:30:02+0100
---

# Janitor turn-end auto-commit with safety controls and an on-off skill, replacing the autocommit plugin

Owner order 2026-12-20 (verbatim): "i want the commit to be done at every turn.. so either you integrate the same mod into the janitor (maybe with some controls to avoid problems in certain circumstances where committing would be damaging, and an on/off skill switch) and then uninstall it, or leave it." Main agent decision: integrate, then uninstall the autocommit plugin from the claude-autocommit marketplace (user scope) only after the janitor version is installed and proven. Source plugin: Iliesseu28/claude-autocommit 1.1.0, not Emasoft-owned, read-only study. Controls to design: never during merge/rebase/cherry-pick, no index.lock, skip when staged secrets (shield), never stage by wildcard, honor ubs hook, per-project opt-out, kill switch skill.

## Approval log

- 2026-12-20T17:30:02+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-20 owner addition (verbatim): "i would certainly prefer that the per-turn commit will be under the wise watch of the janitor. and provided with a on/off switch that an agent could decide to use in case it needs to do something that must not be committed." Sent to the mods-expert agent (queued, delivery not confirmed): agent-callable switch per project with auto-expiring pause, status shows who and why, every skipped commit logged.
2026-12-20 mods-expert agent result, by its report (not all re-read by me). Route: the mod route was blocked by tests/test_secret_shield_wiring_gate.py (refusal quoted in its report), so the turn-end commit runs from the existing Stop and SessionEnd hooks: scripts/lib/auto_commit.py, scripts/auto_commit_cli.py, on-stop.py, on-session-end.py, skills janitor-auto-commit-on, -off, -status. Default enabled (owner order), excludes design/*, pause TTL default 2 h, max 24 h. I read: the defaults block, both new skill files, and the control functions' names in auto_commit.py (_busy, _publish_running, _scan with the shield's staged scan on a private index, on_stop). Not read by me: the 999-line body. Unproven live: the full chain hooks.json to hook-run.sh to on-stop.py. Open: autocommit plugin from the claude-autocommit marketplace is still enabled, so two commits per turn are possible until the owner disables it; a pyright failure in _commit (possibly unbound variables from the quiet-window loop) blocked publish run 9 and a worker is fixing it. Report: reports/mods-expert-developer-agent/20261220_185457+0100-janitor-auto-commit.md
