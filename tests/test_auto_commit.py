"""Tests of the janitor turn-end auto-commit library (scripts/lib/auto_commit.py, TRDD-NK0MF1P1).

Every test runs real git in a throwaway repo under tmp_path; nothing touches this repo. The secret
scan is a fake scanner script (it flags the text FAKE-SECRET) except in the one test marked for
real bun, which runs the shield's own staged_secret_scan.py. HOME is private, so the janitor is
"active" only where a test creates the DATA dir.
"""

from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import auto_commit as ac
import pytest
from _fake_secrets import secret
from exe_path import exe

DATA_REL = Path(".claude") / "plugins" / "data" / "ai-maestro-janitor-ai-maestro-plugins"
pytestmark = pytest.mark.real_subprocess("git", os.path.basename(sys.executable))

FAKE_SCANNER = r'''
import os, subprocess, sys
args = sys.argv[1:]
mode = os.environ.get("FAKE_SCAN_MODE", "")
log = os.environ.get("FAKE_SCAN_LOG", "")
if mode == "fail":
    print("BLOCKED: the secret scan could not run - test")
    sys.exit(2)
if mode == "inert":
    print("staged-secret-scan: inert - test")
    sys.exit(0)
def git(*a, env=None):
    return subprocess.run(["git", *a], capture_output=True, env=env)
if args[:1] == ["--message-file"]:
    text = open(args[1], encoding="utf-8").read()
    if log:
        open(log, "a").write("MSG\n")
    if os.environ.get("FAKE_SCAN_MOVE_HEAD"):
        plain = {k: v for k, v in os.environ.items() if k != "GIT_INDEX_FILE"}
        git("commit", "--allow-empty", "-qm", "external", env=plain)
    if "FAKE-SECRET" in text:
        print("BLOCKED: secret in the message\n  commit message:1  [fake-kind]")
        sys.exit(1)
    sys.exit(0)
names = [n.decode() for n in git("diff", "--cached", "--name-only", "-z", "HEAD").stdout.split(b"\0") if n]
if log:
    open(log, "a").write("INDEX " + os.environ.get("GIT_INDEX_FILE", "") + " " + ",".join(sorted(names)) + "\n")
hits = [n for n in names if b"FAKE-SECRET" in git("show", ":" + n).stdout]
if hits:
    print("BLOCKED: secret in what this commit would contain (file, line and kind only; the value is never printed):")
    for h in hits:
        print(f"  {h}:1  [fake-kind]")
    sys.exit(1)
print("clean")
'''


