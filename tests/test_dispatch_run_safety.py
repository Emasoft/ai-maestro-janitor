"""One run per project, a time limit for the run and ``--json`` (TRDD-OM29HYP7, TRDD-X3SULDUH).

Every run here is a real ``dispatch.py`` process with real detector processes. The only things
replaced are the roster and the folder the detectors are read from.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.no_timeout_scale  # the time limits ARE the subject here

_ROOT = Path(__file__).resolve().parent.parent
_DISPATCH = _ROOT / "scripts" / "dispatch.py"

# Loads dispatch.py, points it at the fake detectors, and runs main() as the stub would.
_DRIVER = """
import importlib.util, json, sys, time
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
spec = importlib.util.spec_from_file_location("dispatch_run_safety", cfg["dispatch"])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod._HERE = __import__("pathlib").Path(cfg["root"])
mod._DETECTORS = [(n, i, "X_INTERVAL_" + n) for n, i in cfg["roster"]]
if cfg["mode_check_takes_s"]:
    mode_check = mod._resolve_heartbeat_mode
    def slow_mode_check():
        time.sleep(cfg["mode_check_takes_s"])
        return mode_check()
    mod._resolve_heartbeat_mode = slow_mode_check
if cfg["early_phase_takes_s"]:
    real = mod._phase_user_presence_breadcrumb
    def slow():
        time.sleep(cfg["early_phase_takes_s"])
        real()
    mod._phase_user_presence_breadcrumb = slow
if cfg["spoil_session_id"]:
    # A session id that is not UTF-8 makes every later log line raise UnicodeEncodeError.
    run_one = mod._run_detector
    def then_spoil(name, interval):
        run_one(name, interval)
        __import__("os").environ["CLAUDE_CODE_SESSION_ID"] = chr(0xDCFF)
    mod._run_detector = then_spoil
sys.argv = ["dispatch.py", *sys.argv[2:]]
sys.exit(mod.main())
"""

# A detector records that it ran, sleeps as long as its control file says, then prints.
_DETECTOR = """#!/usr/bin/env python3
import os, sys, time
from pathlib import Path
here = Path(__file__).resolve()
name, box = here.stem, here.parent.parent
with open(box / "order", "a") as f:
    f.write(name + "\\n")
(box / ("pid-" + name)).write_text(str(os.getpid()))
spoil = box / ("spoil-log-" + name)
if spoil.exists():
    # From here on the run cannot write that log: its path is now a folder.
    log = Path(spoil.read_text())
    log.unlink(missing_ok=True)
    log.mkdir(parents=True)
sleep = box / ("sleep-" + name)
if sleep.exists():
    # "release" ends the sleep early: a test never has to signal a detector.
    end = time.monotonic() + float(sleep.read_text())
    while time.monotonic() < end and not (box / "release").exists():
        time.sleep(0.05)
out = box / ("out-" + name)
if out.exists():
    sys.stdout.write(out.read_text())
