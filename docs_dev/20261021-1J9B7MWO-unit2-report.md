# TRDD-1J9B7MWO unit 2 report (2026-10-21)

STATE: code and tests done, nothing committed. ONE test is red and needs a one-line edit OUTSIDE the assigned files.

## The one open item (BLOCKED on scope)
tests/test_dispatch_phases.py::test_every_self_deduping_detector_is_on_the_roster_and_uses_emit_once fails:
`oauth-login-needed` is in `dispatch._SELF_DEDUPING_DETECTORS` (scripts/dispatch.py:1159-1166) and the test requires
members to contain `emit_once`. The detector no longer prints or dedupes, so it must LEAVE that roster (the roster
comment says membership means "every printed drift line is gated by emit_once"; this detector prints none).
Fix = delete the `"oauth-login-needed",` line at dispatch.py:1162. Not done: dispatch.py was not in my file list.
Full suite otherwise: 18823 passed, 2 skipped, 1 failed (that test). ruff, mypy, pyright all clean (pyright 0 errors).

## Step 0: _rotator_root() vs configured_rotator_home()
Verified by running both: identical path (…/oauth-rotator). They differ only when `CLAUDE_ROTATOR_HOME` (the tests' and
standalone seed-login override, holding a state.json) is set in the detector's environment but not the daemon's.

## What changed
- scripts/lib/rotator_alert.py: deleted drift_parts, _is_advisory, _AGENT_VISIBLE_CONDITIONS, _due, REPEAT_S and the
  rotator-alert-recent.json flap file. record_owner_remediation now records EVERY condition with condition/kind/slot
  (key = condition[:kind][:slot]; records older than 7 days pruned). New: notify_new_remediations (daemon scan, notifies each
  fresh record, REMEDIATION_FRESH_S=1800, once per episode), notify_session_tick_stalled, _episode_parts (rotation-stuck
  carries the stuck kind, capture-refused:<email> carries the slot). evaluate() no longer carries last_notified/notified in
  rotator-alert.json (sent-state lives only in notify-sent.txt). active_conditions/evaluate take check_tick.
  Readers of owner-remediation.json re-grepped (scripts, skills, commands, rules, hooks): only rotator_alert.py and the detector.
- scripts/lib/notify.py: notify_episode (episode key = sha256(condition,kind,slot), stored as `ep-<12hex>` lines in the SAME
  notify-sent.txt; check+record under one flock; record BEFORE deliver; refresh at most once per window/3; EPISODE_FLAP_S=3600;
  logs `notify-episode: sent condition=… kind=…` to daemon.log). _record_sent now takes an flock on a sidecar
  `notify-sent.txt.lock` (the trim replaces the file inode, so the lock cannot sit on the data file). `ep-` lines are excluded
  from the push content-hash set and from the 24 h cap count. The "[janitor]" prefix is added after sanitising (the sanitiser
  defangs "[janitor…]" into ⟦janitor⟧).
- scripts/daemon.py: _RotatorAlertThread (own thread, 60 s, never writes the heartbeat, not yielded to the server);
  task_oauth_rotator_beat is the bare tick; _evaluate_rotator_alert(check_tick). Started/stopped in main next to the other
  watch threads; `set_tick_yielded` mirrors the tick's yield state (see item 6).
- scripts/detectors/oauth-login-needed.py: all four drift prints, all notify.push calls (login, capture-stalled, stuck, topup),
  the stuck block (stuck_text remedy), _forget_resolved_stuck, dedupe/notify/hashlib/json imports removed. It only records
  (per-account records; urgency bucket is the kind, topup period is the kind) and stamps the topup. supervisor._slot_facts
  stays in the detector, not in the daemon loop. It calls notify_session_tick_stalled (item 5).
- scripts/lib/runaway_alert.py: docstring no longer names _phase_rotator_alert.

## Deviations to check
1. Item 5 uses notify.notify_episode, not notify.push: push's content-hash dedupe is permanent (a second tick-stalled episode a
   week later would be silenced forever) and push is capped at 3/day. The session path uses the SAME key as the daemon
   (`tick-stalled`), so N sessions + the daemon give one notification (test below).
