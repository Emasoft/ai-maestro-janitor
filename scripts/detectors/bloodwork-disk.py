#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""bloodwork-disk — report disk use from the Bloodwork CLI (janitor#463). macOS only, report only.

Bloodwork (needle-tools/bloodwork) keeps its own index, so it says where the disk space went without a `du` over
millions of files. This detector prints one line when free space is low (with the biggest agent temporary folders and
rebuildable folders) or when this session left more than 1 GiB behind. It never deletes: only the owner may. It runs
hourly for the session part; the disk part runs at most once a day.

WHAT IS NEVER CALLED. Bloodwork 1.2.0 has no CLI: with no argument, `--help` or `-h` it may start the app and exit 0,
so the only probe is `help`, which exits 1 there. `keys` lists secrets found in transcripts and is never called.

The JSON field names come from bloodwork/cli.blood on its main branch; no release had the CLI when this was written.
An answer of another shape is one log line and no output.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import dedupe  # noqa: E402
import global_state  # noqa: E402
import state  # noqa: E402

NAME = "bloodwork-disk"
APP_BINARY = Path("/Applications/Bloodwork.app/Contents/MacOS/bloodwork")
MIN_FREE_FRACTION = 0.10
MIN_DAYS_LEFT = 7
SESSION_BYTES = 1 << 30
TOP = 3
CALL_TIMEOUT_S = 20
DISK_EVERY_S = 86400


class UnknownShape(ValueError):
    """Bloodwork answered something this reader does not know."""


def _binary() -> str | None:
    """The binary inside the app bundle. The bundle is required: a `bloodwork` elsewhere on PATH is not this tool, and
    1.2.0 run through a symlink looks for its model beside the symlink."""
    for candidate in (shutil.which("bloodwork"), str(APP_BINARY)):
        if candidate:
            real = Path(os.path.realpath(candidate))
            if "Bloodwork.app" in real.parts[:-1] and os.access(real, os.X_OK):
                return str(real)
    return None


def _run(binary: str, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            [binary, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
            stdin=subprocess.DEVNULL, timeout=CALL_TIMEOUT_S, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def _ask(binary: str, *args: str) -> dict[str, Any] | None:
    """One `--json` answer; None when bloodwork says it cannot answer. The exit code is not read: `left --all` and
    `spare` exit 1 with a valid empty answer."""
    proc = _run(binary, *args, "--json")
    if proc is None:
        # A slow call (it weighs folders) drops its own part only, never the low-disk line.
        state.log_line(NAME, f"{args[0]}: no answer within {CALL_TIMEOUT_S} s")
        return None
    try:
        data = json.loads(proc.stdout)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise UnknownShape(args[0])
    if isinstance(data.get("error"), str):
        state.log_line(NAME, f"{args[0]}: bloodwork answered with an error")
        return None
    return data


def _int(data: dict[str, Any], key: str) -> int:
    value = data.get(key)
    if type(value) is not int:
        raise UnknownShape(key)
    return value


def _rows(data: dict[str, Any], key: str) -> list[tuple[str, int]]:
    rows = data.get(key)
    if not isinstance(rows, list) or not all(isinstance(r, dict) and isinstance(r.get("path"), str) for r in rows):
        raise UnknownShape(key)
    return [(r["path"], _int(r, "bytes")) for r in rows]


def _clean(text: str) -> str:
    # WHY: a folder name is text anybody can choose, and this line enters the model context. No backtick: the line
    # marks the janitor's own commands with them.
    text = text.encode("utf-8", "replace").decode("utf-8").replace("`", "")
    return " ".join(state.sanitize_for_drift_line(text).split())[:200]


def _gib(size: int) -> str:
    return f"{size / 1024**3:.1f} GiB"


def _biggest(rows: list[tuple[str, int]]) -> str:
    # Quoted, so a folder name never reads as part of the janitor's own sentence (janitor#463).
    return ", ".join(f"{_clean(path)!r} {_gib(size)}" for path, size in sorted(rows, key=lambda r: -r[1])[:TOP])


def _disk_section(binary: str) -> str | None:
    disk = _ask(binary, "disk")
    if disk is None:
        return None
    free, size, days = _int(disk, "free"), _int(disk, "size"), disk.get("days_left")
    if days is not None and type(days) not in (int, float):
        raise UnknownShape("days_left")
    if free >= size * MIN_FREE_FRACTION and (days is None or days >= MIN_DAYS_LEFT):
        return None
    text = f"free space is low: {_gib(free)} of {_gib(size)}"
    if days is not None:
        text += f", about {days:g} days left"
    temporary = _ask(binary, "left", "--all")
    if temporary is not None and (rows := _rows(temporary, "left")):
        text += f"; biggest temporary folders of agent sessions: {_biggest(rows)}"
    spare = _ask(binary, "spare")
    if spare is not None and (rows := _rows(spare, "folders")):
        text += f"; {_gib(_int(spare, 'bytes'))} can be made again, biggest: {_biggest(rows)}"
    return text + " (look with `bloodwork disk`, `bloodwork left --all`, `bloodwork spare`)"


def _session_section(binary: str, session: str) -> str | None:
    left = _ask(binary, "left", session)
    if left is None:
        return None
    total = _int(left, "left_bytes")
    if total <= SESSION_BYTES:
        return None
    text = f"{_gib(total)} was made while this session ran and is still there"
    if rows := _rows(left, "left"):
        text += f", biggest: {_biggest(rows)}"
    return text + f" (look with `bloodwork left {session}`)"


def _report() -> None:
    # WHY (janitor#463): passes are hourly so that a session is checked while it runs. The disk part weighs more and
    # keeps its own once-a-day stamp, per project like the dispatcher's.
    stamp = state.state_dir() / f"{NAME}-disk-last.ts"
    every = state.coerce_int(os.environ.get("CLAUDE_PLUGIN_OPTION_BLOODWORK_DISK_INTERVAL"), DISK_EVERY_S)
    disk_due = int(time.time()) - state.read_int_state(stamp, 0) >= every
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    # A plain id only: it becomes an argument of the CLI and part of a command the owner may copy.
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", session):
        session = ""
    if not (disk_due or session):
        return
    binary = _binary()
    if binary is None:
        return
    probe = _run(binary, "help")
    if probe is None or probe.returncode != 0:
        return
    found: list[tuple[str, str | None]] = []
    if disk_due:
        # Stamped first: an answer of unknown shape must not bring the disk calls back on every pass.
        state.atomic_write(stamp, str(int(time.time())))
        found.append(("disk", _disk_section(binary)))
    if session:
        found.append((session, _session_section(binary, session)))
    # WHY machine-wide: the disk is one for every project, so a per-project seen-file would repeat it in each session.
    seen = global_state.global_state_dir() / f"{NAME}-seen.txt"
    day = time.strftime("%Y-%m-%d")
    fresh = [text for key, text in found if text and dedupe.emit_once(seen, f"{day}:{key}", text)]
    if fresh:
        print(f"[{NAME}] {'; '.join(fresh)}. Report only, nothing was deleted.")


def main() -> int:
    if sys.platform != "darwin":
        return 0
    state.init_state()
    try:
        _report()
    except UnknownShape as exc:
        state.log_line(NAME, f"unknown answer shape ({exc}); nothing reported")
    return 0


if __name__ == "__main__":
    sys.exit(main())
