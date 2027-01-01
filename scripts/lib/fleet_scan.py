"""Daemon-side fleet scanner (TRDD-324223a6) — find EVERY running claude instance
and diagnose its janitor's health from OUTSIDE it.

The 2026-06-20→21 freeze was not one session — a live scan found 23 running
claude instances on this host, 15 with a broken janitor (frozen, or a dead
heartbeat stale for up to 23h). The mandate: the janitor must guard the whole
fleet — re-arm a dead cron, reload a version-mismatch, run the freeze ladder —
from outside, regardless of terminal env, leaving only deliberately-unarmed
instances alone.

This module is the daemon's eyes. The PARSERS are pure (tested against captured
tool output, no mocks); ``gather_fleet`` runs the subprocesses (ps / lsof / tmux
/ osascript) and composes them with the pure decision functions in
``session_liveness``. Crucially it resolves each instance's terminal by its live
TTY — NOT by a recorded id — so it can reach even an OLD/zombie instance whose
janitor predates ``terminal-identity.json``. The daemon (which has no session
env of its own) could never do this from inside a session.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import cron_period
import harness_backend
import session_liveness
import state
import terminal_trigger

# A session whose transcript has NOT advanced in this window is treated as stuck
# (dead heartbeat / frozen). A live heartbeat fires a turn every ~5 min and every
# turn is appended to the transcript, so 3× the cadence tolerates two missed fires
# (a slow tick / a brief throttle) before we ever flag it. This — NOT dispatch.log
# (silent on quiet fires) and NOT a new heartbeat stamp (legacy instances lack it)
# — is the reliable liveness signal that also works on old instances.
STALE_S = 15 * 60


# TRDD-RJJGXPIK fast lane: a transcript quiet for this long, whose turn is still in flight, makes
# `diagnose_root` READ the pane (not act) — a frozen retry countdown is then provable in ~2 beats
# instead of waiting out STALE_S. 60 s is below the liveness beat (120 s), so every quiet
# in-flight session is read on the first beat after it goes quiet; shorter would read sessions
# that are merely between two appends of a healthy turn.
FROZEN_PROBE_S = 60

# TRDD-RJJGXPIK frozen-proof confirmation pause: after the state update proves a frozen countdown on
# either lane, `diagnose_root` takes ONE more pane capture this many seconds later and acts only
# if the `Retrying in …` text is byte-identical to the first. A live countdown changes within 1-2 s,
# so a 3 s gap tells a frozen one from a live one; tests replace the `_sleep` seam so they never wait.
FROZEN_RECHECK_S = 3
# The pause itself, a module seam so a test can replace the wait without touching `time.sleep`.
_sleep = time.sleep

# A transcript advanced this recently means the session is BUSY working (continuous
# tool-call appends) — a display nuance over the merely-alive idle-but-cron-firing
# case. Both are "fresh" (< STALE_S) and never flagged; this just distinguishes
# "ending a turn now" from "idle but its heartbeat is keeping it alive".
ACTIVE_FRESH_S = 5 * 60

# Read each iTerm session's controlling TTY + stable session id. Read-only — it
# never brings a window to front and never relaunches iTerm (the caller only runs
# it when iTerm is already in the process table). The id is the UUID that the
# daemon's inject filter matches (`if (id of s) is "<uuid>"`).
#
# The delimiter is a literal "|", NOT the AppleScript `tab` constant: empirically
# (od -c) `osascript -e '… & tab & …'` emits the THREE LETTERS "tab", not a tab
# byte, so a "\t"-split silently matched nothing and every instance read
# UNREACHABLE. A literal "|" round-trips correctly (neither a TTY path nor a UUID
# contains it), resolving 20/21 live instances on the real host.
_ITERM_TTY_OSASCRIPT = (
    'tell application "iTerm2"\n'
    "  set out to \"\"\n"
    "  repeat with w in windows\n"
    "    repeat with t in tabs of w\n"
    "      repeat with s in sessions of t\n"
    '        set out to out & (tty of s) & "|" & (id of s) & linefeed\n'
    "      end repeat\n"
    "    end repeat\n"
    "  end repeat\n"
    "  return out\n"
    "end tell"
)


@dataclass(frozen=True)
class Instance:
    """One running claude instance + its diagnosed janitor health. ``terminal`` is the
    injection identity, resolved from the live TTY and then extended by the taggers:
    ``{tmux_pane?, iterm_session_id?, aimaestro_session?+aimaestro_cli?,
    linux_gui_channel?}``. ``fleet_inject.build_command_plan`` consumes it in that
    fallback order (tmux -> iterm -> aimaestro -> linux-gui). EMPTY means the daemon
    cannot reach this pane by keystroke at all — an armed instance with an empty
    identity is genuinely unreachable, not merely on an unusual terminal."""

    pid: int
    command: str
    tty: str
    project_root: str | None
    terminal: dict[str, str]
    diagnosis: str
    recovery: str | None
    dispatch_age_s: int | None
    active: bool
    transcript_age_s: int | None
    # Typed-but-never-executed commands queued at the newest transcript's tail —
    # the wedged-session evidence the daemon's recovery beat short-circuits on
    # (TRDD-8DR0X08A F2). Defaulted so pre-existing constructors stay valid.
    trailing_enqueues: int = 0
    # The newest transcript ends on an UNANSWERED tool_use ⇒ the session is parked on a
    # question meant for a HUMAN, not dead (TRDD-8IZ8COQ8). Defaulted so pre-existing
    # constructors stay valid.
    awaiting_user: bool = False
    # TRDD-O7UCNNN2: `active` counts a heartbeat cron fire as activity (by design — it is
    # substantive liveness evidence session_liveness needs). The external-clear lane needs a
    # DIFFERENT, stricter measure — was a HUMAN (or agent-typed) turn recent, ignoring
    # heartbeat-only turns — or an armed session's idle clock can never advance. Defaulted so
    # pre-existing constructors stay valid; `active` itself is unchanged.
    human_active: bool = True
    human_age_s: int | None = None


#: Every `claude` verb that starts a ONE-SHOT CLI invocation rather than an interactive REPL
#: session. Sourced from `claude --help` PLUS the hidden verbs that listing omits.
#:
#: `daemon` is the case that motivated this (TRDD-R3D5YRQJ) and the reason this comment is
#: long: `claude daemon run` runs in production, is long-lived BY DESIGN — so its inherited
#: transcript age grows forever and it looks more dead every day — and appears in NO help
#: listing. An allowlist derived from the help text is the obvious way to build this set and
#: the way that looks rigorous, and it misses that single case SILENTLY. Hidden verbs exist;
#: when the next one surfaces, add it here explicitly rather than re-deriving from `--help`.
#: `bg-spare` and `bg-pty-host` were found the same way and prove the point twice over: they
#: were running on this host while the card was being fixed, they are internal background
#: helpers, they are in no help listing either, and the card that documented `daemon` did not
#: know about them. Two more hidden verbs surfaced by ONE live scan is the reason the list is
#: maintained from observed processes rather than from documentation.
_CLAUDE_SUBCOMMANDS = frozenset({
    "agents", "auth", "auto-mode", "bg-pty-host", "bg-spare", "daemon", "doctor", "gateway",
    "import", "install", "mcp", "plugin", "plugins", "project", "setup-token", "ultrareview",
    "update", "upgrade",
})


def is_repl_invocation(cmd: str) -> bool:
    """True iff `cmd` starts an interactive claude SESSION rather than a one-shot subcommand.

    Only the token IMMEDIATELY after argv[0] is consulted, and that positional choice is what
    makes this safe: every real subcommand puts its verb first (`claude daemon run`,
    `claude plugin marketplace update`), while a session's argv starts with a FLAG. So a flag
    VALUE — `--agent foo`, `--model sonnet`, `--add-dir /tmp` — can never reach position 1 and
    be misread as a verb. Scanning for the first non-flag token instead would need the full
    which-flags-take-values table to avoid exactly that, and getting it wrong DROPS a real
    headless session.

    UNKNOWN first token ⇒ SESSION, deliberately (TRDD-R3D5YRQJ): including a non-session costs
    one no-op recovery, excluding a real session costs a lost one. The same asymmetry is why
    the fix is argv-shaped and not tty-shaped — filtering on an empty tty would also drop real
    headless/harness sessions, the opposite and worse mistake.

    A transcript-shaped filter is not available at all: the scan resolves a project from the
    process cwd and reads that PROJECT's newest transcript, so a non-session inherits whatever
    session last worked there — `claude daemon run` reported a 16.3-day age it never earned.
    """
    toks = cmd.split()
    if len(toks) < 2:
        return True  # bare `claude` — the plainest REPL there is
    return toks[1] not in _CLAUDE_SUBCOMMANDS


def parse_ps_claude(ps_text: str) -> list[tuple[int, str, str]]:
    """``(pid, normalized_tty, command)`` for every claude SESSION in
    ``ps -eo pid=,tty=,command=`` output. A claude process = argv[0] basename
    ``claude`` OR a ``/share/claude/versions/`` launcher path OR a
    ``claude.app/Contents/MacOS/claude`` Desktop bundle path in the cmdline
    (the three shapes the real install presents). Malformed rows are skipped.

    One-shot CLI invocations are EXCLUDED (`is_repl_invocation`, TRDD-R3D5YRQJ): both callers
    — the fleet guardian and the status table — are asking about sessions, and a live scan
    counted `claude daemon run` and `claude plugin marketplace update` among its `cron_dead`
    instances, which is the number a human reads to decide whether the guardian works."""
    out: list[tuple[int, str, str]] = []
    for ln in ps_text.splitlines():
        if not ln.strip():
            continue
        parts = ln.split(None, 2)  # pid, tty, command (command keeps its spaces)
        if len(parts) < 3:
            continue
        pid_s, tty_s, cmd = parts
        try:
            pid = int(pid_s)
        except ValueError:
            continue
        toks = cmd.split()
        first = toks[0] if toks else ""
        # A Claude Desktop app session's argv[0] is a bundle path that contains SPACES
        # (`~/Library/Application Support/Claude/claude-code/<ver>/<hash>/claude.app/
        # Contents/MacOS/claude`), so `cmd.split()` shatters it: `basename(first)` is
        # `Application`, not `claude`, and there is no `/share/claude/versions/` in it, so
        # neither install shape above matched and the Desktop session was silently dropped
        # (janitor#346). Matched case-insensitively on the whole cmdline because macOS
        # bundle-name casing varies.
        if (os.path.basename(first) == "claude"
                or "/share/claude/versions/" in cmd
                or "claude.app/contents/macos/claude" in cmd.lower()):
            if not is_repl_invocation(cmd):
                continue  # a one-shot CLI verb, not a session that can be dead or recovered
            out.append((pid, session_liveness.normalize_tty(tty_s), cmd))
    return out


def parse_iterm_sessions(text: str) -> dict[str, str]:
    """``{normalized_tty: iterm_session_id}`` from the osascript dump of
    ``tty|session_id`` lines (see _ITERM_TTY_OSASCRIPT for why the delimiter is a
    literal ``|``, not a tab). Rows without both fields are skipped."""
    out: dict[str, str] = {}
    for ln in text.splitlines():
        if "|" not in ln:
            continue
        tty_s, sid = ln.split("|", 1)
        tty = session_liveness.normalize_tty(tty_s.strip())
        sid = sid.strip()
        if tty and sid:
            out[tty] = sid
    return out


ITERM_TCC_FLAG = "iterm-automation-blocked.flag"


def iterm_automation_blocked(*, iterm_running: bool, sessions: dict[str, str]) -> bool:
    """True iff iTerm is UP but the osascript enumerated ZERO sessions. PURE.

    **This is ONE OBSERVATION, not a diagnosis, and the distinction is load-bearing
    (janitor#229).** A denied Automation (Apple Events) grant produces exactly this
    signature — that is the whole reason the launchd-spawned daemon resolved a channel 0
    times in 254 beats while a session-spawned daemon resolved 56 (TRDD-VQ4LX7ND): the
    grant is attributed to a binary identity, and a background daemon's request is denied
    silently. But a denial is not the ONLY thing that produces it: a crashed/hung
    osascript, a timeout, and an iTerm that is mid-launch all return empty too, and none
    of them writes a distinguishable error either.

    So callers must report what this MEASURED ("0 sessions enumerated"), never what it
    implies ("the grant is denied"). Measured live 2026-08-07: the alarm fired on a host
    where two independent reports said the grant was working, with ZERO denial signatures
    in the logs and an UNCHANGED interpreter path — evidence consistent with both stories,
    because absence of an error string is not evidence of a grant.

    This is a DETECTION, not a fix. The grant itself can only be given by the human, in
    System Settings. What it kills is the failure the TRDD actually indicts: a dead channel
    degrading into a MUTE skip loop for hours. Silence is not success.
    """
    return iterm_running and not sessions


def iterm_automation_payload(
    *,
    interpreter: str,
    second_view: str = "",
    probe_outcome: str = "",
    rearm_evidence_age_s: int | None = None,
) -> str:
    """The flag's exact content for a blocked observation. PURE — so the compare-and-write
    below can decide "has anything CHANGED?" without a timestamp making it always-yes.

    `second_view` carries the grant-free `claude agents --json` verdict (TRDD-DFKEXO79):
    `channel-blocked-not-empty` / `consistent-empty` / `probe-failed:<why>` / "" (not
    probed). It is part of the payload so a verdict CHANGE re-alarms once — the moment
    the second view first proves "blocked-not-empty" is exactly new information.

    `probe_outcome` (TRDD-EZ3PMQYX, janitor#233) is the call site's OWN classification
    of the osascript run that produced zero sessions: ``"error"`` (nonzero exit or the
    binary could not run), ``"timeout"`` (exceeded its deadline), or ``"empty"`` (the
    call succeeded and simply returned nothing to parse). Empty string means the caller
    did not classify it (e.g. a pre-upgrade write path) — never invented as a default,
    because a guessed outcome is worse than an admittedly-absent one.

    `rearm_evidence_age_s` (#237) is the age, in seconds, of the newest `FIRED rearm →
    iterm` daemon-log line AT THE MOMENT this flag was written — read here so the flag is
    self-contained for a consumer that never reads the daemon log itself. Absent (None)
    when no such line was found; the field is OMITTED, not written as 0 (a zero would
    read as "just happened" rather than "unknown").
    """
    data: dict[str, str | int] = {
        "observed": "iTerm running, 0 iTerm sessions enumerated by osascript",
        "interpreter": interpreter,
    }
    if second_view:
        data["second_view"] = second_view
    if probe_outcome:
        data["probe_outcome"] = probe_outcome
    if rearm_evidence_age_s is not None:
        data["rearm_evidence_age_s"] = rearm_evidence_age_s
    return json.dumps(data, sort_keys=True)


# The `FIRED rearm → iterm` parser and its log-name list now live in `session_liveness`,
# which OWNS that line (its recovery path writes it), and both this module and dispatch.py
# call the one copy. They were previously duplicated verbatim and "kept in sync by comment,
# not by import" — which meant a change to the line's wording or timestamp format would be
# applied to one copy, leaving the other to return None forever with nothing looking broken.
_ITERM_REARM_LOG_NAMES = session_liveness.ITERM_REARM_LOG_NAMES
_latest_iterm_rearm_epoch = session_liveness.latest_iterm_rearm_epoch


def _iterm_rearm_evidence_age_s(gs) -> int | None:  # noqa: ANN001 -- gs is the global_state module
    """Age, in seconds, of the newest `FIRED rearm → iterm` daemon-log line, or None when
    no such line was found in either the live or the just-rotated log. Never raises."""
    latest: int | None = None
    for log_name in _ITERM_REARM_LOG_NAMES:
        log_path = gs.global_state_dir() / log_name
        if log_path.is_file():
            try:
                found = _latest_iterm_rearm_epoch(log_path.read_text(encoding="utf-8"))
            except OSError:
                continue
            if found is not None and (latest is None or found > latest):
                latest = found
    if latest is None:
        return None
    return max(0, int(time.time()) - latest)


def record_iterm_automation_state(
    blocked: bool, *, second_view: str = "", probe_outcome: str = ""
) -> None:
    """Persist (or clear) the observation for the heartbeat to surface.

    The daemon is a detached process nobody reads the logs of; the heartbeat is the only
    surface that reaches a human. So the daemon stamps a flag and `dispatch` turns it into
    ONE actionable drift line. Clearing on success matters as much as setting: the moment
    sessions come back, the alarm must stop by itself — an alarm you have to remember to
    silence is one you learn to ignore.

    Two properties, both learned from janitor#229:

    * **Record the INTERPRETER whose Apple Event came back empty** — `sys.executable` of
      THIS process, which for the real scan is the DAEMON's. A human grants Automation to
      a *binary*, so an alarm naming no binary is unactionable, and one naming the
      SESSION's interpreter names the wrong binary entirely. `uv` moves that path on
      upgrade, silently orphaning a grant that was genuinely given — which is precisely
      why the path has to be re-read rather than assumed.
    * **Rewrite when the content CHANGES, and ONLY then.** The previous version wrote only
      `if not flag.exists()`, so a changed interpreter path could never reach the flag and
      the alarm went on naming a binary that no longer ran. Rewriting unconditionally is
      the opposite failure: `dispatch` keys its once-per-occurrence ack on the flag's
      MTIME, so a rewrite every beat would re-alarm every beat.

    `probe_outcome` (TRDD-EZ3PMQYX) is threaded straight into the payload — the caller
    (`gather_fleet`) is the one that actually ran osascript and knows whether it errored,
    timed out, or returned cleanly-but-empty; this function only persists that verdict.

    `rearm_evidence_age_s` is EXCLUDED from the change-detection comparison below on
    purpose: it is a live clock, seconds older on every single scan of an unbroken
    episode, so comparing it byte-for-byte would make the flag "change" every beat and
    re-alarm every beat via dispatch's content-hash ack — exactly the fatigue the
    unchanged-content skip exists to prevent. The written age is therefore a SNAPSHOT
    taken at the moment something else about the observation actually changed (or the
    episode began), not a continuously-updated live value; a consumer reads "how old was
    the evidence when this was last written", which is what the field promises.

    Best-effort: this must never break a fleet scan.
    """
    try:
        import global_state as gs  # local import — fleet_scan is imported by non-daemon paths

        flag = gs.global_state_dir() / ITERM_TCC_FLAG
        if not blocked:
            flag.unlink(missing_ok=True)
            return
        core_payload = iterm_automation_payload(
            interpreter=sys.executable, second_view=second_view, probe_outcome=probe_outcome
        )
        try:
            if _iterm_payload_core(flag.read_text(encoding="utf-8")) == core_payload:
                return  # unchanged — leave the flag (and its age snapshot) alone
        except OSError:
            pass  # absent or unreadable → (re)write it below
        payload = iterm_automation_payload(
            interpreter=sys.executable,
            second_view=second_view,
            probe_outcome=probe_outcome,
            rearm_evidence_age_s=_iterm_rearm_evidence_age_s(gs),
        )
        # Atomic (tmp+rename): dispatch reads this file concurrently from another
        # process, and a truncate-then-write lets it observe a half-written flag —
        # json.loads then fails and the alarm prints the wrong fallback diagnosis.
        state.atomic_write(flag, payload)
    except Exception:  # noqa: BLE001 -- advisory only; never break the scan
        try:
            # why: state.log_line raises OSError (init_state, open, write), RuntimeError (Path.expanduser in log_dir on JANITOR_LOG_DIR) or ValueError (UnicodeEncodeError on a non-UTF-8 session id); the guard keeps the scan from raising
            state.log_line("daemon", "iterm automation state write skipped")
        except (OSError, RuntimeError, ValueError):
            pass

# Keys the late patch writers (`record_iterm_host_exposure`, `record_iterm_rescue_warranted`)
# add to the flag after the base write. Register any new patch writer's key HERE.
# WHY (TRDD-0QCRG2YX): `record_iterm_automation_state` compares the fresh base payload with the
# stored flag; the stored one also holds these keys, so the compare never matched and every
# scan rewrote the flag, which dispatch's whole-file hash read as a new observation (a human-only
# alert on 45 of 47 heartbeats). The comparison must look only at what the base writer owns.
_ITERM_PATCH_KEYS = ("iterm_only_count", "fleet_total", "rescue_warranted")


def _iterm_payload_core(raw: str) -> str:
    """`raw` reduced to the keys the base writer owns (live-clock `rearm_evidence_age_s` and
    the patch writers' `_ITERM_PATCH_KEYS` stripped), re-serialized the same way
    `iterm_automation_payload` does — the comparable EQUALITY surface a change-detection
    check can use without a live clock or a late patch forcing a "changed" verdict every scan.
    Malformed/legacy (pre-JSON) content is returned unchanged, so it never spuriously
    compares equal to a well-formed payload and the upgrade path still rewrites once."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return raw
    if isinstance(data, dict):
        for key in ("rearm_evidence_age_s", *_ITERM_PATCH_KEYS):
            data.pop(key, None)
    return json.dumps(data, sort_keys=True)


def iterm_rescue_warranted(fleet: "list[Instance]") -> bool:
    """True iff THIS scan's own diagnoses give the iTerm-blocked observation an
    UNCONDITIONAL-NEGATIVE reading (TRDD-9PDH8G0W, janitor#92 peer self-correction
    2026-08-08): at least one instance was diagnosed `cron_dead` while its terminal
    resolution found NO other channel (no `tmux_pane`, `aimaestro_session`, or
    `linux_gui_channel`) — the "UNREACHABLE" case `fleet_scan._main` already prints.
    On a host where `iterm_by_tty` came back empty (the blocked condition itself), such
    an instance has NO usable channel the guardian can reach, so a rescue was WARRANTED and
    every enumerated channel was EXERCISED and returned nothing — unlike the v2.8.1
    rearm-evidence downgrade, this has no "quiet fleet, nothing needed rescuing" explanation
    available. NOTE: this is a REACHABILITY test only (janitor#346) — it does NOT establish
    that the instance is iTerm-hosted; an Apple Terminal.app or Desktop session matches this
    predicate identically, so no caller may upgrade "unreachable" into "was iTerm".

    Callers only need this when `blocked` is already True (a healthy scan never diagnoses
    the flag at all), but the function itself stays a pure predicate over `fleet` so it is
    testable without constructing a whole scan. PURE.
    """
    return any(
        inst.diagnosis == "cron_dead"
        and "tmux_pane" not in inst.terminal
        and "aimaestro_session" not in inst.terminal
        and "linux_gui_channel" not in inst.terminal
        for inst in fleet
    )


def iterm_only_exposure(fleet: "list[Instance]") -> tuple[int, int]:
    """(instances the guardian has NO usable channel for, total scanned). PURE.

    NAMED for the iTerm case it is consumed in, but the predicate is deliberately weaker than
    the name: it counts instances with no tmux, ai-maestro, or Linux-GUI channel. While the
    iTerm path is down `iterm_by_tty` is empty, so a genuinely iTerm-hosted instance and one
    whose terminal could not be resolved at all present the SAME empty channel set. The
    reachability claim ("the guardian cannot reach these") holds for both; the identity claim
    ("these are on iTerm") holds for only one. The alarm therefore reports reachability, and
    callers must not upgrade this number into a statement about which terminal they run under.

    Deliberately a DIFFERENT predicate from `iterm_rescue_warranted`, which is the same
    channel test AND `diagnosis == "cron_dead"`. That one answers "did a rescue fail just
    now"; this one answers "how many are one stall away from being unrescuable" — which is
    what the operational remedy (run them under tmux) actually acts on. A fleet can be
    perfectly healthy this beat and still be fully exposed, and the alarm should say so
    rather than wait for the first casualty to make it visible.

    The total is carried alongside because the count alone is unreadable: "3 exposed" reads
    as a crisis at a fleet of 3 and as a footnote at a fleet of 40.
    """
    exposed = sum(
        1
        for inst in fleet
        if "tmux_pane" not in inst.terminal
        and "aimaestro_session" not in inst.terminal
        and "linux_gui_channel" not in inst.terminal
    )
    return (exposed, len(fleet))


def record_iterm_host_exposure(exposure: tuple[int, int]) -> None:
    """Patch this beat's iTerm-blocked flag with `iterm_only_exposure`'s pair
    (TRDD-EZ3PMQYX). Same late-patch discipline and the same reasons as
    `record_iterm_rescue_warranted` — the fact is only known once `gather_fleet`'s
    per-instance loop has run, and the early write cannot be deferred without blinding
    `capture_pane_text`'s same-beat decline (TRDD-WKTD5JTC).

    Compare-and-write on BOTH fields together, so an unchanged fleet causes no rewrite and
    therefore no ack churn. Best-effort: a scan must never break because this patch failed.
    """
    try:
        import global_state as gs  # local import — mirrors record_iterm_rescue_warranted

        exposed, total = exposure
        flag = gs.global_state_dir() / ITERM_TCC_FLAG
        try:
            raw = flag.read_text(encoding="utf-8")
        except OSError:
            return  # nothing to patch — absent (condition cleared) or unreadable
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            return  # legacy/pre-JSON content — leave it; the next full rewrite fixes it
        if not isinstance(data, dict):
            return
        if data.get("iterm_only_count") == exposed and data.get("fleet_total") == total:
            return  # unchanged — no rewrite, no ack churn
        data["iterm_only_count"] = exposed
        data["fleet_total"] = total
        state.atomic_write(flag, json.dumps(data, sort_keys=True))
    except Exception:  # noqa: BLE001 -- advisory; must never break the scan
        try:
            # why: state.log_line raises OSError (init_state, open, write), RuntimeError (Path.expanduser in log_dir on JANITOR_LOG_DIR) or ValueError (UnicodeEncodeError on a non-UTF-8 session id); the guard keeps the scan from raising
            state.log_line("daemon", "iterm host exposure patch skipped")
        except (OSError, RuntimeError, ValueError):
            pass


def record_iterm_rescue_warranted(warranted: bool) -> None:
    """Patch the iTerm-automation-blocked flag `record_iterm_automation_state` already
    wrote THIS beat with whether the SAME scan's diagnoses warrant the unconditional-
    negative reading (TRDD-9PDH8G0W). This is a separate, later write rather than a
    field on the original call because the fact it carries — a `cron_dead` diagnosis
    correlated with the iTerm-blocked observation — is only known once `gather_fleet`'s
    per-instance loop has run, which happens AFTER `record_iterm_automation_state`'s own
    early write. That early write cannot be deferred to loop's end either:
    `capture_pane_text` declines the iTerm channel by checking the flag's mere
    EXISTENCE mid-loop (TRDD-WKTD5JTC), so delaying the whole write would blind that
    same-beat decline on the very first blocked beat. Hence: write early (unblocks the
    decline), patch late (adds the fact once it exists).

    Compare-and-write, same discipline as the rest of this flag: a no-op when the value
    is unchanged, so this never causes ack churn on its own (no rewrite → no new content
    hash → dispatch's once-per-observation ack does not re-fire). Read-modify-write on
    the CURRENT flag content — never creates the flag (nothing to patch once the
    condition already cleared this beat) and never touches the clear/unlink path.

    Best-effort: a scan must never break because this patch failed.
    """
    try:
        import global_state as gs  # local import — mirrors record_iterm_automation_state

        flag = gs.global_state_dir() / ITERM_TCC_FLAG
        try:
            raw = flag.read_text(encoding="utf-8")
        except OSError:
            return  # nothing to patch — absent (condition cleared) or unreadable
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, ValueError):
            return  # legacy/pre-JSON content — leave it; the next full rewrite fixes it
        if not isinstance(data, dict):
            return
        if data.get("rescue_warranted") == warranted:
            return  # unchanged — no rewrite, no ack churn
        data["rescue_warranted"] = warranted
        state.atomic_write(flag, json.dumps(data, sort_keys=True))
    except Exception:  # noqa: BLE001 -- advisory; must never break the scan
        try:
            # why: state.log_line raises OSError (init_state, open, write), RuntimeError (Path.expanduser in log_dir on JANITOR_LOG_DIR) or ValueError (UnicodeEncodeError on a non-UTF-8 session id); the guard keeps the scan from raising
            state.log_line("daemon", "iterm rescue patch skipped")
        except (OSError, RuntimeError, ValueError):
            pass


def iterm_automation_interpreter(raw: str) -> str:
    """The interpreter path recorded in a flag's contents, or "" when it names none. PURE.

    Fail-open by construction: the flag was plain prose before this was JSON, so a
    pre-upgrade flag left on disk parses to "" and the alarm simply omits the path rather
    than crashing or printing garbage.
    """
    return _iterm_flag_field(raw, "interpreter")


def iterm_automation_second_view(raw: str) -> str:
    """The second-view verdict recorded in a flag's contents, or "" when absent. PURE.
    Same fail-open contract as `iterm_automation_interpreter`."""
    return _iterm_flag_field(raw, "second_view")


def iterm_automation_probe_outcome(raw: str) -> str:
    """The osascript probe's own outcome (`"error"` / `"timeout"` / `"empty"`) recorded
    in a flag's contents, or "" when the write path did not classify it. PURE. Same
    fail-open contract as `iterm_automation_interpreter` (TRDD-EZ3PMQYX)."""
    return _iterm_flag_field(raw, "probe_outcome")


def iterm_automation_rearm_evidence_age_s(raw: str) -> int | None:
    """Seconds since the newest `FIRED rearm → iterm` daemon-log line AS OF the moment
    this flag was last written, or None when the flag names none (no evidence was found,
    or a pre-upgrade/malformed flag). PURE. #237."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    value = data.get("rearm_evidence_age_s")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def iterm_automation_host_exposure(raw: str) -> tuple[int, int] | None:
    """How many scanned instances had NO channel but iTerm, out of how many total
    (TRDD-EZ3PMQYX, janitor#235/#240) — or ``None`` when the flag does not carry it.

    ``None`` is distinct from ``(0, n)``: the field is patched in after the initial write,
    so a pre-upgrade flag must never be misread as "nobody is exposed". PURE, fail-open.

    Rejects a nonsensical pair rather than surfacing it: a count above the total, or either
    value negative, means the writer and the reader disagree about what was measured, and an
    alarm that says "7 of 3 sessions" destroys its own credibility on the one line a human
    reads. Better to omit the clause than to print a number that cannot be true.
    """
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    exposed, total = data.get("iterm_only_count"), data.get("fleet_total")
    if not isinstance(exposed, int) or not isinstance(total, int):
        return None
    if isinstance(exposed, bool) or isinstance(total, bool):
        return None  # a bool IS an int in Python; it is not a count
    if exposed < 0 or total < 0 or exposed > total:
        return None
    return (exposed, total)


def iterm_automation_rescue_warranted(raw: str) -> bool | None:
    """Whether the SAME scan that wrote this flag also diagnosed `cron_dead` on an
    instance whose only possible channel was iTerm (TRDD-9PDH8G0W, janitor#92 peer
    self-correction). ``None`` means "not yet known / not recorded" — distinct from
    ``False`` ("known: no such instance this scan") — because the field is patched in
    AFTER the initial write (see `record_iterm_rescue_warranted`) and a pre-patch or
    pre-upgrade flag must never be misread as a negative verdict. PURE, fail-open like
    every other flag-field reader here."""
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    value = data.get("rescue_warranted")
    return value if isinstance(value, bool) else None


def _iterm_flag_field(raw: str, key: str) -> str:
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return ""
    if not isinstance(data, dict):
        return ""
    value = data.get(key, "")
    return value if isinstance(value, str) else ""


def parse_tmux_panes(text: str) -> dict[str, str]:
    """``{normalized_tty: pane_id}`` from
    ``tmux list-panes -a -F '#{pane_tty} #{pane_id}'``."""
    out: dict[str, str] = {}
    for ln in text.splitlines():
        toks = ln.split()
        if len(toks) < 2:
            continue
        tty = session_liveness.normalize_tty(toks[0])
        if tty and toks[1]:
            out[tty] = toks[1]
    return out


# What the last gather_fleet of this process could not place: claude processes seen, those whose folder lsof did not give,
# and the folders the OS refused to show. Each was dropped in silence, so a daemon that may not read a project looked
# exactly like a host with nothing to do (TRDD-UUAS4BOM).
# `ps_failed` is True when the process list itself could not be read: the counts above then mean nothing.
last_scan_gaps: dict[str, int | list[str]] = {"processes": 0, "no_folder": 0, "refused": [], "ps_failed": False}


def find_janitor_root(cwd: str | None, refused: list[str] | None = None) -> str | None:
    """Walk up from ``cwd`` to the nearest dir containing ``.janitor/`` (the
    project where the janitor is/was active). ``None`` if ``cwd`` is unset or no
    ancestor qualifies — a claude running where the janitor never ran is not our
    concern (its SessionStart hook will set it up). A folder the OS refuses to show is added to ``refused``."""
    if not cwd:
        return None
    d = os.path.realpath(cwd)
    for _ in range(8):  # bounded walk — never loop on a pathological tree
        try:
            if stat.S_ISDIR(os.stat(os.path.join(d, ".janitor")).st_mode):
                return d
        except PermissionError:  # os.path.isdir answers False here, the same as for a missing folder
            if refused is not None:
                refused.append(d)
        except (OSError, ValueError):
            pass
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return None


def _age(path: str, now: int) -> int | None:
    """Seconds since ``path`` was last modified, or ``None`` if it does not exist."""
    try:
        return now - int(os.path.getmtime(path))
    except OSError:
        return None


def stale_threshold_for(armed_cron: str, base_stale_s: int = STALE_S) -> int:
    """The staleness window for a session armed at ``armed_cron`` — 3× its heartbeat
    interval (the same two-missed-fires tolerance ``STALE_S`` encodes for */5), never
    below ``base_stale_s``. Pure; an empty/unparseable cron keeps the base window
    (fail to the stricter default, never to a looser one). TRDD-8DR0X08A F4.

    Delegates the parse to ``cron_period.period_minutes`` so a staggered arm_prepare cron
    (``{offset}-59/N * * * *``) recovers the same window as its plain ``*/N`` equivalent
    instead of silently falling back to ``base_stale_s``."""
    minutes = cron_period.period_minutes(armed_cron) or 0
    return max(base_stale_s, 3 * minutes * 60)


def _tail_lines(path: str, max_bytes: int = 64 * 1024) -> list[str]:
    """The last ``max_bytes`` of ``path`` as text lines. When the file is larger than the
    window, one extra byte is read BEFORE the window as a record-boundary probe: it is
    discarded after the test and is never part of the returned lines. If that byte is a
    newline the window starts on a record boundary and every line is kept; otherwise the
    first line was cut mid-record and is dropped. Empty list on any I/O failure — the
    caller falls back to mtime semantics, never crashes the scan.

    Returns RAW TEXT LINES, not parsed records (TRDD-A8DRRW0I wave 4e): the consumers give
    a MALFORMED line load-bearing meaning that ``jsonl_walk.read_jsonl_tail`` (which drops
    it silently) cannot express — ``substantive_age_from_tail`` reads malformed content as
    substantive-of-unknown-time, which stops the trailing-enqueue count, and
    ``awaiting_user_decision`` reads an unparseable tail as "cannot prove a pending
    question" (False). Parsed tails would silently change both returned values, and one
    window feeds several consumers from a single read, so the boundary handling stays here
    instead of delegating to the shared walk."""
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            truncated = size > max_bytes
            if truncated:
                fh.seek(size - max_bytes - 1)
                data = fh.read(max_bytes + 1)
                # TRDD-A8DRRW0I: a window starting exactly on a line boundary used to lose
                # its first whole record, because any oversized file had its first line dropped.
                cut_mid_record = data[:1] != b"\n"
                data = data[1:]
            else:
                data = fh.read(max_bytes + 1)
                cut_mid_record = False
    except OSError:
        return []
    lines = data.decode("utf-8", errors="replace").splitlines()
    # TRDD-A8DRRW0I review F2: the len>1 guard below stays — a window that legitimately holds exactly one whole boundary record must NOT be dropped; the leak it permits (a fragment as the ONLY line, one ~64 KiB record straddling the window) is unchanged from the old code and downstream json.loads failures already treat it as noise.
    if cut_mid_record and len(lines) > 1:
        lines = lines[1:]  # the first line is a fragment of a record that began before the window
    return [ln for ln in lines if ln.strip()]


def substantive_age_from_tail(
    tail: list[str], *, now: int, fallback_age: int | None
) -> tuple[int | None, int]:
    """``(substantive_age_s, trailing_enqueues)`` for a transcript tail.

    TRDD-8DR0X08A: the fleet guardian's own typed recovery command makes Claude Code
    append a ``{"type":"queue-operation","operation":"enqueue",...}`` line to the
    target's transcript — which refreshed the mtime this scanner used as the liveness
    signal, so every injection diagnosed the target "healthy" on the next beat, reset
    its attempt budget, and re-injected forever. The liveness signal must therefore be
    the age of the newest SUBSTANTIVE line (anything that is not queue bookkeeping),
    never the file mtime alone.

    Pure. Walks the tail backwards: consecutive trailing ``queue-operation`` lines are
    counted (``operation == "enqueue"`` only — the queued-but-never-executed evidence);
    the first non-queue line with a parseable ``timestamp`` yields the age. A tail that
    is ALL queue bookkeeping uses its OLDEST parseable timestamp (a lower bound on the
    true substantive age — conservative: keeps a wedged session diagnosed stale). No
    parseable timestamp at all → ``fallback_age`` (the mtime — degrade to the old
    behavior rather than break the scan on an unknown transcript format)."""
    import token_history

    trailing_enqueues = 0
    oldest_seen: int | None = None
    in_trailing_run = True
    for raw in reversed(tail):
        try:
            rec = json.loads(raw)
        except ValueError:
            rec = None  # malformed → treat as substantive content of unknown time
        ts = token_history.parse_ts(rec.get("timestamp", "")) if isinstance(rec, dict) else None
        if ts is not None:
            oldest_seen = ts if oldest_seen is None else min(oldest_seen, ts)
        if isinstance(rec, dict) and rec.get("type") == "queue-operation":
            if in_trailing_run and rec.get("operation") == "enqueue":
                trailing_enqueues += 1
            continue
        in_trailing_run = False
        if ts is not None:
            return max(0, now - ts), trailing_enqueues
        # substantive but timestamp-less (e.g. malformed) — keep walking for a
        # parseable neighbor; adjacent lines are seconds apart, close enough.
    if oldest_seen is not None:
        return max(0, now - oldest_seen), trailing_enqueues
    return fallback_age, trailing_enqueues


def _is_prompt_record(rec: dict) -> bool:
    """A ``type: user`` record that is NOT a tool result — i.e. an actual prompt (human-typed
    or heartbeat-fired), never the tool-result echo that also arrives as ``type: user``."""
    if rec.get("type") != "user":
        return False
    msg = rec.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(content, list) and content:
        first = content[0]
        if isinstance(first, dict) and first.get("type") == "tool_result":
            return False
    return True


_INTERRUPT_MARKER = "[Request interrupted by user]"


def _is_interrupt_record(rec: dict) -> bool:
    """True iff `rec` is Claude Code's OWN auto-generated record for an ESC interrupt, not a
    real human-typed prompt (TRDD-L32WC0H7 / F6 derived). It is written as an ordinary
    `type: user` record, so `_is_prompt_record` cannot tell it apart from a genuine prompt —
    but `human_activity_age_from_tail` must, because the daemon's own `esc_nudge` produces
    exactly this record. Without this exclusion, EVERY nudge the daemon fires reads back as
    "the user just typed", cancelling the very `/clear` chain the nudge had nothing to do
    with (six of this incident's cancels landed 2-7s after such a record)."""
    if rec.get("type") != "user":
        return False
    text = _user_row_text(rec)
    return isinstance(text, str) and text.strip() == _INTERRUPT_MARKER


def _user_row_text(rec: dict) -> str | None:
    """The text of a transcript row's message: the content itself when it is a string, else the
    joined `text` blocks of a block list; None when it has no text (e.g. a tool_result row)."""
    msg = rec.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    text: str | None = content if isinstance(content, str) else None
    if text is None and isinstance(content, list):
        parts = [b.get("text") for b in content if isinstance(b, dict) and isinstance(b.get("text"), str)]
        text = "\n".join(p for p in parts if p) or None
    return text


def human_activity_scan(
    tail: list[str], *, now: int, fallback_age: int | None
) -> tuple[int | None, bool, bool]:
    """``(age, exact, saw_prompt)`` for the newest HUMAN (or agent-typed) turn in `tail`.

    Walks the tail backwards, grouping records into turns delimited by PROMPT records
    (``_is_prompt_record``); a turn whose prompt is heartbeat-scheduled is skipped WHOLE (its
    records don't count, tracked but discarded); the first turn whose prompt is NOT scheduled
    returns the age of that turn's newest record with ``exact=True``. Tail exhausted while every
    turn seen was scheduled → the age of the OLDEST scheduled prompt with ``exact=False`` (a
    LOWER BOUND: "at least this idle", because the human turn, if any, is older than the read
    window). No prompt at all → ``(None, False, False)``; the caller decides what that means
    (TRDD-QONEBKGK)."""
    import token_history

    group_newest_ts: int | None = None
    oldest_scheduled_ts: int | None = None
    saw_prompt = False
    for raw in reversed(tail):
        try:
            rec = json.loads(raw)
        except ValueError:
            rec = None
        if not isinstance(rec, dict):
            continue  # unparseable line: neither a prompt nor a usable timestamp
        if rec.get("type") == "queue-operation":
            continue  # bookkeeping only, same exclusion as substantive_age_from_tail
        if _is_interrupt_record(rec):
            continue  # our OWN esc_nudge's record — never a human turn (F6 derived)
        ts = token_history.parse_ts(rec.get("timestamp", ""))
        if group_newest_ts is None and ts is not None:
            group_newest_ts = ts
        if _is_prompt_record(rec):
            saw_prompt = True
            if "scheduledFireId" in rec:
                if ts is not None:
                    oldest_scheduled_ts = ts  # walking backward ⇒ last write wins = oldest
                group_newest_ts = None  # this turn is discarded; start a fresh group
                continue
            if group_newest_ts is not None:
                return max(0, now - group_newest_ts), True, True
            if ts is not None:
                return max(0, now - ts), True, True
            return fallback_age, False, True
    if not saw_prompt:
        return None, False, False
    if oldest_scheduled_ts is not None:
        return max(0, now - oldest_scheduled_ts), False, True
    return fallback_age, False, True


def human_activity_age_from_tail(
    tail: list[str], *, now: int, fallback_age: int | None
) -> int | None:
    """Seconds since the newest HUMAN (or agent-typed) transcript turn — a stricter cousin of
    ``substantive_age_from_tail`` that ALSO discounts a whole heartbeat cron turn, not just its
    queue-bookkeeping line (TRDD-O7UCNNN2).

    A heartbeat fire is a ``type: user`` record carrying ``scheduledFireId`` at its top level;
    Claude Code answers it with a real substantive turn (assistant content, tool calls), so
    ``substantive_age_from_tail`` — correctly, for ITS purpose — sees an armed session as
    perpetually active. The external-clear lane needs the opposite bias: an armed session must
    still be able to reach "idle" between beats.

    Pure. The walk lives in ``human_activity_scan``. Tail exhausted while every turn seen was
    scheduled → the age of the OLDEST scheduled prompt (conservative: "at least this idle").
    No prompt at all → degrade to ``substantive_age_from_tail``'s age (unknown shape ⇒ count as
    activity, same fail-safe bias as that function). This no-prompt fallback deliberately
    differs from ``transcript_human_idle`` (which reports a lower bound): the two lanes want
    opposite biases, so do NOT unify them (TRDD-QONEBKGK)."""
    age, _exact, saw_prompt = human_activity_scan(tail, now=now, fallback_age=fallback_age)
    if not saw_prompt:
        sub_age, _ = substantive_age_from_tail(tail, now=now, fallback_age=fallback_age)
        return sub_age
    return age


# Tools whose ONLY possible answer comes from a person, so an unanswered call to one is
# proof the session is blocked on a human — never on a machine that will finish on its own.
# Deliberately a NAME allow-list, not "any unanswered tool_use": an unanswered call also
# describes a tool that is merely still RUNNING (Bash timeouts here are 20 minutes, which
# outlives the staleness threshold), and mislabelling a working session as "waiting on YOUR
# answer" is a worse failure than the missed recovery it causes. A permission prompt on an
# ARBITRARY tool is the same hazard and is NOT covered — it is indistinguishable from a
# slow tool with the signals available here (see the card's follow-up).
_HUMAN_FACING_TOOLS = frozenset({"ExitPlanMode", "AskUserQuestion"})


def awaiting_user_decision(tail: list[str]) -> bool:
    """True iff the transcript tail ends on an UNANSWERED call to a HUMAN-FACING tool
    (``ExitPlanMode`` / ``AskUserQuestion``) — the session is parked on a question meant
    for a person, not dead.

    TRDD-8IZ8COQ8. A blocked session is indistinguishable from a dead one by the signals
    the guardian had: its transcript stops appending and its cron cannot fire, because
    both need the turn to end. Measured on 2026-07-17 in this very repo — the last line
    before a 33-minute silence was an ``ExitPlanMode`` tool_use, the guardian read
    ``cron_dead``, and typed ``/janitor-arm`` into the approval dialog. That is worse than
    the "janitor keeps printing commands" spam the user reported: it is an unattended
    machine answering a question that was addressed to a person.

    ``trailing_enqueues`` cannot cover this. It only becomes non-zero AFTER something has
    been typed, so it catches the second injection and every one after — never the first,
    which is the one that reaches the dialog. This predicate reads the state that is true
    BEFORE anyone types.

    Pure. Walks the tail backwards collecting answered ``tool_use_id``s, skipping queue
    bookkeeping (the guardian's own typed command appends an enqueue line, which must not
    hide the pending question beneath it), and stops at the newest substantive record: it
    is a pending question iff that record carries a ``tool_use`` no ``tool_result``
    answers. Anything else — ordinary content, an answered call, an unparseable tail — is
    False, so a genuinely dead session stays recoverable. Combine with staleness: mid-turn
    a tool_use is briefly unanswered by design, and only a STALE one means blocked."""
    answered: set[str] = set()
    for raw in reversed(tail):
        try:
            rec = json.loads(raw)
        except ValueError:
            return False  # unparseable tail — cannot prove a pending question; stay recoverable
        if not isinstance(rec, dict):
            return False
        if rec.get("type") == "queue-operation":
            continue
        msg = rec.get("message")
        if not isinstance(msg, dict):
            # Message-LESS bookkeeping (summary / system / progress / snapshot lines):
            # it can neither ask a question nor answer one, so it must not TERMINATE
            # the walk — bailing here was the 2026-08-02 review finding: ONE trailing
            # harness record hid a pending ExitPlanMode beneath it and the guardian
            # typed into the human's approval dialog (the exact TRDD-8IZ8COQ8 incident
            # this predicate exists to prevent). Only a real MESSAGE resolves anything.
            continue
        content = msg.get("content")
        if not isinstance(content, list):
            return False  # a real message with prose content — someone spoke ⇒ not pending
        blocks = [b for b in content if isinstance(b, dict)]
        for b in blocks:
            if b.get("type") == "tool_result" and isinstance(b.get("tool_use_id"), str):
                answered.add(b["tool_use_id"])
        calls = [
            b for b in blocks if b.get("type") == "tool_use" and isinstance(b.get("id"), str)
        ]
        if calls:
            return any(
                b["id"] not in answered and b.get("name") in _HUMAN_FACING_TOOLS
                for b in calls
            )
        if any(b.get("type") == "tool_result" for b in blocks):
            continue  # a results-only record: keep walking back to the call it answers
        return False
    return False


def transcript_activity(root: str, now: int) -> tuple[int | None, int, bool]:
    """``(substantive_age_s, trailing_enqueues, awaiting_user)`` for this project's
    transcripts — ``(None, 0, False)`` when none exist. The age is seconds since the
    newest SUBSTANTIVE transcript line (see ``substantive_age_from_tail``);
    ``trailing_enqueues`` is how many typed-but-never-executed commands sit queued at the
    newest transcript's tail — the daemon's wedged-session evidence (TRDD-8DR0X08A F2);
    ``awaiting_user`` is whether that same tail ends on an unanswered ``tool_use``, i.e.
    the session is blocked on a HUMAN decision (TRDD-8IZ8COQ8). All three come from ONE
    read of the same tail. The transcript lives
    outside ``.janitor`` (``~/.claude/projects/<dashed-cwd>/*.jsonl``), so this maps
    the project root to its harness slug the same way the memory scopes do."""
    tdir = _transcript_dir(root)
    ages: list[tuple[int, str]] = []
    try:
        for name in os.listdir(tdir):
            if name.endswith(".jsonl"):
                age = _age(os.path.join(tdir, name), now)
                if age is not None:
                    ages.append((age, os.path.join(tdir, name)))
    except OSError:
        return None, 0, False
    if not ages:
        return None, 0, False
    ages.sort()
    newest_mtime_age, newest_path = ages[0]
    tail = _tail_lines(newest_path)
    sub_age, trailing = substantive_age_from_tail(
        tail, now=now, fallback_age=newest_mtime_age
    )
    awaiting = awaiting_user_decision(tail)
    # Another session's transcript may be substantively younger than the newest file's
    # substantive age (its mtime is an upper bound on its own substantive age) — take
    # the minimum so a genuinely-working sibling session keeps the project "alive".
    candidates = [a for a, _ in ages[1:]]
    if sub_age is not None:
        candidates.append(sub_age)
    return (min(candidates) if candidates else None), trailing, awaiting


def human_activity_age(root: str, now: int) -> int | None:
    """Seconds since this project's newest HUMAN (or agent-typed) transcript turn, ``None``
    when no transcript exists (TRDD-O7UCNNN2). Mirrors ``transcript_activity``'s file
    selection exactly (same slug, same newest-file tail read, same min-over-siblings), but
    scores the newest file with ``human_activity_age_from_tail`` instead of the substantive
    walk — so a heartbeat-armed session can still be diagnosed idle, without touching
    ``transcript_activity`` itself (that stays the liveness signal ``session_liveness`` needs
    unchanged)."""
    tdir = _transcript_dir(root)
    ages: list[tuple[int, str]] = []
    try:
        for name in os.listdir(tdir):
            if name.endswith(".jsonl"):
                age = _age(os.path.join(tdir, name), now)
                if age is not None:
                    ages.append((age, os.path.join(tdir, name)))
    except OSError:
        return None
    if not ages:
        return None
    ages.sort()
    newest_mtime_age, newest_path = ages[0]
    tail = _tail_lines(newest_path)
    human_age = human_activity_age_from_tail(tail, now=now, fallback_age=newest_mtime_age)
    candidates = [a for a, _ in ages[1:]]
    if human_age is not None:
        candidates.append(human_age)
    return min(candidates) if candidates else None


def _transcript_dir(root: str) -> str:
    """The harness transcript directory (`~/.claude/projects/<slug>`) for project `root` —
    the ONE place the slug is derived, shared by every transcript reader in this module. SSOT
    slug (memory_scopes.project_slug): the harness dashes EVERY non-alphanumeric char, not just
    "/" — a separators-only replace returned None for any dotted or underscored project path,
    so the fleet guardian never saw those sessions' activity."""
    import memory_scopes

    slug = memory_scopes.project_slug(os.path.realpath(root))
    return os.path.join(os.path.expanduser("~"), ".claude", "projects", slug)


def _row_epoch(row: dict) -> float | None:
    """The transcript row's `timestamp` (ISO 8601, `Z`) as epoch seconds, None if absent."""
    ts = row.get("timestamp")
    if not isinstance(ts, str):
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def transcript_activity_since(root: str, since: float) -> bool:
    """True iff any of this project's transcripts holds a `user` or `assistant` row stamped
    AFTER `since` (epoch seconds), excluding Claude Code's own interrupt marker (TRDD-RJJGXPIK
    round 3). Used to tell, before the daemon types `resume`, whether a human (or the cron
    resume) already got the session going again after our ESC: such a session is no longer
    idle and a typed `resume` would land on a live conversation. Reads each file's tail with
    the same `_tail_lines` window as the other readers; a file whose mtime is not past `since`
    cannot hold a newer row and is skipped without being read. `api-request`, attachment and
    bookkeeping rows are not activity. No transcript directory or no rows ⇒ False (nothing
    proves activity; the composer read-back remains the guard)."""
    tdir = _transcript_dir(root)
    try:
        names = [n for n in os.listdir(tdir) if n.endswith(".jsonl")]
    except OSError:
        return False
    for name in names:
        path = os.path.join(tdir, name)
        try:
            if os.path.getmtime(path) <= since:
                continue
        except OSError:
            continue
        for line in _tail_lines(path):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict) or row.get("type") not in ("user", "assistant"):
                continue
            epoch = _row_epoch(row)
            if epoch is not None and epoch > since and not _is_interrupt_record(row):
                return True
    return False


# `user` rows that are NOT a request to the model, so a transcript ending on one is idle at its
# prompt (TRDD-RJJGXPIK). Taken from the last `user` row of real Claude Code 2.1.322/2.1.323
# transcripts idle for over an hour: `[Request interrupted by user]` and `[Request interrupted
# by user for tool use]` (an ESC), and the three rows a LOCAL slash command writes
# (`<local-command-caveat>`, `<command-name>`, `<local-command-stdout>`; `<local-command-stderr>`
# by symmetry) — `/model`, `/exit` and `/clear` leave the session at its prompt with a `user` row
# last and no model call. A prompt-type slash command (a skill) writes its expanded prompt right
# after `<command-name>`, so a trailing bare `<command-name>` costs at most the first instant of
# such a turn. A heartbeat prompt (`[janitor-heartbeat]`, isMeta) is NOT listed: it starts a real
# model turn. Also checked against the real transcripts: the `!` shell rows (`<bash-input>`,
# `<bash-stdout>` — 26 and 23 sessions; `<bash-stderr>` by symmetry, none seen as a row start) end
# a shell escape with no model call, and `/compact` leaves a summary row (`isCompactSummary`,
# `isVisibleInTranscriptOnly`, text "This session is being continued…", 3434 rows, always
# followed by the `<local-command-*>` rows) — an AUTO-compact mid-task also ends on that summary
# before the model call resumes, which this fail-closed list gives up (the stale lane covers it).
_NOT_A_MODEL_REQUEST_PREFIXES = (
    "[Request interrupted by user",
    "<local-command-caveat>",
    "<command-name>",
    "<local-command-stdout>",
    "<local-command-stderr>",
    "<bash-input>",
    "<bash-stdout>",
    "<bash-stderr>",
    "This session is being continued",
)


def transcript_turn_in_flight(root: str) -> bool:
    """True iff the newest transcript of `root` ends with a turn still IN FLIGHT: its newest
    `user`/`assistant` row is a `user` row that asked the model for something — a prompt, or a
    tool_result handing control back to the model (TRDD-RJJGXPIK fast lane). A user row that is
    Claude Code's own interrupt marker, or a LOCAL slash command's record, asked nothing: see
    `_NOT_A_MODEL_REQUEST_PREFIXES`.

    Why this and not just "the transcript is quiet": a quiet transcript is the NORMAL state of
    an idle session, and the screen of a session that recovered from an API-error retry can
    still show its old `Retrying in … attempt N` banner — reading such a pane would feed a
    stale banner into the wedge proof. A session idle at its prompt ends on an `assistant` row
    (`end_turn`) followed only by bookkeeping (`system`/`turn_duration`, `attachment`,
    `api-request`, `queue-operation` …) — or, after an ESC or a local slash command (`/model`,
    `/exit`, `/clear`), on one of those non-request `user` rows — so it is never "in flight". A
    turn waiting on a retried API call has just written its `user` row and nothing after it,
    because Claude Code retries WITHOUT appending to the transcript. An `assistant` `tool_use`
    row is NOT in flight here: the tool is running, not a model request being retried.

    Shapes verified against real Claude Code 2.1.322/2.1.323 transcripts, including the last
    `user` row of ~4800 sessions idle for over an hour: `user` rows carry a `str`, `text` or
    `tool_result` content; `assistant` rows end with `end_turn` or `tool_use`; every other row
    Fail closed: no transcript, no user/assistant row in the 64 KiB tail window — so a last row
    bigger than 64 KiB (a huge tool_result) whose head is cut off the window also reads False —
    or an I/O error ⇒ False (the pane is not read; the stale lane still covers the session at
    STALE_S).

    Per-root rule: this reads the project's NEWEST transcript, but a pane belongs to one
    INSTANCE, so `gather_fleet` hands the fast lane only to a root with exactly ONE live claude
    instance; a shared root is diagnosed by the stale lane alone."""
    tdir = _transcript_dir(root)
    newest: tuple[float, str] | None = None
    try:
        for name in os.listdir(tdir):
            if name.endswith(".jsonl"):
                path = os.path.join(tdir, name)
                mtime = os.path.getmtime(path)
                if newest is None or mtime > newest[0]:
                    newest = (mtime, path)
    except OSError:
        return False
    if newest is None:
        return False
    for raw in reversed(_tail_lines(newest[1])):
        try:
            row = json.loads(raw)
        except ValueError:
            continue  # a torn line proves nothing; the newest whole message row decides
        if not isinstance(row, dict) or row.get("type") not in ("user", "assistant"):
            continue
        if row["type"] == "assistant":
            return False
        text = (_user_row_text(row) or "").lstrip()
        return not text.startswith(_NOT_A_MODEL_REQUEST_PREFIXES)
    return False


def transcript_human_idle(path: str, now: int) -> tuple[int, bool] | None:
    """``(age_seconds, exact)`` since the newest HUMAN (or agent-typed) turn of ONE named
    transcript; ``None`` when the file is absent or has no timestamped line. ``exact`` is False
    when the read window holds only heartbeat-scheduled prompts or no prompt at all: the age is
    then a LOWER BOUND (the last human turn, if any, is older than the window). TRDD-QONEBKGK:
    the handoff composer is handed the PREVIOUS session's transcript path, which is no longer
    the project's newest file after a clear, so the project-wide ``human_activity_age`` would
    measure the wrong session.

    WHY a bound instead of unknown: a window with no human turn proves "at least this idle"
    (a lower bound from its oldest line), which is information; "unknown" threw it away, and
    falling back to the last assistant/tool line instead understated real idle."""
    import token_history

    mtime_age = _age(path, now)
    if mtime_age is None:
        return None
    tail = _tail_lines(path)
    age, exact, saw_prompt = human_activity_scan(tail, now=now, fallback_age=mtime_age)
    if saw_prompt:
        return None if age is None else (age, exact)
    for raw in tail:
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        ts = token_history.parse_ts(rec.get("timestamp", "")) if isinstance(rec, dict) else None
        if ts is not None:
            return max(0, now - ts), False
    return None


def transcript_age(root: str, now: int) -> int | None:
    """Seconds since this project's newest SUBSTANTIVE transcript line, or ``None``
    if no transcript exists. Thin wrapper over ``transcript_activity`` kept for the
    existing callers; see there for the queue-operation exclusion (TRDD-8DR0X08A)."""
    return transcript_activity(root, now)[0]


def sweep_stale_rate_limit(root: str, *, now: int, max_age_s: int) -> bool:
    """Delete `<root>/.janitor/state/rate-limited.flag` if it is stale. Returns True if swept.

    The daemon is the ONLY actor that can do this (janitor#77 item C). The flag is cleared
    by `dispatch.py`, which runs only from a live heartbeat cron — so the project that most
    needs its flag cleared (the one whose cron died) is precisely the one that can never
    clear it. The daemon is alive when the cron is not, which is what breaks the circle.

    A `disarmed.flag` project is sacrosanct and is skipped: the user opted out, its diagnosis
    is `unarmed` regardless of the rate-limit flag, and we do not touch its files.

    Never raises. A missing flag, an unreadable mtime, or a losing unlink race are all
    "nothing to do" — the sweep is idempotent and bounded (one stat, at most one unlink).
    """
    sdir = os.path.join(root, ".janitor", "state")
    if os.path.isfile(os.path.join(sdir, state.DISARMED_FLAG)):
        return False
    flag = os.path.join(sdir, state.RATE_LIMITED_FLAG)
    try:
        mtime: int | None = int(os.stat(flag).st_mtime)
    except OSError:
        return False  # absent or unreadable — never delete what we cannot assess
    if not session_liveness.rate_limit_flag_is_stale(mtime, now, max_age_s):
        return False
    try:
        os.unlink(flag)
    except OSError:
        return False  # lost a race with dispatch.py clearing it — the same outcome
    return True


def capture_pane_text(terminal: Mapping[str, str]) -> str | None:
    """Read the CURRENT RENDERED FRAME of an instance's pane, for retry-wedge detection
    (TRDD-WKTD5JTC §1) — CC runs on the alternate screen buffer, so this is the only
    content a daemon-side probe can ever see (no scrollback exists). None when no channel
    resolves OR the read fails; the caller MUST treat None as "cannot assess", never as
    "not wedged" — the same fail-open contract every other probe in this module keeps.

    Declines the iTerm channel EARLY when `iterm-automation-blocked.flag` is set
    (TRDD-WKTD5JTC advisor correction #4): iTerm capture AND inject both ride osascript, so
    a TCC-denied launchd daemon silently empties BOTH — and `fleet_inject.fire()` would then
    falsely report the follow-up ESC as "delivered". Declining the read here means no wedge
    is ever diagnosed on that channel this beat, so no attempt is burned on an injection
    that could never have landed.
    """
    pane = terminal.get("tmux_pane", "").strip()
    if pane:
        return terminal_trigger.read_pane_text({"kind": "tmux", "pane": pane})
    sid = terminal.get("iterm_session_id", "").strip().split(":")[-1].strip()
    if sid:
        try:
            import global_state as gs  # local import — mirrors record_iterm_automation_state

            if (gs.global_state_dir() / ITERM_TCC_FLAG).exists():
                return None  # declined — proven-dead channel this beat (TCC denial)
        except Exception:  # noqa: BLE001 -- a probe fault must never break the scan
            try:
                # why: state.log_line raises OSError (init_state, open, write), RuntimeError (Path.expanduser in log_dir on JANITOR_LOG_DIR) or ValueError (UnicodeEncodeError on a non-UTF-8 session id); the guard keeps the scan from raising
                state.log_line("daemon", "iterm decline check skipped")
            except (OSError, RuntimeError, ValueError):  # a failed skip line must not break the scan either
                pass
        return terminal_trigger.read_pane_text({"kind": "iterm", "session_id": sid})
    return None


_RETRY_WEDGE_STATE_FILE = "retry-wedge-episode.json"


def _read_retry_wedge_state(root: str) -> dict | None:
    """The persisted retry-wedge episode state for `root`, or None (no episode / unreadable —
    the two are indistinguishable and both correctly start `retry_wedge_state_update` fresh,
    i.e. the next poll is treated as a first sighting)."""
    path = os.path.join(root, ".janitor", "state", _RETRY_WEDGE_STATE_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_retry_wedge_state(root: str, value: dict | None) -> None:
    """Persist (or clear, on None) the retry-wedge episode state for `root`. Best-effort —
    a write failure must never break the fleet scan; the next poll simply re-derives it."""
    path = os.path.join(root, ".janitor", "state", _RETRY_WEDGE_STATE_FILE)
    try:
        if value is None:
            os.unlink(path)
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        state.atomic_write(path, json.dumps(value))
    except OSError:
        pass


def retry_wedge_resume_sent(root: str, now: int) -> bool:
    """True iff a `resume` was already typed for the CURRENT retry-wedge episode of `root`
    (TRDD-RJJGXPIK). Feeds `fleet_recovery.action_for(resume_sent=...)`: True routes the
    beat to the ESC-only `esc_nudge`, so a wedge that outlives one beat never stacks a
    second `resume` on the input line. Expires after `RESUME_EPISODE_TTL_S` (see
    `session_liveness.resume_sent_active`) so a fresh episode can send one more."""
    return session_liveness.resume_sent_active(_read_retry_wedge_state(root), now)


def mark_retry_wedge_resume_sent(root: str, now: int) -> None:
    """Record in the episode state that `resume` was typed for the current episode
    (TRDD-RJJGXPIK). Merged INTO the existing episode state, never replacing it, so the
    attempt/confirmed/countdown fields the next poll advances from survive. The state is
    cleared (marker included) by `diagnose_root` the moment the wedge signature is gone,
    which is what ends the episode. Written through `_write_retry_wedge_state`, whose
    `state.atomic_write` is tmp-in-same-dir + `os.replace`, so a concurrent scan reads
    either the old state or the new one, never a torn file."""
    prev = _read_retry_wedge_state(root) or {}
    _write_retry_wedge_state(root, {**prev, "resume_sent": True, "resume_sent_at": now})


def retry_wedge_log_token(root: str, now: int) -> str | None:
    """`retry_wedge@<attempt>[<countdown>] read_age=<N>s` for `root`'s persisted retry-wedge
    episode, or None when there is none to describe (TRDD-XVJ30M61, logging only). The daemon
    beat logs it once per project per beat, which turns a static `Retrying in 0s · attempt N`
    wedge into a countable episode. `read_age` is `now - read_at`, the age of the pane read that
    produced the countdown — NOT the file mtime (a resume marker rewrites the file with no read).
    None for a state with no int attempt or no int `read_at` (written by an older build, or torn):
    a line that cannot say how old its reading is would only mislead."""
    st = _read_retry_wedge_state(root)
    if st is None:
        return None
    attempt = st.get("attempt")
    read_at = st.get("read_at")
    # bool is an int subclass and JSON can hold `true`: never log it as an attempt or a timestamp.
    if not isinstance(attempt, int) or isinstance(attempt, bool):
        return None
    if not isinstance(read_at, int) or isinstance(read_at, bool):
        return None
    last_retry_in = st.get("last_retry_in")
    token = session_liveness.retry_wedge_token(
        attempt, last_retry_in if isinstance(last_retry_in, str) else None
    )
    return f"{token} read_age={max(0, now - read_at)}s"


# A non-polling scan spares a stored episode only while ITS transcript instant (`now - transcript_age`)
# is within this many seconds of the instant the episode was recorded against; `transcript_age` is a
# whole-second difference of two clocks, so +-1 s of rounding is normal and 2 s is the margin.
# WHY the anchor is the substantive-row instant and deliberately NOT the file mtime (`st_mtime`):
# the mtime moves on every `queue-operation` row, which the fleet guardian's own typed commands
# append, so an mtime anchor would shift under an unchanged quiet turn and clear the episode
# spuriously. `transcript_age` (from `transcript_activity`) already skips queue bookkeeping.
# Do not switch this to `os.path.getmtime`.
_TRANSCRIPT_ANCHOR_KEY = "transcript_instant"
_EPISODE_ANCHOR_TOLERANCE_S = 2


def _quiet_in_flight_shape(
    root: str,
    *,
    terminal: Mapping[str, str] | None,
    deliberately_unarmed: bool,
    server_owned: bool,
    transcript_age: int | None,
) -> bool:
    """The fast-lane shape (TRDD-RJJGXPIK): an armed, client-owned instance with a terminal whose
    transcript has been quiet for >= FROZEN_PROBE_S while its turn is still IN FLIGHT. ONE
    definition, used by the fast-lane pane poll and by the spare in
    `_non_polling_scan_spares_episode`, so the two cannot diverge. The transcript read
    (`transcript_turn_in_flight`) runs last, only when every cheaper term already holds."""
    return (
        bool(terminal)
        and not deliberately_unarmed
        and not server_owned
        and transcript_age is not None
        and transcript_age >= FROZEN_PROBE_S
        and transcript_turn_in_flight(root)
    )


def _non_polling_scan_spares_episode(
    root: str,
    *,
    now: int,
    transcript_age: int | None,
    fast_lane: bool,
    terminal: Mapping[str, str] | None,
    deliberately_unarmed: bool,
    server_owned: bool,
) -> bool:
    """True iff a scan that may NOT poll the pane (`fast_lane` False: every `gather_fleet` caller
    except the daemon liveness beat, and that beat too for a root shared by several claude
    instances) must leave the stored retry-wedge episode untouched instead of clearing it
    (TRDD-RJJGXPIK).

    Why: such a scan landing BETWEEN two liveness beats on a quiet in-flight turn learned nothing
    about the countdown, and clearing the episode erased the baseline the beat had just written,
    so the next beat was a fresh baseline and the fast lane never fired. It is spared only when
    ALL hold: (1) the episode carries a transcript anchor, (2) this scan's own transcript instant is
    within `_EPISODE_ANCHOR_TOLERANCE_S` of it (the same quiet turn, not a later one), and
    (3) the shape is still the fast-lane shape. Anything else clears, as before: an advanced
    transcript, an idle prompt, unarmed, server-owned, no terminal, an unknown age, no anchor."""
    if fast_lane or transcript_age is None:
        return False
    prev = _read_retry_wedge_state(root)
    anchor = prev.get(_TRANSCRIPT_ANCHOR_KEY) if prev else None
    if not isinstance(anchor, int) or abs((now - transcript_age) - anchor) > _EPISODE_ANCHOR_TOLERANCE_S:
        return False
    return _quiet_in_flight_shape(
        root,
        terminal=terminal,
        deliberately_unarmed=deliberately_unarmed,
        server_owned=server_owned,
        transcript_age=transcript_age,
    )


# TRDD-RJJGXPIK continuity backstop. The ESC of `esc_nudge_resume` ABORTS the turn, so the
# very next scan finds a session that is no longer wedged: `diagnose_root` then wipes
# `retry-wedge-episode.json` (it reads "the episode is over"). If the resume that was meant to
# follow the ESC did not land (field would not clear, read-back mismatch, a human at the
# keyboard), nothing would ever re-send it and the session would sit idle forever. This marker
# lives in its OWN file, which `diagnose_root` never touches, so it survives that wipe.
_RESUME_PENDING_FILE = "resume-pending.json"


def read_resume_pending(root: str) -> dict | None:
    """The persisted resume-pending marker for `root` (`esc_at`, `tries`, `last_try_at`), or
    None when there is none / it is unreadable (both mean: nothing is pending)."""
    path = os.path.join(root, ".janitor", "state", _RESUME_PENDING_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def write_resume_pending(root: str, value: dict | None) -> None:
    """Persist (or clear, on None) the resume-pending marker for `root`. Written through
    `state.atomic_write` (tmp file in the same directory + `os.replace`), so a concurrent
    reader sees the old marker or the new one, never a torn file. Best-effort like its
    sibling `_write_retry_wedge_state`: a write failure must not break the beat — the worst
    case is one lost retry, and the next ESC rung writes a fresh marker."""
    path = os.path.join(root, ".janitor", "state", _RESUME_PENDING_FILE)
    try:
        if value is None:
            os.unlink(path)
            return
        os.makedirs(os.path.dirname(path), exist_ok=True)
        state.atomic_write(path, json.dumps(value))
    except OSError:
        pass


def write_rate_limited_flag(root: str, now: int) -> None:
    """Stamp `<root>/.janitor/state/rate-limited.flag` (+ `rate-limited-since.ts`) as if
    `on-stop-failure` had fired — the DAEMON's own fallback (TRDD-WKTD5JTC §1b, empirically
    measured 2026-08-13): an ESC that breaks CC's retry-watchdog wedge fires plain `Stop`,
    NOT `on-stop-failure` (832/832 turn-ending API errors trip StopFailure; only 1/53 ESC
    interrupts do — below the 5.1% chance rate). So nothing else writes this flag on the
    retry-wedge path, and without it the wedge breaks but the session then just sits idle —
    strictly worse than the wedge, which at least made the stall visible. Mirrors
    `on-stop-failure.py`'s write exactly (same two files) so the EXISTING
    `[janitor-resume]` + OAuth-rotator recovery chain proceeds downstream unchanged.

    Best-effort: a write failure here must never break the recovery beat — the ESC itself
    is the load-bearing action; this flag is the follow-up that makes it actually resume.

    IDEMPOTENT on `since`: the field means "when this limit STARTED", so a re-observation of a
    limit already flagged must NOT move it forward. `on-stop-failure` writes it once per limit,
    and this function claims to mirror that write exactly — refreshing it on every call is the
    deviation, not the fix. It matters because `daemon._rate_limit_window_key` reads `since` as
    its primary source: a caller that re-runs each beat (the rotation ESC pass does, whenever
    its actuation does not land and so stamps no dedupe) would churn the value and stop
    `_resume_wake_pass`'s per-window dedupe from ever matching. The flag itself is `touch`ed
    unconditionally — it is a boolean, and re-touching it is what keeps an existing limit alive.
    """
    sdir = os.path.join(root, ".janitor", "state")
    try:
        os.makedirs(sdir, exist_ok=True)
        since = os.path.join(sdir, state.RATE_LIMITED_SINCE_FILE)
        # ORDER IS LOAD-BEARING: read the flag's existence BEFORE touching it. Hoisting the
        # `touch()` above this line — the obvious tidy-up, since both lines address the same
        # file — makes `already_flagged` unconditionally True.
        #
        # The FIRST-call case survives that reorder (the conjunction's `isfile(since)` clause is
        # False on a fresh dir, so `since` is still written). The case that does NOT survive is
        # the swept flag: the sweeper deletes the flag and can leave `since` orphaned, and a
        # hoisted `touch()` re-creates it before we look, so we conclude "already flagged", skip
        # the write, and date the NEW limit to the OLD one's `since` — and it stays wrong until
        # the flag is swept again, because every call in between sees both files and skips.
        # `test_a_flag_swept_out_from_under_us_re_arms_since` is the one that fails on a
        # reorder; verified by mutation, not by reading.
        already_flagged = os.path.isfile(os.path.join(sdir, state.RATE_LIMITED_FLAG))
        # The flag is touched unconditionally: it is a boolean, and its MTIME is what
        # `sweep_stale_rate_limit` ages out — refreshing it is how an ongoing limit stays alive.
        Path(os.path.join(sdir, state.RATE_LIMITED_FLAG)).touch()
        # The conjunction, not a bare `if not already_flagged`: the sweeper deletes the flag and
        # can leave `since` orphaned, and a flag that exists with no `since` beside it must
        # re-arm rather than stay sourceless.
        if not (already_flagged and os.path.isfile(since)):
            state.atomic_write(since, str(now))
    except OSError:
        pass


def diagnose_root(
    root: str,
    *,
    now: int,
    transcript_age: int | None,
    stale_s: int = STALE_S,
    server_owned: bool = False,
    terminal: Mapping[str, str] | None = None,
    fast_lane: bool = False,
) -> tuple[str, str | None, int | None]:
    """Read a project's ``.janitor`` state + the session's ``transcript_age`` and
    diagnose its janitor health. Returns ``(diagnosis, recovery, dispatch_age_s)``
    — ``dispatch_age_s`` is INFORMATIONAL ONLY (dispatch.log logs notable events,
    not liveness); the diagnosis runs entirely on the transcript.

    A transcript that advanced within ``stale_s`` means the session is working OR
    its heartbeat is firing — either way alive, never flagged. A stale transcript
    means neither: stuck. An unknown transcript age (cannot locate the file) is
    treated as NOT stale — we never flag what we cannot actually assess. The
    opt-out is POSITIVE: only a ``disarmed.flag`` (written by ``/janitor-disarm``)
    makes an instance sacrosanct; a merely-absent ``heartbeat-armed-at.ts`` is a
    lapsed arm to restore, which is exactly what the user wants guarded.
    """
    sdir = os.path.join(root, ".janitor", "state")
    ldir = os.path.join(root, ".janitor", "logs")
    deliberately_unarmed = os.path.isfile(os.path.join(sdir, state.DISARMED_FLAG))
    rate_limited = os.path.isfile(os.path.join(sdir, state.RATE_LIMITED_FLAG))
    # TRDD-8DR0X08A F4: the dynamic cadence (TRDD-0QQX9H0G) legitimately demotes an
    # idle session's heartbeat to */15 or */30 — a fixed 15-min staleness window would
    # flag every such session as cron_dead BETWEEN its own healthy beats. Scale the
    # window to the cadence the session is actually ARMED at (same 3-missed-beats
    # tolerance STALE_S encodes for */5), never below the caller's floor.
    try:
        with open(os.path.join(sdir, "armed-cadence.cron"), encoding="utf-8") as fh:
            armed = fh.read()
    except OSError:
        armed = ""
    effective_stale_s = stale_threshold_for(armed, stale_s)
    transcript_stale = transcript_age is not None and transcript_age >= effective_stale_s
    # TRDD-WKTD5JTC §1: only poll the pane (a subprocess) when the FP guard the design
    # requires is already satisfied. Two lanes qualify:
    #  * STALE lane (original): a stale transcript — CC's watchdog keeps the turn alive without
    #    appending, so 1a proved transcript_stale DOES trip during a real wedge.
    #  * FAST lane (TRDD-RJJGXPIK, owner: ESC once the countdown has been frozen 1-2 minutes, not
    #    after the 15-minute STALE_S gate): a transcript quiet for >= FROZEN_PROBE_S whose turn is
    #    still IN FLIGHT (newest user/assistant row is a user prompt or tool_result, see
    #    `transcript_turn_in_flight`). An idle-at-prompt session — the normal quiet state, and the
    #    one whose screen may still hold an OLD `Retrying in … attempt` banner — never qualifies,
    #    so it is never read. The fast lane may only ACT on the frozen-countdown proof (the
    #    attempt-advance proof still needs the stale gate, see `diagnose_instance`).
    #    The fast lane runs only when the caller opts in with `fast_lane=True` — the liveness beat
    #    alone; `gather_fleet` also withholds it from a root shared by several claude instances.
    # Cost: the stale lane reads only stale sessions (≈0 captures/beat on a healthy host, advisor
    # correction #4); the fast lane adds one capture per liveness beat for every session whose
    # current turn has waited on the model for more than FROZEN_PROBE_S. An idle host still reads
    # nothing. A prior episode is cleared the moment neither lane applies — the wedge already
    # broke (or never existed here) — except that a scan which may not poll spares it while the
    # same quiet in-flight turn persists (`_non_polling_scan_spares_episode`).
    # Guardrail (never touch an unarmed/server_owned instance): skip the pane poll
    # entirely for those — reading its content is a real Apple Event / tmux call and
    # the result would be discarded anyway (diagnose_instance returns unarmed/
    # server_owned before ever consulting retry_wedged).
    retry_wedged = False
    fast_wedge = False
    if (
        terminal
        and not deliberately_unarmed
        and not server_owned
        and (
            transcript_stale
            or (
                fast_lane
                and _quiet_in_flight_shape(
                    root,
                    terminal=terminal,
                    deliberately_unarmed=deliberately_unarmed,
                    server_owned=server_owned,
                    transcript_age=transcript_age,
                )
            )
        )
    ):
        pane_text = capture_pane_text(terminal)
        prev = _read_retry_wedge_state(root)
        if pane_text is None:
            # CANNOT ASSESS — `capture_pane_text` returns None for a DECLINED or FAILED read
            # (TCC-blocked iTerm, a transient tmux hiccup), and its contract says a caller must
            # never read that as "not wedged". Folding it into `current_attempt=None` did exactly
            # that: `retry_wedge_state_update` treats a missing attempt number as "the signature
            # is gone" and CLEARS the episode, so a single flaky read resets the advance-across-
            # polls counter and a genuine wedge on a flaky channel could never reach `confirmed`.
            # Leave the episode exactly as it stands and report only what it has already proven.
            # `fast_wedge` stays False: a read that did not happen cannot re-prove a frozen
            # countdown, so the fast lane never acts on a blind beat.
            retry_wedged = bool(prev and prev.get("confirmed"))
        else:
            # `now` (not the wall clock) so the episode timeline follows the caller's clock —
            # in production they are the same instant; a test can step it by the real beat.
            new_state, retry_wedged = session_liveness.retry_wedge_state_update(
                prev=prev,
                current_attempt=session_liveness.retry_wedge_attempt(pane_text),
                current_retry_in=session_liveness.retry_wedge_retry_in(pane_text),
                now=now,
            )
            fast_wedge = bool(
                new_state and new_state.get("proof") == session_liveness.PROOF_FROZEN_COUNTDOWN
            )
            # FROZEN-PROOF CONFIRMATION (why), on EVERY lane: two samples one beat (~119 s) apart
            # cannot tell a FROZEN countdown from a LIVE one that happens to show the same second
            # value at both reads (a pane without `attempt N/M`, or a capped backoff whose period
            # divides the beat gap) — a false positive would ESC a live retry and type `resume`.
            # A live countdown changes within 1-2 s, so one more capture FROZEN_RECHECK_S later
            # must be byte-identical. `retry_wedge_state_update` has already set confirmed=True and
            # carries `confirmed` across polls, so a recheck that WAS read and moved must not leave
            # that on disk (the stale lane would ESC a live retry later): the episode is persisted
            # with `confirmed` reverted to what the PREVIOUS poll had proven (a genuine
            # attempt-advance confirmation survives), `proof` only if still confirmed, and
            # `first_seen` restarted so a live countdown must earn a fresh 100 s. A recheck that
            # could not be read leaves the episode exactly as it was before this beat.
            if fast_wedge and new_state is not None:
                _sleep(FROZEN_RECHECK_S)
                recheck = capture_pane_text(terminal)
                recheck_in = None if recheck is None else session_liveness.retry_wedge_retry_in(recheck)
                if recheck_in is None:
                    # CANNOT ASSESS: a declined/failed read, or a frame with no parsable
                    # `Retrying in` status row (e.g. caught mid-redraw), the same contract as the
                    # first-read branch above: the episode stands exactly as it was before this
                    # beat. `prev` cannot be None here — a frozen proof needs prev's retry_in and
                    # first_seen.
                    fast_wedge = False
                    retry_wedged = bool(prev and prev.get("confirmed"))
                    new_state = prev
                elif recheck_in != session_liveness.retry_wedge_retry_in(pane_text):
                    # A recheck with a parsed, DIFFERENT countdown: a live retry. Revert the
                    # confirmation this poll just added, restart the frozen clock, keep the state
                    # shape `retry_wedge_state_update` produces (proof only when still confirmed).
                    fast_wedge = False
                    retry_wedged = bool(prev and prev.get("confirmed"))
                    new_state = {k: v for k, v in new_state.items() if k != "proof"}
                    new_state["confirmed"] = retry_wedged
                    new_state["first_seen"] = now
                    new_state["retry_in"] = recheck_in
                    if retry_wedged:
                        new_state["proof"] = session_liveness.PROOF_ATTEMPT_ADVANCE
            # TRANSCRIPT ANCHOR (why): record the substantive-row instant (`now - transcript_age`;
            # `transcript_age` comes from `substantive_age_from_tail`) of the transcript this episode
            # was observed against, so a later scan that may not poll can tell "the same quiet turn" from "a
            # different turn" (see `_non_polling_scan_spares_episode`). A stale baseline must
            # never shortcut the 100 s frozen proof: without the anchor an episode could outlive
            # its wedge (daemon dark for hours) and a NEW wedge showing the same attempt and
            # countdown would match the old `first_seen` and be ESCed after only the 3 s recheck.
            if new_state is not None and transcript_age is not None:
                new_state = {**new_state, _TRANSCRIPT_ANCHOR_KEY: int(now - transcript_age)}
            # READ STAMP (TRDD-XVJ30M61 logging): `read_at` + this poll's RAW countdown, persisted so the
            # daemon beat can log "<attempt>[<retry_in>] read_age=Ns". The file mtime is NOT a read
            # time: `mark_retry_wedge_resume_sent` rewrites this file with no pane read at all. And
            # `new_state["retry_in"]` is not the raw countdown either: `retry_wedge_state_update`
            # carries the previous poll's value over when this frame had none, which would log a
            # fake "[0s]" for a frame that showed no countdown. `last_retry_in` is None in that case.
            # `last_retry_in` is the FIRST capture of the beat: on the moving-countdown recheck path
            # `retry_in` takes the recheck's value but the log shows the first read (harmless: a moving
            # countdown is not static).
            if new_state is not None:
                new_state = {
                    **new_state,
                    "read_at": now,
                    "last_retry_in": session_liveness.retry_wedge_retry_in(pane_text),
                }
            _write_retry_wedge_state(root, new_state)
    elif _non_polling_scan_spares_episode(
        root,
        now=now,
        transcript_age=transcript_age,
        fast_lane=fast_lane,
        terminal=terminal,
        deliberately_unarmed=deliberately_unarmed,
        server_owned=server_owned,
    ):
        # Nothing to do, on purpose: the stored episode is left UNTOUCHED (no write). Why, and the
        # bounds on it, are in `_non_polling_scan_spares_episode`.
        pass
    else:
        _write_retry_wedge_state(root, None)
    diagnosis = session_liveness.diagnose_instance(
        retry_wedged=retry_wedged,
        fast_wedge=fast_wedge,
        deliberately_unarmed=deliberately_unarmed,
        pane_alive=True,  # the caller only diagnoses processes found alive in ps
        transcript_stale=transcript_stale,
        rate_limited=rate_limited,
        version_stale=False,  # v1: cross-process version compare deferred (Group C)
        server_owned=server_owned,  # a live ai-maestro server owns this agent (TRDD-PZLVT2RN)
    )
    dispatch_age = _age(os.path.join(ldir, "dispatch.log"), now)
    return diagnosis, session_liveness.recovery_for_diagnosis(diagnosis), dispatch_age


#: How long `_bounded_run` waits for the pipes to close after it killed the child's process group.
_KILL_DRAIN_S = 5.0


def _bounded_run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess[str]:
    """``subprocess.run`` with captured text output, except that it returns soon after its deadline.

    WHY (TRDD-6CF3L7IJ): on timeout ``subprocess.run`` kills only the child, so its own children live on, and then
    waits for it with NO deadline, which a child stuck in a kernel call can hold for a long time. Here the child gets
    its own session, the whole group is killed, and the second read is bounded too. Raises like ``subprocess.run``.
    """
    proc = subprocess.Popen(  # noqa: S603 -- explicit args, no shell
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors="replace", start_new_session=True
    )
    # No `with Popen`: its exit waits for the child without a deadline.
    try:
        out, err = proc.communicate(timeout=timeout)
    except BaseException:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:  # the group is already gone, or holds something this user may not signal
            proc.kill()
        try:
            proc.communicate(timeout=_KILL_DRAIN_S)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            # A descendant left the group and still holds a pipe: give up on its output and close our ends.
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    pipe.close()
        raise
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def _run(cmd: list[str], *, timeout: int = 10) -> str:
    """Run a read-only probe; never raise. Empty string on any failure/timeout."""
    try:
        # WHY errors="replace" (in `_bounded_run`): `ps` can cut a command line inside a multi-byte character. Strict
        # decoding then raised, the except below turned that into "", and the scan saw no session at all while every one
        # of them was running.
        return _bounded_run(cmd, timeout).stdout
    except Exception:  # noqa: BLE001 -- a probe failure must never break the scan
        return ""


#: Per-attempt deadlines for the iTerm enumeration, ESCALATING. A single 15 s probe was the
#: whole retry policy until 2026-08-28, and on a host running 20+ parallel agents that is not a
#: denial signal, it is a queue. The owner reported exactly that: the alarm fired
#: `probe-failed:timeout` and declared the channel unreachable, while a manual enumeration
#: minutes later returned 1 window / 22 sessions on the same host with the Automation grant
#: already in place.
#:
#: The deadlines GROW rather than repeat, because the failure being retried is CONTENTION: a
#: second 15 s slice under the same load is the least informative thing to spend. Three attempts
#: total, and ONLY on the rare path where iTerm is up (a host with no iTerm never probes at all).
#:
#: Raised from (15, 30, 45) to (30, 60, 90) on 2026-10-07 on the owner's instruction: "the
#: janitor continue notifying that the osascript goes timeouting because there are too many
#: sessions of iterm to enumerate.. what is the problem? just increase the timeout!" The old
#: ladder still timed out on a host with about 35 sessions at load average 40 to 60. New worst
#: case: 30 + 60 + 90 = 180 s of deadline plus 2 + 4 = 6 s of backoff = 186 s, reached only when
#: every attempt fails.
_ITERM_PROBE_TIMEOUTS = (30.0, 60.0, 90.0)
#: Backoff BETWEEN attempts. Deliberately short: this runs inside a heartbeat scan, and the point
#: is to outlast a scheduling spike, not to wait out a genuine denial (which never recovers).
_ITERM_PROBE_BACKOFF_S = (2.0, 4.0)


def probe_iterm_sessions(
    script: str,
    *,
    timeouts: tuple[float, ...] = _ITERM_PROBE_TIMEOUTS,
    backoff: tuple[float, ...] = _ITERM_PROBE_BACKOFF_S,
    sleep=time.sleep,  # noqa: ANN001 -- injected so tests never actually sleep
) -> tuple[dict[str, str], str, int]:
    """Enumerate iTerm sessions, RETRYING a transient failure. Returns (sessions, outcome, attempts).

    Retries on `timeout`, on `error`, AND on a clean-but-EMPTY result. That last case is the one
    that matters and the one a naive retry policy would miss: the reported incident enumerated
    ZERO sessions on a host that demonstrably had 22, so "the call succeeded and found nothing"
    was itself the transient. Treating only timeouts as retryable would have left that alarm
    firing.

    Returns on the FIRST attempt that finds sessions — a healthy host pays exactly one probe, so
    the retry costs nothing in the common case. The attempt COUNT is returned (and surfaced in the
    alarm) so a human can tell "we asked once and it was quiet" from "we asked three times, with
    growing patience, and it stayed quiet" — those are very different claims, and only the second
    one justifies telling someone their guardian cannot reach a machine.

    A genuine denial still reports as a denial: it fails all three attempts and the caller's
    classification is unchanged. This narrows the FALSE-alarm window, it does not weaken the alarm.
    """
    sessions: dict[str, str] = {}
    outcome = "ok"
    attempts = 0
    for i, deadline in enumerate(timeouts):
        attempts = i + 1
        stdout, outcome = _run_probe_outcome(["osascript", "-e", script], timeout=deadline)
        sessions = parse_iterm_sessions(stdout)
        if sessions:
            return sessions, outcome, attempts
        if i < len(backoff):
            sleep(backoff[i])
    return sessions, outcome, attempts



#: Failure keys already written to the daemon log in the current failure episode, each with the
#: `time.monotonic()` of its last write; cleared by a probe success with output.
_probe_logged: dict[str, float] = {}

#: Seconds after which a failure that is still persisting is written again. The daemon log
#: rotates at 1 MiB, so a diagnostic written once and then evicted is useless to an
#: investigator who arrives days later; hourly is 24 lines a day against the ~2160 the
#: dedupe replaced.
_PROBE_RELOG_INTERVAL_S = 3600


def _run_probe_outcome(cmd: list[str], *, timeout: float = 10) -> tuple[str, str]:
    """Like ``_run``, but distinguishes HOW an empty result happened (TRDD-EZ3PMQYX,
    janitor#233): a nonzero exit or an unrunnable binary is ``"error"``, an exceeded
    deadline is ``"timeout"``, and a clean exit is ``"ok"`` whatever the stdout looks
    like (the caller decides "empty" from the parsed result, since an ``"ok"`` run can
    legitimately return nothing to parse).

    ``_run`` alone cannot support this: it swallows both a nonzero return code (no
    ``check=True``) and every exception into the SAME blank string, so "the Apple Event
    was denied", "osascript hung past the deadline", and "osascript is not installed"
    were all indistinguishable at the call site — the exact ambiguity the iTerm-blocked
    alarm has had to hedge around with two-cause language ever since. Never raises.

    The real failure (exit code, stderr, exception type) is also written to the daemon
    log (TRDD-0QCRG2YX: a daemon probe kept failing while the same script worked from
    a shell, and nothing recorded why). Return values are unchanged except in one case:
    child output that is not valid UTF-8 used to raise inside subprocess and return
    ``("", "error")``; it is now decoded with replacement characters (``errors="replace"``)
    and returned with outcome ``"ok"`` when the exit code is 0.
    """
    try:
        result = _bounded_run(cmd, timeout)
    except subprocess.TimeoutExpired as exc:
        _log_probe_failure(cmd, "timeout", None, exc.stderr, None)
        return "", "timeout"
    except Exception as exc:  # noqa: BLE001 -- a probe failure must never break the scan
        _log_probe_failure(cmd, "error", None, None, exc)
        return "", "error"
    if result.returncode != 0:
        _log_probe_failure(cmd, "error", result.returncode, result.stderr, None)
    elif not result.stdout.strip():
        _log_probe_failure(cmd, "empty", 0, result.stderr, None)
    else:
        # A success with output ends the failure episode: the next failure must be logged again.
        _end_probe_episode()
    return result.stdout, ("ok" if result.returncode == 0 else "error")


def _probe_failure_detail(returncode: int | None, stderr: str | bytes | None, exc: BaseException | None) -> str:
    """One log-safe line describing why an osascript probe failed (TRDD-0QCRG2YX).

    WHY: the probe used to report only "ok"/"error"/"timeout", so a refused Apple event
    and a Python exception looked identical in the daemon log. Pure and total: never raises.
    A returncode of None without an exception means the deadline was exceeded.
    """
    if exc is not None:
        head, text = "", f"exception={type(exc).__name__}: {exc}"
    else:
        raw = stderr.decode("utf-8", errors="replace") if isinstance(stderr, bytes) else (stderr or "")
        text = " ".join(raw.split())
        head = "deadline-exceeded" if returncode is None else f"exit={returncode}"
        # Extract the AppleScript error number BEFORE truncation; take the LAST one, it is the
        # final error even when the message carries more text after it.
        codes = re.findall(r"\((-\d+)\)", text)
        if codes:
            head += f" code={codes[-1]}"
        head += " stderr="
    home = str(Path.home())
    text = " ".join(text.replace(home, "~").split())
    return head + state.sanitize_for_drift_line(text)[:200]


def _log_probe_failure(cmd: list[str], outcome: str, returncode: int | None, stderr: str | bytes | None, exc: BaseException | None) -> None:
    """Record one failed probe in the daemon log; never raises."""
    try:
        binary = (shutil.which(cmd[0]) if cmd else None) or "not-found"
        detail = _probe_failure_detail(returncode, stderr, exc)
        line = f"iterm-probe: {outcome} bin={binary} {detail}"
        # Dedupe: while Automation is blocked the probe fails 3x per scan every 120 s, ~2160
        # near-identical lines a day into a 1 MiB rotating log that would push out everything
        # else. The key is outcome + exit code / exception type + error number only: the error
        # text is untrusted and may vary per run, the full line is still what gets written.
        # The set of keys (not just the last) keeps a scan whose attempts differ from alternating.
        key = f"{outcome} {re.split(r' stderr=|: ', detail, maxsplit=1)[0]}"
        now = time.monotonic()
        last = _probe_logged.get(key)
        if last is not None and now - last <= _PROBE_RELOG_INTERVAL_S:
            return
        state.log_line("daemon", line)
        _probe_logged[key] = now
    # why: a diagnostic must never break the scan or change a probe result (TRDD-0QCRG2YX).
    # Raise set of this function and of _probe_failure_detail, read whole (inputs as annotated):
    #   OSError: state.log_line (init_state mkdir, open or write of the daemon log).
    #   RuntimeError: log_dir() expanduser; Path.home() in _probe_failure_detail when no home
    #     directory resolves.
    #   ValueError (UnicodeEncodeError included): the log write of a line holding a lone
    #     surrogate, from stderr or from a PATH entry that shutil.which returned.
    # Cannot occur with annotated inputs: KeyError (dict .get only); IndexError (cmd is tested
    #   for truthiness, re.split always returns one item); TypeError (every operand is a str or a
    #   number, and cmd[0] is always the literal osascript, fleet_scan.py:1814); UnicodeDecodeError
    #   (bytes are decoded with errors="replace").
    # AttributeError: only for a stderr that is neither str, bytes nor None (.split() in
    #   _probe_failure_detail). The annotation forbids it; the test
    #   test_log_probe_failure_never_raises_when_the_detail_cannot_be_built pins it, so it stays.
    # str(exc) on the exc branch raises only if the exception __str__ raises; the exceptions
    #   passed here come from subprocess.run in _run_probe_outcome.
    # Nothing is logged on a fault: a second line would repeat the flood the dedupe prevents.
    except (AttributeError, OSError, RuntimeError, ValueError):
        pass



def _end_probe_episode() -> None:
    """A probe success with output ends the failure episode; never raises (TRDD-0QCRG2YX)."""
    # WHY the recovery line: a probe that recovered by itself left no trace, so a flap was
    # invisible in the log. The clear must run even if the write fails, hence the finally.
    try:
        if _probe_logged:
            state.log_line("daemon", "iterm-probe: ok after failures (" + ", ".join(sorted(_probe_logged)) + ")")
    except (OSError, RuntimeError, ValueError):  # a diagnostic line must never break the scan or change a probe result (TRDD-0QCRG2YX)
        # why: state.log_line is the only call here; its raise set is OSError, RuntimeError and ValueError, so the handler narrows to them and does not retry the failed write
        pass
    finally:
        _probe_logged.clear()


def _cwd_of(pid: int) -> str | None:
    """The working directory of ``pid`` via ``lsof`` (macOS-friendly), or None."""
    for line in _run(
        ["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"], timeout=8
    ).splitlines():
        if line.startswith("n"):
            return line[1:]
    return None


def _aimaestro_agents(env: Mapping[str, str] | None = None) -> tuple[str | None, list, bool]:
    """Resolve the ai-maestro CLI and fetch its agent list ONCE per ``gather_fleet()``
    call — never per-instance, an N-instance scan must not shell out N times.
    Best-effort: returns ``(None, [], False)`` on ANY failure (CLI absent, server down,
    malformed JSON) so a host without ai-maestro installed/running never breaks the
    fleet scan. Reuses ``terminal_trigger``'s resolver/runner — the SAME ones
    self-trigger's ``_try_ai_maestro_send`` uses — instead of re-implementing CLI
    discovery. (TRDD-ME8V2YJF follow-up)

    The third element is ``list_ok`` — whether the server ANSWERED the list call
    (parsed JSON, even an empty registry). It matters because the list is fetched off
    the server's own HTTP API, so ``list_ok`` doubles as this scan's live-server proof
    and its False is the trigger for the cached-roots exclusion fallback
    (TRDD-PZLVT2RN — ``harness_backend.instance_is_server_owned``).
    """
    e = env if env is not None else os.environ
    cli = terminal_trigger._resolve_aimaestro_cli(e)
    if not cli:
        return None, [], False
    proc = terminal_trigger._run_aimaestro_cli(cli, ["list", "--json"], env=e, timeout=5.0)
    if proc is None or proc.returncode != 0 or not proc.stdout.strip():
        return cli, [], False
    try:
        agents = json.loads(proc.stdout)
    except ValueError:
        return cli, [], False
    if isinstance(agents, dict) and isinstance(agents.get("agents"), list):
        agents = agents["agents"]
    return cli, (agents if isinstance(agents, list) else []), isinstance(agents, list)


def tag_aimaestro_identity(
    terminal: dict[str, str], *, agents: list, cli: str | None, root: str | None
) -> None:
    """Extend a resolved ``terminal`` identity dict IN PLACE with the ai-maestro CLI
    channel when this instance's ``root`` matches an ai-maestro agent's
    ``workingDirectory``. Pure — ``agents``/``cli`` are the values ``_aimaestro_agents``
    already fetched ONCE for the whole scan; this just does the per-instance match via
    ``terminal_trigger.match_agent_tmux`` (the SAME pure matcher self-trigger uses,
    keyed on this instance's project root instead of ``os.getcwd()``). Stores
    ``aimaestro_session`` — an ai-maestro TMUX SESSION NAME (e.g. ``agent-foo``), NOT
    a ``tmux_pane`` id — alongside the resolved CLI path, so ``fleet_restart._command_plan``
    has both pieces it needs to build the CLI argv. No-op (leaves ``terminal``
    untouched) when ``cli``/``agents``/``root`` are falsy or nothing matches, so a host
    without ai-maestro running never grows a dangling identity key. (TRDD-ME8V2YJF follow-up)
    """
    if not cli or not agents or not root:
        return
    session = terminal_trigger.match_agent_tmux(agents, [root])
    if session:
        terminal["aimaestro_session"] = session
        terminal["aimaestro_cli"] = cli


def tag_linux_gui_identity(terminal: dict[str, str], *, channel: str | None) -> None:
    """Extend a resolved ``terminal`` identity dict IN PLACE with the Linux
    GUI-terminal channel (``wtype``/``xdotool``) — but ONLY when neither tmux nor
    iTerm already resolved a channel for this instance. ``wtype``/``xdotool`` have no
    per-window target (they type into whichever window has focus — see
    ``terminal_trigger.build_wtype_steps``), so this is deliberately the LAST-RESORT
    tag, mirroring ``fleet_restart._command_plan``'s fallback order
    (tmux -> iterm -> aimaestro -> linux-gui): tagging it unconditionally would
    misrepresent an already-reachable instance as needing the imprecise
    focused-window channel. No-op when ``channel`` is falsy or a channel already
    resolved. (TRDD-ME8V2YJF follow-up)
    """
    if channel and "tmux_pane" not in terminal and "iterm_session_id" not in terminal:
        terminal["linux_gui_channel"] = channel


def gather_fleet(
    *, now: int, sweep_stale_rate_limit_s: int | None = None, fast_lane: bool = False
) -> list[Instance]:
    """Scan the whole host: every running claude instance whose cwd resolves to a
    ``.janitor`` project, with its terminal (by TTY) and diagnosed janitor health.

    Pure-ish I/O: one ``ps``, one ``tmux``, at most one ``osascript`` (only if
    iTerm is actually running — so we NEVER relaunch a closed iTerm), at most one
    ai-maestro CLI ``list --json`` (only if the CLI resolves), and one ``lsof`` per
    claude pid. Instances outside a janitor project are skipped. The ai-maestro
    agent list and the Linux GUI channel are each resolved ONCE for the whole scan
    (never per-instance) and then tagged onto every matching instance's terminal
    identity — the same fan-out shape as ``iterm_by_tty``/``tmux_by_tty`` below.
    (TRDD-ME8V2YJF follow-up)

    ``sweep_stale_rate_limit_s`` is the ONLY way this function writes to disk, and it
    defaults to None (read-only). Pass a window and each root's stale ``rate-limited.flag``
    is deleted BEFORE it is diagnosed, so the same beat sees the corrected `cron_dead`
    instead of a false `frozen` (janitor#77 item C). The daemon passes it; ``fleet_status``
    must not — a status table that mutates the thing it reports on is a status table nobody
    can trust.

    ``fast_lane`` (TRDD-RJJGXPIK) enables the frozen-countdown FAST LANE of `diagnose_root`: pane
    reads for quiet in-flight sessions, not only stale ones. Default False — only the liveness
    beat (`daemon.task_session_liveness`) passes True, because a pane read through iTerm is an
    Apple Event (TCC prompt, cost) that no other caller (fleet_status, cold-cache, the
    peer-freeze detector, hooks) should ever trigger. It is also withheld per root that has more
    than one live claude instance (see the comment at the pre-pass below).
    """
    # 60 s, not the default 10: `ps` took 5.7 s at load 101, and a cut `ps` blinds the whole scan (TRDD-UUAS4BOM).
    ps_text = _run(["ps", "-eo", "pid=,tty=,command="], timeout=60)
    claude = parse_ps_claude(ps_text)
    tmux_by_tty = parse_tmux_panes(
        _run(["tmux", "list-panes", "-a", "-F", "#{pane_tty} #{pane_id}"])
    )
    iterm_by_tty: dict[str, str] = {}
    iterm_running = "iTerm" in ps_text
    # `osascript_outcome` classifies HOW the call went, not just what it returned
    # (TRDD-EZ3PMQYX, janitor#233): "error" (nonzero exit / unrunnable), "timeout"
    # (exceeded its deadline), or "ok" (clean exit, whatever the stdout held). Only
    # meaningful when `iterm_running` — osascript is never invoked otherwise.
    osascript_outcome = "ok"
    osascript_attempts = 0
    if iterm_running:  # only drive osascript when iTerm is already up
        # RETRIED (owner report 2026-08-28): one 15 s probe on a host running 20+ parallel agents
        # measures contention, not permission. See `probe_iterm_sessions` for why an empty result
        # is retried too, and why the deadlines escalate instead of repeating.
        iterm_by_tty, osascript_outcome, osascript_attempts = probe_iterm_sessions(
            _ITERM_TTY_OSASCRIPT
        )
    # iTerm up + zero sessions enumerated = the Apple Event was blocked (TRDD-VQ4LX7ND).
    # Record it so the heartbeat can tell the human ONCE, instead of the daemon skipping
    # every frozen iTerm instance in silence forever. Self-clears the moment the grant
    # lands and sessions come back.
    blocked = iterm_automation_blocked(iterm_running=iterm_running, sessions=iterm_by_tty)
    # A clean exit (`"ok"`) that still enumerated zero sessions means the CALL succeeded
    # and simply had nothing to report — that is what the alarm names `"empty"`, distinct
    # from the call itself failing. An `"error"`/`"timeout"` outcome carries as-is.
    probe_outcome = "empty" if (blocked and osascript_outcome == "ok") else (
        osascript_outcome if blocked else ""
    )
    # Carry the ATTEMPT COUNT into the recorded outcome. "we asked once and it was quiet" and "we
    # asked three times, with growing deadlines, and it stayed quiet" are different claims, and
    # only the second justifies telling a human their guardian cannot reach a machine.
    #
    # Appended rather than substituted — and every consumer was SWEPT for equality tests when
    # this landed, which caught one: `dispatch.py` matched `probe_outcome == "timeout"` exactly
    # and now uses `startswith`. Without that sweep this fix FOR false alarms would itself have
    # made a retried timeout fall through to the Automation-DENIAL branch — the worst false alarm
    # in the set, caused by the change meant to reduce them.
    if probe_outcome and osascript_attempts > 1:
        probe_outcome = f"{probe_outcome} (after {osascript_attempts} attempts)"
    second_view = ""
    if blocked:
        # The INDEPENDENT SECOND VIEW (TRDD-DFKEXO79, janitor#92): osascript's zero alone
        # cannot distinguish a denied/hung channel from a genuinely empty host — a denial
        # returning empty writes no error either. `claude agents --json` needs no session
        # and no Automation grant, so its answer discriminates. Only probed on the RARE
        # blocked path (one ~1s subprocess), never on a healthy scan. A failed probe is
        # recorded AS a failed probe — "cannot check" must never read as "checked, empty".
        try:
            import cli_agent_roster  # noqa: PLC0415 -- local, like global_state below

            rows, why = cli_agent_roster.fetch_agents()
            second_view = (
                f"probe-failed:{why}"
                if why
                else cli_agent_roster.second_view_verdict(
                    osascript_sessions=0, cli_rows_for_host=len(rows)
                )
            )
        except Exception:  # noqa: BLE001 -- the second view must never break a scan
            second_view = ""
    record_iterm_automation_state(blocked, second_view=second_view, probe_outcome=probe_outcome)
    aimaestro_cli, aimaestro_agents, aimaestro_list_ok = _aimaestro_agents()
    # The harness-exclusion inputs (TRDD-PZLVT2RN): a SUCCESSFUL list refreshes the
    # last-known agent-roots cache; a FAILED one (server down OR hiccup — we cannot
    # tell) falls back to that cache so the exclusion HOLDS instead of the daemon
    # actuating on agents it merely lost sight of. The operator override can force
    # adoption. All policy lives in harness_backend.instance_is_server_owned.
    aimaestro_override = harness_backend.server_state_override()
    if aimaestro_list_ok and aimaestro_agents:
        harness_backend.remember_agent_roots(harness_backend.agent_workdirs(aimaestro_agents))
    cached_agent_roots = (
        harness_backend.recall_agent_roots() if (aimaestro_cli and not aimaestro_list_ok) else []
    )
    linux_gui_channel = (
        terminal_trigger._resolve_linux_gui_channel(os.environ)
        if sys.platform.startswith("linux")
        else None
    )

    # TRDD-RJJGXPIK fast lane, rule (b): the transcript is per project ROOT but the pane is per
    # INSTANCE. With two live claude instances in one root, a quiet in-flight session B would
    # make idle session A (old `Retrying in …` banner still on its screen) look wedged and get
    # ESC + `resume`. So a root shared by several instances is diagnosed by the STALE lane only.
    cwd_of_pid = {pid: _cwd_of(pid) for pid, _tty, _cmd in claude}
    refused: list[str] = []
    root_of_pid = {pid: find_janitor_root(cwd, refused) for pid, cwd in cwd_of_pid.items()}
    last_scan_gaps.update(
        processes=len(claude), no_folder=sum(not cwd for cwd in cwd_of_pid.values()), refused=sorted(set(refused)),
        # `ps` never prints nothing on success, so an empty answer is a failed probe and not an idle host (TRDD-UUAS4BOM).
        # Windows has no `ps` at all: called a failure there, it would fail every ticket beat for good.
        ps_failed=sys.platform != "win32" and not ps_text.strip(),
    )
    instances_per_root = {
        r: sum(1 for other in root_of_pid.values() if other == r)
        for r in set(root_of_pid.values())
        if r
    }
    fleet: list[Instance] = []
    for pid, tty, cmd in claude:
        root = root_of_pid[pid]
        if not root:
            continue
        tr_age, trailing_enqueues, awaiting_user = transcript_activity(root, now)
        active = tr_age is not None and tr_age < ACTIVE_FRESH_S
        human_age = human_activity_age(root, now)
        human_active = human_age is not None and human_age < ACTIVE_FRESH_S
        if sweep_stale_rate_limit_s is not None and sweep_stale_rate_limit(
            root, now=now, max_age_s=sweep_stale_rate_limit_s
        ):
            # BEFORE diagnose_root, so this beat already sees the honest diagnosis.
            state.log_line(
                "daemon",
                f"session-liveness: swept stale rate-limited.flag in {root} "
                f"(older than {sweep_stale_rate_limit_s}s) — restores cron_dead over frozen",
            )
        terminal = session_liveness.resolve_terminal_for_tty(
            tty, iterm_by_tty=iterm_by_tty, tmux_by_tty=tmux_by_tty
        )
        # Tag BEFORE diagnosing (reordered by TRDD-PZLVT2RN): the diagnosis must be able
        # to see whether a live server owns this instance, and the tag is that evidence.
        tag_aimaestro_identity(terminal, agents=aimaestro_agents, cli=aimaestro_cli, root=root)
        tag_linux_gui_identity(terminal, channel=linux_gui_channel)
        server_owned = harness_backend.instance_is_server_owned(
            tagged="aimaestro_session" in terminal,
            root=root,
            cli_present=aimaestro_cli is not None,
            list_ok=aimaestro_list_ok,
            cached_roots=cached_agent_roots,
            override=aimaestro_override,
            under_agents_home=harness_backend.root_under_agents_home(root),
        )
        diagnosis, recovery, dispatch_age = diagnose_root(
            root, now=now, transcript_age=tr_age, server_owned=server_owned, terminal=terminal,
            fast_lane=fast_lane and instances_per_root[root] == 1,
        )
        fleet.append(
            Instance(
                pid=pid,
                command=cmd,
                tty=tty,
                project_root=root,
                terminal=terminal,
                diagnosis=diagnosis,
                recovery=recovery,
                dispatch_age_s=dispatch_age,
                active=active,
                transcript_age_s=tr_age,
                trailing_enqueues=trailing_enqueues,
                awaiting_user=awaiting_user,
                human_active=human_active,
                human_age_s=human_age,
            )
        )
    if blocked:
        # Only known once every instance in THIS scan has been diagnosed — see
        # `record_iterm_rescue_warranted`'s docstring for why this is a separate,
        # later patch rather than a field on the early `record_iterm_automation_state`
        # write above (TRDD-9PDH8G0W).
        record_iterm_rescue_warranted(iterm_rescue_warranted(fleet))
        # TRDD-EZ3PMQYX: same late-patch reason, different question — not "did a rescue
        # fail this beat" but "how many instances have no other channel at all", which is
        # what the run-under-tmux remedy acts on.
        record_iterm_host_exposure(iterm_only_exposure(fleet))
    return fleet


def _main() -> int:
    """Live diagnostic: print the fleet, one line per instance. Read-only."""
    import time

    fleet = gather_fleet(now=int(time.time()))
    broken = [i for i in fleet if i.recovery is not None]
    print(f"fleet: {len(fleet)} janitor-project claude instance(s), {len(broken)} need recovery\n")
    for inst in fleet:
        chan = (
            "tmux:" + inst.terminal["tmux_pane"]
            if "tmux_pane" in inst.terminal
            else "iterm:" + inst.terminal["iterm_session_id"]
            if "iterm_session_id" in inst.terminal
            else "UNREACHABLE"
        )
        age = f"{inst.dispatch_age_s // 60}m" if inst.dispatch_age_s is not None else "none"
        rec = inst.recovery or "—"
        print(f"  pid {inst.pid:>6}  {inst.diagnosis:<16} → {rec:<9} [{chan}]  dispatch {age}")
        print(f"          {inst.project_root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
