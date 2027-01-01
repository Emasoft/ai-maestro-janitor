#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""memory_distill_worker: the one machine-wide drain of the memory mod's spool (TRDD-UDQLNMWP).

WHY A SEPARATE PROCESS: the mod (hooks/memory-distill) must never hold a turn, and about 26 sessions with
their subagents can end turns at once on this machine (a local model server took 11.6 GB and the host hit a
load of 113 on 2026-11-29). So the mod only writes one small spool file per kept turn, with ids, paths and
byte offsets and no turn text, and this worker drains the spool oldest first, one model call at a time, under
an exclusive lock: one worker for the whole machine.

PER JOB: read the turn from its transcript (memory_distill_turn), render and filter it, redact it through the
secret-shield bridge (transcript_redact.redact_texts_all; when redaction cannot run the job is dropped, never
sent), check that the llm-ext profile is LOCAL and fully calibrated, ask it for memories with fixed
instructions (memory_distill_atoms.INSTRUCTIONS), keep only candidates that pass the atom gates, route each to
LOCAL, PROJECT or USER, skip duplicates, and write through memgrep verbs with the scope root given as an
absolute path (WIKIMEM_<SCOPE>_SCOPE_PATH), then validate and lint the page.

`--kick` is what the mod runs: it returns at once and starts a detached `--run` only when no worker holds the
lock. `--run` exits after IDLE_EXIT_S with an empty spool, or after MAX_RUN_S in all.

Nothing here prints turn text: the log and the status file carry outcomes and counts only.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import memory_distill_atoms as mda  # noqa: E402
import memory_distill_turn as mdt  # noqa: E402
import memory_scopes  # noqa: E402
import transcript_redact  # noqa: E402
import user_mem_lib  # noqa: E402

JOB_VERSION = 1
# The candidates that restate an existing atom with a lesson wait here for the owner; it sits in the worker folder, never in a memory folder.
SUPERSEDE_QUEUE_NAME = "memory-distill-supersede-queue.jsonl"
SETTLE_S = 3.0            # a spool file younger than this may still be being written ($.fs.write is not atomic)
BROKEN_AFTER_S = 600.0    # a spool file that still does not parse after this is dropped
SPOOL_CAP = 64            # the most jobs kept; the oldest beyond it are dropped and counted
JOB_MAX_AGE_S = 6 * 3600  # a turn older than this is not distilled any more
IDLE_EXIT_S = 60.0
MAX_RUN_S = 2 * 3600.0
POLL_S = 2.0
ALIVE_EVERY_S = 20.0      # the mod kicks a new worker when the alive file is older than 60 s
LLM_TIMEOUT_S = 600
REDACT_TIMEOUT_S = 120.0
SEEN_CAP = 2000
LOG_MAX_BYTES = 1_000_000
PREFLIGHT_TTL_S = 600.0
PUBLISH_LOCK_MAX_AGE_S = 3600
# The janitor's own curator agents write memory themselves; distilling their turns would feed the corpus to itself.
JANITOR_AGENT_PREFIX = "ai-maestro-janitor:"
REVIEW_PREFIXES = ("ROLE: REVIEW", "ROLE: MEASURE")
MIN_ASSISTANT_CHARS = 200
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_TRDD_RE = re.compile(r"\bTRDD-([A-Z0-9]{8})\b")
_LOOPBACK = ("127.0.0.1", "localhost", "[::1]", "::1")
_SCOPE_ENV = {"LOCAL": "WIKIMEM_LOCAL_SCOPE_PATH", "PROJECT": "WIKIMEM_PROJECT_SCOPE_PATH", "USER": "WIKIMEM_USER_SCOPE_PATH"}
_SCOPE_FLAG = {"LOCAL": "local", "PROJECT": "private-project", "USER": "user"}
_CHANGED_SINCE = "changed since your command was enqueued"


@dataclass(frozen=True)
class Paths:
    base: Path
    spool: Path
    lock: Path
    alive: Path
    seen: Path
    log: Path
    status: Path


def paths_for(home: Path) -> Paths:
    base = home / ".claude" / "plugins" / "data" / memory_scopes.JANITOR_DATA_DIR_NAME / "memory-distill"
    return Paths(base, base / "spool", base / "worker.lock", base / "worker.alive", base / "seen.json", base / "log.jsonl", base / "status.json")


