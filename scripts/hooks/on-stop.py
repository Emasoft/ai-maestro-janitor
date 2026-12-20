#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""Stop hook — Python port of on-stop.sh.

Fires when Claude completes a turn successfully (main agent only; subagents fire SubagentStop).

Since TRDD-NK0MF1P1 (owner order 2026-12-20: "i want the commit to be done at every turn") it
starts the janitor's turn-end auto-commit: scripts/lib/auto_commit.py runs the cheap gates on the
Stop payload (background_tasks still writing, the agent-callable pause, the per-project opt-out)
and starts a DETACHED worker for the commit itself, so this hook returns within its 10 s budget
however long the repo's own commit hooks take. It lives here, and not in a mod, because the
wiring gate (tests/test_secret_shield_wiring_gate.py) keeps hooks/hooks.json free of any modules
entry but the nudge one while TRDD-2V7OAUPE's blockers are open.

The previous implementation refreshed a `last-activity.ts` timestamp that no detector ever read;
that stays removed. The hook intentionally does NOT clear `rate-limited.flag` either — that
belongs to the heartbeat itself, since a successful turn after a rate-limit is exactly the signal
that triggers the dispatch [janitor-resume] emission on the next fire.

It prints nothing on stdout (a Stop hook's stdout can be read as a decision) and never blocks the
stop: every fault ends in exit 0 with one fixed-text stderr line.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> int:
    # All side-effecting code lives inside main() so the hook script is safely importable (no
    # module-scope sys.exit).
    raw = ""
    try:
        if not sys.stdin.isatty():
            raw = sys.stdin.read()
    except (OSError, ValueError):
        raw = ""
    plugin_root = os.environ.get("CLAUDE_PLUGIN_ROOT", "").strip()
    if not plugin_root:
        print("[on-stop] CLAUDE_PLUGIN_ROOT unset; skipping", file=sys.stderr)
        return 0
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
        import auto_commit  # noqa: PLC0415 -- sibling lib via the path insert

        auto_commit.on_stop(raw)
    except Exception as exc:  # noqa: BLE001 -- a fault here must never turn a finished turn into an error
        # why: with fd 2 closed sys.stderr is None, and print would write to stdout, the hook protocol
        # channel; so the write is skipped then. A broken stream raises OSError or ValueError below.
        try:
            if sys.stderr is not None:
                print(f"[on-stop] auto-commit skipped: {type(exc).__name__}", file=sys.stderr)
        except (OSError, ValueError):
            pass
    return 0


if __name__ == "__main__":
    # Bare main() — see on-stop-failure.py for the rationale.
    main()
