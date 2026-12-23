"""Tests for the orphaned-memory-maint decision layer + detector (issue #238,
TRDD-2112XCKO).

A dropped memory-maintenance pass looks IDENTICAL to a completed one from the
scheduler's own state — nothing deletes `memory-maint-pending.json` when the
dispatched agent finishes. What proves a drop is (1) no NEWER dispatch of the same
(intervention, scope, root) has landed since (`pending_is_current`), combined with
(2) the record's age exceeding several multiples of its own cadence (`is_orphaned`).
Pure logic is tested directly; the end-to-end shape (dedupe + the findings ledger) is
tested by running the real detector as a subprocess, exactly like its sibling
`orphaned-resume-flag` (test_orphaned_resume.py).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent / "scripts" / "lib"))
sys.path.insert(0, str(_HERE.parent / "scripts"))

import memory_dispatch_claim  # noqa: E402
import orphaned_memory_maint as omm  # noqa: E402

_NOW = 1_800_000_000

# ── read_pending ──────────────────────────────────────────────────────────────


def test_read_pending_absent_file_is_healthy_not_malformed(tmp_path):
    payload, malformed = omm.read_pending(tmp_path)
    assert payload is None
    assert malformed is False


def test_read_pending_malformed_json_is_a_finding(tmp_path):
    (tmp_path / omm.PENDING_NAME).write_text("{ not json", encoding="utf-8")
    payload, malformed = omm.read_pending(tmp_path)
    assert payload is None
    assert malformed is True


def test_read_pending_missing_required_field_is_malformed(tmp_path):
    (tmp_path / omm.PENDING_NAME).write_text(
        json.dumps({"marker": "[janitor-memory-repair]", "stamped_at": 123}),
        encoding="utf-8",
    )
    payload, malformed = omm.read_pending(tmp_path)
    assert payload is None
    assert malformed is True


def test_read_pending_well_formed_payload(tmp_path):
    (tmp_path / omm.PENDING_NAME).write_text(
        json.dumps({
            "marker": "[janitor-memory-repair]", "intervention": "repair",
            "scope": "LOCAL", "root": str(tmp_path / "x"), "stamped_at": 100, "dispatch_id": "d1",
        }),
        encoding="utf-8",
    )
    payload, malformed = omm.read_pending(tmp_path)
    assert malformed is False
    assert payload is not None
    assert payload["intervention"] == "repair"
    assert payload["scope"] == "LOCAL"


# ── pure decisions ───────────────────────────────────────────────────────────


def test_pending_age_s_never_negative():
    assert omm.pending_age_s({"stamped_at": _NOW}, now=_NOW - 5) == 0
    assert omm.pending_age_s({"stamped_at": _NOW - 100}, now=_NOW) == 100


def test_pending_is_current_true_when_no_newer_dispatch():
    payload = {"stamped_at": 1000}
    assert omm.pending_is_current(payload, last_run=1000)
    assert omm.pending_is_current(payload, last_run=0)


def test_pending_is_current_false_when_superseded_elsewhere():
    """A later dispatch of the SAME key (this project or another) proves the corpus
    WAS attended to — this stale record must not be reported."""
    payload = {"stamped_at": 1000}
    assert not omm.pending_is_current(payload, last_run=2000)


def test_pending_is_current_false_on_garbage_payload():
    assert not omm.pending_is_current({}, last_run=0)


def test_is_orphaned_needs_age_past_factor_times_cadence():
    assert not omm.is_orphaned(0, 100.0, factor=3)
    assert not omm.is_orphaned(299, 100.0, factor=3)
    assert omm.is_orphaned(300, 100.0, factor=3)
    assert omm.is_orphaned(3000, 100.0, factor=3)


def test_is_orphaned_disabled_intervention_never_orphans():
    """cadence == inf means the intervention is at 0/day — nothing was ever
    expected to run again, so an ancient record is simply history."""
    assert not omm.is_orphaned(10_000_000, math.inf, factor=3)
    assert not omm.is_orphaned(10_000_000, 0.0, factor=3)


def test_factor_for_scope_local_is_tighter():
    """LOCAL has no other session to recover it (#238's core finding) — tighter
    bound than USER/PROJECT, which a healthy peer session can re-dispatch."""
    assert omm.factor_for_scope("LOCAL") == omm.LOCAL_FACTOR
    assert omm.factor_for_scope("local") == omm.LOCAL_FACTOR  # case-insensitive
    assert omm.factor_for_scope("USER") == omm.DEFAULT_FACTOR
    assert omm.factor_for_scope("PROJECT") == omm.DEFAULT_FACTOR
    assert omm.factor_for_scope("LOCAL", local=1, default=5) == 1
    assert omm.factor_for_scope("USER", local=1, default=5) == 5


@pytest.mark.parametrize("scope", ["LOCAL", "USER"])
def test_format_finding_says_what_the_daemon_did(scope):
    """Restarting a session or re-arming it no longer dispatches anything, so the line must not advise it."""
    msg = omm.format_finding("repair", scope, 7200, 3600.0)
    assert "2.0h" in msg and "launched an agent for it 2 times and none claimed it" in msg
    assert "janitor-arm" not in msg and "restart" not in msg


def test_format_finding_handles_disabled_cadence():
    msg = omm.format_finding("split", "PROJECT", 100000, math.inf)
    assert "disabled" in msg


# ── end-to-end: the real detector as a subprocess ───────────────────────────

_DETECTOR = _HERE.parent / "scripts" / "detectors" / "orphaned-memory-maint.py"


def _stamp_last_run(gstate: Path, intervention: str, scope: str, root: str, ts: int) -> None:
    """Write the same machine-wide last-run stamp `memory_settings.mark_ran` would,
    without importing the module under a different env — the file SHAPE is the
    contract (`scripts/lib/memory_settings.py::_stamp_path`/`mark_ran`)."""
    gstate.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256(root.encode("utf-8")).hexdigest()[:12]
    (gstate / f"memory-maint-{intervention}-{scope}-{h}.last-run.ts").write_text(
        str(int(ts)), encoding="utf-8"
    )

def _mark_launched(state_dir: Path, dispatch_id: str, launches: int, *, ago_s: int = 2 * 3600) -> None:
    marks = omm.read_launched(state_dir)
    marks[dispatch_id] = (launches, int(time.time()) - ago_s)
    (state_dir / omm.LAUNCHED_NAME).write_text(json.dumps(marks), encoding="utf-8")


def _write_pending(
    state_dir: Path, *, intervention: str, scope: str, root: str, stamped_at: int, launches: int = 2, dispatch_id: str = "d1",
) -> None:
    """The legacy slot. `launches`: how often the daemon launched an agent for it (2 is the limit)."""
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / omm.PENDING_NAME).write_text(
        json.dumps({
            "marker": f"[janitor-memory-{intervention}]", "intervention": intervention,
            "scope": scope, "root": root, "stamped_at": stamped_at, **({"dispatch_id": dispatch_id} if dispatch_id else {}),
        }),
        encoding="utf-8",
    )
    _mark_launched(state_dir, dispatch_id, launches)


def _write_pool_pending(
    state_dir: Path, *, dispatch_id: str, intervention: str, scope: str, root: str, stamped_at: int, launches: int = 2, **extra: object,
) -> None:
    """A per-dispatch pool record (`_write_pending` in memory-maintenance.py), the
    shape `memory_dispatch_claim.candidates()` enumerates — distinct from the legacy
    fixed-slot `_write_pending` helper above."""
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / f"{memory_dispatch_claim.PENDING_PREFIX}{dispatch_id}.json").write_text(
        json.dumps({
            "marker": f"[janitor-memory-{intervention}]", "intervention": intervention,
            "scope": scope, "root": root, "stamped_at": stamped_at, "dispatch_id": dispatch_id,
            "state_dir": str(state_dir.resolve()), **extra,
        }),
        encoding="utf-8",
    )
    _mark_launched(state_dir, dispatch_id, launches)


def _write_settings(settings_dir: Path, **values: object) -> None:
    settings_dir.mkdir(parents=True, exist_ok=True)
    (settings_dir / "memory-settings.json").write_text(
        json.dumps(values, indent=2, sort_keys=True), encoding="utf-8"
    )


def _run(home: Path, project: Path, gstate: Path, settings: Path, **extra: str) -> str:
    env = dict(os.environ)
    env["HOME"] = str(home)
    env["CLAUDE_PROJECT_DIR"] = str(project)
    env["JANITOR_GLOBAL_STATE_DIR"] = str(gstate)
    env["JANITOR_MEMORY_SETTINGS_DIR"] = str(settings)
    env.pop("CLAUDE_PLUGIN_OPTION_ORPHANED_MEMORY_MAINT_INTERVAL", None)
    env.update(extra)
    res = subprocess.run(
        [sys.executable, str(_DETECTOR)], capture_output=True, text=True, env=env, timeout=60,
    )
    if res.returncode != 0:
        raise AssertionError(f"detector exited {res.returncode}; stderr:\n{res.stderr}")
    return res.stdout


def _ledger_lines(project: Path) -> list[str]:
    p = project / ".janitor" / "state" / "findings-ledger.ndjsonl"
    return [ln for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()] if p.exists() else []


def _fixture(tmp_path):
    home = tmp_path / "home"
    project = tmp_path / "project"
    project.mkdir(parents=True, exist_ok=True)
    gstate = tmp_path / "gstate"
    settings = tmp_path / "settings"
    state_dir = project / ".janitor" / "state"
    return home, project, gstate, settings, state_dir


def test_no_pending_file_is_silent(tmp_path):
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    _write_settings(settings, repair_per_day=1000.0)
    out = _run(home, project, gstate, settings)
    assert out == ""
    assert _ledger_lines(project) == []


def test_fresh_pending_is_silent(tmp_path):
    """1x cadence old — a hiccup, not a drop."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)  # cadence ~86.4s
    now = int(time.time())
    _write_pending(state_dir, intervention="repair", scope="LOCAL", root=root, stamped_at=now - 10)
    _stamp_last_run(gstate, "repair", "LOCAL", root, now - 10)
    out = _run(home, project, gstate, settings)
    assert out == ""
    assert _ledger_lines(project) == []


def test_orphaned_local_pending_alarms(tmp_path):
    """LOCAL, current (no newer dispatch), well past its 1x-cadence bound -> a
    HIGH MEMPASS-ORPHANED entry naming the stranding."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)  # cadence ~86.4s, LOCAL factor 1
    now = int(time.time())
    old = now - 500  # well past 86.4s
    _write_pending(state_dir, intervention="repair", scope="LOCAL", root=root, stamped_at=old)
    _stamp_last_run(gstate, "repair", "LOCAL", root, old)

    out = _run(home, project, gstate, settings)

    assert "orphaned-memory-maint" in out
    assert "LOCAL" in out and "none claimed it" in out
    lines = _ledger_lines(project)
    assert len(lines) == 1
    assert '"MEMPASS-ORPHANED"' in lines[0]


def test_superseded_elsewhere_does_not_alarm(tmp_path):
    """A NEWER machine-wide dispatch of the same key (simulating a healthy peer
    session re-running it) proves the corpus was attended to — must stay silent
    even though THIS record, personally, is ancient."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, consolidation_per_day=1000.0)
    now = int(time.time())
    old = now - 500
    _write_pending(state_dir, intervention="consolidate", scope="USER", root=root, stamped_at=old)
    _stamp_last_run(gstate, "consolidate", "USER", root, now - 5)  # newer than stamped_at

    out = _run(home, project, gstate, settings)

    assert out == ""
    assert _ledger_lines(project) == []


def test_disabled_intervention_never_orphans(tmp_path):
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, harvest_per_day=0.0)  # disabled -> cadence == inf
    now = int(time.time())
    old = now - 10_000_000
    _write_pending(state_dir, intervention="harvest", scope="LOCAL", root=root, stamped_at=old)
    _stamp_last_run(gstate, "harvest", "LOCAL", root, old)

    out = _run(home, project, gstate, settings)

    assert out == ""
    assert _ledger_lines(project) == []


