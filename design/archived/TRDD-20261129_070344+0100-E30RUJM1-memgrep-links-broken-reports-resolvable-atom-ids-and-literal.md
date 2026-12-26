---
trdd-id: E30RUJM1
title: memgrep links broken reports resolvable ATOM ids and literal link prose as broken
column: complete
status: archived
created: 2026-11-29T07:03:44+0100
updated: 2026-12-26T06:15:40+0100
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
approval-datetime: 2026-11-29T07:03:44+0100
---

# memgrep links broken reports resolvable ATOM ids and literal link prose as broken

## Approval log

- 2026-11-29T07:03:44+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-29T07:03:53+0100 — column → todo by main-agent@ai-maestro-janitor. open GitHub issue 371, owner order 2026-11-29 to answer every issue
- 2026-12-26T06:15:40+0100 — COMPLETE by main-agent@ai-maestro-janitor. ATOM-id links now resolve, the literal [[link]] placeholder is ignored, and code-span links are not reported. Issue 371 is still open and needs its final answer after the next release. Board review of 2026-12-26, confirmed by a second agent..

## STATE

Source: GitHub issue 371 (filed by a janitor-repair-agent session).
Measured 2026-11-29 by the issue triage (source read, not run): build_graph in scripts/memgrep/src/memory.rs resolves wikilinks only by note_link_keys (file stem, underscore or hyphen fallback, TRDD id alias), with no ATOM-id key, so a link to an ATOM id is reported broken; how a link inside inline code is handled was not read.
Fix: resolve ATOM-id link targets, skip links inside code spans, add memgrep tests for both, then answer issue 371.

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: Checked on X: ATOM-id targets resolve in graph_from_notes (memory.rs about 1217-1262), and the placeholder `link` is skipped only when no page has that name. The test links_broken_ignores_the_placeholder_word_link also asserts that a code-span `[[code]]` is not reported. The memory.rs ATOM test exists. 9eac2966d is in v3.13.4; b1054d30f is on X only, and the worker report records 523 unit and 262 CLI tests passing. I did not run them. Issue 371 is still open, and its latest reply says the placeholder is not done. The after-release reply is owned by open card WKBE4X3F (dev), which lists 371. That card must still post it. I applied the same rule to the unreleased parts of V4IV9153 and HR92PIEG.

## Acceptance

- [x] ATOM-id targets resolve: memory.rs:1250-1262, test at memory.rs:12492
- [x] Links in code spans are skipped: cli.rs:7427 asserts `[[code]]` is not reported
- [x] Tests exist for both
- [x] Issue 371 answered for the ATOM part; close it after release
