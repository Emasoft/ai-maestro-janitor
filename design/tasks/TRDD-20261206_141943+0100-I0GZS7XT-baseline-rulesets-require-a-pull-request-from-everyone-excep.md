---
trdd-id: I0GZS7XT
title: Baseline rulesets require a pull request from everyone except the owner, who keeps direct push and history rewrite
column: todo
status: tasked
created: 2026-12-06T14:19:43+0100
updated: 2026-12-06T21:18:57+0100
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
approval-datetime: 2026-12-06T14:19:43+0100
relevant-rules: [39.1, 40.1]
eht: [VJUIIOQ3, 0OSNV8BU, UJB1F8NR, 7CV5MNUY, RC62XH9T, 2K9S62D5, TX003W3X, LVUMOMO3, IVY1TBDT, QQZP2L16, CARG5X6H]
---

# Baseline rulesets require a pull request from everyone except the owner, who keeps direct push and history rewrite

OWNER RULING, verbatim, 2026-12-06: 'your rules for github repos have a big fault. it is ok that PR must be enforced, but now for me. pull request must be mandatory for everybody but me. i must still be able to push at any time and even rewrite git history.' Follow-up, verbatim: 'fix the skill and the ruleset'.

This supersedes the 2026-08-13 and 2026-08-22 rulings encoded in scripts/lib/branch_protection_lib.py::require_pull_request_for, which omit the pull_request rule on an owner's own repo unless its PRRD sets require-pull-request: true. Live state checked 2026-12-06 on Emasoft/ai-maestro-janitor: baseline-pr-and-checks carries only required_status_checks (no pull_request rule); all three baseline rulesets carry bypass actor RepositoryRole 5 with bypass_mode always and current_user_can_bypass=always; history-protect has no non_fast_forward rule.

Planned change: baseline-pr-and-checks always carries the pull_request rule (required_approving_review_count 0, the 2026-08 ruling against self-approval deadlock stays), the admin always-bypass stays on all three rulesets so the owner can push directly, force-push and rewrite history; the skill text and ratified-baseline reference are corrected (the skill still says required_approving_review_count: 1). Known limit: GitHub sees every agent using the owner's gh token as the owner, so the bypass also covers those agents; only other accounts, apps and bots are forced through a PR.

## Approval log

- 2026-12-06T14:19:43+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Owner orders

2026-12-06 verbatim: 'this should be applied automatically by the janitor every time it is armed, and checked regulary to ensure it is not changed. of course, special changes can be allowed if approved by the user, and a custom branch ruleset must be created that will become the one enforced and checked against the github sertings regulary by th janitor. make sure to update the janitor plugin and publish/install the new updated version. many repos still have unprotected mains.'
2026-12-06 verbatim: 'add my last instructions to the golden requirements in the janitor prrd.md'
2026-12-06 verbatim: 'and of course write all the required TRDDs (direct and derived)'

## STATE

2026-12-06: cause of the owner block NOT confirmed. On Emasoft/ai-maestro-janitor the owner already bypasses all three rulesets. Candidates: other repos rulesets (second applier), unprotected repos, this repo local pre-push hook. Builder change waits for the read-only investigation. Only this repo live write is covered without a fleet dry run reported first. Limit: GitHub cannot tell the owner from agents using the owner gh token, so the bypass exempts those agents too. Publish: the newest explicit owner order overrides the drain-first publish gate for this release; TRDD-S6GX1DHN stays open. Derived cards to mint: arm-time apply, periodic drift check, approved custom ruleset, fleet protection of unprotected default branches, skill text fix, golden PRRD rules, release.
2026-12-06: PRRD 9ae9fc958 set require-pull-request: true, which takes effect at the next apply; no apply on any repo until the investigation reports and workflows pushing with GITHUB_TOKEN are checked. Bypass is by admin role, not person.
2026-12-06 investigation (reports_dev/sonnet-worker/20261206_142822+0100-owner-push-block.md): janitor checkout pre-push hook blocks owner manual default-branch, tag and delete pushes. Fleet: 110 active repos, 53 with no ruleset and no classic protection, 3 unreadable (403). 4 repos carry baseline-tag-protect with no bypass (agent-identity, ai-maestro, claude-plugin, code-auditor-agent); unbrowse-local blocks all tag writes. Every branch ruleset already lets the owner bypass. The maintainer plugin is a second applier with a conflicting shape. Janitor workflows do not push to the default branch.
2026-12-06: gates split. Server-side apply on this repo waits for the builder change (VJUIIOQ3) and maintainer alignment (IVY1TBDT), not for the pre-push decision (QQZP2L16). No janitor workflow pushes to the default branch.
2026-12-06 ~14:35: the heartbeat guard (guard_mode_enabled true) applied baseline-pr-and-checks on Emasoft/ai-maestro-janitor because PRRD require-pull-request: true was committed. Live read: rules required_status_checks + pull_request(approvals 0), bypass RepositoryRole 5 always, current_user_can_bypass always. The earlier line saying the server apply waits for VJUIIOQ3 and IVY1TBDT no longer holds for this repo. Correction: the workflow check found no git push by search; four workflows were not read in full at that time.

## Findings

The live setting require_extra_approval_for_unattributed_changes is harmless here: GitHub's API schema says it adds one approval to Copilot pull requests only if the required approval count is above zero, and the baseline count is 0.
