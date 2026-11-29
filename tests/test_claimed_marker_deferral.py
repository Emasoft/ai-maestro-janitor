"""Tests for TRDD-7ZMQSXO6 (a): a heartbeat fire must not dispatch a memory chore that
already has an UNEXPIRED CLAIMED record — the scheduler re-emitting the same
`[janitor-memory-<chore>]` marker while a peer's earlier claim on that chore is still
in flight must defer instead of spawning a second agent onto the same work.

`dispatch._suppress_stale_memory_markers` is extended (never re-implemented) to check
`memory_dispatch_claim`'s CLAIMED pool with the EXACT age/threshold math
`memory_dispatch_claim.expire_stale_claims` applies (max_age_s=0) before it ever reaches
the pre-existing PENDING-pool "claimable" check these tests' siblings
(`tests/test_dispatch_defang.py`) already pin.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / "scripts"))
sys.path.insert(0, str(_PROJECT_ROOT / "scripts" / "lib"))

import dispatch  # noqa: E402
import memory_dispatch_claim as mdc  # noqa: E402
import memory_settings  # noqa: E402
import orphaned_memory_maint as omm  # noqa: E402
import state  # noqa: E402

CHORE = "split"


def _clear_state_cache() -> None:
    state.project_root.cache_clear()
    state.janitor_root.cache_clear()
    state.state_dir.cache_clear()


def _threshold_s(chore: str, scope: str) -> float:
    """The exact expiry threshold `expire_stale_claims` would apply — reused here so
    the fixtures below age a claim past/short of it without depending on the real
    per-day settings' concrete values (only their default in this untouched suite)."""
    cadence_s = memory_settings.interval_s_for(chore)
    factor = omm.factor_for_scope(scope)
    return max(0.0, cadence_s * factor, mdc._STALE_CLAIM_FLOOR_S)


def _write_claimed(state_dir: Path, dispatch_id: str, chore: str, *, stamped_at: int, scope: str = "PROJECT") -> Path:
    state_dir.mkdir(parents=True, exist_ok=True)
    p = state_dir / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json"
    p.write_text(json.dumps({
        "marker": f"[janitor-memory-{chore}]", "intervention": chore,
        "scope": scope, "root": "/fake/project/memory", "stamped_at": stamped_at,
        "claimed_at": stamped_at, "dispatch_id": dispatch_id,
    }), encoding="utf-8")
    return p


def _write_pending(state_dir: Path, dispatch_id: str, chore: str, *, stamped_at: int = 100, scope: str = "PROJECT") -> Path:
    state_dir.mkdir(parents=True, exist_ok=True)
    p = state_dir / f"{mdc.PENDING_PREFIX}{dispatch_id}.json"
    p.write_text(json.dumps({
        "marker": f"[janitor-memory-{chore}]", "intervention": chore,
        "scope": scope, "root": "/fake/project/memory", "stamped_at": stamped_at,
        "dispatch_id": dispatch_id,
    }), encoding="utf-8")
    return p


def test_marker_deferred_when_unexpired_claim_exists(tmp_path, monkeypatch):
    """(1) An unexpired CLAIMED record for the chore drops the marker and prints the
    plain deferral line rendered as `~Nmin`, even with no PENDING record at all."""
    import time

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch, "_decision_fired", False)
    _clear_state_cache()
    try:
        sd = state.state_dir()
        _write_claimed(sd, "100-abcd1234", CHORE, stamped_at=int(time.time()) - 100)
        out = dispatch._suppress_stale_memory_markers("[janitor-memory-split]\n")
        assert "[janitor-memory-split]" not in out.splitlines()
        assert "deferred" in out and "split claim is still in flight" in out
        assert "~1min" in out
    finally:
        _clear_state_cache()


def test_marker_survives_when_only_matching_claim_is_expired(tmp_path, monkeypatch):
    """(2) A CLAIMED record older than its chore's own expiry threshold must not defer
    anything — the marker falls through to the pre-existing PENDING-pool check and
    survives unchanged because a matching pending record is also present."""
    import time

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch, "_decision_fired", False)
    _clear_state_cache()
    try:
        sd = state.state_dir()
        threshold = _threshold_s(CHORE, "PROJECT")
        stale_stamped_at = int(time.time()) - int(threshold) - 1000
        _write_claimed(sd, "50-expiredaaa", CHORE, stamped_at=stale_stamped_at)
        _write_pending(sd, "200-deadbeef", CHORE, stamped_at=100)
        out = dispatch._suppress_stale_memory_markers("[janitor-memory-split]\n")
        assert out == "[janitor-memory-split]\n"
        assert "deferred" not in out
        assert dispatch._decision_fired is False
    finally:
        _clear_state_cache()


