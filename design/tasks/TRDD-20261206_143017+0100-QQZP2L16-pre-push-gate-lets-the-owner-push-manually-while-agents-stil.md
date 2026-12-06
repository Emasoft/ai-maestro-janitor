---
trdd-id: QQZP2L16
title: Pre-push gate lets the owner push manually while agents still go through publish.py
column: todo
status: tasked
created: 2026-12-06T14:30:17+0100
updated: 2026-12-06T20:40:26+0100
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

## Owner decision

Owner, 2026-12-06, verbatim, answering how the pre-push hook should let the owner through: "what are you talking about??? this is a mod! mods can directly intervene even on non-interactive terminals! just consult the mods-expert-development agent! About the rest, my agents are using my account so they must be allowed to push. it is intended to, since they act on my behalf. just let them push. but they still have to respect the publish.py --gate, because no plugin can be published without being validated and checked to be 100% secure. no plugin must ever reach github without the publish.py --gate getting the cpv plugin validation (only warnings are allowed)! this is why the publish.py is enforced by the push hook!"
