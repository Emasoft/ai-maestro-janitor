"""The daemon launches due support tickets as background agents (TRDD-JM1U649N).

Real ticket files, real git repos and real subprocesses in tmp_path. A small script stands in for `claude`
(via JANITOR_CLAUDE_BIN) because no test may start a real session; it appends argv and cwd to a record file.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "lib"))
sys.path.insert(0, str(REPO / "scripts"))

import bg_launch  # noqa: E402
import daemon  # noqa: E402
import global_state  # noqa: E402
import state  # noqa: E402
import ticket_launch  # noqa: E402
import ticket_proposal  # noqa: E402
import tickets  # noqa: E402
from exe_path import exe  # noqa: E402

TITLE = "a title that must never reach the prompt"

FAKE_CLAUDE = """#!{python}
import json, os, sys, time
if sys.argv[1:] == ["agents", "--json"]:
    time.sleep(float(os.environ.get("FAKE_AGENTS_SLEEP", "0")))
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
        self.record = tmp / "record.jsonl"
        self.now = int(time.time())

    def project(self, name: str) -> Path:
        root = self.tmp / name
        (root / ".janitor" / "state").mkdir(parents=True)
        for args in (("init", "-q"), ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "init")):
            subprocess.run([exe("git"), "-C", str(root), *args], check=True, capture_output=True)
        return root

    def launches(self) -> list[dict]:
        return [json.loads(x) for x in self.record.read_text().splitlines()] if self.record.exists() else []

    def beat(self, *roots: Path, now: int = 0) -> None:
        ticket_launch.launch_due([str(r) for r in roots], now=now or self.now)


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
        "JANITOR_CLAUDE_BIN": fake,
        "FAKE_CLAUDE_AGENTS": e.agents,
        "FAKE_CLAUDE_RECORD": e.record,
    }.items():
        monkeypatch.setenv(var, str(value))
    monkeypatch.delenv("JANITOR_BG_SESSION", raising=False)
    return e


def _sdir(root: Path) -> Path:
    return root / ".janitor" / "state"


def _open(root: Path, *, kind: str = "index-corruption", now: int, **kw: Any) -> tickets.Ticket:
    t, why = tickets.open_ticket(kind=kind, title=TITLE, now=now, state_dir=_sdir(root), **kw)
    assert t is not None, why
    return t


def _load(t: tickets.Ticket, root: Path) -> tickets.Ticket:
    got = tickets.load(t.id, _sdir(root))
    assert got is not None
    return got


def _needs_human(root: Path, *, now: int, **kw: Any) -> tickets.Ticket:
    t = _open(root, now=now, **kw)
    t.status = tickets.NEEDS_HUMAN
    t.attempts = t.max_attempts
    tickets.save(t, _sdir(root))
    return t


def test_one_due_ticket_is_launched_once(env: Env) -> None:
    """One launch, with the qualified agent and a prompt that names the id and root but none of the ticket's own words."""
    root = env.project("proj with space")
    t = _open(root, now=env.now, detail="detail words")
    env.beat(root)
    env.beat(root)
    (run,) = env.launches()
    argv = run["argv"]
    assert "--bg" in argv and "--dangerously-skip-permissions" in argv
    assert argv[argv.index("--agent") + 1] == "ai-maestro-janitor:janitor-repair-agent"
    prompt = argv[-1]
    assert t.id in prompt and f"CLAUDE_PROJECT_DIR='{root}'" in prompt
    assert TITLE not in prompt and "detail words" not in prompt
    got = _load(t, root)
    assert got.status == tickets.DISPATCHED and got.attempts == 0
    assert tickets.read_ledger(_sdir(root)) == [env.now]
    assert not tickets.tickets_dir().exists(), "the daemon's own project must not be touched"


