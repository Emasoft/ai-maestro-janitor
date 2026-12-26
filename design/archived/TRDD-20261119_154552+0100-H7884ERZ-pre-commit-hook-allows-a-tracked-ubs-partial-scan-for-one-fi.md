---
trdd-id: H7884ERZ
title: Pre-commit hook allows a tracked ubs partial scan for one file and one detector
column: complete
status: archived
created: 2026-11-19T15:45:52+0100
updated: 2026-12-26T07:02:21+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: infra
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-19T15:45:52+0100
---

# Pre-commit hook allows a tracked ubs partial scan for one file and one detector

## Approval log

- 2026-11-19T15:45:52+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-26T07:02:21+0100 — COMPLETE by main-agent@ai-maestro-janitor. The tracked allow list, the fail-closed exit-2 case and the required tests are all in v3.13.4. The allow file has no entry now, because the later commit made rotator.py scan whole. Board review of 2026-12-26, confirmed by a second agent..

## Owner ruling

- 2026-11-19T15:47:20+0100 — the owner answered the question about the rotator commit block with: "Narrow tracked exemption (Recommended)". The option text it chose: "Add one tracked entry: the file rotator.py, the detector sql_injection, and the reason. The hook allows exit 2 only when the unfinished part matches that entry and the staged diff changes no line at or after the limit site. Any other partial scan still blocks. A worker implements it with tests, on its own card."

## Problem

- Since ubs 5.5.26 (the memory corpus records 5.4.17 earlier), the sql_injection detector ends partial on scripts/oauth_rotator/rotator.py: 'SQL list mutation capability escapes', raised for the bound method failure_cause.append passed as a callback at rotator.py:3050 (HEAD 3049) in a file holding one SQL sink, a constant SELECT at 3175. git-hooks/pre-commit has no case for ubs exit 2, so its *) branch blocks every commit that stages rotator.py; the HEAD blob fails the same way. The ubs version change is the likely cause; not proven.

## Requirement

- A tracked allow file (one entry per line: path, detector name, anchor text that locates the limit site, reason). In the hook, an explicit exit-2 case: re-run ubs per staged .py file (HEAD blob and staged blob in two sibling directories with the same relative path); a file whose run is partial passes only when (a) an entry matches its path and every partial detector message names that entry's detector, (b) the HEAD blob is partial with the same detector, and (c) git diff --cached -U0 of the file touches no line at or after the anchor line in HEAD numbering. Every other exit-2 case blocks as now, printing which file and detector were not scanned. A passing case prints that the file is unscanned by that detector after the anchor. Tests: an exempt file partial before and after with a diff above the anchor passes; a diff at or after the anchor blocks; a partial file with no entry blocks; a different detector blocks.
- 2026-11-19T22:39:23+0100 — condition (b), the HEAD blob being partial with the same detector, is an agent-added safeguard beyond the owner's chosen option text; the owner may veto it. Without it, a file that newly ends partial for the allowed detector would pass.

## Known consequence

- The B110 site at rotator.py:3600 (lane R4) lies after the anchor, so under this rule it stays blocked; the 6 batch 7 sites (lines 76 to 1669) and the B110 at 1273 and B105 at 127 lie before it.

## Closing evidence 2026-12-26

Second agent, by reading only, no tests run by it: Read the whole card, the gate, the hook's exit-2 case, the allow file and the test file. All requirement points are met: the tracked 4-field allow file; a fail-closed exit-2 case that re-scans the staged and HEAD blobs in sibling directories and applies conditions a, b and c; messages for passing and blocking cases; and the four required tests (lines 86, 108/114, 139, 145). 5930970558e98d and 096e22eb1 are both ancestors of v3.13.4. git-hooks is unchanged from v3.13.4 to X; only the test file gained 10 lines. The 'Known consequence' B110 point is moot: the allow entry was retired in 096e22eb1, which also handles the two bare except-pass sites. Follow-ups Z691NW1P and FSNVU81M are archived as complete. No tests were run (read-only task). Non-blocking note, unreachable while the allow file has no entry: the gate does not check that every partial result in the combined staged report is reproduced by a per-file scan. The card has no STATE block, so put the closing evidence in its Approval log before the move.

## Acceptance

- [x] Tracked allow file with path, detector, anchor and reason: git-hooks/ubs-partial-allow.tsv, format in its header.
- [x] Explicit exit-2 case that re-scans and passes only under the conditions, else blocks: git-hooks/pre-commit:190-206 and ubs_partial_gate.py:141-161.
- [x] A passing case says the file is unscanned by the detector after the anchor: ubs_partial_gate.py:161 and the echo in the pre-commit exit-2 case.
- [x] Test, diff above the anchor passes: tests/test_precommit_ubs_partial.py:86.
- [x] Tests, diff at or after the anchor blocks: tests/test_precommit_ubs_partial.py:108 and 114.
- [x] Tests, no entry blocks and another detector blocks: tests/test_precommit_ubs_partial.py:139 and 145.
