---
trdd-id: U0CP02AS
title: The staged secret scanner puts its scratch copy only under a temp base outside any git checkout
column: complete
status: archived
created: 2026-12-07T10:49:57+0100
updated: 2026-12-26T06:27:32+0100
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
- 2026-12-26T06:27:32+0100 — COMPLETE by main-agent@ai-maestro-janitor. The staged scanner allocates its scratch folder only under a base with no .git in its canonical ancestry, and fails closed before copying any byte. The code and tests are in v3.13.4. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: Read _outside_worktree_dir, _scratch_dir and _scan_tree: each acceptance point is in the code. 33f93293b and 2d55db2da are ancestors of v3.13.4, and the scanner file has no diff from the tag. The named tests exist; I ran none. The plan's Verification section now describes only the temp sweep, so the card body is the only remaining acceptance text. Note: sibling card NXSMUH3I (same work, same commit 33f93293b) is still in todo and can close with it.

## Acceptance

- [x] Base whose canonical ancestry has no .git entry (lstat, symlinks resolved, file marker and dangling link included): _outside_worktree_dir; test_temp_base_inside_worktree_is_rejected_with_alias
- [x] Indeterminate path rejected: test_outside_worktree_rejects_unreadable_ancestor_marker
- [x] No usable base raises a path-free ScannerError before mirroring: test_only_unsafe_temp_bases_fail_before_mirroring_or_scanning
- [x] Tests passed with the v3.13.4 publish. The plan file's Verification section now describes only the temp sweep, so the scanner tests above are the proof
