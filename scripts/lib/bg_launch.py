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
# An interrupted session is continued instead of replaced (TRDD-2880UP74, owner order 2026-12-26). It re-reads its whole
# conversation, so this is bounded too; the gap keeps a session that fails at once from using up its resumes in one go.
MAX_RESUMES_PER_LAUNCH = 3
MAX_RESUMES_PER_DAY = 8
RESUME_GAP_S = 900
_RESUMES_KEEP_S = 7 * 86400
SESSION_PREFIX = "janitor-"

_JOB_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# The job ids the janitor makes: `<ticket id>-<epoch>` and `memory-<chore>-<dispatch id>-<epoch>`. The epoch is the
# launch time; it makes each launch unique and gives the age of the session and of its scratch folder.
JOB_RE = re.compile(r"(?:T-[0-9A-Z]{8}|memory-[a-z-]+-\d{10}-[0-9a-f]{8})-(\d{10})")
_SESSION_ID_RE = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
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

def _session_epoch(name: object) -> int:
    """The launch time in the name of a session this launcher made, or 0 for any other name."""
    if not isinstance(name, str) or not name.startswith(SESSION_PREFIX):
        return 0
    m = JOB_RE.fullmatch(name[len(SESSION_PREFIX) :])
    return int(m.group(1)) if m else 0


def previous_branch(project_root: Path, ticket_id: str) -> str:
    """The newest branch of an earlier agent for this ticket that holds commits HEAD does not have, or ""."""
    _check_job_id(ticket_id)
    listed = _git(project_root, "for-each-ref", "--sort=-committerdate", "--format=%(refname:short)", f"refs/heads/janitor/{ticket_id}-*")
    for branch in listed.stdout.split():
        ahead = _git(project_root, "rev-list", "--count", f"HEAD..refs/heads/{branch}")
        if ahead.returncode == 0 and ahead.stdout.strip() not in ("", "0"):
            return branch
    return ""


def make_worktree(project_root: Path, job_id: str, base: str = "") -> Path:
    """Create branch janitor/<job_id> and its worktree at `base` (default HEAD); return the worktree path."""
    _check_job_id(job_id)
    path = worktree_root(project_root) / job_id
    branch = f"janitor/{job_id}"
    if path.exists():
        raise LaunchRefused(f"worktree path already exists: {path}")
    exists = _git(project_root, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
    if exists.returncode == 0:
        raise LaunchRefused(f"branch already exists: {branch}")
    path.parent.mkdir(parents=True, exist_ok=True)
    added = _git(project_root, "worktree", "add", "-b", branch, str(path), f"refs/heads/{base}" if base else "HEAD")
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
    ours = _own_entries()
    newest = sorted(ours, key=lambda entry: _session_epoch(entry["name"]), reverse=True)[:2]
    bad_in_a_row = len(newest) == 2 and all(entry.get("state") in (_WAITING_STATE, "failed") for entry in newest)
    paused = newest[0] if holding_slot and bad_in_a_row else None
    return [
        entry["name"]
        for entry in ours
        if entry is paused
        or (entry.get("state") not in _FINISHED_STATES and not (holding_slot and entry.get("state") == _WAITING_STATE))
    ]


def _own_entries() -> list[dict]:
    """The background sessions this launcher made, as `claude agents --json` lists them. Raises as live_sessions says."""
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
    return [entry for entry in entries if entry.get("kind") == "background" and _session_epoch(entry.get("name"))]


def interrupted_sessions() -> list[dict]:
    """Our sessions that stopped without finishing and have no process, newest first.

    `failed` is what a crash or a shutdown leaves for 48 h, `blocked` a turn that ended waiting for a person. `stopped`
    is left out: that is how a person ends a session. One that still has a process is not touched: resuming it would
    start a second copy (`claude --help`, --bg)."""
    found = [
        entry
        for entry in _own_entries()
        if entry.get("state") in (_WAITING_STATE, "failed")
        and not entry.get("pid")
        and _SESSION_ID_RE.fullmatch(str(entry.get("sessionId")))
        and os.path.isdir(str(entry.get("cwd") or ""))
    ]
    return sorted(found, key=lambda entry: _session_epoch(entry["name"]), reverse=True)


def _resumes_file() -> Path:
    return global_state.global_state_dir() / "bg-resumes.json"


def _resumes(now: int) -> dict[str, list[int]]:
    """Session name -> times of its resumes in the last week. An unreadable file counts as a spent day, never as none."""
    try:
        raw = json.loads(_resumes_file().read_text(encoding="utf-8"))
        return {str(k): [int(t) for t in v if now - int(t) < _RESUMES_KEEP_S] for k, v in raw.items()}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"unreadable": [now] * MAX_RESUMES_PER_DAY}