def test_malformed_pending_alarms_once_and_recovers(tmp_path):
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    _write_settings(settings, repair_per_day=1000.0)
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / omm.PENDING_NAME).write_text("{ not json", encoding="utf-8")

    out1 = _run(home, project, gstate, settings)
    assert "MEMPASS-MALFORMED" not in out1  # code lives in the ledger, not stdout
    assert "cannot be parsed" in out1
    lines = _ledger_lines(project)
    assert len(lines) == 1
    assert '"MEMPASS-MALFORMED"' in lines[0]

    # Second fire on the SAME malformed file: deduped, no second ledger entry.
    out2 = _run(home, project, gstate, settings)
    assert out2 == ""
    assert len(_ledger_lines(project)) == 1

    # File becomes readable again (fixed by hand, or overwritten by a fresh
    # dispatch) -> the malformed dedupe key must be forgotten so a FUTURE genuine
    # malformation re-alerts instead of staying suppressed forever.
    root = str(project / "memory")
    now = int(time.time())
    _write_pending(state_dir, intervention="repair", scope="LOCAL", root=root, stamped_at=now)
    _stamp_last_run(gstate, "repair", "LOCAL", root, now)
    out3 = _run(home, project, gstate, settings)
    assert out3 == ""  # fresh, not orphaned — but no crash, no stuck malformed state

    (state_dir / omm.PENDING_NAME).write_text("{ still not json", encoding="utf-8")
    out4 = _run(home, project, gstate, settings)
    lines = _ledger_lines(project)
    # A SECOND, distinct malformed incident — proof the dedupe key was actually
    # forgotten after healing, not merely quiet because it never re-triggered.
    assert sum(1 for ln in lines if '"MEMPASS-MALFORMED"' in ln) == 2
    assert "cannot be parsed" in out4


