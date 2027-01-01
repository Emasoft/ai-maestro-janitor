---
trdd-id: ZRGPY7TM
title: Redaction hides all text after a lone private-key header (GitHub issue 453)
column: cancelled
status: archived
created: 2026-12-19T13:32:44+0100
updated: 2026-12-26T19:32:37+0100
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
approval-datetime: 2026-12-19T13:32:44+0100
---

# Redaction hides all text after a lone private-key header (GitHub issue 453)

## Approval log

- 2026-12-19T13:32:44+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T19:32:37+0100 — CANCELLED by main-agent@ai-maestro-janitor. no change: the secret pattern is not loosened; the owner may reverse it.

## Findings 2026-12-19

Diagnosis by a sonnet worker, read-only, report reports/sonnet-worker/20261219_133015+0100-issue453.md (I read it whole; its numbers are the worker's measurements, not repeated by me). Root cause: hooks/secret-shield/rules/key-material.ts:14 privateKey ends with the alternative END-or-$ and has no m flag, so a header with no END of its own matches to the end of the whole text and applyRule (patterns.ts:217-234) turns all of it into one private-key mark. The behaviour is pinned on purpose by tests/patterns.test.ts:1967-1975 and :1930-1935. A regex-only fix is too slow by the worker measurement (1000 lone headers in 1 MB took 5.4 s against 20-40 ms). Proposed change, not applied: header-only rule plus a per-name noEnd memo; a lone header hides the header only; a header with a base64-like run of 16 characters within 256 characters still hides to the end. Proposed diff: reports_dev/sonnet-worker/issue453-proposed.diff. RISK stated by the worker: a real key can become visible when its header has no END and the next 256 characters hold no run of 16 characters of A-Za-z0-9+/=, for example a body re-wrapped into lines shorter than 16 characters, more than about 256 characters of armor headers before the body, or a body split by spaces or escapes. Complete BEGIN..END blocks are unchanged. The library secrets-shield-core has the same rule and needs its own fix; report-sanitizer keeps the old copy until re-pinned.
OWNER DECISION NEEDED, asked by the main agent: this fix hides LESS than today in the narrow cases above, and loosening of the secret rules was not approved (the owner order: improve patterns and heuristics, never loosen where a secret could be missed). Options: (a) leave as is, accepting that text after a lone header is lost; (b) accept the narrow residual risk; (c) a different fix that hides at least as much, for example keep hiding to the end whenever any base64-like run follows within a longer window, or until the next blank line. Nothing is applied until the owner decides. Verify, whichever is chosen: the old and new output are identical for complete blocks over a seeded corpus, and a PEM header with a short-line body stays hidden.
CORRECTION from the harness review of the worker handback (the review text, not my own reading of the probe output): (1) the worker own differential printed complete-only texts agreeing=192365 mismatching=1, so my line above that complete blocks are unchanged is too strong; the one mismatch leaves a mangled END line visible after the mark where the old rule hid the block. (2) the worker own probe showed a header with a short body under 16 characters going from fully hidden to the mark plus the first body characters visible, so the loosening is DEMONSTRATED by the probes, not only possible. (3) the 256-character and 16-character thresholds are a heuristic chosen by the worker, not derived from key formats. (4) the probes ran a hand re-implementation, not the code of the diff; the diff was only checked to apply with patch --dry-run, and its test hunks may not cover every pinned test (TOKEN_ORDER pin, tests/patterns.test.ts around 1849-1903, 1930-1935, 1967-1975). Do not apply the diff. If a fix is wanted, it must hide at least as much as today: option (c).
FINAL worker report (reports/sonnet-worker/20261219_134312+0100-issue453.md; the worker numbers, reviewed by the harness, not rerun by me): v3 was applied to a fresh /tmp copy and run: 50,000 complete-block texts including a block at the end of the text, 0 differ. In cut throwaway keys v3 shows up to 15 key-body characters when a space and more text follow the cut (the worker estimate of about 4 bytes of an EC SEC1 scalar is arithmetic, not a measured byte count) and 57 characters of encrypted-PEM armor headers (Proc-Type, DEK-Info, IV): the IV is real key-adjacent material for an offline passphrase attack, not harmless. The 13,115 differing random texts were not classified beyond the lone-header and cut-key shapes. The ONLY option that loosens nothing is notice-only: keep hiding to the end of the text and add a note that N lines were hidden; no diff exists for it. A line-bounded variant was not tried. The vendored copies (report-sanitizer, the library, scripts/shield_scan) were not searched and must be checked before any fix. Owner decision stands: a loosening fix needs the owner; the notice-only option does not loosen and I may build it if the owner prefers it to leaving the bug.

## Decision 2026-12-26

NO CHANGE. Everything after a private-key header without an end line stays hidden (janitor#453). The narrower rule could show up to 15 characters of a real key.
Decided by the main agent, not by the owner, under the standing orders to decide itself and never to loosen the shield, widen access, spend more or change a default unasked. The owner can reverse it at any time: that would be a new card.