@dataclass(frozen=True)
class Job:
    """One spool record, as the mod writes it (hooks/memory-distill/logic.ts spoolRecord)."""

    session_id: str
    agent_id: str | None
    turn_id: str
    transcript: Path
    start_size: int
    end_size: int
    root: Path
    profile: str
    ended_at_ms: int


def parse_job(data: object) -> Job | None:
    """A Job from a parsed spool file, or None when any field is missing or of the wrong shape."""
    if not isinstance(data, dict) or data.get("v") != JOB_VERSION:
        return None
    sid, aid, tid = data.get("sessionId"), data.get("agentId"), data.get("turnId")
    transcript, root, profile = data.get("transcriptPath"), data.get("root"), data.get("profile")
    start, end, ended = data.get("startSize"), data.get("endSize"), data.get("endedAt")
    if not (isinstance(sid, str) and _ID_RE.fullmatch(sid) and isinstance(tid, str) and _ID_RE.fullmatch(tid)):
        return None
    if aid is not None and not (isinstance(aid, str) and _ID_RE.fullmatch(aid)):
        return None
    if not (isinstance(transcript, str) and transcript.endswith(".jsonl") and os.path.isabs(transcript)):
        return None
    if not (isinstance(root, str) and os.path.isabs(root) and isinstance(profile, str) and _ID_RE.fullmatch(profile)):
        return None
    if not (isinstance(start, int) and isinstance(end, int) and end >= 0 and isinstance(ended, int)):
        return None
    return Job(sid, aid, tid, Path(transcript), start, end, Path(root), profile, ended)


# --- spool -----------------------------------------------------------------------------------------------


def ready_jobs(spool: Path, now: float) -> tuple[list[tuple[Path, Job]], dict[str, int]]:
    """The spool files ready to work, oldest first, and a count of the files dropped (broken, over the cap)."""
    dropped: dict[str, int] = {}
    try:
        files = sorted(spool.glob("*.json"))
    except OSError:
        return [], dropped
    for extra in files[: max(0, len(files) - SPOOL_CAP)]:
        # WHY drop the OLDEST: a backlog means the machine cannot keep up, and the newest turns are the ones a
        # session is most likely to come back to. The count goes to the status file, never silently away.
        with contextlib.suppress(OSError):
            extra.unlink()
        dropped["over-cap"] = dropped.get("over-cap", 0) + 1
    out: list[tuple[Path, Job]] = []
    for path in files[max(0, len(files) - SPOOL_CAP) :]:
        try:
            age = now - path.stat().st_mtime
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if age < SETTLE_S:
            continue
        try:
            job = parse_job(json.loads(text))
        except ValueError:
            job = None
        if job is None:
            if age > BROKEN_AFTER_S:
                with contextlib.suppress(OSError):
                    path.unlink()
                dropped["broken-spool-file"] = dropped.get("broken-spool-file", 0) + 1
            continue
        out.append((path, job))
    return out, dropped


def _load_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)


def mark_seen(paths: Paths, turn_id: str, now: float) -> None:
    seen = _load_json(paths.seen, {})
    if not isinstance(seen, dict):
        seen = {}
    seen[turn_id] = int(now)
    if len(seen) > SEEN_CAP:
        seen = dict(sorted(seen.items(), key=lambda kv: kv[1])[-SEEN_CAP:])
    _write_json_atomic(paths.seen, seen)


def was_seen(paths: Paths, turn_id: str) -> bool:
    seen = _load_json(paths.seen, {})
    return isinstance(seen, dict) and turn_id in seen


def record(paths: Paths, entry: dict[str, Any]) -> None:
    """Append one outcome line to the log (counts and ids only) and fold it into the status file."""
    paths.base.mkdir(parents=True, exist_ok=True)
    line = json.dumps(entry, separators=(",", ":"), sort_keys=True)
    with paths.log.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
    if paths.log.stat().st_size > LOG_MAX_BYTES:
        lines = paths.log.read_text(encoding="utf-8").splitlines()[-2000:]
        tmp = paths.log.with_name(".log.jsonl.tmp")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp, paths.log)
    status = _load_json(paths.status, {})
    if not isinstance(status, dict):
        status = {}
    counts = status.setdefault("counts", {})
    last = status.setdefault("last", {})
    outcome = str(entry.get("outcome", "?"))
    counts[outcome] = int(counts.get(outcome, 0)) + 1
    last[outcome] = entry.get("ts")
    status["updated"] = entry.get("ts")
    _write_json_atomic(paths.status, status)


