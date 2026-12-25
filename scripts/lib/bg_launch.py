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
from typing import Literal

import global_state  # sibling in scripts/lib/; kill switch + global-state dir
import launchd_keepalive  # sibling in scripts/lib/; data_dir() honors JANITOR_DATA_DIR
import state  # sibling in scripts/lib/; the daemon log
from bg_session import ENV_VAR  # sibling in scripts/lib/; the recursion-guard env var
from exe_path import exe  # sibling in scripts/lib/; resolves git on the call's own PATH (bandit B607)

# One session at a time and 8 launches per rolling day, machine-wide: a repair agent was measured at about
# 150k tokens, so an unattended queue needs a hard spending limit (TRDD-JM1U649N).
MAX_CONCURRENT = 1
MAX_LAUNCHES_PER_DAY = 8
MAX_MEMORY_LAUNCHES_PER_DAY = 4  # of those 8
SLOT_MAX_AGE_S = 3 * 3600
SESSION_PREFIX = "janitor-"

_JOB_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# The job ids the janitor makes: `<ticket id>-<epoch>` and `memory-<chore>-<dispatch id>-<epoch>`. The epoch is the
# launch time; it makes each launch unique and gives the age of the session and of its scratch folder.
JOB_RE = re.compile(r"(?:T-[0-9A-Z]{8}|memory-[a-z-]+-\d{10}-[0-9a-f]{8})-(\d{10})")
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
# "blocked" always means the session needs something from a person before it can go on (docs, agent view). Nobody attends
# these sessions, so one never goes on by itself. Counted as live it held the only slot for SLOT_MAX_AGE_S after its turn
# had ended (T-RVZX688P stopped after 20 minutes, 2026-12-20), and the memory chores behind it never ran (TRDD-UUAS4BOM).
_WAITING_STATE = "blocked"


class LaunchRefused(Exception):
    """The launcher declined to start a session; `reason` says why."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class LaunchDeferred(LaunchRefused):
    """Nothing is wrong and nothing was started (kill switch, a cap, a slow session listing): try again
    later, at no cost to the job. Subclassed so a caller can tell it from a failed launch (TRDD-JM1U649N)."""

class LaunchBlocked(LaunchDeferred):
    """Deferred because of another session: one holds the slot, or the listing timed out. Normal for a while, but a
    sign of a hang when it lasts for hours, which is why it is told apart from a spent cap (TRDD-JM1U649N)."""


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


def _git(project_root: Path, *args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Run git in project_root, bounded by _GIT_TIMEOUT_S; a timeout raises LaunchRefused.

    A timed-out git call has unknown state, so the launcher refuses and touches nothing more.

    WHY GIT_OPTIONAL_LOCKS=0 (janitor#245): the read-only calls here (`rev-parse`) can still take
    `.git/index.lock` for an optional stat-cache write and kill a concurrent commit. The variable
    only drops OPTIONAL locks, so the `worktree add` and `worktree remove` calls keep their own."""
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    if extra_env:
        env.update(extra_env)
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

def _session_epoch(name: object) -> int:
    """The launch time in the name of a session this launcher made, or 0 for any other name."""
    if not isinstance(name, str) or not name.startswith(SESSION_PREFIX):
        return 0
    m = JOB_RE.fullmatch(name[len(SESSION_PREFIX) :])
    return int(m.group(1)) if m else 0


# Set once a process has said that stock git made a worktree in place of git twig: one line per daemon run, not one per
# launch (TRDD-WC4CCTLO, decision 3).
_twig_fallback_logged = False
_TWIG_OFF = frozenset({"false", "0", "no", "off"})


def _twig_enabled() -> bool:
    """The setting worktree_twig_enabled; on unless it says no."""
    raw = state.plugin_option("CLAUDE_PLUGIN_OPTION_WORKTREE_TWIG_ENABLED")
    return raw is None or raw.strip().lower() not in _TWIG_OFF


def _log_twig_fallback(reason: str) -> None:
    global _twig_fallback_logged
    if _twig_fallback_logged:
        return
    _twig_fallback_logged = True
    state.log_line("daemon", f"bg-launch: {reason}, so stock git made the worktree (a full copy of every tracked file); install git-twig to share them, or set worktree_twig_enabled to false")


