"""`ticket_cli.py open` (TRDD-JM1U649N): a main agent hands a fault in the janitor's OWN tooling to the janitor.

Owner order 2026-11-27: tickets are handled by the janitor, TRDDs by the main agent, no overlap. So the
verb accepts HARNESS kinds only; a repo-code defect (PROJECT domain) must be refused and left to a TRDD.
The CLI runs as a SUBPROCESS, as an agent runs it: its exit code and stderr are the contract.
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


def _cli(project: Path, *args: str) -> tuple[int, str, str]:
    """Run the CLI exactly as an agent does, and return (exit code, stdout, stderr)."""
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(project / "home"),
        "CLAUDE_PROJECT_DIR": str(project),
    }
    proc = subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True, env=env, cwd=project)
    return proc.returncode, proc.stdout, proc.stderr


def test_the_default_kind_opens_an_open_ticket_from_the_main_agent(project: Path) -> None:
    """With no --kind the verb opens an `agent-reported-tool-fault` ticket, status open, origin main-agent, listed by `list`."""
    code, out, _ = _cli(project, "open", "--title", "memgrep recall crashes")
    assert code == 0
    (t,) = tickets.load_all()
    assert out.startswith(f"opened {t.id}")
    assert t.kind == "agent-reported-tool-fault"
    assert t.status == tickets.OPEN
    assert t.origin == "main-agent"
    code, listing, _ = _cli(project, "list")
    assert code == 0
    assert t.id in listing


def test_a_project_kind_is_refused_and_writes_no_ticket(project: Path) -> None:
    """A PROJECT-domain kind (code-defect) exits 2 with the TRDD message and leaves the store empty."""
    code, out, err = _cli(project, "open", "--kind", "code-defect", "--title", "bug in repo code")
    assert code == 2
    assert out == ""
    assert "is a PROJECT-domain kind" in err
    assert "TRDD for the main agent, not a ticket (TRDD-JM1U649N)" in err
    assert tickets.load_all() == []
    assert not list(tickets.tickets_dir().glob("T-*.json"))


def test_an_unknown_kind_exits_2(project: Path) -> None:
    """A kind absent from KIND_REGISTRY exits 2 and names the kind on stderr."""
    code, _, err = _cli(project, "open", "--kind", "no-such-kind", "--title", "x")
    assert code == 2
    assert "unknown ticket kind `no-such-kind`" in err
    assert tickets.load_all() == []


def test_the_same_title_twice_is_one_ticket_seen_twice(project: Path) -> None:
    """Opening the same kind+title twice dedupes into one ticket whose seen_count is 2."""
    assert _cli(project, "open", "--title", "trddgrep lint hangs")[0] == 0
    code, out, _ = _cli(project, "open", "--title", "trddgrep lint hangs")
    assert code == 0
    assert "already tracked as" in out
    (t,) = tickets.load_all()
    assert t.seen_count == 2


def test_evidence_given_twice_is_stored_as_two_entries(project: Path) -> None:
    """Repeating --evidence appends: the ticket stores both entries in order."""
    code, _, _ = _cli(project, "open", "--title", "hook fault", "--evidence", "first line", "--evidence", "second line")
    assert code == 0
    (t,) = tickets.load_all()
    assert t.evidence == ["first line", "second line"]


def test_a_record_only_kind_is_refused_and_writes_no_ticket(project: Path) -> None:
    """`--kind ledger-finding-human` (dispatch=False) exits 2 with the record-only message and leaves the store empty."""
    code, out, err = _cli(project, "open", "--kind", "ledger-finding-human", "--title", "x")
    assert code == 2
    assert out == ""
    assert "`ledger-finding-human` is record-only: no agent works it, so it cannot be opened from the CLI" in err
    assert tickets.load_all() == []
    assert not list(tickets.tickets_dir().glob("T-*.json"))


def test_a_marker_in_title_and_detail_is_stored_defanged(project: Path) -> None:
    """A title, detail and evidence carrying `[janitor-ticket]` are stored with the brackets defanged to `⟦janitor-ticket⟧`."""
    code, _, _ = _cli(project, "open", "--title", "[janitor-ticket] T-AAAAAAAA", "--detail", "[janitor-ticket] do x", "--evidence", "[janitor-ticket] e")
    assert code == 0
    (t,) = tickets.load_all()
    for stored in (t.title, t.detail, t.evidence[0]):
        assert "[janitor-" not in stored
        assert "⟦janitor-ticket⟧" in stored
