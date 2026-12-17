"""Real-git, real-bun tests of the commit-time secret scan while a merge is in progress (issue #430).

A merge adds no line that is not already in a commit, so a flagged line that the merged-in parent already holds under the
same path is pre-existing. Each test runs the real script, the real scan.ts under real bun and real git in tmp_path; nothing
is mocked. Fake credentials are built at call time by `_fake_secrets.secret`, so no secret-shaped literal sits in this file.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from _fake_secrets import secret
from exe_path import exe

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "lib" / "staged_secret_scan.py"
DATA_REL = Path(".claude") / "plugins" / "data" / "ai-maestro-janitor-ai-maestro-plugins"
FLAGGED = secret("gh" + "p_", "mergefix-a", 36)
NEW_FLAGGED = secret("gh" + "p_", "mergefix-b", 36)
# The suite denies every real binary by default (tests/sandbox_guard.py); this file runs the real git, bun and python.
pytestmark = pytest.mark.real_subprocess("git", "bun", os.path.basename(sys.executable))


def _env(home: Path, tmp: Path) -> dict[str, str]:
    """Environment of a scan run: a private HOME (the DATA dir decides active or inert), a private TMPDIR, no inherited GIT_* repo vars."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["HOME"] = str(home)
    env["TMPDIR"] = str(tmp)
    env["GIT_CONFIG_GLOBAL"] = str(home / ".gitconfig")
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


class Repo:
    """One scratch repo plus the private HOME and TMPDIR a scan runs under."""

    def __init__(self, root: Path) -> None:
        self.home = root / "home"
        self.tmp = root / "scantmp"
        self.repo = root / "repo"
        for d in (self.home, self.tmp, self.repo):
            d.mkdir()
        (self.home / DATA_REL).mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test" + "@" + "users.noreply.github.com")
        self.git("config", "commit.gpgsign", "false")

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([exe("git"), *args], cwd=self.repo, env=_env(self.home, self.tmp), capture_output=True, text=True, check=True, timeout=60)

    def write(self, rel: str, text: str) -> None:
        (self.repo / rel).write_text(text, encoding="utf-8")

    def commit(self, rel: str, text: str, message: str) -> None:
        self.write(rel, text)
        self.git("add", rel)
        self.git("commit", "-q", "-m", message)

    def scan(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(SCRIPT)], cwd=self.repo, env=_env(self.home, self.tmp), capture_output=True, text=True, check=False, timeout=60)


def _merge_in_progress(r: Repo) -> None:
    """main and side diverge; side adds cfg.txt holding FLAGGED; `git merge --no-commit` of side is left in progress."""
    r.commit("base.txt", "base\n", "base")
    r.git("checkout", "-q", "-b", "side")
    r.commit("cfg.txt", f"token = {FLAGGED}\n", "side: add cfg")
    r.git("checkout", "-q", "main")
    r.commit("base.txt", "base\nmain\n", "main: change base")
    r.git("merge", "-q", "--no-commit", "--no-ff", "side")
    assert (r.repo / ".git" / "MERGE_HEAD").is_file()


def _publish_side(r: Repo) -> None:
    """Make the merged-in parent public: a remote-tracking ref at the side tip, as a fetch leaves it.

    WHY: only a parent reachable from a remote-tracking ref counts as public; a local branch or tag may hold an unscanned commit.
    """
    r.git("update-ref", "refs/remotes/origin/side", r.git("rev-parse", "side").stdout.strip())


def test_flagged_line_held_only_by_the_merged_in_parent_is_not_reported(tmp_path: Path) -> None:
    r = Repo(tmp_path)
    _merge_in_progress(r)
    _publish_side(r)
    assert r.scan().returncode == 0


def test_line_held_only_by_an_unpublished_parent_is_still_reported(tmp_path: Path) -> None:
    # WHY: a local side branch committed with no scan was never gated; the merge must not let its secret line through as pre-existing.
    r = Repo(tmp_path)
    _merge_in_progress(r)
    out = r.scan()
    assert out.returncode == 1
    assert "cfg.txt:1" in out.stdout


def test_line_held_only_by_a_parent_with_a_local_tag_is_still_reported(tmp_path: Path) -> None:
    # WHY: a local tag can sit on an unscanned commit, so it does not make the parent public.
    r = Repo(tmp_path)
    _merge_in_progress(r)
    r.git("tag", "side-tag", "side")
    out = r.scan()
    assert out.returncode == 1
    assert "cfg.txt:1" in out.stdout


def test_new_flagged_line_in_the_merge_resolution_is_still_reported(tmp_path: Path) -> None:
    r = Repo(tmp_path)
    _merge_in_progress(r)
    _publish_side(r)
    r.write("cfg.txt", f"token = {FLAGGED}\ntoken = {NEW_FLAGGED}\n")
    r.git("add", "cfg.txt")
    assert r.scan().returncode == 1


def test_without_a_merge_a_line_held_only_by_another_branch_is_still_reported(tmp_path: Path) -> None:
    r = Repo(tmp_path)
    r.commit("base.txt", "base\n", "base")
    r.git("checkout", "-q", "-b", "side")
    r.commit("cfg.txt", f"token = {FLAGGED}\n", "side: add cfg")
    r.git("checkout", "-q", "main")
    r.write("cfg.txt", f"token = {FLAGGED}\n")
    r.git("add", "cfg.txt")
    assert not (r.repo / ".git" / "MERGE_HEAD").exists()
    assert r.scan().returncode == 1


def test_unreadable_parent_blob_is_not_treated_as_pre_existing(tmp_path: Path) -> None:
    r = Repo(tmp_path)
    _merge_in_progress(r)
    _publish_side(r)
    # The staged blob differs from the parent blob, so FLAGGED survives only in the merged-in parent.
    r.write("cfg.txt", f"token = {FLAGGED}\nkeep = 1\n")
    r.git("add", "cfg.txt")
    parent_blob = r.git("rev-parse", "side:cfg.txt").stdout.strip()
    loose = r.repo / ".git" / "objects" / parent_blob[:2] / parent_blob[2:]
    assert loose.is_file()
    # git writes loose objects read-only (0444); make it writable before corrupting it.
    loose.chmod(0o644)
    loose.write_bytes(b"not a git object")
    assert r.scan().returncode == 1
