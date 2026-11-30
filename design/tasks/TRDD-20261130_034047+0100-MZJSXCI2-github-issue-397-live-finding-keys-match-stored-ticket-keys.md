---
trdd-id: MZJSXCI2
title: GitHub issue 397 live finding keys match stored ticket keys
column: todo
status: tasked
created: 2026-11-30T03:40:47+0100
updated: 2026-11-30T11:14:59+0100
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
approval-datetime: 2026-11-30T03:40:47+0100
relevant-rules: [34.1]
implementation-commits: [a151c92a8b0d428888f8902a8a4d00954170e1a5]
---

# GitHub issue 397 live finding keys match stored ticket keys

Fix GitHub issue https://github.com/Emasoft/ai-maestro-janitor/issues/397: normalize live memory-corpus dedupe keys using the same 200-character persisted representation so reproducing findings stay open without opening duplicate tickets. This card tracks the issue under PRRD G34.1.

## Approval log

- 2026-11-30T03:40:47+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Implementation and release

- The local fix is a151c92a8b0d428888f8902a8a4d00954170e1a5. This commit is not in v3.11.1. Verify delivery in a release before closing GitHub issue 397.
