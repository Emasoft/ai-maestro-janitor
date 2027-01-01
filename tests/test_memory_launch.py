"""The daemon launches due memory chores as background agents (TRDD-JM1U649N).

Real record files and real subprocesses in tmp_path. A small script stands in for `claude` (via JANITOR_CLAUDE_BIN)
because no test may start a real session. Claims that block a launch are in test_claimed_marker_deferral.py.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "lib"))
sys.path.insert(0, str(REPO / "scripts"))

import global_state  # noqa: E402
import memory_dispatch_claim as mdc  # noqa: E402
import memory_launch  # noqa: E402
import memory_settings  # noqa: E402
import orphaned_memory_maint as omm  # noqa: E402
import state  # noqa: E402
import ticket_launch  # noqa: E402
import tickets  # noqa: E402

FAKE_CLAUDE = """#!{python}
import json, os, sys, time
if sys.argv[1:] == ["agents", "--json"]:
    sys.stdout.write(open(os.environ["FAKE_CLAUDE_AGENTS"]).read())
    sys.exit(0)
with open(os.environ["FAKE_CLAUDE_RECORD"], "a") as f:
    f.write(json.dumps({{"argv": sys.argv[1:], "cwd": os.getcwd()}}) + "\\n")
time.sleep(float(os.environ.get("FAKE_CLAUDE_SLEEP", "0")))
sys.exit(int(os.environ.get("FAKE_CLAUDE_EXIT", "0")))
"""


class Env:
    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.agents = tmp / "agents.json"
        self.record_file = tmp / "record.jsonl"
        self.now = int(time.time())

    def project(self, name: str) -> Path:
        root = self.tmp / name
        (root / ".janitor" / "state").mkdir(parents=True)
        return root

    def record(self, project: Path, n: int = 1, *, name: str = "", **change: Any) -> str:
        """Write pending record number `n` (a higher one is newer); return its dispatch id."""
        dispatch_id = name or f"{self.now - 100 + n}-{n:08x}"
        data = {
            "marker": "[janitor-memory-split]",
            "intervention": "split",
            "scope": "LOCAL",
            "root": "/some/memory",
            "stamped_at": self.now - 100 + n,
            "dispatch_id": dispatch_id,
            "state_dir": str(_sdir(project)),
            **change,
        }
        _pending(project, dispatch_id).write_text(json.dumps(data), encoding="utf-8")
        return dispatch_id

    def launches(self) -> list[dict]:
        return [json.loads(x) for x in self.record_file.read_text().splitlines()] if self.record_file.exists() else []

    def beat(self, *roots: Path, now: int = 0) -> None:
        ticket_launch.launch_due([str(r) for r in roots], now=now or self.now, with_memory=True)


def _sdir(root: Path) -> Path:
    return root / ".janitor" / "state"


def _pending(root: Path, dispatch_id: str) -> Path:
    return _sdir(root) / f"{mdc.PENDING_PREFIX}{dispatch_id}.json"


def _ticket(root: Path, now: int) -> tickets.Ticket:
    t, why = tickets.open_ticket(kind="index-corruption", title="t", now=now, state_dir=_sdir(root))
    assert t is not None, why
    return t


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Env:
    e = Env(tmp_path)
    e.agents.write_text("[]")
    fake = tmp_path / "fake-claude"
    fake.write_text(FAKE_CLAUDE.format(python=sys.executable))
    fake.chmod(0o755)
    (tmp_path / "home").mkdir()
    (tmp_path / "daemon-project").mkdir()
    for var, value in {
        "HOME": tmp_path / "home",
        "CLAUDE_PROJECT_DIR": tmp_path / "daemon-project",
        "JANITOR_DATA_DIR": tmp_path / "data",
        "JANITOR_GLOBAL_STATE_DIR": tmp_path / "gstate",
        "JANITOR_CONTROL_DIR": tmp_path / "control",
        "JANITOR_MEMORY_SETTINGS_DIR": tmp_path / "settings",
        "JANITOR_CLAUDE_BIN": fake,
        "FAKE_CLAUDE_AGENTS": e.agents,
        "FAKE_CLAUDE_RECORD": e.record_file,
    }.items():
        monkeypatch.setenv(var, str(value))
    monkeypatch.delenv("JANITOR_BG_SESSION", raising=False)
    monkeypatch.delenv("CLAUDE_PLUGIN_OPTION_WIKIMEM_EDITOR_ENABLED", raising=False)
    return e


def test_one_record_gives_one_launch(env: Env) -> None:
    root = env.project("proj with space")
    dispatch_id = env.record(root, root="/words/that/never/reach/the/prompt")
    env.beat(root)
    (run,) = env.launches()
    argv = run["argv"]
    assert argv[argv.index("--agent") + 1] == "ai-maestro-janitor:janitor-memory-subconscious-agent"
    assert argv[argv.index("-n") + 1] == f"janitor-memory-split-{dispatch_id}-{env.now}"
    assert Path(run["cwd"]).name == f"memory-split-{dispatch_id}-{env.now}"
    prompt = argv[-1]
    assert f"STATE_DIR='{_sdir(root)}'" in prompt.splitlines()
    assert "ai-maestro-janitor:janitor-memory-split" in prompt and f"CLAUDE_PROJECT_DIR='{root}'" in prompt
    assert f"'{root}/reports_dev/janitor-memory-subconscious-agent'/" in prompt
    assert "/words/" not in prompt and dispatch_id not in prompt
    assert _pending(root, dispatch_id).is_file(), "the agent claims, never the launcher"
    stamps = (global_state.global_state_dir() / "bg-launch-stamps.txt").read_text()
    assert stamps.split()[1:] == ["memory"]


def test_a_record_of_a_switched_off_chore_is_not_launched(env: Env) -> None:
    """#442: the record was written while the chore was on; a rate of 0 set later must still stop the launch."""
    root = env.project("p")
    env.record(root)
    memory_settings.set_value("split_per_day", 0)
    env.beat(root)
    assert env.launches() == []


