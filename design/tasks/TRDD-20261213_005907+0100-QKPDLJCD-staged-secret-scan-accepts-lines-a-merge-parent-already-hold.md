---
trdd-id: QKPDLJCD
title: Staged secret scan accepts lines a merge parent already holds (GitHub issue 430)
column: testing
status: tasked
created: 2026-12-13T00:59:07+0100
updated: 2026-12-17T12:39:56+0100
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
approval-datetime: 2026-12-13T00:59:07+0100
implementation-commits: [3ba4ad813]
---

# Staged secret scan accepts lines a merge parent already holds (GitHub issue 430)

GitHub issue 430: a merge commit was refused by the staged secret scan for lines already committed on the merged-in parent. Fix in commit 3ba4ad813 (local, unpushed, unreleased): during a merge in progress the scan also reads the same path in each MERGE_HEAD parent; a line there counts as pre-existing. A line in neither side is still reported; an unreadable parent adds no lines. Tests: tests/test_staged_secret_scan_merge.py, 4 passed 2026-12-13; ruff clean; UBS no critical (2 warnings: subprocess without timeout in the test helper, lines 54 and 65). Open: (1) mutation check that test (a) fails when the fix is removed; (2) the two UBS warnings; (3) range scan of the finished merge commit is TRDD-PA4MNRQR. Decision to confirm with the owner: the exemption accepts a line held by ANY merge parent, including a parent that exists only on a local unpushed branch; the issue also offered a stricter variant (parents reachable from a remote-tracking ref or tag). The accepted choice matches the existing exemption for HEAD blobs, which is also local; the stricter variant is the fallback if the owner wants it.

## Approval log

- 2026-12-13T00:59:07+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Verification

2026-12-17: mutation check ran on the live tree via a worker: with merge_parents replaced by () in scan_index, test_flagged_line_held_only_by_the_merged_in_parent_is_not_reported failed (1 failed, 3 passed); after restore the file is byte-identical to the saved original, git diff --stat is empty and 4 passed. Scope: this shows test (a) detects removal of the merge-parent use; octopus-merge and corrupted-blob paths are covered only by their own tests (c, d). Open: two UBS warnings, subprocess.run without timeout at lines 54 and 65 of tests/test_staged_secret_scan_merge.py. Next mutation checks run on a copy, and the worker re-reads load before its test run.
