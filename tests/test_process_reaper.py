"""process_reaper (owner order 2026-12-20): which janitor processes it ends, and every guard.

Every test runs on fixture rows and fake signal / snapshot / lsof functions: no real process is
listed, signalled or stopped here.
"""

from __future__ import annotations

import signal
from collections.abc import Sequence
from pathlib import Path

import process_reaper as pr
import pytest

VP = "/home/u/.claude/plugins/cache/mkt/ai-maestro-janitor"
ROOT = f"{VP}/3.13.1"
DATA = "/home/u/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins"
ROOTS = [ROOT, DATA]
PARENTS = [VP]
UID = 501
DAEMON = 700
STARTED = "Sun Dec 20 10:00:00 2026"
UV_DETECTOR = f"uv run --script --quiet {ROOT}/scripts/detectors/worktree-janitor.py --one-shot"
PY_DETECTOR = f"/home/u/.cache/uv/environments-v2/wj-1/bin/python {ROOT}/scripts/detectors/worktree-janitor.py --one-shot"
DISPATCH = f"/home/u/.cache/uv/environments-v2/dispatch-1/bin/python {ROOT}/scripts/dispatch.py"
STUB = f"uv run --script --quiet {DATA}/dispatcher-stub.py"
DAEMON_CMD = f"/Library/Frameworks/Python.framework/Versions/3.12/Resources/Python.app/Contents/MacOS/Python {DATA}/scripts/daemon_keepalive_entry.py --keepalive"


def etime(seconds: int) -> str:
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{days}-{hours:02d}:{minutes:02d}:{secs:02d}" if days else f"{hours:02d}:{minutes:02d}:{secs:02d}"


def line(pid: int, ppid: int, command: str, *, age: int = 100, uid: int = UID, stat: str = "S", cpu: str = "0:00.10", started: str = STARTED) -> str:
    return f"{pid:>6} {ppid:>6} {pid:>6} {uid:>5} {stat:<4} {etime(age):>11} {cpu:>9} {started}     {command}"


def rows(*lines: str) -> list[pr.ProcRow]:
    return pr.parse_ps("\n".join(lines))


BASE = [
    line(1, 0, "/sbin/launchd", uid=0, age=500000),
    line(DAEMON, 1, DAEMON_CMD, age=90000),
]


def plan(*extra: str, self_pid: int = DAEMON, daemon_pid: int | None = DAEMON, limits: pr.Limits | None = None) -> pr.Plan:
    return pr.plan_processes(rows(*BASE, *extra), uid=UID, self_pid=self_pid, daemon_pid=daemon_pid, roots=ROOTS, version_parents=PARENTS, limits=limits)


# ---------- parsing and shapes ----------


def test_parse_ps_reads_every_field_and_skips_garbage() -> None:
    parsed = rows(
        line(41, 1, UV_DETECTOR, age=90061, cpu="1:02.50", started="Sun Dec  6 09:03:08 2026"),
        "garbage line",
        line(42, 41, "<defunct>", stat="Z"),
    )
    assert [r.pid for r in parsed] == [41, 42]
    first = parsed[0]
    assert (first.ppid, first.uid, first.etime_s, first.cpu_s, first.started) == (1, UID, 90061, 62.5, "Sun Dec 6 09:03:08 2026")
    assert first.command == UV_DETECTOR
    assert parsed[1].defunct and not first.defunct


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        (UV_DETECTOR, ("detector", "scripts/detectors/worktree-janitor.py")),
        (PY_DETECTOR, ("detector", "scripts/detectors/worktree-janitor.py")),
        (DISPATCH, ("dispatch", "scripts/dispatch.py")),
        (STUB, ("stub", "dispatcher-stub.py")),
        (DAEMON_CMD, ("daemon", "scripts/daemon_keepalive_entry.py")),
        (f"uv run --script --quiet {VP}/3.9.0/scripts/dispatch.py", ("dispatch", "scripts/dispatch.py")),
        (f"{ROOT}/scripts/detectors/x-y.py --one-shot", ("detector", "scripts/detectors/x-y.py")),
    ],
    ids=["uv-detector", "python-detector", "dispatch", "stub", "daemon", "older-version", "direct-exec"],
)
def test_kind_of_recognises_each_janitor_shape(command: str, expected: tuple[str, str]) -> None:
    assert pr.kind_of(command, ROOTS, PARENTS) == expected


