#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""second-autocommit — say that another autocommit plugin commits past the repository hooks (janitor#460).

A commit the janitor pre-commit gate had refused landed anyway: autocommit@claude-autocommit is a mod, and the git
commands of a mod run with the repository hooks off. The secret and UBS gate therefore only covers commits made by
hand or by the janitor. This detector only says so and prints the command that disables the other plugin.

The line repeats once a day while the plugin stays enabled (a single line per project would be lost on a background
heartbeat) and its key is forgotten when the plugin is disabled, so enabling it again is reported again.
"""

from __future__ import annotations

import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import auto_commit  # noqa: E402
import dedupe  # noqa: E402
import state  # noqa: E402
import trdd_common  # noqa: E402

NAME = "second-autocommit"


def _line(plugin: str) -> str:
    # WHY: the id is a key of a settings file the repository itself can write, and it goes into a command a reader may
    # run: keep only the characters a real plugin id has.
    shown = re.sub(r"[^A-Za-z0-9._@-]", "?", plugin)[:80]
    command = f"`claude plugin disable {shown}`"
    if plugin == auto_commit.HOOKLESS_AUTOCOMMITTER:
        return (
            f"[{NAME}] HIGH: plugin {shown} is enabled and commits with repository hooks off: {auto_commit.HOOKLESS_NOTE}. "
            f"{command} leaves the janitor hook-running auto-commit."
        )
    return f"[{NAME}] plugin {shown} is enabled beside the janitor auto-commit: both commit at turn end. {command} leaves the janitor one."


def main() -> int:
    state.init_state()
    root = auto_commit.repo_root_of(state.project_root())
    if root is None:
        return 0
    day = time.strftime("%Y-%m-%d")
    wanted = {}
    # WHY (janitor#460): in an opted-out repo neither the janitor nor claude-autocommit commits, so both lines would
    # be false. Not an early return: the old keys are still forgotten.
    others = [] if (root / auto_commit.OPT_OUT_FILE).exists() else auto_commit.other_autocommitters(root)
    for plugin in others:
        line = _line(plugin)
        wanted[f"{day}:{line}"] = line
    seen = state.state_dir() / f"{NAME}-seen.txt"
    try:
        old = set(seen.read_text(encoding="utf-8", errors="replace").splitlines())
    except OSError:
        old = set()
    # Forget what no longer holds (plugin disabled) and the keys of past days.
    dedupe.emit_forget_many(seen, old - set(wanted))
    for key, line in wanted.items():
        out = dedupe.emit_once(seen, key, line)
        if out:
            print(out)
    return 0


if __name__ == "__main__":
    sys.exit(trdd_common.exit_on_git_root_error(main, NAME))
