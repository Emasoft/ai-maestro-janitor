---
trdd-id: IRAZ965A
title: Orphaned memory-maintenance passes stay unclaimed after the heartbeat stops
column: backburner
status: tasked
created: 2026-11-26T21:36:09+0100
updated: 2026-11-26T21:36:09+0100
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
approval-datetime: 2026-11-26T21:36:09+0100
---

# Orphaned memory-maintenance passes stay unclaimed after the heartbeat stops

## Symptom

Ledger finding MEMPASS-ORPHANED (orphaned-memory-maint), ticket T-2I9CXFKZ, first recorded 2026-11-26 21:10:35 +0100 for three pending LOCAL passes: consolidate (stamped 2026-11-19 13:33, unclaimed 7.3d), enrich (stamped 2026-11-20 06:53, unclaimed 6.6d), and atomize (already superseded). Same run recorded MEMPASS-STALE-CLAIM for an older claim. orphaned-memory-maint.log shows MEMPASS-ORPHANED, STALE-CLAIM and REPORT-MISSING records recurring since 2026-08-14.

## Observed

- dispatch.log has no lines between 2026-11-20 06:55:50 and 2026-11-26 21:10; the heartbeat was silent for about 6 days.
- The consolidate pending record (stamped 2026-11-19 13:33) and the enrich pending record (stamped 2026-11-20 06:53) were never claimed: both pending files still exist.
- memory-maintenance.log at 2026-11-19 13:41 defers enrich because dispatch 1795091539-4ef78f9f is still in flight on the LOCAL root. No deferral for consolidate follows, and the in-flight hold was gone by the 14:07 enrich emission.
- No report exists in reports_dev/janitor-memory-subconscious-agent/ for either stamp time.
- The LOCAL staleness factor is 1 cadence (scripts/lib/orphaned_memory_maint.py). The detector's stated remedy for LOCAL is to restart the project session so the heartbeat re-dispatches.

## Not established (do not assert without evidence)

- Whether the cron turn spawned an agent for the consolidate marker (13:33 Nov 19) or the enrich marker (06:53 Nov 20). Nothing in the janitor logs records a spawn.
- Why the in-flight hold on the LOCAL root expired without a claim or a report.
- Whether the six-day heartbeat silence is cron expiry or a stopped session.

## Decisions needed (human)

1. Should an unclaimed LOCAL pending record past its cadence be re-dispatched by the scheduler, or stay a finding that asks for a session restart?
2. Should a marker that never produced a claim release the in-flight hold on its root?

## Separate defect, not in this card

findings_ledger.record caps every msg at MAX_MSG_CHARS = 120 (scripts/lib/findings_ledger.py:76). The cap cuts the remedy text from MEMPASS findings and from LEDGER-001 "Latest" lines. Raise it as its own ticket.

## Acceptance

- Trace one stamped marker end to end (emit, spawn, claim, complete) from logs and transcripts, and record the step where it stops.
- Apply the decisions above, then implement with a regression test that fails before the change.

Provenance: written by the janitor repair agent while working ticket T-2I9CXFKZ on 2026-11-26, for main-agent. It first landed as KKG72Q8Y with created-by: user because trddgrep new defaults the author to user when --author is omitted; that copy was moved to LOCAL scope and this card replaces it.

## Approval log

- 2026-11-26T21:36:09+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
