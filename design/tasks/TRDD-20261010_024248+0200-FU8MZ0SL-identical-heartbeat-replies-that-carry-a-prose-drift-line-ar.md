---
trdd-id: FU8MZ0SL
title: Identical heartbeat replies that carry a prose drift line are never capped in any transcript view
column: complete
status: tasked
created: 2026-10-10T02:42:48+0200
updated: 2026-12-27T15:27:18+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: bugfix
min-approval-requirement: none
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-10-10T02:42:48+0200
implementation-commits: [ec87ab69]
release-via: publish
---

# Identical heartbeat replies that carry a prose drift line are never capped in any transcript view

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-10-16

- DONE: implemented on branch fix/FU8MZ0SL-heartbeat-cap, commit ec87ab69. NOT merged to main, NOT published.
- Design: cap_status_runs takes a run key; heartbeat_run_key gives all pure status replies one shared key (STATUS_RUN_KEY) and any other heartbeat-led reply its own normalized text minus worker-count lines; newest 2 of each run kept in all three views (external_clear.recent_messages, pre-compact tail, Jev injected block).
- Rejected (review suggestion): an "(+N identical earlier)" duration marker; the shared helper is generic over three item shapes and cannot edit items, and the status cap already drops the count.
- Known limits: a reply with a changing number or a [findings] age suffix never repeats; alert, status, alert alternation forms separate runs. Measured in this session: 4 identical rotator-alert replies came in runs of 2 and 2; inferred (not measured) that alert and alert-plus-worker-count alternation split them, which the worker-count normalization merges.
- Checks: 590 tests on the five affected test files, ruff, mypy, pyright clean. Each new view test failed on the old code first (per the worker's report, not re-run by the main session). ec87ab69 also carries ruff blank-line normalization and an alphabetical reorder of transcript_roles.__all__; git diff --ignore-blank-lines 00c780b9 ec87ab69 shows no other change outside the eight intended files.
- CLOSED 2026-10-16: merged into main (fast-forward, then merge 48cf05f4) under the 2026-10-09 owner mandate (TRDD-S6GX1DHN); full gate green there; memory page recorded in 8ad8128c. Remaining: ships with the next scripts/publish.py release; field case unobserved until then. Also open: record the new rule in the PROJECT wikimem page that describes the heartbeat status cap.

Found by the adversarial review of 8d1b205e (TRDD-U119W52S) on 2026-10-10 and then measured by the main session. The status-run cap covers only replies whose every line after the heartbeat phrase is a dispatcher line. A reply such as the heartbeat phrase followed by a rotator alert line is prose to that rule, so it is never capped in external_clear.recent_messages, the pre-compact tail or the Jev injected block, and a usage-limit stall, the longest quiet stretch a session has, produces exactly such replies every fire. MEASURED on the 40 newest transcripts of this project (script kept in the session scratchpad, not in the repo): runs of 3 or more consecutive IDENTICAL non-status heartbeat replies occurred 7 times (lengths 3, 3, 4, 5, 6, 8, 10); runs of 3 or more non-status heartbeat replies of any text, with no other assistant message between, occurred 37 times, the longest 17, but most of those carry real work notes and must not be capped. Proposed first step: a failing test per view with one real message followed by 10 identical drift replies; then extend the cap so a reply whose text equals the newer reply in the same run counts toward the run, through transcript_roles so all three views agree. An identical-text rule was rejected for STATUS replies in TRDD-IYNS7H83 because 10 of 14 real status replies differed in text; that measurement does not apply here, where the texts are identical by construction. Not measured: how often such a run precedes a real compaction or clear.

## Approval log

- 2026-10-10T02:42:48+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-27T15:27:01+0100 — column → testing by main-agent@ai-maestro-janitor. reopened only to write the missing checklist
- 2026-12-27T15:27:18+0100 — column → complete by main-agent@ai-maestro-janitor. checklist written; the work shipped in October

## Implementation notes

2026-10-16: merged into main as 48cf05f4 (local, not pushed). FULL GATE GREEN on 48cf05f4: 18407 passed, 2 skipped (56 min), ruff, mypy, pyright exit 0 (reports/board/gate-48cf05f4.txt). Closed to complete, release-via publish, FIELD CASE UNOBSERVED (needs a release; the card's pinning tests pass in that run).

## Acceptance

- [x] Identical heartbeat replies that carry a drift line keep only the newest two of each run (ec87ab69, in origin/main; tests in tests/test_transcript_roles.py, green in the full gate of 2026-10-16)
- [~] ~~The cap is seen in a real pre-compact tail or injected block~~ obsolete: the owner removed the compaction, clear and handoff of the janitor on 2026-11-27 (TRDD-5AFVXQKS), so no view uses the cap any more; `cap_status_runs` and `heartbeat_run_key` have no caller outside their tests and can go
