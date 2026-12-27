---
trdd-id: L25PQ3HJ
title: Measure cost and behaviour of committing the USER root on every write
column: complete
status: archived
created: 2026-10-23T17:56:15+0200
updated: 2026-12-27T12:05:59+0100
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
approval-datetime: 2026-10-23T17:56:15+0200
relevant-rules: [13, 14, 19]
spec: wikimem-layout-spec.md 0.2.8
---

# Measure cost and behaviour of committing the USER root on every write

Spec: design/specs/wikimem-layout-spec.md 0.2.8 (draft). VERIFY-6 restated: Measure time per commit, how git stores the publish-globally symlinks, and concurrency with the write gate when the USER root is a git repository. Blocks: WL-19 and the USER git versioning card. Done when: the measurement is recorded as a fact in the spec's WL-FACT section with its evidence.

## Approval log

- 2026-10-23T17:56:15+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-27T12:05:59+0100 — COMPLETE by main-agent@ai-maestro-janitor. recorded as F28; WL-19 and VERIFY-6 updated.

## Acceptance

- [x] The measurement is fact F28 in design/specs/wikimem-layout-spec.md 0.3.2, with what was not tried: memgrep itself did not commit, a script did.
