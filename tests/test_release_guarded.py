"""scripts/release_guarded.py: pattern loading, leak scan, identity check and the run gates.

No test prints or asserts on a real pattern: LOCAL patterns here are throwaway fragments,
and the home-path and phrase samples are built by concatenation so this file never
matches the built-in leak patterns it exercises.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))

import release_guarded as rg  # noqa: E402

HOME_LINE = "path=/Use" + "rs/someone/x"
WARN_LINE = "we ran this on this " + "machine"
MARKER = "zz-marker-fragment-zz"
GIT = shutil.which("git") or "git"


def _git(repo: Path, *args: str, email: str = "me@example.invalid") -> None:
    # WHY: pin the identity env vars, or an ambient GIT_AUTHOR_*/GIT_COMMITTER_* of the
    # host would override the test repo's own config and make the identity cases lie.
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Someone",
        "GIT_AUTHOR_EMAIL": email,
        "GIT_COMMITTER_NAME": "Me",
        "GIT_COMMITTER_EMAIL": "me@example.invalid",
    }
    subprocess.run([GIT, "-C", str(repo), *args], check=True, capture_output=True, env=env)


def _commit(repo: Path, name: str, text: str, email: str = "me@example.invalid") -> None:
    (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "add", name)
    _git(
        repo,
        "-c", "commit.gpgsign=false",
        "commit", "--no-verify", "-q", "-m", "add " + name,
        email=email,
    )


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A tiny repo: main with one base commit that stands in for origin/main."""
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "config", "user.email", "me@example.invalid")
    _git(tmp_path, "config", "user.name", "Me")
    _git(tmp_path, "config", "commit.gpgsign", "false")
    _commit(tmp_path, "base.txt", "base\n")
    _git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    return tmp_path


def test_load_rules_labels_and_tiers(tmp_path: Path) -> None:
    patterns = tmp_path / "p.txt"
    patterns.write_text(f"# comment\n\n{MARKER}\n  other-fragment  \n", encoding="utf-8")
    rules = rg.load_rules(patterns)
    labels = [rule[0] for rule in rules]
    assert labels == ["BUILTIN#1", "BUILTIN#2", "BUILTIN#3", "LOCAL#1", "LOCAL#2"]
    assert [rule[1] for rule in rules[3:]] == [rg.BLOCK, rg.BLOCK]
    assert [rule[0] for rule in rg.load_rules(None)] == labels[:3]


def test_load_rules_refuses_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(rg.Refused) as info:
        rg.load_rules(tmp_path / "absent.txt")
    assert info.value.code == rg.EXIT_USAGE


def test_main_refuses_an_explicit_missing_patterns_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _fake_env(monkeypatch, tmp_path)
    assert rg.main(["--patch", "--patterns", str(tmp_path / "absent.txt")]) == rg.EXIT_USAGE


def _fake_env(
    monkeypatch: pytest.MonkeyPatch,
    root: Path,
    *,
    branch: str = "main",
    status: str = "",
    heads: tuple[str, ...] = ("abc123",),
) -> list[list[str]]:
    """Fake git, uv and the logger so run() reaches the pattern step without side effects.

    branch and status are what git reports; each `rev-parse HEAD` call returns the next
    value of heads (the last one repeats), so a second value makes HEAD move mid-run.
    """
    calls: list[list[str]] = []
    head_calls: list[int] = []

    def fake_git(repo: Path, *args: str) -> str:
        if args[:2] == ("rev-parse", "--show-toplevel"):
            return str(root)
        if args[:2] == ("rev-parse", "--abbrev-ref"):
            return branch
        if args[:2] == ("rev-parse", "HEAD"):
            head_calls.append(1)
            return heads[min(len(head_calls), len(heads)) - 1]
        if args[:2] == ("status", "--porcelain"):
            return status
        if args[:2] == ("config", "user.email"):
            return "me@example.invalid"
        return ""

    def fake_run_logged(cmd: list[str], cwd: Path) -> int:
        calls.append(cmd)
        return 0

    monkeypatch.setattr(rg, "LOG_PATH", None)
    monkeypatch.setattr(rg, "git", fake_git)
    monkeypatch.setattr(rg, "tool_path", lambda name: "/fake/" + name)
    monkeypatch.setattr(rg, "run_logged", fake_run_logged)
    return calls


def test_run_refuses_a_missing_default_file_unless_opted_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls = _fake_env(monkeypatch, tmp_path)
    assert rg.main(["--patch", "--dry-run"]) == rg.EXIT_USAGE
    assert rg.main(["--patch", "--dry-run", "--no-local-patterns"]) == 0
    # the sync is the only logged command; publish.py never ran in either dry run
    assert all("--locked" in cmd for cmd in calls)


