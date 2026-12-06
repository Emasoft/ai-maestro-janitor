---
trdd-id: CARG5X6H
title: Delete dead undetermined and drop branches left by the unconditional PR rule
column: todo
status: tasked
created: 2026-12-06T14:52:35+0100
updated: 2026-12-06T20:43:55+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: refactor
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-06T14:52:35+0100
parent-trdd: I0GZS7XT
relevant-rules: [39.1, 40.1]
derived: true
---

# Delete dead undetermined and drop branches left by the unconditional PR rule

Derived from TRDD-I0GZS7XT after PRRD G39.1 made require_pull_request_tristate always True. Leftovers: (1) scripts/detectors/fleet-github-config.py keeps undetermined/drop branches that can no longer run; the new test docstring marks them Follow-up delete. (2) The _ADMIN_REPOSITORY_ROLE_ID comment in scripts/lib/branch_protection_lib.py should say the role-5 bypass is what exempts the owner under G39.1. (3) tests/test_fleet_github_config_detector.py near test_no_pr_review_is_raised_even_when_the_repos_own_prrd_says_false lacks a second blank line before the next def. Done when the dead branches are removed with their tests updated, the comment is current, ruff and UBS pass.

## Approval log

- 2026-12-06T14:52:35+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Additional leftovers

(4) scripts/guard/branch_protection_apply.py:364 else-branch pr_note "no pull_request rule (single-party repo — see require_pull_request_for)" can no longer run; delete it or replace the wording. (5) Rename tests test_standalone_omits_the_pull_request_rule to test_explicit_false_omits_the_pull_request_rule (the standalone concept is superseded).
(6) From the review of 244f6365b: scripts/lib/github_config_audit.py RepoFacts.pr_review_expected still defaults to False, pinned by a test, so hand-built facts are compared against a payload without the pull_request rule. No live repo is affected because the gatherer always passes True. Decide whether the default should follow G39.1. (7) Comments in github_config_audit.py and in tests/test_branch_protection_guard.py still state the conditional PR rule as current.
