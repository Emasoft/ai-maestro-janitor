"""Machine verdicts for tickets (TRDD-JM1U649N, owner order 2026-12-04): no ticket waits on a human.

`needs_human` is retired as a CLI close status; `superseded` and `parked` join `resolved` and `invalid`
as terminal, archived (closed/) verdicts the scheduler never dispatches. The CLI runs as a SUBPROCESS,
in an isolated project + HOME, exactly as an agent runs it.
"""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "ticket_cli.py"
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import state  # noqa: E402
import tickets  # noqa: E402

NOW = 1_784_000_000


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """An isolated project + HOME, so no test touches the real ticket queue."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    for cached in (state.project_root, state.janitor_root, state.state_dir, state.log_dir):
        cached.cache_clear()
    yield tmp_path
    for cached in (state.project_root, state.janitor_root, state.state_dir, state.log_dir):
        cached.cache_clear()


def _cli(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(project / "home"),
        "CLAUDE_PROJECT_DIR": str(project),
    }
    return subprocess.run(
        [sys.executable, str(CLI), *args], capture_output=True, text=True, env=env, cwd=project
    )


def _in_progress_ticket() -> tickets.Ticket:
    t, _ = tickets.open_ticket(kind="index-corruption", title="a memgrep index fails validation", now=NOW)
    assert t is not None
    t.status = tickets.IN_PROGRESS
    tickets.save(t)
    return t


def test_close_needs_human_is_retired_exit_2_and_ticket_unchanged(project: Path) -> None:
    t = _in_progress_ticket()

    proc = _cli(project, "close", t.id, "--status", "needs_human", "--resolution", "x")

    assert proc.returncode == 2
    assert (
        "needs_human is retired: close the ticket as resolved, invalid, superseded or parked (TRDD-JM1U649N)"
        in proc.stderr
    )
    after = tickets.load(t.id)
    assert after is not None
    assert after.status == tickets.IN_PROGRESS
    assert after.resolution == t.resolution


@pytest.mark.parametrize("status", ["resolved", "invalid", "superseded", "parked"])
def test_each_verdict_sets_the_status_and_archives_to_closed(project: Path, status: str) -> None:
    t = _in_progress_ticket()

    proc = _cli(project, "close", t.id, "--status", status, "--resolution", "machine verdict with a reason")

    assert proc.returncode == 0, proc.stderr
    after = tickets.load(t.id)
    assert after is not None
    assert after.status == status
    assert (tickets.closed_dir() / f"{t.id}.json").is_file()
    assert not (tickets.tickets_dir() / f"{t.id}.json").exists()


@pytest.mark.parametrize("status", ["superseded", "parked"])
def test_new_verdicts_REFUSE_without_a_reason_and_do_not_mutate(project: Path, status: str) -> None:
    t = _in_progress_ticket()

    proc = _cli(project, "close", t.id, "--status", status, "--resolution", "  ")

    assert proc.returncode == 2 and "REFUSED" in proc.stdout
    after = tickets.load(t.id)
    assert after is not None and after.status == tickets.IN_PROGRESS


@pytest.mark.parametrize("status", [tickets.SUPERSEDED, tickets.PARKED])
def test_new_verdicts_are_terminal_archived_and_never_dispatched(project: Path, status: str) -> None:
    assert status in tickets.TERMINAL
    assert status in tickets.ARCHIVED
    assert status not in tickets.DISPATCHABLE
    t = _in_progress_ticket()
    t.status = status
    t.not_before = 0
    due = tickets.select_due([t], now=NOW + 1, per_fire=5, budget_left=5, inflight=0)
    assert due == []


def test_parked_finding_is_not_reopened_by_its_detector_until_retry(project: Path) -> None:
    """A parked finding must stay closed silently: open_ticket only bumps NON-archived tickets, so without
    a refusal record the detector would open a fresh dispatchable twin on its next fire."""
    t, _ = tickets.open_ticket(kind="index-corruption", title="unfixable here", evidence=["e1"], now=NOW)
    assert t is not None
    assert _cli(project, "close", t.id, "--status", "parked", "--resolution", "no remedy").returncode == 0

    again, _ = tickets.open_ticket(kind="index-corruption", title="unfixable here", evidence=["e1"], now=NOW + 5)
    assert again is None

    assert _cli(project, "retry", t.id).returncode == 0
    reopened = tickets.load(t.id)
    assert reopened is not None and reopened.status == tickets.OPEN
    assert tickets.refusal_for(reopened.dedupe_key, ["e1"]) in (None, "")
