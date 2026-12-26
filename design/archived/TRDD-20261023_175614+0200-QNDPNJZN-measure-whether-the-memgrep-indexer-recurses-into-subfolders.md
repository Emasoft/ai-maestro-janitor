---
trdd-id: QNDPNJZN
title: Measure whether the memgrep indexer recurses into subfolders
column: complete
status: archived
created: 2026-10-23T17:56:14+0200
updated: 2026-12-26T23:09:51+0100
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
approval-datetime: 2026-10-23T17:56:14+0200
relevant-rules: [13, 14, 17, 19]
spec: wikimem-layout-spec.md 0.2.8
---

# Measure whether the memgrep indexer recurses into subfolders

Spec: design/specs/wikimem-layout-spec.md 0.2.8 (draft). VERIFY-5 restated: No directory walk was located in index.rs. Determine from code and a run whether pages in subfolders of a scope root are indexed today. Blocks: WL-7 and the scope field and discovery card. Done when: the measurement is recorded as a fact in the spec's WL-FACT section with its evidence.

## Approval log

- 2026-10-23T17:56:14+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T23:09:51+0100 — COMPLETE by main-agent@ai-maestro-janitor. measured, recorded as F25.

## Acceptance

- [x] Measured by code and by a run, recorded as fact F25 (0e7cc1571): pages in subfolders are indexed at any depth, except hidden, ignored, user-mem and .maint-staging folders
