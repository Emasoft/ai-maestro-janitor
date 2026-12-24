"""The TRDD board detectors start the same number of git processes for a small and for a large board.

Owner order 2026-12-24: trdd-drift started one `git log` per card, about 500 processes per run, 229 s on a loaded host.
Real detectors in a real git repository; a `git` in front of the PATH writes one line per call and runs the real one.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_DETECTORS = Path(__file__).resolve().parent.parent / "scripts" / "detectors"
_GIT = shutil.which("git") or "/usr/bin/git"


def _board(root: Path, cards: int) -> None:
    tasks = root / "design" / "tasks"
    tasks.mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "scripts" / "a.py").write_text("def kept_name():\n    pass\n", encoding="utf-8")

    def git(*args: str) -> str:
        return subprocess.run([_GIT, "-C", str(root), *args], check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q")
    git("config", "user.name", "t")
    git("config", "user.email", "t@example.test")
    for n in range(cards):
        uid = f"CARD{n:04d}"
        (root / "scripts" / f"b{n}.py").write_text(f"x{n} = {n}\n", encoding="utf-8")
        git("add", ".")
        git("commit", "-q", "-m", f"feat: part (TRDD-{uid})")
        sha = git("rev-parse", "HEAD")
        (tasks / f"TRDD-20260101_000000+0000-{uid}-card.md").write_text(
            f"---\ntrdd-id: {uid}\ntitle: Card {n}\ncolumn: dev\ncreated: 2026-01-01T00:00:00+0000\n"
            f"updated: 2026-01-01T00:00:00+0000\nimplementation-commits: [{sha[:9]}]\n---\n# Card {n}\n\n## STATE\n\nNEXT ACTION: finish the remaining half, still open.\n",
            encoding="utf-8",
        )
    git("add", ".")
    git("commit", "-q", "-m", "docs: cards")
    git("tag", "v1.0.0")


def _git_calls(tmp_path: Path, detector: str, cards: int) -> tuple[int, str]:
    base = tmp_path / f"{detector}-{cards}"
    project, tools, home = base / "project", base / "tools", base / "home"
    for folder in (project, tools, home):
        folder.mkdir(parents=True)
    _board(project, cards)
    log = base / "calls.log"
    shim = tools / "git"
    shim.write_text(f'#!/bin/sh\necho call >> "{log}"\nexec "{_GIT}" "$@"\n', encoding="utf-8")
    shim.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}",
        "HOME": str(home),
        "CLAUDE_PROJECT_DIR": str(project),
        "CLAUDE_PLUGIN_DATA": str(home / "data"),
        "JANITOR_FORCE_AI_MAESTRO": "1",
        "CLAUDE_PLUGIN_OPTION_TRDD_STALENESS_DAYS": "0",
    }
    done = subprocess.run([sys.executable, str(_DETECTORS / f"{detector}.py")], env=env, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return log.read_text(encoding="utf-8").count("call"), done.stdout


@pytest.mark.parametrize(
    ("detector", "says"),
    [
        ("trdd-drift", "TRDD-CARD0011"),
        ("trdd-reminder", "TRDD-CARD0011"),
        ("trdd-state-reconciliation", "partially-shipped-review"),
        ("trdd-cross-card-blindspot", ""),
    ],
)
def test_the_number_of_git_processes_does_not_grow_with_the_board(tmp_path: Path, detector: str, says: str) -> None:
    small, _ = _git_calls(tmp_path, detector, 3)
    large, out = _git_calls(tmp_path, detector, 12)
    assert says in out, out  # the detector did its work on the large board
    assert large == small, f"{detector}: {small} git calls for 3 cards, {large} for 12"
