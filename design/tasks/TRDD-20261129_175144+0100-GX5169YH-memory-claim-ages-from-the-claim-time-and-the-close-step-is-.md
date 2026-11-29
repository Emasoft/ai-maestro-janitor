---
trdd-id: GX5169YH
title: Memory claim ages from the claim time and the close step is bound to its dispatch id
column: testing
status: tasked
created: 2026-11-29T17:51:44+0100
updated: 2026-11-29T20:07:21+0100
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
approval-datetime: 2026-11-29T17:51:44+0100
implementation-commits: [0856c6195]
---

# Memory claim ages from the claim time and the close step is bound to its dispatch id

Source: janitor#385. Defects: (1) scripts/memory_dispatch_claim.py claim_threshold_s ages a claim from stamped_at (orphaned_memory_maint.pending_age_s), and claim_one never writes claimed_at, so a dispatch claimed days after its stamp is past the 6 h floor at once; (2) agents/janitor-memory-subconscious-agent.md retries report-path without --chore and runs an id-less set-report, and _resolve_claim returns the single in-flight claim of any chore; (3) _run_complete with no claim in flight closes a single old EXPIRED record. Fix: claim_one stamps claimed_at and expiry ages from it (fallback stamped_at); report-path, set-report and complete require the dispatch id the claim step printed and refuse an id-less close; the agent captures DISPATCH_ID and passes it on; tests for an old dispatch claimed fresh and for one foreign claim in flight. Evidence: reports_dev/issue-triage/20261129_160633+0100-triage.md.

## Approval log

- 2026-11-29T17:51:44+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