# --- the model --------------------------------------------------------------------------------------------


def _bin(name: str, fallbacks: tuple[str, ...]) -> str | None:
    found = shutil.which(name)
    if found:
        return found
    for candidate in fallbacks:
        path = Path(candidate).expanduser()
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def llm_ext_bin() -> str | None:
    # A detached worker may lack the interactive PATH, as transcript_redact notes for bun.
    return _bin("llm-ext", ("~/.local/bin/llm-ext", "/opt/homebrew/bin/llm-ext", "/usr/local/bin/llm-ext"))


@dataclass
class Preflight:
    ok: bool
    reason: str
    budget_chars: int = 0
    checked_at: float = 0.0


def parse_profile_detail(text: str) -> tuple[str, str, list[str]]:
    """(mode, url, models) from `llm-ext settings profile --show <name>` (format measured 2026-11-29)."""
    mode = url = ""
    models: list[str] = []
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if not sep:
            continue
        key, value = key.strip().lower(), value.strip()
        if key == "mode":
            mode = value
        elif key == "url":
            url = value
        elif key in ("model", "second model", "third model") or key.endswith(" model"):
            if value:
                models.append(value)
    return mode, url, models


def parse_calibration(text: str, profile: str) -> dict[str, tuple[bool, int]]:
    """model -> (calibrated, fill_tokens fact) for `profile`, from `llm-ext models calibration-status`.

    Lines look like `<profile> <runner> '<model>': calibrated <date>; fill_tokens fact 6553, aggregate 0, ...`
    or `<profile> <runner> '<model>': not calibrated (...)` (measured 2026-11-29).
    """
    out: dict[str, tuple[bool, int]] = {}
    rx = re.compile(rf"^{re.escape(profile)} \S+ '([^']+)': (not calibrated|calibrated)(.*)$")
    for line in text.splitlines():
        m = rx.match(line.strip())
        if not m:
            continue
        fact = re.search(r"fill_tokens fact (\d+)", m.group(3))
        out[m.group(1)] = (m.group(2) == "calibrated", int(fact.group(1)) if fact else 0)
    return out


def judge_profile(detail: str, calibration: str, profile: str) -> Preflight:
    """Whether `profile` may receive turn text now, and the turn budget in characters.

    WHY each refusal: a non-local mode or a non-loopback URL would send the turn off the machine; a model still
    calibrating makes llm-ext wait for hours before it sends anything (measured), which would hold the one
    worker lock; a profile with no model fit for facts gives no budget to size the turn by.
    """
    mode, url, models = parse_profile_detail(detail)
    if mode != "local":
        return Preflight(False, f"profile mode is {mode or 'unknown'}, not local")
    host = url.split("//", 1)[-1].split("/", 1)[0].rsplit(":", 1)[0] if url else ""
    if host not in _LOOPBACK:
        return Preflight(False, "profile url is not on this machine")
    if not models:
        return Preflight(False, "profile names no model")
    states = parse_calibration(calibration, profile)
    missing = [m for m in models if m not in states or not states[m][0]]
    if missing:
        return Preflight(False, f"{len(missing)} model(s) of the profile not calibrated yet")
    facts = [states[m][1] for m in models if states[m][1] > 0]
    if not facts:
        return Preflight(False, "no model of the profile is fit for facts")
    # About 3 characters per token for dense text, less the fixed instructions and room for the answer.
    budget = min(facts) * 3 - len(mda.INSTRUCTIONS) - 1500
    if budget < 1000:
        return Preflight(False, "the calibrated context is too small for a turn")
    return Preflight(True, "ready", budget)


