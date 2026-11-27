---
trdd-id: A892GZLP
title: The repo gitignore hides reports which the reports-and-memory rule says are git-tracked
column: todo
status: tasked
created: 2026-11-27T02:26:04+0100
updated: 2026-11-27T02:26:04+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: infra
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-27T02:26:04+0100
---

# The repo gitignore hides reports which the reports-and-memory rule says are git-tracked

Found 2026-11-27: .gitignore line 125 is `/reports/`. The user rule reports-and-memory says reports/ is git-tracked (final reports, sanitized with sanitize-reports before commit) and only reports_dev/ is gitignored. Worker final reports written under reports/ are therefore silently untracked. To do: check git log -S for why /reports/ was added; if no project decision overrides the rule, remove the line, audit what is under reports/ for private content, move private items to reports_dev/, sanitize the rest, and track them. Related: TRDD-JM1U649N decision 8 (repo config is main-agent TRDD work, not a ticket).

## Approval log

- 2026-11-27T02:26:04+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