@pytest.mark.parametrize(
    "command",
    [
        f"vim {ROOT}/scripts/dispatch.py",
        f"/usr/bin/python3 -m pytest {ROOT}/scripts/dispatch.py",
        f"uv run --script --quiet {ROOT}/scripts/detectors/worktree-janitor.py",
        "uv run --script --quiet /elsewhere/scripts/dispatch.py",
        f"uv run --script --quiet {ROOT}/scripts/../scripts/dispatch.py",
        f"uv run --script --quiet {VP}/notaversion/scripts/dispatch.py",
        f"uv run --script --quiet {ROOT}/scripts/publish.py",
        f"uv tool run {ROOT}/scripts/dispatch.py",
        f"uv --offline {ROOT}/scripts/dispatch.py",
    ],
    ids=["editor", "pytest-arg", "detector-by-hand", "foreign-path", "dotdot", "non-version-dir", "other-script", "uv-not-run", "uv-no-run-word"],
)
def test_kind_of_refuses_anything_but_the_program_itself(command: str) -> None:
    assert pr.kind_of(command, ROOTS, PARENTS) is None


# ---------- the plan ----------


def test_orphaned_detector_goes_with_its_subtree_deepest_first() -> None:
    result = plan(line(41, 1, UV_DETECTOR, age=700), line(42, 41, PY_DETECTOR, age=699), line(43, 42, "/usr/bin/git status", age=650))
    assert [g.root_pid for g in result.groups] == [41]
    assert [t.pid for t in result.groups[0].members] == [43, 42, 41]
    assert "orphaned detector" in result.groups[0].reason


@pytest.mark.parametrize(
    ("ppid", "age", "planned"),
    [(1, 599, False), (1, 600, True), (900, 1799, False), (900, 1800, True)],
    ids=["orphan-young", "orphan-at-limit", "parented-young", "parented-at-limit"],
)
def test_detector_age_gates(ppid: int, age: int, planned: bool) -> None:
    parent = [line(900, 1, "/bin/zsh -l", age=99999)] if ppid == 900 else []
    result = plan(*parent, line(41, ppid, PY_DETECTOR, age=age))
    assert bool(result.groups) is planned


@pytest.mark.parametrize(
    ("command", "ppid", "age", "planned"),
    [(DISPATCH, 1, 899, False), (DISPATCH, 1, 900, True), (DISPATCH, 900, 3599, False), (DISPATCH, 900, 3600, True), (STUB, 900, 3600, True), (STUB, 1, 800, False)],
)
def test_dispatch_and_stub_age_gates(command: str, ppid: int, age: int, planned: bool) -> None:
    result = plan(line(900, 1, "/bin/zsh -l", age=99999), line(51, ppid, command, age=age))
    assert bool(result.groups) is planned


def test_limits_are_clamped_to_the_floor() -> None:
    limits = pr.Limits(detector_max_age_s=1, orphan_detector_max_age_s=0, dispatch_max_age_s=-5)
    assert limits.detector_max_age_s == limits.orphan_detector_max_age_s == limits.dispatch_max_age_s == pr.AGE_FLOOR_S
    assert not plan(line(41, 1, PY_DETECTOR, age=pr.AGE_FLOOR_S - 1), limits=limits).groups


def test_a_subtree_with_a_claude_process_is_left_whole() -> None:
    result = plan(line(41, 1, PY_DETECTOR, age=5000), line(42, 41, "/home/u/.local/bin/claude agents --json", age=4000))
    assert not result.groups
    assert any("claude process" in s for s in result.skipped)


