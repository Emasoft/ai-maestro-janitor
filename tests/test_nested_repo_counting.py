"""A `.git` entry counts as a repository only when git itself would treat it as one (janitor#387).

Real git repositories, no mocks. The fakes are the two shapes the issue counted: an EMPTY `.git`
folder and a half-made one. git walks past both and answers for the repository above, so every
caller below reported repositories that were not there.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
sys.path.insert(0, str(ROOT / "scripts"))

import fleet_status  # noqa: E402
import git_utils  # noqa: E402
import identify_environment  # noqa: E402
import memory_scopes  # noqa: E402
from exe_path import exe  # noqa: E402


def _init(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run([exe("git"), "init", "-q"], cwd=path, check=True, capture_output=True)
    return path


def _empty(path: Path) -> Path:
    (path / ".git").mkdir(parents=True)
    return path


def _partial(path: Path) -> Path:
    """HEAD and objects/ but no refs/: git does not accept it either."""
    (path / ".git" / "objects").mkdir(parents=True)
    (path / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    return path


def _git_says(path: Path) -> bool:
    done = subprocess.run([exe("git"), "-C", str(path), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False)
    return done.returncode == 0 and os.path.realpath(done.stdout.strip()) == os.path.realpath(path)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """A repository holding one real nested repository and two fake ones."""
    root = _init(tmp_path / "proj")
    _init(root / "sub" / "real")
    _empty(root / "sub" / "empty")
    _partial(root / "sub" / "partial")
    return root


def test_the_check_agrees_with_git_on_every_shape(workspace: Path) -> None:
    plain = workspace / "sub" / "plain"
    plain.mkdir()
    for name, want in (("real", True), ("empty", False), ("partial", False), ("plain", False)):
        folder = workspace / "sub" / name
        assert _git_says(folder) is want, name
        assert git_utils.is_repo_dir(folder) is want, name


@pytest.mark.parametrize(
    ("head", "want"),
    [("", False), ("garbage\n", False), ("ref: refs/heads/none-yet\n", True), ("ref: other/place\n", False), ("0" * 39 + "1\n", True), ("0" * 39 + "\n", False)],
)
def test_the_content_of_head_decides_as_it_does_for_git(workspace: Path, head: str, want: bool) -> None:
    folder = _init(workspace / "sub" / "head")
    (folder / ".git" / "HEAD").write_text(head, encoding="utf-8")
    assert _git_says(folder) is want
    assert git_utils.is_repo_dir(folder) is want


def test_a_pointer_to_a_missing_folder_counts_because_git_stops_there_too(workspace: Path) -> None:
    lost = workspace / "sub" / "lost"
    lost.mkdir()
    (lost / ".git").write_text("gitdir: ../nowhere\n", encoding="utf-8")
    done = subprocess.run([exe("git"), "-C", str(lost), "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=False)
    assert done.returncode != 0, "git must not answer for the repository above"
    assert git_utils.is_repo_dir(lost)


def test_a_linked_worktree_is_a_repository_and_a_stray_git_file_is_not(tmp_path: Path) -> None:
    main = _init(tmp_path / "main")
    ident = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    subprocess.run([exe("git"), "-C", str(main), *ident, "commit", "-q", "--allow-empty", "-m", "x"], check=True, capture_output=True)
    linked = tmp_path / "linked"
    subprocess.run([exe("git"), "-C", str(main), "worktree", "add", "-q", str(linked)], check=True, capture_output=True)
    assert git_utils.is_repo_dir(linked)
    stray = tmp_path / "stray"
    stray.mkdir()
    (stray / ".git").write_text("not a pointer\n", encoding="utf-8")
    assert not git_utils.is_repo_dir(stray)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads everything")
def test_an_unreadable_git_folder_still_counts(tmp_path: Path) -> None:
    repo = _init(tmp_path / "locked")
    (repo / ".git").chmod(0)
    try:
        assert git_utils.is_repo_dir(repo)
    finally:
        (repo / ".git").chmod(0o700)


def test_the_fleet_page_lists_only_the_real_nested_repository(workspace: Path) -> None:
    assert [rel for rel, _ in fleet_status._nested_repos(str(workspace))] == [os.path.join("sub", "real")]


def test_the_environment_report_counts_only_the_real_nested_repository(workspace: Path) -> None:
    (workspace / "link-real").symlink_to(workspace / "sub" / "real")
    (workspace / "link-empty").symlink_to(workspace / "sub" / "empty")
    found = identify_environment._gather_repo_topology(str(workspace))
    assert found["nested_repos"] == 1
    assert found["repo_symlinks"] == ["link-real"]


def test_the_nested_repository_warning_skips_the_fakes(workspace: Path) -> None:
    spec = importlib.util.spec_from_file_location("nested_git_safety", ROOT / "scripts" / "detectors" / "nested-git-safety.py")
    assert spec and spec.loader
    detector = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(detector)
    found = [p.relative_to(workspace).as_posix() for p in detector._walk_for_nested_git(workspace)]
    assert found == ["sub/real/.git"]


def test_project_memory_is_found_beside_an_empty_git_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two hits meant "ambiguous", so one empty `.git` folder made the project memory vanish."""
    space = tmp_path / "space"
    repo = _init(space / "repo")
    _empty(space / "leftover")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(space))
    got = memory_scopes.resolve_project_dir()
    assert got is not None
    assert got.resolve() == repo.resolve() / ".claude" / "project" / "memory"
