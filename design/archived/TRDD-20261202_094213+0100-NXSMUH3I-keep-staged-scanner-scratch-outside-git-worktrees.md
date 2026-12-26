---
trdd-id: NXSMUH3I
title: Keep staged scanner scratch outside Git worktrees
column: complete
status: archived
created: 2026-12-02T09:42:13+0100
updated: 2026-12-26T06:23:37+0100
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
approval-datetime: 2026-12-02T09:42:13+0100
relevant-rules: [28.1, 34.1, 35.1]
implementation-commits: [33f93293b]
---

# Keep staged scanner scratch outside Git worktrees

## Evidence
`staged_secret_scan.py::_scan_tree` can mirror index bytes under an inherited temporary directory inside a Git worktree before `scan.ts` rejects the findings path. Keep the existing refusal and do not print staged data, scanner output or private paths. PRRD G28.1 requires effective commit scanning, PRRD G34.1 requires issue tracking, and PRRD G35.1 preserves repository-owner control.

## Acceptance
- [x] Allocate private scratch through a validated canonical root outside any checkout. Validate before copying staged bytes and use that same path for the scanner.
- [x] A safe fallback handles an unsafe configured location. No suitable location blocks before copying with a path-free diagnostic. Cleanup and findings validation stay intact.
- [x] Verify with isolated synthetic fixtures for symlink aliases, linked-worktree marker files and indeterminate roots. Record exact test evidence. No changes to another checkout or release state.

## Approval log

- 2026-12-02T09:42:13+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:23:37+0100 — COMPLETE by main-agent@ai-maestro-janitor. Scratch space is now vetted to be outside any checkout before staged bytes are copied, and the fix is released. Board review of 2026-12-26, confirmed by a second agent..

## STATE
NEXT ACTION: implement done and committed (33f93293b); move the card to complete after the pre-push suite run.
Scratch dir now vets each temp base (strict resolve, .git on every ancestor rejected incl. linked-worktree marker and dangling link, indeterminate rejected, never cwd), re-vets before mkdtemp, rechecks the allocation, and fails closed with ScannerError before copying bytes. Verified: 31 passed (tests/test_staged_secret_scan.py), ruff clean; the re-vet test fails without the re-vet.

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-12-03

## Closing evidence 2026-12-26

A validated canonical root outside any checkout is chosen before copying and used by the scanner: `_scan_tree` calls `_scratch_dir` before `_mirror` and `_run_scanner`.
An unsafe location falls back, and with none it raises a path-free ScannerError before copying, then cleans up: test_only_unsafe_temp_bases_fail_before_mirroring_or_scanning.
Fixtures cover symlink aliases, linked-worktree marker files and indeterminate roots: tests/test_staged_secret_scan.py, including test_outside_worktree_rejects_unreadable_ancestor_marker and test_a_temp_base_below_a_linked_worktree_reached_by_an_alias_falls_back_and_leaves_the_checkout_untouched.
Second agent, by reading only, no tests run by it: Checked and found no gap. 33f93293b is in v3.13.4 and staged_secret_scan.py is unchanged on X since then. _scan_tree calls _scratch_dir before _mirror and _run_scanner, and uses that one directory for the tree and the findings file. _scratch_dir vets each base (strict resolve, .git lstat on every ancestor, unreadable means rejected, no cwd), re-vets before and after mkdtemp, and raises a path-free ScannerError when no base is safe; cleanup is in a finally. The tests cover directory, file and dangling-link markers, aliases, an unreadable ancestor, fallback, fail-before-copy and the re-vet. The card records its test evidence and names no open point. I did not run the tests.
