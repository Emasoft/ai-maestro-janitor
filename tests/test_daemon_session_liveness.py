"""Integration test for the daemon's fleet-guardian task (TRDD-324223a6, A2).

This wires the REAL policy (fleet_recovery), the REAL plan builder
(fleet_inject.build_injection) and the REAL task orchestration together; only two
things are controlled, and both for a hard reason, not convenience:

- ``gather_fleet`` is replaced with a fixed instance list — a genuinely-frozen
  claude session cannot be conjured inside a unit test.
- ``fleet_inject.fire`` is replaced with a recorder — a test MUST NOT actually
  inject ESC + /janitor-arm keystrokes into the developer's real terminals.

Everything between (which diagnosis → which action, reachable vs not, cooldown,
crash-loop give-up, healthy-resets-state) runs for real against an isolated
``JANITOR_GLOBAL_STATE_DIR``.
"""

from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / "scripts" / "lib"))
sys.path.insert(0, str(_PROJECT_ROOT / "scripts" / "oauth_rotator"))
sys.path.insert(0, str(_PROJECT_ROOT / "scripts"))

import daemon  # type: ignore[import-not-found]  # noqa: E402
import fleet_scan  # type: ignore[import-not-found]  # noqa: E402
from pane_sim import LivePane, Plans, esc_plans  # noqa: E402


def _inst(
    diagnosis: str, root: str, terminal: dict, *, trailing: int = 0, awaiting: bool = False
) -> "fleet_scan.Instance":
    """A synthetic Instance — only diagnosis/root/terminal matter to the task."""
    return fleet_scan.Instance(
        pid=1, command="claude", tty="ttys1", project_root=root, terminal=terminal,
        diagnosis=diagnosis, recovery=None, dispatch_age_s=None, active=False,
        transcript_age_s=None, trailing_enqueues=trailing, awaiting_user=awaiting,
    )


def _setup(monkeypatch, tmp_path: Path, fleet: list, *, fire: str = "1") -> Plans:
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(tmp_path))   # recovery state
    monkeypatch.setenv("JANITOR_LOG_DIR", str(tmp_path / "logs"))   # mirrors the real daemon main()
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_FLEET_RECOVERY_ENABLED", fire)
    # The whole path-resolution chain is @lru_cache'd (log_dir → janitor_root →
    # project_root) — stable in production, but it would otherwise pin the FIRST
    # test's tmp dir for the whole process. Clear the entire chain per test.
    for fn in (daemon.state.project_root, daemon.state.janitor_root,
               daemon.state.state_dir, daemon.state.log_dir):
        fn.cache_clear()
    pane = LivePane(restored_prompt=None)
    recorded = pane.plans
    monkeypatch.setattr(daemon.fleet_inject, "fire", pane.fire)
    # TRDD-N954KWUC P3 — every keystroke now goes through the pane policy table, which READS
    # the target pane first and (correctly) refuses to type into a readable channel it cannot
    # see. These synthetic instances point at tmux panes that do not exist on this machine, so
    # the real capture returns None. Hand them the plain IDLE frame these fixtures always
    # implied, so the tests keep exercising the RECOVERY policy rather than the
    # unreadable-pane guard, which has its own tests in test_pane_actuate.py. Tests that need
    # a different screen re-patch this AFTER `_setup` (monkeypatch: last write wins).
    # TRDD-RJJGXPIK: the frame is a LivePane — an idle composer that REFLECTS what the production
    # code types into it, so the ESC + type + read-back + Enter sequence of esc_nudge_resume can
    # complete exactly as it would on a real pane. restored_prompt=None: no aborted turn to put
    # back, so tests that are not ABOUT the restored prompt see a plain empty composer.
    monkeypatch.setattr(daemon.fleet_inject.terminal_trigger, "read_pane_text", pane.read)
    # `sweep_stale_rate_limit_s` is the daemon's opt-in stale-flag sweep (janitor#77 item C);
    # the seam accepts and ignores it — these tests inject a fleet, so there are no real roots.
    monkeypatch.setattr(
        daemon.fleet_scan,
        "gather_fleet",
        lambda *, now, sweep_stale_rate_limit_s=None, fast_lane=False: fleet,
    )
    return recorded


def _log(tmp_path: Path) -> str:
    # the daemon logs to JANITOR_LOG_DIR (set in _setup) → <tmp>/logs/daemon.log
    p = tmp_path / "logs" / "daemon.log"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def test_session_liveness_beat_is_default_on_with_the_gate_env_var_unset(
    tmp_path, monkeypatch
) -> None:
    """TRDD-G4BCRUP7 R6/R9: `CLAUDE_PLUGIN_OPTION_SESSION_LIVENESS_ENABLED` gates the WHOLE
    beat (daemon.py's `if not state.is_truthy_env(..., True): return`) — a frozen (rate-limited)
    session's ESC-only recovery must fire even when the beat has never been explicitly turned
    on, because a fresh install never sets this var. `_setup()` never sets it, so this test
    explicitly `delenv`s it (rather than relying on an already-clean test shell) to pin the
    unset-means-on default against a regression that flips the literal `True` default."""
    monkeypatch.delenv("CLAUDE_PLUGIN_OPTION_SESSION_LIVENESS_ENABLED", raising=False)
    fleet = [_inst("frozen", "/p/proj-a", {"tmux_pane": "%5"})]
    fired = _setup(monkeypatch, tmp_path, fleet)
    daemon.task_session_liveness()
    assert len(esc_plans(fired)) == 1
    assert fired[0]["channel"] == "tmux"
    assert fired[0]["command"] == ""  # the ESC goes first, alone — nothing is typed with it
    # TRDD-RJJGXPIK: the first pass then types the bare `resume` (never a slash-command) only
    # after reading the composer back, and submits it.
    assert fired.pane.submitted == ["resume"]


def test_dry_run_detects_but_never_fires(tmp_path, monkeypatch) -> None:
    """With firing OFF the task logs the would-do plan but injects nothing and bumps no
    attempt counter — the detection-before-action mode. It DOES stamp a cooldown (F9): a
    dry run repeated every 120 s used to re-audit forever, and the 1 MB audit trim then
    evicted the real fired/hard-restart history in favour of that noise."""
    fleet = [
        _inst("frozen", "/p/proj-a", {"tmux_pane": "%5"}),
        _inst("healthy", "/p/proj-b", {"tmux_pane": "%6"}),
        _inst("unarmed", "/p/proj-c", {"tmux_pane": "%7"}),
    ]
    fired = _setup(monkeypatch, tmp_path, fleet, fire="0")
    daemon.task_session_liveness()
    assert fired == []                                   # dry-run fires nothing
    # frozen (rate-limited) → ESC-first recovery; first pass also types `resume` (TRDD-RJJGXPIK).
    assert "session-liveness:DRY would esc_nudge" in _log(tmp_path)
    assert "proj-a" in _log(tmp_path)
    persisted = list((tmp_path / "recovery").glob("*.json"))
    assert len(persisted) == 1                           # only the frozen one is decided
    st = json.loads(persisted[0].read_text(encoding="utf-8"))
    assert "attempts" not in st                          # no attempt consumed
    assert st["last_ts"] and st["last_audit"] == "dry_run:esc_nudge_resume"


def test_fire_recovers_reachable_skips_unreachable(tmp_path, monkeypatch) -> None:
    """Firing ON: a frozen (rate-limited) tmux session is recovered ESC-ONLY (no command) and a
    cron-dead iTerm session is re-armed with /janitor-arm, each on its own channel; a frozen
    session with no resolvable terminal is logged UNREACHABLE and not fired."""
    fleet = [
        _inst("frozen", "/p/proj-a", {"tmux_pane": "%5"}),
        _inst("cron_dead", "/p/proj-b", {"iterm_session_id": "ttys3:4C4A-9B7"}),
        _inst("frozen", "/p/proj-c", {}),               # unreachable
    ]
    fired = _setup(monkeypatch, tmp_path, fleet)
    daemon.task_session_liveness()
    assert {p["channel"] for p in fired} == {"iterm", "tmux"}
    # The frozen tmux session gets ESC, then (read back clean) the bare `resume` and Enter
    # (TRDD-RJJGXPIK, first pass of the episode — never a slash-command); the cron_dead iTerm
    # session types /janitor-arm. Exactly one plan carries each of the two commands.
    assert fired.pane.submitted == ["resume"]
    assert [p["command"] for p in fired].count("/janitor-arm") == 1
    assert len(esc_plans(fired)) == 1
    assert "UNREACHABLE" in _log(tmp_path)
    # an immediate 2nd beat is blocked by the per-instance cooldown
    fired.clear()
    daemon.task_session_liveness()
    assert fired == []



def test_frozen_restored_prompt_is_cleared_then_resume_once_per_episode(tmp_path, monkeypatch) -> None:
    """TRDD-RJJGXPIK, through the REAL daemon path and the real plan builders, against a
    simulated composer that behaves as MEASURED on Claude Code 2.1.323: ESC aborts the turn
    and PUTS THE INTERRUPTED PROMPT (`say hi`) BACK IN THE COMPOSER.

    Beat 1 must therefore be ESC, then (field read back as non-empty) Esc Esc to clear the
    draft, then the bare `resume`, read back as exactly `resume`, then Enter — what reaches
    the session is `resume`, never `say hiresume`. The resume_sent marker is persisted
    atomically (no temp file); later beats of the SAME episode are ESC-only; once the episode
    state is cleared and a fresh turn is aborted, the new episode gets its one resume."""
    proj = tmp_path / "proj-once"
    fleet = [_inst("frozen", str(proj), {"tmux_pane": "%5"})]
    _setup(monkeypatch, tmp_path, fleet)
    pane = LivePane(restored_prompt="say hi")
    monkeypatch.setattr(daemon.fleet_inject, "fire", pane.fire)
    monkeypatch.setattr(daemon.fleet_inject.terminal_trigger, "read_pane_text", pane.read)
    ep = proj / ".janitor" / "state" / "retry-wedge-episode.json"

    def _next_beat() -> None:
        for f in (tmp_path / "recovery").glob("*.json"):
            f.unlink()  # skip the per-instance cooldown so the next beat decides afresh
        pane.plans.clear()
        daemon.task_session_liveness()

    def _escapes() -> list[int]:
        return [sum(1 for s in p["steps"] if s[-1] == "Escape") for p in pane.plans]

    daemon.task_session_liveness()
    assert _escapes() == [1, 2, 0, 0], "ESC, Esc Esc to clear the restored prompt, type, Enter"
    assert pane.commands() == ["", "", "resume", ""]
    assert pane.submitted == ["resume"], "the restored prompt must be cleared, never typed onto"
    st = json.loads(ep.read_text(encoding="utf-8"))
    assert st["resume_sent"] is True and isinstance(st["resume_sent_at"], int)
    assert list(ep.parent.glob("*.tmp.*")) == [], "atomic write left a temp file behind"

    _next_beat()
    assert pane.commands() == [""], "same episode: ESC only, never a second resume"
    _next_beat()
    assert pane.commands() == [""]
    assert pane.submitted == ["resume"]

    ep.unlink()  # diagnose_root clears the state when the wedge signature is gone
    pane.turn_running = True  # a new turn is retrying, and the next ESC aborts it again
    _next_beat()
    assert pane.submitted == ["resume", "resume"], "a fresh episode gets its one resume"