def test_marker_unaffected_when_no_claimed_record_exists(tmp_path, monkeypatch):
    """(3) No CLAIMED record at all: behaviour is exactly the pre-existing pending-pool
    gate — unchanged."""
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch, "_decision_fired", False)
    _clear_state_cache()
    try:
        sd = state.state_dir()
        _write_pending(sd, "200-deadbeef", CHORE, stamped_at=100)
        out = dispatch._suppress_stale_memory_markers("[janitor-memory-split]\n")
        assert out == "[janitor-memory-split]\n"
        assert dispatch._decision_fired is False
    finally:
        _clear_state_cache()


def test_deferral_alone_still_prints_the_quiet_token(tmp_path, monkeypatch, capsys):
    """(4) A fire whose only outcome this cycle is the deferral still prints
    `[janitor-quiet]` — a deferral is not an ACTION (TRDD-7ZMQSXO6 (7z-deferral-dedupe)),
    so `_decision_fired` stays False and `_emit_quiet_if_idle` fires normally."""
    import time

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch, "_decision_fired", False)
    _clear_state_cache()
    try:
        sd = state.state_dir()
        _write_claimed(sd, "100-abcd1234", CHORE, stamped_at=int(time.time()) - 100)
        dispatch._suppress_stale_memory_markers("[janitor-memory-split]\n")
        capsys.readouterr()  # discard anything captured incidentally so far
        dispatch._emit_quiet_if_idle()
        assert capsys.readouterr().out == "[janitor-quiet]\n"
    finally:
        _clear_state_cache()


def test_repeated_deferral_line_is_deduped_across_fires(tmp_path, monkeypatch):
    """(5) The SAME claim re-measured on a later fire renders a different `~Nmin` value,
    but `_dedupe_drift_text` still collapses it: the first pass prints the deferral line,
    the second (immediately re-run) pass suppresses it as a repeat of the same condition."""
    import time

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch, "_decision_fired", False)
    _clear_state_cache()
    try:
        sd = state.state_dir()
        _write_claimed(sd, "100-abcd1234", CHORE, stamped_at=int(time.time()) - 100)
        raw = dispatch._suppress_stale_memory_markers("[janitor-memory-split]\n")
        first = dispatch._dedupe_drift_text("memory-maintenance", raw)
        assert "deferred" in first
        second = dispatch._dedupe_drift_text("memory-maintenance", raw)
        assert "deferred" not in second
    finally:
        _clear_state_cache()


def test_claim_in_other_scope_does_not_defer_marker(tmp_path, monkeypatch):
    """(6) A USER-scope claim does not defer a marker whose next pending record is LOCAL (janitor#366)."""
    import time

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch, "_decision_fired", False)
    _clear_state_cache()
    try:
        sd = state.state_dir()
        now = int(time.time())
        _write_claimed(sd, "100-abcd1234", CHORE, stamped_at=now - 100, scope="USER")
        _write_pending(sd, "200-deadbeef", CHORE, stamped_at=now - 50, scope="LOCAL")
        out = dispatch._suppress_stale_memory_markers("[janitor-memory-split]\n")
        assert out == "[janitor-memory-split]\n"
        assert "deferred" not in out
    finally:
        _clear_state_cache()


def _write_report(project: Path, dispatch_id: str, body: str = "") -> Path:
    reports = project / "reports_dev" / "janitor-memory-subconscious-agent"
    reports.mkdir(parents=True, exist_ok=True)
    path = reports / f"20261118_000000+0000-split-project-{dispatch_id}.md"
    path.write_text(
        "<!-- generated: 2026-11-18T00:00:00+0000 by memory_dispatch_claim (claim step) -->\n"
        "# split pass — PROJECT scope\n"
        f"Claim: dispatch_id={dispatch_id}, scope=PROJECT, root=/fake/project/memory\n\n" + body,
        encoding="utf-8",
    )
    return path


