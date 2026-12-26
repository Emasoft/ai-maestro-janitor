"""Turn-end auto-commit (TRDD-NK0MF1P1): a why-less checkpoint commit of the project repo at the
end of every main-agent turn, under the janitor's controls, with an agent-callable switch.

OWNER ORDERS 2026-12-20 (verbatim):
  "i want the commit to be done at every turn.. so either you integrate the same mod into the
   janitor (maybe with some controls to avoid problems in certain circumstances where committing
   would be damaging, and an on/off skill switch) and then uninstall it, or leave it."
  "i would certainly prefer that the per-turn commit will be under the wise watch of the janitor.
   and provided with a on/off switch that an agent could decide to use in case it needs to do
   something that must not be committed."

WHY A STOP COMMAND HOOK AND NOT A MOD: a mod loads through the "modules" key of hooks/hooks.json,
and tests/test_secret_shield_wiring_gate.py refuses every modules value but the nudge entry while
the blockers of TRDD-2V7OAUPE are open. So scripts/hooks/on-stop.py (an already registered Stop
hook) calls on_stop() here. When the gate opens, a turn.complete mod can run the same CLI.

FLOW: on_stop() runs the cheap gates inside the 10 s Stop hook budget, then starts a DETACHED
worker (scripts/auto_commit_cli.py run), because the repo hooks a commit runs (ubs, pytest, the
shield scans) can take minutes. The worker (run_once) checks every gate again.

WHAT IS COMMITTED: the tracked changes of the project repo (modified, deleted, type change,
renamed, index-added) plus untracked paths that match the allow_new_globs setting. Never ignored
files, never paths that match exclude_globs (default design/*: the design folder belongs to the
main agent). A path the person removed from the index (git rm --cached) is committed as removed
and never added back. Pathspecs are literal (--literal-pathspecs): no `git add -A`, no `.`.

HOW: a private index (<gitdir>/janitor-auto-commit.index) seeded from HEAD, so the secret shield
(staged_secret_scan.py, given GIT_INDEX_FILE) reads exactly what the commit holds; `git commit -F`
WITH the repo hooks (never --no-verify); a parent and stray-file check with a compare-and-swap
`update-ref` rollback; then the person's index catches up for the committed paths only (a journal
lets the next run finish that step after a crash). Never a push.

Every run outcome, every skip with its reason, goes to <repo>/.janitor/logs/auto-commit.log.
"""

from __future__ import annotations

import contextlib
import fcntl
import fnmatch
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

_LIB = Path(__file__).resolve().parent
sys.path.insert(0, str(_LIB))

import memory_scopes  # noqa: E402  (sibling lib: the DATA dir name SSOT)
import staged_secret_scan  # noqa: E402  (the shield's own scanner and its inert check)
import state  # noqa: E402
from exe_path import exe  # noqa: E402

TRAILER = "Auto-commit: ai-maestro-janitor"
SUBJECT = "chore: automatic turn-end checkpoint"
LOG_NAME = "auto-commit.log"
WORKER_LOG_NAME = "auto-commit-worker.log"
STORE_NAME = "auto-commit-settings.json"
# Tests pin the store dir with this variable, like JANITOR_MEMORY_SETTINGS_DIR for memory_settings.
STORE_DIR_ENV = "JANITOR_AUTO_COMMIT_DIR"
# The repo-root marker autocommit@claude-autocommit honours: a repo already opted out of that
# plugin stays opted out here.
OPT_OUT_FILE = ".no-auto-commit"
# janitor#460: that plugin is a mod, and a mod's git commands run with the repository hooks off (its README says so).
HOOKLESS_AUTOCOMMITTER = "autocommit@claude-autocommit"
HOOKLESS_NOTE = "this repository's git hooks, including any janitor secret and UBS gate, do not run on its commits"
CLI_PATH = _LIB.parent / "auto_commit_cli.py"
SCANNER_PATH = _LIB / "staged_secret_scan.py"

# Files the run keeps inside the git dir, never in the working tree.
_INDEX = "janitor-auto-commit.index"
_MSG = "janitor-auto-commit.msg"
_JOURNAL = "janitor-auto-commit.journal"
# Not named *.lock: git owns that suffix inside the git dir, and stale-lock cleaners delete it.
_RUN_LOCK = "janitor-auto-commit.flock"

_BUSY_MARKERS = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG", "rebase-merge", "rebase-apply", "sequencer")
_UNMERGED = frozenset({"DD", "AU", "UD", "UA", "DU", "AA", "UU"})
# Stop payload background task types that can still be writing files in this repo.
_WRITER_TASK_TYPES = frozenset({"subagent", "workflow", "teammate"})
_GIT_SHELL_RE = re.compile(r"(?:^|[\s;&|(`'\"])git(?:\s|$)|publish\.py")
# A subagent that ended its turn to wait on its own shell resumes when that shell ends. Past this age its shell is
# taken for a leftover (a dev server nobody stopped), or one forgotten shell would hold back every later checkpoint.
_PAUSED_SUBAGENT_MAX_S = 2 * 3600
# A hook or an outer git can leave these set; each would point our git at another repo or index.
_GIT_ENV_DROP = (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE",
)
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
HARD_MAX_TTL_S = 86_400  # owner 2026-12-20: a forgotten off must never leave commits disabled
MIN_TTL_S = 60
_PUBLISH_LOCK_MAX_AGE_S = 3600  # the same default as scripts/hooks/pre-tool-publish-lock.py
_LOG_MAX_BYTES = 1_048_576
_MAX_LISTED_FILES = 20
_COMMIT_TIMEOUT_S = 900.0  # the repo hooks run: ubs and pytest stages can take minutes
_SCAN_TIMEOUT_S = 330.0  # staged_secret_scan's own scanner limit is 300 s
_QUIET_WAIT_CAP_S = 5.0  # the longest a run waits once for a just-written file to settle

