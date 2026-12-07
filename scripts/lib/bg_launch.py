"""Launcher library for janitor background Claude sessions (TRDD-JM1U649N, increment 2).

The janitor works its tickets and chores itself in `claude --bg` sessions so the main agent is
never loaded with them. This module only LAUNCHES; ticket_launch.py (a daemon chore) calls it. Every
launch passes three guards: the kill-switch, the machine-wide caps (live and per day), and the
recursion marker JANITOR_BG_SESSION=1 (bg_session.py reads it on the other side).
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import global_state  # sibling in scripts/lib/; kill switch + global-state dir
import launchd_keepalive  # sibling in scripts/lib/; data_dir() honors JANITOR_DATA_DIR
from bg_session import ENV_VAR  # sibling in scripts/lib/; the recursion-guard env var
from exe_path import exe  # sibling in scripts/lib/; resolves git on the call's own PATH (bandit B607)

# One session at a time and 8 launches per rolling day, machine-wide: a repair agent was measured at about
# 150k tokens, so an unattended queue needs a hard spending limit (TRDD-JM1U649N).
MAX_CONCURRENT = 1
MAX_LAUNCHES_PER_DAY = 8
SESSION_PREFIX = "janitor-"

_JOB_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
LAUNCH_TIMEOUT_S = 60  # read at call time so a test can shorten it
_AGENTS_TIMEOUT_S = 30
_DAY_S = 86400
# A git call stuck on a lock must not hang the launcher while it holds the flock, so every git call is bounded.
# 300 s, not less, because a large checkout must not be cut short by the limit.
_GIT_TIMEOUT_S = 300
# `claude agents --json` (without --all) lists recent sessions, finished ones included; a background entry carries
# `state`, and the values that mean FINISHED are done, failed and stopped (measured from
# `claude agents --json --all`, 2026-11-27: 4 done, 5 failed, 3 stopped). Interactive entries
# have `status` and no `state`. Measured 2026-11-27 with a real launch: a live background entry
# shows state "working" and a finished one "done", and finished entries stay in this default
# listing, so the denylist is required. An unknown state still counts as live and errs toward
# the cap.
_FINISHED_STATES = frozenset({"done", "failed", "stopped"})


class LaunchRefused(Exception):
    """The launcher declined to start a session; `reason` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class LaunchDeferred(LaunchRefused):
    """Nothing is wrong and nothing was started (kill switch, a cap, a slow session listing): try again
    later, at no cost to the job. Subclassed so a caller can tell it from a failed launch (TRDD-JM1U649N)."""


class LaunchUncertain(LaunchRefused):
    """The launch did not complete, but a session may be running: never launch the same job again at once
    (TRDD-JM1U649N)."""


def _check_job_id(job_id: str) -> None:
    if not _JOB_ID_RE.match(job_id):
        raise ValueError(f"invalid job_id {job_id!r}: must match {_JOB_ID_RE.pattern}")


def _claude_bin() -> str:
    # The override lets the launcher run any binary named in its env, so it is honoured only under
    # pytest: a daemon inheriting a user shell must never pick it up by accident.
    if os.environ.get("PYTEST_CURRENT_TEST"):
        # No override means a test that forgot one: never start a real session for it (TRDD-JM1U649N).
        return os.environ.get("JANITOR_CLAUDE_BIN") or "/usr/bin/false"
    return "claude"