def _beat_at(clock: dict, t: int) -> None:
    """Advance the fake daemon clock to `t` and run one beat."""
    clock["t"] = t
    daemon.task_session_liveness()


def test_failed_resume_is_retried_on_a_later_beat_with_no_second_esc(tmp_path, monkeypatch) -> None:
    """TRDD-RJJGXPIK round 2 (continuity): beat 1's ESC lands but the restored draft survives
    Esc Esc, so `resume` is NOT submitted. The ESC aborts the turn, so the pane no longer looks
    wedged and the episode state is wiped by `diagnose_root` — a separate resume-pending marker
    must therefore survive, and the NEXT beat (still inside the 900 s cooldown, so the main loop
    declines) re-runs ONLY the resume half: it clears the draft, types `resume`, submits it, and
    fires NO new ESC-first plan beyond the Esc Esc clear. The restored prompt's text is never
    logged."""
    proj = tmp_path / "proj-retry"
    fleet = [_inst("frozen", str(proj), {"tmux_pane": "%5"})]
    _setup(monkeypatch, tmp_path, fleet)
    pane = LivePane(restored_prompt="say hi", stubborn=True)
    monkeypatch.setattr(daemon.fleet_inject, "fire", pane.fire)
    monkeypatch.setattr(daemon.fleet_inject.terminal_trigger, "read_pane_text", pane.read)
    t0 = 1_800_000_000
    clock = _wedged_clock(monkeypatch, t0)
    pending = proj / ".janitor" / "state" / "resume-pending.json"
    episode = proj / ".janitor" / "state" / "retry-wedge-episode.json"

    _beat_at(clock, t0)
    assert pane.submitted == [] and pane.field == "say hi", "the draft survived: nothing typed"
    assert pending.exists(), "the failed resume must leave a marker that outlives the episode wipe"
    assert not episode.exists() or json.loads(episode.read_text(encoding="utf-8")).get("resume_sent") is not True
    assert json.loads(pending.read_text(encoding="utf-8"))["tries"] == 1

    pane.stubborn = False  # the next Esc Esc will clear it
    pane.plans.clear()
    _beat_at(clock, t0 + 60)
    assert pane.submitted == ["resume"], "the retry beat must finish the resume"
    assert not pending.exists(), "RESUMED clears the marker"
    esc_first = [p for p in pane.plans if sum(1 for s in p["steps"] if s[-1] == "Escape") == 1]
    assert esc_first == [], "the retry beat must never send a fresh ESC-first plan (only Esc Esc)"
    assert "say hi" not in _log(tmp_path), "the restored prompt text must not be logged"


def test_three_failed_resume_tries_raise_one_alert_and_never_a_fourth_try(tmp_path, monkeypatch) -> None:
    """TRDD-RJJGXPIK round 2: when the draft never clears, the resume-pending pass spends at most
    3 failed tries one beat apart, then writes ONE findings-ledger HIGH alert and a daemon.log
    line naming the project, drops the marker, and types nothing ever again."""
    proj = tmp_path / "proj-giveup"
    fleet = [_inst("frozen", str(proj), {"tmux_pane": "%5"})]
    _setup(monkeypatch, tmp_path, fleet)
    pane = LivePane(restored_prompt="say hi", stubborn=True)
    monkeypatch.setattr(daemon.fleet_inject, "fire", pane.fire)
    monkeypatch.setattr(daemon.fleet_inject.terminal_trigger, "read_pane_text", pane.read)
    findings: list = []
    monkeypatch.setattr(daemon.findings_ledger, "record", lambda **kw: findings.append(kw))
    t0 = 1_800_000_000
    clock = _wedged_clock(monkeypatch, t0)
    pending = proj / ".janitor" / "state" / "resume-pending.json"

    _beat_at(clock, t0)  # the ESC beat: failed try 1
    _beat_at(clock, t0 + 60)  # failed try 2
    assert pending.exists() and findings == []
    _beat_at(clock, t0 + 120)  # failed try 3 -> give up
    assert not pending.exists()
    stall = [f for f in findings if f["code"] == "FLEET-RESUME-STALL"]
    assert len(stall) == 1 and stall[0]["sev"] == "HIGH"
    assert "GIVING UP on the resume" in _log(tmp_path) and "proj-giveup" in _log(tmp_path)

    typed_before = len(pane.plans)
    for i in (3, 4, 5):
        _beat_at(clock, t0 + 60 * i)
    assert len(pane.plans) == typed_before, "no fourth try, no loop after the alert"
    assert pane.submitted == []
    assert len([f for f in findings if f["code"] == "FLEET-RESUME-STALL"]) == 1


def test_write_only_channel_gets_esc_only_with_a_warning_and_a_ledger_line(tmp_path, monkeypatch) -> None:
    """TRDD-RJJGXPIK round 2: a channel with no read-back cannot verify the composer, so the
    daemon stays ESC-only, logs a WARNING and writes ONE findings-ledger MEDIUM line saying
    resume is not possible on that channel; the episode is marked resumed so later beats do not
    repeat the alert."""
    proj = tmp_path / "proj-blind"
    fleet = [_inst("frozen", str(proj), {"linux_gui_channel": "wtype"})]
    _setup(monkeypatch, tmp_path, fleet)
    findings: list = []
    monkeypatch.setattr(daemon.findings_ledger, "record", lambda **kw: findings.append(kw))
    daemon.task_session_liveness()
    log = _log(tmp_path)
    assert "WARNING" in log and "resume not possible on channel" in log and "ESC only" in log
    no_rb = [f for f in findings if f["code"] == "FLEET-RESUME-NO-READBACK"]
    assert len(no_rb) == 1 and no_rb[0]["sev"] == "MEDIUM"
    st = json.loads((proj / ".janitor" / "state" / "retry-wedge-episode.json").read_text(encoding="utf-8"))
    assert st["resume_sent"] is True


_PICKER_FRAME = (
    Path(__file__).resolve().parent / "fixtures" / "pane_frames" / "real-rewind-picker.txt"
).read_text()
_T0 = 1_800_000_000


def _stubborn_session(monkeypatch, tmp_path: Path, name: str):
    """A frozen session whose restored draft survives Esc Esc, so beat 1 ends with a
    resume-pending marker. Returns (proj, fleet, pane, clock, findings)."""
    proj = tmp_path / name
    fleet = [_inst("frozen", str(proj), {"tmux_pane": "%5"})]
    _setup(monkeypatch, tmp_path, fleet)
    pane = LivePane(restored_prompt="say hi", stubborn=True)
    monkeypatch.setattr(daemon.fleet_inject, "fire", pane.fire)
    monkeypatch.setattr(daemon.fleet_inject.terminal_trigger, "read_pane_text", pane.read)
    findings: list = []
    monkeypatch.setattr(daemon.findings_ledger, "record", lambda **kw: findings.append(kw))
    clock = _wedged_clock(monkeypatch, _T0)
    return proj, fleet, pane, clock, findings


def _write_transcript(tmp_path: Path, monkeypatch, proj: Path, rows: list[tuple[int, str, str]]) -> None:
    """Write `(epoch, type, text)` rows as the project's Claude Code transcript under a scratch HOME,
    mtime set to the newest row (the real file would have it), so the locator under test is real."""
    import os
    from datetime import datetime, timezone

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    tdir = Path(fleet_scan._transcript_dir(str(proj)))
    tdir.mkdir(parents=True, exist_ok=True)
    lines = []
    for epoch, rtype, text in rows:
        ts = datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        msg = {"role": rtype, "content": text} if rtype in ("user", "assistant") else {}
        lines.append(json.dumps({"type": rtype, "timestamp": ts, "message": msg}))
    path = tdir / "session.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.utime(path, (max(r[0] for r in rows), max(r[0] for r in rows)))


def test_pending_marker_carries_the_shared_session_identity_and_a_changed_one_is_logged(
    tmp_path, monkeypatch
) -> None:
    """TRDD-RJJGXPIK round 3: the marker written through the REAL beat carries exactly
    `_session_identity(inst)` (one builder, both sites). When the occupant changes (new pid), the
    retry pass drops the marker AND says so in daemon.log — it used to drop it silently."""
    proj, fleet, pane, clock, _ = _stubborn_session(monkeypatch, tmp_path, "proj-ident")
    pending = proj / ".janitor" / "state" / "resume-pending.json"
    _beat_at(clock, _T0)
    assert json.loads(pending.read_text(encoding="utf-8"))["identity"] == daemon._session_identity(fleet[0])
    # New pid = a restarted session. Healthy, so the main loop leaves it alone (a frozen new
    # occupant would legitimately get its own fresh ESC rung) and only the retry pass sees it.
    fleet[0] = dataclasses.replace(fleet[0], pid=2, diagnosis="healthy")
    pane.stubborn = False
    _beat_at(clock, _T0 + 60)
    assert not pending.exists() and pane.submitted == []
    assert "session identity changed" in _log(tmp_path) and "marker dropped" in _log(tmp_path)


def test_retry_does_not_type_when_the_session_showed_activity_after_the_esc(tmp_path, monkeypatch) -> None:
    """TRDD-RJJGXPIK round 3: a human (or the cron resume) may have got the session going between
    beats, after which it sits idle again. A user/assistant transcript row newer than the ESC
    clears the marker and NO `resume` is typed — even though the pane reads typable and empty."""
    proj, fleet, pane, clock, _ = _stubborn_session(monkeypatch, tmp_path, "proj-active")
    pending = proj / ".janitor" / "state" / "resume-pending.json"
    _beat_at(clock, _T0)
    assert pending.exists()
    _write_transcript(tmp_path, monkeypatch, proj, [(_T0 + 30, "user", "carry on please")])
    pane.stubborn = False
    pane.plans.clear()
    _beat_at(clock, _T0 + 60)
    assert pane.submitted == [] and pane.plans == [], "no keystroke at all after activity"
    assert not pending.exists()
    assert "showed activity after the ESC" in _log(tmp_path)


