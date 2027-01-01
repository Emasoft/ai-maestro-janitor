"""A heartbeat fire answers at once; its chores run in a process of their own (TRDD-W6519LJV, owner order 2026-12-26).

Real processes: a small script plays dispatch.py, with a chores body that the test controls through a file.
"""

from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
DISPATCH = REPO / "scripts" / "dispatch.py"
SESSION = "11111111-2222-4333-8444-555555555555"

# `go` holds the lines the chores print; a line `sleep N` makes them slow, `die` ends them as a crash would.
PLAYED = """#!{python}
import os, pathlib, signal, sys, time
sys.path.insert(0, {lib!r})
import heartbeat_front as front

def whole() -> int:
    with open({ran!r}, "a") as f:
        f.write("x")
    for line in pathlib.Path({go!r}).read_text().splitlines():
        if line.startswith("sleep "):
            time.sleep(float(line[6:]))
        elif line == "die":
            sys.stdout.flush()
            os.kill(os.getpid(), signal.SIGKILL)
        else:
            print(line)
    return 0

front.CHORES_LIMIT_S = int(os.environ.get("LIMIT", "60"))
if sys.argv[1:] == ["--chores"]:
    sys.exit(front.chores(whole))
code = front.run(pathlib.Path(__file__))
print("WHOLE" if code is None else "", end="")
"""


class Fire:
    def __init__(self, tmp: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.go, self.ran, self.project = tmp / "go", tmp / "ran", tmp / "project"
        self.project.mkdir()
        self.script = tmp / "played.py"
        self.script.write_text(PLAYED.format(python=sys.executable, lib=str(REPO / "scripts" / "lib"), ran=str(self.ran), go=str(self.go)))
        self.script.chmod(0o755)
        monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(self.project))
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", SESSION)
        monkeypatch.setenv("JANITOR_CONTROL_DIR", str(tmp / "control"))
        monkeypatch.delenv("JANITOR_BG_SESSION", raising=False)
        self.state = self.project / ".janitor" / "state"

    def __call__(self, *chores: str) -> list[str]:
        self.go.write_text("\n".join(chores))
        done = subprocess.run([str(self.script)], capture_output=True, text=True, timeout=60, check=True)
        return done.stdout.splitlines()

    def folder(self, session: str = SESSION) -> Path:
        return self.state / "heartbeat" / session

    def settle(self, runs: int) -> None:
        """Wait until `runs` chores runs have begun and none holds the lock any more."""
        end = time.monotonic() + 30
        while time.monotonic() < end:
            if self.ran.exists() and len(self.ran.read_text()) >= runs:
                with open(self.folder() / "lock", "a") as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        return
                    except BlockingIOError:
                        pass
            time.sleep(0.05)
        raise AssertionError("the chores did not end")


@pytest.fixture
def fire(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Fire:
    return Fire(tmp_path, monkeypatch)


def test_slow_chores_do_not_delay_the_fire_and_start_only_once(fire: Fire) -> None:
    begin = time.monotonic()
    assert fire("sleep 8", "drift") == ["[janitor-quiet]"]
    assert fire("sleep 8", "drift") == ["[janitor-quiet]"]
    assert time.monotonic() - begin < 6, "two fires while the chores sleep 8 s"
    fire.settle(1)
    assert fire.ran.read_text() == "x", "the second fire started no second run"


def test_what_the_chores_found_comes_out_once_at_the_next_fire(fire: Fire) -> None:
    assert fire("[janitor-reload]", "a drift line") == ["[janitor-quiet]"]
    fire.settle(1)
    assert fire("[janitor-quiet]", "only drift") == ["[janitor-reload]", "a drift line"]
    fire.settle(2)
    assert fire("") == ["[janitor-quiet]", "only drift"]
    fire.settle(3)
    assert fire("") == ["[janitor-quiet]"]


def test_a_result_is_for_its_own_session(fire: Fire, monkeypatch: pytest.MonkeyPatch) -> None:
    fire("[janitor-renew]")
    fire.settle(1)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "another/../session")
    assert fire("") == ["[janitor-quiet]"]
    assert fire.folder("anothersession").is_dir(), "nothing but letters, digits and dashes reaches the path"
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", SESSION)
    assert fire("") == ["[janitor-renew]"]


def test_the_findings_of_an_ended_session_go_to_the_next_one(fire: Fire) -> None:
    for name, age_h in (("ended", 7), ("alive", 1)):
        folder = fire.folder(name)
        folder.mkdir(parents=True)
        (folder / "out-1.txt").write_text(f"[janitor-reload]\nfound by {name}\n")
        then = time.time() - age_h * 3600
        os.utime(folder / "out-1.txt", (then, then))
    assert fire("") == ["[janitor-quiet]", "found by ended"]
    assert (fire.folder("alive") / "out-1.txt").exists()


def test_killed_chores_deliver_nothing_and_do_not_block_the_next_run(fire: Fire) -> None:
    fire("half a result", "die")
    fire.settle(1)
    assert list(fire.folder().glob("run-*.tmp")), "the test needs the leftover of a killed run"
    assert fire("whole") == ["[janitor-quiet]"]
    fire.settle(2)
    assert fire("") == ["[janitor-quiet]", "whole"]
    fire.settle(3)
    assert not list(fire.folder().glob("run-*.tmp"))


def test_chores_over_their_limit_end_and_deliver_what_they_have(fire: Fire, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIMIT", "1")
    fire("found early", "sleep 25", "never reached")
    fire.settle(1)
    assert fire("") == ["[janitor-quiet]", "found early"]
    assert "ended after 1 s" in (fire.project / ".janitor" / "logs" / "dispatch.log").read_text()


def test_a_cleared_rate_limit_and_a_stop_are_done_in_the_same_fire(fire: Fire, tmp_path: Path) -> None:
    fire.state.mkdir(parents=True)
    flag = fire.state / "rate-limited.flag"
    flag.write_text("")
    assert fire("x") == ["WHOLE"]
    flag.unlink()
    (tmp_path / "control").mkdir()
    (tmp_path / "control" / "kill-switch.flag").write_text("")
    assert fire("x") == ["WHOLE"]
    assert not fire.ran.exists()


def test_cut_off_work_is_handed_over_once_and_alone(fire: Fire) -> None:
    fire.folder().mkdir(parents=True)
    (fire.folder() / "out-1.txt").write_text("a finding\n")
    (fire.folder() / "cut-off.txt").write_text("continue these\n- agent a1\n")
    assert fire("") == ["[janitor-resume]", "continue these", "- agent a1"]
    fire.settle(1)
    assert fire("") == ["[janitor-quiet]", "a finding"], "the findings waited, and the notice came once"


def test_a_background_session_of_the_janitor_does_nothing(fire: Fire, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JANITOR_BG_SESSION", "1")
    assert fire("x") == [] and not fire.ran.exists()


def test_the_real_dispatcher_answers_through_the_front(fire: Fire) -> None:
    """The lock is held, so the real chores do not start; the result file stands for a finished run."""
    fire.folder().mkdir(parents=True)
    (fire.folder() / "out-1.txt").write_text("[janitor-quiet]\nfrom the last run\n")
    with open(fire.folder() / "lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        done = subprocess.run([sys.executable, str(DISPATCH)], capture_output=True, text=True, timeout=60, check=True, env=dict(os.environ))
    assert done.stdout.splitlines() == ["[janitor-quiet]", "from the last run"]
    fires = (fire.project / ".janitor" / "logs" / "heartbeat-fires.log").read_text()
    assert fires.count("fire epoch=") == 1, "the daemon tells a dead heartbeat from a live one by this line"
