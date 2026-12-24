#!/usr/bin/env python3
"""Board snapshot for the idle-nudge mod (TRDD-GOLIQHY3, build step A).

Usage: nudge_snapshot.py --session-id <sid> [--project-root <dir>]

Prints ONE JSON line on stdout and always exits 0. On any fault the line is
`{"error": "..."}`: the mod reads it and must never see a traceback or a second line.

WHY a Python CLI and not TypeScript in the mod: the board parsing already lives in
`trdd_common` and `dispatch.py`; a second parser in the mod would drift from it
(mods-expert how-to, section 3). Read-only on the board. The only writes are the
issue-count cache and the existing board-nudge lease, both under `.janitor/state/`.

Helper facts this file adapts to (read in dispatch.py, not assumed):
- `_board_cards()` returns `(uid, column, mandate)` with no title and turns a failed
  board SCAN into `[]`, which would read as "drained". `_board_workable_ids()` raises
  when the scan itself fails, so it is called as a probe. It does NOT catch a single
  unreadable card: both helpers skip it, so that card drops out of the counts.
- `_board_workable_ids()` is an unordered set of dev/todo ids, not a ranking, so the
  ranking is defined here: `_RANK` column priority, then board order (oldest first).
- `_board_nudge_lease_acquire(sd, now, session_id=...)` takes the holder id as an explicit
  argument (`--session-id`), and `--project-root` goes to `state.set_project_root_explicit`;
  neither value is written to the process environment.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, NoReturn

_HERE = Path(__file__).resolve().parent

# Agent-actionable columns, ranked: work closest to done first, so a nudge finishes cards
# in flight before it opens new ones (main-agent decision 1 of 2026-12-19 in the card).
_RANK = ("ai_review", "testing", "dev", "plan", "verify_assumptions", "todo", "design")
_NON_ACTIONABLE = frozenset({"backburner", "blocked", "human_review"})
_TOP_N = 5
_ISSUES_CACHE = "nudge-issues-cache.json"
_ISSUES_TTL_S = 600
_GH_TIMEOUT_S = 15


class _ArgError(Exception):
    """argparse would print usage and exit 2; the contract is one JSON line and exit 0."""


class _Parser(argparse.ArgumentParser):
    # NoReturn, as in the argparse stub: it always raises, so no type-checker suppression is needed.
    def error(self, message: str) -> NoReturn:
        raise _ArgError(message)


def _parse(argv: list[str]) -> argparse.Namespace:
    p = _Parser(prog="nudge_snapshot.py", description="Board snapshot for the idle-nudge mod.")
    p.add_argument("--session-id", required=True)
    p.add_argument("--project-root", default=None)
    ns = p.parse_args(argv)
    if not ns.session_id.strip():
        raise _ArgError("--session-id is empty")
    return ns


def _git_head(root: Path) -> str:
    """HEAD of the project root, or "" (not a repo, no git): a tmp root must not be an error."""
    from exe_path import exe  # noqa: PLC0415

    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"  # read-only: never take .git/index.lock (janitor#245)
    try:
        proc = subprocess.run(
            [exe("git", env), "rev-parse", "HEAD"],
            cwd=str(root), capture_output=True, text=True, timeout=5, env=env, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _uncommitted(root: Path) -> int | None:
    """`git status --porcelain` entries of the project root, as dispatch `_uncommitted_work_bit`
    counts them; None when unknown (not a repo, no git, timeout). Never part of the signature:
    editing files is not board progress, so it must not reset the no-progress wait."""
    try:
        import git_utils  # noqa: PLC0415

        proc = git_utils.run_git_readonly(["git", "status", "--porcelain"], cwd=root, timeout=5)
    except Exception as exc:  # noqa: BLE001 -- an unknown count must never cost the whole snapshot
        print(f"uncommitted count skipped: {exc!r}", file=sys.stderr)
        return None
    return len(proc.stdout.splitlines()) if proc.returncode == 0 else None


def _read_cache(path: Path) -> tuple[int, int] | None:
    """`(count, epoch)` from the issues cache, or None when absent or malformed."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    count, epoch = raw.get("count"), raw.get("epoch")
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        return None
    if not isinstance(epoch, int) or isinstance(epoch, bool) or epoch < 0:
        return None
    return count, epoch


def _gh_open_count(root: Path) -> int | None:
    """Live open-issue count, or None on ANY failure (missing gh, non-zero, timeout, bad JSON)."""
    from exe_path import exe  # noqa: PLC0415 - resolved at the call site so a PATH stub wins

    try:
        proc = subprocess.run(
            [exe("gh"), "issue", "list", "--state", "open", "--limit", "1000", "--json", "number"],
            cwd=str(root), capture_output=True, text=True, timeout=_GH_TIMEOUT_S, check=False,
        )
        if proc.returncode != 0:
            return None
        data = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return len(data) if isinstance(data, list) else None


