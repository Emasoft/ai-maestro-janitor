"""TRDD-2L6723F2: an ATTEMPTED self-update that does not advance counts as a Task failure,
and the request-flag consume path respects the failcount backoff.

Before the fix `do_auto_update_if_needed` returned (False, ...) on a no-advance outcome,
`task_version_update` returned normally, failcount stayed 0, and the session detector
re-raised the request flag every ~5 min: 262 forced runs in a row on 2026-12-20.
Stubbed: resolve_latest_published (GitHub), attempt_auto_update (`claude plugin update`)."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts" / "lib"))
sys.path.insert(0, str(_ROOT / "scripts"))
daemon = importlib.import_module("daemon")
gs = importlib.import_module("global_state")
state = importlib.import_module("state")
vu = importlib.import_module("version_update_lib")


@pytest.fixture(autouse=True)
def _isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Every global-state, DATA and HOME path goes to a per-test tmp tree."""
    home = tmp_path / "_home"
    data = home / ".claude" / "plugins" / "data" / "ai-maestro-janitor-ai-maestro-plugins"
    gsd = tmp_path / "_global-state"
    for d in (home, data, gsd):
        d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(gsd))
    monkeypatch.setenv("JANITOR_DATA_DIR", str(data))
    monkeypatch.setenv("CLAUDE_PLUGIN_DATA", str(data))
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    return home


def _write_registry(home: Path, version: str) -> None:
    path = home / ".claude" / "plugins" / "installed_plugins.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    key = f"{vu.PLUGIN_NAME}@{vu.MARKETPLACE_NAME}"
    records = [{"scope": "user", "version": version}]
    path.write_text(json.dumps({"version": 2, "plugins": {key: records}}), encoding="utf-8")


def _make_cache(parent: Path, versions: list[str]) -> Path:
    for v in versions:
        (parent / v / ".claude-plugin").mkdir(parents=True, exist_ok=True)
    return parent / versions[-1]


# ---------- do_auto_update_if_needed reports only ATTEMPTED failures ----------

