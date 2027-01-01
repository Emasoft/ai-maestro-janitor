---
trdd-id: I0CU257A
title: release wrapper script runs the publish chores with fixed parameters and is named in CLAUDE.md
column: testing
status: tasked
created: 2026-11-29T20:03:48+0100
updated: 2027-01-01T18:23:11+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: infra
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-29T20:03:48+0100
---

# release wrapper script runs the publish chores with fixed parameters and is named in CLAUDE.md

Owner order, 2026-11-29 (verbatim): "write a script to execute those chores, so next time you won't forget parameters. and report the script name in the claude.md file of the project." Implemented on the worktree branch fix/issues-380-388 as scripts/release_guarded.py with tests/test_release_guarded.py: it checks the branch and a clean tree, runs uv sync --extra dev --locked, checks the git identity, scans the unpushed commits for home paths and the local leak patterns (hits printed by index, never by text), waits for the host load to fall, re-checks the pinned commit, then runs scripts/publish.py --<bump> through uv run --extra dev; --dry-run stops before the publish. CLAUDE.md names it in the Commands and Working-rules bullets, and git-hooks/pre-push runs the gate with --extra dev.

## Approval log

- 2026-11-29T20:03:48+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-26, main-agent@ai-maestro-janitor: copied from the unmerged branch fix/issues-380-388. The script and its test exist only there (commit 1a0c0b9b2) and were never released, so the column testing was not true here. Since then releases were run by a private script outside the repository. The branch version expects the branch main and measures the load average; today a release starts from a linked worktree, waits for the share of busy cores and needs a passed preflight of the same commit. Bring those points into it, then name it in CLAUDE.md as ordered.
- 2026-12-26T21:20:12+0100 — column → todo by main-agent@ai-maestro-janitor. the script was never merged, so there is nothing to test yet
- 2027-01-01T18:23:02+0100 by main-agent@ai-maestro-janitor: merged into feat/issues-next (133adfcfe) and brought up to date: any branch that holds all of origin/main, a linked worktree included; the private patterns of the main checkout; the CPU limit of 70% instead of the load average; 60% of the cores for the test run. The passed preflight of the same commit, asked for above, is NOT added: publish.py runs it itself as step 4b. A real dry run from the worktree passed (exit 0, 12 warnings, 0 blocking hits). The bug scanner's 4 criticals were read: argument lists with fixed programs and no shell, false positives. 3.13.6 still goes out with the private script; the first release with this one is the release after it.
- 2027-01-01T18:23:11+0100 — column → testing by main-agent@ai-maestro-janitor. written and merged, waits for its tests and a first release

## Acceptance

- [x] A script runs the release chores with fixed parameters: scripts/release_guarded.py, real dry run passed on 2027-01-01
- [x] CLAUDE.md names it, in Commands and in Working rules
- [ ] tests/test_release_guarded.py and tests/test_pre_push_python_floor.py pass
- [ ] One real release was started with it
