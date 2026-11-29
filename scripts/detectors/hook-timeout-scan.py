#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""hook-timeout-scan — record hooks the harness killed, or that came close (TRDD-QX59MA4H).

The harness kills a hook that exceeds its timeout and leaves ONLY a transcript record; nothing
else notices, so the hook's work is silently lost on every run. This reads the CURRENT project's
session transcripts (`~/.claude/projects/<slug>/*.jsonl`) and records:

  HOOK-001  `attachment.type == hook_cancelled` with `attachment.timedOut == true`; one per
            (session, hookName, hook command); a hook the janitor does not ship is written
            human-only (janitor#382). The text "timed out after" is NOT the signal — it occurs in
            unrelated prose and tool output (measured, TRDD-DSN035UN card C00/U4).
  HOOK-002  a `hook_success` / `hook_cancelled` record whose `durationMs` is >= 80% of the hook
            budget; one per (hook command, hour). JANITOR hooks only: the budget is the record's
            `timeoutMs` (hook_cancelled carries it, hook_success does not), else the timeout
            configured for that exact command in this plugin's hooks/hooks.json. The record holds
            the literal `${CLAUDE_PLUGIN_ROOT}` text, so the match is on the script path relative
            to the plugin root. No known budget means skipped, never guessed.

Bounded: only transcripts touched in the last 24 h, and only the last 4 MiB of each (transcripts
reach gigabytes). Non-UTF-8 bytes and a torn last line are skipped line by line, never fatal.
Findings name the hook and the session id, never a path (the home path carries the user name).

NOT DONE HERE (still owed, TRDD-U32EVMI9): replaying a cancelled guard's own check over the
recorded input to tell a harmless cancellation from a real miss.
Subagent transcripts in subfolders and sessions run from a worktree (different slug) are not
scanned.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import dedupe  # noqa: E402
import findings_ledger  # noqa: E402
import state  # noqa: E402

_NAME = "hook-timeout-scan"
_THRESHOLD = 0.8
_MAX_AGE_S = 86400
_TAIL_BYTES = 4 * 1024 * 1024
_MAX_PRINTED = 5
_ROOT_VAR = "${CLAUDE_PLUGIN_ROOT}/"


def _script_rel(command: str, plugin_root: Path | None = None) -> str | None:
    """Script path of a hook command, relative to the plugin root, or None if not janitor-shaped.

    Two spellings of the last token resolve to the same relative path: the literal
    `${CLAUDE_PLUGIN_ROOT}/...` text, and (when `plugin_root` is given) the same path already
    expanded to this plugin's absolute root (janitor#382 review: a harness that expands the variable
    would otherwise make every janitor hook look foreign).
    """
    parts = command.split()
    if not parts:
        return None
    last = parts[-1]
    if last.startswith(_ROOT_VAR):
        return last[len(_ROOT_VAR):]
    if plugin_root is not None:
        for root in {str(plugin_root), str(plugin_root.resolve())}:
            prefix = root.rstrip("/") + "/"
            if last.startswith(prefix) and len(last) > len(prefix):
                return last[len(prefix):]
    return None


def _configured_timeouts(plugin_root: Path) -> dict[str, float]:
    """script-relative-path -> timeout seconds, from this plugin's own hooks.json."""
    data = json.loads((plugin_root / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    out: dict[str, float] = {}
    for groups in data.get("hooks", {}).values():
        for group in groups:
            for hook in group.get("hooks", []):
                rel = _script_rel(str(hook.get("command", "")))
                if rel is not None and "timeout" in hook:
                    out[rel] = float(hook["timeout"])
    return out


def _shipped_scripts(plugin_root: Path) -> set[str]:
    """Every script (relative to the plugin root) this plugin ships as a hook, timeout or not."""
    data = json.loads((plugin_root / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    out: set[str] = set()
    for groups in data.get("hooks", {}).values():
        for group in groups:
            for hook in group.get("hooks", []):
                rel = _script_rel(str(hook.get("command", "")))
                if rel is not None:
                    out.add(rel)
    return out


def _tail_lines(path: Path) -> list[bytes]:
    size = path.stat().st_size
    with path.open("rb") as fh:
        if size > _TAIL_BYTES:
            fh.seek(size - _TAIL_BYTES)
            fh.readline()  # drop the partial line the seek landed in
        return fh.read().split(b"\n")


def _records(path: Path):
    for raw in _tail_lines(path):
        if b'"hook_' not in raw:
            continue
        try:
            rec = json.loads(raw.decode("utf-8", errors="replace"))
        except ValueError:  # torn last line or garbage: skip, never crash
            continue
        # WHY: a line can be valid JSON yet not an object (a string or list that merely
        # mentions hook_); rec.get below would raise AttributeError and kill the detector.
        if not isinstance(rec, dict):
            continue
        att = rec.get("attachment")
        if rec.get("type") == "attachment" and isinstance(att, dict):
            yield rec, att


def _hour_bucket(rec: dict, now: int) -> int:
    ts = rec.get("timestamp")
    if isinstance(ts, str):
        try:
            from datetime import datetime

            return int(datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()) // 3600
        except ValueError:
            pass
    return now // 3600


def main() -> int:
    state.init_state()
    home = os.environ.get("HOME", "").strip() or os.path.expanduser("~")
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(state.project_root()))
    tdir = Path(home) / ".claude" / "projects" / slug
    if not tdir.is_dir():
        return 0
    plugin_root = Path(os.environ.get("CLAUDE_PLUGIN_ROOT") or Path(__file__).resolve().parent.parent.parent)
    now = int(time.time())
    seen = state.state_dir() / "hook-timeout-scan-seen.txt"
    # WHY two lists: the print cap below keeps the first N lines. In file order five MEDIUM
    # HOOK-002 lines from earlier transcripts pushed a HIGH HOOK-001 out of the printed set,
    # and it is already marked seen, so it was never shown again. HIGH prints first.
    high: list[str] = []
    lines: list[str] = []

    try:
        configured = _configured_timeouts(plugin_root)
        shipped: set[str] | None = _shipped_scripts(plugin_root)
    except (OSError, ValueError) as exc:
        state.log_line(_NAME, f"hooks.json unreadable, HOOK-002 skipped: {exc}")
        configured = {}
        shipped = None  # unknown: a HOOK-001 keeps the default routing, never guessed human-only

    for path in sorted(tdir.glob("*.jsonl")):
        try:
            if now - path.stat().st_mtime > _MAX_AGE_S:
                continue
            records = list(_records(path))
        except OSError as exc:
            state.log_line(_NAME, f"transcript unreadable, skipped: {exc}")
            continue
        for rec, att in records:
            sid = str(rec.get("sessionId") or path.stem)
            hook = str(att.get("hookName") or "?")
            command = str(att.get("command") or "")
            dur = att.get("durationMs")
            tmo = att.get("timeoutMs")

            if att.get("type") == "hook_cancelled" and att.get("timedOut") is True:
                # WHY (janitor#382): the key carries the hook command. Keyed on hookName alone, a
                # third-party Stop hook killed first in a session hid every later kill of the
                # janitor's own Stop hook on-stop-token-meter (BI14VF95, 2026-11-19 and 2026-11-20).
                # The same hook killed twice in one session is still one record. An old seen-file
                # line (the old key: code, session and hook name, no command part) never equals a new key.
                rel_cmd = _script_rel(command, plugin_root)
                cmd_id = " ".join((rel_cmd if rel_cmd is not None else command).split())[:200]
                # WHY (janitor#382): the janitor cannot repair a hook it does not ship, so a repair
                # agent for it only burns tokens: it goes to the human. A hook counts as janitor-shipped
                # when its command resolves into this plugin's own hooks/hooks.json; with hooks.json
                # unreadable it is unknown and keeps the default routing.
                foreign = shipped is not None and (rel_cmd is None or rel_cmd not in shipped)
                if dedupe.emit_once(seen, f"HOOK-001@{sid}@{hook}@{cmd_id}", "x"):
                    ran = f"{dur}ms" if dur is not None else "duration unknown"
                    spent = f"{ran} of {tmo}ms" if tmo is not None else f"{ran}, timeout unknown"
                    line = findings_ledger.record(
                        sev="HIGH", code="HOOK-001", src=_NAME,
                        msg=f"hook {hook} was killed for exceeding its timeout ({spent}) in session {sid}",
                        actor=findings_ledger.HUMAN_ONLY_ACTOR if foreign else "agent",
                    )
                    if line:
                        high.append(line)
                # WHY: a killed hook is fully described by HOOK-001; its duration sits at the
                # budget by construction, so falling through would add a redundant HOOK-002.
                continue

            if att.get("type") not in ("hook_success", "hook_cancelled") or not isinstance(dur, (int, float)):
                continue
            rel = _script_rel(command, plugin_root)
            if rel is None or rel not in configured:
                continue  # not a janitor hook: its budget is not ours to judge
            budget_ms = float(tmo) if isinstance(tmo, (int, float)) and tmo > 0 else configured[rel] * 1000
            if dur < _THRESHOLD * budget_ms:
                continue
            if dedupe.emit_once(seen, f"HOOK-002@{rel}@{_hour_bucket(rec, now)}", "x"):
                line = findings_ledger.record(
                    sev="MEDIUM", code="HOOK-002", src=_NAME,
                    msg=f"hook {hook} ({rel}) used {dur / budget_ms:.0%} of its {budget_ms / 1000:g}s budget",
                )
                if line:
                    lines.append(line)

    # WHY: every finding is already in the ledger; stdout reaches the agent's context, so a
    # flood (one stuck hook across many sessions) is capped to keep that channel bounded.
    ordered = high + lines
    for line in ordered[:_MAX_PRINTED]:
        print(line)
    if len(ordered) > _MAX_PRINTED:
        print(f"{_NAME}: {len(ordered) - _MAX_PRINTED} more recorded, see /janitor-findings")

    state.rotate_log_if_big(_NAME)
    return 0


if __name__ == "__main__":
    sys.exit(main())
