#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""Backing script for /janitor-reload-plugins.

Fires a DETACHED, delayed /reload-plugins at THIS session's own pane (tmux or
iTerm, via `terminal_trigger.send_self_command`) so the agent can pick up
freshly auto-updated plugin hooks/skills WITHOUT the human typing the command.
The heartbeat's `[janitor-reload]` marker asks the agent to "silently run
/reload-plugins", but the Skill tool refuses built-in slash commands — so the
only working path is to type the command into this session's own pane.

SOFT is the default (TRDD-0GPQROC1): the command is typed without ESC, so it
ENQUEUES and runs after the current turn ends — a reload is never worth killing
the in-flight turn. `--hard` presses ESC first when the reload must happen NOW.

There is NO resume directive: /reload-plugins reloads plugin code in place and does NOT
discard the conversation, so nothing needs to be recorded for an auto-resume — the turn
simply continues after the reload.

The delay + detach are load-bearing: the script must NOT be killed by the ESC it
may send, so it returns immediately and the keystrokes fire ~delay seconds
later (after the agent ends its turn). It targets ONLY this session's own pane
— never other panes — so concurrent Claude instances are untouched.

When no channel can be driven (no tmux pane, no iTerm session id), self-trigger
isn't available: the script prints NO_ITERM and the skill asks the user to run
/reload-plugins manually.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_SCRIPTS / "lib"))
import state  # noqa: E402  -- the reload-ack rollback (janitor#257)
import terminal_trigger  # noqa: E402

RELOAD_CMD = "/reload-plugins --force"


def _undeliverable(why: str) -> None:
    """The reload could NOT be typed — print the legacy marker AND un-consume the signal.

    janitor#257 found this rollback attached to the presence cancel, which was the wrong
    outcome to attach it to (that cancel is now gone entirely — presence defers at the pane,
    it never refuses). The defect it fixes is real and OUTLIVES the cancel: `[janitor-reload]`
    is once-per-reload-generation and `dispatch` advances its ack at EMISSION time, before
    delivery can possibly be known. So any non-delivery silently consumes the only signal that
    a reload was needed — the session keeps running stale plugin code with nothing left to say
    so, and "asked the human, who never did it" is indistinguishable from "reloaded".

    Rolling the ack back makes the next fire re-emit. It applies to the outcomes only knowable
    AFTER the marker is out, which is why they must be UNDONE rather than withheld. Rollback
    semantics (why 0, why an absent
    stamp stays absent) live in `state.rollback_marker_ack` — shared with the skills trigger,
    which has the same emission-time ack and the same delivery failure modes.
    """
    state.rollback_marker_ack("reload-acked.ts", actor="reload-trigger", why=why)
    print("NO_ITERM")


def main() -> int:
    ap = argparse.ArgumentParser(description="Self-trigger /reload-plugins at this session's pane.")
    ap.add_argument(
        "--delay",
        type=float,
        default=2.0,
        help="seconds to wait before sending ESC -> /reload-plugins (lets the turn settle)",
    )
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument(
        "--soft",
        action="store_true",
        help="deprecated no-op alias — SOFT (enqueue, no ESC) is now the default "
        "(TRDD-0GPQROC1, user directive 2026-07-10)",
    )
    mode.add_argument(
        "--hard",
        action="store_true",
        help="press ESC first — interrupt the in-flight turn so the reload runs NOW; "
        "a reload is rarely that urgent, so this is opt-in",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="print the plan, but do NOT fire osascript (for tests)",
    )
    args = ap.parse_args()
    # SOFT is the default (TRDD-0GPQROC1): typed while the agent is mid-turn, the
    # command ENQUEUES and runs at the turn boundary — no in-flight work is lost.
    # A reload never justifies killing the caller's own turn; --hard restores ESC.
    esc_first = args.hard

    # send_self_command drives both tmux and iTerm directly (TRDD-db169d9e R3); only a
    # channel it cannot resolve at all falls through to `_undeliverable` below.
    # NO PRESENCE CANCEL (owner directive 2026-08-02, migrated here 2026-08-13 — janitor#257).
    # This used to gate on `user_intent.injection_allowed` and, on refusal, `print("USER_PRESENT")`
    # and return. That is the retired one-shot model: it handed the work back to the human it
    # exists to relieve, and the owner's replacement has exactly one input — the last keystroke.
    # Presence now DEFERS at the pane level inside `terminal_trigger.inject_until_sent`: wait for
    # an empty field, stop the instant a key is pressed, push 8 s ahead per keystroke, and NEVER
    # stop trying. So the send is never refused for presence and `USER_PRESENT` cannot come back.
    sent = terminal_trigger.send_self_command(
        RELOAD_CMD,
        delay_s=args.delay,
        esc_first=esc_first,
        dry_run=args.dry_run,
        respect_user_presence=False,
    )
    if sent.startswith("FIRED:"):
        print("RELOAD_FIRED")
    elif sent.startswith("DRY_RUN:"):
        print(f"DRY_RUN {sent.split(':', 1)[1]}")
    else:  # no channel this module can drive, or a present user — can't auto-send; ask the human
        _undeliverable(f"no automatable terminal ({sent})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
