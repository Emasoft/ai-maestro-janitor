---
trdd-id: G9BEXFX6
title: Janitor merges ended janitor worktrees, deletes them, and asks the main agent when a worktree status is unclear
column: todo
status: tasked
created: 2026-12-07T08:35:52+0100
updated: 2026-12-07T08:35:52+0100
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
approval-datetime: 2026-12-07T08:35:52+0100
---

# Janitor merges ended janitor worktrees, deletes them, and asks the main agent when a worktree status is unclear

Owner order 2026-12-07 (verbatim): "complete the plan, implement all TRDDs, read the issues on github and fix them all. ensure the plugin is finally executing the tickets by itself in background without disturbing the main agent at all. and improve the detection of worktrees and other tempo and outdated files and folders filling the project folder. be sure that the janitor force the merges of the worktrees after they ended and then delete the worktrees. always send a message to the main agent to ask for confirmation if the worktree usage status is not clear."

Main agent reading (not the owner words):
- "the plan" is the plan file of this session: TRDD-DLU7IZG2 (#400 tracked pre-commit guidance) and the staged scanner temp-root fix.
- Worktree merge: a worktree whose session has ended and whose branch is ahead is merged into the branch it was made from, then the worktree and its branch are removed. Merge conflicts, a dirty worktree, or a live session make the status unclear.
- Unclear status: the janitor sends one message to the main agent of that project and acts only on its answer. This is the one case where the owner allows the janitor to address the main agent.
- Detection of worktrees, temp and outdated files and folders is the scope of TRDD-MX696QSX; this card covers only merge and removal. Related: issue #387 (worktree inventory counts directories inside a checkout as repos), TRDD-JM1U649N (janitor/ branches of PROJECT tickets).

## Approval log

- 2026-12-07T08:35:52+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
