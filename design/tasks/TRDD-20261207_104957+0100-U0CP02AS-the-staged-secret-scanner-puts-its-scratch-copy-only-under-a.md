---
trdd-id: U0CP02AS
title: The staged secret scanner puts its scratch copy only under a temp base outside any git checkout
column: todo
status: tasked
created: 2026-12-07T10:49:57+0100
updated: 2026-12-07T10:49:57+0100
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
approval-datetime: 2026-12-07T10:49:57+0100
---

# The staged secret scanner puts its scratch copy only under a temp base outside any git checkout

From the session plan (2026-12-07, ~/.claude/plans/reflective-knitting-volcano-of-3b31a48a-21fd-4335-90d8-874e91737c33.md, section Implementation item 2): scripts/lib/staged_secret_scan.py::_scan_tree can mirror staged source blobs into a temp folder that resolves inside a worktree before the scanner refuses its findings destination. Fix: choose an absolute temp base whose canonical ancestry has no .git entry (lstat, symlinks resolved, linked-worktree marker and dangling links included), reject an indeterminate path, allocate a private per-run dir through it and use that validated path for mirroring and scanner arguments; no usable base raises ScannerError with a fixed path-free message before any byte is copied. Done when the tests of the plan's Verification section pass.

## Approval log

- 2026-12-07T10:49:57+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
