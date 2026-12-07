---
trdd-id: 4QGSYX35
title: pages written outside memgrep lack ocd and lmd and re-file LEDGER-001 each batch
column: todo
status: tasked
created: 2026-12-07T12:37:00+0100
updated: 2026-12-07T12:37:00+0100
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
approval-datetime: 2026-12-07T12:37:00+0100
---

# pages written outside memgrep lack ocd and lmd and re-file LEDGER-001 each batch

GitHub issue Emasoft/ai-maestro-janitor#422. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: Harness-format LOCAL pages (name, description, metadata type) lack ocd, lmd and the notes section. memgrep lint --apply-fixes adds only the notes section. Fix: the safe fixer derives ocd and lmd from git or file times (WMPAGE-001/002), and the ledger stops re-filing LEDGER-001 for the same condition (see #415).

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:37:00+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