class Repo:
    """A throwaway repo on branch main: a.txt, b.txt, design/card.md and .gitignore committed."""

    def __init__(self, root: Path) -> None:
        self.root = root
        root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test" + "@" + "users.noreply.github.com")
        self.git("config", "commit.gpgsign", "false")
        for rel, text in (("a.txt", "a\n"), ("b.txt", "b\n"), ("design/card.md", "card\n"), (".gitignore", "*.log\n.janitor/\n")):
            self.write(rel, text)
        self.git("add", "a.txt", "b.txt", "design/card.md", ".gitignore")
        self.git("commit", "-qm", "init")

    def git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run([exe("git"), *args], cwd=self.root, capture_output=True, text=True, check=check)

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def head(self, rev: str = "HEAD") -> str:
        return self.git("rev-parse", rev).stdout.strip()

    def files(self, rev: str = "HEAD") -> set[str]:
        out = self.git("diff-tree", "-r", "--no-commit-id", "--name-only", "--no-renames", f"{rev}^", rev).stdout
        return {line for line in out.splitlines() if line}

    def message(self, rev: str = "HEAD") -> str:
        return self.git("log", "-1", "--format=%B", rev).stdout

    def staged(self) -> str:
        return self.git("diff", "--cached", "--name-only").stdout.strip()

    def log(self) -> str:
        path = self.root / ".janitor" / "logs" / ac.LOG_NAME
        return path.read_text(encoding="utf-8") if path.exists() else ""


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An active janitor (DATA dir in a private HOME), a private store, no host git config."""
    home = tmp_path / "home"
    (home / DATA_REL).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(home / ".gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    monkeypatch.delenv("FAKE_SCAN_MODE", raising=False)
    directory = tmp_path / "store"
    monkeypatch.setenv(ac.STORE_DIR_ENV, str(directory))
    ac.set_setting("quiet_window_s", 0)
    return directory


@pytest.fixture
def repo(tmp_path: Path, store: Path) -> Repo:
    return Repo(tmp_path / "repo")


@pytest.fixture
def scanner(tmp_path: Path) -> list[str]:
    script = tmp_path / "fake_scan.py"
    script.write_text(FAKE_SCANNER, encoding="utf-8")
    return [sys.executable, str(script)]


def run(repo: Repo, scanner: list[str], **kw: object) -> ac.Outcome:
    return ac.run_once(repo.root, scanner=scanner, **kw)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- the commit


def test_commits_tracked_changes_with_a_why_less_message_and_the_trailer(repo: Repo, scanner: list[str]) -> None:
    before = repo.head()
    repo.write("a.txt", "a changed\n")
    (repo.root / "b.txt").unlink()
    out = run(repo, scanner)
    assert out.status == "committed", out
    assert repo.head("HEAD^") == before
    assert repo.files() == {"a.txt", "b.txt"}
    message = repo.message()
    assert message.startswith(f"{ac.SUBJECT} (2 files)\n")
    assert "records what changed, not why" in message
    assert message.rstrip().splitlines()[-1] == ac.TRAILER
    # The person's index caught up: nothing shows as staged or modified any more.
    assert repo.git("status", "--porcelain").stdout == ""
    assert "committed" in repo.log()


def test_the_repo_hooks_run_for_the_checkpoint(repo: Repo, scanner: list[str]) -> None:
    hook = repo.root / ".git" / "hooks" / "pre-commit"
    hook.write_text('#!/bin/sh\necho ran >> "$(git rev-parse --git-dir)/hook-ran.log"\n', encoding="utf-8")
    hook.chmod(0o755)
    repo.write("a.txt", "a2\n")
    assert run(repo, scanner).status == "committed"
    assert (repo.root / ".git" / "hook-ran.log").exists(), "the commit skipped the repo's pre-commit hook"


def test_a_hook_refusal_is_logged_and_nothing_is_committed(repo: Repo, scanner: list[str]) -> None:
    hook = repo.root / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'pre-commit: refused for this test' >&2\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    before = repo.head()
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert "pre-commit: refused for this test" in out.reason
    assert repo.head() == before
    assert "skipped: the commit was refused: pre-commit: refused for this test" in repo.log()
    assert not (repo.root / ".git" / "janitor-auto-commit.journal").exists()


def test_a_hook_that_stages_another_file_gets_the_checkpoint_rolled_back(repo: Repo, scanner: list[str]) -> None:
    hook = repo.root / ".git" / "hooks" / "pre-commit"
    hook.write_text('#!/bin/sh\ntop="$(git rev-parse --show-toplevel)"\necho stray > "$top/stray.txt"\ngit add stray.txt\n', encoding="utf-8")
    hook.chmod(0o755)
    before = repo.head()
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert "a hook added files outside the checkpoint: stray.txt" in out.reason
    assert "rolled back" in out.reason
    assert repo.head() == before


def test_untracked_files_need_an_allow_glob_and_ignored_files_never_go_in(repo: Repo, scanner: list[str]) -> None:
    repo.write("new.txt", "new\n")
    repo.write("debug.log", "ignored\n")
    assert run(repo, scanner).status == "nothing"
    ac.set_setting("allow_new_globs", "*.txt,*.log")
    out = run(repo, scanner)
    assert out.status == "committed"
    assert set(out.files) == {"new.txt"}
    assert "debug.log" not in repo.git("ls-files").stdout


def test_the_design_folder_is_excluded_by_default(repo: Repo, scanner: list[str]) -> None:
    repo.write("design/card.md", "card changed\n")
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "committed"
    assert set(out.files) == {"a.txt"}
    assert "1 path(s) excluded by exclude_globs" in out.reason
    assert repo.git("status", "--porcelain", "design").stdout.strip() == "M design/card.md"


def test_a_file_removed_from_the_index_is_committed_as_removed_and_never_re_added(repo: Repo, scanner: list[str]) -> None:
    ac.set_setting("allow_new_globs", "*")
    repo.git("rm", "--cached", "-q", "b.txt")
    out = run(repo, scanner)
    assert out.status == "committed"
    assert set(out.files) == {"b.txt"}
    assert "b.txt" not in repo.git("ls-tree", "-r", "--name-only", "HEAD").stdout
    assert (repo.root / "b.txt").exists()
    assert "b.txt" not in repo.git("ls-files").stdout


def test_a_staged_rename_commits_both_sides(repo: Repo, scanner: list[str]) -> None:
    repo.git("mv", "b.txt", "c.txt")
    out = run(repo, scanner)
    assert out.status == "committed"
    assert set(out.files) == {"b.txt", "c.txt"}
    tree = repo.git("ls-tree", "-r", "--name-only", "HEAD").stdout.split()
    assert "c.txt" in tree and "b.txt" not in tree


def test_the_secret_shield_blocks_and_the_person_index_is_untouched(repo: Repo, scanner: list[str]) -> None:
    before = repo.head()
    repo.write("a.txt", "token FAKE-SECRET\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert "secret shield blocked the checkpoint: a.txt:1  [fake-kind]" in out.reason
    assert repo.head() == before
    assert repo.staged() == ""
    assert not (repo.root / ".git" / "janitor-auto-commit.index").exists()


@pytest.mark.parametrize(("mode", "expected"), [("fail", "could not run (exit 2)"), ("inert", "inert, so nothing was scanned")])
def test_a_scan_that_did_not_run_is_never_a_clean_scan(repo: Repo, scanner: list[str], monkeypatch: pytest.MonkeyPatch, mode: str, expected: str) -> None:
    monkeypatch.setenv("FAKE_SCAN_MODE", mode)
    before = repo.head()
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert expected in out.reason
    assert repo.head() == before


def test_the_scanner_reads_the_private_index_holding_exactly_the_checkpoint(repo: Repo, scanner: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    log = tmp_path / "scan.log"
    monkeypatch.setenv("FAKE_SCAN_LOG", str(log))
    repo.write("a.txt", "a2\n")
    repo.write("design/card.md", "excluded\n")
    assert run(repo, scanner).status == "committed"
    lines = log.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("INDEX ") and lines[0].endswith(" a.txt")
    assert lines[0].split()[1].endswith("janitor-auto-commit.index")
    assert lines[1] == "MSG"


def test_the_production_scanner_is_the_shields_own_staged_scan() -> None:
    assert ac.SCANNER_PATH.name == "staged_secret_scan.py"
    assert ac.SCANNER_PATH.is_file()


@pytest.mark.real_subprocess("git", "bun", os.path.basename(sys.executable))
def test_the_real_shield_blocks_a_secret_and_lets_a_clean_change_through(repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if shutil.which("bun") is None:
        pytest.skip("bun is not installed")
    scan_tmp = tmp_path / "scantmp"
    scan_tmp.mkdir()
    monkeypatch.setenv("TMPDIR", str(scan_tmp))
    before = repo.head()
    repo.write("a.txt", f"token = {secret('gh' + 'p_', 'nk0mf1p1-a', 36)}\n")
    out = ac.run_once(repo.root)
    assert out.status == "skipped", out
    assert "secret shield blocked" in out.reason
    assert repo.head() == before
    repo.write("a.txt", "a clean change\n")
    out = ac.run_once(repo.root)
    assert out.status == "committed", out


# --------------------------------------------------------------------------- the controls


@pytest.mark.parametrize("marker", ["MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG", "rebase-merge", "rebase-apply", "sequencer"])
def test_a_git_operation_in_progress_skips(repo: Repo, scanner: list[str], marker: str) -> None:
    path = repo.root / ".git" / marker
    if marker in ("rebase-merge", "rebase-apply", "sequencer"):
        path.mkdir()
    else:
        path.write_text(repo.head() + "\n", encoding="utf-8")
    before = repo.head()
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert f"a git operation is in progress ({marker})" in out.reason
    assert repo.head() == before


def test_a_real_merge_conflict_skips(repo: Repo, scanner: list[str]) -> None:
    repo.git("checkout", "-q", "-b", "other")
    repo.write("a.txt", "other side\n")
    repo.git("commit", "-qam", "other")
    repo.git("checkout", "-q", "main")
    repo.write("a.txt", "main side\n")
    repo.git("commit", "-qam", "main")
    assert repo.git("merge", "other", check=False).returncode != 0
    before = repo.head()
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert "MERGE_HEAD" in out.reason
    assert repo.head() == before


def test_an_index_lock_skips_and_is_left_alone(repo: Repo, scanner: list[str]) -> None:
    lock = repo.root / ".git" / "index.lock"
    lock.write_text("", encoding="utf-8")
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert "index.lock" in out.reason
    assert lock.exists()


def test_detached_head_skips(repo: Repo, scanner: list[str]) -> None:
    repo.git("checkout", "-q", "--detach")
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert out.reason == "detached HEAD"


def test_a_protected_branch_skips(repo: Repo, scanner: list[str]) -> None:
    ac.set_setting("protected_branches", "main,release")
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert "branch main is protected" in out.reason


def test_a_live_publish_lock_skips(repo: Repo, scanner: list[str]) -> None:
    lock = repo.root / ".janitor" / "state" / "publish-in-progress.json"
    lock.parent.mkdir(parents=True)
    lock.write_text(json.dumps({"pid": os.getpid(), "started": time.time()}), encoding="utf-8")
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert "publish.py" in out.reason


def test_another_run_holding_the_lock_skips(repo: Repo, scanner: list[str]) -> None:
    repo.write("a.txt", "a2\n")
    fd = os.open(str(repo.root / ".git" / "janitor-auto-commit.flock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert ac.run_in_progress(repo.root)
        out = run(repo, scanner)
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
    assert out.status == "skipped"
    assert out.reason == "another auto-commit run is in progress"
    assert not ac.run_in_progress(repo.root)


def test_too_many_files_skip(repo: Repo, scanner: list[str]) -> None:
    ac.set_setting("max_files", 1)
    repo.write("a.txt", "a2\n")
    repo.write("b.txt", "b2\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert "2 changed files exceed max_files 1" in out.reason


def test_a_file_written_seconds_ago_is_held_back(repo: Repo, scanner: list[str]) -> None:
    ac.set_setting("quiet_window_s", 60)
    path = repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "nothing"
    assert "held back 1: a.txt (modified" in out.reason
    old = time.time() - 120
    os.utime(path, (old, old))
    assert run(repo, scanner).status == "committed"


def test_the_turns_last_edit_is_committed_in_the_same_run_at_the_default_window(repo: Repo, scanner: list[str]) -> None:
    """No backdated mtime: a file written just before the run waits out the default 2 s window once
    and lands in this checkpoint instead of the next turn's."""
    ac.set_setting("quiet_window_s", None)
    assert ac.settings_of(ac.read_store())["quiet_window_s"] == 2
    repo.write("a.txt", "written right now\n")
    started = time.monotonic()
    out = run(repo, scanner)
    assert out.status == "committed", out
    assert set(out.files) == {"a.txt"}
    assert time.monotonic() - started >= 1.0


