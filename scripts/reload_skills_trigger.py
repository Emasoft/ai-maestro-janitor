#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""Backing script for /janitor-reload-skills (analogue of reload_trigger.py).

Fires a DETACHED, delayed /reload-skills at THIS session's own pane (tmux or
iTerm, via `terminal_trigger.send_self_command`) so the agent can pick up
freshly installed STANDALONE (non-plugin) skills and commands WITHOUT the
human typing the command. Claude Code's `/reload-plugins` only reloads
skills/commands bundled INSIDE a plugin; a standalone skill or command dropped
into `~/.claude/skills`, `.claude/skills`, `~/.claude/commands`, etc. (local /
project / user scope, not part of any plugin) is picked up by `/reload-skills`
instead. The Skill tool refuses built-in slash commands, so — exactly like the
reload trigger — the only working path is to type the command into this session's
own pane.

Like the reload trigger there is NO resume directive: /reload-skills reloads standalone
skills/commands in place and does NOT discard the conversation, so nothing needs to be
recorded for an auto-resume — the turn simply continues after the reload.

The delay + detach are load-bearing: the script must NOT be killed by the ESC it may
send, so it returns immediately and the keystrokes fire ~delay seconds later (after the
agent ends its turn). It targets ONLY this session's own pane — never other panes —
so concurrent Claude instances are untouched.

SOFT is the default (TRDD-0GPQROC1): /reload-skills is TYPED and ENQUEUED so it runs
after the current turn ends, never interrupting in-flight work. `--hard` presses ESC
first when the reload must happen immediately.

When no channel can be driven (no tmux pane, no iTerm session id), self-trigger
isn't available: the script prints NO_ITERM and the skill asks the user to run
/reload-skills manually.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(_SCRIPTS / "lib"))
import state  # noqa: E402  -- the skills-reload ack rollback (janitor#257)
import terminal_trigger  # noqa: E402

RELOAD_SKILLS_CMD = "/reload-skills"


def _undeliverable(why: str) -> None:
    """The skills reload could NOT be typed — print the legacy marker AND un-consume the signal.

    `[janitor-reload-skills]` is emitted once per skills-reload generation and its ack advances
    at EMISSION time, so any non-delivery silently eats the only signal that a reload was needed.
    Identical defect and identical discipline as the plugin-reload trigger — the full rationale
    lives on `reload_trigger._undeliverable`; keep the two in step.
    """
    state.rollback_marker_ack(
        "skills-reload-acked.ts", actor="reload-skills-trigger", why=why
    )
    print("NO_ITERM")


def main() -> int:
    ap = argparse.ArgumentParser(description="Self-trigger /reload-skills at this session's pane.")
    ap.add_argument(
        "--delay",
        type=float,
        default=2.0,
        help="seconds to wait before sending ESC -> /reload-skills (lets the turn settle)",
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
        "a skills reload is rarely that urgent, so this is opt-in",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="print the plan, but do NOT fire osascript (for tests)",
    )
    args = ap.parse_args()
    # SOFT is the default (TRDD-0GPQROC1): typed while the agent is mid-turn, the
    # command ENQUEUES and runs at the turn boundary — no in-flight work is lost.
    esc_first = args.hard

    # send_self_command drives both tmux and iTerm directly (TRDD-db169d9e R3); only a
    # channel it cannot resolve at all falls through to `_undeliverable` below.
    # NO PRESENCE CANCEL (owner directive 2026-08-02, migrated here 2026-08-13 — janitor#257).
    # See `reload_trigger._undeliverable` for the full rationale: presence now DEFERS at the
    # pane (8 s per keystroke, never stops trying) instead of cancelling here, so this send is
    # never refused for presence and `USER_PRESENT` cannot come back.
    sent = terminal_trigger.send_self_command(
        RELOAD_SKILLS_CMD,
        delay_s=args.delay,
        esc_first=esc_first,
        dry_run=args.dry_run,
        respect_user_presence=False,
    )
    if sent.startswith("FIRED:"):
        print("RELOAD_SKILLS_FIRED")
    elif sent.startswith("DRY_RUN:"):
        print(f"DRY_RUN {sent.split(':', 1)[1]}")
    else:  # no channel this module can drive, or a present user — can't auto-send; ask the human
        _undeliverable(f"no automatable terminal ({sent})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
