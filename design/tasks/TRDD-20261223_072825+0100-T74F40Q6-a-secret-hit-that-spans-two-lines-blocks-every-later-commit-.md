---
trdd-id: T74F40Q6
title: A secret hit that spans two lines blocks every later commit of that file
column: todo
status: tasked
created: 2026-12-23T07:28:25+0100
updated: 2026-12-23T07:28:25+0100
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
approval-datetime: 2026-12-23T07:28:25+0100
---

# A secret hit that spans two lines blocks every later commit of that file

Found 2026-12-23 while committing the shield fixes. hooks/secret-shield/tests/known-misses.test.ts already held a made-up GitLab session value on one line and the cookie name on another. The commit scan joins the two, but a hit formed by several lines gets no line number (scan.ts, the extra count after the per-line pass), and staged_secret_scan.py blocks every finding without a line because it cannot compare it with HEAD. So any change to that file was refused although the value was already at HEAD, and the message only said ':?'. The fake was split to get past it. This is not the time limit of issue 458: the scan took one second.

## Wanted

A hit that spans lines carries the line where the hidden value starts, so it is compared with HEAD like any other. A new value that spans lines must still block.

## Acceptance

- [ ] a file whose two-line hit is unchanged at HEAD can be committed
- [ ] a new two-line hit still blocks and names its line
- [ ] a two-line hit whose value changed still blocks
- [ ] both tests of the time limit (issue 458) still pass

## Approval log

- 2026-12-23T07:28:25+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