2. The rotation-stuck verdict is no longer worded by the detector at all (the daemon already reads the same marker with the same
   1 h gate); the detector's own "oauth-rotation-stuck" record was dropped to avoid a duplicate notification.
3. Topup: the record is stamped immediately; if the daemon is down for >30 min after the record is written, that weekly
   notification is lost (the 7-day stamp has advanced).
4. owner-remediation.json is a read-modify-write by several processes without a lock (a lost update is re-written on the next
   heartbeat/60 s pass; not locked to keep scope small).

## Item 6: chore-coordination
oauth-rotator-tick is the only rotator chore in the yield list. The alert thread is NOT yielded, so when the ai-maestro server
owns the tick the daemon still evaluates and remains the single notifier (not zero, not two from the janitor side). Only the
tick-stalled check is switched off while yielded (the server's stamp is not ours to judge); the session-side watchdog still
covers a dead server. I cannot verify from this repo whether the ai-maestro server sends its own desktop notification.

## Tests (all real; notify's runner injected or a fake osascript executable)
tests/test_notify.py (+8): no-repeat, key=condition+kind+slot, flap window, ep lines vs cap, disabled, restart (module reload),
16 concurrent callers -> exactly one, concurrent-append (8 writers over a file already past the keep limit).
tests/test_rotator_alert.py: no-repeat over 5 days, per-slot, per-kind, flap, real restart (second process), detector record notified
once by daemon, session tick-stalled shares the daemon episode, every condition recorded, hung tick cannot suppress alarm (real
threads), server-owns-tick skips tick-stalled, scheduled task is the tick only. The two unit-1 dispatch asserts narrowed to
"rotator alert:", "stopped ticking", "janitor-doctor", with a runaway-kill positive control ("pid 4242" must print); renamed
test_dispatch_watchdog_prints_nothing_for_a_hung_daemon_without_an_alert_file.
tests/test_oauth_login_needed.py / test_oauth_login_topup.py / test_oauth_bootstrap.py rewritten to the record-only behaviour
(+ 3 real detector processes -> ONE banner).
Mutation checks (temporary edits, files restored byte-identical): always-new episode -> 17 red; slot dropped from key -> 2 red;
no lock -> 2 red (concurrent callers, concurrent append); no persistence -> 17 red; beat evaluates after tick -> 1 red;
alert thread no-op -> 3 red; check_tick ignored -> 1 red; session key differs -> 1 red. Old dispatch/old evaluate not restored
(the old code has no episode API, so the new tests cannot run against it).
Real ~/…/global-state/daemon.log: 0 "notify-episode" lines after the full suite (no leak).

## Item 8 sweep hits (claims that the heartbeat shows/nudges account items; NOT edited)
- skills/janitor-auto-manage-oauth-on/SKILL.md:62-63 ("surfaces, on the janitor heartbeat"), :190
- README.md:127 (oauth-login-needed row: "Surfaces the accounts that need a ONE-TIME human login")
- .claude/project/memory/oauth-rotation-renew-reauth-operations.md:79-81,133; oauth-rotation-renew-reauth-cascade.md:133,150;
  oauth-rotation-renew-reauth.md:30,72; janitor-architecture-detectors-and-resilience.md:47 ("heartbeat nudge" wording)
- skills/janitor-refresh-cc-logins/SKILL.md:50 ("heartbeat nudge fired")
- scripts/dispatch.py:1159-1166 roster (the open item above)
No rule file mentions a rotator drift line.

## Files
scripts/lib/rotator_alert.py, scripts/lib/notify.py, scripts/daemon.py, scripts/detectors/oauth-login-needed.py,
scripts/lib/runaway_alert.py, tests/test_notify.py, tests/test_rotator_alert.py, tests/test_oauth_login_needed.py,
tests/test_oauth_login_topup.py, tests/test_oauth_bootstrap.py

## Scope extension applied (coordinator-approved)
Removed `"oauth-login-needed",` from dispatch._SELF_DEDUPING_DETECTORS (scripts/dispatch.py) and added a one-line comment.
Results: pytest tests/test_dispatch_phases.py tests/test_rotator_alert.py tests/test_notify.py = 321 passed;
ruff check scripts tests = all passed; pyright = 0 errors. The previously red roster test now passes. Nothing committed.