def test_rows_that_are_not_post_esc_activity_do_not_block_the_retry(tmp_path, monkeypatch) -> None:
    """TRDD-RJJGXPIK round 3 (negative control for the activity guard): a row from BEFORE the ESC,
    Claude Code's own `[Request interrupted by user]` row, and api-request bookkeeping are not
    activity, so the retry still types `resume`."""
    proj, fleet, pane, clock, _ = _stubborn_session(monkeypatch, tmp_path, "proj-quiet")
    _beat_at(clock, _T0)
    _write_transcript(
        tmp_path, monkeypatch, proj,
        [
            (_T0 - 100, "user", "say hi"),
            (_T0 + 10, "user", "[Request interrupted by user]"),
            (_T0 + 20, "api-request", ""),
        ],
    )
    pane.stubborn = False
    _beat_at(clock, _T0 + 60)
    assert pane.submitted == ["resume"]


def test_expiry_without_resume_raises_the_same_high_alert_once(tmp_path, monkeypatch) -> None:
    """TRDD-RJJGXPIK round 3: a marker that lapses (1 h) without RESUMED is a session left idle,
    so it raises the same HIGH FLEET-RESUME-STALL alert (plus the daemon.log line) instead of
    expiring silently, and types nothing."""
    proj, fleet, pane, clock, findings = _stubborn_session(monkeypatch, tmp_path, "proj-expire")
    pending = proj / ".janitor" / "state" / "resume-pending.json"
    _beat_at(clock, _T0)
    fleet[0] = dataclasses.replace(fleet[0], diagnosis="healthy")  # the ESC ended the wedge
    pane.stubborn = False
    _beat_at(clock, _T0 + daemon._RESUME_PENDING_MAX_AGE_S + 5)
    stall = [f for f in findings if f["code"] == "FLEET-RESUME-STALL"]
    assert len(stall) == 1 and stall[0]["sev"] == "HIGH" and "proj-expire" in _log(tmp_path)
    assert not pending.exists() and pane.submitted == []
    _beat_at(clock, _T0 + daemon._RESUME_PENDING_MAX_AGE_S + 65)
    assert len([f for f in findings if f["code"] == "FLEET-RESUME-STALL"]) == 1


def test_three_beats_on_a_non_typable_screen_alert_once_and_type_nothing(tmp_path, monkeypatch) -> None:
    """TRDD-RJJGXPIK round 3: a pane parked on a screen `resume` cannot be typed into (here the
    Rewind picker) spends no try, but 3 consecutive such beats raise ONE HIGH alert, counted in
    the marker; later beats stay quiet, the marker survives until it expires, nothing is typed."""
    proj, fleet, pane, clock, findings = _stubborn_session(monkeypatch, tmp_path, "proj-menu")
    # The pane policy reads the composer BEFORE the ESC (typable) and the picker appears after it:
    # only then does the ESC land and resume_after_esc meet a screen it cannot type into.
    monkeypatch.setattr(
        daemon.fleet_inject.terminal_trigger,
        "read_pane_text",
        lambda t: _PICKER_FRAME if pane.plans else pane.read(t),
    )
    pending = proj / ".janitor" / "state" / "resume-pending.json"
    _beat_at(clock, _T0)  # ESC beat, screen not typable: streak 1
    fleet[0] = dataclasses.replace(fleet[0], diagnosis="healthy")
    plans_after_esc = len(pane.plans)
    _beat_at(clock, _T0 + 60)  # streak 2
    assert not [f for f in findings if f["code"] == "FLEET-RESUME-STALL"]
    _beat_at(clock, _T0 + 120)  # streak 3 -> alert
    stall = [f for f in findings if f["code"] == "FLEET-RESUME-STALL"]
    assert len(stall) == 1 and stall[0]["sev"] == "HIGH"
    marker = json.loads(pending.read_text(encoding="utf-8"))
    assert marker["not_typable_beats"] == 3 and marker["alerted"] is True and marker["tries"] == 0
    for i in (3, 4):
        _beat_at(clock, _T0 + 60 * i)
    assert len([f for f in findings if f["code"] == "FLEET-RESUME-STALL"]) == 1, "alert once"
    assert len(pane.plans) == plans_after_esc and pane.submitted == [], "nothing typed or pressed"


@pytest.mark.parametrize("optout", ["unarmed", "server_owned", "dead", "disarmed.flag", "kill-switch"])
def test_retry_pass_honours_the_opt_outs_and_drops_the_marker(tmp_path, monkeypatch, optout) -> None:
    """TRDD-RJJGXPIK round 3: an unarmed / server-owned / dead session, a `disarmed.flag`
    project and the machine-wide kill switch each stop the retry pass: no keystroke, the marker
    is dropped, and the drop is logged."""
    proj, fleet, pane, clock, _ = _stubborn_session(monkeypatch, tmp_path, f"proj-{optout.replace('.', '-')}")
    pending = proj / ".janitor" / "state" / "resume-pending.json"
    _beat_at(clock, _T0)
    assert pending.exists()
    if optout in ("unarmed", "server_owned", "dead"):
        fleet[0] = dataclasses.replace(fleet[0], diagnosis=optout)
    elif optout == "disarmed.flag":
        (proj / ".janitor" / "state" / "disarmed.flag").write_text("x", encoding="utf-8")
    else:
        monkeypatch.setattr(daemon.gs, "kill_switch_present", lambda: True)
    pane.stubborn = False
    pane.plans.clear()
    _beat_at(clock, _T0 + 60)
    assert not pending.exists() and pane.submitted == [] and pane.plans == []
    assert "marker dropped" in _log(tmp_path)


def test_a_findings_ledger_fault_is_logged_not_swallowed_silently(tmp_path, monkeypatch) -> None:
    """TRDD-RJJGXPIK round 3: a failing ledger write stays non-fatal but leaves a daemon.log line
    naming the code and the exception, so a lost alert is visible."""
    _setup(monkeypatch, tmp_path, [])

    def _boom(**_kw):
        raise OSError("disk full")

    monkeypatch.setattr(daemon.findings_ledger, "record", _boom)
    daemon._ledger_record(str(tmp_path), sev="HIGH", code="FLEET-RESUME-STALL", msg="m")
    assert "ledger write FAILED (FLEET-RESUME-STALL): disk full" in _log(tmp_path)


def _pane(field_body: str) -> str:
    """A minimal real-shaped Claude Code pane capture with `field_body` in the input field."""
    nbsp = " "
    return "some earlier output\n" + "─" * 40 + f"\n❯{nbsp}{field_body}\n" + "─" * 40 + "\n"


def test_field_busy_guard_gates_command_typing_never_esc(tmp_path, monkeypatch) -> None:
    """2026-07-17 incident guard, exercised through the REAL daemon call site:

    (a) an ESC-only plan (frozen/esc_nudge) fires even though the pane's field reads back
        non-empty — ESC cannot approve/select anything, so it is never gated;
    (b) a COMMAND-typing plan (cron_dead/rearm) on a READABLE channel whose field is
        non-empty is REFUSED, never fired;
    (c) the same command plan fires once the field reads back empty;
    (d) the same command plan fires when the channel cannot be read at all (aimaestro CLI —
        write-only), so an unreadable channel is never permanently locked out.
    """
    import fleet_inject

    fleet = [
        _inst("frozen", "/p/proj-a", {"tmux_pane": "%5"}),
        _inst("cron_dead", "/p/proj-b", {"tmux_pane": "%6"}),
    ]
    fired = _setup(monkeypatch, tmp_path, fleet)
    monkeypatch.setattr(fleet_inject.terminal_trigger, "read_pane_text", lambda rt: _pane("Allow?"))
    daemon.task_session_liveness()
    # (a) ESC-only still fires despite the busy field.
    assert any(p["channel"] == "tmux" and p["command"] == "" for p in fired)
    # (b) the command-typing plan is refused — nothing typed for proj-b this beat.
    assert not any(p["command"] == "/janitor-arm" for p in fired)
    assert "INPUT FIELD BUSY" in _log(tmp_path)
    st_path = daemon._recovery_state_path(tmp_path / "recovery", "/p/proj-b")
    st = json.loads(st_path.read_text(encoding="utf-8"))
    assert st["last_audit"] == "declined_field_busy:rearm"
    assert "attempts" not in st  # nothing tried — no budget spent (mirrors _decline)

    # (c) once the field reads back empty, the SAME command plan fires (fresh beat: clear
    # the per-instance cooldown state files so this isn't blocked by the earlier decision).
    for f in (tmp_path / "recovery").glob("*.json"):
        f.unlink()
    fired.clear()
    monkeypatch.setattr(fleet_inject.terminal_trigger, "read_pane_text", lambda rt: _pane(""))
    daemon.task_session_liveness()
    assert any(p["command"] == "/janitor-arm" for p in fired)
    assert "INPUT FIELD BUSY" not in _log(tmp_path).split("\n")[-1]

    # (d) an unreadable channel (no tmux/iterm identity — aimaestro CLI shape) stays
    # permissive: the command plan fires even though we cannot prove the field is empty.
    for f in (tmp_path / "recovery").glob("*.json"):
        f.unlink()
    fired.clear()
    fleet2 = [
        _inst(
            "cron_dead", "/p/proj-c",
            {"aimaestro_session": "agent-foo", "aimaestro_cli": "/usr/bin/aimaestro-agent.sh"},
        ),
    ]
    monkeypatch.setattr(
        daemon.fleet_scan, "gather_fleet",
        lambda *, now, sweep_stale_rate_limit_s=None, fast_lane=False: fleet2,
    )
    monkeypatch.setattr(fleet_inject.terminal_trigger, "read_pane_text", lambda rt: _pane("Allow?"))
    daemon.task_session_liveness()
    assert any(p["command"] == "/janitor-arm" and p["channel"] == "aimaestro" for p in fired)