def test_three_consecutive_dropped_passes_alarm_once_not_never(tmp_path):
    """THE AMOA case (janitor#238) and the card's fifth acceptance box: a memory pass
    dispatched and silently dropped THREE times in a row, with no heal in between.

    Two ways to fail it, and both are bad in the direction this detector exists to prevent:
    staying silent (the original bug — a dropped pass is invisible, so the corpus quietly
    stops being maintained), or shouting once per drop (three lines for one standing fact
    trains the reader to filter the detector out). The contract is exactly one finding, and
    one ledger entry, for as long as the condition holds.

    Distinct from the dedupe/heal test below, whose docstring scopes it to the CONSUMED-file
    criterion: here nothing ever heals, which is the whole point.
    """
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())

    outs = []
    # Each drop: the scheduler dispatched and stamped, and nothing ever consumed it. Every
    # stamp stays well past factor*cadence so no intermediate evaluation reads as healthy —
    # a single healthy read would emit_forget the key and mask the "alarms once" claim.
    for stamped_at in (now - 1500, now - 1100, now - 700):
        _write_pending(state_dir, intervention="repair", scope="LOCAL", root=root,
                       stamped_at=stamped_at)
        _stamp_last_run(gstate, "repair", "LOCAL", root, stamped_at)
        outs.append(_run(home, project, gstate, settings))

    alarms = [o for o in outs if "orphaned-memory-maint" in o]
    assert len(alarms) == 1, f"exactly one standing finding expected, got {len(alarms)}: {outs!r}"
    assert alarms[0] is not None and outs[0] == alarms[0], "it must alarm on the FIRST window"
    assert len(_ledger_lines(project)) == 1


