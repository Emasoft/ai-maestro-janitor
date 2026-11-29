---
trdd-id: U3LOA13K
title: Shield hook bun install hint and PATH prefix are macOS-only, wrong for Linux users
column: backburner
status: tasked
created: 2026-11-29T19:36:10+0100
updated: 2026-11-29T19:36:10+0100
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
approval-datetime: 2026-11-29T19:36:10+0100
---

# Shield hook bun install hint and PATH prefix are macOS-only, wrong for Linux users

Found by the TRDD-U10M95PQ review (2026-11-29). scripts/shield_hook.py BUN_INSTALL is 'brew install oven-sh/bun/bun', which is wrong for most Linux users, and PATH_PREFIX (/opt/homebrew/bin, /usr/local/bin, ~/.bun/bin, ~/.local/bin) has no linuxbrew folder (the bin folder inside the linuxbrew prefix). A Linux user whose bun is only in linuxbrew, a mise/asdf shim, nix or /snap/bin gets a refusal with a hint that does not apply. The refusal itself is correct (fail closed). Fix: a per-OS install hint (Linux: curl -fsSL https://bun.sh/install | bash, which installs to ~/.bun/bin), and consider adding the linuxbrew bin folder to PATH_PREFIX. Also from the same review: the shell-side PATH export and the Python-side _tool_path() both add the prefix, so a break in only the shell-side bun prefix is not caught by test_a_minimal_path_commit_still_finds_python3_and_bun_and_scans.

## Approval log

- 2026-11-29T19:36:10+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