DEFAULTS: dict[str, Any] = {
    "enabled": True,  # owner order 2026-12-20: a commit at every turn
    "protected_branches": [],
    "allow_new_globs": [],
    "exclude_globs": ["design/*"],
    "max_files": 100,
    "max_new_file_bytes": 5_000_000,
    "quiet_window_s": 2,
    "pause_default_ttl_s": 7200,
    "pause_max_ttl_s": HARD_MAX_TTL_S,
    "agent_live_window_s": 300,
}
_BOOL_KEYS = frozenset({"enabled"})
_LIST_KEYS = frozenset({"protected_branches", "allow_new_globs", "exclude_globs"})
_INT_MIN = {
    "max_files": 1, "max_new_file_bytes": 1, "quiet_window_s": 0,
    "pause_default_ttl_s": MIN_TTL_S, "pause_max_ttl_s": MIN_TTL_S, "agent_live_window_s": 1,
}
_TTL_KEYS = frozenset({"pause_default_ttl_s", "pause_max_ttl_s"})


class StoreError(RuntimeError):
    """The settings store exists but cannot be read. The message never quotes file content."""


@dataclass(frozen=True)
class Outcome:
    """What one run did. `logged` False: written nowhere (the janitor is inactive)."""

    status: str  # committed | nothing | skipped | launched
    reason: str = ""
    sha: str = ""
    files: tuple[str, ...] = ()
    logged: bool = True

    def line(self) -> str:
        if self.status == "committed":
            tail = f"; {self.reason}" if self.reason else ""
            return f"committed {self.sha[:12]} ({len(self.files)} file(s)){tail}"
        if self.status == "nothing":
            return "nothing to commit" + (f": {self.reason}" if self.reason else "")
        if self.status == "launched":
            return "worker started"
        return f"skipped: {self.reason}"


def _skip(reason: str) -> Outcome:
    return Outcome("skipped", reason)


# --------------------------------------------------------------------------- settings store


def coerce_setting(key: str, raw: Any) -> Any:
    """Validate `raw` for `key`; None means the default. Raises ValueError on a bad value."""
    if key not in DEFAULTS:
        raise ValueError(f"unknown setting {key!r} (known: {', '.join(sorted(DEFAULTS))})")
    if raw is None:
        default = DEFAULTS[key]
        return list(default) if isinstance(default, list) else default
    if key in _BOOL_KEYS:
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        if text in ("1", "true", "on", "yes"):
            return True
        if text in ("0", "false", "off", "no"):
            return False
        raise ValueError(f"{key} expects on or off, got {raw!r}")
    if key in _LIST_KEYS:
        items = raw if isinstance(raw, list) else str(raw).split(",")
        values: list[str] = []
        for item in items:
            if not isinstance(item, str):
                raise ValueError(f"{key} expects a comma-separated list of text values")
            if item.strip():
                values.append(item.strip())
        return values
    if isinstance(raw, bool):
        raise ValueError(f"{key} expects a whole number, got {raw!r}")
    number = int(str(raw).strip())
    if number < _INT_MIN[key]:
        raise ValueError(f"{key} must be at least {_INT_MIN[key]}, got {number}")
    if key in _TTL_KEYS and number > HARD_MAX_TTL_S:
        raise ValueError(f"{key} must be at most {HARD_MAX_TTL_S} s (24 h): a pause must always expire")
    return number


