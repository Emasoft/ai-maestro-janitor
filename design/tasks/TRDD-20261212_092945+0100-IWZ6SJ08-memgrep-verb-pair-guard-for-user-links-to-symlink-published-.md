---
trdd-id: IWZ6SJ08
title: memgrep verb pair guard for USER links to symlink-published PROJECT pages
column: todo
status: tasked
created: 2026-12-12T09:29:45+0100
updated: 2026-12-12T09:29:45+0100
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
approval-datetime: 2026-12-12T09:29:45+0100
---

# memgrep verb pair guard for USER links to symlink-published PROJECT pages

Issue 436 follow-up (TRDD-RL1VJ5FP): lint and the write gate accept a USER link to a published PROJECT page, but guard_downward_cross_scope (reference, split, merge, migrate) still refuses that pair. Decide per verb. HYPOTHESIS from the advisor, not yet checked in mem_merge.rs and mem_split.rs: reference may allow it; merge and split move content and must stay refused or need an owner decision. Test each verb. Also settle the WM-NOTE-10 back-link question and whether the exemption needs publish-globally: true on the target.

## Approval log

- 2026-12-12T09:29:45+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
