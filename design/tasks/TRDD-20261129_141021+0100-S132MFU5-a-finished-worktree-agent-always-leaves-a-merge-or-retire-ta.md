---
trdd-id: S132MFU5
title: A finished worktree agent always leaves a merge or retire task for its repo session
column: design
status: tasked
created: 2026-11-29T14:10:21+0100
updated: 2026-11-29T14:12:56+0100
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
approval-datetime: 2026-11-29T14:10:21+0100
parent-trdd: H5XZFU8C
derived: true
---

# A finished worktree agent always leaves a merge or retire task for its repo session

Child of TRDD-H5XZFU8C. Owner order: see the parent card (verbatim, 2026-11-29).

## Scope
Prevention: a finished worktree must never be left to itself. When a worktree-isolated agent ends, or a session that made a worktree ends, the janitor records a merge or retire task for the session that owns the repo.

## Requirements
1. At SubagentStop of an agent with worktree isolation, and at session end for worktrees the session made, record a merge task in the janitor DATA dir, keyed by repo, naming the branch, the commits ahead and the aim from the registry.
2. The session of the repo that owns the worktree picks the task up from the janitor DATA dir; no session writes a card or any file into another project.
3. A worktree with no commits and no uncommitted work at agent end is offered for removal in the same task.

## Acceptance
- [ ] a finished worktree agent produces exactly one merge task
- [ ] tests

## Approval log

- 2026-11-29T14:10:21+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
