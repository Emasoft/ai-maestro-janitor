---
trdd-id: 3Q2S97DT
title: Safe worktree retirement and build-output reclaim under an owner-approved policy
column: proposal
status: proposed
created: 2026-11-29T14:10:28+0100
updated: 2026-11-29T20:51:06+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: user
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
approved: false
parent-trdd: H5XZFU8C
derived: true
---

# Safe worktree retirement and build-output reclaim under an owner-approved policy

Child of TRDD-H5XZFU8C. Owner order: see the parent card (verbatim, 2026-11-29). DESTRUCTIVE: needs the owner approval before any code acts on a real worktree.

## Scope
Safe retirement and space reclaim, per repo, by that repo own session.

## Why the owner must approve
A plain git worktree remove keeps the branch but deletes every ignored file of the worktree (in this repo reports_dev/, reports/, the LOCAL cards under .claude/local/design/, .janitor/state; elsewhere data copies). That is not recoverable by git.

## Proposed policy (for the owner to approve, change or refuse)
1. Reclaim build output in place first: for a worktree no live session uses, delete only regenerable ignored output (Cargo target, node_modules, .venv, caches); where build output dominates, this alone can free most of the space (less where APFS clones share blocks) and costs a rebuild.
2. Remove a merged-clean worktree (commits ahead > 0 and all patch-equivalent in the default branch, nothing uncommitted, no live session, idle N days, N set by the owner) only after moving every non-regenerable ignored entry to the repo .trashcan/; never --force; keep the branch.
3. Abandoned, unknown-purpose and dirty worktrees: never removed; listed for the owner with one question each.
4. Each project acts only on its own worktrees.

## Acceptance
- [ ] owner approval recorded verbatim in this card
- [ ] dry-run listing per repo before any action; tests

## Approval log
- 2026-11-29T20:48:39+0100 — OWNER RULING (AskUserQuestion, verbatim). Q1, what may be deleted without asking again: "Build output + merged (Recommended)". Q2, how long idle before cleanup: "its not a question of time. its the janitor of each project that should be smart enough to know if the main claude of the project is still using that worktree for something or if it has ended its scope. The janitor must understand the main agent intention, or if no sufficient data is present to determine the verdict, it should directly ask via sendmessage the main agent about that specific worktree and if he is allowed to delete it." Q3, automatic policy: "constantly at each heartbeat a script must run in background and spawning a background subagent if some worktree is found inactive for a while, so that the background subagent can investigate and even ask the main claude about the worktree if not enough data is available to reach a certain conclusion."
- 2026-11-29T20:51:06+0100 — OWNER RULING (chat, verbatim): "remember: when you are not sure, asking the main agent of an active session is the only way to go. but it must be the janitor of the very project owning the worktrees that should do it. it must be part of his chores."