def _write_claimed_without_root(state_dir: Path, dispatch_id: str, chore: str, *, stamped_at: int) -> Path:
    state_dir.mkdir(parents=True, exist_ok=True)
    p = state_dir / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json"
    p.write_text(json.dumps({
        "marker": f"[janitor-memory-{chore}]", "intervention": chore,
        "scope": "PROJECT", "stamped_at": stamped_at, "claimed_at": stamped_at,
        "dispatch_id": dispatch_id,
    }), encoding="utf-8")
    return p


def test_seven_hour_header_only_claim_does_not_defer_and_is_expired(tmp_path, monkeypatch):
    """(8) A 7 h header-only claim in the same scope and root does not defer the marker, and expire_stale_claims expires it."""
    import time

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch, "_decision_fired", False)
    _clear_state_cache()
    try:
        sd = state.state_dir()
        now = int(time.time())
        seven_h = 7 * 3600
        assert seven_h < _threshold_s(CHORE, "PROJECT")  # the cadence bound alone would not expire it
        _write_claimed(sd, "100-abcd1234", CHORE, stamped_at=now - seven_h)
        _write_report(tmp_path, "100-abcd1234")
        _write_pending(sd, "200-deadbeef", CHORE, stamped_at=now - 10)
        out = dispatch._suppress_stale_memory_markers("[janitor-memory-split]\n")
        assert out == "[janitor-memory-split]\n"
        acted = mdc.expire_stale_claims(sd, now, max_age_s=0)
        assert [(entry["dispatch_id"], entry["status"]) for entry in acted] == [("100-abcd1234", "expired")]
        assert (sd / f"{mdc.EXPIRED_PREFIX}100-abcd1234.json").exists()
    finally:
        _clear_state_cache()


def test_header_only_claim_under_six_hours_still_defers(tmp_path, monkeypatch):
    """(9) A 1 h header-only claim still defers the marker, because the 6 h floor has not passed."""
    import time

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch, "_decision_fired", False)
    _clear_state_cache()
    try:
        sd = state.state_dir()
        now = int(time.time())
        _write_claimed(sd, "100-abcd1234", CHORE, stamped_at=now - 3600)
        _write_report(tmp_path, "100-abcd1234")
        _write_pending(sd, "200-deadbeef", CHORE, stamped_at=now - 10)
        out = dispatch._suppress_stale_memory_markers("[janitor-memory-split]\n")
        assert "[janitor-memory-split]" not in out.splitlines()
        assert "deferred" in out
        assert (sd / f"{mdc.CLAIMED_PREFIX}100-abcd1234.json").exists()
    finally:
        _clear_state_cache()


def test_seven_hour_claim_with_body_past_header_still_defers(tmp_path, monkeypatch):
    """(10) A 7 h claim whose report has content past the header keeps its cadence bound and still defers the marker."""
    import time

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch, "_decision_fired", False)
    _clear_state_cache()
    try:
        sd = state.state_dir()
        now = int(time.time())
        seven_h = 7 * 3600
        assert seven_h < _threshold_s(CHORE, "PROJECT")  # the cadence bound alone would not expire it
        _write_claimed(sd, "100-abcd1234", CHORE, stamped_at=now - seven_h)
        _write_report(tmp_path, "100-abcd1234", body="Pass in progress: 3 pages read.\n")
        _write_pending(sd, "200-deadbeef", CHORE, stamped_at=now - 10)
        out = dispatch._suppress_stale_memory_markers("[janitor-memory-split]\n")
        assert "[janitor-memory-split]" not in out.splitlines()
        assert "deferred" in out
        assert (sd / f"{mdc.CLAIMED_PREFIX}100-abcd1234.json").exists()
    finally:
        _clear_state_cache()


def test_claim_without_root_still_defers_the_marker(tmp_path, monkeypatch):
    """(11) A fresh claim with no root field still defers the marker, because it matches any root."""
    import time

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch, "_decision_fired", False)
    _clear_state_cache()
    try:
        sd = state.state_dir()
        now = int(time.time())
        _write_claimed_without_root(sd, "100-abcd1234", CHORE, stamped_at=now - 100)
        _write_pending(sd, "200-deadbeef", CHORE, stamped_at=now - 50)
        out = dispatch._suppress_stale_memory_markers("[janitor-memory-split]\n")
        assert "[janitor-memory-split]" not in out.splitlines()
        assert "deferred" in out
    finally:
        _clear_state_cache()

