#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""Stop hook — the session token meter (TRDD-a4e41e89 Phase 1; widened by TRDD-DLI76AUC #4).

Fires at the end of EVERY turn, sums that turn's token usage from the transcript
tail, and appends one line to `$PROJECT/.janitor/state/token-meter.jsonl`, tagged
`heartbeat: true|false`. `/janitor-token-report` and the token-usage-anomaly
detector read it.

It used to log heartbeat turns ONLY. That made the janitor's own cost telemetry
blind to every INTERACTIVE turn — including a user-typed `/janitor-arm`, i.e.
precisely the turn TRDD-DLI76AUC set out to make cheaper, which could therefore
be argued about but not measured. The same blindness silently under-counted the
report's rolling 5h/7d window sums, since the user's own turns are usually the
expensive ones. Consumers that still want only the beat can filter on the tag;
they must default a MISSING tag to True, because every record written before this
change was a heartbeat.

TRDD-5AFVXQKS: this hook no longer launches a turn-boundary `/clear` (owner order
2026-11-27: Claude Code's own auto-compact is left alone; the janitor shrinks nothing).

This is a SEPARATE hook from the survival-critical on-stop / on-stop-failure
hooks ON PURPOSE: a meter bug must never be able to break rate-limit resume. It
reads only the transcript TAIL (never the whole multi-MB file), always exits 0,
and never raises — a failure here means one missing data point, nothing more.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def main() -> int:
    plugin_root = os.environ.get("CLAUDE_PLUGIN_ROOT", "").strip()
    if not plugin_root:
        return 0  # no plugin root → can't import lib; silently skip (never block)

    # Drain stdin (the Stop hook delivers a JSON payload with transcript_path).
    transcript_path = ""
    try:
        raw = sys.stdin.read()
    except Exception:
        raw = ""
    if raw:
        try:
            payload = json.loads(raw)
            if isinstance(payload, dict):
                transcript_path = str(payload.get("transcript_path") or "")
        except ValueError:
            transcript_path = ""
    if not transcript_path:
        return 0

    sys.path.insert(0, str(Path(plugin_root) / "scripts"))
    sys.path.insert(0, str(Path(plugin_root) / "scripts" / "lib"))

    # TRDD-ECHOKVZC: publish THIS session's pane -> transcript mapping on EVERY Stop (this hook
    # already fires at the end of every turn) so `pane_actuate.act` can find it when the fleet
    # actuator later considers typing into this pane -- without it, that actuator has no route
    # to `recently_interrupted` and bypasses the 300s user-interrupt cooldown. Best-effort: a
    # write fault must never break this hook, so every failure is swallowed here, independent
    # of the token-meter logic below.
    try:
        import user_intent  # noqa: PLC0415

        user_intent.record_pane_transcript(transcript_path)
    except Exception as exc:  # noqa: BLE001 -- a mapping-write fault must never break the hook
        # Coordinator review finding (TRDD-ECHOKVZC): a silently swallowed fault here would
        # leave the mapping never written, and `pane_actuate.act` would then fail open forever
        # with no trace. `scripts/lib` is already on `sys.path` (above), so `state` is reachable
        # in the common case; stderr is the fallback.
        try:
            from lib import state  # noqa: E402  -- local package, not PyPI

            state.log_line(
                "user_intent",
                f"record_pane_transcript failed in on-stop-token-meter: {type(exc).__name__}: {exc}",
            )
        except Exception:  # noqa: BLE001 -- defensive
            print(
                f"[on-stop-token-meter] record_pane_transcript failed: {type(exc).__name__}: {exc}",
                file=sys.stderr,
            )

    try:
        import token_meter  # noqa: E402
        from lib import state  # noqa: E402  -- local package, not PyPI

        usage = token_meter.tail_turn_usage(transcript_path)
        if usage is not None:
            state.init_state()
            # Same epoch reused for the sidecar write below -- it is the join key
            # `top_kind_totals` matches a fire-kind tag back to its token-meter.jsonl
            # record by (TRDD-NEVQOHGS box 3: the pinned schema forbids a `kind` field
            # on the record itself, see token_meter.append_kind_log's docstring).
            now_epoch = int(time.time())
            log_path = state.state_dir() / "token-meter.jsonl"
            token_meter.append_log(log_path, usage, now_epoch)
            token_meter.trim_log(log_path)
            if usage.is_heartbeat:
                kind = token_meter.detect_fire_kind(transcript_path)
                if kind is not None:
                    token_meter.append_kind_log(state.state_dir() / "token-meter-kind.jsonl", now_epoch, kind)
    except Exception as exc:  # never let the meter break a turn's completion
        sys.stderr.write(f"[on-stop-token-meter] skipped ({exc})\n")

    # Keep the -livebak mirror on the live token so the headless daemon can probe usage
    # (TRDD-G9Z8PXCM R2). Throttled to one check per 300 s with ZERO `security` processes in
    # between; its own try block, so a fault here can never break the Stop hook.
    try:
        sys.path.insert(0, str(Path(plugin_root) / "scripts" / "oauth_rotator"))
        import rotator  # noqa: E402
        from lib import state  # noqa: E402

        if state.is_truthy_env("CLAUDE_PLUGIN_OPTION_OAUTH_BEACON_REFRESH_ENABLED", True) and rotator.configured_rotator_home() is not None:
            rotator.refresh_beacon_if_stale_throttled()
    except Exception as exc:  # noqa: BLE001 -- never let the mirror refresh break a turn
        sys.stderr.write(f"[on-stop-token-meter] beacon refresh skipped ({exc})\n")

    # A Stop is proof the login works (Claude Code fires Stop only for a turn that ended
    # WITHOUT an API error; StopFailure replaces it): drop the `auth-failed` marker the
    # StopFailure hook left, using the SAME root resolver the daemon evaluates. Its own try
    # block, and a failure is logged, so it can never break the hook or hide silently.
    try:
        sys.path.insert(0, str(Path(plugin_root) / "scripts" / "oauth_rotator"))
        import rotator_alert  # noqa: E402
        import supervisor  # noqa: E402
        from lib import state  # noqa: E402

        try:
            rotator_alert.clear_auth_failed(supervisor._rotator_root())
        except Exception as exc:  # noqa: BLE001 -- logged, never raised
            state.log_line("token-meter", f"auth-failed marker not cleared: {exc!r}")
    except Exception as exc:  # noqa: BLE001 -- never let the marker clear break a turn
        sys.stderr.write(f"[on-stop-token-meter] auth-failed clear skipped ({exc})\n")
    return 0


if __name__ == "__main__":
    main()
