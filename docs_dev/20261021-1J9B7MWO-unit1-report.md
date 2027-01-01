# TRDD-1J9B7MWO unit 1 report

Changed (no git): scripts/dispatch.py (deleted _phase_rotator_alert, 60 lines, and its call in main(); replaced by a comment citing TRDD-1J9B7MWO; trimmed stale phase-0.45 comment lines), tests/test_rotator_alert.py (3 dispatch tests rewritten to assert NO rotator text with an alert file / stale tick; the watchdog tests were the only ones asserting the line).
Advisory-stamp branch (rotator-alert-advisory-printed.txt) went with the function; hashlib still used elsewhere (ruff clean).
Note: the dispatch tests live in test_rotator_alert.py (unit 2's file); only those dispatch tests were touched, drift_parts tests untouched.

Brief B: the deleted function had NO desktop-notification path (only print + _log_drift_printed + advisory stamp). Nothing to preserve; the daemon (scripts/daemon.py _evaluate_rotator_alert -> rotator_alert.evaluate) owns the notification. The tick-stalled session watchdog (drift_parts) is now dead code in lib/rotator_alert.py: unit 2. So a hung daemon now produces no notification at all (no one to notify) - flagged for the coordinator.

Checks: ruff clean; mypy success (540 files; only notes); pyright 0 errors; pytest tests/test_rotator_alert.py tests/test_dispatch_phases.py 299 passed.
Mutation: not run live; by reasoning, old code printed "rotator alert: the account rotator has stopped ticking" for the stale-tick tests, so the rewritten asserts (`"rotator" not in out.lower()`) fail on the old code.

Sweep _phase_rotator_alert remaining: scripts/lib/runaway_alert.py:5 (docstring mention, stale; outside scope).

Sweep of other readers (rotator-alert.json / ALERT_NAME / drift_parts), non-edited:
- scripts/daemon.py:1197 docstring only; daemon _evaluate_rotator_alert writes the file; no agent context.
- scripts/lib/runaway_alert.py ALERT_NAME = runaway-alert.json (different file, runaway broadcast; still printed by _phase_runaway_alert, unrelated).
- scripts/lib/rotator_alert.py drift_parts: now has no caller in scripts (unit 2).
- rotator_alert users: hooks on-stop-failure.py / on-stop-token-meter.py write/clear markers only (no stdout); rotator.py, slot_capture_browser.py write/clear refusal markers; detectors/oauth-login-needed.py:402 uses stuck_text for `remedy` (detector message - may reach the findings ledger/drift; unit 2/coordinator should check whether that text is surfaced).
- skills/ and commands/: no hits.
