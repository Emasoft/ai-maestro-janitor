"""Turn-end commit requests: the janitor mod asks, the machine-wide daemon commits (TRDD-HYHUEHDK).

A mod cannot commit by itself: git started by a mod runs with the hooks of the repository switched off, so the
secret gate would be skipped. The mod writes a small file and the daemon runs auto_commit.run_once in a child.

THE CONTRACT FOR THE MOD (this is all the mod needs)

Folder: <global state>/commit-requests/ where <global state> is $JANITOR_GLOBAL_STATE_DIR if set, else
$XDG_STATE_HOME/janitor if XDG_STATE_HOME is set, else
~/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state. A real folder of this user, mode 0700;
the daemon creates it too.

<key>: the first 16 characters of the lowercase hex SHA-256 of the UTF-8 bytes of the root. The root is the git top
level (for a linked worktree its own top level) as a real path: absolute, no symbolic link in it.

Files in the folder:
  <key>.json     the request, written by the mod: draft under another name in the same folder (for example
                 <key>.json.tmp.<id>), then rename. A newer request replaces the older one. At most 8192 bytes.
                   {"version": 1, "root": "<real root>", "session": "<session id or empty>",
                    "requested_at": <epoch SECONDS, number>}
                 A request that replaces one still waiting keeps its requested_at. Otherwise a session that ends a
                 turn every few minutes would never see the limit of 600 seconds below pass.
                 Refused, removed and logged by the daemon: another version, a root that does not match the file
                 name, a link, a file of another user, a value of another type.
  <key>.running  the daemon took the request. Never write or remove it.
  <key>.denied   the daemon could not read the root (macOS can refuse a background process an external volume).
                   {"version": 1, "root_hash": "<key>", "denied_at": <epoch seconds, integer>}
                 The request it answers was NOT committed. Removed after the next success for that root.

The daemon-alive check: read <control>/commit-requests.last-run.ts (epoch seconds as text), where <control> is
$JANITOR_CONTROL_DIR if set, else ~/.claude/janitor-control. The daemon can serve requests when that file exists and
is less than 180 seconds old. The beat is 60 seconds. Do not use daemon.pid or daemon.heartbeat.ts for this: an
older daemon, which knows no requests, writes them too.

At a turn end with something to commit, start the worker (scripts/auto_commit_cli.py run) as before when
  - the daemon-alive check fails, or
  - <key>.denied exists and its denied_at is less than 3600 seconds old, or
  - <key>.json exists and its requested_at is more than 600 seconds old (then remove that file too).
Otherwise write the request. After those 3600 seconds a new request makes the daemon try the root again. A worker and
a daemon run at the same time are safe: the second one finds the lock of the repository and skips.

A request gives no right to commit: run_once checks the switches, the pauses and the git state again.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import signal
import stat
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_LIB = Path(__file__).resolve().parent
if str(_LIB) not in sys.path:  # also run as a script, by the child
    sys.path.insert(0, str(_LIB))

import global_state as gs  # noqa: E402
import state  # noqa: E402
from exe_path import exe  # noqa: E402

VERSION = 1
MAX_REQUEST_BYTES = 8192
MAX_CHILDREN = 4  # one slow repository hook must not hold back the other projects
# auto_commit limits itself: 900 s for the commit with its hooks, 330 s for each of two scans. This is the belt over it.
CHILD_LIMIT_S = 1800.0
_REQUEST_NAME = re.compile(r"[0-9a-f]{16}\.json")
_DENIED = 75
_REFUSED = 76


class RequestRefused(ValueError):
    """The request file is not acceptable. The text never quotes the file."""


@dataclass(frozen=True)
class Request:
    root: str
    session: str
    requested_at: float


@dataclass
class _Child:
    process: subprocess.Popen[bytes]
    started: float
    killed: bool = False


def requests_dir() -> Path:
    return gs.global_state_dir() / "commit-requests"


def request_key(root: Path | str) -> str:
    return hashlib.sha256(os.fsencode(os.fspath(root))).hexdigest()[:16]


def read_request(path: Path, key: str) -> Request:
    """The validated request in `path`. Raises RequestRefused. Touches only the file, never the root: a volume that
    does not answer must block the child of that root, not the thread that serves all of them."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise RequestRefused(f"cannot be opened ({type(exc).__name__})") from None
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise RequestRefused("not a regular file of this user")
        raw = handle.read(MAX_REQUEST_BYTES + 1)
    if len(raw) > MAX_REQUEST_BYTES:
        raise RequestRefused("too large")
    try:
        data: Any = json.loads(raw)
    except (ValueError, RecursionError):
        raise RequestRefused("not valid JSON") from None
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != VERSION:
        raise RequestRefused("unknown version")
    root, session, requested_at = data.get("root"), data.get("session", ""), data.get("requested_at")
    if not isinstance(root, str) or not os.path.isabs(root) or "\0" in root:
        raise RequestRefused("root is not an absolute path")
    try:
        matches = request_key(root) == key
    except UnicodeEncodeError:
        matches = False
    if not matches:
        raise RequestRefused("root does not match the file name")
    if not isinstance(session, str):
        raise RequestRefused("session is not a text")
    if isinstance(requested_at, bool) or not isinstance(requested_at, (int, float)) or not math.isfinite(requested_at):
        raise RequestRefused("requested_at is not a time")
    # The session id only labels a log line, so a strange one is dropped and the commit goes on.
    return Request(root, session if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", session) else "", float(requested_at))


def plugin_tree(*required: str) -> Path | None:
    """The plugin folder that holds every `required` path: this one, else the newest installed version.

    The daemon of the OS keepalive runs from a copy of its Python files only, without rules and scanner."""
    import launchd_keepalive  # noqa: PLC0415 - sibling, only needed on the live path

    newest = launchd_keepalive.latest_cache_scripts_dir()
    for tree in (_LIB.parent.parent, newest.parent if newest else None):
        if tree is not None and all((tree / rel).exists() for rel in required):
            return tree
    return None


def _worker_tree() -> Path | None:
    return plugin_tree("scripts/lib/commit_requests.py", "scripts/auto_commit_cli.py", "scripts/shield_scan")


def child_env(request: Request) -> dict[str, str]:
    """The environment of the daemon (so its repaired PATH) without what would redirect git or switch its hooks off."""
    env = {
        name: value
        for name, value in state.detached_uv_env().items()
        # Settings passed by variable win over the repository, core.hooksPath included.
        if name not in ("GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT", "JANITOR_LOG_DIR")
        and not name.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))
    }
    env["CLAUDE_PROJECT_DIR"] = request.root
    env["CLAUDE_CODE_SESSION_ID"] = request.session
    return env


