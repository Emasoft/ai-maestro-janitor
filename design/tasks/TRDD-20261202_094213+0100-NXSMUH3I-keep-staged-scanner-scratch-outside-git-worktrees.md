---
trdd-id: NXSMUH3I
title: Keep staged scanner scratch outside Git worktrees
column: todo
status: tasked
created: 2026-12-02T09:42:13+0100
updated: 2026-12-03T05:15:41+0100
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
- [ ] Allocate private scratch through a validated canonical root outside any checkout. Validate before copying staged bytes and use that same path for the scanner.
- [ ] A safe fallback handles an unsafe configured location. No suitable location blocks before copying with a path-free diagnostic. Cleanup and findings validation stay intact.
- [ ] Verify with isolated synthetic fixtures for symlink aliases, linked-worktree marker files and indeterminate roots. Record exact test evidence. No changes to another checkout or release state.

## Approval log

- 2026-12-02T09:42:13+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## STATE
NEXT ACTION: implement done and committed (33f93293b); move the card to complete after the pre-push suite run.
Scratch dir now vets each temp base (strict resolve, .git on every ancestor rejected incl. linked-worktree marker and dangling link, indeterminate rejected, never cwd), re-vets before mkdtemp, rechecks the allocation, and fails closed with ScannerError before copying bytes. Verified: 31 passed (tests/test_staged_secret_scan.py), ruff clean; the re-vet test fails without the re-vet.

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-12-03
