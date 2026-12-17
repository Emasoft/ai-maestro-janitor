"""janitor#376: a proposal card living in the LOCAL design root (.claude/local/design/proposals/) is seen and approved.

The LOCAL root is where machine-state cards belong (their evidence is the machine-local findings ledger, and an
untracked file in the tracked design/proposals/ blocks publish.py clean-tree stage). The card is moved there by
the test (the writer is `ticket_proposal.propose`); these tests pin that the readers and `approve` handle it.
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DETECTOR = ROOT / "scripts" / "detectors" / "ledger-to-card.py"
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import findings_ledger  # noqa: E402
import issue_catalog  # noqa: E402
import state  # noqa: E402
import ticket_proposal  # noqa: E402
import tickets  # noqa: E402
import trdd_common  # noqa: E402

NOW = 1_784_000_000

_spec = importlib.util.spec_from_file_location("ledger_to_card_376_under_test", DETECTOR)
assert _spec is not None and _spec.loader is not None
mod = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = mod
_spec.loader.exec_module(mod)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(tmp_path / "gs"))
    for cached in (state.project_root, state.janitor_root, state.state_dir, state.log_dir):
        cached.cache_clear()
    yield tmp_path
    for cached in (state.project_root, state.janitor_root, state.state_dir, state.log_dir):
        cached.cache_clear()


def _local_proposal(project: Path) -> tuple[str, Path]:
    """Author a proposal, then move it into the LOCAL proposals folder. Returns (uid, local path)."""
    res = ticket_proposal.propose(
        kind="security-workflow",
        title="a package-manager safety knob is disabled",
        detail="config disables a supply-chain safeguard",
        evidence=["package.json", ".npmrc"],
        severity="medium",
        dedupe_key="LEDGER:ADVISORY-DIRTY-TREE:dirty-tree",
        origin="ledger-to-card",
        project_dir=str(project),
        now=NOW,
    )
    assert res is not None
    uid = res[0]
    (src,) = sorted((project / "design" / "proposals").glob("TRDD-*.md"))
    trdd_common.ensure_local_design(str(project))
    dest = project / ".claude" / "local" / "design" / "proposals" / src.name
    src.rename(dest)
    return uid, dest


def test_known_card_uids_sees_a_local_proposal(project: Path) -> None:
    uid, _ = _local_proposal(project)
    assert uid.upper() in mod._known_card_uids()


def test_approve_finds_and_promotes_a_local_proposal_inside_the_local_root(project: Path) -> None:
    uid, local_path = _local_proposal(project)
    ok, msg = ticket_proposal.approve(f"TRDD-{uid}", project_dir=str(project), now=NOW)
    assert ok, msg
    local_tasks = project / ".claude" / "local" / "design" / "tasks"
    assert (local_tasks / local_path.name).is_file(), "promoted within the LOCAL root (proposals -> tasks)"
    assert not local_path.exists()
    assert not (project / "design" / "tasks").exists(), "nothing may be written into the PROJECT design root"
    assert "\ncolumn: planned\n" in (local_tasks / local_path.name).read_text(encoding="utf-8")
    assert len(tickets.load_all()) == 1


def test_approve_cli_finds_a_local_proposal(project: Path) -> None:
    import subprocess

    uid, local_path = _local_proposal(project)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(project / "home"), "CLAUDE_PROJECT_DIR": str(project), "JANITOR_GLOBAL_STATE_DIR": str(project / "gs")}
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "ticket_cli.py"), "approve", f"TRDD-{uid}"], capture_output=True, text=True, env=env, cwd=project)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (project / ".claude" / "local" / "design" / "tasks" / local_path.name).is_file()

def test_a_ledger_to_card_card_lands_in_the_local_root_not_the_tracked_design(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import time

    end = int(time.time()) - 10
    for i in range(3):
        findings_ledger.record(sev="LOW", code="ADVISORY-STALE-STASH", src="stale-stash", msg=f"occurrence {i}", ref="-", now=end - 7200 + i * 3600)
    assert mod.main() == 0
    assert capsys.readouterr().out == "", "no approval line any more (TRDD-PMCQ2765)"
    local = sorted((project / ".claude" / "local" / "design" / "proposals").glob("TRDD-*.md"))
    assert len(local) == 1
    assert not (project / "design" / "proposals").exists() or list((project / "design" / "proposals").glob("TRDD-*.md")) == []


def test_raise_issue_without_a_scope_still_writes_the_project_design_root(project: Path) -> None:
    r = issue_catalog.raise_issue("LEDGER-002", where="X from y", evidence=["X", "y"], dedupe_key="LEDGER:X:y", found="3 ledger entries", project_dir=str(project), now=NOW)
    assert r.ok and r.trdd, r.why
    assert len(list((project / "design" / "proposals").glob("TRDD-*.md"))) == 1
    assert not (project / ".claude" / "local" / "design" / "proposals").exists() or list((project / ".claude" / "local" / "design" / "proposals").glob("TRDD-*.md")) == []


def test_raise_issue_with_design_scope_local_writes_the_local_root(project: Path) -> None:
    r = issue_catalog.raise_issue("LEDGER-002", where="X from y", evidence=["X", "y"], dedupe_key="LEDGER:X:y", found="3 ledger entries", project_dir=str(project), now=NOW, design_scope="local")
    assert r.ok and r.trdd, r.why
    assert len(list((project / ".claude" / "local" / "design" / "proposals").glob("TRDD-*.md"))) == 1
    assert not (project / "design" / "proposals").exists() or list((project / "design" / "proposals").glob("TRDD-*.md")) == []
