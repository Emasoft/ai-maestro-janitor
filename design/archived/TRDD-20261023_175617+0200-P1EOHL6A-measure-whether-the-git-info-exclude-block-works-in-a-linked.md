---
trdd-id: P1EOHL6A
title: Measure whether the git info exclude block works in a linked worktree
column: complete
status: archived
created: 2026-10-23T17:56:17+0200
updated: 2026-12-26T23:09:38+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: spike
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-10-23T17:56:17+0200
relevant-rules: [13, 14, 18]
spec: wikimem-layout-spec.md 0.2.8
---

# Measure whether the git info exclude block works in a linked worktree

Spec: design/specs/wikimem-layout-spec.md 0.2.8 (draft). VERIFY-8 restated: F13 was measured in a plain repository only. In a linked worktree .git is a file; test whether the managed exclude block keeps a named local page out of git and git check-ignore reports it. Blocks: WL-12 and the local pages in tracked trees card. Done when: the measurement is recorded as a fact in the spec's WL-FACT section with its evidence.

## Approval log

- 2026-10-23T17:56:17+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T23:09:38+0100 — COMPLETE by main-agent@ai-maestro-janitor. measured, recorded as F24.

## Acceptance

- [x] Measured and recorded as fact F24 in design/specs/wikimem-layout-spec.md (0e7cc1571): a line in the main repository's exclude file works in a linked worktree; WL-12 follows it
