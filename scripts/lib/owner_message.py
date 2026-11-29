"""The owner's newest message in a session transcript, and the helpers that quote it.

WHY (TRDD-5AFVXQKS step B): the keep-going nudge quotes the owner's last message so an
unattended session stays on the real goal (issue 338, TRDD-6IFL3OXG). That reader lived in
`external_clear` and its formatting helpers in `session_continuity`; both modules belong to the
removed compaction/clear machinery. This module keeps only what the nudge needs, with the same
decisions, so the clear modules can be deleted without touching the nudge's behaviour.

The lineage record (`session_continuity.owner_record`) is NOT carried over: it was written only
by the post-clear SessionStart path, which no longer runs, so the transcript is the one source.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import jsonl_walk  # noqa: E402  -- sibling lib
import state  # noqa: E402  -- sibling lib
import transcript_roles  # noqa: E402  -- sibling lib

# The widening tail search: start at the 512 KiB primary window, then 1 MiB, doubling to
# 16 MiB or the file start. A busy heartbeat-driven session can push the owner's last message
# far back; re-reading from EOF on each step is cheaper than tracking deltas (TRDD-0UQSAFCW).
_PRIMARY_TAIL_BYTES = 524_288
_SEARCH_START_BYTES = 1_048_576
_SEARCH_MAX_BYTES = 16 * 1024 * 1024


def _record_text(content: Any) -> str:
    """Join a `message.content`'s `text` blocks, or return a plain string as-is; "" otherwise.

    An attachment prompt is a LIST of blocks when the owner pastes an image with text, so both
    shapes are handled here instead of `str(...)`, which would quote a Python repr (af09571b).
    """
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            block.get("text", "") for block in content if isinstance(block, dict) and block.get("type") == "text"
        )
    return ""


def _owner_text(rec: dict[str, Any]) -> str | None:
    """The owner's own words in one parsed transcript record (whitespace-collapsed), or None.

    Kept: a `user` record that `transcript_roles.classify_record` calls "human", and a mid-turn
    `queued_command` attachment whose `commandMode` is "prompt" and `origin.kind` is "human".
    Dropped: subagent (sidechain) turns, heartbeats, task notifications, peer messages, system
    reminders, and a bare control word ("resume", "continue"), which carries no goal
    (TRDD-DZ1KOGAC, TRDD-6IFL3OXG). Same decision `external_clear._classify_line` made.
    """
    if rec.get("isSidechain"):
        return None
    msg = rec.get("message") or {}
    entry_type = rec.get("type") or msg.get("role") or ""
    if entry_type == "user":
        if transcript_roles.classify_record(rec) != "human":
            return None
        text = _record_text(msg.get("content"))
    elif entry_type == "attachment":
        attachment = rec.get("attachment")
        if not isinstance(attachment, dict) or attachment.get("type") != "queued_command":
            return None
        origin = attachment.get("origin")
        origin_kind = origin.get("kind") if isinstance(origin, dict) else None
        if attachment.get("commandMode") != "prompt" or origin_kind != "human":
            return None
        text = _record_text(attachment.get("prompt"))
    else:
        return None
    if transcript_roles.is_control_input(text):
        return None
    text = " ".join(text.split())
    return text or None


def owner_text(rec: dict[str, Any]) -> str | None:
    """The public name of `_owner_text`, for the memory distiller (TRDD-UDQLNMWP).

    WHY a public name and not a copy: the distiller must decide "is this the owner speaking"
    exactly as the keep-going nudge does, and a second copy of the rule would drift.
    """
    return _owner_text(rec)


def _widening_radii(size: int) -> Iterator[int]:
    """Tail radii to try: the primary window, then 1 MiB doubling up to 16 MiB or `size`."""
    radius = _PRIMARY_TAIL_BYTES
    while True:
        yield radius
        if radius >= size or radius >= _SEARCH_MAX_BYTES:
            return
        radius = _SEARCH_START_BYTES if radius < _SEARCH_START_BYTES else radius * 2


def newest_owner_message(path: Path) -> tuple[str, str] | None:
    """`(timestamp, text)` of the owner's newest message in the transcript `path`, or None.

    `timestamp` is the record's own ISO string ("" when it has none); `text` is
    whitespace-collapsed and unclipped. None when no owner message lies within the last 16 MiB
    or the file is unreadable. Never raises on a bad line: `jsonl_walk.read_jsonl_tail` skips
    non-UTF-8 bytes, non-object lines and a half-written last line.
    """
    try:
        size = path.stat().st_size
    except OSError:
        return None
    for radius in _widening_radii(size):
        try:
            entries = jsonl_walk.read_jsonl_tail(path, radius, malformed_lines=[])
        except OSError:
            return None
        newest: tuple[str, str] | None = None
        for rec in entries:
            text = _owner_text(rec)
            if text is not None:
                newest = (str(rec.get("timestamp") or ""), text)
        if newest is not None:
            return newest
    return None


def ts_epoch(ts: str) -> float | None:
    """`ts` (ISO 8601, as a transcript stores it) as epoch seconds; None when empty or unparsable."""
    try:
        then = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
        if then.tzinfo is None:
            then = then.replace(tzinfo=timezone.utc)
        return then.timestamp()
    except (ValueError, AttributeError, OverflowError):
        return None


def age_words(ts: str, *, now: float | None = None) -> str:
    """`ts` as "12 minutes ago"; "time unknown" when empty or unparsable."""
    then = ts_epoch(ts)
    if then is None:
        return "time unknown"
    seconds = int((time.time() if now is None else now) - then)
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= size:
            n = seconds // size
            return f"{n} {unit}{'' if n == 1 else 's'} ago"
    return "less than a minute ago"


def quote(text: str, limit: int) -> str:
    """`text` clipped to `limit` chars (ellipsis-marked) and sanitized for a drift line.

    The quoted text is untrusted transcript data: `state.sanitize_for_drift_line` defangs a
    `[janitor-...]` marker so a quote can never form a bare heartbeat token. Slicing a `str`
    never splits a multi-byte character.
    """
    text = text.strip()
    if len(text) > limit:
        text = text[:limit] + "…"
    return state.sanitize_for_drift_line(text).strip()