def test_a_subtree_with_another_users_process_is_left_whole() -> None:
    result = plan(line(41, 1, PY_DETECTOR, age=5000), line(42, 41, "/usr/bin/sudo x", age=4000, uid=0))
    assert not result.groups
    assert any("another user" in s for s in result.skipped)


def test_another_users_script_is_never_even_a_candidate() -> None:
    result = plan(line(41, 1, PY_DETECTOR, age=5000, uid=502))
    assert not result.groups and result.skipped == []


def test_the_daemons_own_children_are_never_even_candidates() -> None:
    result = plan(line(42, DAEMON, DISPATCH, age=9000))
    assert not result.groups and result.skipped == []


def test_each_subtree_is_planned_once_from_its_topmost_stale_process() -> None:
    result = plan(line(51, 1, DISPATCH, age=9000), line(52, 51, PY_DETECTOR, age=8000))
    assert [g.root_pid for g in result.groups] == [51]
    assert [t.pid for t in result.groups[0].members] == [52, 51]


def test_never_this_process_nor_its_ancestors() -> None:
    result = plan(line(41, 1, DISPATCH, age=9000), line(42, 41, PY_DETECTOR, age=8000), self_pid=42, daemon_pid=DAEMON)
    assert not result.groups


def test_a_second_daemon_is_a_duplicate_only_past_its_age() -> None:
    old = plan(line(801, 1, DAEMON_CMD, age=600))
    young = plan(line(801, 1, DAEMON_CMD, age=599))
    assert [g.root_pid for g in old.groups] == [801] and "duplicate daemon" in old.groups[0].reason
    assert not young.groups


def test_no_daemon_is_a_duplicate_without_a_live_canonical_one() -> None:
    result = plan(line(801, 1, DAEMON_CMD, age=9000), self_pid=999, daemon_pid=None)
    assert not result.groups
    assert any("no live canonical daemon" in s for s in result.skipped)


def test_zombies_are_never_targets_and_are_attributed() -> None:
    result = plan(
        line(41, 1, PY_DETECTOR, age=5000),
        line(42, 41, "<defunct>", stat="Z", age=4000),
        line(60, 1, "/home/u/.local/bin/claude --resume x", age=9999),
        line(61, 60, "<defunct>", stat="Z", age=9000),
    )
    assert [t.pid for t in result.groups[0].members] == [41]
    notes = {z.pid: z for z in result.zombies}
    assert notes[42].cleared_by == 41 and notes[61].cleared_by is None
    assert pr.zombie_summary(result.zombies) == "2 defunct: 1 go with a reaped parent, 1 left to live parents (claude x1)"
    assert pr.zombie_summary([]) is None


# ---------- modes ----------


@pytest.mark.parametrize(
    ("raw", "kill_switch", "mode"),
    [(None, False, "dry-run"), ("", False, "dry-run"), ("on", False, "on"), ("ON", False, "on"), ("off", False, "off"), ("0", False, "off"), ("yes", False, "dry-run"), ("on", True, "off")],
)
def test_resolve_mode(raw: str | None, kill_switch: bool, mode: str) -> None:
    assert pr.resolve_mode(raw, kill_switch=kill_switch) == mode


# ---------- execution ----------


class Machine:
    """Fake snapshot / lsof / signal / sleep: records every call, sends nothing."""

    def __init__(self, before: list[pr.ProcRow], after: list[pr.ProcRow] | None = None, locks: dict[int, list[str]] | None = None, lsof_ok: bool = True) -> None:
        self.snapshots = [before, before if after is None else after]
        self.locks = locks or {}
        self.lsof_ok = lsof_ok
        self.signals: list[tuple[int, int]] = []
        self.sleeps: list[float] = []
        self.log: list[str] = []

    def snapshot(self) -> list[pr.ProcRow]:
        return self.snapshots.pop(0) if self.snapshots else []

    def open_locks(self, pids: Sequence[int]) -> tuple[dict[int, list[str]], set[int]] | None:
        return (self.locks, set(pids)) if self.lsof_ok else None

    def run(self, p: pr.Plan, mode: str = "on") -> pr.Outcome:
        return pr.carry_out(p, mode=mode, snapshot=self.snapshot, open_locks=self.open_locks, send_signal=lambda pid, sig: self.signals.append((pid, sig)), sleep=self.sleeps.append, log=self.log.append)