def test_field_busy_with_our_own_queued_command_submits_it(tmp_path, monkeypatch) -> None:
    """janitor#261: the field is non-empty because WE typed into it, SOFT, and the command
    never ran. Declining there is self-perpetuating — nothing else drains the field, so the
    session that most needs rescuing becomes the one that can never receive it. The daemon
    must instead recognise its OWN command and finish the send with Enter alone.

    No cooldown is stamped on success: the field is now empty, so the next beat should be
    free to run the real recovery rather than wait out a cooldown it did not need to spend.
    """
    import fleet_inject

    fleet = [_inst("cron_dead", "/p/proj-b", {"tmux_pane": "%6"})]
    fired = _setup(monkeypatch, tmp_path, fleet)
    # The pane shows EXACTLY the command this plan was about to type — ours, unsubmitted.
    monkeypatch.setattr(
        fleet_inject.terminal_trigger, "read_pane_text", lambda rt: _pane("/janitor-arm")
    )
    daemon.task_session_liveness()

    # Enter ALONE: a plan on the same channel that types no new text.
    assert [p["channel"] for p in fired] == ["tmux"]
    assert fired[0]["command"] == ""
    assert "holds OUR unsubmitted '/janitor-arm'" in _log(tmp_path)
    assert "INPUT FIELD BUSY" not in _log(tmp_path)

    import recovery_audit as ra
    assert "submitted_own_queued_command" in [r["outcome"] for r in ra.load_records()]
    # NO per-instance state file at all ⇒ no cooldown was spent, so the very next beat is
    # free to run the real recovery now that the field has been drained.
    assert not daemon._recovery_state_path(tmp_path / "recovery", "/p/proj-b").exists()


def test_field_busy_with_our_command_that_cannot_be_submitted_declines(
    tmp_path, monkeypatch
) -> None:
    """Same shape, but the Enter cannot be delivered. This beat TRIED and achieved nothing,
    so it must stamp the cooldown like any other no-op decision — auditing without stamping
    would re-decide and re-audit every 120 s forever (the unbounded-audit failure `_decline`
    exists to prevent), and an unsubmittable field persists across beats by definition."""
    import fleet_inject

    fleet = [_inst("cron_dead", "/p/proj-b", {"tmux_pane": "%6"})]
    _setup(monkeypatch, tmp_path, fleet)
    monkeypatch.setattr(daemon.fleet_inject, "fire", lambda plan: False)
    monkeypatch.setattr(
        fleet_inject.terminal_trigger, "read_pane_text", lambda rt: _pane("/janitor-arm")
    )
    daemon.task_session_liveness()

    assert "could not submit" in _log(tmp_path)
    st = json.loads(
        daemon._recovery_state_path(tmp_path / "recovery", "/p/proj-b").read_text()
    )
    assert st["last_audit"] == "own_queued_command_unsubmittable:rearm"
    assert st["last_ts"]                # cooldown STAMPED — this beat is not repeated at 120 s
    assert "attempts" not in st         # but no recovery attempt was consumed


def test_crash_loop_alerts_once_then_stays_silent(tmp_path, monkeypatch) -> None:
    """A spent attempt budget (with an elapsed cooldown) trips the crash-loop guard:
    it never fires, alerts a human exactly ONCE, and stays silent thereafter."""
    fleet = [_inst("frozen", "/p/proj-x", {"tmux_pane": "%9"})]
    fired = _setup(monkeypatch, tmp_path, fleet)
    rec = tmp_path / "recovery"
    rec.mkdir(parents=True)
    sf = daemon._recovery_state_path(rec, "/p/proj-x")
    # Seed the spent budget WITH this exact session's identity (pid:tty) — otherwise
    # the identity-stamp guard treats it as a different occupant and correctly resets
    # it (which is itself covered by test_restarted_session_gets_a_fresh_budget below).
    ident = f"{fleet[0].pid}:{fleet[0].tty or ''}"
    sf.write_text(
        json.dumps({"attempts": daemon.fr.MAX_ATTEMPTS, "last_ts": 1, "identity": ident}),
        encoding="utf-8",
    )
    daemon.task_session_liveness()
    assert fired == []
    assert "GIVING UP" in _log(tmp_path)
    assert json.loads(sf.read_text(encoding="utf-8"))["alerted"] is True
    daemon.task_session_liveness()                       # 2nd beat: already alerted
    assert _log(tmp_path).count("GIVING UP") == 1


def test_recovered_instance_resets_its_attempt_budget(tmp_path, monkeypatch) -> None:
    """Once an instance is healthy again, its stale attempt counter is cleared so a
    FUTURE freeze starts with a fresh budget — never inheriting a spent one."""
    fleet = [_inst("healthy", "/p/proj-h", {"tmux_pane": "%1"})]
    _setup(monkeypatch, tmp_path, fleet)
    rec = tmp_path / "recovery"
    rec.mkdir(parents=True)
    sf = daemon._recovery_state_path(rec, "/p/proj-h")
    sf.write_text(json.dumps({"attempts": 3, "last_ts": 1}), encoding="utf-8")
    daemon.task_session_liveness()
    assert not sf.exists()


def test_healthy_with_rate_limited_flag_still_present_keeps_the_episode_open(
    tmp_path, monkeypatch
) -> None:
    """TRDD-L32WC0H7 / F1: a `healthy` diagnosis does NOT mean the episode is over when
    `rate-limited.flag` is still on disk — only `dispatch.py`'s stub run clears that flag, so
    its presence means the heartbeat has not actually reached the model yet. Unlinking the
    attempt counter here is exactly the daemon's own esc_nudge side effect (kill the hung
    turn → the overdue cron fires → the second ESC kills that fire too → next beat reads
    `healthy`) resetting the counter to 0 forever, so `frozen` never escalates past attempt=0."""
    root = tmp_path / "proj-flag"
    (root / ".janitor" / "state").mkdir(parents=True)
    (root / ".janitor" / "state" / daemon.state.RATE_LIMITED_FLAG).write_text("1", encoding="utf-8")
    fleet = [_inst("healthy", str(root), {"tmux_pane": "%4"})]
    _setup(monkeypatch, tmp_path, fleet)
    rec = tmp_path / "recovery"
    rec.mkdir(parents=True)
    sf = daemon._recovery_state_path(rec, str(root))
    sf.write_text(json.dumps({"attempts": 2, "last_ts": 1}), encoding="utf-8")
    daemon.task_session_liveness()
    assert sf.exists()                                    # NOT unlinked — episode still open
    assert json.loads(sf.read_text(encoding="utf-8"))["attempts"] == 2


def test_restarted_session_gets_a_fresh_budget(tmp_path, monkeypatch) -> None:
    """A spent/alerted budget left by a PREVIOUS occupant of the same project dir
    (different pid:tty) must NOT be inherited by a freshly-restarted session — the new
    session did nothing wrong and gets a fresh budget, so it IS recovered (audit C3)."""
    fleet = [_inst("frozen", "/p/proj-r", {"tmux_pane": "%2"})]   # identity 1:ttys1
    fired = _setup(monkeypatch, tmp_path, fleet)
    rec = tmp_path / "recovery"
    rec.mkdir(parents=True)
    sf = daemon._recovery_state_path(rec, "/p/proj-r")
    sf.write_text(
        json.dumps({"attempts": daemon.fr.MAX_ATTEMPTS, "last_ts": 1,
                    "alerted": True, "identity": "99999:ttysOLD"}),  # a vanished session
        encoding="utf-8",
    )
    daemon.task_session_liveness()
    assert len(esc_plans(fired)) == 1               # recovered, NOT refused by a stale budget
    st = json.loads(sf.read_text(encoding="utf-8"))
    assert st["identity"] == "1:ttys1"          # budget rebound to the NEW session
    assert st["attempts"] == 1                  # fresh budget (1st attempt), not the old MAX


def test_corrupt_state_file_does_not_crash_the_beat(tmp_path, monkeypatch) -> None:
    """A valid-JSON-but-not-an-object state file (external tampering) degrades to a
    fresh budget for that instance instead of crashing the whole beat (audit C4)."""
    fleet = [_inst("frozen", "/p/proj-c", {"tmux_pane": "%3"})]
    fired = _setup(monkeypatch, tmp_path, fleet)
    rec = tmp_path / "recovery"
    rec.mkdir(parents=True)
    sf = daemon._recovery_state_path(rec, "/p/proj-c")
    sf.write_text("[1, 2, 3]", encoding="utf-8")   # valid JSON, NOT a dict
    daemon.task_session_liveness()                 # must not raise
    assert len(esc_plans(fired)) == 1               # treated as fresh → recovered


