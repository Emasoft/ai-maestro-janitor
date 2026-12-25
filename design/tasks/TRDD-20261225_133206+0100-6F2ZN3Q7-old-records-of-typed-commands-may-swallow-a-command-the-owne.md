---
trdd-id: 6F2ZN3Q7
title: Old records of typed commands may swallow a command the owner typed
column: todo
status: tasked
created: 2026-12-25T13:32:06+0100
updated: 2026-12-25T13:32:06+0100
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
approval-datetime: 2026-12-25T13:32:06+0100
---

# Old records of typed commands may swallow a command the owner typed

Follow-up of TRDD-9ORKPQCX, which is archived. Its last acceptance line overstates the read-out: no 'no crumb matched' line in prompt-submit.log decides nothing, because the probe sees only the wrapped and the /<plugin>:<word> shapes.
Open question: 12 of the spent records for /janitor-arm were between 1501 and 7163 seconds old (2026-11-06 to 2026-12-08, 10 sessions). Either the typed command waited that long, or the janitor's command never ran and the record was spent on the same command typed by the owner. In the second case the owner's own request left no consent and no sign of presence. First step: match the times with the prompts in the transcripts and with the daemon log. Then decide on a shorter limit, or on removing the record when a send fails.
Verify: each of the 12 records has a named typer, or the card says why that cannot be known any more.

## Approval log

- 2026-12-25T13:32:06+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