def test_a_new_file_over_the_size_cap_is_held_back(repo: Repo, scanner: list[str]) -> None:
    ac.set_setting("allow_new_globs", "*.bin")
    ac.set_setting("max_new_file_bytes", 10)
    repo.write("big.bin", "x" * 50)
    out = run(repo, scanner)
    assert out.status == "nothing"
    assert "big.bin (new file over 10 bytes)" in out.reason


def test_head_moving_while_the_checkpoint_is_prepared_skips(repo: Repo, scanner: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_SCAN_MOVE_HEAD", "1")
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert out.reason == "HEAD moved while the checkpoint was being prepared"
    assert repo.message().strip() == "external"


def test_head_moving_during_the_commit_rolls_the_checkpoint_back(repo: Repo, scanner: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    real_git = ac._git

    def racing_git(root: Path, *args: str, **kw: object) -> subprocess.CompletedProcess[bytes]:
        if args[:1] == ("commit",):
            real_git(root, "commit", "--allow-empty", "-qm", "landed meanwhile")
        return real_git(root, *args, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(ac, "_git", racing_git)
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert out.reason == "HEAD moved during the commit; the checkpoint was rolled back"
    assert repo.message().strip() == "landed meanwhile"


def test_a_crash_before_the_index_catch_up_is_finished_by_the_next_run(repo: Repo, scanner: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ac, "_catch_up", lambda root, paths, attempts=10: False)
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "committed"
    assert "the index catch-up is pending" in out.reason
    assert (repo.root / ".git" / "janitor-auto-commit.journal").exists()
    assert repo.staged() == "a.txt"  # the person's index still holds the old blob
    monkeypatch.undo()
    assert run(repo, scanner).status == "nothing"
    assert repo.staged() == ""
    assert not (repo.root / ".git" / "janitor-auto-commit.journal").exists()
    assert "recovered: finished the index catch-up" in repo.log()


def test_it_never_pushes(repo: Repo, scanner: list[str], tmp_path: Path) -> None:
    origin = tmp_path / "origin.git"
    subprocess.run([exe("git"), "init", "-q", "--bare", str(origin)], check=True, capture_output=True, cwd=tmp_path)
    repo.git("remote", "add", "origin", str(origin))
    repo.git("push", "-q", "-u", "origin", "main")
    pushed = repo.head()
    repo.write("a.txt", "a2\n")
    assert run(repo, scanner).status == "committed"
    remote = repo.git("ls-remote", "origin", "refs/heads/main").stdout.split()[0]
    assert remote == pushed != repo.head()


# --------------------------------------------------------------------------- the switch


def test_a_pause_blocks_until_its_ttl_and_says_who_when_and_why(repo: Repo, scanner: list[str]) -> None:
    t0 = time.time()
    ac.pause(repo.root, by="worker-7", reason="writing a credentials fixture", ttl_s=120, now=t0)
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner, now=t0 + 10)
    assert out.status == "skipped"
    assert "paused by worker-7" in out.reason
    assert "writing a credentials fixture" in out.reason
    assert run(repo, scanner, now=t0 + 121).status == "committed"


def test_a_pause_set_while_a_run_prepares_wins(repo: Repo, scanner: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    real_scan = ac._scan

    def scan_then_pause(root: Path, argv: list[str], index: Path, extra: tuple[str, ...] = ()) -> str | None:
        result = real_scan(root, argv, index, extra)
        if extra:
            ac.pause(root, by="main-agent", reason="late pause")
        return result

    monkeypatch.setattr(ac, "_scan", scan_then_pause)
    before = repo.head()
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped"
    assert "late pause" in out.reason and "set while the checkpoint was being prepared" in out.reason
    assert repo.head() == before


def test_an_until_session_end_pause_ends_with_its_own_session_only(repo: Repo, scanner: list[str]) -> None:
    record = ac.pause(repo.root, by="main-agent", reason="secret work", session="S1", until_session_end=True)
    assert record["until"] - record["at"] == ac.HARD_MAX_TTL_S
    assert ac.end_session("S2") == []
    repo.write("a.txt", "a2\n")
    assert run(repo, scanner).status == "skipped"
    assert ac.end_session("S1") == [ac.repo_key(repo.root)]
    assert run(repo, scanner).status == "committed"


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"reason": "  "}, "a reason is required"),
        ({"reason": "x", "ttl_s": 30}, "a pause lasts 60 s"),
        ({"reason": "x", "ttl_s": ac.HARD_MAX_TTL_S + 1}, "a pause lasts 60 s"),
        ({"reason": "x", "until_session_end": True}, "needs the session id"),
    ],
)
def test_a_pause_always_has_a_reason_and_an_end(repo: Repo, kwargs: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        ac.pause(repo.root, by="x", **kwargs)  # type: ignore[arg-type]


def test_the_ttl_settings_can_never_exceed_24_hours() -> None:
    with pytest.raises(ValueError, match="at most 86400"):
        ac.coerce_setting("pause_max_ttl_s", ac.HARD_MAX_TTL_S + 1)
    assert ac.parse_ttl("2h") == 7200 and ac.parse_ttl("30m") == 1800 and ac.parse_ttl("90") == 90


def test_the_opt_out_and_the_repo_marker_file_both_hold_until_cleared(repo: Repo, scanner: list[str]) -> None:
    ac.opt_out(repo.root, by="owner", reason="vendored repo")
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped" and "opted out by owner" in out.reason
    cleared = ac.resume(repo.root)
    assert cleared["opt_out"]["by"] == "owner"
    (repo.root / ac.OPT_OUT_FILE).write_text("", encoding="utf-8")
    out = run(repo, scanner)
    assert out.status == "skipped" and ac.OPT_OUT_FILE in out.reason
    (repo.root / ac.OPT_OUT_FILE).unlink()
    assert run(repo, scanner).status == "committed"


def test_the_machine_wide_switch(repo: Repo, scanner: list[str]) -> None:
    ac.set_setting("enabled", "off")
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped" and "disabled machine-wide" in out.reason
    ac.set_setting("enabled", None)
    assert run(repo, scanner).status == "committed"


def test_a_corrupt_store_skips_until_a_switch_rewrites_it(repo: Repo, scanner: list[str], store: Path) -> None:
    (store / ac.STORE_NAME).write_text("{not json", encoding="utf-8")
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped" and "settings store unreadable" in out.reason
    ac.resume(repo.root)
    ac.set_setting("quiet_window_s", 0)
    assert run(repo, scanner).status == "committed"


def test_an_inactive_janitor_does_nothing_and_writes_nothing(repo: Repo, scanner: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "empty-home"))
    repo.write("a.txt", "a2\n")
    out = run(repo, scanner)
    assert out.status == "skipped" and not out.logged
    assert not (repo.root / ".janitor").exists()


