"""Launcher library for janitor background sessions (TRDD-JM1U649N, increment 2).

Real git repo and real subprocesses in tmp_path. A small script stands in for `claude` (via
JANITOR_CLAUDE_BIN) because no test may start a real Claude session (cost); it records argv, cwd
and JANITOR_BG_SESSION and prints canned `agents --json` output.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Literal

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "lib"))

import bg_launch  # noqa: E402
import global_state  # noqa: E402
import state  # noqa: E402
from exe_path import exe  # noqa: E402

FAKE_CLAUDE = """#!{python}
import json, os, sys
if sys.argv[1:] == ["agents", "--json"]:
    sys.stdout.write(open(os.environ["FAKE_CLAUDE_AGENTS"]).read())
    sys.exit(0)
import time
time.sleep(float(os.environ.get("FAKE_CLAUDE_SLEEP", "0")))
with open(os.environ["FAKE_CLAUDE_RECORD"], "w") as f:
    json.dump({{"argv": sys.argv[1:], "cwd": os.getcwd(), "bg": os.environ.get("JANITOR_BG_SESSION")}}, f)
if os.environ.get("FAKE_CLAUDE_LOCK"):
    import subprocess
    subprocess.run(["git", "worktree", "lock", "."], check=True)
sys.exit(int(os.environ.get("FAKE_CLAUDE_EXIT", "0")))
"""


def _git(repo: Path, *args: str) -> str:
    out = subprocess.run([exe("git"), "-C", str(repo), *args], capture_output=True, text=True, check=True)
    return out.stdout.strip()


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Sandbox: git repo with one commit, every janitor dir under tmp_path, fake claude binary."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "a.txt").write_text("one\n")
    _git(repo, "add", "a.txt")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "init")
    home = tmp_path / "home"
    home.mkdir()
    agents = tmp_path / "agents.json"
    agents.write_text("[]")
    record = tmp_path / "record.json"
    fake = tmp_path / "fake-claude"
    fake.write_text(FAKE_CLAUDE.format(python=sys.executable))
    fake.chmod(0o755)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("JANITOR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(tmp_path / "gstate"))
    monkeypatch.setenv("JANITOR_CONTROL_DIR", str(tmp_path / "control"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("JANITOR_CLAUDE_BIN", str(fake))
    monkeypatch.setenv("FAKE_CLAUDE_AGENTS", str(agents))
    monkeypatch.setenv("FAKE_CLAUDE_RECORD", str(record))
    monkeypatch.delenv("JANITOR_BG_SESSION", raising=False)
    return {"repo": repo, "agents": agents, "record": record}


def test_worktree_created_at_head_outside_repo(env: dict[str, Path]) -> None:
    """make_worktree checks out HEAD on branch janitor/<id> in a path outside the repo."""
    repo = env["repo"]
    wt = bg_launch.make_worktree(repo, "job1")
    assert wt == bg_launch.worktree_root(repo) / "job1"
    assert not wt.resolve().is_relative_to(repo.resolve())
    assert _git(wt, "rev-parse", "HEAD") == _git(repo, "rev-parse", "HEAD")
    assert _git(wt, "rev-parse", "--abbrev-ref", "HEAD") == "janitor/job1"


def test_existing_worktree_refused(env: dict[str, Path]) -> None:
    """A second make_worktree for the same job_id raises LaunchRefused."""
    bg_launch.make_worktree(env["repo"], "job1")
    with pytest.raises(bg_launch.LaunchRefused):
        bg_launch.make_worktree(env["repo"], "job1")


def test_bad_job_id_raises_value_error(env: dict[str, Path]) -> None:
    """A job_id outside ^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$ raises ValueError."""
    for bad in ["", "../x", "a/b", "-x", ".x", "a" * 65]:
        with pytest.raises(ValueError):
            bg_launch.make_worktree(env["repo"], bad)


def test_kill_switch_refuses_launch(env: dict[str, Path]) -> None:
    """launch refuses while the kill-switch is set and starts nothing."""
    global_state.set_kill_switch("test")
    with pytest.raises(bg_launch.LaunchRefused):
        bg_launch.launch(env["repo"], "a:b", "job1", "p", worktree=True)
    assert not env["record"].exists()
    assert not (bg_launch.worktree_root(env["repo"]) / "job1").exists()


def test_cap_refuses_while_sessions_are_live(env: dict[str, Path]) -> None:
    """Our live background sessions refuse a launch (the cap is one); finished, foreign, and non-background ones do not count."""
    # Any state outside {done, failed, stopped} counts as live, also one never observed.
    now = int(time.time())
    ours = [f"janitor-T-AAAAAAAA-{now}", f"janitor-memory-retro-lesson-{now}-0123abcd-{now}"]
    entries = [
        {"kind": "background", "name": ours[0], "state": "working"},
        {"kind": "background", "name": ours[1], "state": "x-unobserved"},
        {"kind": "background", "name": f"janitor-T-BBBBBBBB-{now}", "state": "done"},
        {"kind": "interactive", "name": f"janitor-T-CCCCCCCC-{now}", "state": "working"},
        {"kind": "background", "name": "janitor-a", "state": "working"},
        {"kind": "background", "name": "other", "state": "working"},
        {"kind": "background", "state": "working"},
    ]
    env["agents"].write_text(json.dumps(entries))
    assert bg_launch.live_sessions() == ours
    with pytest.raises(bg_launch.LaunchBlocked):
        bg_launch.launch(env["repo"], "a:b", "job1", "p", worktree=True)
    assert not env["record"].exists()
    env["agents"].write_text(json.dumps(entries[2:]))
    bg_launch.launch(env["repo"], "a:b", "job1", "p", worktree=True)


def test_a_session_waiting_for_a_person_does_not_hold_the_slot(env: dict[str, Path]) -> None:
    """TRDD-UUAS4BOM: nobody attends these sessions, so `blocked` is an end; its folder stays protected."""
    name = f"janitor-T-AAAAAAAA-{int(time.time())}"
    env["agents"].write_text(json.dumps([{"kind": "background", "name": name, "state": "blocked"}]))
    bg_launch.launch(env["repo"], "a:b", "job1", "p", worktree=True)
    assert env["record"].exists()
    assert bg_launch.live_sessions() == [name], "a person may still attach to it"


@pytest.mark.parametrize(
    ("newest_age_s", "ends", "blocked"),
    [
        (600, ("blocked", "blocked"), True),
        (600, ("failed", "blocked"), True),
        (600, ("failed", "done"), False),
        (3 * 3600 + 60, ("blocked", "blocked"), False),
    ],
)
def test_two_bad_ends_in_a_row_hold_the_slot_until_the_age_limit(
    env: dict[str, Path], newest_age_s: int, ends: tuple[str, str], blocked: bool
) -> None:
    """TRDD-UUAS4BOM: a lasting fault, such as an expired login, must not start a session at every beat."""
    now = int(time.time())
    rows = [("AAAAAAAA", newest_age_s, ends[0]), ("BBBBBBBB", newest_age_s + 900, ends[1])]
    env["agents"].write_text(json.dumps([{"kind": "background", "name": f"janitor-T-{k}-{now - age}", "state": s} for k, age, s in rows]))
    if blocked:
        with pytest.raises(bg_launch.LaunchBlocked):
            bg_launch.launch(env["repo"], "a:b", "job1", "p", worktree=True)
        return
    bg_launch.launch(env["repo"], "a:b", "job1", "p", worktree=True)
    assert env["record"].exists()


@pytest.mark.parametrize(("age_s", "holds"), [(3 * 3600 - 60, True), (3 * 3600 + 60, False)])
def test_a_session_over_three_hours_old_loses_the_slot(env: dict[str, Path], age_s: int, holds: bool) -> None:
    """A stuck session must not hold the one slot forever; it is logged and left running."""
    name = f"janitor-T-AAAAAAAA-{int(time.time()) - age_s}"
    env["agents"].write_text(json.dumps([{"kind": "background", "name": name, "state": "working"}]))
    if holds:
        with pytest.raises(bg_launch.LaunchBlocked):
            bg_launch.launch(env["repo"], "a:b", "job1", "p", worktree=True)
        return
    bg_launch.launch(env["repo"], "a:b", "job1", "p", worktree=True)
    assert name in (state.log_dir() / "daemon.log").read_text()
    assert bg_launch.live_sessions() == [name], "still running, so its folder is still in use"

@pytest.mark.parametrize(
    ("stamps", "ticket_ok", "memory_ok"),
    [
        (["ticket"] * 7, True, True),
        (["ticket"] * 8, False, False),
        (["ticket"] * 4 + ["memory"] * 4, False, False),
        (["memory"] * 4, True, False),
        (["ticket"] * 3 + ["memory"] * 3, True, True),
    ],
)
def test_memory_may_use_four_of_the_eight_daily_launches(env: dict[str, Path], stamps: list[str], ticket_ok: bool, memory_ok: bool) -> None:
    path = global_state.init_global_state() / "bg-launch-stamps.txt"
    text = "".join(f"{int(time.time())} {lane}\n" for lane in stamps)
    lanes: list[tuple[Literal["ticket", "memory"], bool]] = [("ticket", ticket_ok), ("memory", memory_ok)]
    for lane, ok in lanes:
        path.write_text(text)
        if ok:
            bg_launch.launch(env["repo"], "a:b", f"job-{lane}", "p", worktree=False, lane=lane)
            assert path.read_text().splitlines()[-1].endswith(f" {lane}")
        else:
            with pytest.raises(bg_launch.LaunchDeferred) as got:
                bg_launch.launch(env["repo"], "a:b", f"job-{lane}", "p", worktree=False, lane=lane)
            assert not isinstance(got.value, bg_launch.LaunchBlocked)


def test_failed_launch_leaves_no_worktree_or_branch(env: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """A fake claude exiting 1 leaves no worktree and no branch, and the same job_id can be retried."""
    monkeypatch.setenv("FAKE_CLAUDE_EXIT", "1")
    with pytest.raises(bg_launch.LaunchRefused):
        bg_launch.launch(env["repo"], "plug:agent", "job1", "do it", worktree=True)
    assert not (bg_launch.worktree_root(env["repo"]) / "job1").exists()
    assert _git(env["repo"], "branch", "--list", "janitor/*") == ""
    assert _git(env["repo"], "worktree", "list", "--porcelain").count("worktree ") == 1  # only the main checkout
    monkeypatch.setenv("FAKE_CLAUDE_EXIT", "0")
    bg_launch.launch(env["repo"], "plug:agent", "job1", "do it", worktree=True)


def test_failed_cleanup_is_reported_and_log_kept(env: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """If removing the failed worktree fails (it is locked), LaunchRefused names the exit code and the log is kept under a timestamped name."""
    monkeypatch.setenv("FAKE_CLAUDE_EXIT", "1")
    monkeypatch.setenv("FAKE_CLAUDE_LOCK", "1")
    with pytest.raises(bg_launch.LaunchRefused, match=r"exited 1; cleanup after failed launch failed"):
        bg_launch.launch(env["repo"], "plug:agent", "job1", "do it", worktree=True)
    kept = list((bg_launch.launchd_keepalive.data_dir() / "bg-launch-failed").glob("job1-*.log"))
    assert len(kept) == 1


# conftest scales subprocess timeouts for load; here the timeout IS the subject, so opt out.
@pytest.mark.no_timeout_scale
def test_timeout_keeps_worktree_and_raises(env: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """A claude that outlives the launch timeout leaves its worktree in place and raises LaunchRefused naming it."""
    monkeypatch.setattr(bg_launch, "LAUNCH_TIMEOUT_S", 1)
    monkeypatch.setenv("FAKE_CLAUDE_SLEEP", "5")
    wt = bg_launch.worktree_root(env["repo"]) / "job1"
    with pytest.raises(bg_launch.LaunchRefused, match=r"session state unknown.*" + str(wt)):
        bg_launch.launch(env["repo"], "plug:agent", "job1", "do it", worktree=True)
    assert wt.is_dir()
    assert _git(env["repo"], "branch", "--list", "janitor/job1") != ""


def test_missing_binary_discards_worktree(env: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """A claude binary that cannot be started discards the worktree and branch this call created."""
    # live_sessions also runs the binary; stubbed so the missing binary is first hit at the launch itself.
    monkeypatch.setattr(bg_launch, "live_sessions", lambda **_k: [])
    monkeypatch.setenv("JANITOR_CLAUDE_BIN", str(env["repo"].parent / "no-such-claude"))
    with pytest.raises(FileNotFoundError):
        bg_launch.launch(env["repo"], "plug:agent", "job1", "do it", worktree=True)
    assert not (bg_launch.worktree_root(env["repo"]) / "job1").exists()
    assert _git(env["repo"], "branch", "--list", "janitor/*") == ""


def test_launch_passes_exact_argv_cwd_and_env(env: dict[str, Path]) -> None:
    """A successful launch runs claude --bg --agent -n in the worktree with JANITOR_BG_SESSION=1, no -p."""
    result = bg_launch.launch(env["repo"], "plug:agent", "job1", "do it", worktree=True)
    rec = json.loads(env["record"].read_text())
    assert rec["argv"] == ["--bg", "--dangerously-skip-permissions", "--agent", "plug:agent", "-n", "janitor-job1", "do it"]
    assert "-p" not in rec["argv"]
    wt = bg_launch.worktree_root(env["repo"]) / "job1"
    assert Path(rec["cwd"]).resolve() == wt.resolve()
    assert rec["bg"] == "1"
    assert result == {"name": "janitor-job1", "cwd": str(wt), "returncode": 0}


def test_no_worktree_uses_scratch_dir(env: dict[str, Path]) -> None:
    """worktree=False runs in scratch_dir(job_id) and creates no worktree or branch."""
    bg_launch.launch(env["repo"], "plug:agent", "job2", "p", worktree=False)
    rec = json.loads(env["record"].read_text())
    assert Path(rec["cwd"]).resolve() == bg_launch.scratch_dir("job2").resolve()
    assert not bg_launch.worktree_root(env["repo"]).exists()
    assert _git(env["repo"], "branch", "--list", "janitor/*") == ""


def test_unparseable_agents_json_raises(env: dict[str, Path]) -> None:
    """Garbage from `claude agents --json` raises instead of reading as no live sessions."""
    env["agents"].write_text("not json")
    with pytest.raises(json.JSONDecodeError):
        bg_launch.live_sessions()
    with pytest.raises(json.JSONDecodeError):
        bg_launch.launch(env["repo"], "a:b", "job1", "p", worktree=False)


@pytest.mark.no_timeout_scale
def test_git_timeout_refuses_worktree(env: dict[str, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    """A git call that outlives _GIT_TIMEOUT_S makes make_worktree raise LaunchRefused saying it timed out."""
    monkeypatch.setattr(bg_launch, "_GIT_TIMEOUT_S", 0.001)
    with pytest.raises(bg_launch.LaunchRefused, match="timed out"):
        bg_launch.make_worktree(env["repo"], "job1")


def test_claude_bin_override_only_under_pytest(monkeypatch: pytest.MonkeyPatch) -> None:
    """JANITOR_CLAUDE_BIN is ignored outside pytest, so a user shell cannot redirect the launcher."""
    monkeypatch.delenv("PYTEST_CURRENT_TEST")
    monkeypatch.setenv("JANITOR_CLAUDE_BIN", "/nonexistent/not-claude")
    assert bg_launch._claude_bin() == "claude"


# ---------- git twig (TRDD-WC4CCTLO) ----------

# Stands in for git-twig: records its words, then fails, makes the branch and fails, or makes the worktree with stock git
# (and fails after that, for "late"). git starts it as `git-twig new --no-track -b BRANCH PATH START` in the repository.
FAKE_TWIG = """#!/bin/sh
printf '%s\\n' "$@" > "$FAKE_TWIG_RECORD"
case "$FAKE_TWIG_MODE" in
  fail) echo "git-twig: boom" >&2; exit 3 ;;
  branch) git branch "$4" "$6"; echo "fatal: half done" >&2; exit 3 ;;