def preflight(profile: str, cache: dict[str, Preflight], now: float) -> Preflight:
    cached = cache.get(profile)
    if cached is not None and now - cached.checked_at < PREFLIGHT_TTL_S:
        return cached
    llm = llm_ext_bin()
    if llm is None:
        result = Preflight(False, "llm-ext is not installed")
    else:
        try:
            detail = subprocess.run([llm, "settings", "profile", "--show", profile, "--quiet"], capture_output=True, text=True, timeout=60, check=False)
            calibration = subprocess.run([llm, "models", "calibration-status", "--quiet"], capture_output=True, text=True, timeout=60, check=False)
        except (OSError, subprocess.TimeoutExpired):
            result = Preflight(False, "llm-ext did not answer the preflight")
        else:
            result = judge_profile(detail.stdout, calibration.stdout, profile)
    result.checked_at = now
    cache[profile] = result
    return result


def ask_model(llm: str, profile: str, turn_text: str) -> tuple[str | None, str]:
    """(report text, reason): one llm-ext call on `profile` over the redacted, filtered turn."""
    with tempfile.TemporaryDirectory(prefix="memory-distill-") as tmp_name:
        tmp = Path(tmp_name)
        os.chmod(tmp, 0o700)
        turn_file, instr_file, out_dir = tmp / "turn.txt", tmp / "instructions.txt", tmp / "out"
        out_dir.mkdir()
        turn_file.write_text(turn_text, encoding="utf-8")
        instr_file.write_text(mda.INSTRUCTIONS, encoding="utf-8")
        env = dict(os.environ)
        # WHY both: --output_dir keeps the report out of the git-tracked <project>/reports/ folder llm-ext writes
        # to by default, and the env var covers any piece --output_dir does not reach.
        env["LLM_EXT_OUTPUT_DIR"] = str(out_dir)
        env.pop("CLAUDE_PROJECT_DIR", None)
        argv = [llm, "llm", "ask", str(turn_file), "--instructions_files_paths", str(instr_file), "--profile", profile, "--output_dir", str(out_dir), "--command_timeout", str(LLM_TIMEOUT_S), "--quiet"]
        try:
            ran = subprocess.run(argv, capture_output=True, text=True, timeout=LLM_TIMEOUT_S + 60, check=False, cwd=tmp, env=env)
        except (OSError, subprocess.TimeoutExpired):
            return None, "llm-ext timed out or did not start"
        if ran.returncode != 0:
            return None, f"llm-ext exited {ran.returncode}"
        reports = [Path(line.strip()) for line in ran.stdout.splitlines() if line.strip().endswith(".md")]
        # resolve() on both sides: a macOS temp dir is /var/... and resolves to /private/var/...
        reports = [p for p in reports if p.is_file() and out_dir.resolve() in p.resolve().parents]
        if not reports:
            return None, "llm-ext wrote no report"
        return reports[-1].read_text(encoding="utf-8", errors="replace"), "answered"


# --- scopes and writes ------------------------------------------------------------------------------------


