---
trdd-id: GYH0NOVN
title: memgrep has no way to remove a two-way link that still works
column: todo
status: tasked
created: 2026-12-23T11:21:38+0100
updated: 2026-12-23T11:21:38+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-23T11:21:38+0100
---

# memgrep has no way to remove a two-way link that still works

From the next release on, the write gate of memgrep refuses a write that drops a link from a link section when the target page still exists (janitor#358). That stops the cheap way to silence a finding, but it also stops a correct repair: a link that is wrong and still works can no longer be removed by any verb.

Known limits of the gate that belong here: merge-mem-topic is exempt for its source page; only links inside link sections are protected; no test moves or splits a page that has link sections.

## Acceptance

- [ ] A verb or flag removes one named link on both pages in one write and records the reason as a lesson
- [ ] The refusal text of the gate names that verb
- [ ] A test splits and a test migrates a page with link sections, and no link is lost

## Approval log

- 2026-12-23T11:21:38+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