def test_repeated_orphan_fires_write_the_ledger_once_then_healing_clears_dedupe(tmp_path):
    """Regression guard for the acceptance criterion: 'a consumed (absent) pending
    file emits nothing and clears any prior dedupe state' — a healed key must not
    suppress a genuinely NEW future drop."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    old = now - 500
    _write_pending(state_dir, intervention="repair", scope="LOCAL", root=root, stamped_at=old)
    _stamp_last_run(gstate, "repair", "LOCAL", root, old)

    out1 = _run(home, project, gstate, settings)
    assert "orphaned-memory-maint" in out1
    out2 = _run(home, project, gstate, settings)
    assert out2 == ""  # same (intervention, scope) drop — deduped
    assert len(_ledger_lines(project)) == 1

    # Heal: a newer dispatch supersedes this record (peer session, or this one
    # re-armed and re-dispatched).
    _stamp_last_run(gstate, "repair", "LOCAL", root, now)
    out3 = _run(home, project, gstate, settings)
    assert out3 == ""
    assert len(_ledger_lines(project)) == 1  # still just the one prior entry

    # A brand-new drop on the SAME (intervention, scope) key must re-alarm — proof
    # the dedupe state was actually cleared, not merely quiet because it healed.
    older2 = now - 1000
    _write_pending(state_dir, intervention="repair", scope="LOCAL", root=root, stamped_at=older2)
    _stamp_last_run(gstate, "repair", "LOCAL", root, older2)
    out4 = _run(home, project, gstate, settings)
    assert "orphaned-memory-maint" in out4
    assert len(_ledger_lines(project)) == 2


# ── the per-dispatch pool (TRDD-IB5B14QQ) ───────────────────────────────────


def test_orphan_finding_for_stale_per_dispatch_record(tmp_path):
    """A stale, unclaimed per-dispatch pool record — never mirrored to the legacy
    slot, exactly the shape janitor#300's dispatches are — must be reported. Before
    this fix the detector never even glanced at these files."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, consolidation_per_day=1000.0)  # cadence ~86.4s
    now = int(time.time())
    old = now - 500  # well past 3x cadence
    _write_pool_pending(
        state_dir, dispatch_id="1111111111-aaaaaaaa", intervention="consolidate",
        scope="USER", root=root, stamped_at=old,
    )
    _stamp_last_run(gstate, "consolidate", "USER", root, old)

    out = _run(home, project, gstate, settings)

    assert "orphaned-memory-maint" in out
    lines = _ledger_lines(project)
    assert len(lines) == 1
    assert '"MEMPASS-ORPHANED"' in lines[0]


