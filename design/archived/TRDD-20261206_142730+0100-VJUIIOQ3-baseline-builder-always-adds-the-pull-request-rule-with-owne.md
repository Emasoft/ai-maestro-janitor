---
trdd-id: VJUIIOQ3
title: Baseline builder always adds the pull_request rule with owner admin bypass
column: complete
status: archived
created: 2026-12-06T14:27:30+0100
updated: 2026-12-22T19:54:23+0100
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
approval-datetime: 2026-12-06T14:27:30+0100
parent-trdd: I0GZS7XT
relevant-rules: [39.1, 40.1]
derived: true
implementation-commits: [244f6365b, 509a6d411]
---

# Baseline builder always adds the pull_request rule with owner admin bypass

Derived from TRDD-I0GZS7XT (PRRD G39.1). baseline-pr-and-checks always carries pull_request (required_approving_review_count 0); admin RepositoryRole 5 always-bypass kept on all three rulesets; no non_fast_forward. Replace require_pull_request_for gating; update drift, tristate and config-fix consumers and tests. Gate: the read-only investigation report (second applier, pre-push hook, GITHUB_TOKEN workflows) first.

## Approval log

- 2026-12-06T14:27:30+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-22 review: baseline-pr-and-checks always carries pull_request with 0 approvals; the RepositoryRole 5 always-bypass is on all three rulesets; no non_fast_forward; every applier, drift and audit caller gets True from require_pull_request_for. Live read of this repository's three rulesets matches. The full Python suite passed on this code in later release runs (19097 passed in the last one). Found and fixed in 509a6d411: README, two skills and the guard option text described the old baseline, and plugin.json showed the guard as off by default while the code has it on. Dead branches stay with TRDD-CARG5X6H. The docs fix itself has not been through the suite yet; the next release run does that.
- 2026-12-22T19:54:23+0100 — COMPLETE by main-agent@ai-maestro-janitor. review done, code and live rulesets match PRRD G39.1.

## Acceptance checklist

- [x] baseline-pr-and-checks always carries pull_request with required_approving_review_count 0 (branch_protection_lib.py, live ruleset read)
- [x] the RepositoryRole 5 always-bypass is on all three rulesets (code and live rulesets)
- [x] no non_fast_forward rule in any of the three (code and live rulesets)
- [x] require_pull_request_for no longer depends on the repo; drift, tristate and config-fix consumers use it (all callers read)
- [x] tests updated and passing (full suite in later release runs)
- [x] the read-only investigation was done first (recorded on TRDD-I0GZS7XT)
