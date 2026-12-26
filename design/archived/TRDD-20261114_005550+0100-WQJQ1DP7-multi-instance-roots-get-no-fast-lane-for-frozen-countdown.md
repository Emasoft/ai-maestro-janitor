---
trdd-id: WQJQ1DP7
title: Multi-instance roots get no fast lane for frozen countdown
column: complete
status: archived
created: 2026-11-14T00:55:50+0100
updated: 2026-12-26T08:18:14+0100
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
approval-datetime: 2026-11-14T00:55:50+0100
parent-trdd: RJJGXPIK
derived: false
---

# Multi-instance roots get no fast lane for frozen countdown

## Why

RJJGXPIK follow-up. The fast lane requires a single-instance root. A root with several claude instances never gets the fast lane, so a frozen retry countdown there waits for the slow bar.

## Done when

A test with two claude instances on one project root and a frozen countdown in one of them asserts the frozen instance is diagnosed on the fast-lane bar (100 s), red on the current code.
First: state, from the code and its comments, whether keeping multi-instance roots off the fast lane is deliberate (one transcript anchor cannot tell which instance's turn is in flight). If deliberate, record why and close this card; otherwise the owner decides, and the test above applies only if the answer is yes.

## Approval log

- 2026-11-14T00:55:50+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T08:18:14+0100 — COMPLETE by main-agent@ai-maestro-janitor. keeping shared folders off the fast lane is deliberate and the reason is recorded.

## Closing evidence 2026-12-26

Deliberate, read in scripts/lib/fleet_scan.py gather_fleet, rule (b): the transcript belongs to the project folder, the pane to one instance. With two instances in a folder, a quiet session in the middle of a turn would make an idle one with an old retry banner look wedged, and it would get ESC and resume. So a shared folder is judged by the slow lane only.

## Acceptance

- [x] stated from the code and its comments whether keeping shared folders off the fast lane is deliberate: it is, reason above
- [x] the test for the other answer is not needed, because the behaviour stays