def test_orphan_finding_not_duplicated_within_cadence_window(tmp_path):
    """The same dispatch id, still unclaimed, across two consecutive fires must
    alarm exactly once — the same dedupe contract the legacy slot already has."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    old = now - 500
    _write_pool_pending(
        state_dir, dispatch_id="2222222222-bbbbbbbb", intervention="repair",
        scope="LOCAL", root=root, stamped_at=old,
    )
    _stamp_last_run(gstate, "repair", "LOCAL", root, old)

    out1 = _run(home, project, gstate, settings)
    assert "orphaned-memory-maint" in out1
    out2 = _run(home, project, gstate, settings)
    assert out2 == ""
    assert len(_ledger_lines(project)) == 1

@pytest.mark.parametrize("legacy", [True, False])
@pytest.mark.parametrize(("launches", "ago_s", "findings"), [(0, 7200, 0), (1, 7200, 0), (2, 60, 0), (2, 7200, 1)])
def test_a_record_that_only_waits_its_turn_is_no_finding(tmp_path, legacy, launches, ago_s, findings):
    """TRDD-JM1U649N: only a record launched as often as allowed, whose last agent had an hour to claim it, is a fault."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1.0)
    old = int(time.time()) - 6 * 86400
    if legacy:
        _write_pending(state_dir, intervention="repair", scope="USER", root=root, stamped_at=old)
    else:
        _write_pool_pending(state_dir, dispatch_id="d1", intervention="repair", scope="USER", root=root, stamped_at=old)
    _mark_launched(state_dir, "d1", launches, ago_s=ago_s)
    _stamp_last_run(gstate, "repair", "USER", root, old)
    out = _run(home, project, gstate, settings)
    assert out.count("none claimed it") == len(_ledger_lines(project)) == findings

def test_a_legacy_record_without_an_id_is_no_finding(tmp_path):
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    old = int(time.time()) - 500
    _write_pending(state_dir, intervention="repair", scope="LOCAL", root=root, stamped_at=old, dispatch_id="")
    _stamp_last_run(gstate, "repair", "LOCAL", root, old)
    assert _run(home, project, gstate, settings) == ""

@pytest.mark.parametrize("text", ["not json", "[]", '{"d1": 2}'])
def test_unreadable_launch_marks_give_no_verdict_and_are_logged(tmp_path, text):
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    old = int(time.time()) - 500
    _write_pending(state_dir, intervention="repair", scope="LOCAL", root=root, stamped_at=old)
    _write_pool_pending(state_dir, dispatch_id="d1", intervention="repair", scope="LOCAL", root=root, stamped_at=old)
    _stamp_last_run(gstate, "repair", "LOCAL", root, old)
    (state_dir / omm.LAUNCHED_NAME).write_text(text, encoding="utf-8")
    assert _run(home, project, gstate, settings) == "" and _ledger_lines(project) == []
    assert "memory-launched.json is unreadable" in (project / ".janitor" / "logs" / "orphaned-memory-maint.log").read_text()

