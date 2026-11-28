"""Tests for the heartbeat cadence surface after TRDD-BRHJHWW0.

TRDD-0QQX9H0G's dynamic tier controller (`_phase_cadence_tier`, `[janitor-renew]` on every
promote/demote) is GONE: measured 2026-08-08, the janitor's own memory-chore agents flipped the
tier back and forth and re-armed the cron five times in ~6.5h, each re-arm a full billed model
turn. The cadence is now a single fixed cron (`arm_prepare.DEFAULT_CRON`, still overridable by
`CLAUDE_PLUGIN_OPTION_HEARTBEAT_CRON`), and the ONLY surviving renew trigger is
`_phase_heartbeat_renew`'s 7-day cron-expiry check.

The idle-compact and idle-clear phases and the active-waiting probe that gated them went with
TRDD-5AFVXQKS; what is left here is the renew trigger and the rate-limit resume fire, real I/O,
no mocks.
"""

from __future__ import annotations

import sys
from io import StringIO
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / "scripts"))
sys.path.insert(0, str(_PROJECT_ROOT / "scripts" / "lib"))


@pytest.fixture
def proj(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point CLAUDE_PROJECT_DIR at a tmp project and reload the state modules."""
    project = tmp_path / "project"
    (project / ".janitor" / "state").mkdir(parents=True)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(tmp_path / "global"))
    for mod in ("dispatch", "state", "global_state"):
        sys.modules.pop(mod, None)
    return project


def _import_dispatch():
    import importlib.util as _u

    spec = _u.spec_from_file_location("janitor_dispatch_cadence_ut", str(_PROJECT_ROOT / "scripts" / "dispatch.py"))
    assert spec is not None and spec.loader is not None
    mod = _u.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_main(dispatch) -> str:
    """Run a WHOLE fire (dispatch.main()) and return its stdout."""
    buf = StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        dispatch.main()
    finally:
        sys.stdout = old
    return buf.getvalue()


def _state(proj: Path) -> Path:
    return proj / ".janitor" / "state"


# --------------------------------------------------------------------------- #
# TRDD-BRHJHWW0 acceptance: zero renews across a simulated day of tier-state
# flapping — pending background agents (the exact TRDD-CI6ZTNB9 driver) appear
# and disappear across many fires, and none of it may emit [janitor-renew].
# --------------------------------------------------------------------------- #


def test_a_day_of_tier_state_flapping_emits_no_renew(proj: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate ~24 fires with pending agents flapping on/off (the old FAST/SLOW churn driver).
    With the tier controller gone there is nothing left to flap, and no `heartbeat-armed-at.ts`
    on disk means `_phase_heartbeat_renew` has nothing to expire either — so across the whole
    simulated day, not one fire may print `[janitor-renew]`."""
    import json

    dispatch = _import_dispatch()
    import global_state as gs
    import state as st

    gs.init_global_state()
    st.init_state()
    monkeypatch.setattr(dispatch.gs, "ensure_daemon_running", lambda *a, **k: None)
    monkeypatch.setattr(dispatch, "_run_detector", lambda *a, **k: None)
    sd = _state(proj)

    for i in range(24):
        pending = sd / "pending-agents.json"
        if i % 2 == 0:
            pending.write_text(
                json.dumps([{"agentId": "a" * 17, "description": "memory-chore", "ts": 0, "nudges": 0, "transcript": ""}]),
                encoding="utf-8",
            )
        else:
            pending.unlink(missing_ok=True)
        out = _run_main(dispatch)
        assert "[janitor-renew]" not in out, f"fire {i} emitted a renew — tier flapping must never re-arm"

    assert not (sd / "desired-cadence.cron").exists(), "nothing writes a tier-driven cron any more"
    assert not (sd / "cadence-state.json").exists()


def test_rate_limit_fire_stamps_resume_and_never_renews(proj: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A rate-limit recovery, and the fire right after it, must both stay renew-free.

    Fire 1: rate-limited.flag → main() emits [janitor-resume] and returns EARLY, having unlinked
    the flag, leaving a last-resume.ts stamp. Fire 2: the flag is gone but the stamp is still
    fresh — `_cadence_active_waiting` reads True — yet with the tier controller retired that
    boolean no longer drives any cron write or renew at all."""
    dispatch = _import_dispatch()
    import global_state as gs
    import state as st

    gs.init_global_state()
    st.init_state()
    monkeypatch.setattr(dispatch.gs, "ensure_daemon_running", lambda *a, **k: None)
    monkeypatch.setattr(dispatch, "_run_detector", lambda *a, **k: None)
    (_state(proj) / "rate-limited.flag").write_text("")

    out1 = _run_main(dispatch)
    assert "[janitor-resume]" in out1
    assert "[janitor-renew]" not in out1
    assert not (_state(proj) / "rate-limited.flag").exists()
    assert (_state(proj) / "last-resume.ts").is_file()

    out2 = _run_main(dispatch)
    assert "[janitor-renew]" not in out2
    assert not (_state(proj) / "desired-cadence.cron").exists()


def test_a_retired_maintenance_sentinel_changes_nothing_about_the_fire(
    proj: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A host upgraded while in local maintenance still has `.janitor/state/maintenance-mode` on
    disk from an older janitor version; that file must be inert — the fire runs its full course
    and, absent a `heartbeat-armed-at.ts`, emits no renew at all."""
    dispatch = _import_dispatch()
    import global_state as gs
    import state as st

    gs.init_global_state()
    st.init_state()
    (st.state_dir() / "maintenance-mode").write_text("set by an older janitor")
    monkeypatch.setattr(dispatch.gs, "ensure_daemon_running", lambda *a, **k: None)
    monkeypatch.setattr(dispatch, "_run_detector", lambda *a, **k: None)

    out = _run_main(dispatch)
    assert "[janitor-renew]" not in out
    assert not (_state(proj) / "desired-cadence.cron").exists()
    # And the sentinel is SWEPT, so it cannot keep confusing whoever reads the state dir.
    assert not (st.state_dir() / "maintenance-mode").exists()


# --------------------------------------------------------------------------- #
# TRDD-BRHJHWW0 acceptance: the 7-day expiry renew still fires, exactly once.
# --------------------------------------------------------------------------- #


def test_armed_cron_near_7day_expiry_renews_exactly_once(proj: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`heartbeat-armed-at.ts` older than the threshold (default 6 days) renews on the first
    fire that sees it, and the day-bucket dedupe silences every later fire on the same day."""
    import time

    dispatch = _import_dispatch()
    import global_state as gs
    import state as st

    gs.init_global_state()
    st.init_state()
    monkeypatch.setattr(dispatch.gs, "ensure_daemon_running", lambda *a, **k: None)
    monkeypatch.setattr(dispatch, "_run_detector", lambda *a, **k: None)
    armed_at = int(time.time()) - 7 * 86400
    (_state(proj) / "heartbeat-armed-at.ts").write_text(str(armed_at), encoding="utf-8")

    out1 = _run_main(dispatch)
    assert out1.count("[janitor-renew]") == 1

    out2 = _run_main(dispatch)
    assert "[janitor-renew]" not in out2, "same-day dedupe must silence the second fire"


def test_armed_cron_within_threshold_does_not_renew(proj: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A freshly-armed cron (age well under the 6-day default threshold) never renews."""
    import time

    dispatch = _import_dispatch()
    import global_state as gs
    import state as st

    gs.init_global_state()
    st.init_state()
    monkeypatch.setattr(dispatch.gs, "ensure_daemon_running", lambda *a, **k: None)
    monkeypatch.setattr(dispatch, "_run_detector", lambda *a, **k: None)
    armed_at = int(time.time()) - 3600  # 1h old
    (_state(proj) / "heartbeat-armed-at.ts").write_text(str(armed_at), encoding="utf-8")

    out = _run_main(dispatch)
    assert "[janitor-renew]" not in out


# --------------------------------------------------------------------------- #
# TRDD-BRHJHWW0 acceptance: a rate-limit resume path never renews either.
# --------------------------------------------------------------------------- #


def test_rate_limit_resume_fire_never_renews(proj: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A rate-limit resume returns early with [janitor-resume] (never [janitor-renew]),
    and — with no tier controller left to react to the stamp it leaves behind — the very next
    fire stays renew-free too. (TRDD-5AFVXQKS removed the post-compact resume this once
    covered.)"""
    import time

    dispatch = _import_dispatch()
    import global_state as gs
    import state as st

    gs.init_global_state()
    st.init_state()
    monkeypatch.setattr(dispatch.gs, "ensure_daemon_running", lambda *a, **k: None)
    monkeypatch.setattr(dispatch, "_run_detector", lambda *a, **k: None)
    sd = _state(proj)
    sd.mkdir(parents=True, exist_ok=True)
    dispatch.state.atomic_write(sd / "rate-limited-since.ts", str(int(time.time())))
    dispatch.state.atomic_write(sd / "rate-limited.flag", "1")

    out1 = _run_main(dispatch)
    assert out1.startswith("[janitor-resume]")
    assert "[janitor-renew]" not in out1
    assert not (sd / "rate-limited.flag").exists()

    out2 = _run_main(dispatch)
    assert "[janitor-renew]" not in out2