def _registered(project_root: Path, path: Path) -> bool:
    """Whether git lists a worktree at path; a listing that fails counts as registered, so nothing is retried into it."""
    listed = _git(project_root, "worktree", "list", "--porcelain", "-z")
    if listed.returncode != 0:
        return True
    return any(line == f"worktree {path}" or line == f"worktree {path.resolve()}" for line in listed.stdout.split("\0"))


def _twig_new(project_root: Path, branch: str, path: Path, start: str) -> bool:
    """Make the worktree with git twig (copy-on-write tracked files, TRDD-WC4CCTLO); False when stock git should make it.

    False when twig is not installed, or failed before it registered anything (the branch this attempt made is deleted
    while it still stands at `start`). A twig that failed after registering raises: its half-made worktree is left as
    it is for a person to look at, never retried into or removed (twig's own advice)."""
    twig = shutil.which("git-twig", path=os.pathsep.join(os.get_exec_path()))
    if twig is None:
        _log_twig_fallback("git twig is not installed")
        return False
    # --no-track before -b keeps the copy-on-write path (twig 0.9). git finds git-twig on PATH, so its folder comes first.
    extra = {"PATH": os.pathsep.join([str(Path(twig).parent), os.environ.get("PATH", "")])}
    made = _git(project_root, "twig", "new", "--no-track", "-b", branch, str(path), start, extra_env=extra)
    if made.returncode == 0:
        return True
    reason = (made.stderr.strip().splitlines() or [f"exit {made.returncode}"])[-1]
    if path.exists() or _registered(project_root, path):
        raise RuntimeError(f"git twig new failed after it began {path} ({reason}); left as it is, look at it with git twig list")
    _git(project_root, "update-ref", "-d", f"refs/heads/{branch}", start)
    _log_twig_fallback(f"git twig new failed ({reason})")
    return False