def test_status_names_who_paused_when_why_and_warns_about_a_second_committer(repo: Repo, scanner: list[str]) -> None:
    ac.pause(repo.root, by="main-agent", reason="rotating keys")
    settings = Path(os.environ["HOME"]) / ".claude" / "settings.json"
    settings.parent.mkdir(parents=True, exist_ok=True)
    settings.write_text(json.dumps({"enabledPlugins": {"autocommit@claude-autocommit": True}}), encoding="utf-8")
    repo.write("a.txt", "a2\n")
    run(repo, scanner)
    lines = ac.status_lines(repo.root)
    assert "paused by main-agent at " in lines[0] and "rotating keys" in lines[0]
    assert any("autocommit@claude-autocommit is enabled too" in ln for ln in lines)
    assert any("skipped: paused by main-agent" in ln for ln in lines)


def _enable(path: Path, plugin: str, on: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"enabledPlugins": {plugin: on}}), encoding="utf-8")


def test_status_says_the_hooks_do_not_run_for_the_known_hookless_plugin_only(repo: Repo) -> None:
    user = Path(os.environ["HOME"]) / ".claude" / "settings.json"
    _enable(user, "autocommit@elsewhere", True)
    assert not any(ac.HOOKLESS_NOTE in ln for ln in ac.status_lines(repo.root))
    _enable(user, "autocommit@claude-autocommit", True)
    assert any(ac.HOOKLESS_NOTE in ln for ln in ac.status_lines(repo.root))


