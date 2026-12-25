---
trdd-id: AFW0CA65
title: Two elided-id links of a post-clear handoff do not resolve
column: superseded
status: archived
created: 2026-10-10T03:51:17+0200
updated: 2026-12-24T23:15:05+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: bugfix
min-approval-requirement: none
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-10-10T03:51:17+0200
implementation-commits: [7b67bab6]
superseded-by: [5AFVXQKS]
---

# Two elided-id links of a post-clear handoff do not resolve

Goal: investigate, verify and fix the root cause. Split from TRDD-JK2MLS8Z on 2026-10-10 (one atomic task per card); not investigated beyond what is written here. On the clear of 2026-10-10 03:04 the check handoff_links_resolve of scripts/handoff_clear_verify.py --phase after failed for the first time: 2 of 41 links, both elided ids of tool results of the cleared session 4487ea93 (ids beginning 82c23f01 and 5dda1f01; reports/continuity-build/20261010_030813+0200-handoff-clear-verify.md, gitignored). The previous clear resolved 41 of 41. To do: find whether the ids are absent from the transcript, or the resolver cannot address a line-range id or a tool-call id.

## Approval log

- 2026-10-10T03:51:17+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-10-10 04:12 'The previous clear resolved 41 of 41' is taken from the compacted record of session 4487ea93, not re-read.
- 2026-10-17T01:38:09+0200 — BUILT in 7b67bab6. PREMISE CORRECTION: the two ids were neither absent from the transcript nor unaddressable; extract_wikilinks matched Jev pointers as wikilinks and 'resolved' them by a memgrep text search on their summaries, so 41/41 and 2/41 were both luck (no id resolver exists in this verifier). Pointers are now skipped. VERDICT CHANGE: on all 4 measured real handoffs every target was a pointer, so handoff_links_resolve reports SKIP (no [[wikilinks]]) on link-only handoffs; expected, not a regression. Pre-existing, fail-safe: a [[x]] embedded in a pointer summary is still extracted. 23 tests pass; ruff, mypy, pyright clean. Follow-up: TRDD-I40IKPWU (pointer-expand check). FIELD CHECK: the next post-clear --phase after run shows handoff_links_resolve as SKIP or as PASS/FAIL over real wikilinks only.
- 2026-12-24, main agent: superseded by TRDD-5AFVXQKS. What was still open here is an observation of the janitor's own clear, compaction or handoff. That code was deleted on the owner's order of 2026-11-27 in a5bca9843, in v3.13.4 (checked: the files are gone), so it can no longer be seen. Closed as replaced, not as proven.
- 2026-12-24T23:15:05+0100 — SUPERSEDED by main-agent@ai-maestro-janitor. its code was removed by TRDD-5AFVXQKS.
