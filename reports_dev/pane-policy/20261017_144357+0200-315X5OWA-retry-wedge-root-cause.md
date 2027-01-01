# TRDD-315X5OWA: what retry_wedge is, and whether ESC can clear it (read-only)

Markers: VERIFIED = read and traced; INFERRED = not proven.

## 1. What retry_wedge is
- VERIFIED scripts/lib/session_liveness.py:42 `_RETRY_WEDGE_RE` = `retrying in ... attempt N/M`; scripts/lib/pane_state.py:130-141 classifies a status row matching it as `StatusKind.RETRY_WEDGE`, scope from `_wedge_scope` (pane_state.py:~108: session-limit / rate-limit(429) / else usage-limit). It keys on Claude Code's own retry-watchdog countdown, NOT on a queued message.
- VERIFIED fixtures tests/fixtures/pane_frames/: real-wedged-session-limit.txt `Session limit reached · Retrying in 2m 50s (2:10pm) · attempt 1/300`; real-wedged-fable-limit.txt `Fable limit reached · Retrying in 5h (Sep 8 at 5pm) · attempt 1/5` (with a queued `❯ /janitor-arm` row); real-wedged-rate-limit-429.txt `429 Rate limited · Retrying in 0s · attempt 5/300`. All three are an ACCOUNT/MODEL usage wall under the retry loop; input box empty except the fable one.

## 2. Does ESC clear it by construction? No.
- VERIFIED pane_policy.py `_rung` (wedge branch) -> `_flush_wedge(final_expect=WEDGE_GONE)`: ONE Step(keys="ESC", repeat_max=min(1+queued,5)), queued only counted when input_field.kind==QUEUED (empty field => repeat_max 1). `satisfied(WEDGE_GONE)` = status kind != RETRY_WEDGE. execute(): 3 iterations (retries=3), press once, re-read after each; fail if wedge still shown.
- ESC only cancels the in-flight retrying request. It cannot lift a session/usage/429 limit (the quota is account-side). Once the turn is cancelled, the next heartbeat/queued prompt re-hits the same wall and re-enters the retry line, so the next re-read within the ~9 s settle window shows retry_wedge again. A reset time of "5h" (fable fixture) makes ESC-clearance impossible by definition. (INFERRED mechanism for re-entry; the wall-is-account-side premise is VERIFIED by the fixtures' text.)
- The same ESC law succeeds once the wall is gone: ledger shows `rotation unwedge: ok (observed working)` right after rotation (llm-externalizer 2026-10-09 19:57:29) and `recovery_rung unwedge: ok` on 10-14 16:24/16:40 (docs_dev/20261017_114713+0200-315X5OWA-scope.md section 2, quoted from project ledgers; I did not re-read the ledgers myself).

## 3. Real failures
- The 2026-10-09 daemon.log lines are rotated away: ~/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state/daemon.log (1966 lines) and daemon.log.1 (starts 2026-10-16) contain ZERO `unwedge: failed` or `FIRE-FAILED esc_nudge` lines (grep -n, VERIFIED). daemon.log.1 only has `[frozen] attempt=0 REFUSED ... pane=api_error` (10-16 03:26, 03:43, 03:58) and `UNREACHABLE` (04:19-04:52): other bug, not this one.
- Surviving record (secondhand, from the existing scope file / board report, not re-read from the ledgers): llm-externalizer `recovery_rung unwedge: failed (observed retry_wedge)` 2026-10-09 19:30:06 and 19:45:13, then `rotation unwedge: ok` 19:57:29 (a rotation cured it); also 10-14 15:48:05 failed then ok 16:24:34; CLAUDE-PLUGIN-VALIDATION 10-14 17:18, 18:07; ghbook 09-14 three failures. The ai-maestro 19:21:26/19:40:46/19:56:23 lines per the card (reports/board/20261011_005026+0200-testing-sweep.md) are not corroborated by a ledger.
- Pane classification lines around the failures: none retrievable (the old build logs only `observed retry_wedge`; reads=/presses= from 36287c9c ship only after publish + plugin update, pane_policy.py execute, verified in source ~lines 536-548).

## 4. Root causes ranked
1. M1 (most likely, INFERRED-strong): usage/session wall persists, ESC cannot remove it. Supported by fixtures (account-side limit text), failures that end only when a rotation or window reset lands, and the 1-press-then-3-reads shape.
2. M2 (VERIFIED code defect, secondary): unqueued wedge gets repeat_max 1, contradicting fleet_inject's documented "second press if still shown". Cannot explain failures that a rotation fixes, so it is not the root cause of those; only a second ESC would not lift a quota.
3. Gap that makes M1 costly (VERIFIED by scope/measure reports, daemon.py:2097-2122): `request_rotator_tick('retry-wedged-esc')` is only requested for diagnosis `retry_wedged`; a `frozen` diagnosis at a retry_wedge screen requests none, yet the failed fire charges an attempt (toward crash_loop/FLEET-GIVE-UP).

## 5. Where the remedy belongs
- TRDD-BBGDUCSE (early rotation), not more ESC. Do NOT change the ESC step/expectation in 315X5OWA for M1: no keystroke can satisfy WEDGE_GONE while the wall is up.
- Minimal fix: in daemon.py, after act() returns FAILED with touched and last observed == retry_wedge AND pane scope in {usage-limit, session-limit, rate-limit} (never a plain API/network error; use the same discriminator as retry_wedged), call gs.request_rotator_tick; log it in the FIRE-FAILED line. BBGDUCSE's own five pre-build conditions (dedupe bound ~1 probe/60s verified in measure report; decide whether attempts stay charged) still apply.
- 315X5OWA: keep diagnostic only until the first post-publish `unwedge: failed (... reads=...; presses=...)` line; if reads show `retry_wedge` x3 with presses=1, close 315X5OWA as "explained: wall persists, see BBGDUCSE"; M2's floor-of-2 presses is optional and low value.
- Next unblocked action: publish via scripts/publish.py (user-gated) so reads= reaches daemon.log.

## 6. Unverified
No frame captured at a real failure; whether the ESC'd turn re-wedges (M1 mechanism) is not directly observed. Ledgers and card ai-maestro lines were not re-read by me.