def test_status_does_not_warn_about_a_second_committer_in_an_opted_out_repo(repo: Repo) -> None:
    _enable(Path(os.environ["HOME"]) / ".claude" / "settings.json", "autocommit@claude-autocommit", True)
    repo.write(".no-auto-commit", "")
    lines = ac.status_lines(repo.root)
    assert not any("is enabled too" in ln or ac.HOOKLESS_NOTE in ln for ln in lines)


def test_a_local_off_switch_beats_a_user_wide_second_committer(repo: Repo) -> None:
    """janitor#460: user, then project, then local settings; the later one wins."""
    _enable(Path(os.environ["HOME"]) / ".claude" / "settings.json", "autocommit@claude-autocommit", True)
    _enable(repo.root / ".claude" / "settings.local.json", "autocommit@claude-autocommit", False)
    assert ac.other_autocommitters(repo.root) == []


# --------------------------------------------------------------------------- the Stop hook side


class Spawned:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, argv: list[str], env: dict[str, str], log_path: Path) -> None:
        self.calls.append(argv)


def _payload(**extra: object) -> str:
    return json.dumps({"session_id": "S1", "hook_event_name": "Stop", **extra})


def test_on_stop_starts_the_worker_for_the_project_repo(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(repo.root))
    spawned = Spawned()
    out = ac.on_stop(_payload(background_tasks=[{"type": "monitor", "id": "m1"}, {"type": "shell", "command": "tail -f x.log"}]), spawn=spawned)
    assert out.status == "launched"
    argv = spawned.calls[0]
    assert argv[argv.index(str(ac.CLI_PATH)) + 1] == "run"
    assert argv[argv.index("--root") + 1] == str(repo.root)
    assert argv[argv.index("--session") + 1] == "S1"


