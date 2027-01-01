---
trdd-id: EMZUVIBK
title: C34 — memgrep perf budget
column: todo
status: tasked
created: 2026-10-01T19:45:21+0200
updated: 2026-12-27T14:02:32+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-10-01T19:45:21+0200
blocked-by: []
pre-block-column: 
blocker-probe: [trddgrep, why, EMZUVIBK]
blocker-holds-if: not-match:READY
---

# C34 — memgrep perf budget

Derived from TRDD-DSN035UN (approved plan v4, 2026-10-01), card C34, wave W3.

Writes (exclusive): src/perf_budget.rs, scripts/memgrep/tests/cli.rs (perf section only)
Task: memgrep times its own recall and lint against [perf] budgets; emits MGPERF-001/002 on stderr/JSON
Verify: A CLI test with a 1 ms budget gives an MGPERF-001 line
Depends on: C21
Conflict rule: this card may write ONLY the files listed under Writes.

## Approval log

- 2026-10-01T19:45:21+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-10-01T19:46:41+0200 — column → blocked by main-agent@ai-maestro-janitor. waits on 3HLI7DMK per DSN035UN wave order
- 2026-10-06T20:03:31+0200 — column → todo by main-agent@ai-maestro-janitor. only blocker 3HLI7DMK complete Cleared blocked-by (--clear-blocker override).
- 2026-10-06T20:18:57+0200 — column → blocked. waits on JD2QR5SQ (C22), which also writes scripts/memgrep/tests/cli.rs
- 2026-10-08 (probe caveat, corpus sweep): this why-probe's holds-if is not-match:READY against trddgrep why output — two known ceilings: (1) a future blocker card whose TITLE contains the word READY false-unblocks this card (grep is not column-aware here); (2) the zero-open-prereq->READY transition was never observed on a flipping card (endpoints only) — trddgrep may never print READY after an archived blocker (known tooling gap). Treat a probe release as a PROMPT TO RE-VERIFY the chain, not proof of unblocked.
- 2026-11-13 — evaluated for unblock from TRDD-JD2QR5SQ (C22) and LEFT BLOCKED: this card writes scripts/memgrep/tests/cli.rs, which C22 also writes; C22 code is frozen (only its field gate remains) but its open DECISION items C21-(c) (publish-globally autofix regardless of selection) and unused-noqa label clause are undecided and either would change cli.rs lint tests. Re-evaluate once those two are decided or carded out.
- 2026-12-27T14:02:32+0100 — column → todo by main-agent@ai-maestro-janitor. JD2QR5SQ is complete and its open decisions are taken; perf_budget.rs is still the empty stub of 2026-10-01 Cleared blocked-by (--clear-blocker override).

## STATE

2026-10-06: do not start while TRDD-JD2QR5SQ is in dev; both write scripts/memgrep/tests/cli.rs.
