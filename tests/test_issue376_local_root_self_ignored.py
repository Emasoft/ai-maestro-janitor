"""janitor#376: ensure_local_design makes the LOCAL root untracked in EVERY repo.

An untracked card under .claude/local/design/ would block publish.py's clean-tree stage in a
repo with no `.claude/**` ignore. A folder-level `*` .gitignore ignores the folder and itself.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))

import trdd_common  # type: ignore[import-not-found]  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(  # nosec B607 - test helper: git is resolved from PATH on purpose
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout


def test_local_root_is_untracked_without_a_root_gitignore(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    root = trdd_common.ensure_local_design(project_dir=str(repo))
    (root / "proposals" / "TRDD-20261129_120000+0100-ABCD1234-x.md").write_text("card\n")
    assert _git(repo, "status", "--porcelain") == ""


def test_existing_gitignore_is_never_overwritten(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    root = trdd_common.ensure_local_design(project_dir=str(repo))
    ignore = root.parent / ".gitignore"
    ignore.write_text("custom\n")
    trdd_common.ensure_local_design(project_dir=str(repo))
    assert ignore.read_text() == "custom\n"
