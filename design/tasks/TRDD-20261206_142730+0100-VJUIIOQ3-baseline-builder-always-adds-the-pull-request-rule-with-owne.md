---
trdd-id: VJUIIOQ3
title: Baseline builder always adds the pull_request rule with owner admin bypass
column: ai_review
status: tasked
created: 2026-12-06T14:27:30+0100
updated: 2026-12-06T15:00:02+0100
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
implementation-commits: [244f6365b]
---

# Baseline builder always adds the pull_request rule with owner admin bypass

Derived from TRDD-I0GZS7XT (PRRD G39.1). baseline-pr-and-checks always carries pull_request (required_approving_review_count 0); admin RepositoryRole 5 always-bypass kept on all three rulesets; no non_fast_forward. Replace require_pull_request_for gating; update drift, tristate and config-fix consumers and tests. Gate: the read-only investigation report (second applier, pre-push hook, GITHUB_TOKEN workflows) first.

## Approval log

- 2026-12-06T14:27:30+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