ORPHAN = [line(41, 1, UV_DETECTOR, age=700), line(42, 41, PY_DETECTOR, age=699)]


def test_dry_run_sends_no_signal() -> None:
    m = Machine(rows(*BASE, *ORPHAN))
    out = m.run(plan(*ORPHAN), mode="dry-run")
    assert m.signals == [] and m.sleeps == [] and out.would == 1
    assert m.log[0].startswith("would end detector worktree-janitor.py pid 41")


def test_term_then_kill_only_the_same_process_after_the_grace() -> None:
    m = Machine(rows(*BASE, *ORPHAN))
    out = m.run(plan(*ORPHAN))
    assert m.signals == [(42, signal.SIGTERM), (41, signal.SIGTERM), (42, signal.SIGKILL), (41, signal.SIGKILL)]
    assert m.sleeps == [pr.WORK_SAMPLE_S, pr.TERM_GRACE_S]
    assert (out.termed, out.killed) == (2, 2)


def test_no_kill_for_what_ended_on_sigterm() -> None:
    m = Machine(rows(*BASE, *ORPHAN), after=rows(*BASE))
    out = m.run(plan(*ORPHAN))
    assert [sig for _, sig in m.signals] == [signal.SIGTERM, signal.SIGTERM] and out.killed == 0


def test_no_kill_when_the_pid_now_names_another_process() -> None:
    reused = rows(*BASE, line(41, 1, UV_DETECTOR, age=5, started="Sun Dec 20 12:00:00 2026"), line(42, 41, PY_DETECTOR, age=5, started="Sun Dec 20 12:00:00 2026"))
    m = Machine(rows(*BASE, *ORPHAN), after=reused)
    m.run(plan(*ORPHAN))
    assert all(sig == signal.SIGTERM for _, sig in m.signals)


def test_no_signal_when_a_member_changed_before_sigterm() -> None:
    changed = rows(*BASE, line(41, 1, "uv run --script --quiet /tmp/other.py", age=700), line(42, 41, PY_DETECTOR, age=699))
    m = Machine(changed)
    out = m.run(plan(*ORPHAN))
    assert m.signals == [] and out.skipped == 1  # 41 is no longer the planned process: the whole group waits
    assert "changed since the plan ([41])" in m.log[0]


def test_a_defunct_member_counts_as_gone_not_changed() -> None:
    dying = rows(*BASE, line(41, 1, UV_DETECTOR, age=700), line(42, 41, "<defunct>", age=699, stat="Z"))
    m = Machine(dying, after=rows(*BASE))
    m.run(plan(*ORPHAN))
    assert m.signals == [(41, signal.SIGTERM)]


def test_doing_work_is_left_alone() -> None:
    busy = rows(*BASE, line(41, 1, UV_DETECTOR, age=705), line(42, 41, PY_DETECTOR, age=704, cpu="0:03.00"))
    m = Machine(busy)
    out = m.run(plan(*ORPHAN))
    assert m.signals == [] and out.skipped == 1 and "doing work" in m.log[0]


def test_unknown_cpu_reading_counts_as_work() -> None:
    unknown = [line(41, 1, UV_DETECTOR, age=700, cpu="??"), line(42, 41, PY_DETECTOR, age=699)]
    m = Machine(rows(*BASE, *unknown))
    m.run(plan(*unknown))
    assert m.signals == []


def test_a_lock_holder_is_left_alone() -> None:
    m = Machine(rows(*BASE, *ORPHAN), locks={42: ["/home/u/.claude/plugins/data/x/global-state/daemon.flock"]})
    out = m.run(plan(*ORPHAN))
    assert m.signals == [] and out.skipped == 1 and "holding a lock" in m.log[0]


