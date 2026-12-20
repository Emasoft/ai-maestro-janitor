"""The publish bump baseline must see a release that was published without reaching main.

Release 3.12.0 was published from a branch: tag v3.12.0 and its GitHub release
exist on origin, but origin main still carries plugin.json 3.11.1. A baseline
read only from origin plugin.json recomputed 3.12.0 and the publish died at the
tag push. `_version_baseline` takes the HIGHER of origin plugin.json and the
highest strict `vX.Y.Z` tag on origin, and falls back to plugin.json when the
tag lookup fails.

REAL git repositories (a working repo plus a bare origin), as in
test_publish_stale_tag_recovery.py: the behaviour lives in what `git show
origin/main:...` and `git ls-remote` return, which a mock cannot get wrong.
"""

from __future__ import annotations

import json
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


def _write_version(repo: Path, version: str) -> None:
    manifest = repo / ".claude-plugin" / "plugin.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({"name": "demo", "version": version}) + "\n", encoding="utf-8")
    _git(repo, "add", "--", ".claude-plugin/plugin.json")
    _git(repo, "commit", "-q", "-m", f"chore: bump version to {version}")


def _push_tag(repo: Path, tag: str) -> None:
    _git(repo, "tag", "-a", tag, "-m", f"Release {tag}")
    _git(repo, "push", "-q", "origin", f"refs/tags/{tag}")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A working repo whose origin main carries plugin.json 3.11.1."""
    origin = tmp_path / "origin.git"
    # cwd inside tmp_path: tests/sandbox_guard.py refuses mutating git verbs
    # whose cwd resolves to the real repository.
    subprocess.run([exe("git"), "init", "-q", "--bare", str(origin)],
                   cwd=str(tmp_path), check=True, timeout=30)
    work = tmp_path / "work"
    work.mkdir()
    _git(work, "init", "-q", "-b", "main")
    _git(work, "config", "user.name", "Test")
    _git(work, "config", "user.email", "test@example.invalid")
    _write_version(work, "3.11.1")
    _git(work, "remote", "add", "origin", str(origin))
    _git(work, "push", "-q", "origin", "main")
    return work


def test_tag_higher_than_remote_plugin_json_wins(repo: Path) -> None:
    # Release 3.12.0 published from a side branch: tag on origin, main untouched.
    _git(repo, "checkout", "-q", "-b", "release")
    _write_version(repo, "3.12.0")
    _push_tag(repo, "v3.12.0")
    assert publish._read_remote_version(repo) == "3.11.1"
    version, source = publish._version_baseline(repo)
    assert version == "3.12.0"
    assert "release tag v3.12.0" in source
    assert "3.11.1" in source


def test_remote_plugin_json_higher_than_tags_wins(repo: Path) -> None:
    _push_tag(repo, "v3.10.0")
    version, source = publish._version_baseline(repo)
    assert version == "3.11.1"
    assert source == "origin plugin.json"


def test_equal_tag_and_plugin_json_keeps_plugin_json_as_source(repo: Path) -> None:
    _push_tag(repo, "v3.11.1")
    assert publish._version_baseline(repo) == ("3.11.1", "origin plugin.json")


def test_ls_remote_failure_falls_back_to_remote_plugin_json(repo: Path) -> None:
    _git(repo, "checkout", "-q", "-b", "release")
    _write_version(repo, "3.12.0")
    _push_tag(repo, "v3.12.0")
    # origin/main stays cached locally; only the network call can now fail.
    _git(repo, "remote", "set-url", "origin", str(repo.parent / "does-not-exist.git"))
    assert publish._highest_remote_release_tag(repo) is None
    assert publish._version_baseline(repo) == ("3.11.1", "origin plugin.json")


def test_non_release_tags_are_ignored(repo: Path) -> None:
    for tag in ("ai-maestro-janitor--v3.12.0", "v3.12.0-rc1", "v9.9.9-rc1", "3.12.0", "release-v4.0.0"):
        _push_tag(repo, tag)
    assert publish._highest_remote_release_tag(repo) is None
    assert publish._version_baseline(repo) == ("3.11.1", "origin plugin.json")


def test_highest_tag_is_chosen_numerically(repo: Path) -> None:
    for tag in ("v3.9.0", "v3.12.0", "v3.10.5"):
        _push_tag(repo, tag)
    assert publish._highest_remote_release_tag(repo) == "3.12.0"


def test_minor_bump_from_tag_baseline_gives_next_minor(repo: Path) -> None:
    _git(repo, "checkout", "-q", "-b", "release")
    _write_version(repo, "3.12.0")
    _push_tag(repo, "v3.12.0")
    baseline, _source = publish._version_baseline(repo)
    assert baseline == "3.12.0"
    assert publish.bump_semver(baseline, "minor") == "3.13.0"


def test_stage_bump_skips_when_local_already_at_target(repo: Path, capsys) -> None:
    """Interrupted-publish recovery is unchanged: local == target means no second bump."""
    _git(repo, "checkout", "-q", "-b", "release")
    _write_version(repo, "3.12.0")
    _push_tag(repo, "v3.12.0")
    _write_version(repo, "3.13.0")  # bumped + committed locally, never pushed
    publish.stage_bump(repo, "3.13.0", dry_run=True)
    assert "skipping bump (interrupted-publish recovery)" in capsys.readouterr().out


def test_stage_bump_does_not_refuse_a_local_matching_the_tag_baseline(repo: Path, capsys, monkeypatch) -> None:
    """Local 3.12.0 == tag baseline, origin main 3.11.1, target 3.13.0: bump, never refuse."""
    _git(repo, "checkout", "-q", "-b", "release")
    _write_version(repo, "3.12.0")
    _push_tag(repo, "v3.12.0")
    calls: list[str] = []
    monkeypatch.setattr(publish, "do_bump", lambda _root, ver, dry_run=False: calls.append(ver) or True)
    publish.stage_bump(repo, "3.13.0", dry_run=True)
    assert calls == ["3.13.0"]
    assert "REFUSED" not in capsys.readouterr().out


def test_stage_bump_does_not_refuse_a_local_matching_origin_main(repo: Path, capsys, monkeypatch) -> None:
    """The reported state: local 3.11.1 == origin main, tag v3.12.0 won the baseline, target 3.13.0."""
    _git(repo, "checkout", "-q", "-b", "release")
    _write_version(repo, "3.12.0")
    _push_tag(repo, "v3.12.0")
    _git(repo, "checkout", "-q", "main")  # local plugin.json back at 3.11.1
    assert publish.get_current_version(repo) == "3.11.1"
    calls: list[str] = []
    monkeypatch.setattr(publish, "do_bump", lambda _root, ver, dry_run=False: calls.append(ver) or True)
    publish.stage_bump(repo, "3.13.0", dry_run=True)
    assert calls == ["3.13.0"]
    assert "REFUSED" not in capsys.readouterr().out


def test_stage_bump_still_refuses_an_unknown_local_version(repo: Path, monkeypatch) -> None:
    """Local matching neither origin plugin.json, the tag baseline, nor the target still refuses."""
    _git(repo, "checkout", "-q", "-b", "release")
    _write_version(repo, "3.12.0")
    _push_tag(repo, "v3.12.0")
    _write_version(repo, "3.5.0")
    monkeypatch.setattr(publish, "do_bump", lambda *_a, **_kw: True)
    with pytest.raises(SystemExit) as exc:
        publish.stage_bump(repo, "3.13.0", dry_run=True)
    assert exc.value.code == 1
