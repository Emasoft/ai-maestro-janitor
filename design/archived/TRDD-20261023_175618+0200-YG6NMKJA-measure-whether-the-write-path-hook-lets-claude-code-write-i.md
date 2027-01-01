---
trdd-id: YG6NMKJA
title: Measure whether the write-path hook lets Claude Code write its own notes into the flat memory folder
column: complete
status: archived
created: 2026-10-23T17:56:18+0200
updated: 2026-12-26T23:10:02+0100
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
approval-datetime: 2026-10-23T17:56:18+0200
relevant-rules: [13, 14, 16]
spec: wikimem-layout-spec.md 0.2.8
---

# Measure whether the write-path hook lets Claude Code write its own notes into the flat memory folder

Spec: design/specs/wikimem-layout-spec.md 0.2.8 (draft). VERIFY-9 restated: The hook blocks hand edits (F10); its behaviour for the harness's own notes written into the flat memory folder is unmeasured. Blocks: WL-1, WL-20 and the harvest card. Done when: the measurement is recorded as a fact in the spec's WL-FACT section with its evidence.

## Approval log

- 2026-10-23T17:56:18+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T23:10:02+0100 — COMPLETE by main-agent@ai-maestro-janitor. measured, recorded as F26.

## Acceptance

- [x] Measured on 2026-11-06, recorded as fact F26 (0e7cc1571): the hook refuses such notes. WL-20 now says that this needs a change of the hook, decided on TRDD-4Y57JK9J
