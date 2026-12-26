---
trdd-id: 93VV5M1K
title: worktree-janitor reports no-upstream, local-only and unmerged worktrees and never prints a destructive command
column: complete
status: archived
created: 2026-11-29T14:09:58+0100
updated: 2026-12-26T06:07:10+0100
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
approval-datetime: 2026-11-29T14:09:58+0100
parent-trdd: H5XZFU8C
derived: true
implementation-commits: [d14a3eda]
---

# worktree-janitor reports no-upstream, local-only and unmerged worktrees and never prints a destructive command

Child of TRDD-H5XZFU8C. Owner order: see the parent card (verbatim, 2026-11-29).

## Scope
Fix scripts/detectors/worktree-janitor.py so it reports the worktrees it misses today, and never prints a command that loses data. Code change in this repo only; it removes nothing.

## Changes
1. Merged check without an upstream: a branch whose commits are all patch-equivalent in the default branch (git cherry) counts as merged even with no upstream; KEEP the guard that a branch with zero commits past the default branch is in flight, never merged.
2. Default branch: resolve origin/HEAD, else local main, else master; a repo with no origin is checked against its local default branch instead of being skipped.
3. Printed suggestion: no removal command at all, because a plain git worktree remove deletes ignored files and needs the owner policy of TRDD-3Q2S97DT; print the class, the ignored-content summary (count and size of the top entries of git status --ignored) and a pointer to TRDD-3Q2S97DT.
4. Report state, not once ever: re-emit when the class of a worktree changes, and at most once a day otherwise (dedupe key includes the class).
5. Record unmerged, dirty and long-idle worktrees too, in the findings ledger, not only deleted or merged branches; only an actionable line reaches the heartbeat stdout.

## Acceptance
- [x] a no-upstream worktree-agent-* branch fully in main is reported as merged; a zero-ahead branch is not
- [x] a repo with no origin and a master default branch is checked
- [x] no removal command is printed; the ignored content and the TRDD-3Q2S97DT pointer are shown
- [x] tests for each case; single test file run passes

## Approval log

- 2026-11-29T14:09:58+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-07T12:32:29+0100 — code committed in d14a3eda by main-agent (worker report reports/sonnet-worker/20261207_101256+0100-worktree-detector-93VV5M1K.md; tests/test_worktree_inventory.py passed per that report). Acceptance boxes stay unticked until the main agent reads each test. Open: whether dirty/unmerged should leave the report key to stop repeated reports.
- 2026-12-26T06:07:10+0100 — COMPLETE by main-agent@ai-maestro-janitor. All five changes are in the detector and each acceptance point has its own test. The commits are in v3.13.4. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

No-upstream branch fully in main is reported, a zero-ahead branch is not merged: test_agent_branch_without_upstream_fully_in_main_is_reported_zero_ahead_is_not
Repo with no origin and a master default is checked: test_repo_without_origin_and_with_master_default_is_checked
No removal command; ignored content and TRDD-3Q2S97DT shown: _summary_line; test_no_removal_command_is_printed_and_ignored_content_and_pointer_are_shown
Tests for each case, also re-report on class change or once a day, and ledger records: test_class_change_re_reports_... and test_unmerged_only_worktree_reaches_the_ledger_but_not_the_heartbeat; in the suite that gated v3.13.4
Second agent, by reading only, no tests run by it: Read the detector and its tests; d14a3eda is in v3.13.4. All three acceptance behaviours are tested and no removal command is printed. The card's one open question (should dirty and unmerged leave the report key) is answered by its own change 4: re-emit when a worktree's class changes, with the class in the key. Keeping them is what the code does, so record that choice in the closing note.
