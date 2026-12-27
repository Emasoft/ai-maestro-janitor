---
trdd-id: 4A4HXDIN
title: prrdgrep has no verb to add a new PRRD record
column: complete
status: archived
created: 2026-11-15T08:40:56+0100
updated: 2026-12-27T10:55:40+0100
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
approval-datetime: 2026-11-15T08:40:56+0100
---

# prrdgrep has no verb to add a new PRRD record

prrdgrep (G12.1 makes it the only PRRD write path) can only replace text on an existing line. Adding the owner-authorized silver rule S27.1 (TRDD-FADYLSQB) failed on 2026-11-15: appending to another record's line is refused by the version gate (rule S6.1's TEXT changed but its version did not), and --expect-blank only deletes a blank line. Its help says a missing verb is filed as a TRDD, not worked around. Needed: a verb that inserts a new record, with its blank separator, at the end of a named section, under the same lock, staleness guard and field gate. Then add S27.1 exactly as recorded on TRDD-FADYLSQB.

## Approval log

- 2026-11-15T08:40:56+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-27T10:55:40+0100 — COMPLETE by main-agent@ai-maestro-janitor. rule S43.1 added with prrdgrep add of 3-pillars 0.5.0.

## Acceptance

- [x] A verb inserts a new record at the end of a section: `prrdgrep add` of the 3-pillars plugin 0.5.0, used here on 2026-12-27. The prrdgrep found on PATH is older and still has no such verb.
- [x] The rule drafted as S27.1 is in the PRRD. Its number is S43.1, because 27 was given to a golden rule meanwhile, and its text also names the tracked .gitignore, as the note of 2026-11-15 on TRDD-FADYLSQB asks.
