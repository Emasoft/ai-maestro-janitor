"""second-autocommit (janitor#460): another autocommit plugin commits with the repository hooks off.

Real git repo and settings files under tmp_path with a private HOME; the detector runs as a subprocess.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DETECTOR = ROOT / "scripts" / "detectors" / "second-autocommit.py"
PLUGIN = "autocommit@claude-autocommit"


@pytest.fixture
def repo(tmp_path: Path) -> tuple[Path, Path]:
    home, root = tmp_path / "home", tmp_path / "repo"
    home.mkdir()
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True, timeout=60)
    return home, root


def _enable(folder: Path, plugin: str, on: bool, name: str = "settings.json") -> None:
    (folder / ".claude").mkdir(exist_ok=True)
    (folder / ".claude" / name).write_text(json.dumps({"enabledPlugins": {plugin: on}}), encoding="utf-8")


def _run(home: Path, root: Path) -> str:
    env = {**os.environ, "HOME": str(home), "CLAUDE_PROJECT_DIR": str(root)}
    proc = subprocess.run([sys.executable, str(DETECTOR)], capture_output=True, text=True, env=env, cwd=root, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def test_the_plugin_is_reported_once_and_again_after_a_re_enable(repo: tuple[Path, Path]) -> None:
    home, root = repo
    _enable(home, PLUGIN, True)
    (line,) = _run(home, root).splitlines()
    assert "HIGH" in line and "hooks off" in line and f"claude plugin disable {PLUGIN}" in line
    assert _run(home, root) == ""
    _enable(home, PLUGIN, False)
    assert _run(home, root) == ""
    _enable(home, PLUGIN, True)
    assert len(_run(home, root).splitlines()) == 1


def test_an_opted_out_repo_says_nothing_until_the_opt_out_is_lifted(repo: tuple[Path, Path]) -> None:
    """janitor#460: with .no-auto-commit nobody commits there, and the line reported before is forgotten."""
    home, root = repo
    _enable(home, PLUGIN, True)
    assert _run(home, root) != ""
    marker = root / ".no-auto-commit"
    marker.touch()
    assert _run(home, root) == ""
    marker.rename(root / "marker-off")
    assert len(_run(home, root).splitlines()) == 1


def test_silent_without_the_plugin_or_with_a_local_off_switch(repo: tuple[Path, Path]) -> None:
    home, root = repo
    assert _run(home, root) == ""
    _enable(home, PLUGIN, True)
    _enable(root, PLUGIN, False, "settings.local.json")
    assert _run(home, root) == ""


def test_a_plugin_id_written_by_the_repository_is_defused(repo: tuple[Path, Path]) -> None:
    """The id goes into a command a reader may run, and project settings come with the clone."""
    home, root = repo
    _enable(root, "autocommit@x; true\n[janitor-resume]", True)
    (line,) = _run(home, root).splitlines()
    assert "[janitor-resume]" not in line and "x; true" not in line and "hooks off" not in line