@pytest.mark.no_timeout_scale
@pytest.mark.parametrize("why", ["live", "daily", "kill", "slow-listing"])
def test_a_deferred_launch_costs_the_ticket_nothing(env: Env, monkeypatch: pytest.MonkeyPatch, why: str) -> None:
    root = env.project("p")
    t = _open(root, now=env.now)
    gstate = global_state.init_global_state()
    if why == "live":
        env.agents.write_text(json.dumps([{"kind": "background", "name": f"janitor-T-AAAAAAAA-{env.now}", "state": "working"}]))
    elif why == "daily":
        (gstate / "bg-launch-stamps.txt").write_text(f"{env.now}\n" * 8)
    elif why == "kill":
        global_state.set_kill_switch("test")
    else:
        monkeypatch.setattr(bg_launch, "_AGENTS_TIMEOUT_S", 0.2)
        monkeypatch.setenv("FAKE_AGENTS_SLEEP", "3")
    env.beat(root)
    got = _load(t, root)
    assert (got.status, got.attempts, got.not_before, got.dispatched_at) == (tickets.OPEN, 0, 0, 0)
    assert env.launches() == [] and tickets.read_ledger(_sdir(root)) == []
    if why != "daily":
        assert not (gstate / "bg-launch-stamps.txt").exists()


def test_the_daily_cap_counts_launches_and_expires(env: Env) -> None:
    root = env.project("p")
    for i in range(3):
        _open(root, now=env.now, dedupe_key=f"k{i}")
    stamps = global_state.init_global_state() / "bg-launch-stamps.txt"
    stamps.write_text(f"{env.now - 2 * 86400}\n" + f"{env.now}\n" * 7)
    env.beat(root)
    assert len(env.launches()) == 1 and len(stamps.read_text().splitlines()) == 8
    env.beat(root)
    assert len(env.launches()) == 1

@pytest.mark.parametrize(("blocked_h", "raises"), [(5, False), (7, True)])
def test_a_slot_taken_for_hours_fails_the_chore(env: Env, blocked_h: int, raises: bool) -> None:
    """A hang must not stop every launch in silence: over 6 h of waiting on a session raises."""
    root = env.project("p")
    _open(root, now=env.now)
    env.agents.write_text(json.dumps([{"kind": "background", "name": f"janitor-T-AAAAAAAA-{env.now}", "state": "working"}]))
    env.beat(root)
    later = env.now + blocked_h * 3600
    if raises:
        with pytest.raises(RuntimeError, match="no launch was possible for 7 h"):
            env.beat(root, now=later)
    else:
        env.beat(root, now=later)
    env.agents.write_text("[]")
    env.beat(root)
    assert len(env.launches()) == 1
    assert not (global_state.global_state_dir() / "bg-launch-blocked-since.ts").exists(), "a launch ends the streak"


@pytest.mark.parametrize("why", ["daily", "kill"])
def test_a_spent_cap_or_the_kill_switch_never_fails_the_chore(env: Env, why: str) -> None:
    root = env.project("p")
    _open(root, now=env.now)
    gstate = global_state.init_global_state()
    if why == "daily":
        (gstate / "bg-launch-stamps.txt").write_text(f"{env.now}\n" * 8)
    else:
        global_state.set_kill_switch("test")
    env.beat(root)
    env.beat(root, now=env.now + 9 * 3600)
    assert env.launches() == []