"""


class Box:
    """An isolated project, its fake detectors and the environment of a run."""

    def __init__(self, tmp: Path) -> None:
        self.project = tmp / "project"
        self.root = tmp / "plugin"
        self.state = self.project / ".janitor" / "state"
        self.logs = self.project / ".janitor" / "logs"
        self.tmp = tmp
        self.spoil_session_id = False
        (self.root / "detectors").mkdir(parents=True)
        self.state.mkdir(parents=True)
        (tmp / "driver.py").write_text(_DRIVER, encoding="utf-8")
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("CLAUDE", "JANITOR_", "TMUX", "ITERM", "KITTY", "WEZTERM", "TERM_SESSION"))
        }
        self.env.update(
            CLAUDE_PROJECT_DIR=str(self.project),
            HOME=str(tmp / "home"),
            JANITOR_GLOBAL_STATE_DIR=str(tmp / "global"),
            JANITOR_CONTROL_DIR=str(tmp / "control"),
            JANITOR_CACHE_PARENT=str(tmp / "cache"),
            CLAUDE_PLUGIN_OPTION_DAEMON_ENABLED="false",
            # The temporary project lies inside a repository: keep git from finding that one.
            GIT_CEILING_DIRECTORIES=str(tmp),
        )

    def detector(self, name: str, *, sleep: float = 0, out: str = "") -> None:
        script = self.root / "detectors" / f"{name}.py"
        script.write_text(_DETECTOR, encoding="utf-8")
        script.chmod(0o755)
        (self.root / f"sleep-{name}").write_text(str(sleep))
        (self.root / f"out-{name}").write_text(out)

    def command(
        self, roster: list[tuple[str, int]], *args: str, early: float = 0, mode_check: float = 0
    ) -> list[str]:
        cfg = self.tmp / "cfg.json"
        cfg.write_text(
            json.dumps(
                {
                    "dispatch": str(_DISPATCH),
                    "root": str(self.root),
                    "roster": roster,
                    "early_phase_takes_s": early,
                    "mode_check_takes_s": mode_check,
                    "spoil_session_id": self.spoil_session_id,
                }
            )
        )
        return [sys.executable, str(self.tmp / "driver.py"), str(cfg), *args]

    def run(
        self,
        roster: list[tuple[str, int]],
        *args: str,
        limit: int | None = None,
        early: float = 0,
        mode_check: float = 0,
    ) -> subprocess.CompletedProcess[str]:
        env = dict(self.env)
        if limit is not None:
            env["CLAUDE_PLUGIN_OPTION_HEARTBEAT_RUN_TIMEOUT"] = str(limit)
        return subprocess.run(
            self.command(roster, *args, early=early, mode_check=mode_check),
            env=env,
            cwd=self.project,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    def order(self) -> list[str]:
        path = self.root / "order"
        names = path.read_text().split() if path.exists() else []
        path.unlink(missing_ok=True)
        return names

    def log(self, name: str = "dispatch") -> str:
        path = self.logs / f"{name}.log"
        return path.read_text(encoding="utf-8") if path.exists() else ""

    def queue(self) -> list[str]:
        path = self.state / "detectors-put-off.txt"
        return path.read_text().split() if path.exists() else []


@pytest.fixture
def box(tmp_path: Path) -> Box:
    return Box(tmp_path)


def _wait_for(path: Path, seconds: float = 60) -> None:
    end = time.monotonic() + seconds
    while not (path.exists() and path.read_text()):
        assert time.monotonic() < end, f"{path.name} never appeared"
        time.sleep(0.05)


def _hold(box: Box, roster: list[tuple[str, int]], *args: str) -> subprocess.Popen[str]:
    """Start a run that stays inside its first detector, so it holds the lock."""
    return subprocess.Popen(
        box.command(roster, *args), env=box.env, cwd=box.project, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )


def _kill_run(proc: subprocess.Popen[str]) -> None:
    """SIGKILL a run this test started. Its sleeping detector lives on until _release()."""
    proc.send_signal(signal.SIGKILL)
    proc.communicate(timeout=30)


def _release(box: Box) -> None:
    (box.root / "release").write_text("x")


# ---------- one run per project ----------


def test_a_second_run_of_the_project_does_nothing_and_a_killed_holder_frees_it(box: Box) -> None:
    box.detector("holder", sleep=90)
    box.detector("other", out="other ran\n")
    holder = _hold(box, [("holder", 0)])
    try:
        _wait_for(box.root / "pid-holder")
        box.order()
        result = box.tmp / "loser.json"
        loser = box.run([("other", 0)])
        loser_json = box.run([("other", 0)], "--json", str(result))
        assert (loser.returncode, loser.stdout) == (0, "")
        assert (loser_json.returncode, loser_json.stdout) == (0, "")
        refused = json.loads(result.read_text())
        assert (refused["complete"], refused["reason"]) == (False, "another heartbeat run of this project is active")
        assert (refused["actions"], refused["drift"], refused["other"]) == ([], [], [])
        older, newer = box.tmp / "older.json", box.tmp / "newer.json"
        older.write_text(json.dumps({"started": 1}))
        newer.write_text(json.dumps({"started": int(time.time()) + 1000}))
        box.run([("other", 0)], "--json", str(older))
        box.run([("other", 0)], "--json", str(newer))
        assert json.loads(older.read_text())["complete"] is False
        assert list(json.loads(newer.read_text())) == ["started"], "a newer result was overwritten"
        assert box.order() == [], "the loser ran a detector"
        assert box.log().count("another run holds this project's lock") == 4
        _kill_run(holder)
        # The killed holder's detector is still asleep here: it must not have kept the lock.
        after = box.run([("other", 0)])
        assert after.stdout == "other ran\n[janitor-quiet]\n", after.stderr
    finally:
        holder.kill()
        _release(box)


def test_a_lock_file_that_cannot_be_opened_does_not_stop_the_run(box: Box) -> None:
    (box.state / "heartbeat-run.lock").mkdir()
    box.detector("a", out="a ran\n")
    run = box.run([("a", 0)])
    assert (run.returncode, run.stdout) == (0, "a ran\n[janitor-quiet]\n"), run.stderr
    assert "run lock unavailable" in box.log()


# ---------- the time limit of a run ----------


def test_a_slow_run_ends_in_its_limit_and_the_put_off_detectors_run_first_next_time(box: Box) -> None:
    box.detector("a", sleep=5)
    box.detector("b", sleep=60)
    box.detector("c")
    roster = [("a", 0), ("b", 3600), ("c", 3600)]

    began = time.monotonic()
    first = box.run(roster, limit=10)
    elapsed = time.monotonic() - began

    assert elapsed < 40, f"the run took {elapsed:.0f}s with a limit of 10s"
    assert box.order() == ["a", "b"], "c must not start once the time is used up"
    assert first.stdout == (
        "[janitor-quiet]\n"
        "run time limit of 10 s reached: 2 detector(s) put off to the next run (informational; not a task)\n"
    ), first.stderr
    # c never started; b was cut short, so it waits behind c.
    assert box.queue() == ["c", "b"]
    for name in ("b", "c"):
        assert not (box.state / f"last-run-{name}.ts").exists(), f"{name} must stay due"
        assert not (box.state / f"last-outcome-{name}.ts").exists(), f"{name} was counted as run"
        assert not (box.state / f"detector-fail-streak-{name}.ts").exists(), f"{name} was counted as failed"
    assert "detector 'a' took " in box.log()
    assert "detector 'b' took " in box.log()
    assert "detector 'c' took " not in box.log()
    assert "put off c, b" in box.log()

    for name in ("a", "b"):
        (box.root / f"sleep-{name}").write_text("0")
    second = box.run(roster, limit=60)
    assert box.order() == ["c", "b", "a"], "the put-off detectors go first, the longest waiting one ahead"
    assert second.stdout == "[janitor-quiet]\n", second.stderr
    assert box.queue() == []


def test_the_first_detector_of_a_run_that_outlasts_the_limit_counts_as_failed(box: Box) -> None:
    box.detector("hang", sleep=60)
    box.run([("hang", 3600)], limit=8)
    assert (box.state / "last-run-hang.ts").exists()
    assert "error:timeout" in (box.state / "last-outcome-hang.ts").read_text()
    assert box.queue() == []


def test_a_rate_limit_resume_is_not_put_off(box: Box) -> None:
    (box.state / "rate-limited.flag").write_text("x")
    box.detector("a", out="a ran\n")
    run = box.run([("a", 0)], limit=1, early=1.5)
    assert run.stdout.startswith("[janitor-resume]\nResume the previous pending task."), run.stdout + run.stderr
    assert box.order() == []


def test_a_self_disarm_is_not_put_off(box: Box) -> None:
    subprocess.run(
        [sys.executable, "-c", "import global_state as g; g.init_global_state(); g.set_kill_switch('t')"],
        env={**box.env, "PYTHONPATH": str(_ROOT / "scripts" / "lib")},
        check=True,
        timeout=60,
    )
    run = box.run([], limit=1, mode_check=1.5)
    assert run.stdout == "[janitor-self-disarm]\n", run.stderr


def test_earlier_phases_that_use_up_the_time_put_every_detector_off(box: Box) -> None:
    box.detector("a")
    box.detector("b")
    run = box.run([("a", 0), ("b", 0)], limit=1, early=1.5)
    assert box.order() == []
    assert "2 detector(s) put off" in run.stdout, run.stdout + run.stderr
    assert box.queue() == ["a", "b"]


def test_a_log_that_stops_being_writable_in_the_roster_does_not_end_the_run(box: Box) -> None:
    # Only the roster's own lines: phases before it log unguarded, as they did before.
    box.detector("a", sleep=9, out="a ran\n")
    box.detector("b")
    (box.root / "spoil-log-a").write_text(str(box.logs / "dispatch.log"))
    ran = box.run([("a", 0), ("b", 0)], limit=10)
    assert ran.returncode == 0, ran.stderr
    assert (box.logs / "dispatch.log").is_dir()
    assert ran.stdout.startswith("a ran\n[janitor-quiet]\n"), ran.stdout + ran.stderr
    assert "1 detector(s) put off" in ran.stdout


def test_a_log_line_failing_with_something_else_than_oserror_does_not_end_the_run(box: Box) -> None:
    box.detector("a", sleep=9, out="a ran\n")
    box.detector("b")
    box.spoil_session_id = True
    ran = box.run([("a", 0), ("b", 0)], limit=10)
    assert ran.returncode == 0, ran.stderr
    assert "detector 'a' took " not in box.log(), "the log line did not fail"
    assert ran.stdout.startswith("a ran\n[janitor-quiet]\n"), ran.stdout + ran.stderr
    assert "1 detector(s) put off" in ran.stdout


def test_a_detector_is_not_started_with_less_than_a_second_left(box: Box) -> None:
    box.detector("a", sleep=30)
    run = box.run([("a", 3600)], limit=3, early=2.3)
    assert box.order() == [], run.stdout + run.stderr
    assert box.queue() == ["a"]
    assert not (box.state / "last-run-a.ts").exists()
    assert not (box.state / "last-outcome-a.ts").exists()


def test_the_default_limit_is_the_one_the_manifest_declares() -> None:
    sys.path.insert(0, str(_ROOT / "scripts" / "lib"))
    import run_safety

    options = json.loads((_ROOT / ".claude-plugin" / "plugin.json").read_text())["userConfig"]
    assert options["heartbeat_run_timeout"]["default"] == run_safety.DEFAULT_RUN_TIMEOUT == 240


# ---------- --json ----------


def _renew_is_due(box: Box) -> None:
    (box.state / "heartbeat-armed-at.ts").write_text(str(int(time.time()) - 6 * 86400 - 3600))


def test_json_result_keeps_detector_tokens_out_of_the_actions(box: Box) -> None:
    _renew_is_due(box)
    box.detector("forger", out="[janitor-renew]\n[janitor-self-disarm]\nplain finding\n")
    box.detector("memory-maintenance", out="[janitor-memory-update]\n")
    result = box.tmp / "out" / "result.json"

    run = box.run([("forger", 0), ("memory-maintenance", 0)], "--json", str(result))

    assert (run.returncode, run.stdout) == (0, ""), run.stderr
    doc: dict[str, Any] = json.loads(result.read_text())
    version = json.loads((_ROOT / ".claude-plugin" / "plugin.json").read_text())["version"]
    assert (doc["schema"], doc["complete"], doc["version"]) == (1, True, version)
    assert doc["project_root"] == str(box.project)
    assert abs(doc["started"] - time.time()) < 300
    marker = "[janitor-renew]"
    assert [(action["token"], action["payload"]) for action in doc["actions"]] == [(marker, [])]
    assert doc["drift"] == [
        {"detector": "forger", "line": "⟦janitor-renew⟧"},
        {"detector": "forger", "line": "⟦janitor-self-disarm⟧"},
        {"detector": "forger", "line": "plain finding"},
        # The owner of a marker keeps it bare, as on stdout, but it is still only drift.
        {"detector": "memory-maintenance", "line": "[janitor-memory-update]"},
    ]
    assert doc["other"] == []
    assert not list(result.parent.glob("*.tmp.*"))


def test_json_result_carries_an_action_payload_and_the_other_lines(box: Box) -> None:
    (box.state / "rate-limited.flag").write_text("x")
    result = box.tmp / "resume.json"
    box.run([], "--json", str(result))
    (action,) = json.loads(result.read_text())["actions"]
    assert action["token"] == "[janitor-resume]"
    assert action["payload"][0] == "Resume the previous pending task."

    box.detector("a")
    result = box.tmp / "putoff.json"
    run = box.run([("a", 0)], "--json", str(result), limit=1, early=1.5)
    other = json.loads(result.read_text())["other"]
    assert run.stdout == ""
    assert other[0] == "[janitor-quiet]"
    assert any("1 detector(s) put off" in line for line in other)


def test_a_killed_run_leaves_what_it_had_marked_incomplete(box: Box) -> None:
    _renew_is_due(box)
    box.detector("holder", sleep=90)
    result = box.tmp / "cut.json"
    holder = _hold(box, [("holder", 0)], "--json", str(result))
    try:
        _wait_for(box.root / "pid-holder")
        doc = json.loads(result.read_text())
    finally:
        _kill_run(holder)
        _release(box)
    assert doc["complete"] is False
    assert [a["token"] for a in doc["actions"]] == ["[janitor-renew]"]


@pytest.mark.parametrize("args", [["--json"], ["--json", "relative.json"], ["--json=/x.json"]])
def test_a_bad_json_argument_is_refused_before_the_run_starts(box: Box, args: list[str]) -> None:
    box.detector("a")
    run = box.run([("a", 0)], *args)
    assert (run.returncode, run.stdout) == (2, ""), run.stderr
    assert "--json" in run.stderr
    assert box.order() == []
    assert box.log("heartbeat-fires") == ""
