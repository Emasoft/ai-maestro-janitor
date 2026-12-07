---
trdd-id: 14EMVE6Y
title: ledger-to-card counts rows of one sweep as several observations
column: todo
status: tasked
created: 2026-12-07T12:36:46+0100
updated: 2026-12-07T12:36:46+0100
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
approval-datetime: 2026-12-07T12:36:46+0100
---

# ledger-to-card counts rows of one sweep as several observations

GitHub issue Emasoft/ai-maestro-janitor#415. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/detectors/ledger-to-card.py near :213: count distinct ts (one sweep is one observation), not len(counted).

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:46+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
