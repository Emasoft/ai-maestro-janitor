"""memory_turn_nudge: the TRDD a prompt or a branch names, for the per-turn recall nudge (TRDD-UDQLNMWP).

The autorecall hook (main loop, UserPromptSubmit) and the SubagentStart hook add one line that names the
card, so the agent recalls the memories of that card as well as of its prompt. Which card, in this order:

1. the TRDD ids the prompt itself names (a subagent start carries no prompt, so it skips this);
2. an id that the git branch name carries and that a card on the board has (`feat/memory-mod-udqlnmwp`).

Nothing else: with neither, no line. The line says which of the two named the card. At most MAX_IDS ids,
and only ids of cards that exist, so the line never names a card nobody can open.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import trdd_common

MAX_IDS = 2
MAX_TITLE_CHARS = 90
_FRONT = 4096  # the frontmatter of a card fits in its first 4 KiB
_PROMPT_ID = re.compile(r"\bTRDD-([A-Za-z0-9]{8})\b", re.IGNORECASE)  # lookups are case-insensitive
_FILE_ID = re.compile(r"^TRDD-\d{8}_\d{6}[+-]\d{4}-([A-Za-z0-9]{8})-")
_TITLE = re.compile(r"^title:\s*(.+)$", re.MULTILINE)
_TAIL = (
    ". Before acting, also recall the memories of its subject: "
    "`memgrep recall \"<its subject in your words>\"` across the 3 memory scopes."
)


def prompt_ids(text: str) -> list[str]:
    """The TRDD ids a prompt names, upper case, first seen first, at most MAX_IDS."""
    out: list[str] = []
    for match in _PROMPT_ID.finditer(text):
        tid = match.group(1).upper()
        if tid not in out:
            out.append(tid)
    return out[:MAX_IDS]


def card_index(paths: list[Path]) -> dict[str, Path]:
    """id -> card path, from the card file names (`TRDD-<timestamp>-<ID>-<slug>.md`)."""
    out: dict[str, Path] = {}
    for path in paths:
        match = _FILE_ID.match(path.name)
        if match:
            out.setdefault(match.group(1).upper(), path)
    return out


def branch_ids(branch: str, known: dict[str, Path]) -> list[str]:
    """The 8-character tokens of a branch name that are ids of known cards."""
    out: list[str] = []
    for token in re.split(r"[^A-Za-z0-9]+", branch):
        tid = token.upper()
        if len(tid) == 8 and tid in known and tid not in out:
            out.append(tid)
    return out[:MAX_IDS]


def _head(path: Path) -> str:
    try:
        with path.open("r", encoding="utf-8", errors="replace") as fh:
            return fh.read(_FRONT)
    except OSError:
        return ""


def git_branch(project_dir: str) -> str:
    git = shutil.which("git")
    if git is None:
        return ""
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    try:
        ran = subprocess.run([git, "-C", project_dir, "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, timeout=5, check=False, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return ran.stdout.strip() if ran.returncode == 0 else ""


# Where the ids came from, as the line names it: the agent reads which source spoke, not a claim of assignment.
SOURCES = {"prompt": "your prompt", "branch": "the git branch name"}


def current_trdds(prompt: str, project_dir: str | None) -> tuple[list[str], dict[str, Path], str]:
    """(ids, id -> card path, source) of the TRDD the prompt or the branch names; ([], {}, "") when neither does.

    WHY no board-wide fallback: the newest card in a WORK column belongs to whichever session moved it, so naming
    it on every prompt of every session told agents to work cards nobody gave them (adversarial review,
    2026-11-29). The session-start hook already lists those cards once, with their STATE blocks.
    """
    if not project_dir:
        return [], {}, ""
    try:
        known = card_index([p for _scope, p in trdd_common.trdd_files("tasks", project_dir)])
    except Exception:  # noqa: BLE001 -- a board that cannot be read names no card; the hook must not fail
        return [], {}, ""
    ids = [tid for tid in prompt_ids(prompt) if tid in known]
    if ids:
        return ids, known, "prompt"
    ids = branch_ids(git_branch(project_dir), known)
    return (ids, known, "branch") if ids else ([], known, "")


def nudge_line(ids: list[str], known: dict[str, Path], source: str) -> str | None:
    """The one line the hooks add, or None when no card is named. Titles come from the cards themselves."""
    if not ids or source not in SOURCES:
        return None
    named: list[str] = []
    for tid in ids:
        match = _TITLE.search(_head(known[tid])) if tid in known else None
        title = match.group(1).strip() if match else ""
        # A title is board text: defang a janitor marker so the line can never read as one.
        title = title.replace("[janitor-", "⟦janitor-")
        if len(title) > MAX_TITLE_CHARS:
            title = title[: MAX_TITLE_CHARS - 1].rstrip() + "…"
        named.append(f"TRDD-{tid} ({title})" if title else f"TRDD-{tid}")
    return f"[janitor-memory] TRDD named by {SOURCES[source]}: " + "; ".join(named) + _TAIL
