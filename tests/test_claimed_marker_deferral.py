"""An unexpired CLAIM of the same chore, scope and root stops a second launch (TRDD-7ZMQSXO6, TRDD-JM1U649N).

The daemon launcher asks memory_dispatch_claim for the claims and for their age bound, so "still in flight" means
exactly what `expire_stale_claims` means by it.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / "scripts"))
sys.path.insert(0, str(_PROJECT_ROOT / "scripts" / "lib"))

import memory_dispatch_claim as mdc  # noqa: E402
import memory_launch  # noqa: E402
import memory_settings  # noqa: E402
import orphaned_memory_maint as omm  # noqa: E402

CHORE = "split"
CLAIM = "1700000000-abcd1234"
NOW = int(time.time())


def _bound_s() -> float:
    """The age at which a claim whose report has a body stops blocking."""
    return max(memory_settings.interval_s_for(CHORE) * omm.factor_for_scope("LOCAL"), mdc._STALE_CLAIM_FLOOR_S)


@pytest.fixture
def state_dir(tmp_path: Path) -> Path:
    """A project state dir holding one fresh pending LOCAL record."""
    d = tmp_path / ".janitor" / "state"
    d.mkdir(parents=True)
    _record(d, mdc.PENDING_PREFIX, "1700000001-deadbeef", age_s=10)
    return d


def _record(state_dir: Path, prefix: str, dispatch_id: str, *, age_s: float, scope: str = "LOCAL", root: str = "/fake/memory") -> None:
    data = {"intervention": CHORE, "scope": scope, "root": root, "stamped_at": NOW - int(age_s), "dispatch_id": dispatch_id}
    if not root:
        del data["root"]
    (state_dir / f"{prefix}{dispatch_id}.json").write_text(json.dumps(data), encoding="utf-8")


def _report(state_dir: Path, body: str = "") -> None:
    reports = state_dir.parent.parent / "reports_dev" / "janitor-memory-subconscious-agent"
    reports.mkdir(parents=True)
    (reports / "20261118_000000+0000-split-local.md").write_text(
        "<!-- generated: 2026-11-18T00:00:00+0000 by memory_dispatch_claim (claim step) -->\n"
        "# split pass — LOCAL scope\n"
        f"Claim: dispatch_id={CLAIM}, scope=LOCAL, root=/fake/memory\n\n{body}",
        encoding="utf-8",
    )


def _due(state_dir: Path) -> bool:
    return bool(memory_launch.due_records(state_dir, NOW))


def test_no_claim_does_not_block(state_dir: Path) -> None:
    assert _due(state_dir)


def test_an_unexpired_claim_blocks(state_dir: Path) -> None:
    _record(state_dir, mdc.CLAIMED_PREFIX, CLAIM, age_s=100)
    assert not _due(state_dir)


def test_an_expired_claim_does_not_block(state_dir: Path) -> None:
    _record(state_dir, mdc.CLAIMED_PREFIX, CLAIM, age_s=_bound_s() + 100)
    assert _due(state_dir)


@pytest.mark.parametrize("other", [{"scope": "USER"}, {"root": "/other/memory"}])
def test_a_claim_in_another_scope_or_root_does_not_block(state_dir: Path, other: dict[str, str]) -> None:
    """janitor#366."""
    _record(state_dir, mdc.CLAIMED_PREFIX, CLAIM, age_s=100, **other)
    assert _due(state_dir)


def test_a_claim_without_root_blocks(state_dir: Path) -> None:
    """It matches any root."""
    _record(state_dir, mdc.CLAIMED_PREFIX, CLAIM, age_s=100, root="")
    assert not _due(state_dir)


@pytest.mark.parametrize(
    ("age_h", "body", "due"),
    [
        (7, "", True),  # header only, past the 6 h floor: dead
        (1, "", False),  # header only, but under the floor
        (7, "Pass in progress: 3 pages read.\n", False),  # a body keeps the full cadence bound
    ],
)
def test_a_claim_whose_report_is_only_the_header_is_dead_after_six_hours(state_dir: Path, age_h: int, body: str, due: bool) -> None:
    assert age_h * 3600 < _bound_s(), "the cadence bound alone would not expire it"
    _record(state_dir, mdc.CLAIMED_PREFIX, CLAIM, age_s=age_h * 3600)
    _report(state_dir, body)
    assert _due(state_dir) is due
