"""Read one finished turn out of a Claude Code transcript and render it for the memory distiller (TRDD-UDQLNMWP).

WHY THIS EXISTS: the memory mod (hooks/memory-distill) records, for each kept turn, only WHERE the
turn sits in its transcript: the file and its byte size at turn.start and at turn.complete. Neither
event carries the tool calls or the intermediate text (measured on Claude Code 2.1.332), so the
background worker reads the turn here, renders it, and filters it before redaction and the LOCAL model.

WHAT IS RENDERED, and why so little: memories resurface in later prompts, so text from anyone but the
owner and the agents themselves must never reach them, or a tool output, a fetched page, a peer message
or a ticket becomes a persistent injection channel. Rendered: the owner's own prompt (or, for a subagent,
its spawn prompt, which an agent wrote), the assistant's text blocks, each tool call as its name plus the
`description` the assistant gave it, and one fixed line per failed tool result. Never rendered: tool
output, thinking, attachments other than a queued owner prompt, notifications and peer messages (only
their kind is named).

TRANSCRIPT LAYOUT (measured 2026-11-29 on this machine, build 2.1.332): the main transcript is
`~/.claude/projects/<slug>/<sessionId>.jsonl`; a subagent's is `<slug>/<sessionId>/subagents/agent-<agentId>.jsonl`
with an `agent-<agentId>.meta.json` beside it, one level deeper under `subagents/workflows/wf_<runid>/` for a
workflow subagent. A turn opens at the first `user` record that carries a new `promptId`; its tool_result
records carry the same `promptId`; assistant records carry none.

Stdlib only, like every module a hook-spawned process imports.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import jsonl_walk  # noqa: E402  -- sibling lib
import owner_message  # noqa: E402  -- sibling lib
import transcript_roles  # noqa: E402  -- sibling lib

# An agent or session id names a path segment: anything else (a slash, a dot run) could walk out of the
# subagents folder, so it is refused rather than joined.
_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# How far before the turn.start size the reader looks for the turn's opening record (the prompt record can
# be written just before that size was read), and how far past the turn.complete size it reads for records
# of the same turn written after it. The look-back also covers a turn whose start size was lost (a reload).
LOOKBACK_BYTES = 4 * 1024 * 1024
SLACK_BYTES = 1024 * 1024
# The most one turn may make the worker read: one main transcript measured 440 MB, with request blobs of
# several MB each, so an unbounded range could hold gigabytes.
MAX_READ_BYTES = 64 * 1024 * 1024
# One line of a rendered turn: a longer one is cut and says so. The marker is the qs.mjs CHUNK_OVERLAP spirit
# turned into a hard cap: a single huge line must not eat the whole model budget.
MAX_LINE_CHARS = 2000
# A spawn prompt or owner prompt longer than this is cut: the opener orients the model, the work is below it.
MAX_OPENER_CHARS = 4000
# A tool call description longer than this is not a description.
MAX_DESCRIPTION_CHARS = 200

# Defang a heartbeat-shaped token so a rendered turn, and any memory written from it, can never form a bare
# `[janitor-...]` line that the heartbeat protocol would act on (same defang as state.sanitize_for_drift_line).
_MARKER_RE = re.compile(r"\[janitor-", re.IGNORECASE)


def defang(text: str) -> str:
    """`text` with every `[janitor-` turned into `⟦janitor-`."""
    return _MARKER_RE.sub("⟦janitor-", text)


def subagent_transcript(main_transcript: Path, session_id: str, agent_id: str) -> Path | None:
    """The transcript of subagent `agent_id` of session `session_id`, or None when it cannot be found.

    The mod gets the MAIN transcript path even inside a subagent's event (measured), so the subagent file is
    derived from it: the direct `subagents/agent-<id>.jsonl` first, then a search one level down for a
    workflow subagent, whose run id the mod never learns (same two shapes as pending_agents.resolve_transcript).
    """
    if not _ID_RE.fullmatch(session_id) or not _ID_RE.fullmatch(agent_id):
        return None
    root = main_transcript.parent / session_id / "subagents"
    direct = root / f"agent-{agent_id}.jsonl"
    if direct.is_file():
        return direct
    try:
        matches = sorted(root.glob(f"workflows/*/agent-{agent_id}.jsonl"))
    except OSError:
        return None
    return matches[0] if matches else None


def agent_type(transcript: Path) -> str:
    """The `agentType` the meta file beside a subagent transcript names, or "" when there is none."""
    meta = transcript.with_name(transcript.stem + ".meta.json")
    try:
        data = json.loads(meta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    value = data.get("agentType") if isinstance(data, dict) else None
    return value if isinstance(value, str) else ""


@dataclass(frozen=True)
class Record:
    """One parsed transcript line and the byte offset its line starts at."""

    offset: int
    entry: dict[str, Any]


def read_window(path: Path, start: int, end: int) -> tuple[list[Record], bool]:
    """The records whose lines lie whole in the window around the byte range [start, end), and whether the
    window began at byte 0.

    The window is [start - LOOKBACK_BYTES, end + SLACK_BYTES), clipped to the file and to MAX_READ_BYTES
    (the head is given up first). A line cut by the window start, and a last line with no newline (cut by
    the window end, or still being written by Claude Code), are dropped: only complete lines are read.
    `start` below 0 means unknown and is taken as `end`. Raises OSError when the file cannot be read.
    """
    if start < 0 or start > end:
        start = end
    with path.open("rb") as fh:
        size = fh.seek(0, 2)
        hi = min(size, end + SLACK_BYTES)
        lo = max(0, min(start, hi) - LOOKBACK_BYTES, hi - MAX_READ_BYTES)
        # One byte of look-behind tells a clean line boundary from a cut record.
        fh.seek(max(0, lo - 1))
        data = fh.read(hi - max(0, lo - 1))
    pos = 0
    if lo > 0:
        if data[:1] == b"\n":
            data = data[1:]
            pos = lo
        else:
            nl = data.find(b"\n")
            if nl == -1:
                return [], False
            data = data[nl + 1 :]
            pos = lo + nl
    records: list[Record] = []
    malformed: list[int] = []
    # The piece after the last newline is a half-written or cut line: split() leaves it last, and it is dropped.
    for line in data.split(b"\n")[:-1]:
        entry = jsonl_walk.parse_jsonl_line(line, 0, malformed)
        if entry is not None:
            records.append(Record(pos, entry))
        pos += len(line) + 1
    return records, lo == 0


def _prompt_id(entry: dict[str, Any]) -> str | None:
    value = entry.get("promptId") if entry.get("type") == "user" else None
    return value if isinstance(value, str) and value else None


def _is_prompt_record(entry: dict[str, Any]) -> bool:
    """True for a user record that can open a turn: plain text, or a list holding a text block (a fork
    opens with a tool_result and a text block, measured). A tool_result-only record is mid-turn."""
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return True
    return isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "text" for b in content)


def select_turn(records: list[Record], end: int, *, from_zero: bool) -> tuple[list[Record], bool]:
    """The records of the last turn that opens before byte `end`, and whether its opening record was read.

    A turn opens where a user record carries a promptId different from the previous user record's. When the
    first such record of the window is not a prompt record and the window did not start at byte 0, the read
    began inside the turn, so its opening record is reported as missing.
    """
    openings: list[int] = []
    previous: str | None = None
    for index, record in enumerate(records):
        pid = _prompt_id(record.entry)
        if pid is None:
            continue
        if pid != previous:
            openings.append(index)
        previous = pid
    before = [i for i in openings if records[i].offset < end]
    if not before:
        return [], False
    first = before[-1]
    following = next((i for i in openings if i > first), len(records))
    head_read = from_zero or first != openings[0] or _is_prompt_record(records[first].entry)
    return records[first:following], head_read


@dataclass(frozen=True)
class Turn:
    """A rendered turn. `opener` is owner, agent-task, or the transcript_roles role that opened it."""

    text: str
    opener: str
    opener_text: str
    head_read: bool
    assistant_chars: int
    tool_calls: int


def _blocks(entry: dict[str, Any]) -> list[dict[str, Any]]:
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _block_text(entry: dict[str, Any]) -> str:
    return "\n".join(str(b.get("text", "")) for b in _blocks(entry) if b.get("type") == "text").strip()


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f" [… {len(text) - limit} chars dropped]"


def _opener(entry: dict[str, Any], *, is_subagent: bool) -> tuple[str, str, str]:
    """(kind, raw text, rendered line) for the record that opened the turn."""
    raw = _block_text(entry)
    if is_subagent:
        # A subagent's opening record is its spawn prompt, written by the agent that launched it.
        return "agent-task", raw, "TASK: " + _clip(raw, MAX_OPENER_CHARS)
    owner = owner_message.owner_text(entry)
    if owner is not None:
        return "owner", raw, "OWNER: " + _clip(owner, MAX_OPENER_CHARS)
    role = transcript_roles.classify_record(entry)
    # A bare control word ("continue") is the owner speaking but carries no content worth a line.
    kind = "owner" if role == "human" else role
    return kind, raw, f"[turn opened by a {kind} message; its text is not shown]"


def render_turn(records: list[Record], *, is_subagent: bool, head_read: bool) -> Turn:
    """Render the records of one turn (as select_turn returns them) for the distiller."""
    if not records:
        return Turn("", "none", "", head_read, 0, 0)
    kind, raw_opener, first_line = _opener(records[0].entry, is_subagent=is_subagent)
    lines = [first_line] if head_read else ["[the start of this turn was not read]"]
    tool_names: dict[str, str] = {}
    assistant_chars = 0
    tool_calls = 0
    for record in records[1:] if head_read else records:
        entry = record.entry
        kind_of = entry.get("type")
        if kind_of == "assistant":
            for block in _blocks(entry):
                if block.get("type") == "text":
                    text = str(block.get("text", "")).strip()
                    if text:
                        assistant_chars += len(text)
                        lines.append("ASSISTANT: " + text)
                elif block.get("type") == "tool_use":
                    tool_calls += 1
                    name = str(block.get("name", "?"))
                    tool_names[str(block.get("id", ""))] = name
                    tool_input = block.get("input")
                    description = tool_input.get("description") if isinstance(tool_input, dict) else None
                    if isinstance(description, str) and description.strip():
                        lines.append(f"TOOL CALL: {name}: {_clip(description.strip(), MAX_DESCRIPTION_CHARS)}")
                    else:
                        lines.append(f"TOOL CALL: {name}")
        elif kind_of == "user":
            for block in _blocks(entry):
                if block.get("type") == "tool_result" and block.get("is_error") is True:
                    lines.append(f"TOOL FAILED: {tool_names.get(str(block.get('tool_use_id', '')), '?')}")
        elif kind_of == "attachment" and not is_subagent:
            owner = owner_message.owner_text(entry)
            if owner is not None:
                lines.append("OWNER (queued): " + _clip(owner, MAX_OPENER_CHARS))
    text = defang("\n".join(lines))
    return Turn(text, kind, raw_opener, head_read, assistant_chars, tool_calls)


# --- the quicksilver techniques (checked against ~/.claude/skills/quicksilver/scripts/qs.mjs, 2026-11-29) ---
# qs.mjs:923 `template`: lines that differ only in numbers or ids are one pattern. Same replacements, same order.
_HEX_0X = re.compile(r"0x[0-9a-f]+", re.IGNORECASE)
_HEX_RUN = re.compile(r"[0-9a-f]{8,}", re.IGNORECASE)
_DIGITS = re.compile(r"\d+")
_SPACES = re.compile(r"\s+")
# qs.mjs:690 `readText` skips a file with a NUL byte as binary; a line with a control character (other than a
# tab) is the per-line version of that test.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def template(line: str) -> str:
    """The pattern of `line`: hex ids, long hex runs and digit runs become `#`, whitespace runs one space."""
    return _SPACES.sub(" ", _DIGITS.sub("#", _HEX_RUN.sub("#", _HEX_0X.sub("#", line)))).strip()


@dataclass(frozen=True)
class Filtered:
    """The filtered text and what the filter removed, counted."""

    text: str
    binary_lines: int
    collapsed_lines: int
    dropped_for_budget: int


def filter_text(text: str, budget_chars: int) -> Filtered:
    """Drop empty and binary-looking lines, cut over-long lines, fold lines that share a pattern into the
    first one (marked `[×N similar lines]`, as qs renders `×N … also lines`), then fit `budget_chars`.

    The fit keeps the head (a quarter of the budget: the opener orients the model) and the tail (the rest:
    a turn's conclusions come last) and names the number of lines dropped between them. Every cut says so in
    the text: the model is never shown a shortened turn as if it were whole.
    """
    if budget_chars < 200:
        raise ValueError(f"budget_chars must be at least 200, got {budget_chars}")
    kept: list[str] = []
    first_at: dict[str, int] = {}
    seen: dict[str, int] = {}
    binary = 0
    for line in text.splitlines():
        if not line.strip():
            continue
        if _CONTROL.search(line):
            binary += 1
            continue
        line = _clip(line, MAX_LINE_CHARS)
        key = template(line)
        if key in first_at:
            seen[key] += 1
            continue
        first_at[key] = len(kept)
        seen[key] = 1
        kept.append(line)
    collapsed = 0
    for key, index in first_at.items():
        if seen[key] > 1:
            collapsed += seen[key] - 1
            kept[index] += f" [×{seen[key]} similar lines]"
    fitted, dropped = _fit(kept, budget_chars)
    return Filtered("\n".join(fitted), binary, collapsed, dropped)


def _fit(lines: list[str], budget: int) -> tuple[list[str], int]:
    if sum(len(line) + 1 for line in lines) <= budget:
        return lines, 0
    marker_room = 80
    head: list[str] = []
    used = 0
    for line in lines:
        if used + len(line) + 1 > budget // 4:
            break
        head.append(line)
        used += len(line) + 1
    tail: list[str] = []
    for line in reversed(lines[len(head) :]):
        if used + len(line) + 1 > budget - marker_room:
            break
        tail.append(line)
        used += len(line) + 1
    tail.reverse()
    dropped = len(lines) - len(head) - len(tail)
    return [*head, f"[… {dropped} lines dropped to fit the model budget]", *tail], dropped
