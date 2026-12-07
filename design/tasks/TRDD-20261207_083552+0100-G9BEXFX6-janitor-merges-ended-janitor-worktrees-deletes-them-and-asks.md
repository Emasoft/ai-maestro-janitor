---
trdd-id: G9BEXFX6
title: Janitor merges ended janitor worktrees, deletes them, and asks the main agent when a worktree status is unclear
column: todo
status: tasked
created: 2026-12-07T08:35:52+0100
updated: 2026-12-07T09:59:02+0100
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
parent-trdd: H5XZFU8C
derived: true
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

## Scope correction

- 2026-12-07T09:33:10+0100 main agent: the title narrowed the order. The owner wrote 'the worktrees' filling the project folder, so this covers EVERY linked worktree of a project, not only janitor-made ones. Build on the existing worktree steward (TRDD-3Q2S97DT, option worktree_steward, inventory only today) and issue #387. Status is clear only when: no live Claude session or process has its cwd in the worktree, the worktree is clean, the merge into the branch it came from has no conflict, and it touches no file that is dirty in the main checkout. Anything else is unclear and the main agent is asked; the message channel is to be designed with the mods-expert-developer agent (the owner said mods can intervene directly). Whether janitor-made PROJECT worktrees should exist at all depends on TRDD-9LZHQIJD (project-code tickets refused).
- 2026-12-07T09:51:07+0100 main agent: this card is the MERGE step of the existing design TRDD-3Q2S97DT (child E of TRDD-H5XZFU8C), whose Approval log holds the owner rulings of 2026-11-29 and this order; build it there, after child A TRDD-93VV5M1K.
- 2026-12-07T09:58:53+0100 main agent, after review: (1) 'ended' needs evidence the WORK is finished, not only that nobody uses the worktree: its TRDD is terminal, or its branch is already merged, or its creator marked it done. A paused, clean, conflict-free feature branch is NOT ended; it is unclear and the main agent is asked (owner ruling 2026-11-29 on 3Q2S97DT: intent decides). (2) Open design questions: git does not record the branch a worktree came from, so the base comes from the purpose registry (child C of H5XZFU8C) or is asked; and a merge must never rewrite the main agent's checked-out tree, so a merge into a checked-out branch is deferred and asked, never forced.