def test_no_signal_when_open_files_cannot_be_read() -> None:
    m = Machine(rows(*BASE, *ORPHAN), lsof_ok=False)
    m.run(plan(*ORPHAN))
    assert m.signals == [] and "could not list open files" in m.log[0]


def test_no_signal_when_lsof_did_not_answer_for_a_member() -> None:
    m = Machine(rows(*BASE, *ORPHAN))
    pids_seen: set[int] = {41}
    out = pr.carry_out(plan(*ORPHAN), mode="on", snapshot=m.snapshot, open_locks=lambda pids: ({}, pids_seen), send_signal=lambda pid, sig: m.signals.append((pid, sig)), sleep=m.sleeps.append, log=m.log.append)
    assert m.signals == [] and out.skipped == 1 and "open files unknown" in m.log[0]


def test_no_signal_when_ps_returns_nothing() -> None:
    m = Machine([])
    m.run(plan(*ORPHAN))
    assert m.signals == []


def test_parse_lsof_locks() -> None:
    locks, seen = pr.parse_lsof_locks("p41\nn/x/a.txt\nn/x/global-state/daemon.flock\np42\nn/x/memory.lock (deleted)\nnpipe\np43\n")
    assert locks == {41: ["/x/global-state/daemon.flock"], 42: ["/x/memory.lock"]}
    assert seen == {41, 42, 43}


# ---------- background ticket sessions ----------

NOW = 1797790000


def entry(**over: object) -> dict[str, object]:
    base: dict[str, object] = {"id": "52162b16", "kind": "background", "name": "janitor-T-0R4PS5KD-1797773686", "cwd": f"{DATA}/worktrees/-p/T-0R4PS5KD-1797773686", "state": "blocked", "status": "idle", "startedAt": "1797773704854"}
    base.update(over)
    return base


def test_an_old_blocked_janitor_bg_session_is_left_alone_without_the_opt_in() -> None:
    stops, skipped = pr.plan_bg_sessions([entry()], now_s=NOW, data_dir=DATA, max_age_s=3 * 3600)
    assert stops == []
    assert "parked ticket session left alone" in skipped[0] and pr.STOP_BLOCKED_OPTION in skipped[0]


def test_an_old_blocked_janitor_bg_session_is_stopped_with_the_opt_in() -> None:
    stops, skipped = pr.plan_bg_sessions([entry()], now_s=NOW, data_dir=DATA, max_age_s=3 * 3600, stop_blocked=True)
    assert [s.session_id for s in stops] == ["52162b16"] and skipped == []
    assert stops[0].age_s == NOW - 1797773704  # the younger of the two readings


def test_an_old_idle_janitor_bg_session_in_no_blocked_state_is_stopped() -> None:
    stops, _ = pr.plan_bg_sessions([entry(state="")], now_s=NOW, data_dir=DATA, max_age_s=3 * 3600)
    assert [s.session_id for s in stops] == ["52162b16"]


