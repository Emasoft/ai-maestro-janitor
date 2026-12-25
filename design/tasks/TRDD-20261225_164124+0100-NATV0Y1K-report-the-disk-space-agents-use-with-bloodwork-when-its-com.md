---
trdd-id: NATV0Y1K
title: Report the disk space agents use with bloodwork when its command line exists
column: todo
status: tasked
created: 2026-12-25T16:41:24+0100
updated: 2026-12-25T16:41:24+0100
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
approval-datetime: 2026-12-25T16:41:24+0100
---

# Report the disk space agents use with bloodwork when its command line exists

Issue #463, filed by another session, which quotes the owner: 'use bloodwork to get a clear understanding of the disk space used by agents, so you can recover it. [...] learn to use it and incorporate its use into the janitor.' The quote was not seen first hand. The issue proposes to report only and never to delete, because freeing disk space is up to the owner. By the issue, no release has the command line yet, and on 1.2.0 --help must not be called; check that again before building. Verify: silent without the tool, one finding with sizes and paths with it.

## Approval log

- 2026-12-25T16:41:24+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