@pytest.mark.parametrize(
    "task",
    [
        {"type": "subagent", "agent_type": "cheap-worker", "id": "a1"},
        {"type": "workflow", "name": "swarm"},
        {"type": "teammate", "id": "t1"},
        {"type": "shell", "command": "cd x && git commit -m y"},
        {"type": "shell", "command": "uv run scripts/publish.py --patch"},
    ],
)
def test_on_stop_skips_while_a_writer_may_still_be_writing(repo: Repo, monkeypatch: pytest.MonkeyPatch, task: dict[str, str]) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(repo.root))
    spawned = Spawned()
    out = ac.on_stop(_payload(background_tasks=[task]), spawn=spawned)
    assert out.status == "skipped" and "may still be writing" in out.reason
    assert spawned.calls == []
    assert "background task(s) may still be writing" in repo.log()


@pytest.mark.parametrize(
    ("owner", "age_s", "status"),
    [("subagents/agent-a1.jsonl", 0, "skipped"), ("subagents/agent-a1.jsonl", 3 * 3600, "launched"), ("", 0, "launched")],
    ids=["subagent-shell", "leftover-shell", "main-session-shell"],
)
def test_on_stop_waits_for_a_subagent_paused_on_its_own_shell(
    repo: Repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, owner: str, age_s: int, status: str
) -> None:
    """janitor#459: the task list holds only the test shell, so the checkpoint took the subagent's half-done edits."""
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(repo.root))
    main = tmp_path / "session" / "S1.jsonl"
    (main.parent / "S1" / "subagents").mkdir(parents=True)
    main.write_text("{}\n", encoding="utf-8")
    # The compact form Claude Code writes; another subagent only quotes the id, which must not make it the owner.
    row = json.dumps({"toolUseResult": {"stdout": "", "backgroundTaskId": "b1"}}, separators=(",", ":"))
    (main.parent / "S1" / "subagents" / "agent-other.jsonl").write_text(json.dumps({"text": row}) + "\n", encoding="utf-8")
    holder = main.parent / "S1" / owner if owner else main
    holder.write_text(row + "\n", encoding="utf-8")
    stamp = time.time() - age_s
    os.utime(holder, (stamp, stamp))
    spawned = Spawned()
    task = {"type": "shell", "id": "b1", "command": "uv run pytest tests/test_x.py"}
    out = ac.on_stop(_payload(transcript_path=str(main), background_tasks=[task]), spawn=spawned)
    assert out.status == status, out.reason
    assert len(spawned.calls) == (status == "launched")
    if status == "skipped":
        assert "agent-a1" in out.reason and "agent-other" not in out.reason


