---
trdd-id: WC4CCTLO
title: Make every agent create worktrees with git twig
column: dev
status: tasked
created: 2026-12-25T00:36:20+0100
updated: 2026-12-25T00:36:20+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: user
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-25T00:36:20+0100
---

# Make every agent create worktrees with git twig

Owner order, 2026-12-25 (verbatim): "worktrees are using too much disk space. let's make the janitor force all agents to use twig."

## Facts checked 2026-12-25
- git-twig 0.9.0 (npm, prebuilt, no install scripts) is installed on the owner machine. A trial worktree of this repository shared all 3065 tracked files (APFS CoW), took 3.6 s, had a clean status, and was removed with git twig remove.
- Twig shares tracked files only, about 42 MB per worktree here. Rust build output and Python environments are not shared: they are the larger part of the big worktrees. TRDD-3Q2S97DT owns reclaiming build output.
- A WorktreeCreate hook covers --worktree, EnterWorktree, isolated subagents, workflows and background sessions. It does not run for git worktree add through Bash, nor for a plugin hook with --worktree plus --tmux.
- With a WorktreeCreate hook, Claude Code no longer handles .worktreeinclude, and no longer removes the clean worktree of a finished subagent. Without our own cleanup the hook would use more disk, not less.
- bg_launch.make_worktree calls git worktree add for janitor jobs.

## Decisions
1. Worktree creation by the harness goes through git twig new, at the same path, branch name and base as the default behaviour.
2. A Bash git worktree add by any agent is refused with the equivalent git twig new command. Other worktree subcommands stay allowed.
3. When twig is missing or fails before registering, stock git is used and the user is told once. Worktree creation must never break because of twig.
4. The janitor never installs twig by itself.
5. A finished subagent worktree is removed only when it has no changed or untracked files, no new commits and no lock.
6. A setting turns the feature off; the default is on.

## Acceptance
- [ ] Harness-created worktrees use copy-on-write, seen in a live session
- [ ] Base branch, branch name, path and .worktreeinclude match the default behaviour, each with a test
- [ ] Bash git worktree add is refused with the twig command; list, remove and prune pass
- [ ] Missing or failing twig falls back to stock git, with a test
- [ ] Clean finished subagent worktrees are removed; one with work is kept, with tests
- [ ] bg_launch.make_worktree uses twig with the same fallback
- [ ] README and settings text describe the feature and its limit (tracked files only)

## Approval log

- 2026-12-25T00:36:20+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
