"""A publish from a side branch must also fast-forward origin's default branch.

Releases 3.12.0 and 3.13.0 were pushed from release/janitor-next with
`git push --atomic origin HEAD <tags>`: HEAD updated only that branch, origin
main stayed on plugin.json 3.11.1, and the marketplace (which installs from the
default branch) never saw them. `_default_branch_fast_forward_ref` returns the
extra `HEAD:refs/heads/<default>` refspec ONLY for a pure fast-forward, and
None (old behaviour) for every other case.

REAL git repositories (a working repo plus a bare origin), as in
test_publish_baseline.py: the behaviour lives in what fetch, merge-base and
ls-remote return, which a mock cannot get wrong.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from exe_path import exe

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import publish  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    r = subprocess.run(
        [exe("git"), *args], cwd=str(repo), capture_output=True, text=True,
        check=True, timeout=30,
    )
    return r.stdout.strip()


def _commit(repo: Path, name: str) -> None:
    (repo / name).write_text(name + "\n", encoding="utf-8")
    _git(repo, "add", "--", name)
    _git(repo, "commit", "-q", "-m", f"add {name}")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A working repo on `release`, one commit ahead of origin main."""
    origin = tmp_path / "origin.git"
    # cwd inside tmp_path: tests/sandbox_guard.py refuses mutating git verbs
    # whose cwd resolves to the real repository.
    subprocess.run([exe("git"), "init", "-q", "--bare", "-b", "main", str(origin)],
                   cwd=str(tmp_path), check=True, timeout=30)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "user.name", "Test")
    _git(work, "config", "user.email", "test@example.invalid")
    _commit(work, "base.txt")
    _git(work, "remote", "add", "origin", str(origin))
    _git(work, "push", "-q", "origin", "main")
    _git(work, "checkout", "-q", "-b", "release")
    _commit(work, "release.txt")
    return work


def test_fast_forwardable_returns_ref_and_the_push_advances_main(repo: Path) -> None:
    # No refs/remotes/origin/HEAD here (only a clone sets it): the `main`
    # fallback is taken because ls-remote proves origin has main.
    ref = publish._default_branch_fast_forward_ref(repo)
    assert ref == "HEAD:refs/heads/main"
    head = _git(repo, "rev-parse", "HEAD")
    _git(repo, "push", "-q", "--atomic", "origin", "HEAD", ref)
    assert _git(repo, "ls-remote", "origin", "refs/heads/main").split()[0] == head


def test_default_resolved_from_origin_head(repo: Path) -> None:
    # A default branch that is NOT main must come from origin/HEAD.
    _git(repo, "push", "-q", "origin", "main:trunk")
    _git(repo, "fetch", "-q", "origin")
    _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
    assert publish._default_branch_fast_forward_ref(repo) == "HEAD:refs/heads/trunk"


def test_current_branch_is_default_returns_none(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _git(repo, "checkout", "-q", "main")
    assert publish._default_branch_fast_forward_ref(repo) is None
    assert "is the default branch" in capsys.readouterr().out


def test_detached_head_returns_none(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _git(repo, "checkout", "-q", "--detach")
    assert publish._default_branch_fast_forward_ref(repo) is None
    assert "detached" in capsys.readouterr().out


def test_diverged_returns_none(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # origin main gains a commit the release branch does not have.
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "main-only.txt")
    _git(repo, "push", "-q", "origin", "main")
    _git(repo, "checkout", "-q", "release")
    assert publish._default_branch_fast_forward_ref(repo) is None
    assert "not an ancestor" in capsys.readouterr().out


def test_fetch_failure_returns_none(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # origin/HEAD resolves the default locally, so the FETCH is what fails.
    _git(repo, "fetch", "-q", "origin")
    _git(repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
    _git(repo, "remote", "set-url", "origin", str(repo.parent / "does-not-exist.git"))
    assert publish._default_branch_fast_forward_ref(repo) is None
    assert "fetch" in capsys.readouterr().out


def test_unresolvable_default_returns_none(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # No origin/HEAD and ls-remote cannot reach origin: never guess `main`.
    _git(repo, "remote", "set-url", "origin", str(repo.parent / "does-not-exist.git"))
    assert publish._default_branch_fast_forward_ref(repo) is None
    assert "cannot be resolved" in capsys.readouterr().out


def test_exception_returns_none(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_a: object, **_k: object) -> None:
        raise OSError("git vanished")

    monkeypatch.setattr(publish.subprocess, "run", _boom)
    assert publish._default_branch_fast_forward_ref(repo) is None


def test_no_fetch_leaves_tracking_ref_untouched(repo: Path) -> None:
    # Dry-run mode: origin main moves, but fetch=False must not refresh the
    # local tracking ref, so the verdict reads the ref as it already was.
    before = _git(repo, "rev-parse", "refs/remotes/origin/main")
    _git(repo, "push", "-q", "origin", "release:main")
    _git(repo, "update-ref", "refs/remotes/origin/main", before)
    assert publish._default_branch_fast_forward_ref(repo, fetch=False) == "HEAD:refs/heads/main"
    assert _git(repo, "rev-parse", "refs/remotes/origin/main") == before


def test_dry_run_lists_the_default_branch_ref(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    # The wiring in stage_commit_and_push: the ref joins the atomic push line,
    # and the dry run asks for it with fetch=False.
    calls: list[bool] = []

    def _ff(_root: Path, *, fetch: bool = True) -> str:
        calls.append(fetch)
        return "HEAD:refs/heads/main"

    monkeypatch.setattr(publish, "_default_branch_fast_forward_ref", _ff)
    monkeypatch.setattr(publish, "_dependency_tag_name", lambda _r, v: f"demo--v{v}")
    monkeypatch.setattr(publish, "_head_commit_message", lambda _r: "chore: bump version to 1.0.0")
    monkeypatch.setattr(publish, "_git_porcelain_clean", lambda _r: True)
    monkeypatch.setattr(publish, "_local_tag_exists", lambda _r, _t: False)
    publish.stage_commit_and_push(repo, "1.0.0", dry_run=True)
    out = capsys.readouterr().out
    assert calls == [False]
    assert "Would fast-forward origin" in out
    assert "Would push (atomic): origin HEAD v1.0.0 demo--v1.0.0 HEAD:refs/heads/main" in out