def test_dry_run_never_runs_publish(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _fake_env(monkeypatch, tmp_path)
    assert rg.main(["--minor", "--dry-run", "--no-local-patterns"]) == 0
    assert calls
    assert not any("scripts/publish.py" in part for cmd in calls for part in cmd)


def test_run_exits_8_on_a_block_hit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _fake_env(monkeypatch, tmp_path)
    block_hit: rg.Hit = ("abc123", "f.txt", "BUILTIN#1", rg.BLOCK, "0" * 16)
    monkeypatch.setattr(rg, "leak_scan", lambda repo, rules: [block_hit])
    assert rg.main(["--patch", "--no-local-patterns"]) == rg.EXIT_LEAK
    assert not any("scripts/publish.py" in part for cmd in calls for part in cmd)


def test_scan_line_prints_neither_pattern_nor_line(capsys: pytest.CaptureFixture[str]) -> None:
    import re

    rules: list[rg.Rule] = [("LOCAL#1", rg.BLOCK, re.compile("hidden-fragment"))]
    hits = rg.scan_line("abc123", "file.txt", "has hidden-fragment inside", rules)
    out = capsys.readouterr().out
    assert out == "BLOCK abc123 file.txt LOCAL#1\n"
    assert "hidden" not in out and "inside" not in out
    assert len(hits) == 1 and hits[0][3] == rg.BLOCK


def test_count_tiers() -> None:
    hits: list[rg.Hit] = [
        ("a", "f", "L#1", rg.BLOCK, "0"),
        ("a", "f", "L#2", rg.BLOCK, "1"),
        ("b", "f", "B#3", rg.WARN, "2"),
    ]
    assert rg.count_tiers(hits) == (2, 1)
    assert rg.count_tiers([]) == (0, 0)


def test_leak_scan_tiers_and_plus_plus_line(repo: Path, tmp_path: Path) -> None:
    patterns = tmp_path / "patterns.txt"
    patterns.write_text(MARKER + "\n", encoding="utf-8")
    # the first added line starts with "++", so git shows it as "+++ ..."
    _commit(repo, "data.txt", f"++ {MARKER}\n{HOME_LINE}\n{WARN_LINE}\n")
    _commit(repo, "other.txt", f"clean\n{HOME_LINE}\n")
    hits = rg.leak_scan(repo, rg.load_rules(patterns))
    assert rg.count_tiers(hits) == (3, 1)
    by_file = {(hit[1], hit[2]) for hit in hits}
    assert ("data.txt", "LOCAL#1") in by_file  # the "++" line was scanned
    assert ("data.txt", "BUILTIN#1") in by_file
    assert ("data.txt", "BUILTIN#3") in by_file
    assert ("other.txt", "BUILTIN#1") in by_file


def test_identity_check_refuses_a_foreign_author(repo: Path) -> None:
    _commit(repo, "mine.txt", "x\n")
    rg.identity_check(repo)
    _commit(repo, "theirs.txt", "y\n", email="other@example.invalid")
    with pytest.raises(rg.Refused) as info:
        rg.identity_check(repo)
    assert info.value.code == rg.EXIT_USAGE


def test_run_refuses_a_dirty_tree(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _fake_env(monkeypatch, tmp_path, status=" M scripts/x.py\n")
    assert rg.main(["--patch", "--dry-run", "--no-local-patterns"]) == rg.EXIT_USAGE
    assert calls == []  # refused before the sync touched anything


def test_run_refuses_a_branch_other_than_main(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _fake_env(monkeypatch, tmp_path, branch="feature")
    assert rg.main(["--patch", "--dry-run", "--no-local-patterns"]) == rg.EXIT_USAGE
    assert calls == []


def test_run_exits_9_when_head_moved(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _fake_env(monkeypatch, tmp_path, heads=("abc123", "def456"))
    assert rg.main(["--patch", "--dry-run", "--no-local-patterns"]) == rg.EXIT_MOVED
    assert not any("scripts/publish.py" in part for cmd in calls for part in cmd)


def test_run_exits_7_on_a_load_timeout(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _fake_env(monkeypatch, tmp_path)
    monkeypatch.setattr(rg, "wait_for_load", lambda load_max, max_wait_min, poll_s: False)
    assert rg.main(["--patch", "--no-local-patterns"]) == rg.EXIT_LOAD
    assert not any("scripts/publish.py" in part for cmd in calls for part in cmd)


def test_dry_run_against_a_real_repo_prints_the_publish_command(
    monkeypatch: pytest.MonkeyPatch, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # reports_dev/ must be ignored, or the run log would dirty the tree the run checks.
    _commit(repo, ".gitignore", "reports_dev/\n")
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    (repo / "scripts").mkdir()
    # run() finds the repo from the directory of this script, so point __file__ into the tmp repo.
    monkeypatch.setattr(rg, "__file__", str(repo / "scripts" / "release_guarded.py"))
    monkeypatch.setattr(rg, "LOG_PATH", None)
    real_tool_path = rg.tool_path
    monkeypatch.setattr(rg, "tool_path", lambda name: "/fake/uv" if name == "uv" else real_tool_path(name))
    synced: list[list[str]] = []

    def fake_run_logged(cmd: list[str], cwd: Path) -> int:
        synced.append(cmd)
        return 0

    monkeypatch.setattr(rg, "run_logged", fake_run_logged)
    assert rg.main(["--patch", "--dry-run", "--no-local-patterns"]) == 0
    out = capsys.readouterr().out
    command = [line for line in out.splitlines() if line.startswith("dry-run: would run: ")]
    assert len(command) == 1
    assert command[0].startswith("dry-run: would run: /fake/uv run --extra dev --directory ")
    assert command[0].endswith(" scripts/publish.py --patch")
    assert synced == [["/fake/uv", "sync", "--extra", "dev", "--locked"]]
