"""A push from a linked worktree must not hand its GIT_DIR to what the pre-push gate starts.

On 2026-12-26 it did: the suite that the gate runs inherited GIT_DIR, and the `git init` and `git add` of its fixtures
acted on the real repository (core.bare became true, test files were staged). The hook runs here for real, in a
throwaway repository; `uv` and `trufflehog` are stand-ins that record what the gate would have inherited.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from exe_path import exe

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell hook")

HOOK = Path(__file__).resolve().parent.parent / "git-hooks" / "pre-push"


def _git(cwd: Path, *args: str, env: dict[str, str] | None = None) -> None:
    done = subprocess.run([exe("git"), *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, f"git {' '.join(args)}: {done.stderr}"


def test_a_push_from_a_linked_worktree_does_not_leak_its_repository_to_the_gate(tmp_path: Path) -> None:
    tools, hooks, seen = tmp_path / "bin", tmp_path / "hooks", tmp_path / "seen"
    tools.mkdir()
    hooks.mkdir()
    for name in ("uv", "trufflehog"):
        stand_in = tools / name
        # The marker line proves that the stand-in ran: an empty file would pass the check below without a gate.
        stand_in.write_text(f'#!/bin/sh\n{{ echo "ran {name}"; env | grep "^GIT_DIR="; }} >> "{seen}"\nexit 0\n', encoding="utf-8")
        stand_in.chmod(0o755)
    shutil.copy(HOOK, hooks / "pre-push")
    (hooks / "pre-push").chmod(0o755)

    main, worktree = tmp_path / "main", tmp_path / "worktree"
    _git(tmp_path, "init", "-q", "--bare", "remote.git")
    _git(tmp_path, "init", "-q", "main")
    who = ("-c", "user.name=t", "-c", "user.email=t@example.com")
    _git(main, *who, "commit", "-q", "--allow-empty", "-m", "first")
    _git(main, "remote", "add", "origin", str(tmp_path / "remote.git"))
    _git(main, "worktree", "add", "-q", "-b", "feature", str(worktree))

    env = {**os.environ, "PATH": f"{tools}{os.pathsep}{os.environ['PATH']}"}
    _git(worktree, "-c", f"core.hooksPath={hooks}", "push", "-q", "origin", "feature", env=env)

    assert seen.read_text(encoding="utf-8").splitlines() == ["ran uv", "ran trufflehog"]
