---
trdd-id: I934Q2AP
title: memory edit verify rejects harvest edits that only rewrap lines
column: todo
status: tasked
created: 2026-12-07T12:36:57+0100
updated: 2026-12-07T12:36:57+0100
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
approval-datetime: 2026-12-07T12:36:57+0100
---

# memory edit verify rejects harvest edits that only rewrap lines

GitHub issue Emasoft/ai-maestro-janitor#403. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/lib/memory_edit_verify.py:364-376 _substantive_body_lines and :591-619 mirror_preservation_ok: normalize wrapping; harvest needs an in-place verb or a distinct mirror name. Nearest TRDD-4G1RJWKK.

## Acceptance
- [ ] the fix lands with a regression test
- [ ] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:57+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