@pytest.mark.parametrize(("days", "field", "rows"), [(6, "stamped_at", 0), (8, "stamped_at", 1), (8, "waiting_since", 1)])
def test_work_that_waited_a_week_gets_one_quiet_row_a_week(tmp_path, days, field, rows):
    """One aggregate row: a stopped daemon must not be silent. `waiting_since` outlives the scheduler's replacement of a record."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    _write_settings(settings, repair_per_day=1.0)
    now = int(time.time())
    for n in (1, 2):
        root = str(project / f"memory{n}")
        times = {"stamped_at": now, field: now - days * 86400}
        _write_pool_pending(state_dir, dispatch_id=f"d{n}", intervention="repair", scope="USER", root=root, launches=0, **times)
    for _ in range(2):
        assert _run(home, project, gstate, settings) == ""
    lines = [json.loads(x) for x in _ledger_lines(project)]
    assert len(lines) == rows
    if rows:
        assert (lines[0]["sev"], lines[0]["code"], lines[0]["src"]) == ("LOW", "MEMPASS-WAITING", "orphaned-memory-maint")
        assert lines[0]["msg"].startswith("2 memory-maintenance") and "oldest 8.0d" in lines[0]["msg"]


def test_a_young_claimed_record_is_not_orphaned(tmp_path):
    """A CLAIMED record well within the 6h stale-claim floor (`memory_dispatch_claim
    ._STALE_CLAIM_FLOOR_S`) must not be reported or touched. Pre-floor this record
    (500s old, cadence 86.4s) WOULD have been flagged stale immediately — exactly the
    double-claim risk the adversarial review caught: a real pass can legitimately hold
    a claim far longer than its own chore's cadence."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    old = now - 500
    state_dir.mkdir(parents=True, exist_ok=True)
    dispatch_id = "3333333333-cccccccc"
    payload = {
        "marker": "[janitor-memory-repair]", "intervention": "repair", "scope": "LOCAL",
        "root": root, "stamped_at": old, "dispatch_id": dispatch_id,
    }
    claimed = state_dir / f"{memory_dispatch_claim.CLAIMED_PREFIX}{dispatch_id}.json"
    claimed.write_text(json.dumps(payload), encoding="utf-8")
    _stamp_last_run(gstate, "repair", "LOCAL", root, old)

    out = _run(home, project, gstate, settings)

    assert out == ""
    assert _ledger_lines(project) == []
    assert claimed.is_file(), "a young claim must be left exactly where it was"


def test_an_old_claimed_record_with_no_completion_is_stale_and_expired(tmp_path):
    """Past the 6h floor with no completion checked in, the owning agent is presumed
    dead (janitor#242, 2026-09-15 fleet audit): reported as MEMPASS-STALE-CLAIM and the
    claim file renamed to memory-maint-expired-<id>.json so the next scheduler pass can
    re-dispatch it."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    old = now - 30_000  # ~8.3h — past the 6h floor
    state_dir.mkdir(parents=True, exist_ok=True)
    dispatch_id = "3333333333-cccccccc"
    payload = {
        "marker": "[janitor-memory-repair]", "intervention": "repair", "scope": "LOCAL",
        "root": root, "stamped_at": old, "dispatch_id": dispatch_id,
    }
    claimed = state_dir / f"{memory_dispatch_claim.CLAIMED_PREFIX}{dispatch_id}.json"
    claimed.write_text(json.dumps(payload), encoding="utf-8")
    _stamp_last_run(gstate, "repair", "LOCAL", root, old)

    out = _run(home, project, gstate, settings)

    assert "presumed dead" in out
    lines = _ledger_lines(project)
    assert len(lines) == 1
    assert json.loads(lines[0])["code"] == "MEMPASS-STALE-CLAIM"
    assert not claimed.exists(), "the dead claim must be renamed away"
    assert (state_dir / f"{memory_dispatch_claim.EXPIRED_PREFIX}{dispatch_id}.json").is_file()


def test_an_old_claimed_record_checked_in_done_is_not_reported_stale(tmp_path):
    """janitor#242 adversarial review: completion is now a primary-key check-in
    (`complete_claim`, by dispatch_id), not a report-filename guess. A record already
    renamed DONE before the sweep runs must never be reported as a stale claim."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    old = now - 30_000
    state_dir.mkdir(parents=True, exist_ok=True)
    dispatch_id = "3333333333-cccccccc"
    # A real `report` (this test predates the field but production `complete_claim`
    # always writes one) so the report-missing check stays silent and this test
    # only exercises the stale-claim concern it is named for.
    report = project / "reports" / "old-claim-report.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("ok", encoding="utf-8")
    payload = {
        "marker": "[janitor-memory-repair]", "intervention": "repair", "scope": "LOCAL",
        "root": root, "stamped_at": old, "dispatch_id": dispatch_id, "report": str(report),
    }
    done = state_dir / f"{memory_dispatch_claim.DONE_PREFIX}{dispatch_id}.json"
    done.write_text(json.dumps({**payload, "completed_at": old + 100, "outcome": "noop"}),
                     encoding="utf-8")
    _stamp_last_run(gstate, "repair", "LOCAL", root, old)

    out = _run(home, project, gstate, settings)

    assert "MEMPASS-STALE-CLAIM" not in out
    assert _ledger_lines(project) == []
    assert done.is_file(), "an already-completed record must be left exactly where it was"