def resume_refusal(name: str, now: int) -> str:
    """Why the session `name` may not be resumed now, or ""."""
    book = _resumes(now)
    mine = book.get(name, [])
    if len(mine) >= MAX_RESUMES_PER_LAUNCH:
        return f"resumed {len(mine)} times already"
    if mine and now - max(mine) < RESUME_GAP_S:
        return "resumed a moment ago"
    if sum(1 for times in book.values() for t in times if now - t < _DAY_S) >= MAX_RESUMES_PER_DAY:
        return f"{MAX_RESUMES_PER_DAY} resumes in the last 24 h"
    return ""


def resume(session: dict, agent: str, message: str) -> None:
    """Continue an interrupted session in its own folder, under its own id, with its whole conversation.

    `session` is an entry of interrupted_sessions(). Same guards and errors as launch(). The resume is recorded BEFORE it
    is tried: a crash in between costs one of the few resumes, never an endless series of them."""
    name = session["name"]
    if global_state.kill_switch_present():
        raise LaunchDeferred("kill-switch is set")
    lock_fd = os.open(str(global_state.init_global_state() / "bg-launch.lock"), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        now = int(time.time())
        if why := resume_refusal(name, now):
            raise LaunchDeferred(f"{name} is not resumed: {why}")
        # Listed again under the lock. Not live_sessions(holding_slot=True): that keeps the slot for the newest session
        # when the last two failed, which after a crash is the very session to resume.
        entries = _own_entries()
        if not any(entry["name"] == name and not entry.get("pid") for entry in entries):
            raise LaunchDeferred(f"{name} has a process again")
        working = [e["name"] for e in entries if e.get("state") not in _FINISHED_STATES and e.get("state") != _WAITING_STATE]
        if len(_not_stuck(working, now)) >= MAX_CONCURRENT:
            raise LaunchBlocked(f"a janitor background session is working, cap is {MAX_CONCURRENT}")
        book = {k: v for k, v in _resumes(now).items() if v}
        book[name] = [*book.get(name, []), now]
        state.atomic_write(_resumes_file(), json.dumps(book))
        try:
            done = subprocess.run(
                [_claude_bin(), "--bg", "--dangerously-skip-permissions", "--agent", agent, "--resume", session["sessionId"], message],
                cwd=session["cwd"],
                env={**os.environ, ENV_VAR: "1"},
                capture_output=True,
                text=True,
                timeout=LAUNCH_TIMEOUT_S,
            )
        except subprocess.TimeoutExpired as exc:
            raise LaunchUncertain(f"resuming {name} timed out after {LAUNCH_TIMEOUT_S}s, session state unknown") from exc
        if done.returncode != 0:
            raise LaunchRefused(f"resuming {name} failed (exit {done.returncode}): {(done.stderr or done.stdout).strip()[:300]}")
    finally:
        os.close(lock_fd)


def _not_stuck(names: list[str], now: int) -> list[str]:
    """`names` without the sessions that are too old to be still working.

    A session that old is stuck. It no longer holds the one slot, or one hang would stop every launch for good. It is
    never killed: it may hold work, and only its owner can tell (TRDD-JM1U649N). A resume counts as a new start."""
    book = _resumes(now)
    out = []
    for name in names:
        if now - max([_session_epoch(name), *book.get(name, [])]) > SLOT_MAX_AGE_S:
            state.log_line("daemon", f"bg-launch: session {name} is over {SLOT_MAX_AGE_S // 3600} h old, so it no longer holds the slot")
        else:
            out.append(name)
    return out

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
    project_root: Path, agent: str, job_id: str, prompt: str, *, worktree: bool, lane: Literal["ticket", "memory"] = "ticket", effort: str = "", base: str = ""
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
        live = _not_stuck(live_sessions(holding_slot=True), now)
        if len(live) >= MAX_CONCURRENT:
            raise LaunchBlocked(f"{len(live)} janitor background sessions live, cap is {MAX_CONCURRENT}")
        if worktree:
            cwd = make_worktree(project_root, job_id, base)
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
