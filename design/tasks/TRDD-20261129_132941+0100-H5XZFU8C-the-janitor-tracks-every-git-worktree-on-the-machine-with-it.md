---
trdd-id: H5XZFU8C
title: The janitor tracks every git worktree on the machine with its purpose and fate and retires idle ones safely
column: design
status: tasked
created: 2026-11-29T13:29:41+0100
updated: 2026-12-07T09:59:03+0100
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
approval-datetime: 2026-11-29T13:29:41+0100
eht: [93VV5M1K, MDAVP9AU, B2KLRVDM, S132MFU5, 3Q2S97DT, G9BEXFX6]
---

# The janitor tracks every git worktree on the machine with its purpose and fate and retires idle ones safely

## Approval log

- 2026-11-29T13:29:41+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-29T13:54:32+0100 — column → design. requirements under revision after review; destructive part needs owner approval

## Owner order

Owner (verbatim, 2026-11-29): "another big issue discovered for the janitor plugin: it does not handles the worktrees at all. there are gigabytes of worktrees in every claude code project (and some even outside the repos!) that are sitting idle, their fate and scope unknown. were they meant to be merged? are they some feature in development? are they abandoned? why they are not been deleted if they were not used anymore? what the janitor is doing instead of monitoring and tracking the worktrees and their scope/aims? why the worktrees are left to themselves?"

## Why it happens (main agent, read 2026-11-29)

scripts/detectors/worktree-janitor.py is the only janitor code that handles worktrees, and it misses most of them:
1. It scans only the current project `git worktree list`: never other repos, never worktree folders git no longer lists.
2. It reports only a branch that is deleted or merged into origin/main; an unmerged, dirty, detached or long-idle worktree produces nothing.
3. It skips a merged worktree whose branch has no upstream (around line 175), and every Agent-tool worktree-agent-* branch has none, so the agent worktrees are never reported.
4. It never records who made a worktree, from which session, for which TRDD, why, or its last activity.
5. It never removes anything and never asks the owner.
TRDD-0GZ5383A removed 32 worktrees of this repo by hand on 2026-11-19 and left 13; the creating flows still leave new ones.

## Requirements

1. Inventory: every linked worktree of every git repository the janitor sees on this machine, plus every worktree folder git no longer lists (orphans, inside or outside a repo), with size, branch, last commit, commits ahead of main, patch-equivalence in main, uncommitted count, lock, and whether a live process uses it.
2. Purpose: record at creation who made the worktree, from which session, for which TRDD and why (a registry in the janitor DATA dir, fed by the hooks that see worktree creation and by the janitor own creators). A worktree with no record is unknown-purpose and is asked about.
3. Fate: classify each as active, merge-pending, merged-clean, abandoned (no commit and no live session for N days) or unknown. A removal is NOT recoverable by itself: plain git worktree remove keeps the branch but deletes every ignored file (reports_dev/, reports/, .claude/local/design/ LOCAL cards, .janitor/state, data copies), so no worktree is removed until the owner approves a retirement policy (review 2026-11-29). Merge-pending: a merge card. Abandoned and unknown: listed for the owner with a one-line question. Uncommitted work is never deleted without the owner.
4. Fix the no-upstream skip in worktree-janitor.py (patch-equivalence in main is enough proof of merged).
5. Report: one compact per-machine summary (count, GB, per class) on demand, and in the heartbeat only when an action is needed.
Related: TRDD-0GZ5383A (one-off cleanup of this repo). Measurement: reports_dev/worktree-inventory/ (read-only inventory, 2026-11-29).

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-11-29

Split on 2026-11-29 after two adversarial reviews: this card is the umbrella; the work is in its five children (eht): A detector fixes (todo, ships first), B daemon inventory, C purpose registry, D prevention, E safe retirement (min-approval user: the owner decides the policy).
Superseded in the body: the removal of requirement 3 moves to child E and needs the owner; requirement 4 is child A, which also keeps the zero-ahead guard and drops the --force and branch-delete suggestion; the Why list also misses the origin/main dependency and the once-only emission (child A covers both).
Measurement (read-only, 2026-11-29): a read-only inventory of one development machine found several hundred GB of linked worktrees, most of it regenerable build output; the per-machine numbers stay in LOCAL scope; the method is in child B.
Related: TRDD-0GZ5383A (one-off cleanup of this repo, 13 worktrees left).
NEXT ACTION: work child A; child E (TRDD-3Q2S97DT) holds the owner's rulings and a reviewed design, see its STATE.

## Acceptance

- [ ] every child card (eht) is terminal