esac
shift
git worktree add "$@" || exit 9
[ "$FAKE_TWIG_MODE" = late ] && { echo "fatal: late failure" >&2; exit 1; }
exit 0
"""


@pytest.fixture
def twig(env: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A fake git-twig first on PATH; returns the file its words are recorded in."""
    bin_dir = tmp_path / "twig-bin"
    bin_dir.mkdir()
    fake = bin_dir / "git-twig"
    fake.write_text(FAKE_TWIG)
    fake.chmod(0o755)
    record = tmp_path / "twig-record.txt"
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("FAKE_TWIG_RECORD", str(record))
    monkeypatch.delenv("CLAUDE_PLUGIN_OPTION_WORKTREE_TWIG_ENABLED", raising=False)
    monkeypatch.setattr(bg_launch, "_twig_fallback_logged", False)
    return record


def test_twig_makes_the_worktree_with_no_track_and_the_head_commit(env: dict[str, Path], twig: Path) -> None:
    """With git twig installed, make_worktree runs `git twig new --no-track -b janitor/<id> <path> <HEAD commit>`."""
    repo = env["repo"]
    wt = bg_launch.make_worktree(repo, "job1")
    head = _git(repo, "rev-parse", "HEAD")
    assert twig.read_text().splitlines() == ["new", "--no-track", "-b", "janitor/job1", str(wt), head]
    assert wt == bg_launch.worktree_root(repo) / "job1"
    assert _git(wt, "rev-parse", "--abbrev-ref", "HEAD") == "janitor/job1"
    assert _git(wt, "rev-parse", "HEAD") == head
    assert bg_launch._twig_fallback_logged is False


