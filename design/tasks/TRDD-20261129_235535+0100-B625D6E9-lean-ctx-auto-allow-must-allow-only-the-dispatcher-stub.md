---
trdd-id: B625D6E9
title: lean-ctx auto-allow must allow only the dispatcher stub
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

# lean-ctx auto-allow must allow only the dispatcher stub

Source: mods-expert-developer-agent review of the janitor plugin and its mods, 2026-11-29 (finding S2).

scripts/lib/leanctx_allowlist.py:44-51 (option leanctx_autoallow, default true) adds the stub, uv, python3, git, memgrep and -d to a machine-global shell allowlist; python3 and uv admit arbitrary code. Fix: allow the stub alone, plus its exact launcher if lean-ctx needs one.

## Approval log

- 2026-11-29T23:55:35+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
