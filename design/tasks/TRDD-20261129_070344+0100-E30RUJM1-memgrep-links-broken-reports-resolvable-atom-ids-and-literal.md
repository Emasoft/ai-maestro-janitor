---
trdd-id: E30RUJM1
title: memgrep links broken reports resolvable ATOM ids and literal link prose as broken
column: todo
status: tasked
created: 2026-11-29T07:03:44+0100
updated: 2026-11-29T07:03:53+0100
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

## STATE

Source: GitHub issue 371 (filed by a janitor-repair-agent session).
Measured 2026-11-29 by the issue triage (source read, not run): build_graph in scripts/memgrep/src/memory.rs resolves wikilinks only by note_link_keys (file stem, underscore or hyphen fallback, TRDD id alias), with no ATOM-id key, so a link to an ATOM id is reported broken; how a link inside inline code is handled was not read.
Fix: resolve ATOM-id link targets, skip links inside code spans, add memgrep tests for both, then answer issue 371.