def test_stock_git_when_twig_is_not_installed(env: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No git-twig anywhere on PATH: stock git makes the worktree, and the daemon log says so once."""
    bin_dir = tmp_path / "git-only"
    bin_dir.mkdir()
    (bin_dir / "git").symlink_to(exe("git"))
    monkeypatch.setenv("PATH", f"{bin_dir}:/usr/bin:/bin")
    monkeypatch.setattr(bg_launch, "_twig_fallback_logged", False)
    logged: list[str] = []
    monkeypatch.setattr(bg_launch.state, "log_line", lambda name, message: logged.append(message))
    assert bg_launch.shutil.which("git-twig", path=os.pathsep.join(os.get_exec_path())) is None
    first = bg_launch.make_worktree(env["repo"], "job1")
    bg_launch.make_worktree(env["repo"], "job2")
    assert _git(first, "rev-parse", "--abbrev-ref", "HEAD") == "janitor/job1"
    assert len(logged) == 1 and "git twig is not installed" in logged[0]


@pytest.mark.parametrize("mode", ["fail", "branch"])
def test_stock_git_when_twig_fails_before_registering(env: dict[str, Path], twig: Path, monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    """A twig that fails before registering: the branch it made goes, stock git makes the worktree, the log says why."""
    monkeypatch.setenv("FAKE_TWIG_MODE", mode)
    logged: list[str] = []
    monkeypatch.setattr(bg_launch.state, "log_line", lambda name, message: logged.append(message))
    wt = bg_launch.make_worktree(env["repo"], "job1")
    assert twig.is_file()
    assert _git(wt, "rev-parse", "--abbrev-ref", "HEAD") == "janitor/job1"
    assert _git(wt, "rev-parse", "HEAD") == _git(env["repo"], "rev-parse", "HEAD")
    assert len(logged) == 1 and "git twig new failed" in logged[0]


def test_twig_failing_after_registering_leaves_the_worktree_and_raises(env: dict[str, Path], twig: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A twig that registered the worktree and then failed: nothing is retried into it or removed."""
    monkeypatch.setenv("FAKE_TWIG_MODE", "late")
    with pytest.raises(RuntimeError, match="after it began"):
        bg_launch.make_worktree(env["repo"], "job1")
    wt = bg_launch.worktree_root(env["repo"]) / "job1"
    assert wt.is_dir()
    assert _git(env["repo"], "rev-parse", "--verify", "--quiet", "refs/heads/janitor/job1")


def test_twig_not_used_when_the_setting_is_off(env: dict[str, Path], twig: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """worktree_twig_enabled=false: stock git, and twig is never started."""
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_TWIG_ENABLED", "false")
    wt = bg_launch.make_worktree(env["repo"], "job1")
    assert _git(wt, "rev-parse", "--abbrev-ref", "HEAD") == "janitor/job1"
    assert not twig.exists()
