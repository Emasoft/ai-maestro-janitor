"""The part of a heartbeat that the session waits for (TRDD-W6519LJV, owner order 2026-12-26: it must be instantaneous).

A fire used to run about 80 detectors one after the other while the session waited, minutes on a busy machine. Now a fire
prints what the last run of the chores found, starts the next run in a process of its own, and ends. dispatch.py calls
run() before its heavy imports, and chores() as the body of that other process.

Output and lock are kept per session: a marker such as [janitor-reload] is meant for one session only.
"""

from __future__ import annotations

import contextlib
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

try:
    import fcntl
except ImportError:  # Windows: no lock, so the caller keeps the one-process way
    fcntl = None  # type: ignore[assignment]

import bg_session  # sibling in scripts/lib/
import state  # sibling in scripts/lib/

CHORES_ARG = "--chores"
NOTICE = "cut-off.txt"
# One run of the chores may take this long; TRDD-X3SULDUH: it had no limit of its own.
CHORES_LIMIT_S = 1200
# A session that has not taken its result for so long has ended, or sleeps; a live one fires every few minutes.
_ENDED_AFTER_S = 6 * 3600
_QUIET = "[janitor-quiet]"
_MARKER = re.compile(r"\[janitor-[a-z-]+\]")


def _folder() -> Path:
    session = re.sub(r"[^A-Za-z0-9-]", "", os.environ.get("CLAUDE_CODE_SESSION_ID", ""))[:36] or "unknown"
    return state.state_dir() / "heartbeat" / session


def run(dispatch: Path) -> int | None:
    """One fire: print, start the chores, end. None when the caller must do the whole fire itself.

    That is so for what must act in this very fire and is quick there: a machine-wide stop, and a rate limit that has
    cleared. And where the split is not possible: no lock on this system, or a state folder that cannot be written."""
    if bg_session.is_janitor_bg_session():
        return 0
    if (state.state_dir() / "rate-limited.flag").is_file() or _stopped():
        return None
    folder = _folder()
    cut_off = _cut_off(folder)
    if fcntl is None:
        print("\n".join(cut_off), end="\n" if cut_off else "")
        return 0 if cut_off else None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        # Alone in its fire: every line after [janitor-resume] is read as part of it. The findings wait for the next one.
        lines = cut_off or _tidy([*_inherit(folder), *_take(folder)])
        state.log_line("heartbeat-fires", f"fire epoch={int(time.time())}")
        _start(dispatch, folder)
    except OSError as exc:
        if cut_off:
            print("\n".join(cut_off))
            return 0
        sys.stderr.write(f"ai-maestro-janitor: the heartbeat could not be split ({type(exc).__name__}: {exc}); running it whole\n")
        return None
    print("\n".join(lines))
    return 0


def _stopped() -> bool:
    import global_state  # noqa: PLC0415 - only a fire needs it

    return global_state.kill_switch_present()


def _cut_off(folder: Path) -> list[str]:
    """The notice that cut_off.py left at the restart of this session, delivered once (TRDD-2880UP74)."""
    taken = folder / "cut-off.sent"
    try:
        os.replace(folder / NOTICE, taken)
        lines = taken.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:  # no restart cut anything off
        return []
    return ["[janitor-resume]", *lines]


def _take(folder: Path) -> list[str]:
    """The lines of the finished runs, each delivered once.

    Renamed before it is read: the detectors have noted these lines as told, so a crash here loses a line rather than
    telling it at every fire. Never dropped for its age, for the same reason."""
    lines: list[str] = []
    for done in sorted(folder.glob("out-*.txt")):
        taken = done.with_suffix(".sent")
        done.rename(taken)
        lines += taken.read_text(encoding="utf-8", errors="replace").splitlines()
        taken.unlink()
    return lines


def _inherit(own: Path) -> list[str]:
    """What the chores of ended sessions found and nobody was told.

    Without the markers, which were meant for that session. Its detectors have noted the findings as told, so they
    would be lost with it. The folder stays: it holds an empty lock file."""
    lines: list[str] = []
    for done in own.parent.glob("*/out-*.txt"):
        folder = done.parent
        if folder == own or time.time() - done.stat().st_mtime < _ENDED_AFTER_S:
            continue
        with contextlib.suppress(FileNotFoundError):  # taken by another session at this moment
            lines += [line for line in _take(folder) if not _MARKER.fullmatch(line)]
    return lines


def _tidy(lines: list[str]) -> list[str]:
    """One [janitor-quiet] at most, first, and only when no other marker is there."""
    lines = [line for line in lines if line.strip()]
    if any(_MARKER.fullmatch(line) and line != _QUIET for line in lines):
        return [line for line in lines if line != _QUIET]
    return [_QUIET, *(line for line in lines if line != _QUIET)]


def _hold(lock: TextIO) -> bool:
    """True when this process now holds the lock; False when another run holds it, or where there is no such lock (Windows)."""
    if fcntl is None:
        return False
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _start(dispatch: Path, folder: Path) -> None:
    """Start the chores unless a run of this session is still at work."""
    with open(folder / "lock", "a", encoding="utf-8") as lock:
        if not _hold(lock):
            return
    # Its own session, so that the end of this fire, or of the turn, does not take it along.
    subprocess.Popen(
        [str(dispatch), CHORES_ARG], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
    )


class _TimeUp(Exception):
    pass


def chores(whole_fire: Callable[[], int]) -> int:
    """Run `whole_fire` with its output kept for the next fire. The file appears only when the run is over."""
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    lock = open(folder / "lock", "a", encoding="utf-8")  # noqa: SIM115 - held until this process ends
    if not _hold(lock):
        return 0
    for left in folder.glob("run-*.tmp"):
        left.unlink(missing_ok=True)  # of a run that was killed: half a result is no result
    part = folder / f"run-{os.getpid()}.tmp"

    def _time_up(_signum: int, _frame: object) -> None:
        raise _TimeUp

    out = open(part, "w", encoding="utf-8")  # noqa: SIM115 - replaced as stdout for the rest of this process
    os.dup2(out.fileno(), 1)
    signal.signal(signal.SIGALRM, _time_up)
    signal.alarm(CHORES_LIMIT_S)
    code = 0
    try:
        code = whole_fire()
    except _TimeUp:
        state.log_line("dispatch", f"the chores of one heartbeat were ended after {CHORES_LIMIT_S} s; the rest runs at the next one")
    finally:
        signal.alarm(0)
        sys.stdout.flush()
        os.replace(part, folder / f"out-{time.time_ns()}.txt")
    return code
