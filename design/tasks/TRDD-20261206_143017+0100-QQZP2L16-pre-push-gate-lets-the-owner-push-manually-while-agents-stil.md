---
trdd-id: QQZP2L16
title: Pre-push gate lets the owner push manually while agents still go through publish.py
column: todo
status: tasked
created: 2026-12-06T14:30:17+0100
updated: 2026-12-06T14:54:51+0100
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
approval-datetime: 2026-12-06T14:30:17+0100
parent-trdd: I0GZS7XT
relevant-rules: [39.1, 40.1]
derived: true
---

# Pre-push gate lets the owner push manually while agents still go through publish.py

Derived from TRDD-I0GZS7XT (PRRD G39.1: owner must be able to push at any time and rewrite history). git-hooks/pre-push routes default-branch, tag and ref-deletion pushes to publish.py --gate G0 (publish.py:1290-1310), which refuses any push not started by publish.py, owner included. Design an owner exemption that agents cannot trigger (agents share the owner identity), keeping secret scans. Conflicts with the project CLAUDE.md working rule that pushes go through publish.py only: that rule binds agents; confirm with the owner how the hook tells them apart.

## Approval log

- 2026-12-06T14:30:17+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Description

2026-12-06: an environment variable (CLAUDECODE) cannot separate owner from agent; an agent can unset it. Candidate signal: an interactive TTY confirmation an agent cannot supply. Owner decision pending.
