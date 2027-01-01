"""Which subagents and workflows of a session were cut off when its Claude Code process ended (TRDD-2880UP74, part B).

Owner, 2026-12-26: after a crash the background subagents hang idle, even when the session is resumed. They run inside
the process of their session, so its end stops all of them, and nothing tells the main agent which ones to continue.
Claude Code itself records how each one ended, so nothing is guessed from times:

- a workflow run gets `workflows/<run id>.json` when it ends, whether completed, failed or killed: no file, cut off;
- a plain agent gets `finished` or `stoppedByUser` in its `.meta.json`.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import time
from collections.abc import Iterator
from pathlib import Path

import heartbeat_front  # sibling in scripts/lib/
import state  # sibling in scripts/lib/

# Older work is more likely dropped, or done some other way, than waiting.
MAX_AGE_S = 48 * 3600
MAX_LISTED = 12
# A second restart may come before the first notice was acted on; after that the main agent has decided.
MAX_TELLS = 2
_TOLD = "cut-off-told.json"
_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")
_TAIL_BYTES = 1_000_000

INTRO = (
    "Claude Code restarted while the work below was running, and nothing has continued it. Continue each item now, unless "
    "the user stopped it, or it has since been done another way: check that first. Each one keeps what it had done."
)


def notice_path(session_id: str) -> Path:
    """Where the notice waits for the next heartbeat of this session."""
    return state.state_dir() / "heartbeat" / session_id / heartbeat_front.NOTICE


def prepare(session_dir: Path, now: float | None = None) -> int:
    """Leave a notice for the next heartbeat of the session whose folder this is; returns how many items it names.

    Call it only when a new process has just resumed the session: then nothing of the old one can still be running."""
    if not _ID.fullmatch(session_dir.name):
        return 0
    now = time.time() if now is None else now
    told_path = state.state_dir() / _TOLD
    told = _read(told_path)
    items = [
        (key, stamp, line)
        for key, stamp, line in sorted([*_runs(session_dir, now), *_agents(session_dir, now)], key=lambda i: -i[1])
        if _tells(told, key, stamp) < MAX_TELLS
    ]
    if not items:
        return 0
    lines = [INTRO, *(line for _, _, line in items[:MAX_LISTED])]
    if len(items) > MAX_LISTED:
        lines.append(f"- and {len(items) - MAX_LISTED} older ones, not listed: see {session_dir / 'subagents'}")
    path = notice_path(session_dir.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    state.atomic_write(path, "\n".join(lines) + "\n")
    fresh = {k: v for k, v in told.items() if isinstance(v, list) and len(v) == 2 and now - float(v[0]) < MAX_AGE_S}
    fresh.update({key: [stamp, _tells(told, key, stamp) + 1] for key, stamp, _ in items[:MAX_LISTED]})
    state.atomic_write(told_path, json.dumps(fresh))
    return len(items)


def _tells(told: dict, key: str, stamp: float) -> int:
    """How often this item was named. One that has worked since then was continued, and counts as new."""
    entry = told.get(key)
    if not (isinstance(entry, list) and len(entry) == 2 and entry[0] == stamp):
        return 0
    return int(entry[1])


def _runs(session_dir: Path, now: float) -> Iterator[tuple[str, float, str]]:
    for folder in (session_dir / "subagents" / "workflows").glob("wf_*"):
        run = folder.name
        if not _ID.fullmatch(run) or (session_dir / "workflows" / f"{run}.json").exists():
            continue
        stamp = max((_mtime(f) for f in folder.glob("*.jsonl")), default=0.0)
        if now - stamp > MAX_AGE_S:
            continue
        script = next(iter(sorted((session_dir / "workflows" / "scripts").glob(f"*{run}.js"))), None)
        if script is None:
            yield run, stamp, f"- workflow {run}: its script file is gone, so start that work again; its agents' records are in {folder}"
        else:
            name = state.sanitize_for_drift_line(script.name[: -len(f"-{run}.js")])
            yield run, stamp, f'- workflow {name}: call Workflow with scriptPath "{script}" and resumeFromRunId "{run}"; finished agents are not run again'


def _agents(session_dir: Path, now: float) -> Iterator[tuple[str, float, str]]:
    for meta_path in (session_dir / "subagents").glob("agent-*.meta.json"):
        agent = meta_path.name[len("agent-") : -len(".meta.json")]
        transcript = meta_path.with_name(f"agent-{agent}.jsonl")
        stamp = _mtime(transcript)
        if not _ID.fullmatch(agent) or now - stamp > MAX_AGE_S:
            continue
        meta = _read(meta_path)
        # An agent started by another agent is continued by that one, not by the main agent.
        if not meta or meta.get("finished") or meta.get("stoppedByUser") or int(meta.get("spawnDepth") or 1) > 1:
            continue
        if _ended(transcript):
            continue
        what = " ".join(state.sanitize_for_drift_line(str(meta.get("description") or meta.get("agentType") or "no description")).split())[:100]
        yield agent, stamp, f"- agent {agent} ({what}): SendMessage to {agent}: a restart interrupted you; check what is done and go on from there"


def _ended(transcript: Path) -> bool:
    """True when the last record is a final answer, or a person's interruption: both can lack the mark in the meta file."""
    with contextlib.suppress(OSError), open(transcript, "rb") as f:
        f.seek(max(0, os.fstat(f.fileno()).st_size - _TAIL_BYTES))
        for raw in reversed(f.read().splitlines()):
            try:
                record = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(record, dict) or record.get("type") not in ("user", "assistant"):
                continue
            message = record.get("message") or {}
            content = message.get("content")
            last = content[-1] if isinstance(content, list) and content else {"type": "text", "text": str(content)}
            if not isinstance(last, dict) or last.get("type") != "text":
                return False
            if record["type"] == "assistant":
                return message.get("stop_reason") == "end_turn"
            return str(last.get("text", "")).startswith("[Request interrupted by user")
    return False


def _read(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0
