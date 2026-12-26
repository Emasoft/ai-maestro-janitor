---
trdd-id: MZJSXCI2
title: GitHub issue 397 live finding keys match stored ticket keys
column: complete
status: archived
created: 2026-11-30T03:40:47+0100
updated: 2026-12-26T06:22:13+0100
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
approval-datetime: 2026-11-30T03:40:47+0100
relevant-rules: [34.1]
implementation-commits: [a151c92a8b0d428888f8902a8a4d00954170e1a5]
---

# GitHub issue 397 live finding keys match stored ticket keys

Fix GitHub issue https://github.com/Emasoft/ai-maestro-janitor/issues/397: normalize live memory-corpus dedupe keys using the same 200-character persisted representation so reproducing findings stay open without opening duplicate tickets. This card tracks the issue under PRRD G34.1.

## Approval log

- 2026-11-30T03:40:47+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T06:22:13+0100 — COMPLETE by main-agent@ai-maestro-janitor. Live and stored ticket keys now go through the same normalization, the fix is released, and issue 397 is closed. Board review of 2026-12-26, confirmed by a second agent..

## Implementation and release

- The local fix is a151c92a8b0d428888f8902a8a4d00954170e1a5. This commit is not in v3.11.1. Verify delivery in a release before closing GitHub issue 397.

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: Checked and found no gap. a151c92a8 is in v3.12.0 and v3.13.4. On X, _live_keys (wikimem-syntax.py:356) and open_ticket (tickets.py:688) both call tickets.normalize_dedupe_key. memory-corpus is a HARNESS kind, so filing goes through open_ticket. The cited test asserts that the live key equals the stored key, the ticket is not closed, a re-raise bumps the same ticket, and it closes once the finding is gone. The collision follow-up 6600c6ce7 is in v3.13.4. Issue 397 is closed and its closing comment names both releases. The card names no open point. I did not run the tests.

## Acceptance

- [x] Live keys use the stored 200-character form: tickets.normalize_dedupe_key is used at both sites (a151c92a8).
- [x] Reproducing findings stay open with no duplicate: test_long_live_finding_key_stays_open_without_duplicate in tests/test_memcorp_ticket_handoff.py.
- [x] Delivery verified before closing the issue: released, and the issue 397 closing comment names release 3.12.0, plus the key-collision follow-up in 3.13.4.