def _git(project_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run git in project_root, bounded by _GIT_TIMEOUT_S; a timeout raises LaunchRefused.

    A timed-out git call has unknown state, so the launcher refuses and touches nothing more.

    WHY GIT_OPTIONAL_LOCKS=0 (janitor#245): the read-only calls here (`rev-parse`) can still take
    `.git/index.lock` for an optional stat-cache write and kill a concurrent commit. The variable
    only drops OPTIONAL locks, so the `worktree add` and `worktree remove` calls keep their own."""
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        return subprocess.run(
            [exe("git", env), "-C", str(project_root), *args],
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_S,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise LaunchRefused(f"git {' '.join(args)} timed out after {_GIT_TIMEOUT_S}s; repository state left as is") from exc

def worktree_root(project_root: Path) -> Path:
    """Where this project's janitor worktrees live: OUTSIDE the repo, under the janitor DATA dir.

    Outside by design: tree-walking detectors and searches of the repo must never see a second
    checkout (TRDD-JM1U649N)."""
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(project_root.resolve()))
    return launchd_keepalive.data_dir() / "worktrees" / slug

def scratch_root() -> Path:
    """The folder that holds every scratch_dir."""
    return launchd_keepalive.data_dir() / "bg-scratch"


def scratch_dir(job_id: str) -> Path:
    """Working directory for a chore that edits only stores outside the repo (no worktree)."""
    _check_job_id(job_id)
    return scratch_root() / job_id


def make_worktree(project_root: Path, job_id: str) -> Path:
    """Create branch janitor/<job_id> and its worktree at HEAD; return the worktree path."""
    _check_job_id(job_id)
    path = worktree_root(project_root) / job_id
    branch = f"janitor/{job_id}"
    if path.exists():
        raise LaunchRefused(f"worktree path already exists: {path}")
    exists = _git(project_root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
    if exists.returncode == 0:
        raise LaunchRefused(f"branch already exists: {branch}")
    path.parent.mkdir(parents=True, exist_ok=True)
    added = _git(project_root, "worktree", "add", "-b", branch, str(path), "HEAD")
    if added.returncode != 0:
        raise RuntimeError(f"git worktree add failed (exit {added.returncode}): {added.stderr.strip()}")
    return path


def _discard_worktree(project_root: Path, job_id: str, wt: Path) -> Path | None:
    """Remove a worktree and branch whose launch failed; return the log kept outside it, if any.

    Without this, the leftover path and branch make every retry of the same job_id refuse with
    "already exists", turning one failed launch into a permanent block (TRDD-JM1U649N)."""
    kept: Path | None = None
    log = wt / ".janitor-launch.log"
    if log.is_file():
        # Timestamped (with offset) so a repeated failure of the same job_id does not overwrite it.
        stamp = time.strftime("%Y%m%d_%H%M%S%z")
        kept = launchd_keepalive.data_dir() / "bg-launch-failed" / f"{job_id}-{stamp}.log"
        kept.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(log), str(kept))  # move, not replace: DATA dir and worktree root may differ in filesystem
    # A failed removal must not be silent: a leftover path or branch re-creates the retry block.
    for cmd in (
        ("worktree", "remove", "--force", str(wt)),
        ("branch", "-D", f"janitor/{job_id}"),
    ):
        done = _git(project_root, *cmd)
        if done.returncode != 0:
            raise LaunchRefused(f"cleanup after failed launch failed ({done.args}): {done.stderr.strip()}; log kept at {kept}")
    return kept


def live_sessions() -> list[str]:
    """Names starting with SESSION_PREFIX among the sessions `claude agents --json` reports live.

    Raises on a failed command or unparseable JSON: returning [] on error would read as "no
    live sessions" and bypass the cap (TRDD-JM1U649N). A timeout raises LaunchDeferred: the listing
    is slow on a loaded host, so it is a reason to wait, not a fault."""
    try:
        result = subprocess.run(
            [_claude_bin(), "agents", "--json"],
            capture_output=True,
            text=True,
            timeout=_AGENTS_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired as exc:
        raise LaunchDeferred(f"claude agents --json timed out after {_AGENTS_TIMEOUT_S}s") from exc
    if result.returncode != 0:
        raise RuntimeError(f"claude agents --json failed (exit {result.returncode}): {result.stderr.strip()}")
    entries = json.loads(result.stdout)
    if not isinstance(entries, list):
        raise ValueError(f"claude agents --json returned {type(entries).__name__}, expected a list")
    names: list[str] = []
    for entry in entries:
        name = entry.get("name")
        if isinstance(name, str) and name.startswith(SESSION_PREFIX) and entry.get("state") not in _FINISHED_STATES:
            names.append(name)
    return names

def _recent_launches(stamps: Path, now: int) -> list[int]:
    """Launch times of the last 24 h, machine-wide. Call only while holding the launch flock.

    A line that is not a number counts as a launch made now: reading it as "no launch" would bypass the
    cap, and the next write replaces it, so it expires with the window (TRDD-JM1U649N). A time in the
    future (clock change) is clamped to now for the same reason."""
    try:
        lines = stamps.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []
    times = [min(int(x), now) if x.strip().isascii() and x.strip().isdigit() else now for x in lines if x.strip()]
    return [ts for ts in times if now - ts < _DAY_S]

def _record_launch(stamps: Path, now: int) -> None:
    """Append `now` to the 24 h window; only that window is kept, so the file stays bounded."""
    recent = [*_recent_launches(stamps, now), now][-MAX_LAUNCHES_PER_DAY:]
    tmp = stamps.with_name(f"{stamps.name}.tmp.{os.getpid()}")
    tmp.write_text("".join(f"{ts}\n" for ts in recent), encoding="utf-8")
    os.replace(tmp, stamps)


def launch(project_root: Path, agent: str, job_id: str, prompt: str, *, worktree: bool) -> dict[str, object]:
    """Start one `claude --bg` session for job_id; return {"name", "cwd", "returncode"}.

    LaunchDeferred: nothing was started and nothing is wrong (kill switch, a cap, a slow listing).
    LaunchUncertain: a session may be running. Any other exception: the launch failed."""
    _check_job_id(job_id)
    # Kill-switch: a background session skips the global-stop reminder (bg_session guard), so
    # the launcher itself must honor a machine-wide STOP (TRDD-JM1U649N).
    if global_state.kill_switch_present():
        raise LaunchDeferred("kill-switch is set")
    state_dir = global_state.init_global_state()
    stamps = state_dir / "bg-launch-stamps.txt"
    # Cap race: hold one exclusive flock across check AND launch, or two launchers can both
    # read "0 live" and both start a session, exceeding MAX_CONCURRENT (TRDD-JM1U649N).
    lock_fd = os.open(str(state_dir / "bg-launch.lock"), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        recent = len(_recent_launches(stamps, int(time.time())))
        if recent >= MAX_LAUNCHES_PER_DAY:
            raise LaunchDeferred(f"{recent} janitor background launches in the last 24 h, cap is {MAX_LAUNCHES_PER_DAY}")
        live = live_sessions()
        if len(live) >= MAX_CONCURRENT:
            raise LaunchDeferred(f"{len(live)} janitor background sessions live, cap is {MAX_CONCURRENT}")
        if worktree:
            cwd = make_worktree(project_root, job_id)
        else:
            cwd = scratch_dir(job_id)
            cwd.mkdir(parents=True, exist_ok=True)
        name = SESSION_PREFIX + job_id
        # Recursion: the marker makes SessionStart and the dispatcher inside the launched
        # session do no heartbeat work, so a background session cannot arm the heartbeat and
        # dispatch more sessions (TRDD-JM1U649N). Never -p: the owner ordered --bg --agent.
        # An unattended background session has nobody to answer a permission prompt, so it runs
        # with --dangerously-skip-permissions (owner order 2026-11-27, TRDD-JM1U649N).
        env = {**os.environ, ENV_VAR: "1"}
        log_path = cwd / ".janitor-launch.log"
        try:
            with open(log_path, "w") as log:
                proc = subprocess.run(
                    [_claude_bin(), "--bg", "--dangerously-skip-permissions", "--agent", agent, "-n", name, prompt],
                    cwd=cwd,
                    env=env,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    timeout=LAUNCH_TIMEOUT_S,
                )
        except subprocess.TimeoutExpired as exc:
            # A timed-out claude --bg may already have registered a session in this cwd, so the
            # worktree is KEPT: removing it under a live session is destructive (TRDD-JM1U649N).
            # It may also be spending tokens, so it counts toward the 24 h cap.
            with contextlib.suppress(OSError):  # an unwritable stamp must not hide the uncertain outcome
                _record_launch(stamps, int(time.time()))
            raise LaunchUncertain(f"claude --bg timed out after {LAUNCH_TIMEOUT_S}s, session state unknown; cwd left in place: {cwd}") from exc
        except OSError:
            # The binary could not be started (e.g. FileNotFoundError): no session exists, so the
            # worktree this call created is discarded to keep a retry of the same job_id possible.
            if worktree:
                _discard_worktree(project_root, job_id, cwd)
            raise
        if proc.returncode != 0:
            if worktree:
                try:
                    log_path = _discard_worktree(project_root, job_id, cwd) or log_path
                except LaunchRefused as exc:
                    raise LaunchRefused(f"claude --bg exited {proc.returncode}; {exc.reason}") from exc
            raise LaunchRefused(f"claude --bg exited {proc.returncode}, see {log_path}")
        try:
            _record_launch(stamps, int(time.time()))
        except OSError as exc:
            # The session IS running: reporting a plain failure would make the caller launch it twice.
            raise LaunchUncertain(f"session {name} started, but its launch stamp could not be written: {exc}") from exc
        return {"name": name, "cwd": str(cwd), "returncode": proc.returncode}
    finally:
        os.close(lock_fd)  # closing the fd releases the flock