def make_worktree(project_root: Path, job_id: str) -> Path:
    """Create branch janitor/<job_id> and its worktree at HEAD; return the worktree path.

    git twig makes it when it is installed and the setting worktree_twig_enabled is on, else stock git, as before."""
    _check_job_id(job_id)
    path = worktree_root(project_root) / job_id
    branch = f"janitor/{job_id}"
    if path.exists():
        raise LaunchRefused(f"worktree path already exists: {path}")
    exists = _git(project_root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
    if exists.returncode == 0:
        raise LaunchRefused(f"branch already exists: {branch}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if _twig_enabled():
        # The commit, not the name HEAD: the same start for twig, for the cleanup of a failed attempt and for stock git.
        head = _git(project_root, "rev-parse", "--verify", "HEAD^{commit}")
        if head.returncode != 0:
            raise RuntimeError(f"git rev-parse HEAD failed (exit {head.returncode}): {head.stderr.strip()}")
        start = head.stdout.strip()
        if _twig_new(project_root, branch, path, start):
            return path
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


def live_sessions(*, holding_slot: bool = False) -> list[str]:
    """Names of the unfinished background sessions THIS launcher made, as `claude agents --json` reports them.

    `holding_slot` leaves out the ones that wait for a person: they do no work. They are unfinished all the same, and a
    person may still attach to one, so a caller that deletes folders must not set it. When the two newest sessions both
    ended that way or failed, the newest keeps the slot: an expired login or another lasting fault would otherwise start
    a session at every beat until the day's launches are spent.

    Only a `background` entry whose name is one of our job ids counts: any other session named "janitor-..." would
    hold the one slot for nothing (TRDD-JM1U649N). Raises on a failed command or unparseable JSON: returning [] on
    error would read as "no live sessions" and bypass the cap (TRDD-JM1U649N). A timeout raises LaunchBlocked: the
    listing is slow on a loaded host, so it is a reason to wait, not a fault."""
    try:
        result = subprocess.run(
            [_claude_bin(), "agents", "--json"],
            capture_output=True,
            text=True,
            timeout=_AGENTS_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired as exc:
        raise LaunchBlocked(f"claude agents --json timed out after {_AGENTS_TIMEOUT_S}s") from exc
    if result.returncode != 0:
        raise RuntimeError(f"claude agents --json failed (exit {result.returncode}): {result.stderr.strip()}")
    entries = json.loads(result.stdout)
    if not isinstance(entries, list):
        raise ValueError(f"claude agents --json returned {type(entries).__name__}, expected a list")
    ours = [entry for entry in entries if entry.get("kind") == "background" and _session_epoch(entry.get("name"))]
    newest = sorted(ours, key=lambda entry: _session_epoch(entry["name"]), reverse=True)[:2]
    bad_in_a_row = len(newest) == 2 and all(entry.get("state") in (_WAITING_STATE, "failed") for entry in newest)
    paused = newest[0] if holding_slot and bad_in_a_row else None
    return [
        entry["name"]
        for entry in ours
        if entry is paused
        or (entry.get("state") not in _FINISHED_STATES and not (holding_slot and entry.get("state") == _WAITING_STATE))
    ]

def _recent_launches(stamps: Path, now: int) -> list[tuple[int, str]]:
    """(time, lane) of each launch of the last 24 h, machine-wide. Call only while holding the launch flock.

    A line is `<epoch>` or `<epoch> <lane>`. One that does not start with a number counts as a launch made now:
    reading it as "no launch" would bypass the cap, and the next write replaces it, so it expires with the window
    (TRDD-JM1U649N). A time in the future (clock change) is clamped to now for the same reason."""
    try:
        lines = stamps.read_text(encoding="utf-8", errors="replace").splitlines()
    except FileNotFoundError:
        return []
    out: list[tuple[int, str]] = []
    for line in lines:
        head, _, lane = line.strip().partition(" ")
        if not head:
            continue
        ts = min(int(head), now) if head.isascii() and head.isdigit() else now
        if now - ts < _DAY_S:
            out.append((ts, lane or "ticket"))
    return out

def last_lane(now: int) -> str:
    """The lane of the newest launch of the last 24 h, or "". Read without the flock: the file is replaced whole, and a
    launch made meanwhile only changes whose turn it is."""
    recent = _recent_launches(global_state.global_state_dir() / "bg-launch-stamps.txt", now)
    return recent[-1][1] if recent else ""


def _record_launch(stamps: Path, now: int, lane: str) -> None:
    """Append `now` to the 24 h window; only that window is kept, so the file stays bounded."""
    recent = [*_recent_launches(stamps, now), (now, lane)][-MAX_LAUNCHES_PER_DAY:]
    tmp = stamps.with_name(f"{stamps.name}.tmp.{os.getpid()}")
    tmp.write_text("".join(f"{ts} {name}\n" for ts, name in recent), encoding="utf-8")
    os.replace(tmp, stamps)


def launch(
    project_root: Path, agent: str, job_id: str, prompt: str, *, worktree: bool, lane: Literal["ticket", "memory"] = "ticket", effort: str = ""
) -> dict[str, object]:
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
        now = int(time.time())
        recent = _recent_launches(stamps, now)
        if len(recent) >= MAX_LAUNCHES_PER_DAY:
            raise LaunchDeferred(f"{len(recent)} janitor background launches in the last 24 h, cap is {MAX_LAUNCHES_PER_DAY}")
        # Memory chores are always waiting, so without their own limit they would use up the day before a ticket came.
        if lane == "memory" and sum(1 for _ts, name in recent if name == "memory") >= MAX_MEMORY_LAUNCHES_PER_DAY:
            raise LaunchDeferred(f"memory chores used their {MAX_MEMORY_LAUNCHES_PER_DAY} of the {MAX_LAUNCHES_PER_DAY} launches of the last 24 h")
        # A session that old is stuck, not working. It no longer holds the one slot, or one hang would stop every
        # launch for good. It is never killed: it may hold work, and only its owner can tell (TRDD-JM1U649N).
        live = []
        for session in live_sessions(holding_slot=True):
            if now - _session_epoch(session) > SLOT_MAX_AGE_S:
                state.log_line("daemon", f"bg-launch: session {session} is over {SLOT_MAX_AGE_S // 3600} h old, so it no longer holds the slot")
            else:
                live.append(session)
        if len(live) >= MAX_CONCURRENT:
            raise LaunchBlocked(f"{len(live)} janitor background sessions live, cap is {MAX_CONCURRENT}")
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
                    [_claude_bin(), "--bg", "--dangerously-skip-permissions", "--agent", agent, *(["--effort", effort] if effort else []), "-n", name, prompt],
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
                _record_launch(stamps, int(time.time()), lane)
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
            _record_launch(stamps, int(time.time()), lane)
        except OSError as exc:
            # The session IS running: reporting a plain failure would make the caller launch it twice.
            raise LaunchUncertain(f"session {name} started, but its launch stamp could not be written: {exc}") from exc
        return {"name": name, "cwd": str(cwd), "returncode": proc.returncode}
    finally:
        os.close(lock_fd)  # closing the fd releases the flock
