# T-KTGZGYGX evaluation (LEDGER-001, FLEET-DECLINE-STALL from daemon)

Verdict: resolved (ticket closed with --status resolved). Date 2026-12-04.

## Condition
The ticket says a FLEET-DECLINE-STALL finding from the daemon kept recurring in the findings ledger and was carded as a repair-agent ticket (LEDGER-001). The earlier repair attempts (2026-11-27 and 2026-11-28) found the source fix at commit 342a939de, but the installed plugin lacked it, so they failed and asked for a release.

## What I checked (read-only)
1. ticket_cli show T-KTGZGYGX: needs_human, attempts 3/3, two earlier repair reports cited.
2. Read both earlier repair reports in reports_dev/janitor-repair-agent/ with tldr body.
3. git merge-base --is-ancestor 342a939de HEAD: exit 0. git tag --contains 342a939de: v3.10.0, v3.11.0, v3.11.1. So the fix is in a released version.
4. claude plugin list: ai-maestro-janitor 3.11.1 at user scope.
5. Installed cache 3.11.1 (tldr search): daemon.py _decline writes actor="human"; lib/findings_ledger.py defines HUMAN_ONLY_ACTOR; detectors/ledger-to-card.py has _HUMAN_ONLY_CODES containing FLEET-DECLINE-STALL, and _candidates() sends a human-only group to the HUMAN group instead of the repair group.
6. Ledger .janitor/state/findings-ledger.ndjsonl (grep counts): 11 FLEET-DECLINE-STALL rows, all 11 carry actor human, the last at ts 1796332980. The 5 pre-fix rows named in the earlier report are absent (5 of 5 timestamps checked: 0 matches each).
7. Copied the FLEET rows to a scratch file in the eval directory and read it in full with tldr body.
8. ticket_cli list: no other LEDGER-coded ticket is open, and no repair-agent card exists for key LEDGER:FLEET-DECLINE-STALL:daemon.

## Why resolved, not superseded or parked
The condition the ticket names (a FLEET-DECLINE-STALL row dispatched to a repair agent) is gone in the installed runtime. Evidence, all read-only:
- Items 4 to 6 above (fix released, installed 3.11.1, all 11 rows human).
- Review follow-up, run with CLAUDE_PROJECT_DIR set as the daemon runs: the installed _candidates() on the real ledger gives NO candidate for key LEDGER:FLEET-DECLINE-STALL:daemon. The 11 rows are older than the archived close time, which is now the floor, so nothing can re-file.
- The same code, fed the 11 real rows with no ticket open, gives code LEDGER-003, group human. That is the simulated routing for new rows (not an observed production card, since none is due).
- A live analogue: WORKER-STALLED (human-only actor) already shows as a candidate with group human and code LEDGER-003 in the real state.
The fix is released, so no TRDD and no source change is needed.

## Residual notes (not acted on)
- The board marker x48 is inferred, not verified, to be the open-ticket bump counter (TRDD-YRK51PGW). No code that renders the x-marker was found; the attribution rests on a docstring. Per-bump timestamps were not read.
- Re-filing is blocked for the existing 11 rows only. New FLEET rows inside the 7-day window would count again, and they route to the human group (LEDGER-003), not to repair.
- Sibling code FLEET-AWAITING-DISMISS (daemon.py task_session_liveness) is not in _HUMAN_ONLY_CODES, and the ledger has no real row for it. A github-issues advisory (#404) says it was carded as LEDGER-001; that text is external and unverified, not acted on. Candidate for a new ticket if such rows appear.
- The simulation runs were read-only by inspection of _candidates(), not by proof that importing the detector module has no side effects. The WORKER-STALLED candidate is an already-open ticket and is not evidence of a new routing decision.

## Changes made
None to source, memory, or git. Only the ticket verdict and this report. Scratch files: scratch-fleet-ledger-rows.txt and scratch-ticket-list.txt in the eval directory. One stray scratch file, /tmp/x-unused, was created by mistake and could not be removed under the no-delete limit.