def _git(root: Path, *args: str) -> str | None:
    git = shutil.which("git")
    if git is None:
        return None
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    try:
        ran = subprocess.run([git, "-C", str(root), *args], capture_output=True, text=True, timeout=10, check=False, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return ran.stdout.strip() if ran.returncode == 0 else None


def _publish_running(top: Path, now: float) -> bool:
    lock = _load_json(top / ".janitor" / "state" / "publish-in-progress.json", None)
    if not isinstance(lock, dict):
        return False
    pid, started = lock.get("pid"), lock.get("started")
    if not isinstance(pid, int) or not isinstance(started, (int, float)) or now - started > PUBLISH_LOCK_MAX_AGE_S:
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


def project_root(root: Path, now: float) -> tuple[Path | None, str]:
    """The PROJECT memory root for a session root, or None with the reason a PROJECT write is not safe now.

    WHY each refusal: a linked worktree's PROJECT root dies with its branch; a live publish refuses files that
    appear mid-run (publish.py source-tree guard); a missing memory folder means the project has no PROJECT
    corpus to add to, and creating one is a project decision, not a background one.
    """
    top = _git(root, "rev-parse", "--show-toplevel")
    if not top:
        return None, "not in a git repository"
    git_dir = _git(root, "rev-parse", "--absolute-git-dir")
    common = _git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if git_dir and common and Path(git_dir).resolve() != Path(common).resolve():
        return None, "linked worktree"
    if _publish_running(Path(top), now):
        return None, "a publish is running"
    mem = Path(top) / ".claude" / "project" / "memory"
    return (mem, "ok") if mem.is_dir() else (None, "no PROJECT memory folder")


def _memgrep(memgrep: str, args: list[str], scope: str, scope_root: Path, stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    # WHY the env var and never the cwd: memgrep resolves a LOCAL write from the cwd (ticket T-LK6T8FXZ), and
    # this worker's cwd is no project at all.
    env[_SCOPE_ENV[scope]] = str(scope_root)
    return subprocess.run([memgrep, *args], input=stdin, capture_output=True, text=True, timeout=120, check=False, cwd=scope_root, env=env)


def private_page(page: str) -> bool:
    """True for a page inside a user-mem/ folder, the owner's private store that no agent writes to."""
    return "user-mem" in Path(page).parts


def recall_rows(memgrep: str, scope: str, scope_root: Path, query: str) -> list[tuple[str, str, str]]:
    """(locator, page path, description) rows of `memgrep recall` in one scope root."""
    ran = _memgrep(memgrep, ["recall", query, str(scope_root), "--top", "8", "--no-notes"], scope, scope_root)
    rows: list[tuple[str, str, str]] = []
    for line in ran.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        locator, description = parts[1].strip(), parts[2].strip().strip(chr(34))
        if locator.startswith("ATOM-"):
            where = _memgrep(memgrep, ["atom-page", locator, str(scope_root)], scope, scope_root)
            page = where.stdout.strip().splitlines()[-1] if where.returncode == 0 and where.stdout.strip() else ""
        else:
            page = str(scope_root / f"{locator}.md")
        # WHY user-mem is skipped although memgrep recall leaves it out today (measured 2026-11-29): it is the
        # owner's private store, and a row there must never become the page an agent-written atom lands on,
        # whatever a later memgrep returns.
        if page and not private_page(page):
            rows.append((locator, page, description))
    return rows


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def atom_body(atom: mda.Atom) -> str:
    # WHY nothing is appended: the body is the validated fact paragraph plus its `reason:` line, and a wikimem
    # records the current state, never how it was reached (PRRD G37.1); an "Origin ... on <day>" line is turn history.
    return atom.body


def queue_supersede(queue: Path, atom: mda.Atom, scope: str, existing: str, now: float) -> None:
    """Append one JSON line to the supersede queue: a candidate that restates an existing atom AND carries a lesson.

    WHY a queue and not a write: replacing an atom is a correction (memgrep `--lesson --supersedes`), and a small
    local model must never decide that on its own. The owner or the memory agents read the queue. The queue sits in
    the worker's own state folder, never in a memory folder, so no recall can surface it.
    """
    row = {"ts": int(now), "scope": scope, "existing": existing, "topic": atom.topic, "description": atom.description, "body": atom.body, "keywords": list(atom.keywords), "lesson": atom.lesson}
    queue.parent.mkdir(parents=True, exist_ok=True)
    with queue.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_atom(memgrep: str, atom: mda.Atom, scope: str, scope_root: Path, trdd: str | None, queue: Path, now: float) -> str:
    """Write one atom; return the outcome word (written, duplicate, supersede-queued, no-page, refused)."""
    placement = mda.place(atom, recall_rows(memgrep, scope, scope_root, atom.description))
    if placement.duplicate_of is not None:
        if atom.lesson:
            queue_supersede(queue, atom, scope, placement.duplicate_of, now)
            return "supersede-queued"
        return "duplicate"
    # A recalled page that is not a file at the scope root (a legacy wikimem/ page) is not appended to.
    page = Path(placement.page) if placement.page and Path(placement.page).is_file() else scope_root / f"{atom.topic}.md"
    if not page.is_file():
        description = mda.page_description(atom)
        if description is None:
            return "no-page"
        made = _memgrep(memgrep, ["new-mem-topic", "--tier", "component", "--name", atom.topic, "--description", description, "--type", "feedback", "--scope", _SCOPE_FLAG[scope]], scope, scope_root)
        if made.returncode != 0 or not page.is_file():
            return "refused"
    args = ["new-mem-atom", "--page", str(page), "--desc", atom.description, "--keywords", ", ".join(atom.keywords)]
    if trdd is not None:
        args += ["--trdd", trdd]
    for _attempt in range(2):
        ran = _memgrep(memgrep, [*args, "--base-sha256", _sha256(page)], scope, scope_root, stdin=atom_body(atom))
        if ran.returncode == 0:
            _memgrep(memgrep, ["validate", str(page)], scope, scope_root)
            _memgrep(memgrep, ["lint", str(page)], scope, scope_root)
            return "written"
        # WHY one retry and only on this text: another writer changed the page between our read and our write
        # (memgrep's compare-and-swap refusal); re-reading the hash and trying once more is the documented answer.
        if _CHANGED_SINCE not in ran.stderr:
            return "refused"
    return "refused"


# --- one job ----------------------------------------------------------------------------------------------


@dataclass
class Context:
    paths: Paths
    preflights: dict[str, Preflight] = field(default_factory=dict)
    names: tuple[str, ...] = ()


def process_job(job: Job, ctx: Context, now: float) -> dict[str, Any]:
    """Distil one turn; return its log entry (counts and ids only)."""
    entry: dict[str, Any] = {"ts": int(now), "session": job.session_id[:8], "subagent": job.agent_id is not None}
    if now - job.ended_at_ms / 1000 > JOB_MAX_AGE_S:
        return entry | {"outcome": "expired"}
    if was_seen(ctx.paths, job.turn_id):
        return entry | {"outcome": "seen"}
    transcript = job.transcript
    if job.agent_id is not None:
        found = mdt.subagent_transcript(job.transcript, job.session_id, job.agent_id)
        if found is None:
            return entry | {"outcome": "transcript-not-found"}
        transcript = found
        if mdt.agent_type(transcript).startswith(JANITOR_AGENT_PREFIX):
            return entry | {"outcome": "janitor-agent"}
    try:
        # endSize 0 is the mod saying it could not stat the file (a workflow subagent's nested path): read to EOF.
        end = job.end_size if job.end_size > 0 else transcript.stat().st_size
        records, from_zero = mdt.read_window(transcript, job.start_size, end)
    except OSError:
        return entry | {"outcome": "transcript-unreadable"}
    selected, head_read = mdt.select_turn(records, end, from_zero=from_zero)
    turn = mdt.render_turn(selected, is_subagent=job.agent_id is not None, head_read=head_read)
    opener = turn.opener_text.lstrip()
    if not selected:
        return entry | {"outcome": "turn-not-found"}
    if opener.startswith("[janitor-") or turn.opener == "system":
        return entry | {"outcome": "heartbeat-or-system"}
    if opener.startswith(REVIEW_PREFIXES):
        return entry | {"outcome": "review-fork"}
    if turn.assistant_chars < MIN_ASSISTANT_CHARS:
        return entry | {"outcome": "trivial"}
    ready = preflight(job.profile, ctx.preflights, now)
    if not ready.ok:
        return entry | {"outcome": "profile-not-ready", "reason": ready.reason}
    filtered = mdt.filter_text(turn.text, ready.budget_chars)
    try:
        # Redact AFTER filtering and BEFORE any prompt exists: the filter never adds text, so nothing it keeps
        # escapes the shield, and the model sees only what was redacted.
        redacted = transcript_redact.redact_texts_all([filtered.text], timeout_s=REDACT_TIMEOUT_S)[0]
    except transcript_redact.RedactionUnavailable:
        return entry | {"outcome": "redaction-unavailable"}
    llm = llm_ext_bin()
    if llm is None:
        return entry | {"outcome": "profile-not-ready", "reason": "llm-ext is not installed"}
    report, why = ask_model(llm, job.profile, redacted)
    if report is None:
        return entry | {"outcome": "model-failed", "reason": why}
    candidates = mda.parse_answer(report)
    if candidates is None:
        return entry | {"outcome": "unparsable-answer"}
    atoms, dropped = mda.validate(candidates, redacted)
    entry |= {"candidates": len(candidates), "dropped": dropped}
    memgrep = user_mem_lib.find_memgrep()
    if memgrep is None:
        return entry | {"outcome": "memgrep-missing"}
    project, project_why = project_root(job.root, now)
    user_root = memory_scopes.resolve_user_dir()
    roots = {"LOCAL": memory_scopes.resolve_local_dir_for(str(job.root)), "PROJECT": project, "USER": user_root if user_root.is_dir() else None}
    ids = sorted(set(_TRDD_RE.findall(redacted)))
    trdd = ids[0] if len(ids) == 1 else None
    queue = ctx.paths.base / SUPERSEDE_QUEUE_NAME
    results: dict[str, int] = {}
    for atom in atoms:
        scope, _why = mda.route(atom, project_ok=project is not None, user_ok=roots["USER"] is not None, names=ctx.names)
        scope_root = roots[scope]
        if scope_root is None:
            outcome = "no-root"
        else:
            scope_root.mkdir(parents=True, exist_ok=True)
            outcome = write_atom(memgrep, atom, scope, scope_root, trdd, queue, now)
        key = f"{scope}:{outcome}"
        results[key] = results.get(key, 0) + 1
    if project is None:
        entry["project"] = project_why
    return entry | {"outcome": "distilled" if atoms else "nothing-to-keep", "atoms": results}


# --- the loop ---------------------------------------------------------------------------------------------


@contextlib.contextmanager
def worker_lock(paths: Paths) -> Iterator[bool]:
    paths.base.mkdir(parents=True, exist_ok=True)
    fd = os.open(paths.lock, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True
    finally:
        os.close(fd)


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def private_names() -> tuple[str, ...]:
    """The user and host names an atom must not carry out of LOCAL."""
    names = {Path.home().name, os.environ.get("USER", ""), socket.gethostname().split(".")[0]}
    return tuple(sorted(n for n in names if n))


def run(paths: Paths) -> int:
    with worker_lock(paths) as held:
        if not held:
            return 0
        stop = threading.Event()

        def beat() -> None:
            # WHY a thread: one model call can take minutes, and the mod kicks a new worker when the alive file is
            # 60 s old; the kicked one would only find the lock taken, but each kick costs a process start.
            while not stop.wait(ALIVE_EVERY_S):
                with contextlib.suppress(OSError):
                    _touch(paths.alive)

        _touch(paths.alive)
        threading.Thread(target=beat, daemon=True).start()
        ctx = Context(paths, names=private_names())
        started = idle_since = time.time()
        try:
            while time.time() - started < MAX_RUN_S:
                now = time.time()
                jobs, dropped = ready_jobs(paths.spool, now)
                for reason, count in dropped.items():
                    record(paths, {"ts": int(now), "outcome": reason, "count": count})
                if not jobs:
                    if now - idle_since > IDLE_EXIT_S:
                        return 0
                    time.sleep(POLL_S)
                    continue
                idle_since = now
                spool_file, job = jobs[0]
                try:
                    entry = process_job(job, ctx, now)
                except Exception as exc:  # noqa: BLE001 -- one bad job must not stop the drain; its type is logged
                    entry = {"ts": int(now), "outcome": "error", "error": type(exc).__name__}
                entry["ms"] = int((time.time() - now) * 1000)
                with contextlib.suppress(OSError):
                    spool_file.unlink()
                if entry.get("outcome") not in ("profile-not-ready", "redaction-unavailable", "error"):
                    mark_seen(paths, job.turn_id, now)
                record(paths, entry)
                _touch(paths.alive)
        finally:
            stop.set()
    return 0


def kick(paths: Paths) -> int:
    """Start a detached `--run` unless a worker holds the lock; return at once."""
    with worker_lock(paths) as free:
        if not free:
            return 0
    paths.base.mkdir(parents=True, exist_ok=True)
    # start_new_session + /dev/null stdio: the worker outlives the claude process that ran the kick (measured
    # 2026-11-29: a setsid child of a $.process.run launcher kept running after claude exited).
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--run"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True, cwd=paths.base)
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Drain the memory mod spool (TRDD-UDQLNMWP).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--kick", action="store_true", help="start a detached worker unless one runs")
    mode.add_argument("--run", action="store_true", help="drain the spool in this process")
    args = parser.parse_args(argv)
    paths = paths_for(Path.home())
    return kick(paths) if args.kick else run(paths)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
