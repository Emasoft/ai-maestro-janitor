"""Run safety of one heartbeat run (TRDD-OM29HYP7 step a, TRDD-X3SULDUH).

One run per project (a flock), a time limit for the whole run with a queue of the detectors
it put off, and the JSON result of ``dispatch.py --json``. All state stays in the caller: the
functions here keep nothing between runs outside the project's state folder.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import time
from pathlib import Path
from typing import Any

import state

try:
    import fcntl
except ImportError:  # pragma: no cover -- Windows has no flock
    fcntl = None  # type: ignore[assignment]

LOCK_FILE = "heartbeat-run.lock"
PUT_OFF_FILE = "detectors-put-off.txt"
# Below the 280 s after which a caller was seen to cut a run.
DEFAULT_RUN_TIMEOUT = 240
# With less than this left no detector starts: it would be killed before doing anything, and
# then count as cut although it never had a turn.
MIN_DETECTOR_SECONDS = 1.0
_PLUGIN_JSON = Path(__file__).resolve().parents[2] / ".claude-plugin" / "plugin.json"


def _log(message: str) -> None:
    """A log line that can never stop the heartbeat."""
    with contextlib.suppress(OSError, RuntimeError, ValueError):  # all that log_line raises
        state.log_line("dispatch", message)


def run_lock() -> contextlib.AbstractContextManager[object] | None:
    """Take this project's run lock without waiting. None means another run holds it.

    The kernel drops a flock when its holder dies, so a crash leaves nothing to clean up; the
    file is never removed (removing it would let two runs lock two different files). A lock
    file that cannot be used does not stop the heartbeat.
    """
    if fcntl is None:
        _log("run lock: no flock on this system; running without it")
        return contextlib.nullcontext()
    handle = None
    try:
        handle = open(state.state_dir() / LOCK_FILE, "ab")  # noqa: SIM115 -- the caller closes it
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        if handle is not None:
            handle.close()
        return None
    except OSError as exc:
        if handle is not None:
            handle.close()
        _log(f"run lock unavailable ({exc}); running without it")
        return contextlib.nullcontext()
    return handle


def run_limit() -> int:
    """Seconds one whole run may take. Unset, 0 or garbage means the default."""
    raw = os.environ.get("CLAUDE_PLUGIN_OPTION_HEARTBEAT_RUN_TIMEOUT")
    return state.coerce_int(raw, DEFAULT_RUN_TIMEOUT) or DEFAULT_RUN_TIMEOUT


def read_put_off() -> list[str]:
    """The detectors earlier runs put off, the one that has waited longest first."""
    try:
        text = (state.state_dir() / PUT_OFF_FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return []
    return list(dict.fromkeys(text.split()))


def write_put_off(names: list[str]) -> None:
    path = state.state_dir() / PUT_OFF_FILE
    try:
        if names:
            state.atomic_write(path, "\n".join(names))
        else:
            path.unlink(missing_ok=True)
    except OSError as exc:
        _log(f"could not record the put-off detectors: {exc}")


def json_path(argv: list[str]) -> Path | None:
    """The file of ``--json <absolute file>``, or None without it. ValueError on a bad one."""
    if any(arg.startswith("--json=") for arg in argv):
        raise ValueError("write it as two arguments: --json <absolute file>")
    if "--json" not in argv:
        return None
    index = argv.index("--json") + 1
    if index >= len(argv) or not os.path.isabs(argv[index]):
        raise ValueError("--json needs an absolute file path")
    path = Path(argv[index])
    if path.is_dir():
        raise ValueError(f"--json target is a folder: {path}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ValueError(f"cannot create the folder of the --json target: {exc}") from exc
    return path


def _plugin_version() -> str:
    try:
        return str(json.loads(_PLUGIN_JSON.read_text(encoding="utf-8")).get("version", ""))
    except (OSError, ValueError):
        return ""


class JsonResult:
    """The result file of one run, rewritten by atomic rename after every addition.

    WHY after every addition: a token or a line is stamped as said when it is produced, so a
    run that is killed must leave what it already had, marked ``complete: false``.
    """

    def __init__(self, path: Path, project_root: Path) -> None:
        self.path = path
        self.failed = False
        self._began = time.time()
        self._actions: list[dict[str, Any]] = []
        self._drift: list[dict[str, str]] = []
        self._other: list[str] = []
        self._doc: dict[str, Any] = {
            "schema": 1,
            "project_root": str(project_root),
            "started": int(time.time()),
            "version": _plugin_version(),
            "complete": False,
            "actions": self._actions,
            "drift": self._drift,
            "other": self._other,
        }

    def add_action(self, token: str, payload: list[str]) -> None:
        self._actions.append({"token": token, "payload": payload})
        self._save()

    def add_drift(self, detector: str, text: str) -> None:
        lines = [line for line in text.splitlines() if line.strip()]
        if lines:
            self._drift.extend({"detector": detector, "line": line} for line in lines)
            self._save()

    def add_other(self, line: str) -> None:
        self._other.append(line)
        self._save()

    def finish(self) -> None:
        self._doc["complete"] = True
        self._save()

    def refuse(self, reason: str) -> None:
        """Say why this run did nothing, unless a newer result is already in the file.

        Newer means: it is of a run that started no earlier than this one, or it was written
        after this run began.
        """
        try:
            there = json.loads(self.path.read_text(encoding="utf-8"))
            if int(there["started"]) >= self._doc["started"] or self.path.stat().st_mtime > self._began:
                return
        except (OSError, ValueError, KeyError, TypeError):
            pass  # nothing there, or nothing readable as a result
        self._doc["reason"] = reason
        self._save()

    def _save(self) -> None:
        try:
            state.atomic_write(self.path, json.dumps(self._doc))
        except OSError as exc:
            self.failed = True
            _log(f"could not write the --json result {self.path}: {exc}")


class OtherLines(io.TextIOBase):
    """Stands in for stdout in ``--json`` mode: each printed line goes to the result."""

    def __init__(self, result: JsonResult) -> None:
        self._result = result
        self._partial = ""

    def writable(self) -> bool:
        return True

    def write(self, text: str) -> int:
        *lines, self._partial = (self._partial + text).split("\n")
        for line in lines:
            self._result.add_other(line)
        return len(text)

    def end(self) -> None:
        """Keep a last line that had no newline."""
        if self._partial:
            self._result.add_other(self._partial)
            self._partial = ""