def test_an_old_claimed_record_with_a_finished_report_is_closed_not_expired(tmp_path):
    """TRDD-I8AAJ3PG (EHT of janitor#238): a curator that finished its pass and wrote the
    `janitor-outcome` marker, but never ran `complete`, must be closed from its own
    report instead of expired as presumed-dead — the detector prints the closed line,
    not the stale-claim finding, and no MEMPASS-STALE-CLAIM lands in the ledger."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    old = now - 30_000  # past the 6h floor
    state_dir.mkdir(parents=True, exist_ok=True)
    dispatch_id = "3333333333-cccccccc"
    payload = {
        "marker": "[janitor-memory-repair]", "intervention": "repair", "scope": "LOCAL",
        "root": root, "stamped_at": old, "dispatch_id": dispatch_id,
    }
    claimed = state_dir / f"{memory_dispatch_claim.CLAIMED_PREFIX}{dispatch_id}.json"
    claimed.write_text(json.dumps(payload), encoding="utf-8")
    _stamp_last_run(gstate, "repair", "LOCAL", root, old)
    reports_dir = project / "reports_dev" / "janitor-memory-subconscious-agent"
    reports_dir.mkdir(parents=True, exist_ok=True)
    report = reports_dir / "20260916_120000+0000-repair-local.md"
    report.write_text(
        f"<!-- generated -->\nClaim: dispatch_id={dispatch_id}, scope=LOCAL,\nroot={root}\n"
        "\nbody\n<!-- janitor-outcome: mutation -->\n",
        encoding="utf-8",
    )
    os.utime(report, (old + 100, old + 100))

    out = _run(home, project, gstate, settings)

    assert "closed from its report" in out
    assert "the curator returned without running complete" in out
    assert _ledger_lines(project) == []
    assert not claimed.exists()
    assert not (state_dir / f"{memory_dispatch_claim.EXPIRED_PREFIX}{dispatch_id}.json").exists()
    assert (state_dir / f"{memory_dispatch_claim.DONE_PREFIX}{dispatch_id}.json").is_file()


def test_superseded_pool_record_is_not_orphaned(tmp_path):
    """A SUPERSEDED record (renamed by `_supersede_older_unclaimed`) is likewise
    absent from `candidates()` and must not be reported."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    old = now - 500
    state_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "marker": "[janitor-memory-repair]", "intervention": "repair", "scope": "LOCAL",
        "root": root, "stamped_at": old, "dispatch_id": "4444444444-dddddddd",
    }
    (state_dir / "memory-maint-superseded-4444444444-dddddddd.json").write_text(
        json.dumps(payload), encoding="utf-8",
    )
    _stamp_last_run(gstate, "repair", "LOCAL", root, old)

    out = _run(home, project, gstate, settings)

    assert out == ""
    assert _ledger_lines(project) == []



# -- done-pool report-missing check (c0cbf97d review) ------------------------


def _write_done(
    state_dir: Path, *, dispatch_id: str, intervention: str, scope: str, root: str,
    stamped_at: int, completed_at: int, report: str,
) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "marker": f"[janitor-memory-{intervention}]", "intervention": intervention,
        "scope": scope, "root": root, "stamped_at": stamped_at, "dispatch_id": dispatch_id,
        "completed_at": completed_at, "report": report,
    }
    (state_dir / f"{memory_dispatch_claim.DONE_PREFIX}{dispatch_id}.json").write_text(
        json.dumps(payload), encoding="utf-8",
    )


def test_done_record_with_existing_report_is_silent(tmp_path):
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    report = project / "reports" / "repair-report.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("ok", encoding="utf-8")
    _write_done(
        state_dir, dispatch_id="5555555555-eeeeeeee", intervention="repair", scope="LOCAL",
        root=root, stamped_at=now - 100, completed_at=now - 50, report=str(report),
    )

    out = _run(home, project, gstate, settings)

    assert out == ""
    assert _ledger_lines(project) == []


