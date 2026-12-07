---
trdd-id: K1AIYC3I
title: FLEET-AWAITING-DISMISS becomes a ticket though only a human can act
column: todo
status: tasked
created: 2026-12-07T12:36:56+0100
updated: 2026-12-07T12:36:56+0100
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
approval-datetime: 2026-12-07T12:36:56+0100
---

# FLEET-AWAITING-DISMISS becomes a ticket though only a human can act

GitHub issue Emasoft/ai-maestro-janitor#404. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/detectors/ledger-to-card.py:97 add FLEET-AWAITING-DISMISS to _HUMAN_ONLY_CODES; daemon.py near 2305-2315 writes actor human; reword ESC sent not verified (pane_policy.py:520-530 observed unverified).

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:56+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