@pytest.mark.no_timeout_scale
def test_a_launch_timeout_stays_dispatched_and_is_free_once(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """A session may be running, so it counts as a launch; if no agent claims it, only the SECOND stale window costs an attempt."""
    root = env.project("p")
    t = _open(root, now=env.now)
    monkeypatch.setattr(bg_launch, "LAUNCH_TIMEOUT_S", 1)
    monkeypatch.setenv("FAKE_CLAUDE_SLEEP", "4")
    env.beat(root)
    got = _load(t, root)
    assert got.status == tickets.DISPATCHED and got.launch_uncertain
    assert tickets.read_ledger(_sdir(root)) == [env.now]
    assert len((global_state.global_state_dir() / "bg-launch-stamps.txt").read_text().splitlines()) == 1

    global_state.set_kill_switch("keep the reclaimed ticket from being launched again")
    env.beat(root, now=env.now + 3601)
    got = _load(t, root)
    assert (got.status, got.attempts, got.launch_uncertain) == (tickets.OPEN, 0, False)
    got.status, got.dispatched_at = tickets.DISPATCHED, env.now + 3601
    tickets.save(got, _sdir(root))
    env.beat(root, now=env.now + 7300)
    assert _load(t, root).attempts == 1


def test_an_uncertain_launch_never_overwrites_the_agents_change(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    root = env.project("p")
    t = _open(root, now=env.now)

    def claimed_then_timed_out(*_a: object, **_k: object) -> None:
        mine = _load(t, root)
        mine.status = tickets.IN_PROGRESS
        tickets.save(mine, _sdir(root))
        raise bg_launch.LaunchUncertain("timed out")

    monkeypatch.setattr(bg_launch, "launch", claimed_then_timed_out)
    env.beat(root)
    got = _load(t, root)
    assert got.status == tickets.IN_PROGRESS and not got.launch_uncertain


def test_a_failed_claude_reopens_with_backoff_and_fails_the_daemon_task(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    root = env.project("p")
    t = _open(root, now=env.now)
    monkeypatch.setattr(ticket_launch.fleet_scan, "gather_fleet", lambda *, now: [SimpleNamespace(project_root=str(root))] * 2)
    monkeypatch.setenv("FAKE_CLAUDE_EXIT", "1")
    assert daemon._run_task_child("ticket-launch") == 1
    got = _load(t, root)
    assert got.status == tickets.OPEN and got.attempts == 0 and got.not_before > time.time() + 600
    assert tickets.read_ledger(_sdir(root)) == []
    assert daemon._run_task_child("ticket-launch") == 0, "the backed-off ticket is not due, so nothing fails"
    assert len(env.launches()) == 1


def test_a_beat_that_sees_no_project_says_why(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """TRDD-UUAS4BOM: with nothing to launch and nothing logged, a blind daemon looked like an idle one for a day."""
    monkeypatch.setattr(ticket_launch.fleet_scan, "gather_fleet", lambda *, now: [])
    monkeypatch.setattr(ticket_launch.fleet_scan, "last_scan_gaps", {"processes": 3, "no_folder": 1, "refused": ["/x/p"]})
    ticket_launch.run()
    log = (state.log_dir() / "daemon.log").read_text()
    assert "0 project(s) from 3 claude process(es); folder unknown for 1; not allowed to see: ['/x/p']; state not listed: none" in log


def test_a_beat_without_a_process_list_fails_instead_of_passing_for_idle(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """TRDD-UUAS4BOM: `ps` gave nothing in time, which looked exactly like a host with no project."""
    monkeypatch.setattr(ticket_launch.fleet_scan, "gather_fleet", lambda *, now: [])
    monkeypatch.setattr(ticket_launch.fleet_scan, "last_scan_gaps", {"processes": 0, "no_folder": 0, "refused": [], "ps_failed": True})
    with pytest.raises(RuntimeError, match="process list could not be read"):
        ticket_launch.run()


@pytest.mark.skipif(os.geteuid() == 0, reason="root may list every folder")
def test_a_beat_names_a_project_it_sees_but_may_not_list(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    root = env.project("p")
    monkeypatch.setattr(ticket_launch.fleet_scan, "gather_fleet", lambda *, now: [SimpleNamespace(project_root=str(root))])
    _sdir(root).chmod(0o300)  # its content can be reached by name, but not listed
    try:
        ticket_launch.run()
    finally:
        _sdir(root).chmod(0o700)
    assert f"state not listed: ['{root} (PermissionError)']" in (state.log_dir() / "daemon.log").read_text()


def test_two_projects_one_launch_worst_severity_first(env: Env) -> None:
    a, b = env.project("a"), env.project("b")
    old_low = _open(a, now=env.now - 1000, severity="low")
    critical = _open(b, now=env.now, severity="critical")
    env.beat(a, b)
    (run,) = env.launches()
    assert critical.id in run["argv"][-1]
    assert _load(old_low, a).status == tickets.OPEN


def test_one_broken_store_does_not_stop_the_others(env: Env) -> None:
    """The healthy project's ticket is launched, and the beat still reports the failure."""
    bad, good = env.project("a-bad"), env.project("b-good")
    broken = _open(bad, now=env.now)
    broken.not_before = "soon"  # type: ignore[assignment]
    tickets.save(broken, _sdir(bad))
    t = _open(good, now=env.now)
    with pytest.raises(RuntimeError, match="TypeError"):
        env.beat(bad, good)
    assert _load(t, good).status == tickets.DISPATCHED


def test_an_old_needs_human_ticket_is_launched_once_then_parked(env: Env) -> None:
    root = env.project("p")
    t = _needs_human(root, now=env.now)
    env.beat(root)
    assert len(env.launches()) == 1
    assert _load(t, root).status == tickets.DISPATCHED
    env.beat(root, now=env.now + 3601)
    assert _load(t, root).status == tickets.PARKED
    assert len(env.launches()) == 1
    assert tickets.refusal_for(t.dedupe_key, t.evidence, _sdir(root), now=env.now + 3700) == t.id


@pytest.mark.parametrize(
    "kw", [{"kind": "memory-corpus"}, {"kind": "ledger-finding-human", "dedupe_key": "LEDGER:ITERM-AUTOMATION-TCC:iterm-automation-alarm"}]
)
def test_an_old_needs_human_ticket_no_agent_can_work_is_parked(env: Env, kw: dict[str, str]) -> None:
    root = env.project("p")
    t = _needs_human(root, now=env.now, **kw)
    env.beat(root)
    assert _load(t, root).status == tickets.PARKED and env.launches() == []
    assert t.dedupe_key in tickets.read_refusals(_sdir(root))

def test_an_old_needs_human_ticket_in_closed_is_rescued_and_launched(env: Env) -> None:
    root = env.project("p")
    t = _needs_human(root, now=env.now)
    closed = tickets.closed_dir(_sdir(root))
    closed.mkdir(parents=True, exist_ok=True)
    (tickets.tickets_dir(_sdir(root)) / f"{t.id}.json").rename(closed / f"{t.id}.json")
    env.beat(root)
    assert len(env.launches()) == 1 and _load(t, root).status == tickets.DISPATCHED

def test_an_old_needs_human_ticket_whose_twin_resolved_is_closed_not_launched(env: Env) -> None:
    root = env.project("p")
    stuck = _needs_human(root, now=env.now)
    twin = tickets.from_json(stuck.to_json())
    twin.id, twin.status, twin.opened_at = tickets.new_id(), tickets.RESOLVED, stuck.opened_at + 10
    tickets.save(twin, _sdir(root))
    env.beat(root)
    got = _load(stuck, root)
    assert got.status == tickets.CANCELLED and twin.id in got.resolution and env.launches() == []


def test_a_refusal_for_spent_attempts_expires_and_a_verdict_does_not(env: Env) -> None:
    root = env.project("p")
    for key, exhausted in (("spent", True), ("verdict", False)):
        t = _open(root, now=env.now, dedupe_key=key)
        t.status = tickets.PARKED
        tickets.save(t, _sdir(root))
        tickets.record_refusal(t, now=env.now, state_dir=_sdir(root), exhausted=exhausted)

    def reopened(key: str, when: int) -> bool:
        return tickets.open_ticket(kind="index-corruption", title=TITLE, dedupe_key=key, now=when, state_dir=_sdir(root))[0] is not None

    week = env.now + 7 * 86400
    assert not reopened("spent", week - 60) and not reopened("verdict", week + 60)
    assert reopened("spent", week + 60)


def test_a_harness_ticket_runs_in_a_scratch_folder(env: Env) -> None:
    root = env.project("p")
    t = _open(root, now=env.now)
    env.beat(root)
    (run,) = env.launches()
    assert Path(run["cwd"]).resolve() == bg_launch.scratch_dir(f"{t.id}-{env.now}").resolve()
    assert "NEEDS-TRDD:" in run["argv"][-1]


def test_a_project_ticket_runs_in_a_worktree_outside_the_repo(env: Env) -> None:
    root = env.project("p")
    t = _open(root, now=env.now, kind="code-defect", trdd="35AC8I8D")
    env.beat(root)
    (run,) = env.launches()
    cwd = Path(run["cwd"]).resolve()
    assert not cwd.is_relative_to(root.resolve())
    branch = subprocess.run([exe("git"), "-C", str(cwd), "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True, check=True)
    assert branch.stdout.strip() == f"janitor/{t.id}-{env.now}"
    assert "Do not merge" in run["argv"][-1]


def test_a_held_lock_does_nothing(env: Env) -> None:
    root = env.project("p")
    t = _open(root, now=env.now)
    with global_state.ticket_dispatch_lock() as held:
        assert held
        env.beat(root)
    assert env.launches() == [] and _load(t, root).status == tickets.OPEN


def test_a_disarmed_project_is_left_alone(env: Env) -> None:
    root, other = env.project("p"), env.project("q")
    stuck = _needs_human(root, now=env.now)
    (_sdir(root) / state.DISARMED_FLAG).write_text("")
    t = _open(other, now=env.now, severity="low")
    env.beat(root, other)
    assert _load(stuck, root).status == tickets.NEEDS_HUMAN
    (run,) = env.launches()
    assert t.id in run["argv"][-1]


def test_with_tickets_and_memory_off_it_does_not_even_scan(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    def scanned(**_k: object) -> list:
        raise AssertionError("scanned")

    monkeypatch.setattr(ticket_launch.fleet_scan, "gather_fleet", scanned)
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_TICKETS_ENABLED", "0")
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WIKIMEM_EDITOR_ENABLED", "off")
    ticket_launch.run()


def test_only_old_finished_scratch_folders_made_here_are_removed(env: Env) -> None:
    base = bg_launch.scratch_root()
    old = env.now - 2 * 86400

    def folder(name: str, age: int = old) -> Path:
        path = base / name
        path.mkdir(parents=True)
        (path / "file").write_text("x")
        os.utime(path, (age, age))
        return path

    done = folder(f"T-AAAAAAAA-{old}")
    gone = folder(f"T-BBBBBBBB-{old}")
    live = folder(f"T-CCCCCCCC-{old}")
    gone_memory = folder(f"memory-retro-lesson-{old}-0123abcd-{old}")
    young = folder(f"T-DDDDDDDD-{env.now - 3600}", env.now - 3600)
    touched = folder(f"T-EEEEEEEE-{old}", env.now - 60)
    foreign = folder("live1")
    outside = env.tmp / "outside"
    outside.mkdir()
    (outside / "keep").write_text("x")
    link = base / f"T-FFFFFFFF-{old}"
    link.symlink_to(outside)
    worktree = bg_launch.launchd_keepalive.data_dir() / "worktrees" / "slug" / f"T-GGGGGGGG-{old}"
    worktree.mkdir(parents=True)
    env.agents.write_text("not json")
    with pytest.raises(RuntimeError):
        env.beat()
    assert done.is_dir(), "no successful listing, so nothing may be removed"

    # `live` is two days old: too old to hold the launch slot, but still running, so its folder stays.
    sessions = [(done, "done"), (live, "working"), (gone_memory, "done")]
    env.agents.write_text(json.dumps([{"kind": "background", "name": f"janitor-{p.name}", "state": s} for p, s in sessions]))
    env.beat()
    assert not done.exists() and not gone.exists() and not gone_memory.exists()
    for kept in (live, young, touched, foreign, worktree):
        assert kept.is_dir(), kept
    assert link.is_symlink() and (outside / "keep").exists()


# --- the daemon approves its own bounded proposals (owner order 2026-12-17, TRDD-PMCQ2765) ---------------------------
# Scope under test: only AUTO_APPROVE_KINDS, only in a project with the opt-in marker, only with the global knob on.


def _propose(root: Path, kind: str, key: str, *, now: int) -> str:
    out = ticket_proposal.propose(
        kind=kind, title=f"finding {key}", detail="detail", severity="high", dedupe_key=key, origin="test", project_dir=str(root), now=now
    )
    assert out is not None
    return out[0]


def _opt_in(root: Path) -> None:
    """The per-project opt-in: without this file nothing is approved, whatever the kind."""
    (_sdir(root) / ticket_launch.AUTO_APPROVE_MARKER).write_text("")


def _cards(root: Path, folder: str) -> list[str]:
    d = root / "design" / folder
    return sorted(p.name for p in d.glob("TRDD-*.md")) if d.is_dir() else []


def test_approve_forwards_state_dir_to_open_ticket(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    root = env.project("p")
    uid = _propose(root, "code-defect", "k1", now=env.now)
    seen: list[Path | None] = []
    real = tickets.open_ticket

    def spy(**kw: Any) -> tuple[tickets.Ticket | None, str]:
        seen.append(kw.get("state_dir"))
        return real(**kw)

    monkeypatch.setattr(tickets, "open_ticket", spy)
    ok, msg = ticket_proposal.approve(uid, project_dir=str(root), now=env.now, state_dir=_sdir(root))
    assert ok, msg
    assert seen == [_sdir(root)]
    assert len(tickets.load_all(_sdir(root))) == 1
    assert tickets.load_all() == [], "the daemon's own store must not get the ticket"


def test_auto_approve_approves_exactly_one_pending_proposal_per_call(env: Env) -> None:
    root = env.project("p")
    _opt_in(root)
    ids = {_propose(root, "code-defect", "k1", now=env.now), _propose(root, "dependency-advisory", "k2", now=env.now)}
    ticket_launch._auto_approve(root, _sdir(root), env.now)
    (t,) = tickets.load_all(_sdir(root))
    assert t.status == tickets.OPEN and t.trdd in ids
    assert len(_cards(root, "proposals")) == 1 and len(_cards(root, "tasks")) == 1
    ticket_launch._auto_approve(root, _sdir(root), env.now)
    assert len(tickets.load_all(_sdir(root))) == 2 and _cards(root, "proposals") == []


@pytest.mark.parametrize("value", ["0", "false"])
def test_auto_approve_does_nothing_with_the_global_knob_off(env: Env, monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_TICKETS_AUTO_APPROVE", value)
    root = env.project("p")
    _opt_in(root)
    _propose(root, "code-defect", "k1", now=env.now)
    ticket_launch._auto_approve(root, _sdir(root), env.now)
    assert tickets.load_all(_sdir(root)) == [] and len(_cards(root, "proposals")) == 1


def test_auto_approve_does_nothing_without_the_project_marker(env: Env) -> None:
    root = env.project("p")
    _propose(root, "code-defect", "k1", now=env.now)
    _propose(root, "dependency-advisory", "k2", now=env.now)
    ticket_launch._auto_approve(root, _sdir(root), env.now)
    assert tickets.load_all(_sdir(root)) == []
    assert len(_cards(root, "proposals")) == 2 and _cards(root, "tasks") == []


@pytest.mark.parametrize("kind", ["leaked-credential", "branch-protection", "security-workflow", "github-config", "ledger-finding-project"])
def test_a_kind_outside_the_allowlist_is_never_auto_approved(env: Env, kind: str) -> None:
    root = env.project("p")
    _opt_in(root)
    _propose(root, kind, "k1", now=env.now)
    ticket_launch._auto_approve(root, _sdir(root), env.now)
    assert tickets.load_all(_sdir(root)) == []
    assert len(_cards(root, "proposals")) == 1 and _cards(root, "tasks") == []


def test_a_disallowed_proposal_does_not_block_an_allowed_one(env: Env) -> None:
    root = env.project("p")
    _opt_in(root)
    _propose(root, "leaked-credential", "k1", now=env.now)
    _propose(root, "code-defect", "k2", now=env.now)
    ticket_launch._auto_approve(root, _sdir(root), env.now)
    (t,) = tickets.load_all(_sdir(root))
    assert t.kind == "code-defect"
    assert len(_cards(root, "proposals")) == 1 and len(_cards(root, "tasks")) == 1


def test_a_beat_auto_approves_then_launches_the_ticket(env: Env) -> None:
    root = env.project("p")
    _opt_in(root)
    _propose(root, "code-defect", "k1", now=env.now)
    env.beat(root)
    (t,) = tickets.load_all(_sdir(root))
    assert t.status == tickets.DISPATCHED
    (run,) = env.launches()
    assert t.id in run["argv"][-1]


@pytest.mark.parametrize("broken", ["approve", "pending"])
def test_a_fault_in_auto_approve_never_reaches_the_daemon(env: Env, monkeypatch: pytest.MonkeyPatch, broken: str) -> None:
    root = env.project("p")
    _opt_in(root)
    _propose(root, "code-defect", "k1", now=env.now)

    def boom(*args: Any, **kw: Any) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(ticket_proposal, broken, boom)
    ticket_launch._auto_approve(root, _sdir(root), env.now)
    env.beat(root)
    assert env.launches() == [] and tickets.load_all(_sdir(root)) == []
