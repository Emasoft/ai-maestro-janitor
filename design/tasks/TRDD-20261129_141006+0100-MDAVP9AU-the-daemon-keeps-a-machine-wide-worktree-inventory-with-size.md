---
trdd-id: MDAVP9AU
title: The daemon keeps a machine-wide worktree inventory with sizes and an ignored-content split
column: design
status: tasked
created: 2026-11-29T14:10:06+0100
updated: 2026-12-23T06:55:40+0100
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
approval-datetime: 2026-11-29T14:10:06+0100
parent-trdd: H5XZFU8C
derived: true
---

# The daemon keeps a machine-wide worktree inventory with sizes and an ignored-content split

Child of TRDD-H5XZFU8C. Owner order: see the parent card (verbatim, 2026-11-29).

## Scope
A machine-wide worktree inventory owned by the global daemon (one run for the machine, not one per session heartbeat), with a compact report on demand and a heartbeat line only when an action is needed.

## Requirements
1. Repos: every repo a janitor-armed session has opened on this machine (from the session registry), plus the repos listed in an option; never a blind walk of the whole disk.
2. Per worktree: path, repo, inside or outside the repo, branch, last commit, commits ahead of the default branch, unmerged patches, uncommitted and untracked count, lock, live process using it, size, and the ignored-content split (regenerable build output vs data vs unknown).
3. A failed or timed-out git call is recorded as unknown, never as zero entries (a first measurement reported every worktree reached through a symlinked path as having no ignored files).
4. Cadence at most daily, background IO priority (taskpolicy -b on macOS), per-call timeouts; never during a publish.
5. Orphans: worktree folders git no longer lists, and stale entries whose folder is gone (prunable).
6. (GitHub issue 387) A folder counts as a repository only when git rev-parse --show-toplevel run in it returns that same folder, and each repository counts once by its top level. Empty or partial .git folders do not count: in one checkout 880 of 890 .git entries were not repositories and git answered for the enclosing checkout.

## Measurement (2026-11-29, read-only, main agent)
One development machine held several hundred GB of linked worktrees (du size, clones counted in full), most of it regenerable build output in a few large worktrees; hundreds were merged and clean, dozens had unmerged patches or uncommitted entries, thousands of entries were stale (most from test fixtures, Emasoft/fastedit#54), and a few folders were orphans. The per-machine numbers stay in LOCAL scope.

## Acceptance
- [ ] daemon task with tests; report lists count, GB and class per repo and machine totals
- [ ] failed git calls show as unknown
- [ ] no heartbeat line when nothing needs action

## Approval log

- 2026-11-29T14:10:06+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