def store_dir() -> Path:
    """The janitor's persistent plugin-DATA dir (machine-wide, survives plugin updates)."""
    override = os.environ.get(STORE_DIR_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".claude" / "plugins" / "data" / memory_scopes.JANITOR_DATA_DIR_NAME


def _empty_store() -> dict[str, Any]:
    return {"settings": {}, "projects": {}}


def read_store(directory: Path | None = None) -> dict[str, Any]:
    """The store, or an empty one when the file is absent. Raises StoreError when unreadable:
    a run then skips (fail closed: an unknown pause must not be read as no pause)."""
    path = (directory or store_dir()) / STORE_NAME
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return _empty_store()
    except OSError as exc:
        raise StoreError(f"{STORE_NAME} cannot be read ({type(exc).__name__})") from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise StoreError(f"{STORE_NAME} is not valid JSON") from None
    if not isinstance(data, dict):
        raise StoreError(f"{STORE_NAME} does not hold a JSON object")
    settings = data.get("settings", {})
    projects = data.get("projects", {})
    if not isinstance(settings, dict) or not isinstance(projects, dict):
        raise StoreError(f"{STORE_NAME} has a malformed settings or projects section")
    return {"settings": settings, "projects": {k: v for k, v in projects.items() if isinstance(k, str) and isinstance(v, dict)}}


def settings_of(store: dict[str, Any]) -> dict[str, Any]:
    """DEFAULTS overlaid by the stored values; a stored value that fails validation keeps its default."""
    merged = {k: coerce_setting(k, None) for k in DEFAULTS}
    for key, value in store.get("settings", {}).items():
        if key in DEFAULTS:
            try:
                merged[key] = coerce_setting(key, value)
            except (ValueError, TypeError):
                continue
    merged["pause_default_ttl_s"] = min(merged["pause_default_ttl_s"], merged["pause_max_ttl_s"])
    return merged


@contextlib.contextmanager
def _rmw(directory: Path | None = None) -> Iterator[dict[str, Any]]:
    """Read-modify-write the store under an exclusive flock (two agents pausing at once must not
    lose one record). A corrupt store is replaced by the write; the body raising writes nothing."""
    base = directory or store_dir()
    base.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(base / f"{STORE_NAME}.rmw.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            store = read_store(base)
        except StoreError:
            store = _empty_store()
        yield store
        state.atomic_write(base / STORE_NAME, json.dumps(store, indent=2, sort_keys=True) + "\n")
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def set_setting(key: str, raw: Any, directory: Path | None = None) -> Any:
    """Store `key`; None reverts it to the default. Returns the stored value."""
    value = coerce_setting(key, raw)
    with _rmw(directory) as store:
        if value == DEFAULTS[key]:
            store["settings"].pop(key, None)
        else:
            store["settings"][key] = value
    return value


# --------------------------------------------------------------------------- per-project switch


def repo_key(root: Path | str) -> str:
    """The store key of a repo: its real path, so ~/Code/x and /Volumes/.../Code/x are one key."""
    return os.path.realpath(str(root))


def _clean(text: Any, limit: int) -> str:
    """One line of printable text, at most `limit` characters (a reason or a name is logged)."""
    flat = "".join(ch if ch.isprintable() else " " for ch in str(text or ""))
    return " ".join(flat.split())[:limit]


def _ts(epoch: float) -> str:
    return datetime.fromtimestamp(epoch).astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


def parse_ttl(text: str) -> int:
    """'90s', '30m', '2h', '1d' or bare seconds -> seconds."""
    match = re.fullmatch(r"\s*(\d+)\s*([smhd]?)\s*", str(text).lower())
    if match is None:
        raise ValueError(f"cannot read the duration {text!r} (use e.g. 90s, 30m, 2h)")
    return int(match.group(1)) * {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}[match.group(2)]


def _live_pause(record: Any, now: float) -> bool:
    return isinstance(record, dict) and isinstance(record.get("until"), (int, float)) and now < record["until"]


def _prune(store: dict[str, Any], now: float) -> None:
    """Drop expired pauses and empty project entries (housekeeping on every write)."""
    for key in list(store["projects"]):
        entry = store["projects"][key]
        if "pause" in entry and not _live_pause(entry["pause"], now):
            del entry["pause"]
        if not entry:
            del store["projects"][key]


def pause(
    root: Path | str,
    *,
    by: str,
    reason: str,
    ttl_s: int | None = None,
    session: str = "",
    until_session_end: bool = False,
    now: float | None = None,
    directory: Path | None = None,
) -> dict[str, Any]:
    """Pause auto-commit in one repo. Every pause expires: after `ttl_s` (default the
    pause_default_ttl_s setting), and with `until_session_end` also when that session ends."""
    why = _clean(reason, 300)
    if not why:
        raise ValueError("a reason is required: say what must not be committed")
    session_id = _clean(session, 80)
    if until_session_end and not session_id:
        raise ValueError("--until-session-end needs the session id (--session)")
    t = int(time.time() if now is None else now)
    with _rmw(directory) as store:
        settings = settings_of(store)
        if ttl_s is None:
            ttl = settings["pause_max_ttl_s"] if until_session_end else settings["pause_default_ttl_s"]
        else:
            ttl = int(ttl_s)
        if not MIN_TTL_S <= ttl <= settings["pause_max_ttl_s"]:
            raise ValueError(f"a pause lasts {MIN_TTL_S} s to {settings['pause_max_ttl_s']} s, got {ttl} s")
        record = {
            "by": _clean(by, 80) or "unknown agent",
            "reason": why,
            "at": t,
            "until": t + ttl,
            "session": session_id,
            "until_session_end": bool(until_session_end),
        }
        _prune(store, t)
        store["projects"].setdefault(repo_key(root), {})["pause"] = record
    return record


def opt_out(root: Path | str, *, by: str, reason: str, now: float | None = None, directory: Path | None = None) -> dict[str, Any]:
    """The permanent per-project opt-out: no expiry, cleared only by resume()."""
    why = _clean(reason, 300)
    if not why:
        raise ValueError("a reason is required for a permanent opt-out")
    t = int(time.time() if now is None else now)
    record = {"by": _clean(by, 80) or "unknown agent", "reason": why, "at": t}
    with _rmw(directory) as store:
        _prune(store, t)
        store["projects"].setdefault(repo_key(root), {})["opt_out"] = record
    return record


def resume(root: Path | str, *, now: float | None = None, directory: Path | None = None) -> dict[str, Any]:
    """Clear the pause and the opt-out of one repo; returns what was cleared (None when absent)."""
    t = int(time.time() if now is None else now)
    with _rmw(directory) as store:
        entry = store["projects"].pop(repo_key(root), {})
        _prune(store, t)
    return {"pause": entry.get("pause") if _live_pause(entry.get("pause"), t) else None, "opt_out": entry.get("opt_out")}


def end_session(session: str, *, now: float | None = None, directory: Path | None = None) -> list[str]:
    """Clear every until-session-end pause made by `session`; returns the repo keys cleared."""
    session_id = _clean(session, 80)
    if not session_id:
        return []
    t = int(time.time() if now is None else now)
    cleared: list[str] = []
    with _rmw(directory) as store:
        for key, entry in store["projects"].items():
            record = entry.get("pause")
            if isinstance(record, dict) and record.get("until_session_end") and record.get("session") == session_id:
                del entry["pause"]
                cleared.append(key)
        _prune(store, t)
    return cleared


def describe_pause(record: dict[str, Any], now: float) -> str:
    left_min = max(0, int((record["until"] - now + 59) // 60))
    scope = " (or when its session ends)" if record.get("until_session_end") else ""
    return f"paused by {record.get('by', '?')} at {_ts(record.get('at', 0))} until {_ts(record['until'])}{scope}, {left_min} min left: {record.get('reason', '')}"


def project_block(root: Path, store: dict[str, Any], now: float) -> str | None:
    """Why this repo must not be committed now (opt-out or a live pause), or None."""
    if (Path(root) / OPT_OUT_FILE).exists():
        return f"opted out by the {OPT_OUT_FILE} file at the repo root"
    entry = store["projects"].get(repo_key(root), {})
    opted = entry.get("opt_out")
    if isinstance(opted, dict):
        return f"opted out by {opted.get('by', '?')} at {_ts(opted.get('at', 0))}: {opted.get('reason', '')}"
    record = entry.get("pause")
    if _live_pause(record, now):
        return describe_pause(record, now)
    return None


def blocked_reason(root: Path, store: dict[str, Any], now: float) -> str | None:
    if not settings_of(store)["enabled"]:
        return "disabled machine-wide (setting enabled = off)"
    return project_block(root, store, now)


# --------------------------------------------------------------------------- git helpers


def _git_env(index: Path | None = None) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in _GIT_ENV_DROP}
    # Optional locks off: a read that takes .git/index.lock can kill a concurrent write (janitor#245).
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_TERMINAL_PROMPT"] = "0"
    if index is not None:
        env["GIT_INDEX_FILE"] = str(index)
    return env


def _git(root: Path, *args: str, index: Path | None = None, stdin: bytes | None = None, timeout: float = 60.0) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [exe("git"), "--literal-pathspecs", "-C", str(root), *args],
        input=stdin, capture_output=True, check=False, timeout=timeout, env=_git_env(index),
    )


def _out(result: subprocess.CompletedProcess[bytes]) -> str:
    return os.fsdecode(result.stdout).strip() if result.returncode == 0 else ""


def _split_z(raw: bytes) -> list[str]:
    return [os.fsdecode(p) for p in raw.split(b"\0") if p]


def _nul(paths: Sequence[str]) -> bytes:
    return b"\0".join(os.fsencode(p) for p in paths)


def _last_line(raw: bytes) -> str:
    lines = [ln for ln in os.fsdecode(raw).splitlines() if ln.strip()]
    return _clean(lines[-1], 200) if lines else "no message"


def repo_root_of(directory: Path | str) -> Path | None:
    try:
        top = _out(_git(Path(directory), "rev-parse", "--show-toplevel", timeout=15.0))
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(top) if top else None


def parse_porcelain(raw: bytes) -> list[tuple[str, str, str | None]]:
    """`git status --porcelain=v1 -z` -> [(XY, path, rename source or None)]."""
    parts = raw.split(b"\0")
    entries: list[tuple[str, str, str | None]] = []
    i = 0
    while i < len(parts):
        record = parts[i]
        i += 1
        if len(record) < 4:
            continue
        xy = record[:2].decode("ascii", "replace")
        path = os.fsdecode(record[3:])
        source = None
        if "R" in xy or "C" in xy:  # -z puts the source after the target, as its own field
            source = os.fsdecode(parts[i]) if i < len(parts) else None
            i += 1
        entries.append((xy, path, source))
    return entries


# --------------------------------------------------------------------------- logging


def _log(root: Path, text: str) -> None:
    """One line in <root>/.janitor/logs/auto-commit.log (rotated at 1 MiB). Never raises."""
    try:
        logs = Path(root) / ".janitor" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        path = logs / LOG_NAME
        with contextlib.suppress(OSError):
            if path.stat().st_size > _LOG_MAX_BYTES:
                os.replace(path, path.with_name(LOG_NAME + ".1"))
        sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
        prefix = f"[{_ts(time.time())}]" + (f" [s:{sid[:8]}]" if sid else "")
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"{prefix} {_clean(text, 600)}\n")
    except OSError:
        pass


def _done(root: Path, outcome: Outcome) -> Outcome:
    if outcome.logged and outcome.status != "launched":
        _log(root, outcome.line())
    return outcome


def log_event(root: Path, text: str) -> None:
    """Record a switch event (on, off, opt-out) in the same log the runs write, as an audit trail."""
    _log(root, text)


def log_tail(root: Path, count: int = 5) -> list[str]:
    try:
        lines = (Path(root) / ".janitor" / "logs" / LOG_NAME).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return lines[-count:] if count > 0 else []


# --------------------------------------------------------------------------- Stop hook side


def writer_tasks(payload: Any) -> list[str] | None:
    """The Stop payload's background tasks that may still be writing (subagents, workflows,
    teammates, a shell running git or publish.py); None when the payload has no task list."""
    if not isinstance(payload, dict) or not isinstance(payload.get("background_tasks"), list):
        return None
    found: list[str] = []
    for task in payload["background_tasks"]:
        if not isinstance(task, dict):
            continue
        kind = str(task.get("type") or "").strip().lower()
        if kind in _WRITER_TASK_TYPES:
            label = task.get("agent_type") or task.get("name") or task.get("id") or ""
            found.append(_clean(f"{kind} {label}", 80))
        elif kind == "shell" and _GIT_SHELL_RE.search(str(task.get("command") or "")):
            found.append("shell task running git or publish.py")
    return found


def paused_subagents(payload: Any, now: float) -> list[str]:
    """Subagents waiting on a background shell they started (janitor#459). They resume and go on editing, but the task
    list holds only the shell, with no owner, so the owner is read from the subagent transcripts: a Bash result there
    names the shell's id. Advisory: anything unreadable counts as no owner."""
    if not isinstance(payload, dict) or not isinstance(payload.get("background_tasks"), list):
        return []
    shells = [t for t in payload["background_tasks"] if isinstance(t, dict) and str(t.get("type") or "").strip().lower() == "shell"]
    needles = [f'"backgroundTaskId":{json.dumps(t["id"])}'.encode() for t in shells if isinstance(t.get("id"), str) and t["id"]]
    transcript = payload.get("transcript_path")
    if not needles or not isinstance(transcript, str) or not transcript:
        return []
    found: list[str] = []
    try:
        for path in sorted(Path(transcript).expanduser().with_suffix("").joinpath("subagents").rglob("*.jsonl")):
            with contextlib.suppress(OSError):  # one file that vanished must not hide the others
                if now - path.stat().st_mtime > _PAUSED_SUBAGENT_MAX_S:
                    continue
                with path.open("rb") as fh:
                    if any(needle in line for line in fh for needle in needles):
                        found.append(_clean(path.stem, 80))
    except OSError:
        pass
    return found


def live_pending_agents(project_dir: Path, now: float, window_s: int) -> list[str]:
    """Fallback when the payload has no task list: non-stopped pending-agents entries whose
    transcript moved within `window_s`. Advisory: a manifest fault returns []."""
    try:
        import pending_agents  # noqa: PLC0415  (sibling lib, only needed on this path)

        entries = pending_agents.load_pending(int(now), state_dir=Path(project_dir) / ".janitor" / "state")
        return [_clean(e.get("description") or e.get("agentId") or "agent", 80) for e in entries if pending_agents.agent_is_live(e, int(now), window_s)]
    except Exception:  # noqa: BLE001 - advisory fallback; the worker's quiet window still holds back hot files
        return []


Spawn = Callable[[list[str], dict[str, str], Path], None]


def _spawn_detached(argv: list[str], env: dict[str, str], log_path: Path) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as fh:
        # Own session and no inherited stdio: the Stop hook returns at once and Claude Code
        # never waits on a pipe the worker holds.
        subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True, close_fds=True, env=env)  # noqa: S603


