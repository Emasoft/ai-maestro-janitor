---
trdd-id: HIGJDLFA
title: Quote the plugin root in every hook command so a path with a space cannot disable the hooks
column: todo
status: tasked
created: 2026-11-29T23:55:35+0100
updated: 2026-11-29T23:55:35+0100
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
approval-datetime: 2026-11-29T23:55:35+0100
---

# Quote the plugin root in every hook command so a path with a space cannot disable the hooks

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S3).

all 27 commands in hooks/hooks.json leave ${CLAUDE_PLUGIN_ROOT} unquoted; with a space in the plugin root bash exits 127 and hooks/hook-run.sh:26-31 fails open, so a denying hook never denies (reproduced in a scratch folder). Fix: quote the placeholders or use the exec form; SessionStart warns when the plugin root holds whitespace.

## Approval log

- 2026-11-29T23:55:35+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