class Runner:
    """Takes requests and runs one child per root. step() never waits for a commit."""

    def __init__(
        self,
        *,
        tree: Callable[[], Path | None] = _worker_tree,
        log: Callable[[str], None] | None = None,
        child_limit_s: float = CHILD_LIMIT_S,
    ) -> None:
        self.children: dict[str, _Child] = {}
        self._tree = tree
        self._log = log or (lambda message: state.log_line("daemon", f"commit-requests: {message}"))
        self._child_limit_s = child_limit_s
        self._recovered = False

    def _waiting(self) -> list[str]:
        """The keys that can start now, oldest request first."""
        folder = requests_dir()
        found: list[tuple[float, str]] = []
        for name in os.listdir(folder):
            if _REQUEST_NAME.fullmatch(name) and name[:16] not in self.children:
                try:
                    found.append((os.lstat(folder / name).st_mtime, name[:16]))
                except FileNotFoundError:
                    continue
        return [key for _, key in sorted(found)]

    def has_work(self) -> bool:
        try:
            return bool(self.children) or bool(self._waiting())
        except FileNotFoundError:
            return False

    def step(self) -> None:
        """Finish ended children, then start waiting requests. Raises when no worker can start."""
        folder = requests_dir()
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = os.lstat(folder)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
            raise RuntimeError("the commit-requests folder is not a real folder of this user")
        if not self._recovered:
            self._recover(folder)
            self._recovered = True
        for key in list(self.children):
            self._reap(folder, key)
        for key in self._waiting():
            if len(self.children) >= MAX_CHILDREN:
                break
            self._start(folder, key)

    def _recover(self, folder: Path) -> None:
        """Requests a former daemon took and did not finish go back, unless a newer one waits."""
        for taken in folder.glob("*.running"):
            self._give_back(taken)

    @staticmethod
    def _give_back(taken: Path) -> None:
        try:
            os.link(taken, taken.with_suffix(".json"), follow_symlinks=False)  # never replaces a newer request
        except FileExistsError:
            pass
        taken.unlink(missing_ok=True)

    def _start(self, folder: Path, key: str) -> None:
        tree = self._tree()
        if tree is None:
            raise RuntimeError("no plugin folder with the commit worker was found")
        taken = folder / f"{key}.running"
        try:
            # Taken before it is read: a request the mod writes from now on is a new file and is served next.
            os.rename(folder / f"{key}.json", taken)
        except FileNotFoundError:
            return
        try:
            request = read_request(taken, key)
        except RequestRefused as exc:
            taken.unlink(missing_ok=True)
            self._log(f"{key} refused: {exc}")
            return
        try:
            process = subprocess.Popen(
                [sys.executable, str(tree / "scripts" / "lib" / "commit_requests.py"), request.root, request.session],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd="/",
                start_new_session=True,  # a daemon that stops must not cut a commit in two; also the group to end
                env=child_env(request),
            )
        except OSError:
            self._give_back(taken)
            raise
        self.children[key] = _Child(process, time.monotonic())

    def _reap(self, folder: Path, key: str) -> None:
        child = self.children[key]
        code = child.process.poll()
        if code is None:
            if not child.killed and time.monotonic() - child.started > self._child_limit_s:
                child.killed = True
                self._log(f"{key} ended: over the time limit of {self._child_limit_s:.0f} s")
                try:
                    os.killpg(child.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            return
        note = folder / f"{key}.denied"
        if code == 0:
            note.unlink(missing_ok=True)
        elif code == _DENIED:
            state.atomic_write(note, json.dumps({"version": VERSION, "root_hash": key, "denied_at": int(time.time())}))
            self._log(f"{key} denied: the daemon cannot read this root, the mod commits there")
        elif code == _REFUSED:
            self._log(f"{key} refused: the root is not a git top level of this user with a .janitor folder")
        elif not child.killed:
            self._log(f"{key} failed: the commit worker ended with exit {code}")
        (folder / f"{key}.running").unlink(missing_ok=True)
        del self.children[key]


def root_problem(root: str) -> int:
    """0 when `root` may be committed, else the exit code of the child."""
    try:
        own = os.getuid()
        top = os.lstat(root)
        if not stat.S_ISDIR(top.st_mode) or top.st_uid != own:
            return _REFUSED
        # Listed for real: macOS can show that a folder exists and still refuse its content.
        os.listdir(root)
        janitor = os.lstat(os.path.join(root, ".janitor"))
        if not stat.S_ISDIR(janitor.st_mode) or janitor.st_uid != own:
            return _REFUSED
        os.listdir(os.path.join(root, ".janitor"))
    except PermissionError:
        return _DENIED
    except OSError:
        return _REFUSED
    env = {name: value for name, value in os.environ.items() if name not in ("GIT_DIR", "GIT_WORK_TREE")}
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        found = subprocess.run(
            [exe("git"), "-C", root, "rev-parse", "--show-toplevel"], capture_output=True, check=False, timeout=60, env=env
        )
    except (OSError, subprocess.SubprocessError):
        return 1
    # Also refuses a root reached through a link: git names the top level by its real path.
    if found.returncode != 0 or os.path.realpath(os.fsdecode(found.stdout.rstrip(b"\n"))) != root:
        return _REFUSED
    return 0


def main(argv: list[str]) -> int:
    """The child: check the root here, where a volume that hangs blocks nobody else, then become the worker."""
    root, session = argv
    problem = root_problem(root)
    if problem:
        return problem
    logs = Path(root) / ".janitor" / "logs"
    logs.mkdir(exist_ok=True)
    log = os.open(logs / "auto-commit-worker.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    os.dup2(log, 1)
    os.dup2(log, 2)
    worker = str(_LIB.parent / "auto_commit_cli.py")
    os.execv(sys.executable, [sys.executable, worker, "run", f"--root={root}", f"--session={session}"])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