def test_roots_for_finds_every_installed_version_from_the_staged_copy(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    versions = cache / "ai-maestro-plugins" / "ai-maestro-janitor"
    (versions / "3.13.1").mkdir(parents=True)
    (cache / "other-mkt" / "something-else").mkdir(parents=True)
    staged = tmp_path / "data" / "ai-maestro-janitor-ai-maestro-plugins"  # the daemon imports from here
    roots, parents = pr.roots_for(staged, [staged], cache)
    assert str(staged) in roots
    assert parents == [str(versions)]
    dispatch = f"uv run --script --quiet {versions}/3.13.1/scripts/dispatch.py"
    assert pr.kind_of(dispatch, roots, parents) == ("dispatch", "scripts/dispatch.py")
    assert pr.roots_for(staged, [], tmp_path / "missing")[1] == []


@pytest.mark.parametrize(
    ("over", "why"),
    [
        ({"status": "busy"}, "doing work"),
        ({"state": "working"}, "doing work"),
        ({"cwd": "/Volumes/x/project"}, "janitor data dir"),
        ({"id": "../../x"}, "session id"),
    ],
    ids=["busy", "working", "outside-data", "bad-id"],
)
def test_bg_sessions_left_alone_with_a_reason(over: dict[str, object], why: str) -> None:
    stops, skipped = pr.plan_bg_sessions([entry(**over)], now_s=NOW, data_dir=DATA, max_age_s=3 * 3600)
    assert stops == [] and why in skipped[0]


@pytest.mark.parametrize(
    "over",
    [{"state": "done"}, {"kind": "interactive"}, {"name": "reminzer-4e"}, {"name": "janitor-probe-jm2"}, {"startedAt": str((NOW - 600) * 1000), "state": ""}],
    ids=["finished", "interactive", "foreign-name", "not-a-job-name", "young"],
)
def test_bg_sessions_never_planned(over: dict[str, object]) -> None:
    stops, _ = pr.plan_bg_sessions([entry(**over), "not-a-dict"], now_s=NOW, data_dir=DATA, max_age_s=3 * 3600)
    assert stops == []


def test_stop_refuses_a_bad_id_without_running_anything() -> None:
    assert pr.stop_bg_session("x; rm -rf /") == (False, "refused: not a session id")


# ---------- logging ----------


def test_log_pass_always_logs_actions_and_reports_only_changes() -> None:
    emitted: list[str] = []
    lines = ["SIGTERM pid 41 of x", "left alone, holding a lock: y"]
    memo = pr.log_pass(lines, emitted.append, "")
    assert emitted == lines
    emitted.clear()
    pr.log_pass(lines, emitted.append, memo)
    assert emitted == ["SIGTERM pid 41 of x"]


# ---------- the daemon entry point ----------


def test_run_once_does_nothing_under_the_kill_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    import global_state
    import state

    monkeypatch.setattr(global_state, "kill_switch_present", lambda: True)
    monkeypatch.setattr(state, "plugin_option", lambda name, default=None: "on")
    monkeypatch.setattr(pr, "snapshot_rows", lambda path: pytest.fail("no ps under the kill switch"))
    assert pr.run_once(log=lambda m: None) == pr.Outcome()


def test_run_once_dry_run_logs_and_never_signals(monkeypatch: pytest.MonkeyPatch, tmp_path: object) -> None:
    import global_state
    import launchd_keepalive
    import state

    monkeypatch.setattr(global_state, "kill_switch_present", lambda: False)
    monkeypatch.setattr(global_state, "global_state_dir", lambda: tmp_path)
    monkeypatch.setattr(global_state, "daemon_pid", lambda: DAEMON)
    monkeypatch.setattr(launchd_keepalive, "data_dir", lambda: DATA)
    monkeypatch.setattr(state, "plugin_option", lambda name, default=None: None)
    monkeypatch.setattr(pr.os, "getpid", lambda: DAEMON)
    monkeypatch.setattr(pr.os, "getuid", lambda: UID)
    monkeypatch.setattr(pr.os, "kill", lambda pid, sig: pytest.fail("dry-run sent a signal"))
    monkeypatch.setattr(pr, "snapshot_rows", lambda path: rows(*BASE, *ORPHAN))
    monkeypatch.setattr(pr, "janitor_roots", lambda: (ROOTS, PARENTS))
    monkeypatch.setattr(pr, "list_agents", lambda: [entry(startedAt=str((NOW - 99999) * 1000))])
    monkeypatch.setattr(pr, "stop_bg_session", lambda sid: pytest.fail("dry-run stopped a session"))
    monkeypatch.setattr(pr, "_LAST_REPORT", [""])
    emitted: list[str] = []
    out = pr.run_once(log=emitted.append)
    assert out.would == 1 and out.termed == out.killed == out.stopped_sessions == 0
    assert any(m.startswith("would end detector") for m in emitted)
    # The fixture session is `blocked`: without the owner opt-in it is reported, never stopped.
    assert any("janitor-T-0R4PS5KD" in m and "parked ticket session left alone" in m for m in emitted)
    assert not any(m.startswith("would stop bg session") for m in emitted)
