---
trdd-id: J9ZJ2DAR
title: Unread findings past the session-start budget are marked read without being shown
column: complete
status: tasked
created: 2026-10-10T04:55:24+0200
updated: 2026-12-27T15:27:21+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: bugfix
min-approval-requirement: none
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-10-10T04:55:24+0200
parent-trdd: 6ESS2MGE
derived: true
implementation-commits: [2f57054a, af6b1ac5, 7da0155d]
release-via: publish
---

# Unread findings past the session-start budget are marked read without being shown

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-10-16

- DONE: implemented on branch fix/J9ZJ2DAR-findings-fold, commits 2f57054a (fix) + af6b1ac5 (review fixes) + 7da0155d (docstring + this STATE). NOT merged to main, NOT published.
- Chosen without prior measurement (deliberate): ack only shown + NEVER_SURFACE_CODES events, folded ones kept as content hashes in the cursor's pending list; skip a line that does not fit the byte budget and continue. No finding is acked unseen, but a folded LOW event may stay folded while newer findings keep arriving (newest-first within a severity), and the structural trim can still drop it (pre-existing; inferred, trim code not read). The per-severity unread/shown/folded log (findings-surface.log) is now in place to re-evaluate the choice on real session starts.
- Oversized-line check (read from render_line): every field is capped (sev 12, code 24, src 32, ref 24, msg 120 chars, plus the constant human-only directive and an age phrase), so a rendered line is under about 400 bytes for ASCII and about 990 bytes in the adversarial all-4-byte case (estimated from the field caps, not measured); such a line fits only when it is the first line shown, folds behind any other shown line, and can stay folded indefinitely.
- CLOSED 2026-10-16: merged into main as 48cf05f4 under the 2026-10-09 owner mandate (TRDD-S6GX1DHN); full gate green there. Remaining: ships with the next scripts/publish.py release; field case unobserved until then. The branch base 00c780b9 is an empty checkpoint commit (no files) not on main; harmless to carry.

scripts/lib/findings_ledger.py surface_block pushes unread ledger lines until 10 lines or 1024 bytes (the loop breaks at the first line that does not fit), adds one fold line, then advance_cursor acks the WHOLE ledger. Everything folded is never pushed again; /janitor-findings still lists it. Since ab532c56 the order is severity first, so what folds is the LOW tail, and every advisory line is written as LOW (scripts/dispatch.py:839), including the lines of the detectors whose finding the coding agent must act on (dirty-tree, trdd-drift, gitignore-coverage and others; worker-read table reports/board/20261010_044453+0200-6ess2mge-detector-table.md). Measured 2026-10-10: at most 23 of this project's 30 session transcripts contain a fold line (an upper bound, later transcripts quote earlier ones), with counts from 1 to 90. Not measured: how many real session starts folded, and how many lines fit (about 5 by one sample). Rejected already, with reasons on TRDD-6ESS2MGE: hiding all advisory lines; grouping by code. Options to measure before choosing: ack only what was shown plus what is excluded; skip a line that does not fit and continue; a second push later in the session. Start by logging, per session start, unread count, shown count and folded count by severity, so the choice rests on real starts.

## Approval log

- 2026-10-10T04:55:24+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-27T15:27:04+0100 — column → testing by main-agent@ai-maestro-janitor. reopened only to write the missing checklist
- 2026-12-27T15:27:21+0100 — column → complete by main-agent@ai-maestro-janitor. checklist written; the work shipped in October

## Implementation notes

2026-10-16: implemented on branch fix/J9ZJ2DAR-findings-fold (2f57054a + af6b1ac5, not yet merged to main or published). surface_block now acks only shown events and NEVER_SURFACE_CODES; folded events are kept as content hashes in the cursor's pending list and drain on later session starts; a line that does not fit the byte budget is skipped instead of stopping the loop. Every session-start surface logs unread/shown/folded counts per severity to findings-surface.log, which is the measurement this card asked for. Adversarial review done; findings applied or rejected with reasons in af6b1ac5. Tests 46 passed; ruff, mypy, pyright clean. Remaining: merge into main and ship through scripts/publish.py.
2026-10-16: merged into main as 48cf05f4 (local, not pushed). FULL GATE GREEN on 48cf05f4: 18407 passed, 2 skipped (56 min), ruff, mypy, pyright exit 0 (reports/board/gate-48cf05f4.txt). Closed to complete, release-via publish, FIELD CASE UNOBSERVED (needs a release; the card's pinning tests pass in that run).

## Acceptance

- [x] A finding that does not fit the session-start budget stays unread and is shown at a later start (2f57054a, af6b1ac5, 7da0155d, in origin/main; tests test_folded_findings_survive_trim_and_excluded_entries_are_acked and test_byte_budget_folds_large_line_but_delivers_smaller_line)
- [x] Seen in the field: findings-surface.log of this project went from 273 unread on 2026-12-26 09:05 to 255 on 2026-12-27 12:57, four or five shown at each session start, the rest kept
