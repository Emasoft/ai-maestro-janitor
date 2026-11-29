"""Memory-dispatch claims age from the claim, and their close steps are bound to the dispatch id.

TRDD-GX5169YH (janitor#385). A dispatch can wait in the pool for days: aged from its stamp it was
already past the 6 h floor when claimed, so it expired mid-pass. And a bare report-path, set-report
or complete could land on a claim that another pass owns, or close an expired record of another pass.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "lib"))

import memory_dispatch_claim as mdc  # noqa: E402

HOUR = 3600
NOW = 2_000_000


def _fixed_cadence(monkeypatch) -> None:
    """Pin every chore cadence so the 6 h floor is what governs (same pin as test_memory_dispatch_claim)."""
    monkeypatch.setattr(mdc.memory_settings, "interval_s_for", lambda chore: 100.0)


def _record(sd: Path, stamped_at: int, chore: str, scope: str) -> tuple[str, dict]:
    dispatch_id = f"{stamped_at}-abcd1234"
    record = {
        "marker": f"[janitor-memory-{chore}]", "intervention": chore, "scope": scope,
        "root": str(sd / f"{scope.lower()}-memory"), "stamped_at": stamped_at,
        "dispatch_id": dispatch_id,
    }
    return dispatch_id, record


def _pending(sd: Path, stamped_at: int, chore: str = "consolidate", scope: str = "LOCAL") -> str:
    """A pending per-dispatch record. Its root does not exist, so it can never be drained."""
    dispatch_id, record = _record(sd, stamped_at, chore, scope)
    (sd / f"{mdc.PENDING_PREFIX}{dispatch_id}.json").write_text(json.dumps(record), encoding="utf-8")
    return dispatch_id


def _claimed(sd: Path, stamped_at: int, chore: str = "repair", scope: str = "LOCAL", claimed_at: int | None = None) -> str:
    """An in-flight CLAIMED record. claimed_at is written only when given: a legacy record has none."""
    dispatch_id, record = _record(sd, stamped_at, chore, scope)
    if claimed_at is not None:
        record["claimed_at"] = claimed_at
    (sd / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json").write_text(json.dumps(record), encoding="utf-8")
    return dispatch_id


def test_a_dispatch_that_waited_two_days_is_not_expired_by_its_claim(tmp_path, monkeypatch):
    _fixed_cadence(monkeypatch)
    dispatch_id = _pending(tmp_path, NOW - 2 * 24 * HOUR)

    payload = mdc.claim_one(tmp_path, "consolidate", now=NOW)

    assert payload is not None and payload["dispatch_id"] == dispatch_id
    claimed = tmp_path / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json"
    assert json.loads(claimed.read_text(encoding="utf-8"))["claimed_at"] == NOW
    assert mdc.expire_stale_claims(tmp_path, now=NOW + HOUR, max_age_s=0) == []
    assert claimed.is_file()


def test_a_claim_expires_six_hours_after_the_claim_not_after_the_stamp(tmp_path, monkeypatch):
    _fixed_cadence(monkeypatch)
    dispatch_id = _pending(tmp_path, NOW - 2 * 24 * HOUR)
    mdc.claim_one(tmp_path, "consolidate", now=NOW)
    claimed = tmp_path / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json"

    assert mdc.expire_stale_claims(tmp_path, now=NOW + HOUR, max_age_s=0) == []
    acted = mdc.expire_stale_claims(tmp_path, now=NOW + 7 * HOUR, max_age_s=0)

    assert [a["dispatch_id"] for a in acted] == [dispatch_id]
    assert acted[0]["status"] == "expired"
    assert not claimed.exists()


def test_a_legacy_claim_without_claimed_at_still_expires_when_stale(tmp_path, monkeypatch):
    _fixed_cadence(monkeypatch)
    dispatch_id = _claimed(tmp_path, NOW - 7 * HOUR)
    now = int(time.time()) + int(mdc._STALE_CLAIM_FLOOR_S) + 600  # the file ctime is now, so the claim is stale at this now

    acted = mdc.expire_stale_claims(tmp_path, now=now, max_age_s=0)

    assert [a["dispatch_id"] for a in acted] == [dispatch_id]


def test_a_fresh_legacy_claim_is_not_expired_by_its_old_stamp(tmp_path, monkeypatch):
    _fixed_cadence(monkeypatch)
    dispatch_id = _claimed(tmp_path, NOW - 2 * 24 * HOUR)
    now = int(time.time())  # read after the write: the file ctime is then at or before now

    assert mdc.expire_stale_claims(tmp_path, now=now, max_age_s=0) == []
    assert (tmp_path / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json").is_file()


def test_a_claim_renamed_after_the_sweep_clock_is_fresh(tmp_path):
    dispatch_id = _claimed(tmp_path, NOW - 2 * 24 * HOUR)
    path = tmp_path / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    now = int(time.time()) - 30  # the rename came after the sweep read its clock: ctime is 30 s ahead

    assert mdc._claim_age_s(record, now=now, path=path) == 0


def test_claim_age_s_helper_reads_the_claim_file(tmp_path):
    dispatch_id = _claimed(tmp_path, NOW - 2 * 24 * HOUR)
    path = tmp_path / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    now = int(time.time()) - 30  # ctime 30 s ahead of now: only the file path makes the age 0

    assert mdc.claim_age_s(tmp_path, dispatch_id, record, now=now) == mdc._claim_age_s(record, now=now, path=path) == 0


def _dispatch_marker_for_fresh_claim(tmp_path, monkeypatch) -> str:
    """Run the dispatch deferral for the split chore with one legacy claim (no claimed_at) written
    just now, under a pending stamp two days old. Returns what the dispatch printed."""
    import dispatch
    import state

    _fixed_cadence(monkeypatch)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch, "_decision_fired", False)
    state.project_root.cache_clear()
    state.janitor_root.cache_clear()
    state.state_dir.cache_clear()
    try:
        sd = state.state_dir()
        sd.mkdir(parents=True, exist_ok=True)
        _claimed(sd, int(time.time()) - 2 * 24 * HOUR, chore="split")
        return dispatch._suppress_stale_memory_markers("[janitor-memory-split]\n")
    finally:
        state.project_root.cache_clear()
        state.janitor_root.cache_clear()
        state.state_dir.cache_clear()


def test_a_fresh_claim_file_with_an_old_stamp_still_defers_the_marker(tmp_path, monkeypatch):
    out = _dispatch_marker_for_fresh_claim(tmp_path, monkeypatch)

    assert "[janitor-memory-split]\n" not in out
    assert "deferred" in out and "split claim is still in flight" in out


def test_the_old_stamp_age_would_not_defer_that_same_marker(tmp_path, monkeypatch):
    import orphaned_memory_maint as omm

    monkeypatch.setattr(
        mdc, "claim_age_s", lambda state_dir, dispatch_id, record, *, now: omm.pending_age_s(record, now=now)
    )

    out = _dispatch_marker_for_fresh_claim(tmp_path, monkeypatch)

    assert "deferred" not in out


def test_a_chore_that_differs_from_the_only_claim_is_refused(tmp_path, capsys):
    dispatch_id = _claimed(tmp_path, NOW - HOUR, chore="repair", claimed_at=NOW - HOUR)
    base = ["--state-dir", str(tmp_path)]

    assert mdc._run_set_report(["report.md", *base, "--chore", "consolidate", "--scope", "LOCAL"]) == 2
    assert mdc._run_complete([*base, "--chore", "consolidate", "--scope", "LOCAL"]) == 2
    assert mdc._run_report_path([*base, "--chore", "consolidate"]) == 1
    assert capsys.readouterr().out == ""
    assert (tmp_path / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json").is_file()


def test_an_id_names_its_own_claim_and_refuses_a_different_chore(tmp_path, capsys):
    dispatch_id = _claimed(tmp_path, NOW - HOUR, chore="repair", claimed_at=NOW - HOUR)
    base = ["--state-dir", str(tmp_path), "--dispatch-id", dispatch_id]

    assert mdc._run_report_path([*base, "--chore", "consolidate"]) == 1
    assert mdc._run_set_report(["report.md", *base, "--chore", "consolidate", "--scope", "LOCAL"]) == 2
    assert mdc._run_complete([*base, "--chore", "consolidate", "--scope", "LOCAL"]) == 2
    assert capsys.readouterr().out == ""
    assert (tmp_path / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json").is_file()


def test_set_report_and_report_path_by_id_reach_the_named_claim(tmp_path, capsys):
    dispatch_id = _claimed(tmp_path, NOW - HOUR, chore="repair", claimed_at=NOW - HOUR)
    base = ["--state-dir", str(tmp_path), "--dispatch-id", dispatch_id]
    report = tmp_path / "report.md"
    report.write_text("notes\n", encoding="utf-8")

    assert mdc._run_set_report([str(report), *base]) == 0
    assert mdc._run_report_path(list(base)) == 0
    assert capsys.readouterr().out.strip() == os.path.abspath(str(report))


def test_an_empty_dispatch_id_is_refused_not_treated_as_absent(tmp_path):
    _claimed(tmp_path, NOW - HOUR, claimed_at=NOW - HOUR)

    assert mdc._run_report_path(["--state-dir", str(tmp_path), "--dispatch-id", ""]) == 1
    assert mdc._run_complete(["--state-dir", str(tmp_path), "--dispatch-id", ""]) == 2


def test_complete_without_an_id_never_closes_an_expired_record(tmp_path, monkeypatch, capsys):
    _fixed_cadence(monkeypatch)
    dispatch_id = _claimed(tmp_path, NOW - 10 * HOUR, chore="repair")
    now = int(time.time()) + int(mdc._STALE_CLAIM_FLOOR_S) + 600  # the file ctime is now, so the claim is stale at this now
    assert [a["status"] for a in mdc.expire_stale_claims(tmp_path, now=now, max_age_s=0)] == ["expired"]
    capsys.readouterr()

    rc = mdc._run_complete(["--state-dir", str(tmp_path), "--chore", "repair", "--scope", "LOCAL"])

    assert rc == 2
    assert "no claim in flight" in capsys.readouterr().err
    assert (tmp_path / f"{mdc.EXPIRED_PREFIX}{dispatch_id}.json").is_file()
    assert not (tmp_path / f"{mdc.DONE_PREFIX}{dispatch_id}.json").exists()


def test_complete_by_the_id_of_an_expired_record_still_closes_it(tmp_path, monkeypatch):
    _fixed_cadence(monkeypatch)
    dispatch_id = _claimed(tmp_path, NOW - 10 * HOUR, chore="repair")
    now = int(time.time()) + int(mdc._STALE_CLAIM_FLOOR_S) + 600  # the file ctime is now, so the claim is stale at this now
    assert [a["status"] for a in mdc.expire_stale_claims(tmp_path, now=now, max_age_s=0)] == ["expired"]

    rc = mdc._run_complete(["--state-dir", str(tmp_path), "--dispatch-id", dispatch_id])

    assert rc == 0
    assert (tmp_path / f"{mdc.DONE_PREFIX}{dispatch_id}.json").is_file()
    assert not (tmp_path / f"{mdc.EXPIRED_PREFIX}{dispatch_id}.json").exists()



def _legacy_claim_threshold_inputs(tmp_path, monkeypatch) -> tuple[str, dict, int]:
    """A LEGACY claim (no claimed_at) stamped two days ago, written just now, under a cadence far above the
    6 h floor, so the dead-header bound (the floor) and the cadence bound are told apart.
    Returns (dispatch_id, record, now) with now read after the write (the file ctime is then at or before it)."""
    monkeypatch.setattr(mdc.memory_settings, "interval_s_for", lambda chore: 100.0 * HOUR)
    dispatch_id = _claimed(tmp_path, int(time.time()) - 2 * 24 * HOUR)
    path = tmp_path / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json"
    record = json.loads(path.read_text(encoding="utf-8"))
    assert "claimed_at" not in record
    return dispatch_id, record, int(time.time())


def test_a_legacy_claim_is_dead_header_only_by_its_ctime_age_not_its_old_stamp(tmp_path, monkeypatch):
    dispatch_id, record, now = _legacy_claim_threshold_inputs(tmp_path, monkeypatch)
    monkeypatch.setattr(mdc, "_is_dead_header_only_claim", lambda *args, **kwargs: True)

    # Written just now: the claim is not yet 6 h old by its file ctime, whatever its stamp says, so the
    # dead-header bound (the floor) must not apply and the longer cadence bound stays.
    assert mdc.claim_threshold_s(tmp_path, dispatch_id, record, now=now) > mdc._STALE_CLAIM_FLOOR_S
    # Seven hours after its ctime it is past the floor and dead, so the bound drops to the floor.
    assert mdc.claim_threshold_s(tmp_path, dispatch_id, record, now=now + 7 * HOUR) == mdc._STALE_CLAIM_FLOOR_S


def test_a_legacy_claim_with_a_live_report_keeps_the_cadence_bound_past_the_floor(tmp_path, monkeypatch):
    dispatch_id, record, now = _legacy_claim_threshold_inputs(tmp_path, monkeypatch)
    monkeypatch.setattr(mdc, "_is_dead_header_only_claim", lambda *args, **kwargs: False)

    assert mdc.claim_threshold_s(tmp_path, dispatch_id, record, now=now + 7 * HOUR) > mdc._STALE_CLAIM_FLOOR_S


def _deferral_with_legacy_claim(tmp_path, monkeypatch, *, hours_later: int, dead_header_only: bool) -> str:
    """Run the dispatch deferral for the split chore with one LEGACY claim (no claimed_at) written just now,
    the clock read `hours_later` hours after that write, and the dead-header-only verdict pinned.
    The cadence is far above the floor, so only the dead-header bound can release the claim."""
    import dispatch
    import state

    monkeypatch.setattr(mdc.memory_settings, "interval_s_for", lambda chore: 100.0 * HOUR)
    monkeypatch.setattr(mdc, "_is_dead_header_only_claim", lambda *args, **kwargs: dead_header_only)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setattr(dispatch, "_decision_fired", False)
    state.project_root.cache_clear()
    state.janitor_root.cache_clear()
    state.state_dir.cache_clear()
    try:
        sd = state.state_dir()
        sd.mkdir(parents=True, exist_ok=True)
        _claimed(sd, int(time.time()) - 2 * 24 * HOUR, chore="split")
        _pending(sd, int(time.time()) - HOUR, chore="split")  # a claimable dispatch, so a released marker passes through
        later = int(time.time()) + hours_later * HOUR
        monkeypatch.setattr(dispatch.time, "time", lambda: later)
        return dispatch._suppress_stale_memory_markers("[janitor-memory-split]\n")
    finally:
        state.project_root.cache_clear()
        state.janitor_root.cache_clear()
        state.state_dir.cache_clear()


def test_the_deferral_releases_a_dead_header_only_legacy_claim_at_the_floor(tmp_path, monkeypatch):
    out = _deferral_with_legacy_claim(tmp_path, monkeypatch, hours_later=7, dead_header_only=True)

    assert "[janitor-memory-split]" in out.splitlines()
    assert "deferred" not in out


def test_the_deferral_keeps_a_live_legacy_claim_past_the_floor(tmp_path, monkeypatch):
    out = _deferral_with_legacy_claim(tmp_path, monkeypatch, hours_later=7, dead_header_only=False)

    assert "[janitor-memory-split]" not in out.splitlines()
    assert "deferred" in out


def test_claim_one_returns_none_when_the_sweep_moved_the_claim_first(tmp_path, monkeypatch, capsys):
    _fixed_cadence(monkeypatch)
    dispatch_id = _pending(tmp_path, NOW - HOUR)
    real_rename = os.rename

    def rename_then_sweep(src, dst):
        real_rename(src, dst)
        real_rename(dst, tmp_path / f"{mdc.EXPIRED_PREFIX}{dispatch_id}.json")  # the stale-claim sweep got there first

    monkeypatch.setattr(mdc.os, "rename", rename_then_sweep)

    assert mdc.claim_one(tmp_path, "consolidate", now=NOW) is None
    assert not (tmp_path / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json").exists()
    assert not list(tmp_path.glob("*.tmp"))
    assert "claim lost to the stale-claim sweep" in capsys.readouterr().err


def test_main_prints_no_claim_id_for_a_claim_the_sweep_moved(tmp_path, monkeypatch, capsys):
    _fixed_cadence(monkeypatch)
    sd = tmp_path / ".janitor" / "state"
    sd.mkdir(parents=True)
    dispatch_id = _pending(sd, NOW - HOUR)
    real_rename = os.rename

    def rename_then_sweep(src, dst):
        real_rename(src, dst)
        real_rename(dst, sd / f"{mdc.EXPIRED_PREFIX}{dispatch_id}.json")

    monkeypatch.setattr(mdc.os, "rename", rename_then_sweep)
    monkeypatch.setattr(sys, "argv", ["memory_dispatch_claim.py", "--state-dir", str(sd), "--chore", "consolidate"])

    assert mdc.main() == 2
    captured = capsys.readouterr()
    assert "CLAIM_ID" not in captured.out
    assert captured.out == ""


def test_dispatch_id_shape_is_the_one_the_scheduler_mints():
    assert mdc._valid_dispatch_id("1764374400-abcd1234")
    for bad in ("", "x", "REPLACE-WITH-CLAIM_ID", "1764374400-ABCD1234", "1764374400-abcd123", "1764374400-abcd12345",
                "../1764374400-abcd1234", "1764374400-abcd1234.json", "a-abcd1234", "1764374400_abcd1234", " 1-abcd1234"):
        assert not mdc._valid_dispatch_id(bad), bad


def test_a_malformed_dispatch_id_is_refused_by_every_id_bound_verb(tmp_path, capsys):
    dispatch_id = _claimed(tmp_path, NOW - HOUR, claimed_at=NOW - HOUR)
    base = ["--state-dir", str(tmp_path), "--dispatch-id", "../escape"]

    assert mdc._run_set_report(["report.md", *base]) == 2
    assert mdc._run_complete(list(base)) == 2
    assert mdc._run_complete(["--state-dir", str(tmp_path), "typo"]) == 2
    assert mdc._run_report_path(list(base)) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.count("malformed dispatch id") == 4
    assert (tmp_path / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json").is_file()
    assert not (tmp_path / "escape.json").exists()


def test_an_unknown_but_well_formed_id_lists_the_ids_in_flight(tmp_path, capsys):
    dispatch_id = _claimed(tmp_path, NOW - HOUR, claimed_at=NOW - HOUR)
    typo = "1999999-deadbeef"
    base = ["--state-dir", str(tmp_path), "--dispatch-id", typo]

    assert mdc._run_set_report(["report.md", *base]) == 2
    assert mdc._run_complete(list(base)) == 2
    assert mdc._run_report_path(list(base)) == 1
    err = capsys.readouterr().err
    assert err.count(f"in flight: {dispatch_id} (repair/LOCAL)") == 3
    assert (tmp_path / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json").is_file()


def test_set_report_and_report_path_by_id_reach_an_expired_record(tmp_path, monkeypatch, capsys):
    _fixed_cadence(monkeypatch)
    dispatch_id = _claimed(tmp_path, NOW - 10 * HOUR, chore="repair")
    now = int(time.time()) + int(mdc._STALE_CLAIM_FLOOR_S) + 600
    assert [a["status"] for a in mdc.expire_stale_claims(tmp_path, now=now, max_age_s=0)] == ["expired"]
    expired = tmp_path / f"{mdc.EXPIRED_PREFIX}{dispatch_id}.json"
    report = tmp_path / "report.md"
    report.write_text("notes\n", encoding="utf-8")
    capsys.readouterr()

    assert mdc._run_set_report([str(report), "--state-dir", str(tmp_path), "--dispatch-id", dispatch_id]) == 0
    assert json.loads(expired.read_text(encoding="utf-8"))["report"] == os.path.abspath(str(report))
    assert not (tmp_path / f"{mdc.CLAIMED_PREFIX}{dispatch_id}.json").exists()
    assert mdc._run_report_path(["--state-dir", str(tmp_path), "--dispatch-id", dispatch_id]) == 0
    captured = capsys.readouterr()
    assert captured.out.strip() == os.path.abspath(str(report))
    assert captured.err.count("had already expired") == 2


def test_set_report_and_report_path_without_an_id_never_reach_an_expired_record(tmp_path, monkeypatch):
    _fixed_cadence(monkeypatch)
    dispatch_id = _claimed(tmp_path, NOW - 10 * HOUR, chore="repair")
    now = int(time.time()) + int(mdc._STALE_CLAIM_FLOOR_S) + 600
    assert [a["status"] for a in mdc.expire_stale_claims(tmp_path, now=now, max_age_s=0)] == ["expired"]

    assert mdc._run_set_report(["report.md", "--state-dir", str(tmp_path), "--chore", "repair", "--scope", "LOCAL"]) == 2
    assert mdc._run_report_path(["--state-dir", str(tmp_path), "--chore", "repair"]) == 1
    expired = tmp_path / f"{mdc.EXPIRED_PREFIX}{dispatch_id}.json"
    assert "report" not in json.loads(expired.read_text(encoding="utf-8"))
