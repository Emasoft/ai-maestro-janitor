---
trdd-id: 2K9S62D5
title: janitor-branch-protection-setup skill and ratified-baseline reference match the owner-only bypass
column: blocked
status: tasked
created: 2026-12-06T14:27:33+0100
updated: 2026-12-22T20:01:07+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: docs
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-06T14:27:33+0100
parent-trdd: I0GZS7XT
relevant-rules: [39.1, 40.1]
derived: true
implementation-commits: [244f6365b, 509a6d411]
blocked-by: [UJB1F8NR, RC62XH9T]
pre-block-column: ai_review
blocker-probe: trddgrep --porcelain show UJB1F8NR; trddgrep --porcelain show RC62XH9T
blocker-holds-if: match:\t(backburner|approval|design|design_ai_review|design_human_review|todo|verify_assumptions|plan|dispatch|dev|testing|ai_review|human_review|blocked|failed|proposal|planned)\t
blocker-probe-canary: match:\tRC62XH9T\t
---

# janitor-branch-protection-setup skill and ratified-baseline reference match the owner-only bypass

Derived from TRDD-I0GZS7XT (PRRD G39.1). Fix SKILL.md (still says required_approving_review_count 1) and references/ratified-baseline.md: PR mandatory for all except the admin bypass, force-push and history rewrite allowed for the owner, applied at arm, drift-checked, custom ruleset path.

## Approval log

- 2026-12-06T14:27:33+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Review findings

Review of 244f6365b: the review count, PR rule and owner bypass text are done. Still missing from SKILL.md and ratified-baseline.md: apply at arm, drift check, and the approved custom ruleset path. Write that text when TRDD-0OSNV8BU, TRDD-UJB1F8NR and TRDD-RC62XH9T land. Also stale and older than the commit: "two-ruleset baseline", "PATCHed" (the code uses PUT), and the empty required_status_checks wording.
2026-12-22: the stale wording (two-ruleset, PATCHed, empty required_status_checks, checks read from live CI runs) is fixed in 509a6d411, and TRDD-0OSNV8BU has landed. Left: the text on apply at arm, drift check and the approved custom ruleset, which waits for TRDD-UJB1F8NR and TRDD-RC62XH9T.