def test_attempted_no_advance_reports_failure_and_raises(
    _isolate: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLI reports success, user scope stays behind: the failure callback fires and raises."""
    vdir = _make_cache(_isolate / "cache", ["3.9.4", "3.9.5"])
    _write_registry(_isolate, "3.9.4")
    monkeypatch.setattr(vu, "resolve_latest_published", lambda _root, **_kw: "3.9.5")
    monkeypatch.setattr(vu, "attempt_auto_update", lambda _log, _path=None: True)
    failures: list[str] = []
    updated, _, _ = vu.do_auto_update_if_needed(
        vdir, lambda _m: None, on_attempt_failed=failures.append,
    )
    assert updated is False
    assert len(failures) == 1 and "did not advance" in failures[0]
    with pytest.raises(RuntimeError, match="did not advance"):
        vu.raise_if_attempt_failed(failures)


def test_attempt_cli_failure_reports_failure(
    _isolate: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """attempt_auto_update returning False (refresh/update rc!=0) is an attempted failure."""
    vdir = _make_cache(_isolate / "cache", ["3.9.4"])
    _write_registry(_isolate, "3.9.4")
    monkeypatch.setattr(vu, "resolve_latest_published", lambda _root, **_kw: "3.9.5")
    monkeypatch.setattr(vu, "attempt_auto_update", lambda _log, _path=None: False)
    failures: list[str] = []
    vu.do_auto_update_if_needed(vdir, lambda _m: None, on_attempt_failed=failures.append)
    assert len(failures) == 1


def test_nothing_behind_is_not_a_failure(
    _isolate: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """User scope already current: no attempt, no failure, no raise."""
    vdir = _make_cache(_isolate / "cache", ["3.9.5"])
    _write_registry(_isolate, "3.9.5")
    monkeypatch.setattr(vu, "resolve_latest_published", lambda _root, **_kw: "3.9.5")

    def must_not_run(_log, _path=None) -> bool:
        raise AssertionError("update attempted although nothing is behind")

    monkeypatch.setattr(vu, "attempt_auto_update", must_not_run)
    failures: list[str] = []
    vu.do_auto_update_if_needed(vdir, lambda _m: None, on_attempt_failed=failures.append)
    assert failures == []
    vu.raise_if_attempt_failed(failures)  # must not raise


def test_published_unresolved_is_not_a_failure(
    _isolate: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GitHub tag unresolvable (offline, no gh): silent, never counted as a failure."""
    vdir = _make_cache(_isolate / "cache", ["3.9.4"])
    _write_registry(_isolate, "3.9.4")
    monkeypatch.setattr(vu, "resolve_latest_published", lambda _root, **_kw: None)
    failures: list[str] = []
    vu.do_auto_update_if_needed(vdir, lambda _m: None, on_attempt_failed=failures.append)
    assert failures == []


# ---------- task_version_update wiring: the Task failcount grows ----------

def _stub_certify(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vu, "resolve_cache_parent", lambda p: p)
    monkeypatch.setattr(vu, "certify_newest_if_clean", lambda *_a, **_kw: None)


def test_task_version_update_no_advance_increments_failcount(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An attempted no-advance run makes Task.run count a failure (failcount 0 -> 1)."""
    _stub_certify(monkeypatch)

    def fake_update(_root, _log, update_log_path=None, on_attempt_failed=None):
        assert on_attempt_failed is not None
        on_attempt_failed("did not advance")
        return (False, "3.9.4", "3.9.5")

    monkeypatch.setattr(vu, "do_auto_update_if_needed", fake_update)
    task = daemon.Task("version-update", 21600, daemon.task_version_update)
    task.run()
    assert task._failcount() == 1


def test_task_version_update_nothing_behind_keeps_failcount_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A run with nothing behind stays a silent success (failcount stays 0)."""
    _stub_certify(monkeypatch)
    monkeypatch.setattr(
        vu, "do_auto_update_if_needed",
        lambda _root, _log, update_log_path=None, on_attempt_failed=None: (False, "3.9.5", "3.9.5"),
    )
    task = daemon.Task("version-update", 21600, daemon.task_version_update)
    task.run()
    assert task._failcount() == 0


# ---------- _consume_version_update_request respects the backoff ----------

def _task_with_streak(calls: list[str], fails: int, last_run: int) -> object:
    task = daemon.Task("version-update", 21600, lambda: calls.append("ran"))
    state.atomic_write(task.failcount_path, str(fails))
    state.atomic_write(task.last_run_path, str(last_run))
    return task


def test_consume_runs_when_two_fails_and_not_due() -> None:
    """failcount 2 (below the Task backoff threshold) and not yet due: the forced run
    still proceeds, so one or two transient failures never hold a release back 6 h."""
    import time
    calls: list[str] = []
    task = _task_with_streak(calls, 2, int(time.time()))
    gs.request_version_update("3.9.4->3.9.5")
    assert daemon._consume_version_update_request([task]) is True
    assert calls == ["ran"]
    assert gs.version_update_requested_present() is False


def test_consume_skips_run_when_three_fails_and_not_due() -> None:
    """failcount 3 (backoff engaged) and the Task not yet due: flag cleared, no run."""
    import time
    calls: list[str] = []
    task = _task_with_streak(calls, 3, int(time.time()))
    gs.request_version_update("3.9.4->3.9.5")
    assert daemon._consume_version_update_request([task]) is True
    assert calls == []
    assert gs.version_update_requested_present() is False


def test_consume_runs_when_failcount_zero() -> None:
    """No failure streak: the forced run proceeds as before, past the cadence."""
    import time
    calls: list[str] = []
    task = _task_with_streak(calls, 0, int(time.time()))
    gs.request_version_update("3.9.4->3.9.5")
    daemon._consume_version_update_request([task])
    assert calls == ["ran"]


def test_consume_runs_when_failing_but_due() -> None:
    """failcount > 0 but the backoff window has elapsed: the run proceeds."""
    calls: list[str] = []
    task = _task_with_streak(calls, 2, 1)
    gs.request_version_update("3.9.4->3.9.5")
    daemon._consume_version_update_request([task])
    assert calls == ["ran"]


def test_consume_runs_when_three_fails_and_due() -> None:
    """failcount 3 (backoff engaged) but the backoff window has elapsed: the run proceeds."""
    calls: list[str] = []
    task = _task_with_streak(calls, 3, 1)
    gs.request_version_update("3.9.4->3.9.5")
    daemon._consume_version_update_request([task])
    assert calls == ["ran"]


# ---------- forced_run_blocked_by_backoff: the pure rule ----------

@pytest.mark.parametrize(
    ("failcount", "until_due", "blocked"),
    [
        (0, 0, False),
        (0, 3600, False),
        (1, 3600, False),
        (2, 3600, False),
        (3, 3600, True),
        (3, 0, False),
        (5, 3600, True),
    ],
)
def test_forced_run_blocked_by_backoff(failcount: int, until_due: int, blocked: bool) -> None:
    """Blocked only from FORCED_RUN_BACKOFF_AFTER_FAILS consecutive failures AND not due."""
    assert vu.forced_run_blocked_by_backoff(failcount, until_due) is blocked


def test_forced_run_threshold_matches_task_backoff() -> None:
    """The forced-run threshold must equal the Task backoff threshold: below it the
    penalty is 0 and until_due is the full interval, so a lower value blocks for 6 h."""
    assert vu.FORCED_RUN_BACKOFF_AFTER_FAILS == daemon._TASK_BACKOFF_AFTER_FAILS
