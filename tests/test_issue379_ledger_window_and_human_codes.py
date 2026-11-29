"""janitor#379: ledger-to-card routes legacy human-only codes to the HUMAN group and counts repeats only inside a window.

Real findings ledger in a tmp project; `_candidates` runs in-process (only env paths and the clock are patched).
"""

from __future__ import annotations

import importlib.util
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DETECTOR = ROOT / "scripts" / "detectors" / "ledger-to-card.py"
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import findings_ledger  # noqa: E402
import state  # noqa: E402

_spec = importlib.util.spec_from_file_location("ledger_to_card_379_under_test", DETECTOR)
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


def _seed(code: str, src: str, *, age_s: int, n: int = 3, span: int = 7200, sev: str = "HIGH") -> None:
    """`n` rows (no `actor` field: legacy shape) spread over `span` s, the newest `age_s` seconds old."""
    end = int(time.time()) - age_s
    for i in range(n):
        findings_ledger.record(sev=sev, code=code, src=src, msg=f"{code} {i}", ref="-", now=end - span + i * (span // max(1, n - 1)))


def test_legacy_fleet_decline_stall_rows_without_actor_go_to_the_human_group(project: Path) -> None:
    _seed("FLEET-DECLINE-STALL", "daemon", age_s=10)
    assert all("actor" not in e for e in findings_ledger.entries()), "the rows must be legacy-shaped"
    (c,) = mod._candidates()
    assert c.group == mod.HUMAN and c.code == "LEDGER-003"


def test_a_janitor_src_code_outside_the_human_table_still_routes_by_src(project: Path) -> None:
    _seed("HOOK-TIMEOUT-SCAN", "hook-timeout-scan", age_s=10)
    (c,) = mod._candidates()
    assert c.group == mod.JANITOR


def test_every_human_only_writer_code_is_in_the_table() -> None:
    assert {"FLEET-DECLINE-STALL", "ITERM-AUTOMATION-TCC", "REPO-OUTSIDE-PUBLISH", "REPO-RELEASE-GAP"} <= mod._HUMAN_ONLY_CODES


def test_three_rows_older_than_the_window_are_not_a_candidate(project: Path) -> None:
    _seed("RESUME-ORPHANED", "orphaned-resume-flag", age_s=mod.REPEAT_WINDOW_SECS + 86400)
    assert mod._candidates() == []


def test_three_recent_rows_are_a_candidate(project: Path) -> None:
    _seed("RESUME-ORPHANED", "orphaned-resume-flag", age_s=60)
    (c,) = mod._candidates()
    assert c.ledger_code == "RESUME-ORPHANED" and c.count == 3


def test_only_rows_inside_the_window_count_toward_a_repeat(project: Path) -> None:
    """2 old rows + 1 recent row = 1 counted row: not a repeat (the old rows are history)."""
    _seed("RESUME-ORPHANED", "orphaned-resume-flag", age_s=mod.REPEAT_WINDOW_SECS + 86400, n=2)
    _seed("RESUME-ORPHANED", "orphaned-resume-flag", age_s=60, n=1)
    assert mod._candidates() == []


def test_in_window_boundary_and_non_numeric_ts() -> None:
    now = 2_000_000_000
    assert mod._in_window({"ts": now - mod.REPEAT_WINDOW_SECS}, now)
    assert not mod._in_window({"ts": now - mod.REPEAT_WINDOW_SECS - 1}, now)
    assert not mod._in_window({}, now)
    assert not mod._in_window({"ts": "1999999999"}, now)
    assert not mod._in_window({"ts": None}, now)
