---
trdd-id: DZCFY7X3
title: The installed shield gate does not scan merges without conflicts, cherry-picks or no-verify commits
column: todo
status: tasked
created: 2027-01-01T17:55:13+0100
updated: 2027-01-01T18:43:32+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: security
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2027-01-01T17:55:13+0100
---

# The installed shield gate does not scan merges without conflicts, cherry-picks or no-verify commits

GitHub issue janitor#470 (2026-12-27). The gate that the janitor installs in other projects is a `pre-commit` hook only. Git does not run that hook for a merge without conflicts, so what such a merge brings in is committed with no secret scan.

## Facts, measured 2027-01-01 with git 2.98.0 in scratch repositories with marker hooks

- Merge without conflicts: git runs pre-merge-commit, then prepare-commit-msg. With only a pre-commit hook installed nothing runs and the merge commit is made. The issue is right.
- Merge with a conflict: pre-commit and prepare-commit-msg run at the commit that ends it.
- Cherry-pick and `commit --no-verify`: only prepare-commit-msg runs. So these two pass the installed gate unscanned as well.
- Fast-forward merge: none of the three marker hooks runs. Only a scan at push time can see those commits.
- In pre-merge-commit the file MERGE_HEAD does not exist yet. In prepare-commit-msg it does, and the second argument is `merge`.
- A prepare-commit-msg hook that fails stops the merge: exit code 1, no commit, the merged files stay staged.

## Why not the fix that the issue suggests

The scan lets a line pass when a published merge parent already holds it (janitor#430, scripts/lib/staged_secret_scan.py `_merge_parents`). It learns the parents from MERGE_HEAD. In pre-merge-commit that file is absent, so every such line would count as new and a normal merge from the main branch would be refused. That is the fault of issue 430 again.

## Design

- The installer writes a second hook, prepare-commit-msg, that runs the secret scan. The secret scan moves there from pre-commit, so each commit is scanned once. This repository works that way already (git-hooks/prepare-commit-msg, decision on TRDD-FNPDFZWU, increment 2b).
- UBS stays in pre-commit, so it does not run on a merge without conflicts: a merge must not be refused for old findings in code of the other branch. The reply on the issue says so.
- Chaining, uninstall, status and the tracked hooks folder follow the rules of the present pre-commit hook, for both files. The chained hook gets the three arguments that git passes. A gate with only one of the two files is reported as incomplete, and `ensure` completes it: that is how existing installations are upgraded.
- Cost to state in the changelog: `--no-verify` no longer skips the secret scan.

## Acceptance

- [ ] Real repository, hook installed: a merge without conflicts that brings in a made-up secret from an unpublished branch is refused, and the merge can be finished after the secret is taken out
- [ ] The same line from a published branch: the merge goes through
- [ ] Cherry-pick and `--no-verify` with a made-up secret: refused
- [ ] A plain commit is scanned once, not twice
- [ ] An existing prepare-commit-msg of the project still runs, with its arguments, and its exit code counts; uninstall puts it back byte for byte
- [ ] An installation with pre-commit only is reported as incomplete by `status` and completed by `ensure`
- [ ] Each test fails when its part is taken out
- [ ] Issue 470 is answered after the release
- [ ] Cherry-pick of a line that a published branch already holds: decided and tested. MERGE_HEAD is absent there, so as designed the scan would refuse it. My choice: read CHERRY_PICK_HEAD and let the line pass when that commit is published

## Approval log

- 2027-01-01T17:55:13+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2027-01-01T18:01:03+0100 by main-agent@ai-maestro-janitor: that --no-verify stops skipping the secret scan is the agent's choice, not an owner order; the owner may veto it before this is built. That a scan in pre-merge-commit refuses already published flagged lines comes from reading the code and the missing MERGE_HEAD; the real scan was not run from that hook.
- 2027-01-01T18:43:27+0100 by main-agent@ai-maestro-janitor: written on feat/issues-next, NOT tested yet (tests/test_shield_hook.py, tests/test_precommit_gate_check.py). Changed from the design above: the pre-commit KEEPS its secret scan, otherwise every installed gate would lose it at the plugin update until its second hook arrives; it leaves a note of what it scanned and the second hook skips only that.
