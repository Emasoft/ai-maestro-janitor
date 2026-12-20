"""Read side of the idle-nudge mod ledger (TRDD-GOLIQHY3).

hooks/nudge/register.ts types a "continue with the board" prompt AS THE USER
($.prompt.submit with asUser) when an interactive session sits idle. Right before each submit it
appends one JSON line to <project root>/.janitor/state/nudge-submitted.jsonl:

    {"sha256": "<lowercase hex of the UTF-8 prompt text>", "epoch": <int seconds>, "session_id": "<id>"}

and drops lines older than 300 s (logic.ts LEDGER_KEEP_S). Two Python readers use it:

- scripts/hooks/on-prompt-submit.py: a prompt whose sha256 is in the ledger is the mod typing, not
  the owner. WHY: stamping it as presence would re-arm the 600 s owner mute of the heartbeat
  keep-going nudge after every mod nudge, and would let the nudge text mint user-intent tokens.
- scripts/dispatch.py _phase_keep_going_nudge: a mod nudge less than 120 s old makes the heartbeat
  nudge a duplicate "continue" cue, so the heartbeat defers to the mod.

READ-ONLY here, on purpose: the mod is the only writer and rewrites the whole file on each nudge;
a Python writer would race that read-modify-write. Every reader fails toward "no entry" on any
read or parse error, so a broken ledger can never silence the heartbeat nudge or hide the owner.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

LEDGER_NAME = "nudge-submitted.jsonl"
# The age up to which a ledger entry still marks a prompt as the mod nudge: the mod keeps lines
# 300 s (logic.ts LEDGER_KEEP_S), and the submit lands within a second or two of the write.
MATCH_WINDOW_S = 300
# An entry stamped this far in the future is read as clock skew; further than that it is ignored,
# so a bad epoch cannot hold the heartbeat deferral open for ever.
FUTURE_SKEW_S = 60
# The mod keeps a few lines; a file this large was not written by it, so it is not read at all.
MAX_LEDGER_BYTES = 64 * 1024
# Leading lines of a prompt also hashed one by one, in case another hook prepends text to the
# prompt (the issue #113 shape that on-prompt-submit.py _is_cron_marker already allows for).
_SCAN_LINES = 5
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def ledger_path(state_dir: Path) -> Path:
    """The ledger file inside a project state dir (<project root>/.janitor/state)."""
    return state_dir / LEDGER_NAME


def read_entries(state_dir: Path) -> list[tuple[str, int]]:
    """(sha256, epoch) of every well-formed ledger line; [] when the file is absent, too large or unreadable."""
    path = ledger_path(state_dir)
    try:
        if path.stat().st_size > MAX_LEDGER_BYTES:
            return []
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    entries: list[tuple[str, int]] = []
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue  # a torn line from an interrupted write
        if not isinstance(row, dict):
            continue
        digest, epoch = row.get("sha256"), row.get("epoch")
        if isinstance(digest, str) and _SHA256_RE.match(digest) and isinstance(epoch, int) and not isinstance(epoch, bool):
            entries.append((digest, epoch))
    return entries


def _fresh(epoch: int, now: int, window_s: int) -> bool:
    """True when an entry stamped `epoch` is younger than `window_s` at `now`, allowing FUTURE_SKEW_S of clock skew."""
    return -FUTURE_SKEW_S <= now - epoch < window_s


def submitted_within(state_dir: Path, now: int, window_s: int) -> bool:
    """True when the mod submitted a nudge less than `window_s` seconds before `now`."""
    return any(_fresh(epoch, now, window_s) for _digest, epoch in read_entries(state_dir))


def prompt_digests(prompt: str) -> set[str]:
    """sha256 hex of the prompt as given, stripped, and of each of its first few non-empty lines."""
    texts = {prompt, prompt.strip()}
    texts.update(line.strip() for line in prompt.splitlines()[:_SCAN_LINES] if line.strip())
    return {hashlib.sha256(t.encode("utf-8")).hexdigest() for t in texts}


def is_nudge_prompt(prompt: str, state_dir: Path, now: int) -> bool:
    """True when `prompt` is a nudge the mod submitted in the last MATCH_WINDOW_S seconds."""
    fresh = {digest for digest, epoch in read_entries(state_dir) if _fresh(epoch, now, MATCH_WINDOW_S)}
    return bool(fresh) and not fresh.isdisjoint(prompt_digests(prompt))