def on_stop(raw_payload: str, *, spawn: Spawn | None = None, now: float | None = None) -> Outcome:
    """Stop hook entry: the cheap gates, then the detached worker. Never raises on bad input."""
    t = time.time() if now is None else now
    try:
        payload = json.loads(raw_payload) if raw_payload.strip() else {}
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    inert = staged_secret_scan._inert_reason()
    if inert is not None:
        return Outcome("skipped", f"janitor inactive: {inert}", logged=False)
    project = os.environ.get("CLAUDE_PROJECT_DIR", "").strip() or str(payload.get("cwd") or "").strip()
    if not project:
        return Outcome("skipped", "no project directory", logged=False)
    root = repo_root_of(project)
    if root is None:
        # Logged only into a folder that exists: a stale cwd must not grow a .janitor tree.
        return _done(Path(project), _skip("not inside a git repository")) if Path(project).is_dir() else Outcome("skipped", "no project directory", logged=False)
    try:
        store = read_store()
    except StoreError as exc:
        return _done(root, _skip(f"settings store unreadable: {exc}"))
    reason = blocked_reason(root, store, t)
    if reason:
        return _done(root, _skip(reason))
    writers = writer_tasks(payload)
    if writers is None:
        live = live_pending_agents(Path(project), t, settings_of(store)["agent_live_window_s"])
        if live:
            return _done(root, _skip(f"{len(live)} agent(s) may still be writing: {', '.join(live[:3])}"))
    elif writers:
        return _done(root, _skip(f"{len(writers)} background task(s) may still be writing: {', '.join(writers[:3])}"))
    paused = paused_subagents(payload, t)
    if paused:
        return _done(root, _skip(f"{len(paused)} subagent(s) waiting on their own shell may still be writing: {', '.join(paused[:3])}"))
    session = _clean(payload.get("session_id") or os.environ.get("CLAUDE_CODE_SESSION_ID", ""), 80)
    argv = [exe("uv"), "run", "--script", "--quiet", str(CLI_PATH), "run", "--root", str(root), "--session", session]
    try:
        (spawn or _spawn_detached)(argv, state.detached_uv_env(), root / ".janitor" / "logs" / WORKER_LOG_NAME)
    except OSError as exc:
        return _done(root, _skip(f"the worker could not start ({type(exc).__name__})"))
    return Outcome("launched")


