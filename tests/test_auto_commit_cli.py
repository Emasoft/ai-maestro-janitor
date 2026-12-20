"""Tests of the auto-commit switch CLI, its three skills and its two hook entry points
(scripts/auto_commit_cli.py, skills/janitor-auto-commit-*, scripts/hooks/on-stop.py and
on-session-end.py; TRDD-NK0MF1P1).

Each test runs the real script as a subprocess against a throwaway repo under tmp_path, with a
private HOME and a private settings store; nothing touches this repo.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import auto_commit as ac
import pytest
from exe_path import exe

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "scripts" / "auto_commit_cli.py"
ON_STOP = ROOT / "scripts" / "hooks" / "on-stop.py"
ON_SESSION_END = ROOT / "scripts" / "hooks" / "on-session-end.py"
SKILLS = ("janitor-auto-commit-on", "janitor-auto-commit-off", "janitor-auto-commit-status")
DATA_REL = Path(".claude") / "plugins" / "data" / "ai-maestro-janitor-ai-maestro-plugins"
pytestmark = pytest.mark.real_subprocess("git", os.path.basename(sys.executable))


class Box:
    """A throwaway repo plus the private HOME, store and environment the scripts run under."""

    def __init__(self, base: Path) -> None:
        self.home = base / "home"
        (self.home / DATA_REL).mkdir(parents=True)
        self.store = base / "store"
        self.repo = base / "repo"
        self.repo.mkdir()
        self.env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_PLUGIN_ROOT")}
        self.env.update({
            "HOME": str(self.home),
            "GIT_CONFIG_GLOBAL": str(self.home / ".gitconfig"),
            "GIT_CONFIG_NOSYSTEM": "1",
            ac.STORE_DIR_ENV: str(self.store),
            "CLAUDE_PROJECT_DIR": str(self.repo),
        })
        for args in (("init", "-q", "-b", "main"), ("config", "user.name", "Test"),
                     ("config", "user.email", "test" + "@" + "users.noreply.github.com"), ("config", "commit.gpgsign", "false")):
            self.git(*args)
        (self.repo / "a.txt").write_text("a\n", encoding="utf-8")
        (self.repo / ".gitignore").write_text(".janitor/\n", encoding="utf-8")
        self.git("add", "a.txt", ".gitignore")
        self.git("commit", "-qm", "init")

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([exe("git"), *args], cwd=self.repo, env=self.env, capture_output=True, text=True, check=True)

    def cli(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(CLI), *args], cwd=self.repo, env={**self.env, **env}, capture_output=True, text=True, check=False, timeout=120)

    def hook(self, script: Path, payload: object, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(script)], cwd=self.repo, env={**self.env, **env}, input=json.dumps(payload), capture_output=True, text=True, check=False, timeout=120)

    def log(self) -> str:
        path = self.repo / ".janitor" / "logs" / ac.LOG_NAME
        return path.read_text(encoding="utf-8") if path.exists() else ""


@pytest.fixture
def box(tmp_path: Path) -> Box:
    return Box(tmp_path)


def test_off_status_on_round_trip_names_who_when_and_why(box: Box) -> None:
    off = box.cli("off", "--reason", "pasting a fixture key", "--by", "worker-3", "--ttl", "30m")
    assert off.returncode == 0, off.stderr
    assert "PAUSED" in off.stdout and "paused by worker-3" in off.stdout and "pasting a fixture key" in off.stdout
    status = box.cli("status")
    assert status.returncode == 0
    first = status.stdout.splitlines()[0]
    assert "paused by worker-3 at " in first and " until " in first and "pasting a fixture key" in first
    on = box.cli("on", "--by", "worker-3")
    assert on.returncode == 0
    assert "Auto-commit: ON" in on.stdout and "cleared the pause by worker-3" in on.stdout
    assert box.cli("status").stdout.splitlines()[0].endswith(": ON")
    log = box.log()
    assert "paused by worker-3" in log and "switched on by worker-3" in log


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (("off", "--by", "x"), "--reason"),
        (("off", "--reason", "r", "--permanent", "--ttl", "1h"), "--permanent takes no --ttl"),
        (("off", "--reason", "r", "--ttl", "48h"), "a pause lasts 60 s to 86400 s"),
        (("off", "--reason", "r", "--ttl", "soon"), "cannot read the duration"),
        (("config", "set", "no_such_key", "1"), "unknown setting"),
        (("config", "set", "pause_max_ttl_s", "999999"), "at most 86400"),
    ],
)
def test_bad_input_exits_2_with_the_reason(box: Box, args: tuple[str, ...], error: str) -> None:
    result = box.cli(*args)
    assert result.returncode == 2
    assert error in result.stderr


def test_outside_a_git_repository_it_refuses(box: Box, tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    result = box.cli("off", "--reason", "r", "--root", str(plain))
    assert result.returncode == 2
    assert "is not inside a git repository" in result.stderr


def test_an_unsubstituted_session_placeholder_falls_back_and_session_end_clears_it(box: Box) -> None:
    off = box.cli("off", "--reason", "secret work", "--by", "main-agent", "--session", "${CLAUDE_SESSION_ID}", "--until-session-end", CLAUDE_CODE_SESSION_ID="S1")
    assert off.returncode == 0, off.stderr
    assert "or when its session ends" in off.stdout
    assert box.cli("session-end", "--session", "S2").stdout.strip() == "cleared 0 until-session-end pause(s)"
    assert box.cli("session-end", "--session", "S1").stdout.strip() == "cleared 1 until-session-end pause(s)"
    assert box.cli("status").stdout.splitlines()[0].endswith(": ON")


def test_permanent_opt_out_holds_until_on(box: Box) -> None:
    off = box.cli("off", "--reason", "vendored code", "--by", "owner", "--permanent")
    assert off.returncode == 0
    assert "OPTED OUT permanently" in off.stdout
    assert "opted out by owner" in box.cli("status").stdout
    assert "cleared the opt-out by owner" in box.cli("on").stdout


def test_config_set_get_list(box: Box) -> None:
    assert box.cli("config", "set", "protected_branches", "main,release").stdout.strip() == "set protected_branches = ['main', 'release']"
    assert box.cli("config", "get", "protected_branches").stdout.strip() == "protected_branches = ['main', 'release']"
    assert box.cli("config", "set", "protected_branches").stdout.strip() == "set protected_branches = [] (the default)"
    listing = box.cli("config", "list").stdout
    assert "enabled = True" in listing and "exclude_globs = ['design/*']" in listing


def test_off_waits_for_a_run_already_in_progress(box: Box) -> None:
    fd = os.open(str(box.repo / ".git" / "janitor-auto-commit.flock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        waited = box.cli("off", "--reason", "r", "--wait-s", "1")
        assert waited.returncode == 1
        assert "still running" in waited.stdout
        assert box.cli("off", "--reason", "r", "--no-wait").returncode == 0
        assert "A run is in progress now." in box.cli("status").stdout
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


# --------------------------------------------------------------------------- the hooks


def test_the_stop_hook_skips_while_a_subagent_may_still_be_writing(box: Box) -> None:
    payload = {"session_id": "S1", "hook_event_name": "Stop", "background_tasks": [{"type": "subagent", "agent_type": "cheap-worker", "id": "a1"}]}
    result = box.hook(ON_STOP, payload, CLAUDE_PLUGIN_ROOT=str(ROOT))
    assert result.returncode == 0
    assert result.stdout == ""
    assert "skipped: 1 background task(s) may still be writing: subagent cheap-worker" in box.log()


def test_the_stop_hook_honours_a_pause(box: Box) -> None:
    assert box.cli("off", "--reason", "no commits now", "--by", "main-agent").returncode == 0
    result = box.hook(ON_STOP, {"session_id": "S1", "background_tasks": []}, CLAUDE_PLUGIN_ROOT=str(ROOT))
    assert result.returncode == 0 and result.stdout == ""
    assert "skipped: paused by main-agent" in box.log()


def test_the_stop_hook_without_its_plugin_root_does_nothing(box: Box) -> None:
    result = box.hook(ON_STOP, {"session_id": "S1", "background_tasks": []})
    assert result.returncode == 0 and result.stdout == ""
    assert "CLAUDE_PLUGIN_ROOT unset" in result.stderr
    assert box.log() == ""


def test_the_session_end_hook_clears_only_this_sessions_pause(box: Box) -> None:
    off = box.cli("off", "--reason", "secret work", "--by", "main-agent", "--until-session-end", "--session", "S1")
    assert off.returncode == 0, off.stderr
    other = box.hook(ON_SESSION_END, {"session_id": "S2", "hook_event_name": "SessionEnd"})
    assert other.returncode == 0 and other.stdout == ""
    assert "paused by main-agent" in box.cli("status").stdout.splitlines()[0]
    mine = box.hook(ON_SESSION_END, {"session_id": "S1", "hook_event_name": "SessionEnd"})
    assert mine.returncode == 0 and mine.stdout == ""
    assert box.cli("status").stdout.splitlines()[0].endswith(": ON")
    assert "pause cleared: its session ended" in box.log()


@pytest.mark.real_subprocess("git", "bun", os.path.basename(sys.executable))
def test_cli_run_commits_through_the_real_shield(box: Box, tmp_path: Path) -> None:
    if shutil.which("bun") is None:
        pytest.skip("bun is not installed")
    scan_tmp = tmp_path / "scantmp"
    scan_tmp.mkdir()
    assert box.cli("config", "set", "quiet_window_s", "0").returncode == 0
    (box.repo / "a.txt").write_text("a changed\n", encoding="utf-8")
    result = box.cli("run", TMPDIR=str(scan_tmp))
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("committed "), result.stdout
    message = box.git("log", "-1", "--format=%B").stdout
    assert message.startswith(ac.SUBJECT) and message.rstrip().splitlines()[-1] == ac.TRAILER


# --------------------------------------------------------------------------- the skills


def _frontmatter_name(text: str) -> str:
    match = re.search(r"^name: (\S+)$", text.split("\n---", 1)[0], re.MULTILINE)
    return match.group(1) if match else ""


@pytest.mark.parametrize("skill", SKILLS)
def test_each_skill_calls_only_verbs_and_flags_the_cli_has(box: Box, skill: str) -> None:
    text = (ROOT / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
    assert _frontmatter_name(text) == skill
    assert "${CLAUDE_PLUGIN_ROOT}/scripts/auto_commit_cli.py" in text
    calls = re.findall(r'auto_commit_cli\.py"\s+([a-z-]+)((?:[^\n]|\\\n)*)', text)
    assert calls, f"{skill} never calls the CLI"
    for verb, rest in calls:
        helptext = box.cli(verb, "--help")
        assert helptext.returncode == 0, f"{skill}: verb {verb!r} does not exist"
        for flag in re.findall(r"--[a-z][a-z-]*", rest):
            assert flag in helptext.stdout, f"{skill}: {verb} has no {flag}"