def test_done_record_with_missing_report_alarms_once(tmp_path):
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    missing_report = str(project / "reports" / "does-not-exist.md")
    _write_done(
        state_dir, dispatch_id="6666666666-ffffffff", intervention="repair", scope="LOCAL",
        root=root, stamped_at=now - 100, completed_at=now - 50, report=missing_report,
    )

    out1 = _run(home, project, gstate, settings)
    assert "report is missing" in out1
    lines = _ledger_lines(project)
    assert len(lines) == 1
    assert '"MEMPASS-REPORT-MISSING"' in lines[0]

    # Second fire on the same done record: deduped, no second ledger entry.
    out2 = _run(home, project, gstate, settings)
    assert out2 == ""
    assert len(_ledger_lines(project)) == 1



def test_done_record_with_empty_report_string_alarms(tmp_path):
    """A claim closed with `--report ""` must alarm, not read as healthy: `Path("")`
    resolves to `Path(".")`, which always exists, so a naive existence check on an
    empty string silently passes."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    _write_done(
        state_dir, dispatch_id="8888888888-aaaaaaaa", intervention="repair", scope="LOCAL",
        root=root, stamped_at=now - 100, completed_at=now - 50, report="",
    )

    out = _run(home, project, gstate, settings)

    assert "report is missing" in out
    assert "an empty report path was recorded" in out
    lines = _ledger_lines(project)
    assert len(lines) == 1
    assert '"MEMPASS-REPORT-MISSING"' in lines[0]


def test_done_record_with_no_report_key_alarms(tmp_path):
    """A done record written without a `report` key at all (an even older or
    hand-crafted shape) must still alarm rather than being silently skipped as
    an unrelated older-shape record."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    state_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "marker": "[janitor-memory-repair]", "intervention": "repair", "scope": "LOCAL",
        "root": root, "stamped_at": now - 100, "dispatch_id": "9999999999-bbbbbbbb",
        "completed_at": now - 50,
    }
    (state_dir / f"{memory_dispatch_claim.DONE_PREFIX}9999999999-bbbbbbbb.json").write_text(
        json.dumps(payload), encoding="utf-8",
    )

    out = _run(home, project, gstate, settings)

    assert "report is missing" in out
    assert "no report was recorded" in out
    lines = _ledger_lines(project)
    assert len(lines) == 1
    assert '"MEMPASS-REPORT-MISSING"' in lines[0]


def test_done_record_whose_report_path_is_a_directory_alarms(tmp_path):
    """A `report` path that exists but is a directory, not a file, must still
    alarm -- `Path.is_file()` (not `.exists()`) is what guards against this."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    report_dir = project / "reports" / "not-a-file"
    report_dir.mkdir(parents=True, exist_ok=True)
    _write_done(
        state_dir, dispatch_id="1010101010-cccccccc", intervention="repair", scope="LOCAL",
        root=root, stamped_at=now - 100, completed_at=now - 50, report=str(report_dir),
    )

    out = _run(home, project, gstate, settings)

    assert "report is missing" in out
    assert str(report_dir) in out
    lines = _ledger_lines(project)
    assert len(lines) == 1
    assert '"MEMPASS-REPORT-MISSING"' in lines[0]


def test_done_record_older_than_7_days_is_not_reported(tmp_path):
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    now = int(time.time())
    missing_report = str(project / "reports" / "does-not-exist.md")
    _write_done(
        state_dir, dispatch_id="7777777777-99999999", intervention="repair", scope="LOCAL",
        root=root, stamped_at=now - 9 * 24 * 3600, completed_at=now - 8 * 24 * 3600,
        report=missing_report,
    )

    out = _run(home, project, gstate, settings)

    assert out == ""
    assert _ledger_lines(project) == []


def test_one_dropped_dispatch_in_both_the_legacy_slot_and_the_pool_is_reported_once(tmp_path):
    """janitor#451: the scheduler writes BOTH copies for one dispatch, and each was judged on its own key."""
    home, project, gstate, settings, state_dir = _fixture(tmp_path)
    root = str(project / "memory")
    _write_settings(settings, repair_per_day=1000.0)
    old = int(time.time()) - 500
    _write_pending(state_dir, intervention="repair", scope="LOCAL", root=root, stamped_at=old, dispatch_id="d1")
    _write_pool_pending(state_dir, dispatch_id="d1", intervention="repair", scope="LOCAL", root=root, stamped_at=old)
    _stamp_last_run(gstate, "repair", "LOCAL", root, old)

    out = _run(home, project, gstate, settings)

    assert out.count("none claimed it") == 1
    assert len(_ledger_lines(project)) == 1