def _open_issues(sd: Path, now: int) -> tuple[int | None, str, int | None]:
    """`(count, source, age_s)`; source is live|cache|snapshot|none.

    WHY a live count: the issues-watch snapshot is capped at 50 entries
    (github-issues-watch.py `_LIMIT`), so it undercounts and could never prove "0 open".
    The live call is cached for `_ISSUES_TTL_S` so an idle loop does not hit gh each time.
    """
    import state  # noqa: PLC0415

    cache_path = sd / _ISSUES_CACHE
    cached = _read_cache(cache_path)
    if cached is not None and 0 <= now - cached[1] < _ISSUES_TTL_S:
        return cached[0], "cache", now - cached[1]
    live = _gh_open_count(state.project_root())
    if live is not None:
        state.atomic_write(cache_path, json.dumps({"count": live, "epoch": now}))
        return live, "live", 0
    if cached is not None:  # stale, but a real past count beats none
        return cached[0], "cache", max(0, now - cached[1])
    try:
        seen = json.loads((sd / "issues-watch-seen.json").read_text(encoding="utf-8"))
        if isinstance(seen, dict):
            return len(seen), "snapshot", None
    except (OSError, ValueError):
        pass
    return None, "none", None


def _titles(uids: list[str], root: str) -> dict[str, str]:
    """Title of each listed card, read from its frontmatter head only."""
    import trdd_common  # noqa: PLC0415

    want = set(uids)
    out: dict[str, str] = {}
    for _scope, path in trdd_common.trdd_files("tasks", root):
        uid = trdd_common.extract_uid(path.name)
        if uid not in want or uid in out:
            continue
        try:
            with path.open("r", encoding="utf-8", errors="replace") as f:
                head = f.read(trdd_common.HEAD_BYTES)
        except OSError:
            continue
        out[uid] = trdd_common.frontmatter_field(head, "title")
    return out


def _snapshot(sid: str, root_flag: Path | None = None) -> dict[str, Any]:
    sys.path.insert(0, str(_HERE / "lib"))
    sys.path.insert(0, str(_HERE))
    import state  # noqa: PLC0415

    # The --project-root flag must win over an inherited CLAUDE_PROJECT_DIR. Recorded BEFORE
    # dispatch is imported and before the first lru-cached project_root()/state_dir() call.
    if root_flag is not None:
        state.set_project_root_explicit(str(root_flag))
    import dispatch  # noqa: PLC0415
    import trdd_common  # noqa: PLC0415

    root = state.project_root()
    now = int(time.time())
    cards = dispatch._board_cards()
    # Probe: a failed board scan gives [] from _board_cards but raises in _board_workable_ids,
    # so the error line is printed instead of a false done. One unreadable card is NOT caught.
    dispatch._board_workable_ids()

    closed = trdd_common.TERMINAL_COLUMNS | trdd_common.DONE_COLUMNS
    columns: dict[str, int] = {}
    actionable: list[tuple[int, int, str, str]] = []
    non_actionable = 0
    for pos, (uid, column, _mandate) in enumerate(cards):
        if column in closed:
            continue
        key = column or "unknown"
        columns[key] = columns.get(key, 0) + 1
        if column in _RANK:
            actionable.append((_RANK.index(column), pos, uid, column))
        elif column in _NON_ACTIONABLE:
            non_actionable += 1
    actionable.sort()
    top = actionable[:_TOP_N]
    titles = _titles([uid for _r, _p, uid, _c in top], str(root))

    sd = state.state_dir()
    sd.mkdir(parents=True, exist_ok=True)  # the lease fails OPEN when its dir is missing
    issues, source, age = _open_issues(sd, now)

    # The holder id is passed explicitly; the process environment is never written.
    held = dispatch._board_nudge_lease_acquire(sd, now, session_id=sid)

    sig_src = json.dumps(
        [sorted([uid, col] for _r, _p, uid, col in actionable), _git_head(root), issues]
    )
    return {
        "columns": dict(sorted(columns.items())),
        "actionable": {
            "count": len(actionable),
            "top": [{"id": uid, "column": col, "title": titles.get(uid, "")} for _r, _p, uid, col in top],
        },
        "non_actionable": {"count": non_actionable},
        "open_issues": issues,
        "issues_source": source,
        "issues_age_s": age,
        "lease": {"held": bool(held)},
        "uncommitted": _uncommitted(root),
        # Fail closed: an unknown issue count (None) is not 0, so it never reads as drained.
        "done": len(actionable) == 0 and issues == 0,
        "signature": hashlib.sha256(sig_src.encode()).hexdigest()[:16],
        "epoch": now,
    }


def main(argv: list[str] | None = None) -> int:
    real_stdout = sys.stdout
    try:
        # Anything a helper prints goes to stderr: stdout carries exactly one JSON line.
        with contextlib.redirect_stdout(sys.stderr):
            ns = _parse(sys.argv[1:] if argv is None else argv)
            root: Path | None = None
            if ns.project_root is not None:
                root = Path(ns.project_root).expanduser().resolve()
                if not root.is_dir():
                    raise NotADirectoryError(f"--project-root is not a directory: {root}")
            # The flag wins over an inherited CLAUDE_PROJECT_DIR: _snapshot records it in state
            # before the first lru-cached resolution. Nothing is written to the environment.
            out: dict[str, Any] = _snapshot(ns.session_id.strip(), root)
    except BaseException as exc:  # noqa: BLE001 -- the contract is one JSON line, never a traceback
        out = {"error": f"{type(exc).__name__}: {exc}"}
    real_stdout.write(json.dumps(out, separators=(",", ":")) + "\n")
    real_stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
