---
trdd-id: 0IJFCD2V
title: Measure the long-path slug truncation rule of Claude Code
column: complete
status: archived
created: 2026-10-23T17:56:19+0200
updated: 2026-12-27T10:55:35+0100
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
approval-datetime: 2026-10-23T17:56:19+0200
relevant-rules: [13, 14, 24]
spec: wikimem-layout-spec.md 0.2.8
---

# Measure the long-path slug truncation rule of Claude Code

Spec: design/specs/wikimem-layout-spec.md 0.2.8 (draft). VERIFY-10 restated: Find the length limit and hash function Claude Code applies to a very long path slug (F1). Until closed a long-path slug is only found through the recorded cwd, never computed. Blocks: WL-3 and the slug-set resolver, for computing long-path slugs. Done when: the measurement is recorded as a fact in the spec's WL-FACT section with its evidence.

## Approval log

- 2026-10-23T17:56:19+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-27T10:55:35+0100 — COMPLETE by main-agent@ai-maestro-janitor. recorded as F27; WL-3 and VERIFY-10 updated.

## Acceptance

- [x] The rule is recorded as a fact with its evidence: F27 in design/specs/wikimem-layout-spec.md 0.3.1. The source is Anthropic's public SDK, not an observation of the CLI, and F27 says so.