# --------------------------------------------------------------------------- worker side


@contextlib.contextmanager
def _run_lock(git_dir: Path) -> Iterator[bool]:
    """Non-blocking per-repo lock: True while held, False when another run holds it."""
    fd = os.open(str(git_dir / _RUN_LOCK), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            with contextlib.suppress(OSError):
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _git_dir(root: Path) -> Path | None:
    found = _out(_git(root, "rev-parse", "--absolute-git-dir"))
    return Path(found) if found else None


def run_in_progress(root: Path) -> bool:
    git_dir = _git_dir(root)
    if git_dir is None:
        return False
    with _run_lock(git_dir) as held:
        return not held


def wait_for_idle(root: Path, timeout_s: float = 120.0) -> bool:
    """Wait until no run holds the repo lock (an off switch then knows no run is mid-commit)."""
    deadline = time.monotonic() + timeout_s
    while run_in_progress(root):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.5)
    return True


def _pid_alive(pid: Any) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _publish_running(root: Path, now: float) -> bool:
    """The same live-lock test as scripts/hooks/pre-tool-publish-lock.py."""
    try:
        lock = json.loads((root / ".janitor" / "state" / "publish-in-progress.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(lock, dict) or not _pid_alive(lock.get("pid")):
        return False
    started = lock.get("started")
    return isinstance(started, (int, float)) and now - started <= _PUBLISH_LOCK_MAX_AGE_S


def _busy(root: Path, git_dir: Path, settings: dict[str, Any], now: float) -> str | None:
    for marker in _BUSY_MARKERS:
        if (git_dir / marker).exists():
            return f"a git operation is in progress ({marker})"
    if (git_dir / "index.lock").exists():
        return "another git write holds index.lock"
    if _publish_running(root, now):
        return "a publish.py release is running on this repo"
    if _git(root, "symbolic-ref", "-q", "HEAD").returncode != 0:
        return "detached HEAD"
    if not _out(_git(root, "rev-parse", "-q", "--verify", "HEAD")):
        return "the branch has no commit yet"
    branch = _out(_git(root, "symbolic-ref", "-q", "--short", "HEAD"))
    if branch in settings["protected_branches"]:
        return f"branch {branch} is protected (setting protected_branches)"
    return None


def _select(root: Path, entries: list[tuple[str, str, str | None]], settings: dict[str, Any], now: float) -> tuple[list[str], list[str], list[str], int]:
    """(paths to add, paths to remove, held back with reason, excluded count)."""

    def excluded_path(path: str) -> bool:
        return any(fnmatch.fnmatchcase(path, glob) for glob in settings["exclude_globs"])

    # Removed from the person's index (git rm --cached, or the source of a staged rename): committed
    # as removed and NEVER added back from the working tree, whatever order status lists the
    # entries in. Untracking a file that holds a secret must not be undone by a checkpoint.
    gone: set[str] = set()
    for xy, path, source in entries:
        if xy[0] == "D":
            gone.add(path)
        elif xy[0] == "R" and source:
            gone.add(source)
    excluded = sum(1 for path in gone if excluded_path(path))
    removes = sorted(path for path in gone if not excluded_path(path))
    adds: list[str] = []
    held: list[str] = []
    seen: set[str] = set(gone)
    for xy, path, _source in entries:
        if xy == "!!" or path in seen:
            continue
        if xy == "??" and not any(fnmatch.fnmatchcase(path, glob) for glob in settings["allow_new_globs"]):
            continue
        seen.add(path)
        if excluded_path(path):
            excluded += 1
            continue
        try:
            info = (root / path).lstat()
        except FileNotFoundError:
            info = None
        if info is not None:
            if xy == "??" and info.st_size > settings["max_new_file_bytes"]:
                held.append(f"{path} (new file over {settings['max_new_file_bytes']} bytes)")
                continue
            age = now - info.st_mtime
            if age < settings["quiet_window_s"]:
                held.append(f"{path} (modified {max(age, 0.0):.1f} s ago)")
                continue
        adds.append(path)
    return adds, removes, held, excluded


def build_message(paths: Sequence[str]) -> str:
    """The why-less checkpoint message: what changed, never a guessed why, and the trailer."""
    count = len(paths)
    lines = [
        f"{SUBJECT} ({count} file{'' if count == 1 else 's'})",
        "",
        "Automatic checkpoint made by the ai-maestro-janitor at the end of a Claude Code turn.",
        "It records what changed, not why: the agent that made the change gives the reason in",
        "its own commit, its TRDD or the code comments.",
        "",
        "Files:",
    ]
    lines += [f"- {_clean(p, 200)}" for p in paths[:_MAX_LISTED_FILES]]
    if count > _MAX_LISTED_FILES:
        lines.append(f"- ... and {count - _MAX_LISTED_FILES} more")
    lines += ["", TRAILER, ""]
    return "\n".join(lines)


def _scan(root: Path, scanner: Sequence[str], index: Path, extra: Sequence[str] = ()) -> str | None:
    """Run the shield's staged scan on the private index; None = clean, else the skip reason.
    Exit 1 blocks; any other non-zero exit, and an inert answer, mean nothing was scanned."""
    try:
        result = subprocess.run([*scanner, *extra], cwd=str(root), capture_output=True, check=False, timeout=_SCAN_TIMEOUT_S, env=_git_env(index))
    except subprocess.TimeoutExpired:
        return "the secret scan timed out"
    out = os.fsdecode(result.stdout)
    if result.returncode == 0:
        if out.lstrip().startswith("staged-secret-scan: inert"):
            return "the secret scan is inert, so nothing was scanned"
        return None
    if result.returncode == 1:
        # The scanner prints file, line and kind only, never a value (staged_secret_scan._report).
        hits = [ln.strip() for ln in out.splitlines() if ln.startswith("  ") and "[" in ln][:5]
        return "secret shield blocked the checkpoint: " + ("; ".join(hits) or "see the scanner output")
    return f"the secret scan could not run (exit {result.returncode})"


def _catch_up(root: Path, paths: Sequence[str], attempts: int = 10) -> bool:
    """Make the person's index match the new HEAD for `paths` only (retried while index.lock is held)."""
    for attempt in range(attempts):
        result = _git(root, "reset", "-q", "--pathspec-from-file=-", "--pathspec-file-nul", "HEAD", stdin=_nul(paths))
        if result.returncode == 0:
            return True
        if attempt + 1 < attempts:
            time.sleep(0.3)
    return False


def _recover_journal(root: Path, git_dir: Path) -> None:
    """Finish the index catch-up of a checkpoint whose run died between commit and catch-up."""
    journal = git_dir / _JOURNAL
    try:
        data = journal.read_bytes()
    except FileNotFoundError:
        return
    head0, *rest = data.split(b"\0")
    recorded = head0.decode("ascii", "replace")
    paths = [os.fsdecode(p) for p in rest if p]
    current = _out(_git(root, "rev-parse", "-q", "--verify", "HEAD"))
    if current and current != recorded:
        parent = _out(_git(root, "rev-parse", "-q", "--verify", "HEAD^"))
        body = _out(_git(root, "log", "-1", "--format=%B", "HEAD"))
        if parent == recorded and TRAILER in body and _catch_up(root, paths):
            _log(root, f"recovered: finished the index catch-up of {current[:12]}")
        else:
            _log(root, "journal dropped: HEAD moved past the checkpoint; run git status to check the index")
    journal.unlink(missing_ok=True)


def run_once(
    root: Path | str,
    *,
    session: str = "",
    now: float | None = None,
    scanner: Sequence[str] | None = None,
    directory: Path | None = None,
) -> Outcome:
    """The worker: every gate again, then one checkpoint commit. Logs and returns the outcome.
    `scanner` exists for tests; the default is the shield's own staged_secret_scan.py."""
    del session  # the session prefix reaches the log through CLAUDE_CODE_SESSION_ID
    base = Path(root)
    scan_argv = list(scanner) if scanner else [sys.executable, str(SCANNER_PATH)]
    try:
        return _run(base, now=now, scanner=scan_argv, directory=directory)
    except (OSError, subprocess.SubprocessError) as exc:
        return _done(base, _skip(f"git or the scanner could not run ({type(exc).__name__})"))


def _run(base: Path, *, now: float | None, scanner: list[str], directory: Path | None) -> Outcome:
    t = time.time() if now is None else now
    inert = staged_secret_scan._inert_reason()
    if inert is not None:
        return Outcome("skipped", f"janitor inactive: {inert}", logged=False)
    root = repo_root_of(base)
    if root is None:
        return _done(base, _skip("not inside a git repository"))
    try:
        store = read_store(directory)
    except StoreError as exc:
        return _done(root, _skip(f"settings store unreadable: {exc}"))
    reason = blocked_reason(root, store, t)
    if reason:
        return _done(root, _skip(reason))
    git_dir = _git_dir(root)
    if git_dir is None:
        return _done(root, _skip("the git dir cannot be resolved"))
    with _run_lock(git_dir) as held:
        if not held:
            return _done(root, _skip("another auto-commit run is in progress"))
        _recover_journal(root, git_dir)
        return _done(root, _commit(root, git_dir, settings_of(store), t, now, scanner, directory))


def _commit(root: Path, git_dir: Path, settings: dict[str, Any], t: float, now: float | None, scanner: list[str], directory: Path | None) -> Outcome:
    head = ""
    # Bound before the loop only for pyright: range(2) always runs at least once, so _select sets them.
    adds: list[str] = []
    removes: list[str] = []
    held: list[str] = []
    excluded = 0
    for attempt in range(2):
        # Checked again after the quiet-window wait: a merge or rebase may have started meanwhile.
        busy = _busy(root, git_dir, settings, t)
        if busy:
            return _skip(busy)
        head = _out(_git(root, "rev-parse", "-q", "--verify", "HEAD"))
        status = _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=all")
        if status.returncode != 0:
            return _skip(f"git status failed: {_last_line(status.stderr)}")
        entries = parse_porcelain(status.stdout)
        unmerged = [path for xy, path, _ in entries if xy in _UNMERGED]
        if unmerged:
            return _skip(f"{len(unmerged)} unmerged path(s)")
        adds, removes, held, excluded = _select(root, entries, settings, t)
        if attempt or now is not None or not any(" (modified " in h for h in held):
            break
        # The turn's LAST edit is often seconds old when the worker starts: wait the quiet window out
        # once (at most _QUIET_WAIT_CAP_S) and look again, so that edit lands in THIS turn's checkpoint
        # instead of the next one. A file still being written after the wait stays held back.
        time.sleep(min(settings["quiet_window_s"], _QUIET_WAIT_CAP_S))
        t = time.time()
    notes = []
    if held:
        notes.append(f"held back {len(held)}: {', '.join(held[:3])}")
    if excluded:
        notes.append(f"{excluded} path(s) excluded by exclude_globs")
    note = "; ".join(notes)
    total = len(adds) + len(removes)
    if total == 0:
        return Outcome("nothing", note)
    if total > settings["max_files"]:
        return _skip(f"{total} changed files exceed max_files {settings['max_files']}")
    # A path deleted from the working tree is staged as a deletion only when HEAD has it ("AD":
    # added to the index, then deleted, is in neither and would fail the add).
    missing = {p for p in adds if not os.path.lexists(root / p)}
    if missing:
        in_head = set(_split_z(_git(root, "ls-tree", "-r", "-z", "--name-only", "HEAD", "--", *sorted(missing)).stdout))
        adds = [p for p in adds if p not in missing or p in in_head]
    index = git_dir / _INDEX
    message_file = git_dir / _MSG
    journal = git_dir / _JOURNAL
    try:
        index.unlink(missing_ok=True)
        if _git(root, "read-tree", "HEAD", index=index).returncode != 0:
            return _skip("the private index could not be seeded from HEAD")
        if removes:
            removed = _git(root, "rm", "--cached", "-q", "--ignore-unmatch", "--pathspec-from-file=-", "--pathspec-file-nul", index=index, stdin=_nul(removes))
            if removed.returncode != 0:
                return _skip(f"git rm --cached refused: {_last_line(removed.stderr)}")
        if adds:
            added = _git(root, "add", "--pathspec-from-file=-", "--pathspec-file-nul", index=index, stdin=_nul(adds))
            if added.returncode != 0:
                return _skip(f"git add refused: {_last_line(added.stderr)}")
        diff = _git(root, "diff", "--cached", "--name-only", "-z", "--no-renames", "HEAD", index=index)
        if diff.returncode != 0:
            return _skip(f"the staged set cannot be read: {_last_line(diff.stderr)}")
        staged = _split_z(diff.stdout)
        if not staged:
            return Outcome("nothing", note)
        blocked = _scan(root, scanner, index)
        if blocked:
            return _skip(blocked)
        message_file.write_text(build_message(staged), encoding="utf-8")
        blocked = _scan(root, scanner, index, ("--message-file", str(message_file)))
        if blocked:
            return _skip(blocked)
        # A pause set while this run prepared the checkpoint still wins: the person or agent who
        # paused must never find a commit made after the pause.
        try:
            fresh = read_store(directory)
        except StoreError as exc:
            return _skip(f"settings store unreadable: {exc}")
        late = blocked_reason(root, fresh, time.time() if now is None else now)
        if late:
            return _skip(f"{late} (set while the checkpoint was being prepared)")
        if _out(_git(root, "rev-parse", "-q", "--verify", "HEAD")) != head:
            return _skip("HEAD moved while the checkpoint was being prepared")
        journal.write_bytes(head.encode("ascii") + b"\0" + _nul(staged))
        # The repo's own hooks run (pre-commit, ubs, prepare-commit-msg, commit-msg): never --no-verify.
        commit = _git(root, "commit", "-q", "-F", str(message_file), index=index, timeout=_COMMIT_TIMEOUT_S)
        if commit.returncode != 0:
            journal.unlink(missing_ok=True)
            return _skip(f"the commit was refused: {_last_line(commit.stderr or commit.stdout)}")
        sha = _out(_git(root, "rev-parse", "HEAD"))
        if not sha or sha == head:
            journal.unlink(missing_ok=True)
            return _skip("git reported a commit but HEAD did not move")
        parent = _out(_git(root, "rev-parse", "-q", "--verify", "HEAD^"))
        changed = _split_z(_git(root, "diff-tree", "-r", "-z", "--name-only", "--no-renames", "--no-commit-id", parent or EMPTY_TREE, sha).stdout)
        strays = sorted(set(changed) - set(staged))
        if parent != head or strays:
            # Built on an older HEAD (it would undo the commit that landed meanwhile) or carrying a
            # file nobody scanned: compare-and-swap back to the parent.
            rollback = _git(root, "update-ref", "-m", "janitor auto-commit: rollback", "HEAD", parent, sha)
            journal.unlink(missing_ok=True)
            what = "HEAD moved during the commit" if parent != head else f"a hook added files outside the checkpoint: {', '.join(strays[:3])}"
            done = "the checkpoint was rolled back" if rollback.returncode == 0 else f"THE ROLLBACK FAILED, check commit {sha[:12]} by hand"
            return _skip(f"{what}; {done}")
        if _catch_up(root, staged):
            journal.unlink(missing_ok=True)
        else:
            note = "; ".join(filter(None, [note, "the index catch-up is pending (journal kept, the next run finishes it)"]))
        return Outcome("committed", note, sha, tuple(staged))
    finally:
        index.unlink(missing_ok=True)
        message_file.unlink(missing_ok=True)


# --------------------------------------------------------------------------- status


def other_autocommitters(root: Path) -> list[str]:
    """Enabled plugins named autocommit (autocommit@claude-autocommit): both would commit at turn end."""
    found: dict[str, bool] = {}
    # janitor#460: later files win (user, then project, then local), so a local false turns off a user true.
    for path in (Path.home() / ".claude" / "settings.json", root / ".claude" / "settings.json", root / ".claude" / "settings.local.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        enabled = data.get("enabledPlugins") if isinstance(data, dict) else None
        if isinstance(enabled, dict):
            found.update({str(name): on is True for name, on in enabled.items() if str(name).split("@")[0] == "autocommit"})
    return sorted(name for name, on in found.items() if on)


def status_lines(root: Path, *, now: float | None = None, directory: Path | None = None, tail: int = 5) -> list[str]:
    t = time.time() if now is None else now
    inert = staged_secret_scan._inert_reason()
    error = None
    try:
        store = read_store(directory)
    except StoreError as exc:
        store, error = _empty_store(), str(exc)
    settings = settings_of(store)
    if inert is not None:
        head = f"INACTIVE (janitor inactive: {inert})"
    elif error:
        head = f"SKIPPING every turn (settings store unreadable: {error}); /janitor-auto-commit-on rewrites it"
    else:
        head = blocked_reason(root, store, t) or "ON"
    lines = [f"Auto-commit in {root}: {head}"]
    lines.append(
        "Settings: protected branches: " + (", ".join(settings["protected_branches"]) or "none")
        + "; new files allowed: " + (", ".join(settings["allow_new_globs"]) or "none")
        + "; excluded: " + (", ".join(settings["exclude_globs"]) or "none")
        + f"; max files {settings['max_files']}; pause default {settings['pause_default_ttl_s'] // 60} min, max {settings['pause_max_ttl_s'] // 60} min"
    )
    # janitor#460: with the opt-out file nobody here commits at turn end, so neither warning holds.
    others = [] if (Path(root) / OPT_OUT_FILE).exists() else other_autocommitters(root)
    if others:
        lines.append(f"Warning: {', '.join(others)} is enabled too: both commit at turn end.")
    if HOOKLESS_AUTOCOMMITTER in others:
        lines.append(f"{HOOKLESS_AUTOCOMMITTER}: {HOOKLESS_NOTE}.")
    if run_in_progress(root):
        lines.append("A run is in progress now.")
    recent = log_tail(root, tail)
    lines.append("Last runs:" if recent else "Last runs: none logged yet")
    lines += [f"  {ln}" for ln in recent]
    return lines