def test_an_unreachable_instance_is_not_re_audited_on_every_beat(tmp_path, monkeypatch) -> None:
    """F9: `attempts`/`last_ts` used to be stamped ONLY on a successful fire, so an instance
    we DECIDE about but cannot poke — no injection channel (a plain terminal, VS Code's
    integrated terminal, an ssh session: neither tmux nor iTerm) — never tripped the cooldown.
    It was re-decided and re-audited on every 120 s beat, forever: ~720 identical records per
    day per instance, which then drove the 1 MB audit trim to evict the real
    fired/hard-restart history the log exists to preserve.

    Three consecutive beats on an unchanged unreachable instance must record ONCE."""
    import recovery_audit as ra

    fleet = [_inst("frozen", "/p/proj-a", {})]          # {} = no pane → no channel
    monkeypatch.setenv("JANITOR_DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "data").mkdir(parents=True, exist_ok=True)
    _setup(monkeypatch, tmp_path, fleet, fire="1")

    for _ in range(3):
        daemon.task_session_liveness()

    outcomes = [r["outcome"] for r in ra.load_records()]
    assert outcomes == ["unreachable"], f"re-audited every beat: {outcomes}"


def test_wedged_target_is_never_typed_at_again(tmp_path, monkeypatch) -> None:
    """TRDD-8DR0X08A F2: queued-but-unexecuted commands at the target's transcript
    tail prove typed input is NOT executing there — the beat must not inject (the
    queue would only grow) and must route to the human channel instead. Since
    TRDD-393Z256I it also spends NO attempt: nothing was tried, so the budget stays honest."""
    fleet = [_inst("cron_dead", "/p/proj-w", {"tmux_pane": "%5"}, trailing=2)]
    fired = _setup(monkeypatch, tmp_path, fleet)
    pushes: list = []
    monkeypatch.setattr(
        daemon.notify, "push", lambda **kw: pushes.append(kw) or "PUSHED"
    )
    daemon.task_session_liveness()
    assert fired == []                                    # never typed at
    assert "WEDGED" in _log(tmp_path)
    sf = daemon._recovery_state_path(tmp_path / "recovery", "/p/proj-w")
    st = json.loads(sf.read_text(encoding="utf-8"))
    assert "attempts" not in st                           # budget NOT spent (was: == 1)
    assert st["last_audit"] == "declined_wedged:rearm"
    assert pushes and pushes[0]["code"] == "FLEET-WEDGED"
    assert pushes[0]["project"] == "proj-w"


def test_session_awaiting_a_human_answer_is_never_typed_at(tmp_path, monkeypatch) -> None:
    """TRDD-8IZ8COQ8. A session parked on ExitPlanMode / a permission prompt is waiting
    for a PERSON, but it looks exactly like a dead one — no transcript growth, no cron
    fire, so the diagnosis lands on `cron_dead`. Measured in this repo 2026-07-17: the
    guardian typed `/janitor-arm` into the approval dialog after 33 minutes of silence.
    The beat must decline, spend an attempt, and route to the human channel."""
    fleet = [_inst("cron_dead", "/p/proj-a", {"tmux_pane": "%7"}, awaiting=True)]
    fired = _setup(monkeypatch, tmp_path, fleet)
    pushes: list = []
    monkeypatch.setattr(
        daemon.notify, "push", lambda **kw: pushes.append(kw) or "PUSHED"
    )
    # Deterministic "present-ish" idle reading: above the 20s typing gate (so the
    # beat actually runs) but well below the 1800s unattended-ESC threshold, so
    # this test exercises ONLY the pre-existing decline+notify path — never the
    # ESC-dismiss addition (covered separately below).
    monkeypatch.setattr(daemon.user_intent, "hid_idle_seconds", lambda **kw: 600.0)
    daemon.task_session_liveness()
    assert fired == []                                    # never typed at
    assert "AWAITING USER" in _log(tmp_path)
    sf = daemon._recovery_state_path(tmp_path / "recovery", "/p/proj-a")
    st = json.loads(sf.read_text(encoding="utf-8"))
    # 2026-08-02 review fix: the awaiting decline must NOT spend attempts — spending
    # budget for an action never tried is what walked action_for to a kill rung (since retired),
    # which dispatched before the guard ran. last_ts still advances (cooldown pacing).
    assert st["attempts"] == 0                            # budget NOT spent on a decline
    assert st["last_ts"] > 0
    assert st["last_audit"] == "declined_awaiting_user:rearm"
    assert pushes and pushes[0]["code"] == "FLEET-AWAITING-USER"
    assert pushes[0]["project"] == "proj-a"


def test_awaiting_user_outranks_even_the_esc_first_rungs(tmp_path, monkeypatch) -> None:
    """The ONE place this guard must be stricter than the wedged one. A frozen target's
    rungs are ESC-first, and the wedged check exempts them because the ESC is the unwedge
    — but an ESC into a pending approval DISMISSES the human's decision. Declining is the
    lesser harm, so `awaiting_user` blocks hard rungs too."""
    fleet = [_inst("frozen", "/p/proj-af", {"tmux_pane": "%8"}, trailing=3, awaiting=True)]
    fired = _setup(monkeypatch, tmp_path, fleet)
    monkeypatch.setattr(daemon.notify, "push", lambda **kw: "PUSHED")
    monkeypatch.setattr(daemon.user_intent, "hid_idle_seconds", lambda **kw: 600.0)
    daemon.task_session_liveness()
    assert fired == [], "an ESC would dismiss the pending prompt — must not fire"
    assert "AWAITING USER" in _log(tmp_path)


def test_wedged_short_circuit_exempts_esc_first_rungs(tmp_path, monkeypatch) -> None:
    """A FROZEN target's gentle rungs are ESC-first — the ESC itself is the unwedge
    (the same policy _fire_fleet_stop applies) — so trailing enqueues must NOT block
    them; only soft enqueue-style injections are pointless against a stuck turn."""
    fleet = [_inst("frozen", "/p/proj-f", {"tmux_pane": "%6"}, trailing=3)]
    fired = _setup(monkeypatch, tmp_path, fleet)
    daemon.task_session_liveness()
    assert len(esc_plans(fired)) == 1                     # still fired: ESC unwedges


def test_awaiting_user_present_never_esc_dismisses(tmp_path, monkeypatch) -> None:
    """Owner directive 2026-08-11 + the 2026-07-17 incident: a human recently at the
    machine must never have their pending prompt touched — only the pre-existing
    decline+notify path runs, exactly as before this feature."""
    proj = tmp_path / "proj-esc-present"
    fleet = [_inst("cron_dead", str(proj), {"tmux_pane": "%9"}, awaiting=True)]
    fired = _setup(monkeypatch, tmp_path, fleet)
    monkeypatch.setattr(daemon.notify, "push", lambda **kw: "PUSHED")
    # Present-ish: above the 20s typing gate, well below the 1800s unattended bar.
    monkeypatch.setattr(daemon.user_intent, "hid_idle_seconds", lambda **kw: 600.0)
    daemon.task_session_liveness()
    assert fired == [], "the human is present — nothing may be typed, not even ESC"
    ledger = proj / ".janitor" / "state" / "findings-ledger.ndjsonl"
    assert not ledger.exists(), "no dismissal happened, so nothing should be recorded"


def test_awaiting_user_unattended_esc_dismisses_and_records(tmp_path, monkeypatch) -> None:
    """Past the unattended threshold, the guard may ESC-dismiss the stale dialog —
    never answer it — and MUST leave a durable, findable record of what happened."""
    proj = tmp_path / "proj-esc-unattended"
    fleet = [_inst("cron_dead", str(proj), {"tmux_pane": "%10"}, awaiting=True)]
    fired = _setup(monkeypatch, tmp_path, fleet)
    monkeypatch.setattr(daemon.notify, "push", lambda **kw: "PUSHED")
    # Comfortably unattended: above both the 20s typing gate and the 1800s bar.
    monkeypatch.setattr(daemon.user_intent, "hid_idle_seconds", lambda **kw: 5000.0)
    daemon.task_session_liveness()
    assert len(fired) == 1, "exactly one ESC plan must fire for the parked dialog"
    plan = fired[0]
    assert plan["command"] == "", "the plan must be ESC-only — never a typed command"
    ledger = proj / ".janitor" / "state" / "findings-ledger.ndjsonl"
    assert ledger.exists(), "the dismissal must be recorded so a human can learn of it"
    entries = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    assert any(e["code"] == "FLEET-AWAITING-DISMISS" for e in entries)


def test_awaiting_dismiss_record_is_human_only_and_does_not_claim_a_verified_dismissal(tmp_path, monkeypatch) -> None:
    """janitor#404: the row is marked actor=human (only the owner can act on it) and its text says the ESC was
    sent and observed unverified, never that the prompt was dismissed."""
    proj = tmp_path / "proj-esc-record"
    fleet = [_inst("cron_dead", str(proj), {"tmux_pane": "%10"}, awaiting=True)]
    _setup(monkeypatch, tmp_path, fleet)
    monkeypatch.setattr(daemon.notify, "push", lambda **kw: "PUSHED")
    monkeypatch.setattr(daemon.user_intent, "hid_idle_seconds", lambda **kw: 5000.0)
    daemon.task_session_liveness()
    ledger = proj / ".janitor" / "state" / "findings-ledger.ndjsonl"
    entries = [json.loads(line) for line in ledger.read_text(encoding="utf-8").splitlines()]
    (row,) = [e for e in entries if e["code"] == "FLEET-AWAITING-DISMISS"]
    assert row["actor"] == "human"
    assert "observed unverified" in row["msg"] and "ESC-dismissed" not in row["msg"]
    # janitor#404: the figure is how long keyboard and mouse were idle, not how long the prompt waited, and the
    # ledger cuts msg at 120 characters, so the remedy at the end must still be there.
    assert "keyboard and mouse idle 5000s" in row["msg"] and row["msg"].endswith("review what was asked")
    assert "unattended" not in row["msg"]
    assert "ESC-SENT stale prompt" in _log(tmp_path)


# --- TRDD-WKTD5JTC: the retry-wedge ESC rung, exercised through the REAL daemon path ---

def test_retry_wedged_trailing_enqueues_does_not_decline(tmp_path, monkeypatch) -> None:
    """Advisor correction #2's OTHER half: `injection_is_hard(retry_wedged)` must be True,
    else the `trailing_enqueues` wedged-target short-circuit (daemon.py) declines the ESC
    and pages a human instead of injecting — exactly the failure the advisor flagged. A
    retry-wedged pane commonly HAS trailing enqueues (its own earlier typed nudge queued
    behind the frozen turn), so this must still fire the ESC."""
    proj = tmp_path / "proj-rw"
    fleet = [_inst("retry_wedged", str(proj), {"tmux_pane": "%5"}, trailing=2)]
    fired = _setup(monkeypatch, tmp_path, fleet)
    pushes: list = []
    monkeypatch.setattr(daemon.notify, "push", lambda **kw: pushes.append(kw) or "PUSHED")
    daemon.task_session_liveness()
    assert len(esc_plans(fired)) == 1, "the ESC must fire despite trailing enqueues"
    assert fired.pane.submitted == ["resume"], "first pass types only the bare `resume` (TRDD-RJJGXPIK), never a slash-command"
    assert "WEDGED" not in _log(tmp_path)
    assert pushes == [], "no human paging — the ESC itself is the recovery"


def test_retry_wedged_writes_rate_limited_flag_before_the_esc(tmp_path, monkeypatch) -> None:
    """TRDD-WKTD5JTC §1b (empirically measured): an ESC that breaks the retry wedge fires
    plain `Stop`, not `on-stop-failure` — nothing else writes rate-limited.flag on this
    path. The daemon must write it itself, BEFORE firing, or the wedge breaks and the
    session then just sits idle with no resume cue — strictly worse than the wedge."""
    proj = tmp_path / "proj-flag"
    proj.mkdir()
    fleet = [_inst("retry_wedged", str(proj), {"tmux_pane": "%9"})]
    fired = _setup(monkeypatch, tmp_path, fleet)
    flag = proj / ".janitor" / "state" / "rate-limited.flag"
    since = proj / ".janitor" / "state" / "rate-limited-since.ts"
    assert not flag.exists()
    daemon.task_session_liveness()
    assert len(esc_plans(fired)) == 1
    assert flag.is_file(), "rate-limited.flag must exist once the ESC has fired"
    assert since.read_text(encoding="utf-8").strip().isdigit()


def test_retry_wedged_dry_run_writes_no_flag(tmp_path, monkeypatch) -> None:
    """A dry run (firing OFF) must not write the flag either — nothing was actually
    injected, so claiming a rate-limit window would be a lie no ESC ever produced."""
    proj = tmp_path / "proj-dry"
    proj.mkdir()
    fleet = [_inst("retry_wedged", str(proj), {"tmux_pane": "%9"})]
    fired = _setup(monkeypatch, tmp_path, fleet, fire="0")
    daemon.task_session_liveness()
    assert fired == []
    flag = proj / ".janitor" / "state" / "rate-limited.flag"
    assert not flag.exists()


def test_retry_wedged_never_escalates_even_at_max_attempts(tmp_path, monkeypatch) -> None:
    """Advisor correction #1, end-to-end: a retry-wedged instance walked all the way to
    a spent attempt budget still gets ESC-only — it must NEVER reach a kill rung the way
    a `frozen` instance's 'ladder' would at the same attempt count."""
    fleet = [_inst("retry_wedged", "/p/proj-max", {"tmux_pane": "%3"})]
    fired = _setup(monkeypatch, tmp_path, fleet)
    rec = tmp_path / "recovery"
    rec.mkdir(parents=True)
    sf = daemon._recovery_state_path(rec, "/p/proj-max")
    ident = f"{fleet[0].pid}:{fleet[0].tty or ''}"
    sf.write_text(
        json.dumps({"attempts": daemon.fr.MAX_ATTEMPTS - 1, "last_ts": 1, "identity": ident}),
        encoding="utf-8",
    )
    daemon.task_session_liveness()
    assert len(esc_plans(fired)) == 1
    assert fired.pane.submitted == ["resume"], "first pass is ESC + bare `resume` (TRDD-RJJGXPIK) — never a kill"


def test_awaiting_user_unknown_idle_never_esc_dismisses(tmp_path, monkeypatch) -> None:
    """`hid_idle_seconds` returning None means "cannot tell" — fail toward NOT
    touching the pane, same as the typing gate above the loop."""
    proj = tmp_path / "proj-esc-unknown"
    fleet = [_inst("cron_dead", str(proj), {"tmux_pane": "%11"}, awaiting=True)]
    fired = _setup(monkeypatch, tmp_path, fleet)
    monkeypatch.setattr(daemon.notify, "push", lambda **kw: "PUSHED")
    monkeypatch.setattr(daemon.user_intent, "hid_idle_seconds", lambda **kw: None)
    daemon.task_session_liveness()
    assert fired == [], "an unknown idle reading must never license an ESC"
    ledger = proj / ".janitor" / "state" / "findings-ledger.ndjsonl"
    assert not ledger.exists()


def test_an_unchanged_decline_audits_once_but_escalates_once_past_the_threshold(
    tmp_path, monkeypatch
) -> None:
    """TRDD-FB84YUGT: a correct decline that becomes a permanent stall must reach the human.

    The 2026-08-23 incident: a `declined_field_busy` held this project silent for 10.3 h and
    left exactly ONE audit row. That row was the DESIGNED behaviour (`_decline`'s F9 dedupe
    records a steady state once, not 720 times a day) — so the bug was never a missing
    detector, it was that the same cooldown removed the only surface that could notice the
    DURATION.

    The two requirements therefore pull in opposite directions, and that is the whole point:
    asserting only the single audit row passes on the pre-fix code, and asserting only the
    escalation passes on an implementation that has regressed F9 into per-beat spam. A test
    that checks one of them certifies a broken guardian, so both are asserted here.
    """
    import types

    import fleet_inject

    clock = {"t": 1_000_000}
    fleet = [_inst("cron_dead", "/p/proj-stall", {"tmux_pane": "%9"})]
    _setup(monkeypatch, tmp_path, fleet)
    # Rebind only the daemon's own `time` reference — patching `time.time` itself would
    # move the clock for every other library in the process.
    monkeypatch.setattr(
        daemon, "time",
        types.SimpleNamespace(
            time=lambda: float(clock["t"]), sleep=lambda _s: None, monotonic=lambda: float(clock["t"])
        ),
    )
    # A field the janitor did not type => the decline under test, on every beat.
    monkeypatch.setattr(fleet_inject.terminal_trigger, "read_pane_text", lambda rt: _pane("half a sen"))
    findings: list = []
    monkeypatch.setattr(daemon.findings_ledger, "record", lambda **kw: findings.append(kw))

    # Six beats spanning 5000 s — each gap clears the 900 s cooldown, and the span crosses
    # the 3600 s escalation threshold with beats on both sides of it.
    for _ in range(6):
        daemon.task_session_liveness()
        clock["t"] += 1000

    st_path = daemon._recovery_state_path(tmp_path / "recovery", "/p/proj-stall")
    st = json.loads(st_path.read_text(encoding="utf-8"))
    assert st["last_audit"] == "declined_field_busy:rearm"
    assert st["escalated"] is True

    audit = tmp_path / "recovery-audit.ndjson"
    rows = [
        json.loads(ln)
        for ln in audit.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ] if audit.exists() else []
    stall_rows = [r for r in rows if r.get("project_root") == "/p/proj-stall"]
    assert len(stall_rows) == 1, f"F9 dedupe regressed — {len(stall_rows)} audit rows: {stall_rows}"

    assert len(findings) == 1, f"expected exactly one escalation, got {len(findings)}: {findings}"
    f = findings[0]
    assert f["code"] == "FLEET-DECLINE-STALL"
    assert f["sev"] == "HIGH"
    assert str(f["project_dir"]) == "/p/proj-stall"
    # The remedy is one keystroke by a human who does not know they are the blocker, so the
    # message has to name WHAT is blocking — `declined_field_busy` alone tells them nothing.
    assert "input field" in f["msg"], f["msg"]
    assert "unchanged for" in f["msg"], f["msg"]


def test_a_decline_that_changes_shape_restarts_its_own_stall_clock(tmp_path, monkeypatch) -> None:
    """The duration is measured from when the SIGNATURE appeared, not from first contact.

    A decline that flips shape is a different situation and gets a fresh clock; the inverse
    mistake — re-stamping `sig_since` on an UNCHANGED decline — is the one that silently
    defeats the whole escalation, because a permanent stall would then stay permanently one
    beat old and never cross the threshold. Both directions are pinned here.
    """
    import types

    import fleet_inject

    clock = {"t": 2_000_000}
    fleet = [_inst("cron_dead", "/p/proj-flip", {"tmux_pane": "%9"})]
    _setup(monkeypatch, tmp_path, fleet)
    monkeypatch.setattr(
        daemon, "time",
        types.SimpleNamespace(
            time=lambda: float(clock["t"]), sleep=lambda _s: None, monotonic=lambda: float(clock["t"])
        ),
    )
    findings: list = []
    monkeypatch.setattr(daemon.findings_ledger, "record", lambda **kw: findings.append(kw))
    monkeypatch.setattr(fleet_inject.terminal_trigger, "read_pane_text", lambda rt: _pane("busy"))

    st_path = daemon._recovery_state_path(tmp_path / "recovery", "/p/proj-flip")
    daemon.task_session_liveness()
    first_since = json.loads(st_path.read_text(encoding="utf-8"))["sig_since"]

    # UNCHANGED across four more beats: the clock must NOT restart. Four, not three —
    # 4 × 1000 s clears the 3600 s threshold, and three would sit just under it. That
    # off-by-one is worth pinning in a comment: a version of this test that stopped at
    # 3000 s passed the "no restart" half while silently proving nothing about escalation.
    for _ in range(4):
        clock["t"] += 1000
        daemon.task_session_liveness()
    st = json.loads(st_path.read_text(encoding="utf-8"))
    assert st["sig_since"] == first_since, "an unchanged decline must not restart its own clock"
    assert len(findings) == 1  # crossed 3600 s during those beats

    # CHANGED shape: the pane goes away entirely, so the decline flips from
    # `declined_field_busy` to `unreachable`. Fresh clock, and the escalation re-armed
    # rather than left suppressed by the previous one — otherwise a session that stalls
    # for a second, different reason would never be reported again.
    clock["t"] += 1000
    fleet[0].terminal.clear()
    daemon.task_session_liveness()
    st2 = json.loads(st_path.read_text(encoding="utf-8"))
    assert st2["last_audit"] != st["last_audit"], "the decline should have changed shape"
    assert st2["sig_since"] > first_since, "a changed decline must get a fresh clock"
    assert st2["escalated"] is False, "a changed decline must re-arm the escalation"
    assert len(findings) == 1, "the re-armed escalation must wait for the threshold again"


# --- TRDD-KE88RIKX box 6: the FIRED/REFUSED lines must name the PANE CLASS ------------------
#
# The acceptance box asks "did an ESC-only rung land at a WORKING pane?". Before these tests
# the log could not answer it: the FIRED line carried `[frozen]`, which is the SESSION
# diagnosis, while the pane class the policy table actually branches on was never printed.
# A criterion naming a field the evidence never records reads as "pass" forever.
#
# These tests pin the field itself. Without them the 213-test daemon suite proves only that
# the edit did not crash — nothing asserted either line's content.

_WORKING_PANE = (
    _PROJECT_ROOT / "tests" / "fixtures" / "pane_frames" / "synthetic-working-spinner.txt"
).read_text(encoding="utf-8")


def test_fired_line_names_the_pane_class_so_box6_is_answerable(tmp_path, monkeypatch) -> None:
    """A rung that LANDS logs `pane=<kind>` — the field box 6 greps for."""
    fleet = [_inst("frozen", "/p/proj-a", {"tmux_pane": "%5"})]
    fired = _setup(monkeypatch, tmp_path, fleet)          # _setup serves the IDLE frame
    daemon.task_session_liveness()
    assert len(esc_plans(fired)) == 1
    log = _log(tmp_path)
    assert "FIRED esc_nudge" in log
    assert "pane=idle" in log, "the FIRED line must name the pane class, not only the diagnosis"


def test_a_working_pane_refuses_esc_nudge_and_the_refusal_names_pane_working(
    tmp_path, monkeypatch
) -> None:
    """THE BOX-6 POSITIVE CONTROL, and proof the state it requires is REACHABLE.

    Box 6 (a) needs at least one `REFUSED … would esc_nudge … (pane=working)` line, or the
    box's other half — an absence — could pass on a quiet week having proven nothing. This
    test establishes the pair `working` + `esc_nudge` actually co-occurs: a session diagnosed
    `frozen` (a 15-minute-stale transcript is invisible on screen) whose pane is mid-turn is
    exactly the case KE88RIKX exists for, and the policy must refuse rather than cancel the
    live turn."""
    fleet = [_inst("frozen", "/p/proj-a", {"tmux_pane": "%5"})]
    fired = _setup(monkeypatch, tmp_path, fleet)
    # Last write wins over _setup's IDLE frame (the harness documents this seam).
    monkeypatch.setattr(
        daemon.fleet_inject.terminal_trigger, "read_pane_text", lambda rt: _WORKING_PANE
    )
    daemon.task_session_liveness()
    log = _log(tmp_path)
    assert fired == [], "an ESC-only rung must never reach a working pane"
    assert "REFUSED by the pane policy" in log
    assert "would esc_nudge" in log, "the action token box 6 greps for"
    assert "(pane=working)" in log, "the refusal must name the class, or box 6 (a) is ungreppable"
    assert "FIRED esc_nudge" not in log


def test_an_unreadable_pane_logs_unread_and_never_reads_as_working(
    tmp_path, monkeypatch
) -> None:
    """`pane=unread` is a DISTINCT token on purpose: collapsing it to anything else would let
    a pane nobody could see be counted as evidence about a working one, which is the exact
    confusion the field was added to remove. Box 6's grep for `pane=working` must not match.

    The first version of this test asserted `"pane=unread" in log or "REFUSED" in log`. That
    disjunction PASSED against the pre-fix daemon — `REFUSED` was already there — so it was a
    check that could not fail, caught only by running the mutation probe the other two tests
    in this block were written to satisfy. The `or` is the whole defect: a weak clause in a
    disjunction makes every strong clause beside it decorative.

    WHICH line carries the token, read from a real run rather than assumed: the unreadable
    pane refuses at the readable-channel-could-not-be-read guard, so this asserts the
    **REFUSED** line, not the FIRED one —
    `… REFUSED by the pane policy — would esc_nudge; … (pane=unread)`, preceded by
    `pane-policy: recovery_rung skipped — readable channel could not be read`."""
    fleet = [_inst("frozen", "/p/proj-a", {"tmux_pane": "%5"})]
    _setup(monkeypatch, tmp_path, fleet)
    monkeypatch.setattr(daemon.fleet_inject.terminal_trigger, "read_pane_text", lambda rt: None)
    daemon.task_session_liveness()
    log = _log(tmp_path)
    assert "pane=unread" in log, "an unreadable pane must be named, not left silent"
    assert "pane=working" not in log


def _wedged_clock(monkeypatch, start: int) -> dict:
    """Rebind only the daemon's own `time` reference to a fake clock (see the stall tests)."""
    import types

    clock = {"t": start}
    monkeypatch.setattr(
        daemon, "time",
        types.SimpleNamespace(
            time=lambda: float(clock["t"]), sleep=lambda _s: None, monotonic=lambda: float(clock["t"])
        ),
    )
    return clock


def test_a_long_wedge_spends_no_attempts_and_escalates_once_past_the_threshold(
    tmp_path, monkeypatch
) -> None:
    """TRDD-393Z256I: a wedged beat types NOTHING, so it must not spend the recovery budget.

    It used to write attempts+1 on every wedged beat, so a long turn with queued input walked
    the counter to crash_loop and logged "recovery is looping" for a recovery that never ran
    (measured: five episodes 10-08..10-10 with zero fired rows). Now the beat declines through
    `_decline`: attempts stay 0, the WEDGED log line and the FLEET-WEDGED push happen exactly
    once, and the shared 1 h stall escalation reports FLEET-DECLINE-STALL exactly once."""
    clock = _wedged_clock(monkeypatch, 3_000_000)
    fleet = [_inst("cron_dead", "/p/proj-longwedge", {"tmux_pane": "%5"}, trailing=2)]
    fired = _setup(monkeypatch, tmp_path, fleet)
    pushes: list = []
    monkeypatch.setattr(daemon.notify, "push", lambda **kw: pushes.append(kw) or "PUSHED")
    findings: list = []
    monkeypatch.setattr(daemon.findings_ledger, "record", lambda **kw: findings.append(kw))

    # Seven beats 900 s apart (0..5400 s): each clears the cooldown, and beat 5 lands exactly
    # on the 3600 s escalation threshold.
    for _ in range(7):
        daemon.task_session_liveness()
        clock["t"] += 900

    sf = daemon._recovery_state_path(tmp_path / "recovery", "/p/proj-longwedge")
    st = json.loads(sf.read_text(encoding="utf-8"))
    assert st.get("attempts", 0) == 0, st
    assert not st.get("alerted"), st
    assert st["last_audit"] == "declined_wedged:rearm"
    log = _log(tmp_path)
    assert "GIVING UP" not in log
    assert fired == []
    assert log.count(" WEDGED (") == 1, log
    assert [p["code"] for p in pushes] == ["FLEET-WEDGED"], pushes
    stall = [f for f in findings if f["code"] == "FLEET-DECLINE-STALL"]
    assert len(stall) == 1, findings
    assert "answer any pending dialog" in stall[0]["msg"], stall[0]["msg"]


def test_a_rearm_that_really_fired_four_times_still_reaches_crash_loop(
    tmp_path, monkeypatch
) -> None:
    """TRDD-393Z256I guard: dropping attempt-spending from the WEDGED branch must leave the
    budget intact for recoveries that actually type — four fired re-arms still trip the gate."""
    clock = _wedged_clock(monkeypatch, 4_000_000)
    fleet = [_inst("cron_dead", "/p/proj-loop", {"tmux_pane": "%5"})]
    fired = _setup(monkeypatch, tmp_path, fleet)
    for _ in range(daemon.fr.MAX_ATTEMPTS):
        daemon.task_session_liveness()
        clock["t"] += 1000
    assert len(fired) == daemon.fr.MAX_ATTEMPTS
    daemon.task_session_liveness()                       # budget spent: gate says crash_loop
    assert len(fired) == daemon.fr.MAX_ATTEMPTS          # no fifth keystroke
    assert "GIVING UP" in _log(tmp_path)


def _spent_budget(monkeypatch, tmp_path: Path, diagnosis: str, root: str, *, pid: int = 1):
    """Seed a spent attempt budget (matching identity, elapsed cooldown) and capture every
    finding + push the give-up produces. Returns (fleet, state_file, findings, pushes)."""
    inst = dataclasses.replace(_inst(diagnosis, root, {"tmux_pane": "%9"}), pid=pid)
    fleet = [inst]
    _setup(monkeypatch, tmp_path, fleet)
    findings: list = []
    pushes: list = []
    rec = tmp_path / "recovery"
    rec.mkdir(parents=True, exist_ok=True)
    def _record(**kw) -> None:
        findings.append(kw)

    def _push(**kw) -> str:
        pushes.append(kw)
        return "pushed"

    monkeypatch.setattr(daemon.findings_ledger, "record", _record)
    monkeypatch.setattr(daemon.notify, "push", _push)
    sf = daemon._recovery_state_path(rec, root)
    sf.write_text(
        json.dumps({
            "attempts": daemon.fr.MAX_ATTEMPTS, "last_ts": 1, "identity": f"{pid}:{inst.tty or ''}",
        }),
        encoding="utf-8",
    )
    return fleet, sf, findings, pushes


def _give_ups(items: list) -> list:
    return [i for i in items if i.get("code") == "FLEET-GIVE-UP"]


@pytest.mark.parametrize(
    ("diagnosis", "phrase"),
    [
        ("cron_dead", "re-arm was typed"),
        ("version_mismatch", "reload was typed"),
        ("retry_wedged", "ESC nudges did not clear"),
    ],
)
def test_give_up_on_a_non_frozen_diagnosis_reaches_the_ledger_and_the_owner_once(
    tmp_path, monkeypatch, diagnosis, phrase
) -> None:
    """TRDD-366Y1OUH: a crash-loop give-up on any diagnosis records ONE descriptive
    FLEET-GIVE-UP finding and ONE owner push per episode, never an imperative, never over 120."""
    _fleet, _sf, findings, pushes = _spent_budget(monkeypatch, tmp_path, diagnosis, "/p/proj-g")
    for _ in range(3):
        daemon.task_session_liveness()
    ledger = _give_ups(findings)
    sent = _give_ups(pushes)
    assert len(ledger) == 1 and len(sent) == 1
    assert phrase in ledger[0]["msg"]
    assert sent[0]["summary"] == ledger[0]["msg"]
    assert ledger[0]["sev"] == "HIGH" and sent[0]["sev"] == "HIGH"
    assert sent[0]["project"] == "proj-g"
    for text in (ledger[0]["msg"], sent[0]["summary"], sent[0]["hint"]):
        assert "/reload-plugins" not in text and "run /" not in text
    assert len(ledger[0]["msg"]) <= 120


def test_give_up_on_a_dead_session_says_nothing_was_relaunched_when_relaunch_is_off(
    tmp_path, monkeypatch
) -> None:
    """TRDD-366Y1OUH: the hard-restart rung is DEFAULT-OFF (dry run), so the give-up for a
    `dead` pane must say nothing was relaunched instead of claiming an attempt happened."""
    monkeypatch.delenv("CLAUDE_PLUGIN_OPTION_FLEET_HARD_RESTART_ENABLED", raising=False)
    _fleet, _sf, findings, pushes = _spent_budget(monkeypatch, tmp_path, "dead", "/p/proj-d")
    daemon.task_session_liveness()
    ledger = _give_ups(findings)
    assert len(ledger) == 1 and len(_give_ups(pushes)) == 1
    assert "nothing was relaunched" in ledger[0]["msg"]
    assert len(ledger[0]["msg"]) <= 120


def test_a_new_session_identity_gets_its_own_give_up_entry(tmp_path, monkeypatch) -> None:
    """TRDD-366Y1OUH: the once-gate is per episode — a restarted session (new pid) that spends
    its own budget produces a second FLEET-GIVE-UP entry, not silence."""
    fleet, sf, findings, pushes = _spent_budget(monkeypatch, tmp_path, "cron_dead", "/p/proj-n")
    daemon.task_session_liveness()
    assert len(_give_ups(findings)) == 1
    fleet[0] = dataclasses.replace(fleet[0], pid=2)      # the session restarted
    daemon.task_session_liveness()                       # identity changed → budget reset
    st = json.loads(sf.read_text(encoding="utf-8"))
    # Prove the reset itself, so the re-alert below cannot come from a rewritten file alone.
    assert st["identity"].startswith("2:"), st
    assert "alerted" not in st, st
    assert st.get("attempts", 0) <= 1, st
    assert len(_give_ups(findings)) == 1
    st.update({"attempts": daemon.fr.MAX_ATTEMPTS, "last_ts": 1})  # keep every other key
    sf.write_text(json.dumps(st), encoding="utf-8")
    daemon.task_session_liveness()
    assert len(_give_ups(findings)) == 2 and len(_give_ups(pushes)) == 2


def test_frozen_give_up_keeps_its_own_finding_and_adds_no_generic_one(tmp_path, monkeypatch) -> None:
    """TRDD-366Y1OUH guard: `frozen` keeps exactly one HEARTBEAT-FIRES-STALL and gains no
    FLEET-GIVE-UP (TRDD-L32WC0H7)."""
    _fleet, _sf, findings, pushes = _spent_budget(monkeypatch, tmp_path, "frozen", "/p/proj-f")
    daemon.task_session_liveness()
    daemon.task_session_liveness()
    assert [f["code"] for f in findings].count("HEARTBEAT-FIRES-STALL") == 1
    assert _give_ups(findings) == [] and _give_ups(pushes) == []



def test_fast_lane_wedge_on_a_recent_transcript_is_escaped_through_the_real_beat(
    tmp_path, monkeypatch
) -> None:
    """TRDD-RJJGXPIK fast lane, END TO END (nothing between the scan and the keystroke is
    skipped): the Instance comes from the REAL `fleet_scan.diagnose_root` fed two beats 120 s
    apart whose pane shows a byte-identical `Retrying in 12s` — with a transcript only 100-220 s
    quiet, an `active` session (below ACTIVE_FRESH_S), far from the 15-minute STALE_S gate — and
    the REAL `task_session_liveness` must fire an Escape plan at it. The negative control is a
    session of the same age that sits idle at its prompt with the same stale banner on screen:
    same pane text, same ages, and no keystroke at all."""
    banner = (
        "⏺ earlier output\n✻ Rate limited · Retrying in 12s · attempt 3/300\n"
        + "─" * 40 + "\n❯ \n" + "─" * 40 + "\n"
    )
    fleet: list = []
    fired = _setup(monkeypatch, tmp_path, fleet)

    def _beats(name: str, rows: list[tuple[int, str, str]]) -> "fleet_scan.Instance":
        proj = tmp_path / name
        (proj / ".janitor" / "state").mkdir(parents=True)
        _write_transcript(tmp_path, monkeypatch, proj, rows)
        term = {"tmux_pane": "%5"}
        # The banner is patched in ONLY around the scan: the daemon's own pane reads (policy,
        # read-back) must keep seeing the LivePane composer, or the typed `resume` never reads back.
        with monkeypatch.context() as scan:
            scan.setattr(fleet_scan, "capture_pane_text", lambda _t: banner)
            scan.setattr(fleet_scan, "_sleep", lambda _s: None)  # only the recheck wait, not the logic
            first = fleet_scan.diagnose_root(
                str(proj), now=_T0, transcript_age=100, terminal=term, fast_lane=True
            )
            assert first[0] == "healthy", "first sighting is only a baseline"
            diag, recovery, _ = fleet_scan.diagnose_root(
                str(proj), now=_T0 + 120, transcript_age=220, terminal=term, fast_lane=True
            )
        inst = fleet_scan.Instance(
            pid=1, command="claude", tty="ttys1", project_root=str(proj), terminal=term,
            diagnosis=diag, recovery=recovery, dispatch_age_s=None,
            active=220 < fleet_scan.ACTIVE_FRESH_S, transcript_age_s=220,
        )
        assert inst.active
        return inst

    busy = _beats("proj-fast", [(_T0 - 100, "user", "say hi")])
    assert busy.diagnosis == "retry_wedged"
    fleet[:] = [busy]
    daemon.task_session_liveness()
    assert esc_plans(fired), "the fast-lane wedge must reach an Escape keystroke"
    assert "FIRED esc_nudge" in _log(tmp_path)

    fired.clear()
    idle = _beats("proj-idle", [(_T0 - 100, "user", "say hi"), (_T0 - 97, "assistant", "hi")])
    assert idle.diagnosis == "healthy"
    fleet[:] = [idle]
    daemon.task_session_liveness()
    assert list(fired) == [], "an idle session with a stale banner must receive no keystroke at all"



def test_only_the_liveness_beat_opts_into_the_fast_lane(tmp_path, monkeypatch) -> None:
    """TRDD-RJJGXPIK rule (a): `task_session_liveness` calls `gather_fleet(fast_lane=True)`;
    the opt-in is what lets the scan read quiet in-flight panes, and no other caller passes it."""
    seen: list[dict] = []
    _setup(monkeypatch, tmp_path, [])

    def _spy_scan(**kw):
        seen.append(kw)
        return []

    monkeypatch.setattr(daemon.fleet_scan, "gather_fleet", _spy_scan)
    daemon.task_session_liveness()
    assert [kw.get("fast_lane") for kw in seen] == [True]


# --- TRDD-XVJ30M61 (logging only): one retry-wedge countdown line per project per beat ---


def _seed_episode(root: Path, *, attempt: int, last_retry_in: str | None, age: int) -> None:
    """A persisted retry-wedge episode file whose pane read happened `age` seconds ago."""
    import time

    sdir = root / ".janitor" / "state"
    sdir.mkdir(parents=True)
    (sdir / fleet_scan._RETRY_WEDGE_STATE_FILE).write_text(
        json.dumps({"attempt": attempt, "confirmed": True, "read_at": int(time.time()) - age,
                    "last_retry_in": last_retry_in}),
        encoding="utf-8",
    )


def _countdown_lines(tmp_path: Path) -> list[str]:
    return [ln for ln in _log(tmp_path).splitlines() if " retry_wedge@" in ln]


def _countdown_fleet(tmp_path: Path) -> list:
    """Two instances on proj-a, one on proj-b (both with a seeded episode), one on proj-c (none)."""
    roots = {name: tmp_path / name for name in ("proj-a", "proj-b", "proj-c")}
    for r in roots.values():
        r.mkdir()
    _seed_episode(roots["proj-a"], attempt=5, last_retry_in="0s", age=1000)
    _seed_episode(roots["proj-b"], attempt=9, last_retry_in=None, age=1000)
    term = {"tmux_pane": "%5"}
    return [
        _inst("healthy", str(roots["proj-a"]), term),
        _inst("healthy", str(roots["proj-a"]), {"tmux_pane": "%6"}),
        _inst("healthy", str(roots["proj-b"]), term),
        _inst("healthy", str(roots["proj-c"]), term),
    ]


def test_the_beat_logs_exactly_one_countdown_line_per_project_root(tmp_path, monkeypatch) -> None:
    """Two instances on one root share one episode file: ONE line for it, `instances=2`; another
    root with an episode gets its own line; a root with no episode gets none."""
    fleet = _countdown_fleet(tmp_path)
    _setup(monkeypatch, tmp_path, fleet)
    monkeypatch.setattr(daemon.user_intent, "hid_idle_seconds", lambda **kw: 600.0)
    daemon.task_session_liveness()
    lines = _countdown_lines(tmp_path)
    assert len(lines) == 2, lines
    (line_a,) = [ln for ln in lines if "session-liveness: proj-a retry_wedge@5[0s] read_age=" in ln]
    assert line_a.endswith(" instances=2")
    (line_b,) = [ln for ln in lines if "session-liveness: proj-b retry_wedge@9 read_age=" in ln]
    assert line_b.endswith(" instances=1")
    assert "[" not in line_b.split("retry_wedge@9", 1)[1]
    assert "proj-c" not in "".join(lines)
    age = int(line_a.split("read_age=", 1)[1].split("s", 1)[0])
    assert 1000 <= age < 1060


def test_a_typing_deferred_beat_still_logs_the_countdown_lines(tmp_path, monkeypatch) -> None:
    """The line is logged BEFORE the typing gate: a beat deferred because the human typed
    (HID idle 3 s, under the 20 s gate) still emits it, next to the deferral line."""
    fleet = _countdown_fleet(tmp_path)
    _setup(monkeypatch, tmp_path, fleet)
    monkeypatch.setattr(daemon.user_intent, "hid_idle_seconds", lambda **kw: 3.0)
    daemon.task_session_liveness()
    assert "user typing" in _log(tmp_path), "premise: the beat really was deferred"
    assert len(_countdown_lines(tmp_path)) == 2


def test_a_countdown_logging_fault_never_breaks_the_beat(tmp_path, monkeypatch) -> None:
    """Fail-open: a raising token reader is swallowed and the rest of the beat still runs."""
    fleet = _countdown_fleet(tmp_path)
    _setup(monkeypatch, tmp_path, fleet)
    monkeypatch.setattr(daemon.user_intent, "hid_idle_seconds", lambda **kw: 3.0)

    def _boom(root: str, now: int) -> str:
        raise RuntimeError("boom")

    monkeypatch.setattr(daemon.fleet_scan, "retry_wedge_log_token", _boom)
    daemon.task_session_liveness()
    assert "user typing" in _log(tmp_path)
    assert _countdown_lines(tmp_path) == []


def _cut_fleet(monkeypatch, tmp_path: Path) -> None:
    """Two frozen instances and a deadline already passed: a pass serves one of them."""
    fleet = [
        _inst("frozen", "/p/proj-a", {"tmux_pane": "%5"}),
        _inst("frozen", "/p/proj-b", {"tmux_pane": "%6"}),
    ]
    _setup(monkeypatch, tmp_path, fleet, fire="0")
    monkeypatch.setattr(daemon, "_LIVENESS_LOOP_DEADLINE_S", 0)
    monkeypatch.setattr(daemon, "_liveness_resume_at", None)  # restored, so no later test starts mid-fleet


def test_a_pass_past_its_deadline_leaves_the_rest_for_the_next_beat(tmp_path, monkeypatch) -> None:
    """TRDD-6CF3L7IJ: the first instance is always served, the next ones only inside the deadline."""
    _cut_fleet(monkeypatch, tmp_path)
    daemon.task_session_liveness()
    assert len(list((tmp_path / "recovery").glob("*.json"))) == 1
    assert "last on proj-a pid 1; 1 instance(s) wait for the next beat" in _log(tmp_path)


def test_a_cut_pass_still_runs_the_passes_after_the_loop(tmp_path, monkeypatch) -> None:
    """TRDD-6CF3L7IJ: a `resume` that never landed is retried even when every beat hits the deadline."""
    _cut_fleet(monkeypatch, tmp_path)
    ran: list[str] = []
    monkeypatch.setattr(daemon, "_resume_pending_pass", lambda *_a, **_k: ran.append("pending"))
    monkeypatch.setattr(daemon, "_resume_wake_pass", lambda *_a, **_k: ran.append("wake"))
    daemon.task_session_liveness()
    assert ran == ["pending", "wake"]


def test_the_next_beat_starts_with_what_a_cut_pass_left(tmp_path, monkeypatch) -> None:
    """TRDD-6CF3L7IJ: a slow leading instance must not keep the ones behind it unserved on every beat."""
    _cut_fleet(monkeypatch, tmp_path)
    daemon.task_session_liveness()
    daemon.task_session_liveness()
    assert len(list((tmp_path / "recovery").glob("*.json"))) == 2