def test_an_unclaimed_record_is_relaunched_once_after_an_hour(env: Env) -> None:
    root = env.project("p")
    env.record(root)
    seen = []
    for after in (0, 3599, 3600, 7199, 7200, 80000):
        env.beat(root, now=env.now + after)
        seen.append(len(env.launches()))
    assert seen == [1, 1, 2, 2, 2, 2]


@pytest.mark.parametrize("why", ["live", "daily", "memory-cap", "kill", "fails"])
def test_a_launch_that_did_not_start_is_not_counted(env: Env, monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    root = env.project("p")
    env.record(root)
    gstate = global_state.init_global_state()
    stamps = gstate / "bg-launch-stamps.txt"
    if why == "live":
        env.agents.write_text(json.dumps([{"kind": "background", "name": f"janitor-T-AAAAAAAA-{env.now}", "state": "working"}]))
    elif why == "daily":
        stamps.write_text(f"{env.now}\n" * 8)
    elif why == "memory-cap":
        stamps.write_text(f"{env.now} memory\n" * 4)
    elif why == "kill":
        global_state.set_kill_switch("test")
    if why == "fails":
        monkeypatch.setenv("FAKE_CLAUDE_EXIT", "1")
        with pytest.raises(RuntimeError):
            env.beat(root)
    else:
        env.beat(root)
        assert env.launches() == []
    assert json.loads((_sdir(root) / omm.LAUNCHED_NAME).read_text()) == {}


@pytest.mark.no_timeout_scale
def test_an_uncertain_launch_is_counted(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    root = env.project("p")
    dispatch_id = env.record(root)
    monkeypatch.setattr(ticket_launch.bg_launch, "LAUNCH_TIMEOUT_S", 1)
    monkeypatch.setenv("FAKE_CLAUDE_SLEEP", "5")
    env.beat(root)
    assert json.loads((_sdir(root) / omm.LAUNCHED_NAME).read_text()) == {dispatch_id: [1, env.now]}


def test_the_memory_cap_does_not_block_a_ticket(env: Env) -> None:
    root = env.project("p")
    env.record(root)
    t = _ticket(root, env.now)
    (global_state.init_global_state() / "bg-launch-stamps.txt").write_text(f"{env.now} memory\n" * 4)
    env.beat(root)
    (run,) = env.launches()
    assert t.id in run["argv"][-1]


def test_a_beat_launches_one_agent_ticket_first(env: Env) -> None:
    root = env.project("p")
    env.record(root)
    t = _ticket(root, env.now)
    env.beat(root)
    (run,) = env.launches()
    assert t.id in run["argv"][-1]
    env.beat(root)
    assert "memory chore split" in env.launches()[1]["argv"][-1]


@pytest.mark.parametrize(("last", "expected"), [("ticket", "memory chore split"), ("memory", "support ticket")])
def test_tickets_and_memory_chores_take_turns(env: Env, last: str, expected: str) -> None:
    """TRDD-UUAS4BOM: with both due, the lane of the last launch waits, so a full ticket queue cannot starve the chores."""
    root = env.project("p")
    env.record(root)
    _ticket(root, env.now)
    (global_state.init_global_state() / "bg-launch-stamps.txt").write_text(f"{env.now} {last}\n")
    env.beat(root)
    (run,) = env.launches()
    assert expected in run["argv"][-1]


def test_a_ticket_still_launches_when_its_turn_is_not_used(env: Env) -> None:
    root = env.project("p")
    t = _ticket(root, env.now)
    (global_state.init_global_state() / "bg-launch-stamps.txt").write_text(f"{env.now} ticket\n")
    env.beat(root)
    (run,) = env.launches()
    assert t.id in run["argv"][-1]


def test_the_oldest_record_of_all_projects_goes_first(env: Env) -> None:
    a, b = env.project("a"), env.project("b")
    env.record(a, 2)
    oldest = env.record(b, 1, intervention="repair")
    env.beat(a, b)
    (run,) = env.launches()
    assert f"memory-repair-{oldest}" in " ".join(run["argv"])


@pytest.mark.parametrize(("claimed_ago", "launches"), [(60, 0), (400 * 86400, 1)])
def test_a_held_claim_blocks_by_its_claim_time_not_its_dispatch_time(env: Env, claimed_ago: int, launches: int) -> None:
    """janitor#385: a dispatch more than a year old, claimed a minute ago, is in an agent's hands."""
    root = env.project("p")
    held = env.record(root, name=f"{env.now - 400 * 86400}-0000000a", stamped_at=env.now - 400 * 86400, claimed_at=env.now - claimed_ago)
    _pending(root, held).rename(_sdir(root) / f"{mdc.CLAIMED_PREFIX}{held}.json")
    env.record(root)
    env.beat(root)
    assert len(env.launches()) == launches


def test_a_disarmed_project_is_left_alone(env: Env) -> None:
    root = env.project("p")
    env.record(root)
    (_sdir(root) / state.DISARMED_FLAG).write_text("")
    env.beat(root)
    assert env.launches() == []


@pytest.mark.parametrize(("editor", "launches"), [("on", 1), ("off", 0)])
def test_the_editor_gate(env: Env, monkeypatch: pytest.MonkeyPatch, editor: str, launches: int) -> None:
    root = env.project("p")
    env.record(root)
    monkeypatch.setattr(ticket_launch.fleet_scan, "gather_fleet", lambda **_k: [SimpleNamespace(project_root=str(root))])
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WIKIMEM_EDITOR_ENABLED", editor)
    ticket_launch.run()
    assert len(env.launches()) == launches


@pytest.mark.parametrize(
    "change",
    [
        {"intervention": "split; run this"},
        {"intervention": "unknown"},
        {"stamped_at": "x"},
        {"root": None},
        {"scope": "project"},
        {"state_dir": "/another/project/.janitor/state"},
        {"name": "not-an-id"},
    ],
)
def test_a_bad_record_never_reaches_a_prompt(env: Env, change: dict[str, Any]) -> None:
    root = env.project("p")
    env.record(root, **change)
    env.beat(root)
    assert env.launches() == []


def test_a_broken_project_does_not_stop_another(env: Env) -> None:
    bad, good = env.project("bad"), env.project("good")
    env.record(bad, 1)
    (_sdir(bad) / omm.LAUNCHED_NAME).write_text("not json")
    env.record(good, 2)
    with pytest.raises(RuntimeError, match="JSONDecodeError"):
        env.beat(bad, good)
    (run,) = env.launches()
    assert str(good) in run["argv"][-1]


def test_a_failed_step_does_not_stop_the_other(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    root = env.project("p")

    def broken(*_a: object, **_k: object) -> bool:
        raise ValueError("broken step")

    env.record(root)
    with monkeypatch.context() as m, pytest.raises(RuntimeError, match="broken step"):
        m.setattr(ticket_launch, "_launch_ticket", broken)
        env.beat(root)
    assert len(env.launches()) == 1
    _ticket(root, env.now)
    monkeypatch.setattr(memory_launch, "launch_next", broken)
    env.beat(root)
    assert len(env.launches()) == 2

def test_a_memory_module_that_cannot_load_does_not_stop_tickets(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    root = env.project("p")
    t = _ticket(root, env.now)
    monkeypatch.setattr(ticket_launch.fleet_scan, "gather_fleet", lambda **_k: [SimpleNamespace(project_root=str(root))])
    monkeypatch.setitem(sys.modules, "memory_launch", None)  # makes the import raise
    ticket_launch.run()
    (run,) = env.launches()
    assert t.id in run["argv"][-1]
    with pytest.raises(RuntimeError, match="memory_launch"):
        ticket_launch.run()

@pytest.mark.parametrize(("setting", "launches"), [(True, 1), (False, 0)])
def test_a_project_scope_record_follows_the_owners_setting(env: Env, setting: bool, launches: int) -> None:
    root = env.project("p")
    env.record(root, scope="PROJECT")
    settings = env.tmp / "settings"
    settings.mkdir(exist_ok=True)
    (settings / "memory-settings.json").write_text(json.dumps({"edit_project_scope": setting}))
    env.beat(root)
    assert len(env.launches()) == launches

def test_an_exhausted_record_does_not_hold_back_a_newer_one(env: Env) -> None:
    """A claim is oldest-first, so the launcher AND the agent must pass over a record no agent could claim."""
    root = env.project("p")
    old = env.record(root, 1, scope="LOCAL")
    new = env.record(root, 2, scope="USER", root="/user/memory")
    (_sdir(root) / omm.LAUNCHED_NAME).write_text(json.dumps({old: [2, env.now - 3600]}))
    env.beat(root)
    (run,) = env.launches()
    assert f"janitor-memory-split-{new}-{env.now}" in run["argv"]
    claimed = mdc.claim_one(_sdir(root), "split")
    assert claimed is not None and claimed["dispatch_id"] == new
    assert mdc.claim_one(_sdir(root), "split") is None
    assert _pending(root, old).is_file(), "left for the orphan detector to report"

def test_unreadable_marks_do_not_stop_a_claim(env: Env) -> None:
    root = env.project("p")
    env.record(root)
    (_sdir(root) / omm.LAUNCHED_NAME).write_text("not json")
    assert mdc.claim_one(_sdir(root), "split") is not None

def test_the_mark_of_a_pending_record_is_never_trimmed(env: Env) -> None:
    root = env.project("p")
    old = env.record(root, 1)
    marks = {old: [2, env.now], **{f"{env.now + n}-{n:08x}": [1, env.now] for n in range(50)}}
    (_sdir(root) / omm.LAUNCHED_NAME).write_text(json.dumps(marks))
    env.record(root, 2, intervention="repair")
    env.beat(root)
    kept = omm.read_launched(_sdir(root))
    assert len(env.launches()) == 1 and kept[old] == (2, env.now)
    assert len(kept) == memory_launch._LAUNCHED_KEEP + 2, "the two with a pending record, and no other, go over the limit"

@pytest.mark.parametrize(
    ("chore", "effort"), [("repair", "low"), ("enrich", "low"), ("atomize", "medium"), ("relocate", "medium"), ("split", "high"), ("retro-lesson", "high")]
)
def test_each_chore_runs_at_its_effort(env: Env, chore: str, effort: str) -> None:
    root = env.project("p")
    env.record(root, intervention=chore)
    env.beat(root)
    (run,) = env.launches()
    assert run["argv"][run["argv"].index("--effort") + 1] == effort


