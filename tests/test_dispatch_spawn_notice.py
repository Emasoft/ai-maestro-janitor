"""A running session is told of its own process storm at its next heartbeat (TRDD-JA7BSWQK)."""

from __future__ import annotations

import importlib.util
import sys
import time
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "lib"))


@pytest.fixture
def dispatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """dispatch.py loaded against temporary folders, with no detector, no daemon and no guard."""
    (tmp_path / "project").mkdir()
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path / "project"))
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(tmp_path / "global"))
    monkeypatch.setenv("JANITOR_CONTROL_DIR", str(tmp_path / "control"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for name in ("CLAUDE_PLUGIN_OPTION_HEARTBEAT_VERBOSE", "JANITOR_BG_SESSION", "AIMAESTRO_AGENT"):
        monkeypatch.delenv(name, raising=False)
    import state

    for _, name in state._PANE_ID_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    for stale in ("dispatch", "global_state", "state"):
        sys.modules.pop(stale, None)
    spec = importlib.util.spec_from_file_location("dispatch_spawn_notice", str(_ROOT / "scripts" / "dispatch.py"))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "_DETECTORS", [])
    monkeypatch.setattr(module.gs, "ensure_daemon_running", lambda *_a, **_k: None)
    monkeypatch.setattr(module, "_phase_guard_branch_protection", lambda: None)
    return module


def finding(dispatch: Any, msg: str, *, age: int = 0, code: str = "STORM-003", src: str = "spawn-watch") -> None:
    dispatch.findings_ledger.record(sev="MEDIUM", code=code, src=src, msg=msg, now=int(time.time()) - age)


def fire(dispatch: Any, capsys: pytest.CaptureFixture[str]) -> list[str]:
    """One whole heartbeat fire; its stdout lines."""
    capsys.readouterr()
    assert dispatch.main() == 0
    return capsys.readouterr().out.splitlines()


def shown(lines: list[str]) -> list[str]:
    return [line for line in lines if "(spawn-watch)" in line]


def test_a_finding_reaches_stdout_once_beside_the_quiet_token(dispatch: Any, capsys: Any) -> None:
    finding(dispatch, "own command in proj: 52 starts/s", age=60)
    finding(dispatch, "something else", src="daemon", age=60)
    lines = fire(dispatch, capsys)
    assert len(shown(lines)) == 1
    assert shown(lines)[0].startswith("[findings] MEDIUM STORM-003 (spawn-watch): own command in proj")
    assert "[janitor-quiet]" in lines
    assert not any("something else" in line for line in lines)
    assert not shown(fire(dispatch, capsys))


def test_the_line_goes_through_the_real_detector_filters(
    dispatch: Any, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, list[str]] = {}

    def spy(name: str) -> None:
        real = getattr(dispatch, name)

        def wrapper(*args: str) -> str:
            seen.setdefault(name, []).append(args[-1])
            return real(*args)

        monkeypatch.setattr(dispatch, name, wrapper)

    for name in ("_quiet_filter", "_drop_ticketed_blocks", "_drop_suppressed_lines"):
        spy(name)
    finding(dispatch, "filtered storm")
    lines = shown(fire(dispatch, capsys))
    assert len(lines) == 1
    assert seen == {name: [lines[0]] for name in ("_quiet_filter", "_drop_ticketed_blocks", "_drop_suppressed_lines")}


def test_a_newer_finding_is_shown_and_the_shown_ones_are_not(dispatch: Any, capsys: Any) -> None:
    finding(dispatch, "older storm", age=120)
    finding(dispatch, "first storm", age=60)
    fire(dispatch, capsys)
    finding(dispatch, "second storm")
    lines = shown(fire(dispatch, capsys))
    assert len(lines) == 1 and "second storm" in lines[0]


def test_two_findings_of_one_second_are_each_shown_once(dispatch: Any, capsys: Any) -> None:
    now = int(time.time()) - 30
    dispatch.findings_ledger.record(sev="MEDIUM", code="STORM-003", src="spawn-watch", msg="one storm", now=now)
    first = shown(fire(dispatch, capsys))
    dispatch.findings_ledger.record(sev="MEDIUM", code="STORM-003", src="spawn-watch", msg="other storm", now=now)
    second = shown(fire(dispatch, capsys))
    assert len(first) == 1 and "one storm" in first[0]
    assert len(second) == 1 and "other storm" in second[0]
    assert not shown(fire(dispatch, capsys))


def test_the_first_run_shows_only_the_last_24_hours(dispatch: Any, capsys: Any) -> None:
    finding(dispatch, "old storm", age=86400 + 600)
    finding(dispatch, "new storm", age=600)
    lines = shown(fire(dispatch, capsys))
    assert len(lines) == 1 and "new storm" in lines[0]


def test_an_ignored_code_is_not_shown(dispatch: Any, capsys: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    finding(dispatch, "ignored storm")
    finding(dispatch, "wanted storm", code="STORM-004")
    monkeypatch.setattr(dispatch.findings_ledger, "is_suppressed", lambda code, *_a: code == "STORM-003")
    lines = shown(fire(dispatch, capsys))
    assert len(lines) == 1 and "wanted storm" in lines[0]


def test_a_broken_ledger_does_not_break_the_fire(dispatch: Any, capsys: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    finding(dispatch, "good storm")
    with dispatch.findings_ledger.ledger_path().open("a") as handle:
        handle.write("not json\n[1]\n{\"src\": \"spawn-watch\", \"ts\": \"soon\"}\n{\"src\": \"spawn-watch\", \"ts\": 9e12}\n")
    assert len(shown(fire(dispatch, capsys))) == 1

    def fail(*_a: object) -> list[dict[str, Any]]:
        raise OSError("unreadable")

    monkeypatch.setattr(dispatch.findings_ledger, "entries", fail)
    assert "[janitor-quiet]" in fire(dispatch, capsys)
