---
trdd-id: SJY9HDRX
title: Let a project exclude a broken-on-purpose or generated file from the bug scan of a commit
column: todo
status: tasked
created: 2026-12-25T16:41:10+0100
updated: 2026-12-25T16:41:10+0100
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
approval-datetime: 2026-12-25T16:41:10+0100
---

# Let a project exclude a broken-on-purpose or generated file from the bug scan of a commit

Issue #464 (a test file with an intended syntax error blocks the whole commit) and the comments of 2026-12-25 on issue #438 (a generated file that the scan cannot finish). Read both threads whole. The secret scan must still read every staged file. An exclusion of a generated file is tied to its hash, as the reporter of #438 asks, so that a changed file is scanned again. Every skipped file is named in the output. TRDD-U6A408A2 covers the older part of #438.

## Approval log

- 2026-12-25T16:41:10+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