def test_on_stop_without_a_task_list_falls_back_to_the_pending_agents(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(repo.root))
    spawned = Spawned()
    assert ac.on_stop(_payload(), spawn=spawned).status == "launched"
    monkeypatch.setattr(ac, "live_pending_agents", lambda project, now, window: ["cheap-worker"])
    out = ac.on_stop(_payload(), spawn=spawned)
    assert out.status == "skipped" and "1 agent(s) may still be writing: cheap-worker" in out.reason
    assert len(spawned.calls) == 1


def test_on_stop_honours_the_pause(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(repo.root))
    ac.pause(repo.root, by="main-agent", reason="no commits now")
    spawned = Spawned()
    out = ac.on_stop(_payload(background_tasks=[]), spawn=spawned)
    assert out.status == "skipped" and "no commits now" in out.reason
    assert spawned.calls == []


def test_on_stop_outside_a_repo_never_creates_a_folder(tmp_path: Path, store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gone = tmp_path / "missing" / "project"
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(gone))
    out = ac.on_stop(_payload(background_tasks=[]), spawn=Spawned())
    assert out.status == "skipped" and not out.logged
    assert not gone.exists()


def test_on_stop_tolerates_a_broken_payload(repo: Repo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(repo.root))
    assert ac.on_stop("not json", spawn=Spawned()).status == "launched"


# --------------------------------------------------------------------------- pure helpers


def test_parse_porcelain_reads_renames_and_odd_names() -> None:
    raw = b"R  new name.txt\0old.txt\0 M a.txt\0?? x\nl.txt\0"
    assert ac.parse_porcelain(raw) == [("R ", "new name.txt", "old.txt"), (" M", "a.txt", None), ("??", "x\nl.txt", None)]


def test_the_message_lists_at_most_twenty_files_and_keeps_paths_on_one_line() -> None:
    paths = [f"f{i}.txt" for i in range(25)] + ["bad\nname"]
    message = ac.build_message(paths)
    assert message.splitlines()[0] == f"{ac.SUBJECT} (26 files)"
    assert "- ... and 6 more" in message
    assert message.rstrip().splitlines()[-1] == ac.TRAILER
    assert ac.build_message(["bad\nname"]).count("\n- ") == 1
