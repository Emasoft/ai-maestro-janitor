#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""SessionEnd hook — the janitor's teardown path (TRDD-TL6NL7MK).

Fires when a session TERMINATES (per-session, unlike the per-TURN Stop hook).
Verified against the installed CLI before building: the `SessionEnd` event name
is present in the 2.1.220 binary (strings probe, 2026-08-02), alongside the
other hook events the janitor already rides.

Exactly THREE side effects, each deliberate and decided against what already
exists (the card's "decide, do not assume"):

1. **USER-memory mirror sync** — `sync_user_memory_mirror()` otherwise runs only
   at SessionStart, so a session's OWN memory writes reach the uninstall-safe
   mirror a whole session late; an uninstall in that window loses them. Syncing
   at teardown closes the gap. The SessionStart call STAYS (it owns the RESTORE
   direction, which must happen at start); this one is the cheap steady-state
   refresh. Same THIN-harness gate as SessionStart: a harness (#J) session never
   writes outside the project.
2. **`session-clean-exit.ts` stamp** — a breadcrumb the fleet diagnostics can
   use to tell "this session ENDED cleanly at T" from "this session DIED"
   (fleet_scan/diagnose_root today cannot distinguish the two).
3. **Auto-commit pauses of this session end** (TRDD-NK0MF1P1) — a turn-end
   auto-commit pause made with `--until-session-end` by THIS session is cleared,
   so a forgotten off never outlives its session (owner order 2026-12-20). Every
   pause also has a TTL; this only ends it sooner. It reads `session_id` from the
   payload (else `CLAUDE_CODE_SESSION_ID`); an unreadable payload clears nothing.

What it deliberately does NOT do:
- **Never clears `rate-limited.flag` / `resume-after-compact.flag`** — those are
  PROJECT-scoped, not session-scoped, and they are the cross-session resume
  mechanism: the NEXT session's heartbeat consumes them and resumes the pending
  work. Clearing them at teardown would strand every resume that spans a
  restart. (`orphaned-resume-flag` watches for the genuinely orphaned ones.)
- **No state cleanup sweeps** — the purge detectors (reports-purge,
  trashcan-purge, seen-file caps) already own that; a duplicate here would be
  a second writer.
- **No stdout / additionalContext** (TRDD-K1RJUYGK's injection-budget rule) —
  the session is terminating, so there is no context to inject into anyway;
  side effects + stderr diagnostics only, the on-stop-failure shape.

Fail-open everywhere: a teardown fault must never turn a clean exit into an
error exit.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))


def main() -> int:
    # Read the hook payload (CC writes JSON). Side effects 1 and 2 are unconditional and never
    # look at it; side effect 3 only reads `session_id` from it, defensively (see below).
    raw = ""
    try:
        raw = sys.stdin.read()
    except Exception:  # noqa: BLE001 -- fail-open: payload is not load-bearing
        # why: the module must exit 0 (fail-open), so the catch stays broad;
        # one fixed-text stderr line replaces the silent pass.
        # why: with fd 2 closed sys.stderr is None, and print would write to stdout, the hook protocol
        # channel; so the write is skipped then. A broken stream raises OSError or ValueError below.
        try:
            if sys.stderr is not None:
                print("[on-session-end] stdin drain failed; teardown continues", file=sys.stderr)
        except (OSError, ValueError):
            pass

    try:
        import harness_backend  # noqa: PLC0415 -- sibling lib via the path insert
        import state  # noqa: PLC0415

        # Breadcrumb FIRST — the cheapest write, and the one fleet diagnostics
        # read; the mirror sync below may legitimately take longer.
        state.atomic_write(state.state_dir() / "session-clean-exit.ts", str(int(time.time())))

        # Mirror sync — same gate as SessionStart: a THIN-harness (#J) session
        # never writes outside the project (the server owns user-scope chores).
        if not harness_backend.is_harness_session():
            import memory_scopes  # noqa: PLC0415

            synced = memory_scopes.sync_user_memory_mirror()
            if synced:
                state.log_line("session-end", f"user-memory mirror: {synced}")
    except Exception as exc:  # noqa: BLE001 -- teardown must never break the exit
        print(f"[on-session-end] non-fatal: {exc}", file=sys.stderr)

    # 3. TRDD-NK0MF1P1: this session's until-session-end auto-commit pauses end with it. Its own
    # try block: a fault in side effects 1-2 must not keep a pause alive, nor the reverse.
    try:
        import json  # noqa: PLC0415

        payload = json.loads(raw) if raw.strip() else {}
        session = str(payload.get("session_id") or "") if isinstance(payload, dict) else ""
        session = session or os.environ.get("CLAUDE_CODE_SESSION_ID", "")
        if session.strip():
            import auto_commit  # noqa: PLC0415 -- sibling lib via the path insert

            for key in auto_commit.end_session(session):
                auto_commit.log_event(Path(key), "pause cleared: its session ended")
    except Exception as exc:  # noqa: BLE001 -- teardown must never break the exit
        print(f"[on-session-end] auto-commit pause cleanup non-fatal: {type(exc).__name__}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    # Bare main() (never sys.exit(main())) — the exit code must be 0 even if a
    # future edit makes main() return non-zero by accident; a SessionEnd hook
    # has nothing to veto.
    main()
