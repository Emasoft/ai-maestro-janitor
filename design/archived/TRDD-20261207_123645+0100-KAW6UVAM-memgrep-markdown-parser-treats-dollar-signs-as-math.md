---
trdd-id: KAW6UVAM
title: memgrep markdown parser treats dollar signs as math
column: complete
status: archived
created: 2026-12-07T12:36:45+0100
updated: 2026-12-26T06:21:28+0100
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
approval-datetime: 2026-12-07T12:36:45+0100
---

# memgrep markdown parser treats dollar signs as math

GitHub issue Emasoft/ai-maestro-janitor#416. Card minted by the main agent from the issue triage of 2026-12-07 (reports/sonnet-worker/20261207_100047+0100-issue-triage.md).

Fix line: scripts/memgrep/src/md.rs:334-335 math_dollars and math_code are true; drop or mask them. The reporter's repro is unverified; reproduce first.

## Acceptance
- [x] the fix lands with a regression test
- [x] the issue is closed after the release that ships it

## Approval log

- 2026-12-07T12:36:45+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:21:28+0100 — COMPLETE by main-agent@ai-maestro-janitor. Links are now read by a second parse without the math extensions, so a dollar pair no longer hides wikilinks or blocks writes. The math search kind still uses the first parse on purpose. Board review of 2026-12-26, confirmed by a second agent..

## Closing evidence 2026-12-26

Fix with regression test: a_dollar_pair_across_spans_does_not_hide_a_wikilink in md.rs
Issue closed after release: #416 CLOSED 2026-12-23
Second agent, by reading only, no tests run by it: md.rs does a second parse without the math extensions when the text holds a dollar sign, and links come from that parse. The test is in the tag, 9eac2966d is in v3.13.4, md.rs is unchanged since, and #416 is CLOSED. An installed memgrep binary must be reinstalled to get the fix, as the issue comment says.
