#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""Global janitor daemon — single-instance owner of machine-global auto-update tasks.

Closes GitHub issue #7. Lazy-spawned by per-session heartbeats via
lib.global_state.ensure_daemon_running(). Singleton guaranteed by exclusive
flock on daemon.flock inside the resolved global-state dir (env override ->
$XDG_STATE_HOME/janitor -> the plugin DATA dir, per global_state_dir()) —
when N sessions race to spawn, only one daemon acquires the lock; the rest
exit immediately.

Owns machine-global work that previously piled up across sessions (issue #7):
  * version-update — janitor self-update. Compares the local cache's highest
    installed version against the latest GitHub release of the
    `ai-maestro-janitor` repo declared in plugin.json; when behind, runs
    `claude plugin update ai-maestro-janitor@... --scope <auto>` for every
    settings file that mentions the plugin. On success, sets the
    reload-needed.flag (sibling to TRDD-be2efa56's daemon plumbing) so the
    next heartbeat surfaces [janitor-reload] and Claude routes that to a
    silent /reload-plugins via the cron prompt's silent-execute clause.
    Moved here from `scripts/detectors/version-update.py` per TRDD-be2efa56
    §9 follow-up — the detector now SURFACES drift lines only.

Lifecycle:
  1. Acquire the singleton flock; exit 0 if another daemon is alive.
  2. Write daemon.pid, install SIGTERM/SIGINT graceful-shutdown handlers.
  3. Loop forever:
     a. If kill-switch.flag present → graceful exit.
     b. For each task, if its last-run cadence elapsed → run it (long
        subprocess workloads tick the heartbeat periodically so other
        sessions never see the daemon as stale during legitimate work).
     c. Tick daemon.heartbeat.ts.
     d. Sleep min(60 s, next-task-due) — interruptible by signals.
  4. On exit (signal, kill-switch, fatal error): remove pid, release
     flock (the kernel would do it on death anyway, but tidy is tidy).

Read-only output: nothing on stdout (it's a daemon). All progress goes to
daemon.log inside the resolved global-state dir (see global_state_dir();
by default the plugin DATA dir) — rotated by state.rotate_log_if_big.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import FrameType
from typing import AbstractSet, Callable, Mapping, Optional

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE / "lib"))
sys.path.insert(0, str(_HERE / "oauth_rotator"))

import cache_prune as cp  # noqa: E402  # plugin-cache prune (TRDD-a6d2fdaf, Fix A)
import commit_requests  # noqa: E402  # turn-end commits the mod asks for (TRDD-HYHUEHDK)
import cross_project_issue as cpi  # noqa: E402  # file a finding on the repo it belongs to (Rule 4)
import daemon_path  # noqa: E402  # restore a usable tool PATH under launchd (TRDD-VQ4LX7ND)
import dedupe  # noqa: E402  # emit_once — S6 refused-runaway alert dedupe (TRDD-1T53EKTN)
import disk_pressure as dp  # noqa: E402  # S7 dual disk metric (TRDD-1T53EKTN)
import findings_ledger  # noqa: E402  # the ONE finding choke point (TRDD-FENWWB4E)
import fleet_inject  # noqa: E402  # A3 terminal-env recovery injector (TRDD-324223a6)
import fleet_plugin_updates as fpu  # noqa: E402  # fleet-wide PROJECT/LOCAL plugin sweep
import fleet_recovery as fr  # noqa: E402  # A2 recovery policy (TRDD-324223a6)
import fleet_restart  # noqa: E402  # raw-command channel builder reused by fleet-stop (TRDD-ME8V2YJF)
import fleet_scan  # noqa: E402  # fleet discovery + diagnosis (TRDD-324223a6)
import fleet_stop  # noqa: E402  # daemon-driven disarm/pause policy (TRDD-ME8V2YJF)

# STATIC import on purpose: `keepalive_stage` computes the daemon's transitive import
# closure by AST and stages exactly that into the DATA dir the daemon actually runs from.
# Importing the fetch here is what gets it staged; a subprocess to a path outside the
# closure silently no-ops there (measured in 3.3.25 — see fetch_and_publish's docstring).
import gh_notify_inbox  # noqa: E402  # the fleet-wide GH notification inbox (TRDD-079778RM)
import github_config_audit as gca  # noqa: E402  # fleet GitHub-config audit (TRDD-157OH2D7)
import global_state as gs  # noqa: E402
import harness_backend  # noqa: E402  # server chore-ownership probe (TRDD-PZLVT2RN B2)
import herdr_recovery  # noqa: E402  # frees usage-limit waits in Herdr terminals (TRDD-F6LC853D)
import host_pressure  # noqa: E402  # the runnable-count pressure bar (TRDD-C8SALZOO)
import launchd_keepalive as ka  # noqa: E402  # L0 OS keepalive install/uninstall (TRDD-71ABD7V7)
import memory_guard as mg  # noqa: E402  # Tier-1 OOM guard (TRDD-7100178d Pillar 4)
import notify  # noqa: E402  # human-notification channel — daemon-only (TRDD-4649ZLE0)
import pane_actuate  # noqa: E402  # THE actuator: read the pane → policy table → type → verify (TRDD-N954KWUC)
import pane_state  # noqa: E402  # one screen-state reader for a Claude Code pane (TRDD-N954KWUC)
import process_reaper  # noqa: E402  # stale janitor processes + zombie report (TRDD-5CL130XL)
import recovery_audit as ra  # noqa: E402  # F3 recovery audit log (TRDD-F3AUDLOG) — fail-open side-channel
import rules_installer as ri  # noqa: E402  # post-uninstall orphaned-rule cleanup (TRDD-H9IBY95W)
import session_liveness as sl  # noqa: E402  # diagnosis→recovery mapping (TRDD-324223a6)
import session_upkeep  # noqa: E402  # rules, settings and mirror upkeep (TRDD-HYHUEHDK)
import state  # noqa: E402
import supervisor as oauth_supervisor  # noqa: E402  # scripts/oauth_rotator/supervisor.py
import ticket_launch  # noqa: E402  # launches due support tickets as background agents (TRDD-JM1U649N); static import so keepalive_stage stages it
import user_intent  # noqa: E402  # hid_idle_seconds — the typing signal gating ALL injection (TRDD-6Q0OYYYH)
import version_update_lib as vu  # noqa: E402

# L0 OS-keepalive (TRDD-71ABD7V7): True iff this process was launched by the OS service
# manager via daemon_keepalive_entry.py (which passes --keepalive). Captured at import time —
# launchd already passes --keepalive as argv[1] and the entry sets argv before main(), so this
# is correct for the OS-spawned daemon and False for a session-spawned one.
_KEEPALIVE_INSTANCE = "--keepalive" in sys.argv

# launchd carries none of the session harness's settings.json env block (TRDD-XCJFCJUX), so
# the OS-spawned daemon must load it itself, BEFORE the interval constants below are computed
# at import time — those knobs are read once here and never again. Gated on _KEEPALIVE_INSTANCE
# so a plain import (e.g. by a test) never inhales the machine's real settings.json.
if _KEEPALIVE_INSTANCE:
    state.load_plugin_options_from_settings()


def _env_interval(var: str, default: int) -> int:
    """Cadence knob from userConfig via env. MUST NOT be a bare int(): these run at import
    time with stderr on /dev/null, so one human-shaped value (e.g. "20 min") would kill every
    spawned daemon instantly, trip the crash-loop breaker, and silently stop ALL machine-global
    services (marketplace refresh, plugin updates, OAuth keepalive). coerce_int falls back to
    the default like every other janitor entry point."""
    return state.coerce_int(state.plugin_option(var), default)


_INTERVAL_KEEPALIVE_SELF_HEAL = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_KEEPALIVE_SELF_HEAL_INTERVAL", 600
)  # 10 min — how often the OS-spawned daemon checks the cache for a newer version to
#  re-stage + exit-for-respawn. Cheap (one dir list + one filecmp); only acts on a real change.

_STALL_ESCALATE_S = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_DECLINE_STALL_ESCALATE", 3600
)  # 1 h — how long an UNCHANGED decline may persist before it is escalated to the human
#  exactly ONCE (TRDD-FB84YUGT). The decline itself is correct on every beat; what changes
#  with time is its MEANING — on beat 1 it reads "a human is mid-sentence, wait", and at
#  hour six it reads "this session has been unable to run any chore since midnight and the
#  only actor who can clear it does not know". Nothing spanned those two readings, because
#  the F9 cooldown that (correctly) suppresses the audit spam also removed the only surface
#  that could have noticed the duration. Measured 2026-08-23: a `declined_field_busy` held
#  this project silent for 10.3 h and left exactly one audit row — which was the DESIGNED
#  behaviour, not a second bug, and is why the fix here is a notification and not a detector.

# What a human can actually DO about each decline — the whole point of escalating is that
# the remedy belongs to them. Keep every entry imperative and specific: `declined_field_busy`
# as a bare outcome string told nobody anything, and its remedy is a single keystroke by a
# person who has no idea they are the blocker.
_DECLINE_REMEDY = {
    "declined_field_busy": (
        "un-submitted text the janitor did not type is sitting in that session's input "
        "field, so no cron fire can land there — submit or clear that line to unblock it"
    ),
    "own_queued_command_unsubmittable": (
        "the janitor's own queued command is in that session's input field and will not "
        "submit — press Enter in that session, or clear the line"
    ),
    "unreachable": (
        "that session has no injection channel (neither tmux nor iTerm), so recovery "
        "cannot reach it — relaunch it from a tmux or iTerm pane if it is wedged"
    ),
    "declined_unwired": (
        "its diagnosis has no recovery rung wired, so nothing will be attempted "
        "automatically"
    ),
    # TRDD-N954KWUC P3 — the policy table looked at that session's SCREEN and refused. Both
    # outcomes are decisions that typed NOTHING, so they must never spend a recovery attempt
    # (they would walk the budget toward the hard, killing rungs for a session that is fine).
    "policy_refused": (
        "that session's screen shows a state no keystroke is safe in (a pending prompt, a "
        "live turn, or a pane that could not be read) — open the pane and look at it"
    ),
    "deferred_presence": (
        "the keystroke was held because someone is at this machine's keyboard — it lands on "
        "its own once the machine goes idle; nothing to do"
    ),
    # TRDD-393Z256I — the wedged decline typed nothing and spends no attempt; this is its
    # 1 h escalation text (the FLEET-WEDGED push already fired once on the first beat).
    "declined_wedged": (
        "a turn has run with queued input for an hour: open the pane and answer any pending "
        "dialog, or let the turn finish"
    ),
    "channel_rejected": (
        "the keystroke was sent and the pane's injection channel accepted nothing — the tmux "
        "pane or iTerm session named in that project's state is probably gone; re-open it, or "
        "clear the stale terminal identity so the pane is rediscovered"
    ),
}

# TRDD-366Y1OUH — what the crash-loop give-up tells the owner, per diagnosis. DESCRIPTIVE only
# (see the why-comment at the give-up site); every formatted result must stay <= 120 chars
# (findings_ledger.MAX_MSG_CHARS), pinned by tests.
_GIVE_UP_TEXT = {
    "cron_dead": "re-arm was typed {n} times and the session never resumed; a human should look at that pane",
    "version_mismatch": (
        "reload was typed {n} times and the session still runs the old plugin version; "
        "it needs a restart"
    ),
    "retry_wedged": "{n} ESC nudges did not clear the API retry wait; a human should look at that pane",
    "dead_dry_run": (
        "automatic relaunch is off (dry run): nothing was relaunched; "
        "the claude process in that pane is gone"
    ),
    "dead": "relaunch was attempted {n} times and the session did not come back; a human should look at that pane",
}
_GIVE_UP_UNKNOWN = "recovery gave up on {diagnosis} after {n} attempts; a human should look at that pane"
# Default cadences. Each is overridable via the matching env var (the
# per-session userConfig knobs in plugin.json end up here on spawn).
# marketplace-refresh chore retired 2026-09-17: it ran `claude plugin
# marketplace update` across every registered marketplace and generated the
# file-churn that grew fseventsd to 27 GB.
_INTERVAL_VERSION_UPDATE = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_VERSION_UPDATE_INTERVAL", 21600
)  # 6 h — janitor self-update cadence. GitHub releases land at human-day
#  granularity; checking every 6 h is plenty and keeps the load light.
_INTERVAL_FLEET_PLUGINS_UPDATE = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_FLEET_PLUGINS_UPDATE_INTERVAL", 21600
)  # 6 h — fleet-wide PROJECT/LOCAL-scope plugin sweep (fleet_plugin_updates.sweep()). This is
#  the ONLY actor that ever updates a project with no live Claude session — every per-session
#  detector (local-plugins-update.py / project-plugins-update.py) only ever reaches the ONE
#  project it happens to be running in. Deliberately slower than the 1 h user-plugins-update:
#  each sweep is up to MAX_TARGETS_PER_SWEEP=60 project-scoped `claude plugin update`
#  invocations across the WHOLE fleet (not one scope on one host), so it sits at the same
#  conservative cadence as version-update/cache-prune rather than the narrower hourly sweep.
_INTERVAL_OAUTH_SUPERVISOR = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_OAUTH_SUPERVISOR_INTERVAL", 600
)  # 10 min — the opt-in OAuth-rotator governance/auto-heal task (TRDD-32acd15f
#  P2). A total no-op unless /janitor-auto-manage-oauth-on wrote the opt-in flag,
#  so this cadence is free for every non-opted-in install. When opted-in the
#  steady-state check is cheap (read the opt-in flag, stat the slots); the
#  SessionStart fast-path surfaces alert-only findings the moment a session starts.
_INTERVAL_OAUTH_TICK = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_OAUTH_TICK_INTERVAL", 60
)  # 60 s — the opt-in OAuth-rotator beat (TRDD-32acd15f), folded into the daemon
#  per TRDD-f892e109 decision 3: this REPLACES the deleted launchd agent, which ran
#  the same `tick --only-if-claude-running` every 60 s via plist `StartInterval 60`.
#  A total no-op unless the opt-in flag is set AND the real Claude binary is running
#  (the guard lives inside cmd_tick). The daemon loop ceiling is already 60 s, so
#  this is the finest cadence the loop can offer.
_INTERVAL_MEMORY_GUARD = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_MEMORY_GUARD_INTERVAL", 120
)  # 2 min — the Tier-1 OOM guard beat (TRDD-7100178d Pillar 4, Decision 1).
#  Steady state is one cheap free-memory read; the ps snapshot + kill logic only
#  runs under real memory pressure, so the cadence costs nothing when healthy.
_INTERVAL_RUNAWAY_GUARD = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_RUNAWAY_GUARD_INTERVAL", 60
)  # 60 s — the runaway-kill beat (TRDD-5G66S0HK). Fast, because the
#  condition it answers is a HOST PANIC with a ~90 s watchdog window: a
#  slower beat would find the host already dead. The beat is cheap in the
# healthy case (a few sysctl reads) and only snapshots the process table
# under real pressure. DEFAULT-OFF: the chore is a no-op unless
# CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED is set.
_INTERVAL_CACHE_PRUNE = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_CACHE_PRUNE_INTERVAL", 21600
)  # 6 h — plugin-cache prune (TRDD-a6d2fdaf, Fix A). The cache only bloats over
#  hours/days (a plugin shipping several versions/day), so a 6 h cadence reclaims
#  promptly without churn. The daemon owns it because the cache is machine-global.
_INTERVAL_SESSION_LIVENESS = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_SESSION_LIVENESS_INTERVAL", 120
)  # 2 min — the fleet-guardian beat (TRDD-324223a6, A2). A cheap ps + transcript-age
#  scan; an actual recovery only fires for a genuinely frozen / cron-dead /
#  version-mismatched instance and is bounded by a 15 min per-instance cooldown, so
#  the cadence costs ~nothing while the fleet is healthy. This is the immortality the
#  in-session cron cannot provide — it recovers the very heartbeat that died.
_INTERVAL_FLEET_STOP = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_FLEET_STOP_INTERVAL", 60
)  # 1 min — the daemon-driven fleet disarm/pause beat (TRDD-ME8V2YJF). A cheap ps +
#  transcript-age scan that no-ops unless a machine-wide disarm/pause flag is set AND
#  the opt-in (CLAUDE_PLUGIN_OPTION_FLEET_STOP_ENABLED=1) is on. A responsive cadence so
#  a global /janitor-global-disarm reaches every already-armed session within ~1 min,
#  with no human — the reach-every-session half of the self-disarm story (RQ9FIFX6).
# One fleet-wide notification fetch per GitHub poll window (TRDD-079778RM). 60 s is the
# `X-Poll-Interval` GitHub returns for `GET /notifications`, and because this is now the
# ONLY caller on the host, the account's poll rate equals this interval no matter how many
# projects are armed — which is exactly what the old per-project race could not guarantee.
_INTERVAL_GH_NOTIFY_INBOX = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_GH_NOTIFY_INBOX_INTERVAL", 60
)

_INTERVAL_TICKET_LAUNCH = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_TICKET_LAUNCH_INTERVAL", 300
)  # 5 min, the cadence the per-session ticket scheduler had (TRDD-JM1U649N)

# 6 h — the C3 last-good re-pin, on its OWN unabsorbed chore (TRDD-ZM5LZ24Y). Same cadence
# as version-update because it certifies the same thing; the point of the split is WHO runs
# it, not how often.
_INTERVAL_INTEGRITY_REPIN = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_INTEGRITY_REPIN_INTERVAL", 21600
)
# How many consecutive fires may DECLINE to certify before the daemon files a ticket. Not 1:
# a decline is normal and frequent — the newest cached version legitimately fails the F1
# provenance gate for as long as its release is unpublished, and pinning on the first
# decline would page a human for a release in flight. Three fires at 6 h is ~18 h of a pin
# that cannot advance, which is a real fault and not a slow afternoon.
_REPIN_DECLINE_TICKET_AFTER = 3

# 120 s — service an unfinished 429 recovery (TRDD-6054NY8H). A cheap stat in the common
# case (no marker, no work), and the marker only ever exists after a real rate limit.
_INTERVAL_OAUTH_RECOVERY = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_OAUTH_RECOVERY_INTERVAL", 120
)
# 10 min — the process reaper (TRDD-5CL130XL). Its own age gates start at 300 s, so a finer
# beat would only re-read the same table; DRY-RUN until CLAUDE_PLUGIN_OPTION_PROCESS_REAPER_MODE=on.
_INTERVAL_PROCESS_REAPER = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_PROCESS_REAPER_INTERVAL", 600
)
# 60 s — a frozen session costs hours, and one pass is a few `hc` reads (TRDD-F6LC853D).
_INTERVAL_HERDR_RECOVERY = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_HERDR_RECOVERY_INTERVAL", 60
)
# 60 s — the beat of the commit-request thread. A new request is served within about a second; the beat only proves to
# the mod that this daemon serves requests, and commit_requests.py documents that the mod accepts 180 s (TRDD-HYHUEHDK).
_INTERVAL_COMMIT_REQUESTS = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_COMMIT_REQUESTS_INTERVAL", 60
)
# 10 min — what every session start used to do for the whole machine (TRDD-HYHUEHDK).
_INTERVAL_SESSION_UPKEEP = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_SESSION_UPKEEP_INTERVAL", 600
)
# 15 min: one 20 s sample of process starts per beat (TRDD-JA7BSWQK).
_INTERVAL_SPAWN_WATCH = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_SPAWN_WATCH_INTERVAL", 900
)
# How long to leave a fresh recovery request to someone else. Nobody else is left: the StopFailure hook of 3.13 and older
# started a rotator of its own and the daemon gave it 120 s, while the mod (hooks/turns/register.ts, askForRecovery) only
# writes the request. Any wait here would only keep the session on the exhausted account (TRDD-HYHUEHDK).
_OAUTH_RECOVERY_GRACE_S = 0

_INTERVAL_RULES_CLEANUP = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_RULES_CLEANUP_INTERVAL", 3600
)  # 1 h — post-uninstall orphaned-rule cleanup (TRDD-H9IBY95W). Steady state is one
#  cheap check (scopes + data-dir stat); it only removes files when the janitor is
#  CONFIRMED fully uninstalled. Hourly is ample: after uninstall the daemon lingers on
#  its orphaned cache for up to ~7 days, so an hourly beat fires many times in that
#  window while the plugin's own hooks can no longer run.
_INTERVAL_GITHUB_CONFIG_AUDIT = _env_interval(
    "CLAUDE_PLUGIN_OPTION_DAEMON_GITHUB_CONFIG_AUDIT_INTERVAL", 21600
)  # 6 h — fleet-wide GitHub-config audit (TRDD-157OH2D7). READ-ONLY `gh` probes across the
#  ~13 ai-maestro plugin repos (rulesets / classic protection / workflows), writing findings
#  to a JSON the near-free per-session `fleet-github-config` detector surfaces. The daemon owns
#  it because it is fleet-scope machine-global work (issue #7 single-writer) — N sessions each
#  probing 13 repos would stampede the GitHub API. Branch rulesets change rarely, so 6 h is
#  ample; a no-op when `gh` is absent/unauthenticated.

# Loop ceiling — heartbeat tick interval upper bound. Must be << the
# staleness threshold (DEFAULT_DAEMON_STALE_SECONDS = 1800 s) so the heartbeat
# stays well within the alive window when no workload is running.
_LOOP_CEILING_SEC = 60

# Background bulk lane (oauth-rotation starvation incident, 2026-07-17). A due
# background task deferred by a busy lane — or one whose detached child is still
# running — re-checks on this beat instead of clamping the main-loop sleep to 1 s
# (which would busy-spin for the whole ~20 min of a bulk run). 5 s, not 60: the
# stamp lands at REAP time, so this beat bounds both a finished child's reap
# latency and the gap before the next queued bulk task spawns — and a lane-busy
# loop pass is just flag stats + one waitpid, so 5 s costs ~nothing.
#
# Env-tunable like every sibling cadence above. It was the ONE lane knob left
# hardcoded, and that made it unobservable from outside: a caller waiting on N
# queued bulk tasks pays this beat N times as pure latency with no way to shorten
# it, so a wait bound sized for the tasks' real work still goes red on the poll
# granularity alone (this flaked tests/test_daemon.py's 30 s two-task wait).
# max(1, …) is load-bearing: a 0 would clamp the main-loop sleep to a busy-spin
# for the whole ~20 min of a bulk run — the exact starvation this constant exists
# to prevent (oauth-rotation incident, 2026-07-17).
_BULK_RECHECK_SEC = max(
    1, _env_interval("CLAUDE_PLUGIN_OPTION_DAEMON_BULK_RECHECK_INTERVAL", 5)
)

# Per-beat foreground budget (TRDD-QJ5LP4W2) — a run of individually-legal sub-60s
# foreground bodies can still stall the loop past its interval when several land in
# one pass (measured on 8BXMNQ4T: 12 stalls in a 6h22m snapshot, median 92.7% of each
# stall window filled by foreground task bodies; the blockers are NOT single long
# bodies — one stall was 55s+15s). Half the 60s survival cadence (oauth-rotator-tick,
# fleet-stop — GLOBAL_CHORES), so a budget-exceeded beat still leaves headroom before
# the next due 60s beat instead of consuming the whole interval on foreground work.
# DESIGN DEFAULT, NOT A MEASUREMENT: no data in TRDD-QJ5LP4W2 pins 30s over e.g. 20s
# or 40s, only that some bound beats none — and it carries no advisor sign-off either
# (the advisor plugin was disabled when this was drafted; see the card's STATE block).
_FOREGROUND_BUDGET_SEC = max(
    1, _env_interval("CLAUDE_PLUGIN_OPTION_DAEMON_FOREGROUND_BUDGET_SEC", 30)
)
# Never deferred by the budget above, regardless of dispatch order — the OAuth
# survival chain (TRDD-QJ5LP4W2 §B3). Only the first two are literally the "60s
# survival beats" _build_tasks' own comment names; the other two are included by
# role (rotator supervision / recovery) rather than a measured survival dependency.
_FOREGROUND_FLOOR = frozenset(
    {"oauth-rotator-tick", "fleet-stop", "oauth-rotator-supervisor", "oauth-recovery"}
)

# Grace added on top of _WORKLOAD_TIMEOUT_SEC before the parent hard-kills a
# detached background child. The child's own _run_workload caps should end it
# first; this is the belt for a child wedged OUTSIDE a workload subprocess.
_BULK_CHILD_KILL_GRACE_SEC = 120

# Wall-clock cap on a single workload subprocess. Generous: a slow bulk update
# on a flaky network can legitimately take many minutes. Beyond this we kill
# it — a stuck workload would otherwise wedge the daemon forever.
_WORKLOAD_TIMEOUT_SEC = 1800  # 30 min

# How often to tick the heartbeat WHILE a workload is running. WHY 30 and not 10: a beat replaces two files, every
# change costs the file watchers of the machine something (janitor#419), and a daemon counts as stuck only after
# DEFAULT_DAEMON_STALE_SECONDS (1800 s) of silence, so three times fewer beats prove the same.
_WORKLOAD_HEARTBEAT_TICK_SEC = 30

# Pillar-1 subprocess retry (TRDD-7100178d Phase 4). A workload that exits
# NON-ZERO (a crash / transient failure) is retried once immediately before
# deferring to the next cadence. A None result (spawn-failure or timeout-kill) is
# NOT retried — a missing binary won't reappear on a retry and a timeout already
# consumed its full budget, so re-running would only double a long wait.
_WORKLOAD_MAX_ATTEMPTS = 2

# Pillar-1 per-task supervision. Task.run already swallows a task exception so one
# crash never kills the daemon, but a PERMANENTLY-broken task must not burn its
# cadence every tick forever. After this many CONSECUTIVE failures the task is
# quarantined: its next-due is pushed out by interval * 2**(fails - K), capped at
# _TASK_MAX_BACKOFF_SEC. A single success resets the streak (see Task.run).
# SHARED with the health watchdogs (TRDD-3GF9PSQB): the streak at which the daemon gives up
# on a task is exactly the streak at which a watchdog should SAY the task is unhealthy. Two
# copies of this number would be two definitions of "unhealthy" drifting apart silently.
_TASK_BACKOFF_AFTER_FAILS = gs.QUARANTINE_AFTER_FAILS
_TASK_MAX_BACKOFF_SEC = 3600  # 1 h ceiling so a recovered task is retried within the hour

# Patterns that prove a `claude plugin update` subprocess actually changed
# something on disk (vs. "already up to date"). Conservative: any reasonably-
# unambiguous "moved from version X to version Y" phrase. False negatives are
# tolerable (we just wait until the next plugin update to reload); false
# positives would set the reload flag spuriously and surface `[janitor-reload]`
# on no-op fires, which is noisy. The "already" guard short-circuits the
# common "already up to date" line some CLIs emit alongside an "Updated" word.
# `\b` only applies to word-based alternatives — the symbolic arrows are
# non-word chars and a leading `\b` would prevent matches in "v0.4.13 → v0.5.0"
# where the preceding char is a space (also non-word, so no boundary).
_PLUGIN_UPDATED_RX = re.compile(
    r"(?i)(?:\bupdated\s+(?:from|to)\b|→\s*v?\d|->\s*v?\d|\binstalled\s+version\s+\S+)"
)
_PLUGIN_NO_CHANGE_RX = re.compile(r"(?i)\balready\s+(?:up[-\s]?to[-\s]?date|installed)\b")


def _stdout_proves_plugin_updated(stdout: str) -> bool:
    """True iff a `claude plugin update` stdout shows a real version change.

    Designed to be conservative: it's better to miss a reload trigger
    (and wait for the next plugin update) than to fire `[janitor-reload]`
    after a no-op. The match is line-by-line so an "already up to date"
    line elsewhere in stdout doesn't suppress a real "updated to vX" line.
    """
    if not stdout:
        return False
    for ln in stdout.splitlines():
        if _PLUGIN_NO_CHANGE_RX.search(ln):
            continue
        if _PLUGIN_UPDATED_RX.search(ln):
            return True
    return False


_running = True  # flipped to False by SIGTERM/SIGINT — read by the main loop


def _on_signal(signum: int, _frame: Optional[FrameType]) -> None:
    """Graceful shutdown: ask the main loop to exit after current step."""
    global _running
    _running = False
    state.log_line("daemon", f"received signal {signum} — graceful shutdown")


import threading  # noqa: E402  # fastedit cannot edit the top import block; stdlib, placed beside its only users

import proc_scan  # noqa: E402  # same-user process size scan (TRDD-BZ3BT0NJ); beside threading, fastedit cannot edit the top import block

# Thread-local switch: the rotator-tick THREAD must never write the daemon heartbeat. The
# heartbeat is the main loop's liveness proof; if the tick thread refreshed it while the main
# loop was stuck, `_kill_wedged_daemon` could never detect the wedge (2026-10-03 incident:
# daemon stuck ~31 min in the main loop, killed only by another session's wedge check).
_thread_state = threading.local()


def _tick_heartbeat() -> None:
    if not getattr(_thread_state, "no_heartbeat", False):
        gs.write_heartbeat()


def _run_workload_once(cmd: list[str], *, timeout: int = _WORKLOAD_TIMEOUT_SEC,
                       heartbeat_tick: int = _WORKLOAD_HEARTBEAT_TICK_SEC,
                       preexec_fn: Optional[Callable[[], None]] = None,
                       env: Optional[Mapping[str, str]] = None) -> Optional[subprocess.CompletedProcess[str]]:
    """Run a subprocess ONCE to completion, ticking the daemon heartbeat periodically.

    Returns the CompletedProcess on a normal exit (whatever the returncode),
    or None on timeout / spawn failure (already logged). The periodic
    heartbeat tick is what keeps the daemon visible to per-session liveness
    checks during a long bulk-update subprocess (≈10 min).

    This is the single-attempt primitive; `_run_workload` wraps it with the
    Pillar-1 retry-on-non-zero-exit policy.

    `preexec_fn` (optional, TRDD-TY2EZ8ZH): a callable run in the forked child
    just before `exec` — for a caller that needs to renice a heavy workload to
    low CPU priority. Defaults to None, so every other caller's Popen is
    byte-identical to before. POSIX-only; harmless where unsupported (callers
    pass None there).

    `env` (optional, TRDD-PAHO6KWK): extra variables for THIS child only, merged over the
    inherited environment. None adds nothing. It lets a caller hand one subprocess a flag
    without writing os.environ, which every daemon thread shares.
    """
    short = " ".join(cmd[:3]) + ("..." if len(cmd) > 3 else "")
    try:
        proc = subprocess.Popen(  # noqa: S603 - explicit args, no shell
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            close_fds=True,
            preexec_fn=preexec_fn,
            # TRDD-5EHBPH6G: own process group. `cmd[0]` is sometimes a launcher
            # prefix (`taskpolicy -b`, `nice`, `ionice`) that FORKS the real
            # workload as ITS OWN child rather than exec-replacing itself — SIGKILL
            # on just `proc.pid` (the launcher) then leaves that real child
            # orphaned and running, still holding the inherited stdout/stderr PIPE
            # fds open, so `communicate()` never sees EOF either. `os.killpg` below
            # kills the whole group in one shot — the same fix `poll_background`'s
            # OUTER watchdog already applies for identically this reason, which is
            # exactly why only the outer 1920s cap was ever the thing actually
            # ending a wedged marketplace-refresh: this inner 1800s deadline was
            # detecting the timeout correctly but not able to stop the subprocess.
            start_new_session=True,
            # launchd's own env has no settings.json knobs (TRDD-XCJFCJUX) — merge the
            # in-memory mirror in so a child that reads CLAUDE_PLUGIN_OPTION_* sees them
            # via its own os.environ; a real env var still wins. `env` (PAHO6KWK) goes last.
            env={**os.environ, **state.plugin_options_env(), **(env or {})},
        )
    except FileNotFoundError:
        state.log_line("daemon", f"  binary not in PATH: {cmd[0]}")
        return None
    except OSError as exc:
        state.log_line("daemon", f"  spawn failed for `{short}`: {exc}")
        return None

    deadline = time.time() + timeout
    while True:
        try:
            stdout, stderr = proc.communicate(timeout=heartbeat_tick)
            _tick_heartbeat()
            rc = proc.returncode if proc.returncode is not None else -1
            return subprocess.CompletedProcess(cmd, rc, stdout or "", stderr or "")
        except subprocess.TimeoutExpired:
            _tick_heartbeat()
            if (
                time.time() > deadline
                or not _running
                or gs.kill_switch_present()
            ):
                state.log_line("daemon", f"  killing `{short}` (timeout or shutdown)")
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except Exception:  # noqa: BLE001 - pgroup may already be gone
                    with contextlib.suppress(Exception):
                        proc.kill()
                # communicate() (not wait()) is the documented reap after a
                # communicate() timeout on a PIPE child: it drains the stdout/
                # stderr pipes AND closes their fds deterministically. wait()
                # leaves the read fds open until Popen.__del__ / GC closes them,
                # so under repeated timeouts fd release would depend on GC
                # timing instead of happening here-and-now.
                try:
                    proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
                return None


def _run_workload(cmd: list[str], *, timeout: int = _WORKLOAD_TIMEOUT_SEC,
                  heartbeat_tick: int = _WORKLOAD_HEARTBEAT_TICK_SEC,
                  max_attempts: int = _WORKLOAD_MAX_ATTEMPTS,
                  preexec_fn: Optional[Callable[[], None]] = None,
                  env: Optional[Mapping[str, str]] = None) -> Optional[subprocess.CompletedProcess[str]]:
    """Run a workload with the Pillar-1 retry policy (TRDD-7100178d Phase 4).

    Calls `_run_workload_once` up to `max_attempts` times, retrying ONLY on a
    non-zero exit (a crash / transient failure). A None result (spawn-failure or
    timeout-kill) and a clean rc==0 both return immediately — a missing binary
    won't reappear on a retry and a timed-out command already spent its budget.
    The retried exit code is logged so a recurring failure is visible. Every
    caller is idempotent (re-running a marketplace refresh / plugin update / usage
    probe has no side effect beyond the intended one), so a single retry is safe.

    `timeout` is the TOTAL budget shared across every attempt, not a per-attempt
    grant (TRDD-5EHBPH6G): a retry after a slow non-zero-exit first attempt gets
    only what's LEFT of `timeout`, never a fresh full `timeout` again. Without
    this, a caller with `max_attempts=2` and a first attempt that runs most of
    `timeout` before exiting non-zero could burn close to `2 * timeout` in the
    worst case — which is exactly what the pre-fix `marketplace-refresh` did:
    daemon.log showed a retry starting ~21 min into a 30 min budget and getting a
    FRESH 1800 s allowance, so the outer `_WORKLOAD_TIMEOUT_SEC + grace` watchdog
    SIGKILLed it at ~32 min instead of the inner deadline ending it at ~30 min.

    `preexec_fn` (optional, TRDD-TY2EZ8ZH) is threaded into every attempt's
    `_run_workload_once`. Default None ⇒ unchanged behavior for every existing
    caller. `env` (optional, TRDD-PAHO6KWK) is threaded into every attempt the same way:
    extra variables for the child only, so a retry after a non-zero exit still gets them.
    """
    short = " ".join(cmd[:3]) + ("..." if len(cmd) > 3 else "")
    result: Optional[subprocess.CompletedProcess[str]] = None
    deadline = time.time() + timeout
    for attempt in range(1, max(1, max_attempts) + 1):
        # Attempt 1 always gets the FULL requested `timeout`, computed fresh — not
        # `deadline - now`, which on a small `timeout` can truncate a few
        # milliseconds of setup/scheduling overhead down to 0 via `int()` and skip
        # the attempt entirely before it ever runs. `math.ceil` (not `int`, which
        # truncates toward zero) means a retry with any real time left — even a
        # fraction of a second — still gets that whole second, never 0.
        remaining = timeout if attempt == 1 else math.ceil(deadline - time.time())
        if remaining <= 0:
            # The first attempt already spent the whole shared budget — a retry
            # with 0s left would just spawn-and-instantly-kill, wasting a process
            # launch for nothing. Stop here; `result` already holds attempt 1's
            # (non-zero) outcome.
            break
        result = _run_workload_once(cmd, timeout=remaining, heartbeat_tick=heartbeat_tick,
                                    preexec_fn=preexec_fn, env=env)
        if result is None or result.returncode == 0:
            return result
        if attempt < max_attempts:
            # 45ZUV5ZD: a retry that then succeeds returns rc=0, so the caller never sees
            # attempt 1's stderr; this line is the ONLY place its reason can be recorded.
            _why = _masked_stderr_tail((result.stderr or "").strip())
            state.log_line(
                "daemon",
                f"  `{short}` exited {result.returncode} "
                f"(attempt {attempt}/{max_attempts}) — retrying once"
                + (f"; stderr: {_why}" if _why else ""),
            )
    return result


# ---------- Tasks --------------------------------------------------------

# `task_user_plugins_update` was RETIRED here 2026-08-20 (TRDD-E39YT9G6, after
# TRDD-TIZHEPNC removed it from the absorbed set): the Claude Code harness
# self-updates installed plugins from the autoUpdate:true refreshed catalogs
# (261/261 measured), so the hourly 77-plugin `claude plugin update` sweep
# duplicated harness work — and under load its serial spawns each timed out
# until the workload cap SIGKILLed the child (2026-08-19, rc=-9 at 2184 s,
# during live memory pressure). The server deleted its copy of the same loop
# for the same reason (ai-maestro PE54D95Q AC6). The TARGETED per-plugin
# request consumer (`_consume_plugin_update_requests`) is NOT this sweep and
# stays daemon-owned.


def task_fleet_plugins_update() -> None:
    """Update every enabled PROJECT/LOCAL-scope plugin across every project on the machine.

    `task_user_plugins_update` (above) only reaches `user`/`managed`-scope installs, which are
    machine-global by construction. `local`/`project`-scope installs are per-PROJECT, and
    `claude plugin update` has no project flag — it resolves *which* project purely from the
    subprocess cwd. So every prior caller silently updated nothing for a project with no live
    Claude session open right now (measured on the host `fleet_plugin_updates.py` was written
    for: 101 local-scope install records across 79 project paths, six pinned at a version six
    minor releases behind). This task is the fleet-wide sweep that reaches those other
    projects too — the per-session detectors only ever cover the ONE project a session happens
    to be running in.

    Runs under the shared marketplace lock: `claude plugin update` mutates the same
    plugin-cache/registry state as `claude plugin marketplace update` and the user-scope sweep,
    and two concurrent updaters racing on that state is exactly the pile-up issue #7 exists to
    prevent.
    """
    with gs.marketplace_lock() as got:
        if not got:
            state.log_line(
                "daemon",
                "  fleet-plugins-update deferred (another marketplace op holds the lock)",
            )
            return
        updated_ids = fpu.sweep()
    if updated_ids:
        gs.set_reload_flag(",".join(updated_ids[:10]))
        state.log_line(
            "daemon",
            f"  fleet-plugins-update: reload-needed.flag SET ({len(updated_ids)} plugin(s) updated)",
        )
    else:
        state.log_line("daemon", "  fleet-plugins-update: no updates")


# TRDD-R8DRK3DG: every version-update line goes to its OWN sink, daemon-version-update.log.
# The name differs from the detector's project-tree `version-update.log` ON PURPOSE (the
# two live in different dirs but share a stem; one grep target per sink avoids confusion).
# daemon.log rotates within hours on a busy host, so the re-pin/C3 diagnostics scrolled
# away before anyone investigated. Silence in the dedicated log must mean "the task did
# not run": hence the disabled/deferred/no-op paths now log a terminal line too.
def _version_update_log(msg: str) -> None:
    state.log_line("daemon-version-update", msg)


def _log_swallowed(site: str, exc: Exception) -> None:
    """Log one fail-open skip as a fixed-text daemon.log line naming the exception TYPE only.

    WHY (TRDD-SWQXCIOS): a bare `pass` made every skipped beat invisible. The exception MESSAGE is
    never logged: it can hold a token or a path. `site` is always a string literal. The log call is
    guarded by the state.log_line raise set (OSError, OverflowError, RuntimeError, ValueError) and is
    never retried, so a failed log does not break the beat.
    """
    try:
        state.log_line("daemon", f"{site} skipped: {type(exc).__name__}")
    except (OSError, OverflowError, RuntimeError, ValueError):
        # WHY (TRDD-SWQXCIOS): log_line can raise these four (state.py: init_state mkdir, log_dir
        # expanduser, datetime astimezone, UnicodeEncodeError). A log of a log is never retried.
        pass


def _version_update_terminal(outcome: str, installed: str, published: str, updated: bool) -> str:
    """The one terminal line every task_version_update run writes."""
    return (
        f"version-update: done outcome={outcome} installed={installed or 'unknown'} "
        f"published={published or 'unresolved'} updated={updated}"
    )


def task_version_update() -> None:
    """Auto-update the janitor plugin itself when GitHub is ahead of the
    local cache. Moved here from `scripts/detectors/version-update.py`
    per TRDD-be2efa56 §9 follow-up — the detector now SURFACES drift
    lines only; the daemon is the single global writer that actually
    runs `claude plugin update`.

    Gated on `CLAUDE_PLUGIN_OPTION_AUTO_UPDATE_ON_NEW_RELEASE`
    (default true; the userConfig knob). When the update succeeds, the
    daemon sets the reload-needed.flag so the next heartbeat surfaces
    `[janitor-reload]` (which Claude silently routes to /reload-plugins
    via the cron-prompt clause).

    The follow-up dispatcher phase 1.65 (`_phase_daemon_restart_if_stale`)
    then SIGTERMs this daemon so the next `ensure_daemon_running()`
    spawns the new daemon from the new cache version. Full auto-roll,
    no human in the loop.

    Every run writes exactly one terminal line to daemon-version-update.log
    (TRDD-R8DRK3DG) and one pointer line to daemon.log.
    """
    outcome = "incomplete"
    new_latest, latest_published = "", ""
    updated = False
    attempt_failures: list[str] = []
    try:
        if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_AUTO_UPDATE_ON_NEW_RELEASE", True):
            outcome = "disabled"
            return

        # The daemon lives in `<cache>/<version>/scripts/daemon.py`, so its
        # parent's parent is the version dir we need to pass through.
        plugin_root = Path(__file__).resolve().parent.parent

        def _log(msg: str) -> None:
            _version_update_log(f"  {msg}")

        with gs.marketplace_lock() as got:
            if not got:
                _log("version-update deferred (another marketplace op holds the lock)")
                outcome = "deferred"
                return
            updated, new_latest, latest_published = vu.do_auto_update_if_needed(
                plugin_root, _log, update_log_path=None, on_attempt_failed=attempt_failures.append,
            )
        if updated:
            gs.set_reload_flag(f"janitor-self-update@{new_latest}")
            _version_update_log(
                f"  version-update: janitor self-updated to {new_latest}; "
                f"reload-needed.flag SET (heartbeat will emit [janitor-reload])",
            )
            # C3 (TRDD-T198DT1W): certify the freshly-installed version as the
            # last-GOOD pin so the dispatcher-stub can cross-check its manifest HMAC
            # on future fires (the malicious-replacement anchor C2's unsigned
            # manifest can't provide). We pin the NEW version's CACHE dir
            # (<cache-parent>/<new_latest>), computing the HMAC over its shipped
            # manifest with the DATA-dir key. Best-effort + FAIL-OPEN: pin_good_version
            # is a no-op when the version shipped no manifest or no key resolves, and
            # any failure just leaves the stub on its C2-only gate — never blocking.
            try:
                # resolve_cache_parent, NOT plugin_root.parent: under the staged DATA
                # closure the latter is ~/.claude/plugins/data (TRDD-ZM5LZ24Y).
                new_version_dir = vu.resolve_cache_parent(plugin_root) / new_latest
                if vu.pin_good_version(new_version_dir, new_latest):
                    _version_update_log(
                        f"  version-update: pinned last-good={new_latest} "
                        f"(C3 manifest-HMAC trust anchor written)",
                    )
            except Exception as exc:  # noqa: BLE001 — pinning must NEVER break self-update
                _version_update_log(f"  version-update: last-good pin skipped: {exc}")

        # TRDD-ZM5LZ24Y — Option A (self-healing pin). This call MUST run on
        # every fire, NOT only inside `if updated:` above: the block above only
        # certifies a version the DAEMON itself just installed. A version
        # installed by a human/agent running `claude plugin update ... --scope
        # user` (which this project's CLAUDE.md instructs on every CI pass)
        # never goes through `if updated:` at all — that was the entire bug: the
        # pin stayed frozen on whatever the daemon last self-updated to, forever.
        # `certify_newest_if_clean` re-derives the newest CACHED version itself
        # and is a no-op when it is already pinned, so this costs nothing on a
        # steady-state fire and only does work when the pin has actually drifted.
        #
        # F1 (owner-directed 2026-08-14): pass the `latest_published` tag
        # `do_auto_update_if_needed` ALREADY resolved above (its third return
        # value) so the provenance gate costs no second `gh api` call — do NOT
        # call `resolve_latest_published` again here. Empty string (unresolvable:
        # offline, no `gh`, no releases yet) makes the gate fail CLOSED inside
        # `certify_newest_if_clean` itself: the existing pin is left untouched,
        # never advanced on a fire where the release channel could not confirm it.
        try:
            # `log=` makes the DECLINE paths visible. Without it a fire that ran and
            # refused to pin is byte-indistinguishable from a fire that never ran, which
            # is exactly why TRDD-ZM5LZ24Y's soak could not be closed from the outside.
            newly_pinned = vu.certify_newest_if_clean(
                # resolve_cache_parent, NOT plugin_root.parent: from the staged DATA
                # closure the latter lists zero versions, and certify's empty-installed
                # path is its ONE silent return — the pin froze at 0.59.0 for a month
                # with fires on cadence and nothing logged (TRDD-ZM5LZ24Y, measured).
                vu.resolve_cache_parent(plugin_root), latest_published or None,
                log=lambda msg: _version_update_log(f"  version-update: {msg}"),
            )
        except Exception as exc:  # noqa: BLE001 — periodic re-pin must NEVER break the daemon
            _version_update_log(f"  version-update: periodic re-pin skipped: {exc}")
        else:
            if newly_pinned:
                _version_update_log(
                    f"  version-update: periodic re-pin certified last-good="
                    f"{newly_pinned} (C3 manifest-HMAC trust anchor refreshed)",
                )
        # TRDD-2L6723F2: an attempted update that did not advance must raise so failcount backs off.
        vu.raise_if_attempt_failed(attempt_failures)
        # Last statement of the try body. WHY: a BaseException that is not an Exception
        # (SystemExit from the post-self-update SIGTERM, KeyboardInterrupt) skips the
        # except clause but still runs finally; it must never be logged as ok.
        outcome = "ok"
    except Exception as exc:
        outcome = f"error={type(exc).__name__}"
        raise
    finally:
        state.log_line(
            "daemon", f"version-update: called outcome={outcome}, see daemon-version-update.log"
        )
        _version_update_log(
            _version_update_terminal(outcome, new_latest, latest_published, updated)
        )


def task_oauth_rotator_supervisor() -> None:
    """Governance (alert-only) for the opt-in OAuth account rotator
    (TRDD-32acd15f, P2). The daemon owns this because rotating the live
    credential (a keychain swap) is a user/global-scope mutation (scope
    invariant, issue #7) and the daemon is the always-on singleton —
    "without human, never stopping" by construction.

    A TOTAL no-op unless the opt-in flag is set, so every janitor install
    WITHOUT the rotator pays nothing here. When opted in: gather facts →
    diagnose (pure) → log the alert-only findings (too few captured slots,
    expiring setup-token, pinning env var) for the per-session detector to
    surface to the user. There is no launchd agent to heal any more — the
    60 s `oauth-rotator-tick` task (TRDD-f892e109 decision 3) replaced it.
    """
    facts = oauth_supervisor.gather_facts()
    if not facts.opt_in:
        return  # rotator not activated on this machine -> silent no-op
    findings = oauth_supervisor.diagnose(facts)

    def _log(msg: str) -> None:
        state.log_line("daemon", f"  {msg}")

    if findings:
        res = oauth_supervisor.apply(findings, log=_log)
        state.log_line(
            "daemon",
            f"  oauth-rotator-supervisor: alerts={res.alerts or '[]'}",
        )
        # Human push (TRDD-4649ZLE0): every supervisor finding is BY DEFINITION an alert
        # only a human can act on (the supervisor heals nothing), and the rotator has no
        # project session to surface into — so the daemon's channel is the ONLY route.
        # notify's content-hash dedupe + daily cap keep a persistent condition from
        # buzzing more than once.
        for f in findings:
            outcome = notify.push(
                sev="HIGH", code=f.code, project="oauth-rotator", summary=f.message,
                hint="/janitor-credential-window-audit",
            )
            _log(f"notify[{f.code}]: {outcome}")

    # F4 (TRDD-H7NVKSAX → TRDD-4649ZLE0 derived case d): the daemon context that cannot
    # READ the primary live keychain item logged "primary UNREADABLE … using the MIRROR"
    # every minute into rotator.log where nobody looks — a PERSISTENT security
    # degradation only the USER can fix (the keychain ACL re-grant). Probe it here (the
    # read ladder is bounded by safe_storage's run_security timeout + denied-latch, so
    # this cannot wedge the loop) and push it through the human channel. Dedupe makes
    # the standing condition ONE notification, not a drumbeat.
    try:
        import rotator as _rotator  # noqa: PLC0415 -- oauth_rotator sibling, lazy

        _blob, source = _rotator.read_live_blob_with_source()
        if source == "mirror":
            outcome = notify.push(
                sev="HIGH", code="OAUTH-PRIMARY-UNREADABLE", project="oauth-rotator",
                summary=(
                    "the daemon cannot read the PRIMARY live credential (keychain ACL) — "
                    "identity steering degraded to the mirror; a keychain re-grant by the "
                    "user is required"
                ),
                hint="/janitor-refresh-cc-logins",
            )
            _log(f"notify[OAUTH-PRIMARY-UNREADABLE]: {outcome}")
    # WHY (TRDD-SWQXCIOS): the keychain read (subprocess, file reads), the lazy rotator import,
    # notify.push and the log line can each raise. The probe is best-effort: log the type, go on.
    except Exception as exc:  # noqa: BLE001 -- the probe is best-effort; never break the beat
        _log_swallowed("oauth primary-unreadable probe", exc)


def _evaluate_rotator_alert(check_tick: bool = True) -> None:
    """R4 (TRDD-3OS6AXV3): raise the out-of-band desktop alarm, once per condition episode.

    WHY here and not in a heartbeat detector: after the 2026-10-03 expiry every model turn
    only printed "Login expired", so the alarm has to come from the daemon, which lives on.
    Runs on `_RotatorAlertThread`, NOT after the tick (USER ruling 2026-10-21 + review): a hung
    tick on the tick thread used to suppress its own tick-stalled alarm. `check_tick` is False
    while the ai-maestro server owns the tick (its stamp is not ours to judge).
    Fail-open: an alarm bug must never take the daemon down.
    """
    try:
        import rotator_alert  # noqa: PLC0415 - lazy, like the rotator module itself

        # WHY (TRDD-B78NJU35): rotator_alert has no logger and silently falls back to 4 h on a
        # malformed value; the fallback must leave a trace here, in daemon.log. This runs every
        # tick, so logging each time floods daemon.log (~1440 lines/day for one persistent typo,
        # what TRDD-JW8CWWNH fights): report only a value differing from the last one reported;
        # a valid value resets so a later typo is reported again. Function attribute, not a
        # module global (fastedit cannot edit module-level variables).
        bad_hours = rotator_alert.spare_stale_env_malformed()
        if bad_hours != getattr(_evaluate_rotator_alert, "last_bad_hours", None):
            _evaluate_rotator_alert.last_bad_hours = bad_hours  # type: ignore[attr-defined]
            if bad_hours is not None:
                state.log_line(
                    "daemon",
                    f"rotator-alert: ROTATOR_SPARE_STALE_AFTER_H={bad_hours[:32]!r} is not a number; using 4 h",
                )
        rot = oauth_supervisor._rotator_module()
        rotator_alert.evaluate(
            oauth_supervisor._rotator_root(),
            now=time.time(),
            claude_running=rot is not None and rot.claude_running(),
            check_tick=check_tick,
        )
    except Exception as exc:  # noqa: BLE001 - see docstring
        state.log_line("daemon", f"rotator-alert: evaluation failed: {exc}")


def task_oauth_rotator_beat() -> None:
    """The SCHEDULED `oauth-rotator-tick`: the tick only.

    The R4 out-of-band alarm is NOT here any more: it runs on `_RotatorAlertThread`, so a tick
    that hangs cannot suppress its own tick-stalled alarm. Kept apart from
    `task_oauth_rotator_tick` as the scheduled entry point (the tick thread runs it through
    `Task.run()`)."""
    task_oauth_rotator_tick()


_RC_STDERR_TAIL_CHARS = 300
# TRDD-JY0OBQZ4: a rotator tick (subprocess + ESC pass) at or above this many seconds gets one extra
# "rotator tick slow:" daemon.log line; 3-6% of ticks ran 30 s+ and the cause was never logged.
_SLOW_ROTATOR_TICK_S = 30
_TOKEN_RE = re.compile(r"sk-ant-\S+")


def _log_rotator_tick_result(result: Optional[subprocess.CompletedProcess[str]]) -> None:
    """Log an ABNORMAL rotator tick in daemon.log: rc != 0 or non-empty stderr (TRDD-HSRERK5S).

    WHY: daemon.log used to show only "done in Ns" for the tick, so a failing tick left no
    cause anywhere. A clean tick writes nothing: the scheduler already logs "starting" and
    "done in Ns" every minute. Stderr goes through `_masked_stderr_tail` (e-mail addresses,
    sk-ant- tokens, control chars and brackets masked BEFORE the cut). No latch change on
    purpose: a hung `security` prompt also uses ~0 CPU, so "starved" cannot be told apart
    from it. None (timeout / spawn failure) is already logged by `_run_workload`.

    Never raises: it runs right before the rotation-ESC pass in `task_oauth_rotator_tick`, and
    a bad byte, unwritable log dir or full disk must not skip that pass (same rule as
    `_evaluate_rotator_alert`).
    """
    try:
        if result is None:
            return
        err = (result.stderr or "").strip()
        if result.returncode == 0 and not err:
            return
        state.log_line("daemon", f"rotator tick rc={result.returncode} stderr: {_masked_stderr_tail(err)}")
    except Exception as exc:  # noqa: BLE001 - see docstring
        try:
            state.log_line("daemon", f"rotator tick result not logged: {type(exc).__name__}")
        # WHY (TRDD-SWQXCIOS): this fallback line is a log of a log and can fail the same ways as
        # the line above. The failure is logged by type through _log_swallowed; the tick and the
        # rotation-ESC pass after it must go on, so nothing here may propagate.
        except Exception as log_exc:  # noqa: BLE001 -- a log fault must never break the rotator tick
            _log_swallowed("rotator tick result", log_exc)


def _masked_stderr_tail(err: str) -> str:
    """Sanitized, masked, line-boundary tail of a child's stderr for ONE log line.

    Masking runs BEFORE the cut: cutting first can slice into a token so its remainder no
    longer starts with `sk-ant-` and escapes the mask. The 300-char cut used to land
    mid-line (9 of 39 logged records began with a fragment such as "icate"), so when
    something was cut and the slice holds a newline, drop the partial first line and mark
    the elision with "...". A single very long line has no boundary to cut at: keep the
    character cut, still marked.
    """
    masked = _TOKEN_RE.sub("sk-ant-⟨redacted⟩", state.sanitize_for_drift_line(err))
    tail = masked[-_RC_STDERR_TAIL_CHARS:]
    if len(masked) > _RC_STDERR_TAIL_CHARS:
        if "\n" in tail:
            tail = tail.split("\n", 1)[1]
        tail = "..." + tail
    return tail


def task_oauth_rotator_tick() -> None:
    """60 s OAuth-rotator beat (TRDD-32acd15f), folded into the daemon per
    TRDD-f892e109 decision 3 — this REPLACES the deleted launchd agent.

    No-op unless the opt-in flag is set; the `--only-if-claude-running` guard
    inside `cmd_tick` makes it a further no-op when the real Claude binary is
    not up. Runs `rotator.py` as a TIMED SUBPROCESS (not in-process) so a hung
    keychain or `/api/oauth/usage` call cannot wedge the daemon main loop —
    `_run_workload` kills it past the timeout. The daemon auto-rolls
    (dispatcher-stub re-execs the latest cached version), so
    `_HERE/oauth_rotator/rotator.py` is always the current rotator and no
    separate auto-roll stub is needed.

    SINGLE-WRITER (audit §3.4): the rotator SUBPROCESS self-locks via
    `gs.oauth_rotator_lock()` inside `rotator.py main()` (skip-if-held), so the
    daemon's tick and a human's manual `rotator.py tick`/`switch`/`migrate-slots`
    contend on the SAME machine-wide flock and can never race state.json + the live
    keychain. The lock lives in the subprocess, NOT here: a daemon-side lock would
    only block the daemon's OWN subprocess (the manual run never checks it), so it
    could not prevent the daemon-vs-manual race. The daemon is already a singleton,
    so there is no daemon-vs-daemon race for a wrapper lock to guard anyway.

    TRDD-GXXKAGY6: when this run was SCHEDULED by a wedge trigger (`_RotatorTickThread` marks
    `_thread_state.wedge_tick` around `task.run()`), the rotator subprocess gets
    `JANITOR_ROTATOR_WEDGE_TICK=1` in its OWN env (`_run_workload(env=...)`), never in os.environ,
    which every daemon thread shares (TRDD-PAHO6KWK). cmd_auto then treats the live 429 as already
    debounced (see rotator.wedge_tick_requested for the heuristic). A beat-scheduled run leaves it
    unset, so the ordinary path is byte-identical.
    """
    if not oauth_supervisor.opt_in_present():
        return  # rotator not activated on this machine -> silent no-op
    rotator_py = _HERE / "oauth_rotator" / "rotator.py"
    # TRDD-ZKXQXHBI added a bounded daemon-tick read of the PRIMARY live item (`security -w`)
    # behind its own latch, but its precondition — probing that read from the daemon's
    # LaunchAgent context — was NEVER run, and a wrong guess is a keychain prompt storm.
    # Owner decision pending (2026-10-03), so the default is the previous safe behaviour:
    # FIX B2 (TRDD-K3WQ7XM9) marks the tick HEADLESS and the rotator never reads the primary
    # (it works from the -livebak mirror). JANITOR_ROTATOR_DAEMON_PRIMARY_READ=1 opts in to the
    # ZKXQXHBI read. Session-context reads are untouched (they never set HEADLESS).
    if os.environ.get("JANITOR_ROTATOR_DAEMON_PRIMARY_READ", "").strip() != "1":
        os.environ["JANITOR_ROTATOR_HEADLESS"] = "1"
    # TRDD-PAHO6KWK: the wedge flag rides ONLY in the rotator subprocess's own env. os.environ
    # is shared by every daemon thread, so writing it there leaked the flag into other threads'
    # subprocesses and mutated the environment under concurrent forks.
    wedge_env = {"JANITOR_ROTATOR_WEDGE_TICK": "1"} if getattr(_thread_state, "wedge_tick", False) else None
    # TRDD-JY0OBQZ4: time both phases so a >= 30 s tick can be attributed to the subprocess or
    # to the ESC pass. A fast tick logs nothing extra.
    started = time.monotonic()
    tick_result = _run_workload(
        [sys.executable, str(rotator_py), "tick", "--only-if-claude-running"],
        timeout=120,
        env=wedge_env,
    )
    subprocess_s = time.monotonic() - started
    after_subprocess = time.monotonic()
    try:
        _log_rotator_tick_result(tick_result)
        _rotation_esc_after_tick()
    finally:
        # try/finally on purpose: the fleet-scan failure path returns early, and the slow line
        # must still be written on every path after the subprocess phase.
        _log_slow_rotator_tick(tick_result, subprocess_s, time.monotonic() - after_subprocess)


def _log_slow_rotator_tick(
    result: Optional[subprocess.CompletedProcess[str]], subprocess_s: float, esc_s: float
) -> None:
    """Log ONE daemon.log line when a rotator tick took >= _SLOW_ROTATOR_TICK_S (TRDD-JY0OBQZ4).

    WHY: the scheduler's "done in Ns" shows a slow tick but not which phase or what the host
    load was, so the "tick under 30 s at high load" acceptance could not be judged. Never
    raises (same rule as `_log_rotator_tick_result`): it runs in a finally block.
    """
    try:
        if subprocess_s + esc_s < _SLOW_ROTATOR_TICK_S:
            return
        try:
            load = " ".join(f"{v:.2f}" for v in os.getloadavg())
        except (OSError, AttributeError):  # no getloadavg on Windows / unsupported platform
            load = "n/a"
        rc = "timeout" if result is None else str(result.returncode)
        state.log_line(
            "daemon",
            f"rotator tick slow: subprocess {int(subprocess_s)}s, esc-pass {int(esc_s)}s, rc={rc}, load {load}",
        )
    # WHY (TRDD-SWQXCIOS): state.log_line raises OSError, RuntimeError or ValueError. This function runs
    # in a finally block, so the catch stays broad: a narrower one would let another type escape the tick.
    except Exception as exc:  # noqa: BLE001 -- a logging error must never crash the tick
        _log_swallowed("rotator slow-tick line", exc)


def _rotation_esc_after_tick() -> None:
    """Rotation-ESC pass of the 60 s rotator tick (split out so the tick can time it)."""
    # TRDD-NACCL0CB, second incident 2026-09-02 21:41-21:47: the rotator switched at 21:41:03
    # and the wall landed on the panes between the 21:43 and 21:45 liveness beats; the ESC
    # fired at 21:45:05 — correct, but the owner had seen the red line for ~2 minutes and had
    # rotated by hand again. The rotation-ESC pass therefore also runs from THIS 60 s tick
    # while a rotation is fresh (the per-pane, per-epoch dedupe makes the two callers safe
    # together), so a wedge that appears after the switch waits at most one tick, not one
    # liveness beat. Fail-open: a fleet-scan error must never take the rotator tick down.
    now = int(time.time())
    if gs.rotation_succeeded_within(_ROTATION_WAKE_WINDOW_S, now=now):
        try:
            fleet = fleet_scan.gather_fleet(now=now)
        except Exception as exc:  # noqa: BLE001 - a scan error must never kill the tick
            state.log_line("daemon", f"rotation-esc: fleet scan failed on the rotator tick: {exc}")
            return
        _rotation_esc_pass(
            fleet, now, fire=state.is_truthy_env("CLAUDE_PLUGIN_OPTION_FLEET_RECOVERY_ENABLED", True)
        )


def task_memory_guard() -> None:
    """Tier-1 OOM guard (TRDD-7100178d Pillar 4, Decision 1 — user-signed 2026-05-31).

    Each beat: read free memory (one cheap syscall-ish probe). Only under real
    pressure does it snapshot the process table TO A FILE (the no-self-match
    discipline; the file is also the forensic record), select the single
    largest-RSS janitor-owned RUNAWAY via the pure Tier-1 truth table
    (signature allowlist + protected pids + claude-session rejection + runaway
    age gate), and SIGTERM->SIGKILL it. At most ONE kill per beat — pressure is
    re-evaluated next beat, so a misread can never cascade.

    Tier 2 (kill the biggest non-interactive process at critical pressure) is
    NOT implemented — per Decision 1 it stays off the table without a fresh
    user sign-off; there is deliberately no code path or enabling flag for it.

    Every kill is logged LOUDLY with the full command line, RSS, age, and the
    free-memory reading that triggered it.
    """
    if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_MEMORY_GUARD_ENABLED", True):
        return
    min_free_mb = state.coerce_int(
        state.plugin_option("CLAUDE_PLUGIN_OPTION_MEMORY_GUARD_MIN_FREE_MB"),
        mg.DEFAULT_MIN_FREE_MB,
    )
    free_mb = mg.free_memory_mb()
    if free_mb is None or free_mb >= min_free_mb:
        return  # unknown reading = NO-OP (never kill on missing data); healthy = done
    state.log_line(
        "daemon",
        f"memory-guard: free {free_mb}MB < {min_free_mb}MB floor — scanning for a runaway",
    )
    snapshot = gs.global_state_dir() / "memory-guard.ps-snapshot.txt"
    rows = mg.snapshot_processes(str(snapshot))
    protected = frozenset({os.getpid(), os.getppid()})
    min_age = state.coerce_int(
        state.plugin_option("CLAUDE_PLUGIN_OPTION_MEMORY_GUARD_RUNAWAY_ETIME_S"),
        mg.DEFAULT_RUNAWAY_ETIME_S,
    )
    victim = mg.select_victim(rows, protected_pids=protected, min_etime_s=min_age)
    if victim is None:
        state.log_line(
            "daemon",
            "memory-guard: pressure but NO Tier-1 candidate (only janitor-owned "
            "runaways are killable) — standing down; snapshot kept at "
            f"{snapshot}",
        )
        # S6 (TRDD-1T53EKTN): standing down must not mean SILENCE about a giant we
        # rightly won't kill — the 39 GB fseventsd grew unnoticed exactly here. The
        # alert carries the S7 dual disk metric so a human can judge whether "low
        # disk" is real or purgeable-covered. It is logged on EVERY run of this
        # branch: it used to be deduplicated by a key of program path plus threshold
        # that was never forgotten, so a program that alerted once was silent for
        # ever (39 programs by 2026-10-05, TRDD-BZ3BT0NJ). The branch runs only when
        # free memory is under the floor and nothing is killable, at most once per
        # run of the task, so logging every time costs at most a few dozen lines a
        # day (measured: 32 on the busiest day). The name carries no arguments
        # because a command line can hold secrets and the line is now written on
        # every run.
        alert_rss_kb = state.coerce_int(
            state.plugin_option("CLAUDE_PLUGIN_OPTION_MEMORY_GUARD_ALERT_RSS_KB"),
            mg.DEFAULT_ALERT_RSS_KB,
        )
        if alert_rss_kb > 0:
            hog = mg.select_refused_alert(
                rows, protected_pids=protected, min_etime_s=min_age, min_rss_kb=alert_rss_kb
            )
            if hog is not None:
                parts = hog.command.split()
                name = proc_scan.label_from_argv(os.path.basename(parts[0]), parts) if parts else "?"
                state.log_line(
                    "daemon",
                    "memory-guard ALERT: memory is low and the largest process above "
                    "the alert bar is one the guard will not kill: "
                    f"pid={hog.pid} {name} rss={hog.rss_kb // 1024}MB age={hog.etime_s}s. "
                    "The never-kill invariant holds (not janitor-owned); a human "
                    f"decides. Disk: {dp.disk_pressure().label}. "
                    f"Free memory was {free_mb}MB; snapshot: {snapshot}",
                )
        return
    killed = mg.kill_process(victim.pid)
    state.log_line(
        "daemon",
        f"memory-guard: {'KILLED' if killed else 'KILL FAILED for'} runaway "
        f"pid={victim.pid} rss={victim.rss_kb}KB age={victim.etime_s}s "
        f"cmd={victim.command!r} (free was {free_mb}MB; snapshot: {snapshot})",
    )


def task_runaway_guard() -> None:
    """The runaway-kill beat (TRDD-5G66S0HK) — DEFAULT-OFF.

    Each beat: read the host's pressure (free memory AND swap AND
    compressor — the free-memory probe alone cannot see the condition
    that panicked this box on 2026-10-20). Only under REAL pressure does
    it snapshot the process table, select AT MOST ONE victim by the full
    truth table (attribution by the Claude ENVIRONMENT signal, which
    survives reparenting, PLUS a positive shape allowlist PLUS the age
    gate PLUS the protected-pid set PLUS the never-kill-an-interactive-
    session rule), and SIGTERM->SIGKILL it.

    THE OPT-IN SWITCH IS ITS OWN, and it must be. This is a NEW kill
    authority, and the janitor's Decision 1 reserved exactly this tier
    for a fresh user sign-off. It cannot be a clause inside
    `memory-guard`, which is default-ON and whose Tier-1 truth table is
    unit-tested under a user-signed contract: two kill authorities with
    disjoint protected-pid sets can race, and a brand-new authority
    cannot be default-off inside a default-on chore. The owner's sign-off
    is this card (2026-10-20); the SWITCH is how it is exercised.

    EVERY KILL IS BROADCAST. The daemon writes ONE record into the
    machine-wide global-state dir in the `rotator-alert.json` shape, and
    `dispatch.py` surfaces ONE descriptive drift line per session on its
    next heartbeat fire. The payload is HOST-LEVEL and identical for
    every project — a pid, the process's BASE NAME, its RSS, its age and
    the pressure readings — and never a project path, a project name or
    a command line that carries one (TRDD-X92VBFNF).

    THE FULL COMMAND LINE goes only to the daemon's own log and to the
    affected project's findings ledger, and the log line is written with
    the CONSEQUENCE first so the ledger's 120-char cap truncates the least
    important tail.
    """
    if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED", False):
        return
    try:
        import runaway_alert as ral  # noqa: PLC0415 - lazy: only this chore needs it
        import runaway_guard as rg  # noqa: PLC0415 - lazy: only this chore needs it
    except Exception:  # noqa: BLE001 - a missing module must not break the daemon
        return

    min_free_mb = state.coerce_int(
        state.plugin_option("CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_MIN_FREE_MB"),
        rg.DEFAULT_MIN_FREE_MB,
    )
    # The swap bar is a RATIO of the swapfile's own total, not an
    # absolute number of megabytes. MEASURED on the owner's host: the
    # swapfile is 8192 MB with 6715 MB used — 82% — and that figure was
    # STABLE across a minute of sampling on a day the host was entirely
    # healthy, because macOS keeps a swapfile full once it has grown.
    # An absolute bar is crossed by this host's NORMAL operating point,
    # which would leave the guard permanently critical and killing a
    # process every minute. The ratio is the honest unit.
    swap_pct_bar = state.coerce_int(
        state.plugin_option("CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_SWAP_PCT"),
        rg.DEFAULT_SWAP_PCT,
    )
    swapfiles = state.coerce_int(
        state.plugin_option("CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_SWAPFILES"),
        rg.DEFAULT_SWAPFILES,
    )
    compressor_pct = state.coerce_int(
        state.plugin_option("CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_COMPRESSOR_PCT"),
        rg.DEFAULT_COMPRESSOR_PCT,
    )
    min_age = state.coerce_int(
        state.plugin_option("CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_RUNAWAY_ETIME_S"),
        rg.DEFAULT_RUNAWAY_ETIME_S,
    )

    pressure = rg.host_pressure(
        min_free_mb=min_free_mb,
        swap_pct_bar=swap_pct_bar,
        swapfiles=swapfiles,
        compressor_pct=compressor_pct,
    )
    if pressure.state != "critical":
        # Healthy or merely elevated: log the elevated case once so a
        # host that is trending toward the panic is visible, and do
        # NOTHING else. Never kill on missing data, and never kill
        # because the host is a bit busy.
        if pressure.state == "elevated":
            state.log_line(
                "daemon",
                f"runaway-guard: host ELEVATED ({pressure.readings()}) — "
                "no kill; thresholds are "
                f"free<{min_free_mb}MB swap>={swap_pct_bar}% of file "
                f"swapfiles>={swapfiles} compressor>={compressor_pct}%",
            )
        return

    state.log_line(
        "daemon",
        f"runaway-guard: host CRITICAL ({pressure.readings()}) — scanning "
        "for a runaway attributable to Claude Code",
    )
    root = gs.global_state_dir()
    snapshot = root / "runaway-guard.ps-snapshot.txt"
    ancestry_snapshot = root / "runaway-guard.ps-ancestry.txt"
    rows = rg.snapshot_processes(str(snapshot))
    ancestry = rg.snapshot_ancestry(str(ancestry_snapshot))
    protected = frozenset({os.getpid(), os.getppid()})

    victim = rg.select_victim(
        rows,
        protected_pids=protected,
        min_etime_s=min_age,
        ancestry=ancestry,
    )
    if victim is None:
        state.log_line(
            "daemon",
            "runaway-guard: pressure but NO candidate (nothing on the host is "
            "both attributable to Claude Code and on the runaway-shape "
            f"allowlist) — standing down; snapshot kept at {snapshot}",
        )
        # Standing down must not mean SILENCE about a giant the guard
        # rightly will not kill — that is the 39-GB-fseventsd class.
        alert_rss_kb = state.coerce_int(
            state.plugin_option("CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ALERT_RSS_KB"),
            rg.DEFAULT_ALERT_RSS_KB,
        )
        if alert_rss_kb > 0:
            # WHY the reason token is in the line: a guard that refuses
            # EVERYTHING (e.g. a persistently failing `ps` -> owner-probe-failed)
            # is otherwise indistinguishable in the daemon log from one that
            # rightly refuses non-Claude processes; the token makes it visible.
            found = rg.select_refused_alert_with_reason(
                # NO `min_etime_s` HERE: the alert path is REPORT-ONLY — it
                # has no kill surface, so the age floor that bounds the kill
                # surface has nothing to bound on this path (TRDD-ZIKYQQY0
                # A-1, item 12). The floor used to silence the alert about a
                # 9 GB process that was TEN SECONDS old.
                rows, protected_pids=protected,
                min_rss_kb=alert_rss_kb,
            )
            if found is not None:
                hog, refusal = found
                state.log_line(
                    "daemon",
                    "runaway-guard ALERT: the host is under pressure and the "
                    "largest process above the alert bar is one the guard will "
                    f"not kill (reason={refusal}): pid={hog.pid} "
                    f"{rg.base_name(hog.command)} "
                    f"rss={hog.rss_kb // 1024}MB age={hog.etime_s}s. The "
                    "never-kill invariant holds; a human decides. "
                    f"Pressure was {pressure.readings()}.",
                )
        return

    killed = rg.kill_process(victim.pid)
    name = rg.base_name(victim.command)
    reason = "host pressure critical"
    # THE FULL COMMAND LINE goes here and NOWHERE ELSE that a session
    # reads. The broadcast copy below carries the BASE NAME only.
    state.log_line(
        "daemon",
        f"runaway-guard: {'KILLED' if killed else 'KILL FAILED for'} runaway "
        f"pid={victim.pid} {name} rss={victim.rss_kb // 1024}MB "
        f"age={victim.etime_s}s cmd={victim.command!r} "
        f"(pressure was {pressure.readings()}; snapshot: {snapshot})",
    )
    if not killed:
        return

    # THE BROADCAST: one record, host-level, base name only.
    try:
        ral.record_kill(
            root,
            ral.kill_record(
                pid=victim.pid,
                name=name,
                rss_mb=victim.rss_kb // 1024,
                age_s=victim.etime_s,
                reason=reason,
                readings=pressure.readings(),
            ),
        )
    except Exception:  # noqa: BLE001 - a broadcast failure must not undo the kill
        state.log_line("daemon", "runaway-guard: could not write the kill broadcast")

    # AND the affected project's own ledger, for the audit trail. The
    # AND the janitor's own ledger, for the audit trail. The consequence leads
    # so the 120-char cap truncates the least important tail.
    #
    # A-2 (TRDD-ZIKYQQY0) IS GONE, AND IT IS NOT DROPPED — IT IS REWORKED
    # LATER. The adversarial review's strongest objection was correct: the
    # victim's project directory was read from the KILLED PROCESS's OWN
    # environment, AFTER the process was killed. A terminated pid is gone from
    # the process table, or is an unreaped zombie with an empty argv, so the
    # read ALWAYS returned None in production — the feature was a no-op that
    # its own test mocked into working (the test stubbed the environment
    # reader for a pid that was never killed, so it asserted the plumbing and
    # not the behaviour).
    #
    # So there is NO `project_dir` here: the call goes back to the pre-A-2
    # shape and the entry lands in the janitor's own ledger — the guaranteed
    # writable one. The daemon's own log line still carries the full command
    # line, so the audit trail exists either way.
    #
    # A-2 STAYS AN OPEN FINDING on TRDD-ZIKYQQY0, to be reworked on its own
    # with the environment captured BEFORE the kill. It is not dropped.
    try:
        findings_ledger.record(
            sev="HIGH",
            code="RUNAWAY-KILLED",
            src="runaway-guard",
            msg=(
                f"killed runaway pid {victim.pid} {name} "
                f"(rss {victim.rss_kb // 1024}MB, age {victim.etime_s}s) "
                f"— {reason} ({pressure.readings()})"
            ),
            ref=str(victim.pid),
            # A-3 (TRDD-ZIKYQQY0): NOT `actor="human"`. That marker means "a
            # remedy an agent structurally cannot perform — surface it to your
            # human and move on" (TRDD-KU3ERYFX, janitor#234), and it makes the
            # delivery line read "HUMAN-ONLY — surface this to your human and
            # move on; do not re-evaluate or attempt this yourself". A kill the
            # janitor ALREADY performed is neither human-only nor a directive:
            # there is nothing to attempt and nothing to re-evaluate, so the
            # directive is a lie about a finding whose content is "I did it".
            # The field is DROPPED, which leaves the ledger's default actor
            # ("agent") — the accurate reading: the janitor acted, and this is
            # the record that it did. The severity stays HIGH, which is in
            # NEVER_SUPPRESSED_SEVERITIES, so a project's own .janitor.toml
            # cannot silence the entry either way.
        )
    except Exception:  # noqa: BLE001 - a ledger failure must never break the daemon
        state.log_line("daemon", "runaway-guard: could not record the kill in the ledger")


def task_process_reaper() -> None:
    """End stale janitor script processes and report zombies (TRDD-5CL130XL, owner order 2026-12-20).

    All decisions and guards live in lib/process_reaper.py (pure planner + guarded executor).
    DRY-RUN by default: it logs what it would end until CLAUDE_PLUGIN_OPTION_PROCESS_REAPER_MODE=on;
    the machine-wide kill switch forces it off. Never raises (run_once logs any fault).
    """
    process_reaper.run_once()


def task_herdr_recovery() -> None:
    """Free Claude Code sessions frozen on a usage-limit wait in Herdr terminals (TRDD-F6LC853D).

    All decisions and guards live in lib/herdr_recovery.py. REPORT-only by default: it logs what it would
    do until CLAUDE_PLUGIN_OPTION_HERDR_RECOVERY_MODE=on; the machine-wide kill switch forces it off.
    Never raises (run_once logs any fault).
    """
    herdr_recovery.run_once()


def task_spawn_watch() -> None:
    """Sample process starts for 20 s and tell the culprit of a storm (TRDD-JA7BSWQK, owner order 2026-12-24).

    All decisions live in lib/spawn_watch.py. It only observes and tells; it never ends a process.
    """
    import spawn_watch  # noqa: PLC0415 -- needed once in 15 min, and only when the chore is on

    spawn_watch.run_once(stop=lambda: not _running or gs.kill_switch_present())


def _plugins_cache_root() -> Path:
    """Resolve `<config>/plugins/cache` — the parent of every marketplace's
    cached plugins. The daemon itself lives inside this tree
    (`<cache>/<mkt>/<plugin>/<ver>/scripts/daemon.py`), so walk up to the `cache`
    dir whose parent is `plugins`; fall back to the HOME/CLAUDE_CONFIG_DIR path."""
    for p in _HERE.parents:
        if p.name == "cache" and p.parent.name == "plugins":
            return p
    cfg = os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(cfg) / "plugins" / "cache"


def task_cache_prune() -> None:
    """Prune stale plugin-cache version dirs (TRDD-a6d2fdaf, Fix A).

    The cache `~/.claude/plugins/cache/<mkt>/<plugin>/<version>/` grows without
    bound: a fast-publishing plugin (CPV ships several versions a DAY) leaves
    dozens of stale version dirs, and Claude Code's ~7-day GC keeps them all
    because they are each 'recent' — on this machine CPV alone reached 49 cached
    versions and the cache hit 4.5 GB. The daemon owns this because the cache is
    machine-global (scope invariant, issue #7).

    Cardinal safety: NEVER prune a version a LIVE session might still have loaded.
    Per plugin we keep {pinned ∪ newest-N}; of the rest, a version is removed only
    when its dir mtime predates the cutoff — and the cutoff is pulled back behind
    the OLDEST live `claude` session's start (+ a margin), so a long unattended
    fleet session (the very thing the janitor protects) never has the version it
    loaded deleted out from under it. A cache dir is regeneratable (re-downloaded
    on demand), so the delete is safe and reversible-by-redownload.
    """
    if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_CACHE_PRUNE_ENABLED", True):
        return
    cache_root = _plugins_cache_root()
    if not cache_root.is_dir():
        return
    keep_recent = state.coerce_int(
        state.plugin_option("CLAUDE_PLUGIN_OPTION_CACHE_PRUNE_KEEP_RECENT"), 5
    )
    min_age_days = state.coerce_int(
        state.plugin_option("CLAUDE_PLUGIN_OPTION_CACHE_PRUNE_MIN_AGE_DAYS"), 7
    )
    margin_hours = state.coerce_int(
        state.plugin_option("CLAUDE_PLUGIN_OPTION_CACHE_PRUNE_SESSION_MARGIN_HOURS"), 24
    )
    now = int(time.time())

    # Snapshot ps TO A FILE (no-self-match discipline) and find the oldest live
    # claude session; the cutoff is pulled back behind it so its loaded version
    # is protected.
    snapshot = gs.global_state_dir() / "cache-prune.ps-snapshot.txt"
    rows = mg.snapshot_processes(str(snapshot))
    sessions = [(r.command, r.etime_s) for r in rows]
    oldest_start = cp.oldest_claude_session_start(sessions, now)
    cutoff = cp.prune_cutoff(
        now=now,
        min_age_s=min_age_days * 86400,
        oldest_session_start=oldest_start,
        session_margin_s=margin_hours * 3600,
    )

    installed: dict = {}
    ip_path = cache_root.parent / "installed_plugins.json"
    try:
        installed = json.loads(ip_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        installed = {}  # no pin info → keep_recent still protects the current version

    plans = cp.plan_cache_prune(
        cache_root, installed, keep_recent=keep_recent, cutoff_epoch=cutoff, now=now
    )
    if not plans:
        return
    removed, failed = cp.apply_prune_plan(plans)
    if not removed and not failed:
        return
    sess_note = (
        f"oldest live session ~{(now - oldest_start) // 3600}h old"
        if oldest_start is not None
        else "no live session"
    )
    state.log_line(
        "daemon",
        f"cache-prune: removed {len(removed)} stale version dir(s) across "
        f"{len(plans)} plugin(s) (kept pinned + newest {keep_recent}; cutoff "
        f"{(now - cutoff) // 86400}d back; {sess_note})"
        + (f"; {len(failed)} delete(s) FAILED" if failed else ""),
    )
    for rel in removed[:20]:  # cap the log; the count above is the full total
        state.log_line("daemon", f"  cache-prune removed: {rel}")


# Consecutive blinded HID reads seen by the daemon beat. Module-level because the daemon is a
# long-lived process, so the streak survives across beats the way it must to mean anything.
_hid_blind_streak = 0
_HID_BLIND_LOG_EVERY = 10  # ~10 min at the 60 s beat


def _record_hid_probe_verdict(hid: float | None) -> None:
    """Record PASSIVELY whether the HID probe could be read this beat (TRDD-D2DD5GO8).

    The problem this solves is observability, not safety. The injection gate already defers on
    a blinded probe, but it only ever LOOKS at the probe when an injection is pending — so on a
    host where nothing is being injected, "is the probe healthy here?" has no answer, and the
    card's acceptance ("injection never lands while keys are being pressed, even at loadavg
    200") is unfalsifiable: you cannot distinguish a gate that works from a gate that never ran.

    The two obvious alternatives were both worse. Lowering the streak threshold would
    manufacture a firing rather than observe one, which is fabricating evidence. Waiting longer
    is the unfalsifiable hold TRDD-UQW5IOAE already spent weeks on. Recording here is neither:
    `hid_idle_seconds()` is ALREADY called unconditionally on this beat for the typing gate, so
    the verdict costs one integer and no extra probe.

    Logged on a streak, not per beat: a 60 s loop writing a line every minute is a log nobody
    reads, and a single blinded read is a transient worth nothing on its own. The RECOVERY is
    logged too — a streak that ends without saying so leaves the reader unable to tell a
    resolved blindness from a daemon that stopped checking.
    """
    global _hid_blind_streak
    if hid is not None:
        if _hid_blind_streak >= _HID_BLIND_LOG_EVERY:
            with contextlib.suppress(Exception):
                state.log_line(
                    "daemon",
                    f"hid-probe: readable again after {_hid_blind_streak} blinded beats",
                )
        _hid_blind_streak = 0
        return
    _hid_blind_streak += 1
    if _hid_blind_streak % _HID_BLIND_LOG_EVERY == 0:
        with contextlib.suppress(Exception):  # a diagnostic must never break the beat
            state.log_line(
                "daemon",
                f"hid-probe: BLINDED for {_hid_blind_streak} consecutive beats — any injection "
                "on this host is deferring rather than typing (TRDD-D2DD5GO8)",
            )


def _recovery_state_path(rec_dir: Path, project_root: str) -> Path:
    """Per-instance recovery-state file, keyed by a filesystem-safe slug of the
    project root (the identity fleet_scan + the dashboard both use)."""
    slug = re.sub(r"[^A-Za-z0-9_.-]", "_", project_root).strip("_") or "root"
    return rec_dir / f"{slug}.json"


def _session_identity(inst) -> str:
    """The pid+tty string that binds persisted per-session state (recovery budget, the
    resume-pending marker) to ONE session occupant. The single builder: the recovery budget and
    the resume-pending pass used to format it separately, so a drift in either would have made
    the marker silently never match (TRDD-RJJGXPIK round 3)."""
    return f"{inst.pid}:{inst.tty or ''}"


def _read_recovery_state(path: Path) -> dict:
    """Load an instance's {attempts, last_ts, alerted, identity}; {} when absent or
    corrupt. Valid-JSON-but-not-an-object (e.g. a bare list/number from external
    tampering) is treated as corrupt → {}, so one malformed file degrades to a fresh
    budget for that instance instead of crashing the whole beat with AttributeError."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_recovery_state(path: Path, st: dict) -> None:
    """Persist recovery state atomically (tmp + os.replace). Cleans up the tmp file
    if the rename fails, so a cross-device/perms error can't litter orphans."""
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(st), encoding="utf-8")
    try:
        os.replace(tmp, path)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise


def _hard_restart_plan(inst) -> dict | None:
    """Build the hard-restart plan for a `dead` instance (TRDD-56d24c02 increment 2).
    PURE dict building — nothing fires here.

    `dead` (pid gone) → rung 5 `relaunch`: type ``claude --continue`` into the surviving
    pane. No kill involved — a dead instance has no live pid worth killing; an unreachable
    dead pane is logged, never force-handled.

    The two former kill rungs — `force_restart` (kill a hard-wedged `frozen` pid, then
    relaunch) and `resurrect` (detached background claude that kills + relaunches) — were
    RETIRED (TRDD-56d24c02, executed by TRDD-V07NFXS9): `fleet_recovery.action_for` caps
    `frozen` at `esc_nudge` unconditionally since TRDD-L32WC0H7 F1, so nothing ever routed
    to them — a capability nothing can reach is dead code with a safety story attached.
    `dead → relaunch` is the only diagnosis this function now needs to answer; anything
    else returns None and the caller logs it unreachable.

    RESTART IN THE ORIGINAL TAB WHEREVER POSSIBLE (owner directive 2026-07-29). Relaunch
    types into the existing pane and creates nothing. Retry with the pane the session
    RECORDED at start (``fleet_restart.recorded_terminal``): live TTY resolution can fail
    on a pane that is perfectly reachable (notably iTerm automation denied by TCC, which
    ``fleet_scan.iterm_automation_blocked`` already detects), and without this retry that
    healthy tab reads as unreachable.
    """
    if inst.diagnosis != "dead":
        return None
    recorded = fleet_restart.recorded_terminal(inst.project_root)
    # MIRROR the original launch line (owner directive 2026-07-29) — resolved HERE, not in
    # the builder, which is pure by contract. The pid is gone, so this falls through to the
    # argv the session recorded at start. Preserves every user flag (--model, --add-dir,
    # --mcp-config, a permission mode) instead of guessing a line and silently relaunching
    # a DIFFERENT session.
    command = fleet_restart.relaunch_command(inst.pid, inst.project_root)
    # `or`: the recorded pane is a FALLBACK, never a substitute — live wins when it
    # resolves, so a moved/recycled pane is still preferred over a stale recording.
    return fleet_restart.build_relaunch(
        inst.terminal, command=command
    ) or fleet_restart.build_relaunch(recorded, command=command)


def _hard_restart_channel(plan: dict) -> str:
    """The audit-facing keystroke channel of a hard-restart (relaunch) plan."""
    ch = plan.get("channel")
    return str(ch) if ch else "spawn"


def _run_hard_restart(inst, *, tag, fire, attempts, identity, sf, now, audit, decline) -> None:
    """ONE hard-restart attempt (rung 5, `relaunch`) for a `dead` instance
    (TRDD-56d24c02 increment 2).

    1. plan build — relaunch needs a validated pane channel (tampered identities
       never reach argv/osascript); no channel → log + audit, touch nothing.
    2. ``enabled`` — the beat's fire flag AND the DEFAULT-OFF opt-in
       ``fleet_restart.hard_restart_enabled()``. Off → ``fire_restart`` returns
       ``DRY_RUN:<rung>`` and executes NOTHING (the plan was still built, so the
       log shows exactly what WOULD happen).

    The attempt is consumed on DRY_RUN and FIRED alike — WHY: a permanently
    disabled or failing hard rung must still walk the 4-attempt budget to the
    crash-loop human alert (with the cooldown throttling its log line) instead of
    dry-run-logging every beat forever. A SUCCESSFUL restart gives the session a
    NEW pid → the identity stamp resets the budget for the new occupant, so
    consuming attempts here can never starve a recovered instance.
    """
    plan = _hard_restart_plan(inst)
    if plan is None:
        state.log_line(
            "daemon",
            f"session-liveness: {tag} UNREACHABLE ({inst.terminal}) — would "
            "hard-restart; skipped (no injection channel)",
        )
        # F9: nothing was tried, so back off + audit once (see `_decline`) instead of
        # re-recording this identical decision on every 120 s beat, forever.
        decline("unreachable", "relaunch", None)  # plan is None only on `dead`
        return
    enabled = fire and fleet_restart.hard_restart_enabled()
    # TRDD-N954KWUC P3: hand the pane identity down so the relaunch keystroke goes through
    # the policy table (it refuses to type a relaunch line into a pane that still shows a
    # LIVE claude) instead of firing blind.
    outcome = fleet_restart.fire_restart(
        plan, enabled=enabled, terminal=inst.terminal, project_dir=inst.project_root,
    )
    _write_recovery_state(sf, {"attempts": attempts + 1, "last_ts": now, "identity": identity})
    rung = str(plan.get("rung", "?"))
    channel = _hard_restart_channel(plan)
    state.log_line("daemon", f"session-liveness: {outcome} → {channel} for {tag}")
    # Audit outcome = the fire_restart status class, greppable lowercase
    # (dry_run / fired / fire_failed / refused / unknown_rung).
    audit(inst, outcome.split(":", 1)[0].lower(), rung, channel)


def task_rules_cleanup() -> None:
    """Post-uninstall orphaned-rule cleanup (TRDD-H9IBY95W).

    Claude Code has NO uninstall hook and does not remove a plugin's `~/.claude/rules/`
    files on uninstall, so the janitor's installed rules would sit forever as orphans.
    This daemon beat is the only actor that can remove them after a FULL uninstall: the
    daemon keeps running from its now-orphaned cache for up to ~7 days (until the cache is
    GC'd), a window in which the plugin's own hooks can no longer fire. When — and ONLY
    when — the janitor is CONFIRMED fully uninstalled (referenced in no settings.json
    scope AND its data dir gone), it removes the provenance-marked janitor rules from the
    USER `~/.claude/rules/` dir. It NEVER touches a user's own rule (marker-gated) and
    NEVER touches any MEMORY store. Opt out with CLAUDE_PLUGIN_OPTION_RULES_CLEANUP_ENABLED=0.
    """
    if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_RULES_CLEANUP_ENABLED", True):
        return
    removed = ri.cleanup_user_orphans_if_uninstalled()
    if removed:
        state.log_line(
            "daemon",
            f"janitor uninstalled → removed {len(removed)} orphaned user-scope rule(s): "
            + ", ".join(removed),
        )


def task_github_config_audit() -> None:
    """Fleet-wide GitHub-config audit (TRDD-157OH2D7) — the single-writer machine-global sweep.

    The per-session `branch-protection` detector only ever inspects the CURRENT session's
    repo, so a DIFFERENT plugin's repo could be UNPROTECTED (open to stranger PRs/force-pushes)
    or carry `required_linear_history` (which JAMS Claude's merges) and never be seen. This beat
    probes every ai-maestro plugin repo READ-ONLY (rulesets / classic protection / workflows)
    ONCE machine-wide and writes the findings to `<global-state>/github-config-findings.json`,
    which the near-free per-session `fleet-github-config` detector surfaces (that detector makes
    ZERO `gh` calls — all the API cost lives here). The daemon owns it because fleet-scope work
    is the daemon's single-writer job (issue #7): N sessions each probing 13 repos would stampede
    the GitHub API.

    Opt out with CLAUDE_PLUGIN_OPTION_GITHUB_CONFIG_AUDIT_ENABLED=0. A silent no-op when `gh` is
    absent/unauthenticated (every per-repo probe returns indeterminate → zero findings) or the
    marketplace catalog is unreadable (no fleet to audit). NEVER mutates a repo — the on-demand
    /janitor-github-config-fix skill does that.
    """
    if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_GITHUB_CONFIG_AUDIT_ENABLED", True):
        return
    # Honor the JANITOR_PLUGINS_ROOT test override (same knob state._plugins_root uses), else
    # the real plugins root = the parent of the cache tree the daemon runs from.
    plugins_root = Path(
        os.environ.get("JANITOR_PLUGINS_ROOT", "").strip() or str(_plugins_cache_root().parent)
    )
    audit = gca.audit_fleet(plugins_root, now=int(time.time()))
    # Atomic write (tmp + os.replace) so a per-session reader never sees a half-written file —
    # the file analogue of the single-writer discipline the daemon already enforces for commands.
    out = gs.global_state_dir() / gca.FINDINGS_FILENAME
    tmp = out.with_name(f"{out.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(audit.to_json()), encoding="utf-8")
    os.replace(tmp, out)
    n = len(audit.findings)
    state.log_line(
        "daemon",
        f"github-config audit: {audit.repos_scanned} repos scanned, {n} finding(s)"
        + (f" across {len({f.slug for f in audit.findings})} repo(s)" if n else ""),
    )
    # Human push (TRDD-4649ZLE0 / ARCHITECTURE.md §5): a repo-config gap is exactly the
    # "unattended repo compromised" class the channel exists for — most fleet repos have
    # no live session for weeks. ONE digest line per distinct finding SET (the message
    # embeds `findings_digest`, so notify's content-hash dedupe re-pushes only when the
    # set CHANGES); per-repo detail stays in the per-session `fleet-github-config`
    # surface + /janitor-github-config-fix.
    if n:
        try:
            slugs = sorted({f.slug for f in audit.findings})
            preview = ", ".join(slugs[:3]) + ("…" if len(slugs) > 3 else "")
            digest = gca.findings_digest(audit.to_json())
            outcome = notify.push(
                sev="HIGH", code="GHCFG-FLEET", project=preview or "fleet",
                summary=(
                    f"{n} GitHub-config gap(s) across {len(slugs)} repo(s) "
                    f"[set {digest}] — repos: {preview}"
                ),
                hint="/janitor-github-config-fix",
            )
            state.log_line("daemon", f"  notify[GHCFG-FLEET]: {outcome}")
        # WHY (TRDD-SWQXCIOS): notify.push can raise (see its body); gca.findings_digest can raise
        # TypeError on a malformed payload. The push is best-effort: log the type and go on.
        except Exception as exc:  # noqa: BLE001 -- the push must never break the audit beat
            _log_swallowed("notify[GHCFG-FLEET]", exc)
        _file_github_config_issues(audit)


# How many `gh issue create` calls one audit beat may make. The first beat on a fleet that has
# never been audited can find gaps on every repo at once; filing them all in one burst is how an
# automated reporter gets rate-limited and how a human wakes up to a wall of notifications. The
# rest are filed on the following beats — the dedupe marker makes that safe, and the skip is
# LOGGED rather than silent (a cap nobody can see reads as "everything was filed").
_GHCFG_ISSUES_PER_BEAT = 5


def _file_github_config_issues(audit) -> None:
    """Rule 4 (TRDD-WP7TCRME): put each repo's config gap on THAT repo's tracker.

    Most fleet repos have no live session for weeks, so today a gap on one of them reaches
    nobody who can act: the per-session detector only ever speaks about the project it runs in
    (deliberately — cross-repo chatter is an exfiltration surface and the wrong session cannot
    act on it anyway), and the human push is one digest line that is easy to lose. The repo's own
    issue tracker is where the finding is still there tomorrow, next to the code it is about.

    Everything that makes this safe lives in `cross_project_issue`: it files ONLY on repos the
    authenticated `gh` login owns, refuses to file when the duplicate-search itself failed (a
    failed search is not evidence that nothing was filed), and carries no `@` anywhere. This
    function only decides WHICH findings to hand it, and bounds the burst.

    Never raises — a tracker being unreachable must not break the audit beat that produced the
    findings. Opt out with CLAUDE_PLUGIN_OPTION_CROSS_PROJECT_ISSUES_ENABLED=0.
    """
    if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_CROSS_PROJECT_ISSUES_ENABLED", True):
        return
    try:
        by_slug: dict[str, list] = {}
        for f in audit.findings:
            by_slug.setdefault(f.slug, []).append(f)

        filed = 0
        slugs = sorted(by_slug)
        for i, slug in enumerate(slugs):
            if filed >= _GHCFG_ISSUES_PER_BEAT:
                # `len(slugs) - i`, not `- filed`: duplicates and not-owned repos are iterated
                # without consuming the cap, so counting filings here would understate what was
                # actually left untouched.
                state.log_line(
                    "daemon",
                    f"  ghcfg-issues: cap {_GHCFG_ISSUES_PER_BEAT} reached — "
                    f"{len(slugs) - i} repo(s) deferred to the next beat",
                )
                break
            findings = by_slug[slug]
            codes = sorted({f.code for f in findings})
            outcome, detail = cpi.file_finding(
                slug=slug,
                code="GHCFG",
                # The key is the GAP SET, not just the repo: an unchanged set dedupes forever,
                # while a repo that develops a NEW gap gets a new issue instead of silence
                # behind the old marker.
                key=f"{slug}:{'+'.join(codes)}",
                title=f"GitHub config: {len(findings)} gap(s) on {slug}",
                detail="\n".join(f"- `{f.code}` — {f.detail}" for f in findings),
                detector="github-config-audit",
                observed_in="the machine-wide janitor daemon's fleet audit",
            )
            state.log_line("daemon", f"  ghcfg-issues[{slug}]: {outcome} {detail}".rstrip())
            if outcome == "filed":
                filed += 1
    except Exception as exc:  # noqa: BLE001 -- filing must never break the audit beat
        state.log_line("daemon", f"  ghcfg-issues: skipped ({exc})")


def _log_retry_wedge_countdowns(fleet: list, now: int) -> None:
    """One `session-liveness:` line per DISTINCT project root that holds a persisted retry-wedge
    episode (TRDD-XVJ30M61, logging only): `<project> retry_wedge@<attempt>[<countdown>]
    read_age=<N>s instances=<n>`. A static `Retrying in 0s · attempt N` wedge becomes a countable
    episode in daemon.log. Deduped per root (two instances on one project share one episode file,
    so one line), `instances` = how many fleet rows sit on that root. FAIL-OPEN: a logging fault
    must never break the recovery beat."""
    try:
        counts: dict[str, int] = {}
        for inst in fleet:
            if inst.project_root:
                counts[inst.project_root] = counts.get(inst.project_root, 0) + 1
        for root, n in counts.items():
            token = fleet_scan.retry_wedge_log_token(root, now)
            if token is not None:
                state.log_line(
                    "daemon",
                    f"session-liveness: {os.path.basename(root)} {token} instances={n}",
                )
    # WHY (TRDD-SWQXCIOS): fleet_scan.retry_wedge_log_token reads the retry-wedge state file and
    # state.log_line writes the line. A countdown log is a side-channel: it must not break recovery.
    except Exception as exc:  # noqa: BLE001 -- a log line must NEVER break the recovery beat
        _log_swallowed("retry-wedge countdown", exc)


def task_session_liveness(fleet: list | None = None) -> None:
    """Fleet-guardian beat (TRDD-324223a6, A2): detect frozen / cron-dead /
    version-mismatched claude instances across the WHOLE host and recover them from
    OUTSIDE by injecting ESC + /janitor-arm (or /reload-plugins) into each one's OWN
    terminal — the immortality the in-session cron cannot provide, because the cron
    is the very thing that died in the 20-hour freeze.

    SAFETY (load-bearing): diagnose_instance NEVER classifies a session whose
    transcript is advancing as recoverable, so an actively-working session is never
    touched, and a `disarmed.flag` session is sacrosanct. The three gentle rungs
    (rearm/reload/update) are idempotent — harmless even if fired on a merely-idle
    session (ESC is a no-op with no in-flight turn; the slash-commands just
    re-establish the heartbeat). Per-instance cooldown + a crash-loop guard bound
    it; on the guard trip a human is alerted ONCE.

    HARD-RESTART rung (A5, TRDD-56d24c02 increment 2 — USER-approved 2026-07-08):
    a `dead` instance gets rung 5 `relaunch`. The two former kill rungs were RETIRED
    (TRDD-56d24c02, executed by TRDD-V07NFXS9) — the reason lives on
    ``_hard_restart_plan``; do not restate it here, two prose copies of one mechanism
    drift apart and the drifted one is what gets read. Rung 5
    EXECUTES only when BOTH the beat's fire flag AND
    the separate DEFAULT-OFF opt-in CLAUDE_PLUGIN_OPTION_FLEET_HARD_RESTART_ENABLED=1
    hold; otherwise the built plan is dry-run-logged. A dry-run
    or fired hard attempt still consumes an attempt from the same 4-attempt budget,
    so a disabled or failing hard rung walks to the crash-loop human alert instead
    of logging forever.

    DETECTION always runs and logs. FIRING is on by default for the gentle rungs;
    set CLAUDE_PLUGIN_OPTION_FLEET_RECOVERY_ENABLED=0 for dry-run-log-only, or turn
    the whole beat off via CLAUDE_PLUGIN_OPTION_SESSION_LIVENESS_ENABLED=0.

    `fleet` is a test seam: pass pre-built ``fleet_scan.Instance`` rows to exercise
    the REAL decision/audit/state wiring without scanning the host process table
    (execution stays opt-in-gated, so tests never touch a live process).
    """
    if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_SESSION_LIVENESS_ENABLED", True):
        return
    fire = state.is_truthy_env("CLAUDE_PLUGIN_OPTION_FLEET_RECOVERY_ENABLED", True)
    now = int(time.time())
    # janitor#77 item C: only dispatch.py clears a rate-limited.flag, and dispatch needs a
    # live cron — so a cron-dead project can never clear its own. The daemon is alive when
    # the cron is not. Sweeping here (0 disables) restores the honest `cron_dead` diagnosis,
    # and with it the gentle `rearm` rung instead of `frozen`'s esc_nudge stall.
    sweep_s = 3600 * _env_interval("CLAUDE_PLUGIN_OPTION_RATE_LIMIT_FLAG_MAX_AGE_HOURS", 24)
    if fleet is None:
        try:
            # TRDD-RJJGXPIK: this beat alone opts into the frozen-countdown fast lane (pane reads
            # of quiet in-flight sessions); every other gather_fleet caller stays stale-only, since
            # an iTerm pane read is an Apple Event that a status view or hook must never trigger.
            fleet = fleet_scan.gather_fleet(
                now=now, sweep_stale_rate_limit_s=sweep_s, fast_lane=True
            )
        except Exception as exc:  # noqa: BLE001 - a scan error must never kill the beat
            state.log_line("daemon", f"session-liveness: fleet scan failed: {exc}")
            return
    # Logged BEFORE `_rotation_esc_pass` and the typing gate below, on purpose (TRDD-XVJ30M61): the
    # countdown line must appear on every beat, including the ones the typing gate defers.
    _log_retry_wedge_countdowns(fleet, now)
    # BEFORE the typing gate, on purpose (TRDD-NACCL0CB): a pane wedged in the retry
    # watchdog has a BLOCKED input line, so an ESC there cannot land under anyone's fingers —
    # and the 2026-09-02 wall showed the gate deferring it for 12 minutes straight while the
    # owner sat looking at the red line.
    _rotation_esc_pass(fleet, now, fire=fire)
    rec_dir = gs.global_state_dir() / "recovery"
    rec_dir.mkdir(parents=True, exist_ok=True)

    def _audit(inst, outcome: str, rung: str | None, channel: str | None) -> None:
        """Append ONE recovery-decision record to the F3 audit log (TRDD-F3AUDLOG).

        FAIL-OPEN belt-and-suspenders: ra.record_recovery is already fully guarded
        (an audit fault returns None, never raises), but we re-wrap here too so that
        even an unexpected error constructing the args can NEVER perturb the recovery
        beat — the audit is a pure side-channel; the beat's logic stays untouched.
        """
        try:
            ra.record_recovery(
                ts=now,
                project_root=inst.project_root,
                pid=inst.pid,
                tty=inst.tty,
                diagnosis=inst.diagnosis,
                rung=rung,
                channel=channel,
                outcome=outcome,
            )
        # WHY (TRDD-SWQXCIOS): ra.record_recovery never raises (its whole body is one try), so only
        # the argument reads above (inst fields) can fail. The audit is a side-channel.
        except Exception as exc:  # noqa: BLE001 -- an audit fault must NEVER crash the recovery beat
            _log_swallowed("recovery audit", exc)

    # THE TYPING GATE (TRDD-6Q0OYYYH, owner directive 2026-07-18: "the user is present if it
    # was typing in the last 20 seconds"): any keyboard/mouse event within the presence
    # window means a human is AT the machine RIGHT NOW — defer EVERY recovery injection this
    # beat. The per-instance breadcrumbs can't see mid-typing (submit-stamped only), and a
    # human watching a pane get ESC'd/typed-into while they work IS the disturbance this
    # exists to prevent. Deferral is safe: the beat re-runs in ~2 min and a frozen session
    # recovers the moment the human steps away. Fail-open: probe None ⇒ no gate.
    hid = user_intent.hid_idle_seconds()
    _record_hid_probe_verdict(hid)
    if hid is not None and hid <= user_intent.USER_PRESENT_IDLE_S:
        # Name what the deferral is sitting on. On 2026-09-02 twelve consecutive deferrals
        # left NO trace of the wedged panes behind them — a silent early return is how a
        # missed recovery stays invisible (TRDD-NACCL0CB).
        pending = ", ".join(
            f"{os.path.basename(i.project_root or '?')}:{i.diagnosis}"
            for i in fleet
            if i.diagnosis not in ("healthy", "unarmed", "server_owned")
        )
        state.log_line(
            "daemon",
            f"session-liveness: user typing (HID idle {hid:.0f}s) — recovery injections deferred this beat"
            + (f"; deferred: {pending}" if pending else ""),
        )
        return

    for inst in fleet:
        if not inst.project_root:
            continue  # no .janitor project → nothing to re-arm; can't key state
        sf = _recovery_state_path(rec_dir, inst.project_root)
        if sl.recovery_for_diagnosis(inst.diagnosis) is None:
            # healthy / unarmed → never poke, and CLEAR any stale attempt counter so
            # a later freeze — or a different session that reuses this project dir —
            # starts with a fresh budget instead of inheriting a spent/alerted one.
            #
            # EXCEPTION (TRDD-L32WC0H7 / F1, precedent TRDD-8DR0X08A): a `healthy`
            # diagnosis with `rate-limited.flag` still ON DISK is NOT recovered — only
            # `dispatch.py`'s stub run clears that flag, so its presence means the
            # heartbeat has not actually reached the model yet. The `esc_nudge` fire that
            # produced this "healthy" read was the recovery's OWN side effect (it kills the
            # hung turn, which lets the overdue cron fire immediately, which the second ESC
            # then also kills) — unlinking here resets the episode counter to 0 every time,
            # so `frozen` never escalates past attempt=0 (the self-reset the card documents).
            # Key on the flag file, never on `rate-limited-since.ts` (that timestamp is
            # re-stamped on every attempt and would be equally self-defeating).
            if (
                inst.project_root
                and (Path(inst.project_root) / ".janitor" / "state" / state.RATE_LIMITED_FLAG).is_file()
            ):
                continue  # episode still open — keep the counter, do not reset it
            if sf.exists():
                sf.unlink(missing_ok=True)
            continue
        st = _read_recovery_state(sf)
        # Identity-stamp: bind the budget to THIS exact session (pid+tty). If the
        # stored identity differs (a restart → new pid, or a stale file a vanished
        # session left behind), discard it — a freshly-restarted session must never
        # inherit the previous occupant's spent/alerted budget and be refused help.
        identity = _session_identity(inst)
        if st.get("identity") != identity:
            st = {}
        attempts = state.coerce_int(
            str(st.get("attempts", 0)), 0, detector_name="session-liveness", var_name="attempts"
        )
        tag = f"{os.path.basename(inst.project_root)} [{inst.diagnosis}] attempt={attempts}"

        def _decline(outcome: str, rung: str | None, channel: str | None,
                     *, _inst=inst, _st=st, _sf=sf, _identity=identity) -> None:
            """A decision that TRIED nothing: stamp the cooldown and audit ONCE (F9).

            `attempts`/`last_ts` used to be stamped ONLY on a successful fire, so any
            instance we decide about but cannot poke — no injection channel (a plain
            terminal, VS Code's integrated terminal, an ssh session: neither tmux nor
            iTerm, i.e. a very common setup), an unwired diagnosis, or a dry run — never
            tripped the cooldown. It was re-decided and RE-AUDITED every 120 s beat,
            forever: ~720 identical records/day/instance, which then drove the 1 MB audit
            trim to evict the real fired/hard-restart history it exists to preserve, and
            made every append re-read the whole megabyte to hash it. It also broke this
            project's own S3/S4 boundedness invariant ("a self-heal that can run every
            tick MUST dedupe/back-off on an unchanged input").

            So: stamp `last_ts` (never `attempts` — nothing was tried, so no budget is
            spent and the crash-loop gate stays honest), which puts the decision behind
            the normal cooldown; and skip the audit entirely while the (outcome, rung)
            signature is unchanged, so a STEADY unreachable state is recorded once, not
            once per cooldown window."""
            sig = f"{outcome}:{rung or '-'}"
            changed = _st.get("last_audit") != sig  # ubs:ignore -- sig is an audit dedupe key "<outcome>:<rung>", not a secret
            # WHEN this signature first appeared — the field the duration is measured from.
            # Reset it whenever the signature CHANGES (a decline that flips shape is a fresh
            # situation and deserves a fresh clock) and carry it forward untouched otherwise.
            # Re-stamping it on an unchanged decline is the one mistake that silently defeats
            # the whole escalation: a permanent stall would stay permanently one beat old.
            sig_since = now if changed else state.coerce_int(
                str(_st.get("sig_since", now)), now,
                detector_name="session-liveness", var_name="sig_since",
            )
            escalated = False if changed else bool(_st.get("escalated"))

            # ESCALATE ONCE past the threshold. This is deliberately NOT an audit row: the
            # F9 dedupe above is correct and must keep holding the ledger to one row per
            # steady state, so the duration signal needs its own surface. The two pull in
            # opposite directions on purpose — one row AND one escalation.
            if not escalated and now - sig_since >= _STALL_ESCALATE_S:
                try:
                    hours = (now - sig_since) / 3600.0
                    remedy = _DECLINE_REMEDY.get(
                        outcome, "no automatic recovery is possible in this state"
                    )
                    findings_ledger.record(
                        sev="HIGH",
                        code="FLEET-DECLINE-STALL",  # <=24 chars: findings_ledger._clean cap
                        src="daemon",
                        # WHY: a declined recovery typed nothing, and its remedy is a human action at that pane
                        # (the janitor will not send the keystroke itself). Marked human-only so ledger-to-card
                        # files it as LEDGER-003 (one look, then a verdict), not LEDGER-001 (a repair of a
                        # session it must not type into).
                        actor="human",
                        msg=(
                            f"recovery has been declined unchanged for {hours:.1f}h "
                            f"({_inst.diagnosis}/{outcome}) — {remedy}"
                        ),
                        project_dir=_inst.project_root,
                    )
                    state.log_line(
                        "daemon",
                        f"session-liveness: ESCALATING {os.path.basename(_inst.project_root)} "
                        f"— {outcome} unchanged for {hours:.1f}h; a human must clear it",
                    )
                # WHY (TRDD-SWQXCIOS): findings_ledger.record or state.log_line can raise. The escalation
                # is a side-channel; the escalated flag is set below whether or not it landed.
                except Exception as exc:  # noqa: BLE001 -- escalation is a side-channel, never fatal
                    _log_swallowed("session-liveness escalation", exc)
                # Set the flag even if the record above threw: a notification path that
                # retries every beat on a persistent fault is the F9 spam this guards.
                escalated = True

            _write_recovery_state(
                _sf,
                {
                    **_st,
                    "last_ts": now,
                    "identity": _identity,
                    "last_audit": sig,
                    "sig_since": sig_since,
                    "escalated": escalated,
                },
            )
            if changed:
                _audit(_inst, outcome, rung, channel)

        decision = fr.gate(last_ts=st.get("last_ts"), attempts=attempts, now=now)
        if decision == "crash_loop":
            if not st.get("alerted"):  # alert ONCE, not every beat
                state.log_line(
                    "daemon",
                    f"session-liveness: GIVING UP on {tag} after {attempts} attempts "
                    "— recovery is looping; a human must intervene",
                )
                st["alerted"] = True
                st["identity"] = identity
                _write_recovery_state(sf, st)
                # Audit ONCE too (gated on the same not-yet-alerted flag) so a
                # permanently-looping instance records the give-up exactly once
                # rather than appending every beat forever.
                _audit(inst, "declined_crash_loop", None, None)
                if inst.diagnosis != "frozen":
                    # TRDD-366Y1OUH: only `frozen` had a finding; 283 of 299 measured give-ups
                    # were cron_dead and reached no surface the owner reads. The text is
                    # DESCRIPTIVE on purpose: the ledger is replayed into the next session,
                    # often an autonomous agent, and an imperative here would be executed
                    # (memory: status-lines-to-autonomous-readers-cause-escalation). It never
                    # repeats the failed action and never names /reload-plugins (re-bills the
                    # whole prompt cache). Both writes sit under the `alerted` gate: once per
                    # episode.
                    if inst.diagnosis == "dead" and not fleet_restart.hard_restart_enabled():
                        _give_up_key = "dead_dry_run"
                    else:
                        _give_up_key = inst.diagnosis
                    _give_up_msg = _GIVE_UP_TEXT.get(_give_up_key, _GIVE_UP_UNKNOWN).format(
                        n=attempts, diagnosis=inst.diagnosis
                    )
                    try:
                        findings_ledger.record(
                            sev="HIGH", code="FLEET-GIVE-UP", src="daemon",
                            msg=_give_up_msg, project_dir=inst.project_root,
                        )
                    # WHY (TRDD-SWQXCIOS): findings_ledger.record can raise (config reads, the ledger
                    # file). A finding write is best-effort, so the failure is logged by type.
                    except Exception as exc:  # noqa: BLE001 -- a finding write must never crash the beat
                        _log_swallowed("finding FLEET-GIVE-UP", exc)
                    try:
                        notify.push(
                            sev="HIGH", code="FLEET-GIVE-UP",
                            project=os.path.basename(inst.project_root),
                            summary=_give_up_msg, hint="open that project's pane",
                        )
                    # WHY (TRDD-SWQXCIOS): notify.push can raise (config reads, the sent-ledger and stamp
                    # files). The push is best-effort, so the failure is logged by type and the beat goes on.
                    except Exception as exc:  # noqa: BLE001 -- a notify fault must never break the beat
                        _log_swallowed("notify[FLEET-GIVE-UP]", exc)
                # F1 derived 1 (TRDD-L32WC0H7): a `frozen` give-up gets a NAMED, human-facing
                # finding — the budget is spent on esc_nudge alone (fleet_recovery caps
                # `frozen` there unconditionally) and the stall's cause is UNSETTLED, so the
                # end state must read as "the fires stalled", not just a generic recovery loop.
                if inst.diagnosis == "frozen":
                    try:
                        findings_ledger.record(
                            sev="HIGH",
                            code="HEARTBEAT-FIRES-STALL",  # <=24 chars: findings_ledger._clean cap
                            src="daemon",
                            msg=(
                                f"heartbeat fires kept stalling after {attempts} esc_nudge "
                                "attempts — cause unsettled, a human must investigate"
                            ),
                            project_dir=inst.project_root,
                        )
                    # WHY (TRDD-SWQXCIOS): findings_ledger.record can raise (config reads, the ledger
                    # file). A finding write is best-effort, so the failure is logged by type.
                    except Exception as exc:  # noqa: BLE001 -- a finding write must never crash the beat
                        _log_swallowed("finding HEARTBEAT-FIRES-STALL", exc)
            continue
        if decision == "cooldown":
            continue
        # TRDD-RJJGXPIK: frozen/retry_wedged recovery is ESC + ONE `resume` per episode; the
        # episode state records whether this episode already got its resume.
        action = fr.action_for(
            inst.diagnosis,
            attempts,
            include_hard=True,
            resume_sent=fleet_scan.retry_wedge_resume_sent(inst.project_root, now),
        )
        if action is None:
            # Unknown / unrecoverable diagnosis — we never invent an action for a
            # state we don't recognize. (Since increment 2 wired A5, `dead` maps to
            # the hard rung `relaunch` and no longer lands here.)
            _decline("declined_unwired", action, None)
            continue
        # TRDD-8IZ8COQ8 — the session is parked on a question meant for a HUMAN (an
        # unanswered ExitPlanMode / AskUserQuestion). It looks IDENTICAL to a
        # dead one: a blocked turn appends nothing and cannot fire its cron, so the tests
        # this loop already ran read `cron_dead`. Measured in this repo on 2026-07-17 — an
        # ExitPlanMode call, 33 minutes of silence, then the guardian typed `/janitor-arm`
        # straight into the approval dialog. An unattended machine must never answer a
        # question addressed to a person, so this outranks EVERY rung, hard ones included:
        # an ESC here would DISMISS the human's pending decision, which is the one outcome
        # worse than doing nothing. The wedged check below cannot cover this — its
        # evidence (queued unexecuted commands) only exists once something has ALREADY
        # been typed, so it catches the second injection and never the first.
        #
        # PLACEMENT + BUDGET are both load-bearing (2026-08-02 review finding): this
        # guard must run BEFORE the hard-rung dispatch below — placed after it, a
        # frozen+awaiting session collected declined soft nudges until action_for
        # escalated to a kill rung (since retired), which dispatched without ever reaching this
        # check, SIGKILLing a session that was merely waiting on the human. And it
        # must NOT spend attempts++ — spending budget for an action never tried is
        # what walked the ladder to the hard rung in the first place (the same
        # never-spend rule _decline follows). last_ts still advances so the
        # cooldown paces the re-check.
        if getattr(inst, "awaiting_user", False):
            action_label = action
            sig = f"declined_awaiting_user:{action_label}"
            _write_recovery_state(
                sf,
                {"attempts": attempts, "last_ts": now, "identity": identity,
                 "last_audit": sig},
            )
            state.log_line(
                "daemon",
                f"session-liveness: {tag} AWAITING USER (unanswered tool_use at the "
                f"transcript tail) — would {action}; leaving it for the human",
            )
            if st.get("last_audit") != sig:  # ubs:ignore -- sig is an audit dedupe key, not a secret
                _audit(inst, "declined_awaiting_user", action, None)
            try:
                notify.push(
                    sev="HIGH",
                    code="FLEET-AWAITING-USER",
                    project=os.path.basename(inst.project_root),
                    summary="session is waiting on YOUR answer — it is not stuck",
                    hint="open that project's pane and answer the prompt",
                )
            # WHY (TRDD-SWQXCIOS): notify.push can raise (config reads, the sent-ledger and stamp
            # files). The push is best-effort, so the failure is logged by type and the beat goes on.
            except Exception as exc:  # noqa: BLE001 -- a notify fault must never break the beat
                _log_swallowed("notify[FLEET-AWAITING-USER]", exc)
            # Owner directive 2026-08-11: "no session may sit blocked — any blocking
            # error or askuser prompt is answered with the default option or escaped".
            # This must NEVER answer for the human — that is exactly the 2026-07-17
            # incident the guard above exists to prevent (the guardian typed
            # `/janitor-arm` INTO an approval dialog). ESC only: it can DISMISS a
            # dialog, never approve/select anything, so it can never make the wrong
            # choice on the human's behalf — only defer the decision back to a clean
            # prompt. And ESC only once the machine has plainly been left unattended:
            # `hid_idle_seconds` is machine-wide HID idle (keyboard/mouse), so a human
            # about to answer THIS prompt reads as recent and we leave the dialog
            # alone — the same 2026-07-17 lesson, restated for the unattended case.
            # A None reading (cannot tell) fails toward NOT touching it, same as the
            # typing gate above this loop.
            esc_idle_s = state.coerce_int(
                state.plugin_option("CLAUDE_PLUGIN_OPTION_FLEET_AWAITING_ESC_IDLE_S"),
                1800,
                detector_name="session-liveness",
                var_name="fleet_awaiting_esc_idle_s",
            )
            hid_awaiting = user_intent.hid_idle_seconds()
            if hid_awaiting is not None and hid_awaiting >= esc_idle_s:
                esc_plan = fleet_inject.build_esc_plan(inst.terminal)
                if esc_plan is not None:
                    if not fire:
                        state.log_line(
                            "daemon",
                            f"session-liveness:DRY would ESC-dismiss stale prompt "
                            f"({hid_awaiting:.0f}s unattended) → {esc_plan['channel']} "
                            f"for {tag}",
                        )
                    else:
                        # TRDD-N954KWUC P3 — through the policy table, never a bare fire.
                        # `unattended=True` is the payload that authorizes the ONE keystroke
                        # allowed over a pending human decision: the HID-idle threshold this
                        # branch just measured. The table still refuses if the screen shows a
                        # live turn or a retry wedge, which this site could never see before.
                        esc_ok = pane_actuate.act(
                            inst.terminal,
                            pane_actuate.Event.STALE_PROMPT,
                            unattended=True,
                            project_dir=inst.project_root,
                            log=lambda m, _t=tag: state.log_line("daemon", f"{_t} {m}"),
                        ).status is pane_actuate.OutcomeStatus.DONE
                        state.log_line(
                            "daemon",
                            f"session-liveness: "
                            f"{'ESC-DISMISSED' if esc_ok else 'ESC-FAILED'} stale "
                            f"prompt ({hid_awaiting:.0f}s unattended) for {tag}",
                        )
                        _audit(
                            inst,
                            "esc_dismissed_awaiting" if esc_ok else "esc_dismiss_failed",
                            "esc_nudge",
                            str(esc_plan["channel"]),
                        )
                        # RECORD IT — a dismissal must never be silent: the human can
                        # only learn what was dismissed via the ledger (a stall would
                        # be worse, but a SILENT dismissal is worse still).
                        #
                        # Gated on `esc_ok` since TRDD-N954KWUC P3: the record states an ESC was sent to
                        # the prompt (janitor#404: observed unverified, not a confirmed dismissal), and the policy table now refuses far more
                        # often than the old blind fire did (a live turn on screen, an
                        # unreadable readable-channel, an ESC that did not clear the dialog).
                        # An unconditional record there would tell the human their prompt was
                        # dismissed while it is still sitting on their screen — a false
                        # ledger entry is worse than none, because it is acted on.
                        if esc_ok:
                            findings_ledger.record(
                                sev="HIGH",
                                code="FLEET-AWAITING-DISMISS",  # <=24 chars: findings_ledger._clean cap
                                src="daemon",
                                # WHY (janitor#404): the remedy is "review what was asked", which only the owner can
                                # do; marked human-only (as `_decline` does for FLEET-DECLINE-STALL) so ledger-to-card
                                # files it as LEDGER-003, not LEDGER-001 (a repair agent for a human decision).
                                actor="human",
                                msg=(
                                    # WHY (janitor#404): DONE only means the ESC was fired and accepted; the
                                    # STALE_PROMPT step is Expect.ANY, which pane_policy logs "observed unverified"
                                    # (pane_policy.py ~520-530). The dismissal is never read back, so the record
                                    # must not claim "ESC-dismissed".
                                    f"pending prompt ESC sent (observed unverified) after "
                                    f"{hid_awaiting:.0f}s unattended — nothing was "
                                    "answered; review what was asked"
                                ),
                                project_dir=inst.project_root,
                            )
            continue
        if sl.is_hard_rung(action):
            # A5 hard-restart rungs (TRDD-56d24c02 increment 2). Extracted so the
            # kill-path gates live in ONE reviewed place; executes only behind the
            # DEFAULT-OFF opt-in — else dry-run-logs the built plan. Runs AFTER the
            # awaiting_user guard above, by design — that guard outranks every rung.
            _run_hard_restart(
                inst, tag=tag, fire=fire, attempts=attempts,
                identity=identity, sf=sf, now=now, audit=_audit, decline=_decline,
            )
            continue
        # TRDD-8DR0X08A F2 — wedged-target short-circuit. Queued-but-never-executed
        # commands at the transcript tail PROVE typed input is not executing in this
        # pane (a stuck turn: permission dialog / pending question). A SOFT injection
        # would only grow that queue — the exact "janitor keeps printing commands"
        # pile-up the owner reported — so never type again, and push ONE human
        # notification naming the project. A HARD (ESC-first) rung is exempt: the
        # ESC is the unwedge (same policy _fire_fleet_stop already applies) — and hard
        # rungs dispatched above anyway, so only soft actions reach this check.
        #
        # WHY this declines through `_decline` and spends NO attempt (TRDD-393Z256I;
        # deliberately reverses the attempts+1 of TRDD-8DR0X08A db9c2f01): attempt-spending
        # predated `_decline`'s 1 h escalation (feddf82b, TRDD-FB84YUGT). A wedged beat types
        # nothing, so it must not spend the budget whose exhaustion logs "recovery is
        # looping" — measured: five episodes 10-08..10-10 reached that message with zero
        # fired rows. This is correct under both readings of a wedge: a long turn with
        # queued input heals at turn end (the next healthy beat unlinks the state), and a
        # real wedge gets FLEET-WEDGED once and FLEET-DECLINE-STALL after 1 h — two surfaces,
        # two meanings, not duplicate alerting. Limit: a wedge whose `action` flaps resets
        # the 1 h clock (the signature includes the action). The WEDGED log line and the
        # push fire only on the first beat of a signature; `_decline` also audits once.
        if getattr(inst, "trailing_enqueues", 0) >= 1 and not fr.injection_is_hard(
            inst.diagnosis
        ):
            first = st.get("last_audit") != f"declined_wedged:{action}"
            if first:
                state.log_line(
                    "daemon",
                    f"session-liveness: {tag} WEDGED ({inst.trailing_enqueues} queued "
                    f"unexecuted command(s)) — would {action}; notifying a human instead",
                )
                try:
                    notify.push(
                        sev="HIGH",
                        code="FLEET-WEDGED",
                        project=os.path.basename(inst.project_root),
                        summary="session wedged mid-turn — typed commands queue but never run",
                        hint="open that project's pane and answer the pending dialog",
                    )
                # WHY (TRDD-SWQXCIOS): notify.push can raise (config reads, the sent-ledger and stamp
                # files). The push is best-effort, so the failure is logged by type and the beat goes on.
                except Exception as exc:  # noqa: BLE001 -- a notify fault must never break the beat
                    _log_swallowed("notify[FLEET-WEDGED]", exc)
            _decline("declined_wedged", action, None)
            continue
        # TRDD-NACCL0CB (owner, 2026-09-02): "the janitor script seems blind and does not
        # check what is in the terminal before giving the commands." A SOFT command typed
        # at a pane showing Claude Code's retry line only joins the queue behind it — every
        # queued command later costs the human one more ESC. The `retry_wedged` diagnosis
        # cannot see a long-backoff wedge (its attempt number never advances), so read the
        # frame itself here, once, right before typing. An unreadable pane stays permissive
        # (same contract as `command_plan_field_busy`).
        #
        # TRDD-N954KWUC P3: this capture feeds both the decline below AND `pane_actuate.act`
        # at the bottom (passed as `state=`), so routing every keystroke through the policy
        # table costs no extra osascript (Proposal §5). `pane_state.parse` is a superset of the
        # raw `retry_wedge_attempt_at_tail` probe it replaces: same anchors, same attempt
        # number, plus the queued-command count the flush law needs.
        #
        # SCOPE (TRDD-ZVZAFQY6, 2026-09-05): "no extra osascript" is true of THE POLICY TABLE
        # — the two `act()` call sites below (`OWN_COMMAND_UNSUBMITTED`, `RECOVERY_RUNG`) pass
        # `state=pane`, cited by Event because same-file line numbers rot on every edit above
        # them, and `act()` then
        # skips its own read (the `if state is None and read_pane:` guard,
        # `pane_actuate.py:174`). Both halves are needed; neither line proves it alone. It is NOT
        # a claim about the beat: the field-busy guard below takes TWO more captures of this
        # same pane, deliberately, and this comment predates it. Read on for why they must.
        pane = pane_state.read(inst.terminal)
        if (
            pane is not None
            and pane.status.kind == pane_state.StatusKind.RETRY_WEDGE
            and not fr.injection_is_hard(inst.diagnosis)
        ):
            state.log_line(
                "daemon",
                f"session-liveness: {tag} shows the retry wedge (attempt {pane.status.attempt}) — "
                f"would {action}; not typing into a blocked pane",
            )
            _decline("retry_wedge_on_screen", action, None)
            continue
        # Hard (ESC) only for a frozen target — a live cron_dead/version_mismatch
        # session gets a soft enqueue so its in-flight turn survives (TRDD-0GPQROC1).
        # TRDD-RJJGXPIK: `esc_nudge_resume` plans as the ESC-ONLY `esc_nudge` — no fused
        # ESC+type plan exists anywhere on this path. The resume is typed afterwards by
        # `pane_actuate.resume_after_esc`, which reads the composer first (CC puts the
        # interrupted prompt back there on ESC). `action` stays `esc_nudge_resume` for routing.
        plan = fleet_inject.build_injection(
            inst.terminal,
            "esc_nudge" if action == "esc_nudge_resume" else action,
            esc_first=fr.injection_is_hard(inst.diagnosis),
        )
        if plan is None:
            state.log_line(
                "daemon",
                f"session-liveness: {tag} UNREACHABLE ({inst.terminal}) — would "
                f"{action}; skipped (no injection channel)",
            )
            # No injection channel exists (that's WHY it's unreachable), so channel=None.
            _decline("unreachable", action, None)
            continue
        # FIELD-BUSY GUARD (2026-07-17 incident): a Claude Code PERMISSION prompt is UI
        # state invisible to any transcript line, so `awaiting_user` above cannot see it —
        # a session sitting on one is diagnosed exactly like a dead/frozen one and would
        # otherwise reach the fire below and type a command straight into the dialog, the
        # exact failure that happened that day. Read the target's OWN input field back
        # first; refuse ONLY when it is confirmed non-empty on a readable channel — see
        # `command_plan_field_busy` for why an unreadable channel stays permissive.
        #
        # THE NEXT TWO CALLS EACH TAKE THEIR OWN CAPTURE OF THIS PANE, AND THAT IS THE POINT
        # (TRDD-ZVZAFQY6 investigated deduplicating them and REFUSED). Both have an UNSAFE
        # direction, so a shared capture buys ~15 s of osascript by widening a race:
        #   - `command_plan_field_busy` — stale EMPTY ⇒ a dialog opened since and we type into
        #     it. That race is irreducible; reading LATE is what keeps the window small, and
        #     reusing an older capture is what widens it.
        #   - `field_holds_our_queued_command` — stale OURS ⇒ a human typed over our command,
        #     the cached text still matches our vocabulary, and `act(OWN_COMMAND_UNSUBMITTED)`
        #     presses Enter on THEIR line. Nothing downstream re-checks: `pane_policy._submit`
        #     tests only `input_field.kind == EMPTY`, never whose text it is.
        # So the cost here is the price of the guard. Make the READ cheaper or this path
        # rarer; never share a capture.
        if fleet_inject.command_plan_field_busy(inst.terminal, plan):
            # janitor#261: BEFORE declining, ask WHOSE text is in the field. The busy check
            # answers only "non-empty", and this log used to assert a cause it never tested —
            # "a permission prompt or other text may be showing" — an enumeration that omits
            # the one cause the janitor itself creates: a command WE typed, SOFT, that has not
            # run. That omission is self-perpetuating: the field is non-empty because we typed
            # into it, so we decline, so nothing drains it, so the session that most needs
            # rescuing is the one least able to receive it.
            ours = fleet_inject.field_holds_our_queued_command(inst.terminal, plan)
            if ours:
                # Finish our own send instead of blocking on it. Enter ALONE — the command is
                # already in the field and is already ours, so this types no new text and
                # cannot concatenate onto a line someone is editing.
                # TRDD-N954KWUC P3 — through the table (reusing THIS beat's pane read), so
                # the Enter is refused if the field drained between the read-back above and
                # now, and never lands on a pane holding a human decision.
                sent = pane_actuate.act(
                    inst.terminal,
                    pane_actuate.Event.OWN_COMMAND_UNSUBMITTED,
                    state=pane,
                    submit_ref=plan,
                    project_dir=inst.project_root,
                    log=lambda m, _t=tag: state.log_line("daemon", f"{_t} {m}"),
                ).status is pane_actuate.OutcomeStatus.DONE
                state.log_line(
                    "daemon",
                    f"session-liveness: {tag} field holds OUR unsubmitted {ours!r} on "
                    f"{plan['channel']} — {'submitted it' if sent else 'could not submit'}; "
                    f"not declining {action}",
                )
                if sent:
                    # Audit only — deliberately NO cooldown stamp. The field should now be
                    # empty, so the very next beat can run the real recovery instead of
                    # waiting out a cooldown this beat did not need to spend.
                    _audit(inst, "submitted_own_queued_command", action,
                           str(plan["channel"]))
                    continue
                # Could NOT submit: this beat TRIED and achieved nothing, so it must stamp
                # the cooldown like any other no-op decision. Auditing without stamping
                # would re-decide and re-audit every 120 s forever — the unbounded-audit
                # failure `_decline` exists to prevent (F9), and an unsubmittable field is
                # by definition a condition that persists across beats.
                _decline("own_queued_command_unsubmittable", action, str(plan["channel"]))
                continue
            state.log_line(
                "daemon",
                f"session-liveness: {tag} INPUT FIELD BUSY on {plan['channel']} — would "
                f"{action}; skipped (text is present that the janitor did not type)",
            )
            _decline("declined_field_busy", action, str(plan["channel"]))
            continue
        if not fire:
            state.log_line(
                "daemon", f"session-liveness:DRY would {action} → {plan['channel']} for {tag}"
            )
            _decline("dry_run", action, str(plan["channel"]))
            continue
        if inst.diagnosis == "retry_wedged":
            # TRDD-WKTD5JTC §1b (empirically measured 2026-08-13): an ESC that breaks a
            # retry-watchdog wedge fires plain `Stop`, NOT `on-stop-failure` (832/832
            # turn-ending API errors trip StopFailure; only 1/53 ESC interrupts do — below
            # the 5.1% chance rate). Nothing else writes rate-limited.flag on this path, so
            # the daemon writes it itself, BEFORE the ESC below — otherwise the wedge breaks
            # and the session then just sits idle, strictly worse than the wedge (which at
            # least made the stall visible).
            fleet_scan.write_rate_limited_flag(inst.project_root, now)
            # TRDD-GXXKAGY6 — a confirmed retry wedge is a 429-shaped wall the ROTATOR is the
            # remedy for, so schedule its tick NOW (the main loop consumes ≤ ~60 s) instead of
            # letting the rotation wait for the next 60 s beat. HEURISTIC (owner decision
            # 2026-09-27, "it depends on the context. use heuristic."): this site counts as a
            # debounced 429 because `retry_wedged` already IS a debounce — the diagnosis only
            # fires after the wedge's attempt number ADVANCED across polls (a multi-observation
            # confirmation), which is the same repeated-evidence bar the rotator's own
            # LIVE_429_DEBOUNCE applies to a raw 429. Scheduling is idempotent + fail-open and
            # the tick still runs every existing guard, so a spurious raise costs at most one
            # early tick. ACCEPTED BEHAVIOR (TRDD-GXXKAGY6 review cure 3, disclosure not a
            # gate): a wedge that outlives the rotation re-raises each liveness beat, and each
            # consume runs a no-op tick (MIN_DWELL_S blocks the switch) that still spawns the
            # rotator subprocess and one usage probe against the rate-limited account — one
            # probe per ~60 s for as long as the wedge persists. Bounded and small; a
            # daemon-side raise-throttle would add state for a cost the dwell guard already
            # caps.
            gs.request_rotator_tick("retry-wedged-esc")
        # TRDD-N954KWUC P3 — the rung's keystrokes now go through the policy table. The
        # caller-supplied payload is what this pure table cannot see: the command the rung
        # resolved and the hard/soft law its DIAGNOSIS dictates (a 15-minute-stale transcript
        # is invisible on screen). `command_plan=plan` fires the very plan built above, so the
        # channel walk and `esc_first` atomicity are byte-identical to before the migration.
        esc_resume = action == "esc_nudge_resume"
        # The instant just BEFORE the ESC, not the beat's `now`: the resume-pending pass compares
        # transcript rows against it to detect activity AFTER our ESC, and `now` is stamped at the
        # start of the beat, up to a whole fleet of pane settles earlier (TRDD-RJJGXPIK round 3).
        esc_at = int(time.time())
        outcome = pane_actuate.act(
            inst.terminal,
            pane_actuate.Event.RECOVERY_RUNG,
            state=pane,
            # TRDD-RJJGXPIK: esc_nudge_resume is TWO acts, not one fused ESC+type plan. This
            # call is the ESC half only (command=None keeps every policy gate of esc_nudge);
            # the resume is typed by `resume_after_esc` below, AFTER reading the composer —
            # CC 2.1.323 puts the interrupted prompt back in the composer on ESC, so a fused
            # plan typed `resume` onto it ("say hiresume").
            command=None if esc_resume else fleet_inject.action_to_command(action),
            esc_first=fr.injection_is_hard(inst.diagnosis),
            command_plan=plan,
            project_dir=inst.project_root,
            log=lambda m, _t=tag: state.log_line("daemon", f"{_t} {m}"),
        )
        resume_out = None
        if esc_resume and outcome.status is pane_actuate.OutcomeStatus.DONE:
            resume_out = pane_actuate.resume_after_esc(
                inst.terminal,
                fleet_inject.action_to_command(action) or "",
                project_dir=inst.project_root,
                log=lambda m, _t=tag: state.log_line("daemon", f"{_t} {m}"),
            )
        # A decision that typed NOTHING must not spend a recovery attempt — that is the
        # `_decline` contract (F9), and spending budget for an action never tried is what
        # walks the ladder to the hard, killing rungs. NOOP = the table refused on what the
        # screen showed; DEFERRED = a human is at the keyboard; NOT TOUCHED = we typed and the
        # channel refused every plan. Only a rung that actually REACHED the pane consumes an
        # attempt, exactly as a bare `fire()` did.
        if outcome.status is pane_actuate.OutcomeStatus.NOOP:
            state.log_line(
                "daemon",
                f"session-liveness: {tag} REFUSED by the pane policy — would {action}; "
                f"the screen does not allow it right now "
                f"(pane={pane.status.kind.value if pane is not None else 'unread'})",
            )
            _decline("policy_refused", action, str(plan["channel"]))
            continue
        if outcome.status is pane_actuate.OutcomeStatus.DEFERRED:
            state.log_line(
                "daemon",
                f"session-liveness: {tag} DEFERRED (user at the keyboard) — would {action}",
            )
            _decline("deferred_presence", action, str(plan["channel"]))
            continue
        if not outcome.touched:
            # The table said type, the loop typed, and `fleet_inject.fire` accepted nothing —
            # a dead channel, not a failed action. `status` reports FAILED here, exactly as it
            # does for a rung that landed and did not take, so keying the attempt counter on
            # the status word would charge this pane for a keystroke it never received and
            # march the ladder toward `relaunch`/kill on a transient channel fault.
            state.log_line(
                "daemon",
                f"session-liveness: {tag} NOT DELIVERED — would {action}; the channel accepted nothing",
            )
            _decline("channel_rejected", action, str(plan["channel"]))
            continue
        ok = outcome.status is pane_actuate.OutcomeStatus.DONE
        if resume_out is not None:
            # TRDD-RJJGXPIK: the ESC landed; book-keep the resume half (resume_sent on
            # RESUMED, a resume-pending marker when it did not land) — see _after_esc_resume.
            _after_esc_resume(
                inst, resume_out, tag=tag, channel=str(plan["channel"]), now=now, identity=identity,
                esc_at=esc_at,
            )
        _write_recovery_state(
            sf, {"attempts": attempts + 1, "last_ts": now, "identity": identity}
        )
        # `pane=<kind>` is what makes "did an ESC-only rung land at a WORKING pane?" answerable
        # from the log (TRDD-KE88RIKX box 6). `tag` carries the session DIAGNOSIS (`[frozen]`),
        # which is a different axis: the pane class is what the policy table branches on, and
        # without it the acceptance criterion names a field the evidence never recorded.
        state.log_line(
            "daemon",
            f"session-liveness: {'FIRED' if ok else 'FIRE-FAILED'} {action} → "
            f"{plan['channel']} for {tag} "
            f"pane={pane.status.kind.value if pane is not None else 'unread'}",
        )
        _audit(inst, "fired" if ok else "fire_failed", action, str(plan["channel"]))

    # TRDD-RJJGXPIK: finish any `resume` whose ESC landed on an earlier beat but whose typing
    # did not (the marker outlives the episode wipe). Before the wake pass; only the resume
    # half, never a new ESC.
    _resume_pending_pass(fleet, now, fire=fire)
    # The FREE half of the rate-limit recovery (TRDD-X07E7HTN, D1 v1). Same scanned fleet,
    # same beat — so it inherits the SESSION_LIVENESS_ENABLED gate above AND the typing gate
    # (the whole beat already returned if the user is at the keyboard). DEFAULT-OFF.
    _resume_wake_pass(fleet, now, fire=fire)


# TRDD-RJJGXPIK continuity backstop for `esc_nudge_resume`. The ESC aborts the turn, so the pane
# stops looking wedged and `diagnose_root` wipes the episode state; a resume that did not land
# would then never be re-sent. A separate `resume-pending.json` marker (fleet_scan) survives that
# wipe, and `_resume_pending_pass` re-runs ONLY the resume half — never a new ESC — on later beats.
_RESUME_PENDING_MAX_TRIES = 3
# A marker older than this is abandoned: the screen has been un-typable or the human present
# for an hour, and a stale resume typed into whatever the pane became by then is worse than
# none. Expiring without RESUMED raises the same HIGH alert as running out of tries — a silent
# lapse would leave an idle session nobody was told about (TRDD-RJJGXPIK round 3).
_RESUME_PENDING_MAX_AGE_S = 3600
# Consecutive beats the pane sat on a screen `resume` cannot be typed into (a menu, an
# unreadable composer, a dialog) before the stall is reported once; such beats spend no try.
_RESUME_PENDING_NOT_TYPABLE_BEATS = 3


def _ledger_record(root: str | None, *, sev: str, code: str, msg: str) -> None:
    """One findings-ledger line for a project. A ledger fault must never break the beat, but it
    is written to daemon.log so a lost alert is not invisible."""
    try:
        findings_ledger.record(sev=sev, code=code, src="daemon", msg=msg, project_dir=root)
    except Exception as exc:  # noqa: BLE001 -- a finding write must never crash the beat
        state.log_line("daemon", f"session-liveness: findings ledger write FAILED ({code}): {exc}")


def _resume_stall_alert(root: str, tag: str, msg: str) -> None:
    """The one HIGH alert for an idle session whose `resume` never landed: a daemon.log line
    naming the project plus a findings-ledger entry. Shared by every give-up path."""
    state.log_line("daemon", f"session-liveness: {tag} GIVING UP on the resume: {msg}")
    _ledger_record(root, sev="HIGH", code="FLEET-RESUME-STALL", msg=msg)


def _after_esc_resume(
    inst,
    resume_out: "pane_actuate.Outcome",
    *,
    tag: str,
    channel: str,
    now: int,
    identity: str,
    esc_at: int,
) -> None:
    """Book-keep the outcome of `pane_actuate.resume_after_esc` right after its ESC landed
    (TRDD-RJJGXPIK): `resume_sent` once the resume was submitted (or can never be, on a
    write-only channel), nothing when the session is already working, and otherwise a
    resume-pending marker so a later beat can finish the job. `tries` counts only failures
    that reached the typing logic — a screen that could not be typed into, or a human at the
    keyboard, attempted nothing and must not burn the retry budget. `esc_at` is the instant
    just before the ESC, the reference the retry pass measures later activity against."""
    root = inst.project_root
    observed = resume_out.observed
    if pane_actuate.RESUMED in observed:
        fleet_scan.write_resume_pending(root, None)
        fleet_scan.mark_retry_wedge_resume_sent(root, now)
        return
    if pane_actuate.NO_READBACK in observed:
        # Resume is impossible here, so mark the episode as resumed: later beats then take the
        # plain ESC-only `esc_nudge`, and this alert is raised once per episode, not per beat.
        fleet_scan.mark_retry_wedge_resume_sent(root, now)
        msg = f"resume not possible on channel {channel} — ESC only"
        state.log_line("daemon", f"session-liveness: WARNING {tag} {msg}")
        _ledger_record(root, sev="MEDIUM", code="FLEET-RESUME-NO-READBACK", msg=msg)
        return
    if "working" in observed:
        fleet_scan.write_resume_pending(root, None)
        return
    not_typable = pane_actuate.NOT_TYPABLE in observed
    typed_failure = resume_out.status is pane_actuate.OutcomeStatus.FAILED and not not_typable
    fleet_scan.write_resume_pending(
        root,
        {
            "esc_at": esc_at,
            "tries": 1 if typed_failure else 0,
            "not_typable_beats": 1 if not_typable else 0,
            "alerted": False,
            "last_try_at": now,
            "identity": identity,
        },
    )
    state.log_line(
        "daemon",
        f"session-liveness: {tag} ESC landed but `resume` was NOT submitted "
        f"({resume_out.status.value}) — resume-pending marker written, a later beat retries",
    )


def _resume_pending_pass(fleet: list, now: int, *, fire: bool) -> None:
    """Re-run ONLY the resume half for panes whose ESC landed on an earlier beat but whose
    resume did not (TRDD-RJJGXPIK). One try per beat, at most `_RESUME_PENDING_MAX_TRIES`
    failed tries, and never a new ESC. Cleared on RESUMED or when the pane is WORKING; after
    the last failed try, on expiry, or after `_RESUME_PENDING_NOT_TYPABLE_BEATS` beats on a
    non-typable screen, a findings-ledger alert and a daemon.log line name the project, so a
    session left idle is never silent. The marker is dropped, with a log line, when the session
    changed occupant, was opted out (`unarmed`/`server_owned`/`dead`, a `disarmed.flag`, the
    kill switch), or showed user/assistant activity newer than the ESC (a human or the cron
    resume already got it going: typing `resume` now would land on a live conversation)."""
    if not fire:
        return
    for inst in fleet:
        root = inst.project_root
        if not root or not inst.terminal:
            continue
        pend = fleet_scan.read_resume_pending(root)
        if pend is None:
            continue
        name = os.path.basename(root)
        tag = f"{name} [resume-pending]"

        def _drop(why: str, *, _root=root, _tag=tag) -> None:
            state.log_line("daemon", f"session-liveness: {_tag} {why} — resume-pending marker dropped")
            fleet_scan.write_resume_pending(_root, None)

        identity = _session_identity(inst)
        if pend.get("identity") != identity:
            # A restarted session (new pid/tty) is a different occupant: typing the old one's
            # pending resume into it would be a stray keystroke it never asked for.
            _drop(f"session identity changed ({pend.get('identity')!r} -> {identity!r})")
            continue
        # The same opt-outs the main loop honours: an unarmed/server-owned/dead session is never
        # touched, a `disarmed.flag` project is sacrosanct, and the kill switch is the machine-
        # wide stop. (No pause flag exists any more — owner directive 2026-07-31.)
        if inst.diagnosis in ("unarmed", "server_owned", "dead"):
            _drop(f"diagnosis is {inst.diagnosis}")
            continue
        if (Path(root) / ".janitor" / "state" / state.DISARMED_FLAG).is_file():
            _drop("project is disarmed")
            continue
        if gs.kill_switch_present():
            _drop("kill switch is set")
            continue
        esc_at = state.coerce_int(str(pend.get("esc_at", 0)), 0, detector_name="resume-pending", var_name="esc_at")
        tries = state.coerce_int(str(pend.get("tries", 0)), 0, detector_name="resume-pending", var_name="tries")
        not_typable_beats = state.coerce_int(
            str(pend.get("not_typable_beats", 0)), 0, detector_name="resume-pending", var_name="not_typable_beats"
        )
        last_try_at = state.coerce_int(
            str(pend.get("last_try_at", 0)), 0, detector_name="resume-pending", var_name="last_try_at"
        )
        alerted = pend.get("alerted") is True
        if now - esc_at > _RESUME_PENDING_MAX_AGE_S:
            if not alerted:
                _resume_stall_alert(
                    root,
                    tag,
                    f"ESC aborted the turn but `resume` was never submitted within {now - esc_at}s — "
                    "the session is idle, a human must resume it",
                )
            _drop(f"expired after {now - esc_at}s")
            continue
        if last_try_at >= now:
            continue  # the beat that wrote it: one beat apart, never twice in the same beat
        if fleet_scan.transcript_activity_since(root, esc_at):
            _drop("the session showed activity after the ESC, so it is no longer idle")
            continue
        out = pane_actuate.resume_after_esc(
            inst.terminal,
            fleet_inject.action_to_command("esc_nudge_resume") or "",
            project_dir=root,
            log=lambda m, _t=tag: state.log_line("daemon", f"{_t} {m}"),
            after_esc=False,
        )
        observed = out.observed
        if pane_actuate.RESUMED in observed:
            state.log_line("daemon", f"session-liveness: {tag} resume submitted on the retry beat")
            fleet_scan.write_resume_pending(root, None)
            fleet_scan.mark_retry_wedge_resume_sent(root, now)
            continue
        if "working" in observed or pane_actuate.NO_READBACK in observed:
            fleet_scan.write_resume_pending(root, None)  # recovered by itself / cannot be verified
            continue
        if out.status is not pane_actuate.OutcomeStatus.FAILED:
            continue  # deferred to a human: no try spent, nothing changed
        marker = {
            "esc_at": esc_at, "tries": tries, "not_typable_beats": not_typable_beats,
            "alerted": alerted, "last_try_at": now, "identity": identity,
        }
        if pane_actuate.NOT_TYPABLE in observed:
            # Nothing was attempted, so no try is spent — but a pane parked on a menu or dialog
            # for several beats in a row is an idle session nobody knows about: alert ONCE.
            marker["not_typable_beats"] = not_typable_beats + 1
            if marker["not_typable_beats"] >= _RESUME_PENDING_NOT_TYPABLE_BEATS and not alerted:
                _resume_stall_alert(
                    root,
                    tag,
                    f"ESC aborted the turn but the screen has not allowed `resume` for "
                    f"{marker['not_typable_beats']} beats in a row — the session is idle, a human must resume it",
                )
                marker["alerted"] = True
            fleet_scan.write_resume_pending(root, marker)
            continue
        marker["not_typable_beats"] = 0  # a typable screen again: the NOT_TYPABLE streak is broken
        marker["tries"] = tries + 1
        if marker["tries"] >= _RESUME_PENDING_MAX_TRIES:
            _resume_stall_alert(
                root,
                tag,
                f"ESC aborted the turn but `resume` could not be submitted after {marker['tries']} tries — "
                "the session is idle, a human must resume it",
            )
            fleet_scan.write_resume_pending(root, None)
            continue
        fleet_scan.write_resume_pending(root, marker)


# Daemon-owned rate-limit RESUME wake (TRDD-X07E7HTN, D1 v1) — env knob + window key.
_RATELIMIT_WAKE_ENABLED_ENV = "CLAUDE_PLUGIN_OPTION_DAEMON_RATELIMIT_WAKE_ENABLED"
# How long after a rotation its "the wall was just removed" evidence stays actionable. One
# beat is the intent; this is deliberately a few beats so a rotation landing mid-scan is not
# missed, and short enough that a stale stamp cannot authorize a wake hours later.
_ROTATION_WAKE_WINDOW_S = 600


def _rate_limit_window_key(sd: Path, flag: Path) -> int:
    """A STABLE per-rate-limit-window key for the resume-wake dedupe (TRDD-X07E7HTN).

    Prefer `rate-limited-since.ts` (written by on-stop-failure alongside the flag); fall back
    to the flag's own mtime when the since-file is absent/0 (clock skew). A NEW limit writes a
    NEW value → a new window → a legitimately-repeated resume is NOT swallowed. Returns 0 only
    when neither is readable — the caller treats that as "cannot key this window" and stamps
    nothing (fail-open toward the cron fallback)."""
    since = state.read_int_state(sd / state.RATE_LIMITED_SINCE_FILE, 0)
    if since > 0:
        return since
    try:
        return int(flag.stat().st_mtime)
    except OSError:
        return 0


def _rotation_esc_pass(fleet: list, now: int, *, fire: bool) -> None:
    """Rotation-triggered ESC for panes wedged in Claude Code's retry watchdog
    (TRDD-NACCL0CB — owner ruling 2026-09-02: "the very moment you switch/rotate the
    account, inject ESC to all claude code instances with the red error").

    Why a separate pass, and why it needs no diagnosis:
    - The retry-watchdog wedge (`Retrying in … attempt N/M`) keeps the turn alive, so nothing
      writes `rate-limited.flag` and `_resume_wake_pass` cannot see it; and a typed command
      into that pane only buffers (TRDD-P7WU40G9). ESC is the one actuation that works.
    - The `retry_wedged` diagnosis needs an attempt number that ADVANCES across polls AND a stale
      transcript (≥ 15 min) — or, via the fast lane (TRDD-RJJGXPIK), a second-scale countdown
      byte-identical for ≥ 100 s on a transcript quiet ≥ 60 s mid-turn. A weekly-window wall reads `Retrying in 5h … attempt 1/5`
      for five hours: measured 2026-09-02, the daemon had produced 0 `retry_wedged`
      diagnoses in its whole history. So this pass reads the pane NOW and keys on the
      signature at the frame's tail instead.
    - It runs BEFORE the typing gate: the pane's input line is blocked, so the ESC cannot
      land under a human's fingers, and the gate is machine-wide HID idle — the owner typing
      in a DIFFERENT session was what deferred the ESC for 12 minutes.

    Guards that stay: `unarmed` / `server_owned` / `dead` are never touched, a pane holding
    a human decision is left alone, one ESC per pane per rotation, and only within
    `_ROTATION_WAKE_WINDOW_S` of the switch. `rate-limited.flag` is written before the ESC for
    the same reason the `retry_wedged` rung writes it: the ESC ends the turn with a plain Stop,
    and the flag is what makes dispatch emit the resume instead of leaving the pane idle.
    Fail-open throughout: an unreadable pane or a channel-less terminal is logged and skipped.
    """
    if not gs.rotation_succeeded_within(_ROTATION_WAKE_WINDOW_S, now=now):
        return
    epoch = gs.rotation_success_epoch()
    if epoch is None:
        return
    for inst in fleet:
        root = inst.project_root
        if not root or inst.diagnosis in ("unarmed", "server_owned", "dead"):
            continue
        if getattr(inst, "awaiting_user", False):
            continue
        label = os.path.basename(root)
        sd = Path(root) / ".janitor" / "state"
        dedupe = sd / state.DAEMON_ROTATION_ESC_FILE
        if state.read_int_state(dedupe, 0) == epoch:
            continue  # this pane already got its ESC for THIS rotation
        pane = pane_state.read(inst.terminal)
        if pane is None:
            state.log_line("daemon", f"rotation-esc: cannot read the pane for {label} — skipped")
            continue
        if pane.status.kind != pane_state.StatusKind.RETRY_WEDGE:
            continue  # no retry wedge on screen — the rotation has nothing to unblock here
        attempt = pane.status.attempt
        plan = fleet_inject.build_esc_plan(inst.terminal)
        if plan is None:
            state.log_line("daemon", f"rotation-esc: {label} is wedged but has no ESC channel — skipped")
            continue
        if not fire:
            state.log_line(
                "daemon",
                f"rotation-esc:DRY would ESC → {plan['channel']} for {label} (attempt {attempt} on screen)",
            )
            continue
        # Written BEFORE the ESC and NOT retracted when nothing lands. The ordering is
        # deliberate: the ESC ends the turn immediately, so writing the flag afterwards races
        # dispatch reading it. Leaving it when the channel accepted nothing is safe rather than
        # sloppy — a pane that got no ESC is still wedged, and a wedged pane's REPL is mid-turn,
        # so no cron fire can consume the flag until it unwedges. At that point the flag is
        # TRUE (the pane really was rate-limited) and the resume is the right response. The
        # flag is also single-consumer by contract — only dispatch clears it — so the daemon
        # deleting one it wrote would race the very reader the ordering above protects.
        fleet_scan.write_rate_limited_flag(root, now)
        # TRDD-N954KWUC P3 — the table turns this single blind ESC into the WEDGE's own ESC
        # law: 1 + one per queued command (TRDD-3T9HQEQ6's queue flush), each verified by
        # re-reading until the wedge is actually gone. The pane read above is reused, so the
        # FIRST capture is free — but verification is not: `execute` re-reads after every press
        # and once more while it waits for the last one to take, each read preceded by
        # `pane_actuate._SETTLE_S`. Proposal §5's one-capture-per-pane-per-beat therefore no
        # longer holds for any verifiable step, and the daemon beat is single-threaded, so this
        # pass now costs real wall-clock per wedged pane. That is the price of not typing blind;
        # bounding it is TRDD-N954KWUC's own follow-up, not something to paper over here.
        outcome = pane_actuate.act(
            inst.terminal,
            pane_actuate.Event.ROTATION_LANDED,
            state=pane,
            command_plan=plan,
            project_dir=root,
            log=lambda m, _l=label: state.log_line("daemon", f"rotation-esc: {_l} {m}"),
        )
        # "One ESC per pane per rotation" counts ATTEMPTS, not successes. Stamp whenever the
        # actuator actually typed — DONE (the wedge cleared) and FAILED (it did not) both sent
        # keystrokes. Stamping only on DONE would re-ESC a pane the ESC cannot clear on every
        # liveness beat AND every 60 s rotator tick for the whole rotation window: a weekly
        # wall reads `Retrying in 5h` unchanged for hours, so the "failure" is permanent and the
        # retry is unbounded. That is the blind repeated keystroke this TRDD exists to kill, and
        # each extra press risks landing on an already-empty prompt, which opens the rewind menu.
        # Key on `touched` — "a keystroke was accepted by the channel" — never on `status`.
        # `status` cannot carry this: FAILED means the pane never reached WEDGE_GONE, which
        # happens BOTH when we pressed a live pane that stayed wedged (stamp: we already spent
        # this rotation's attempt) AND when every press went into a channel that could not be
        # built (do NOT stamp: nothing was sent, and stamping would cost this pane its unwedge
        # for the rest of the rotation window). NOOP and DEFERRED land nothing by construction.
        # `steps_done` is no substitute either — on failure it is the step INDEX, so a
        # single-step flush reports 0 even after pressing.
        if outcome.touched:
            sd.mkdir(parents=True, exist_ok=True)
            state.atomic_write(dedupe, str(epoch))
        # The status word, not a FIRED/FIRE-FAILED binary: a REFUSED (noop) and a FAILED are
        # different facts for the human reading this log, and collapsing them is how a policy
        # decision gets misread as a broken channel.
        state.log_line(
            "daemon",
            f"rotation-esc: {outcome.status.value.upper()} ESC → {plan['channel']} for {label} "
            f"(retry attempt {attempt} on screen, rotation {now - epoch}s ago)",
        )


def _resume_wake_pass(fleet: list, now: int, *, fire: bool) -> None:
    """Daemon-owned rate-limit RESUME wake (TRDD-X07E7HTN, D1 v1) — the FREE half of the
    rate-limit recovery, so an injectable rate-limited session's cron can leave the paid
    FAST poll.

    The FAST `*/5` cron a rate-limited session sits in exists only to catch the moment the
    API clears and emit [janitor-resume] — dozens of ~$0.76 quiet model turns across a
    multi-hour limit. This pass does that half with NO model attached: for every non-frozen,
    injectable, rate-limited instance it types the `/janitor-resume` SLASH COMMAND (soft
    enqueue) into the pane and stamps `daemon-wake-covered.ts`, so that session's cron may
    demote off FAST (the arm handshake, MF4). The cron stays armed as the fail-open fallback,
    and the single-consumer `rate-limited.flag` (only dispatch clears it) means the daemon
    inject and a cron fire can never double-resume — whichever runs `/janitor-resume` first
    clears the flag; the other no-ops.

    DEFAULT-OFF (`CLAUDE_PLUGIN_OPTION_DAEMON_RATELIMIT_WAKE_ENABLED`): until opted in the
    cron is the only trigger, exactly as today. Fail-open throughout.

    MF1 — reconciled with esc_nudge: a `frozen` pane is handled ONLY by the recovery loop's
    ESC-only esc_nudge (typing a command into a frozen pane buffers on the retry-blocked input
    line and floods, TRDD-P7WU40G9). This pass therefore targets ONLY `healthy` instances —
    the one non-frozen state a rate-limited pane reaches (`server_owned`/`unarmed`/`dead` are
    hands-off; `version_mismatch`/`cron_dead` are owned by the recovery loop above and never
    coincide with a rate-limit flag) — so it can never double-actuate an instance the recovery
    loop is already driving, and it fires only once the diagnosis has flipped off `frozen`.
    MF2 — actuation is the `/janitor-resume` COMMAND, never the bare [janitor-resume] marker
    (a typed marker is defanged content — dispatch._defang_foreign_markers). The command turn
    is self-verifying for reachability (it completes only when the API is reachable).
    MF3 — the wake-dedupe + coverage-stamp writes take the per-project `detector.lock`; this
    pass runs NO detector and touches NO `last-run-*.ts` / seen-file, so no dedupe can corrupt.
    """
    # THE DEFAULT DECISION (TRDD-UA4FAX67, owner failure report item 4). The PERIODIC pass
    # stays default-OFF: it sweeps every rate-limited pane on a timer, with no evidence the
    # limit has lifted, so most of its injects would be typed at a wall that is still there.
    #
    # A rotation is different in kind, and that is why it overrides the knob. It is positive,
    # causal, freshly-timestamped evidence that the exact thing blocking those panes was just
    # removed — the case the owner reported, where the credential swap succeeded and the pane
    # sat blocked anyway. Scope stays narrow: only within `_ROTATION_WAKE_WINDOW_S` of the
    # switch, and every MF1..MF4 guard below is untouched (healthy-only, no trailing enqueue,
    # not awaiting a human, injectable pane, per-project lock). Frozen panes remain the
    # recovery loop's ESC-only esc_nudge (P7WU40G9) — a typed command floods a frozen input.
    if not state.is_truthy_env(_RATELIMIT_WAKE_ENABLED_ENV, False) and not gs.rotation_succeeded_within(
        _ROTATION_WAKE_WINDOW_S, now=int(time.time())
    ):
        return
    for inst in fleet:
        root = inst.project_root
        if not root:
            continue
        # ONLY `healthy` — see MF1 in the docstring. Excludes frozen (esc_nudge owns it),
        # server_owned/unarmed/dead (hands-off), and version_mismatch/cron_dead (recovery-loop
        # owned + never rate-limited). This is the disjointness guarantee with the loop above.
        if inst.diagnosis != "healthy":
            continue
        sd = Path(root) / ".janitor" / "state"
        flag = sd / state.RATE_LIMITED_FLAG
        if not flag.is_file():
            continue  # not rate-limited → nothing to wake
        # A queued-but-unexecuted command at the pane's tail means a soft inject would only
        # pile up (the "janitor keeps printing commands" wedge, TRDD-8DR0X08A). Skip entirely —
        # NO coverage stamp — so dispatch keeps FAST and the cron stays the trigger.
        if getattr(inst, "trailing_enqueues", 0) >= 1:
            continue
        # Parked on a HUMAN decision (TRDD-8IZ8COQ8) — same reasoning as the recovery
        # beat: a rate-limited session that is ALSO holding an approval dialog must not be
        # typed into. No coverage stamp, so dispatch keeps FAST and the cron stays the
        # trigger; the human answering the prompt is what unblocks it.
        if getattr(inst, "awaiting_user", False):
            continue
        # Build the resume injection (soft enqueue). None ⇒ un-injectable pane (plain / VS Code
        # / ssh — no resolvable terminal): we CANNOT prove a wake, so stamp NO coverage and
        # dispatch keeps this session FAST (MF4 fail-open — the cron is its only trigger).
        plan = fleet_inject.build_injection(inst.terminal, "resume", esc_first=False)
        if plan is None:
            continue
        with gs.detector_lock(sd) as held:
            if not held:
                continue  # the cron (or a concurrent beat) holds this project's writer lock
            since = _rate_limit_window_key(sd, flag)
            if since <= 0:
                continue  # cannot key this window (no since, unreadable mtime) — fail-open
            dedupe = sd / state.DAEMON_RESUME_WAKE_FILE
            covered = sd / state.DAEMON_WAKE_COVERED_FILE
            label = os.path.basename(root)
            if state.read_int_state(dedupe, 0) != since:
                # A NEW rate-limit window (or the first inject) — deliver ONE /janitor-resume.
                if not fire:
                    state.log_line(
                        "daemon",
                        f"resume-wake:DRY would /janitor-resume → {plan['channel']} for {label}",
                    )
                    continue
                # TRDD-N954KWUC P3 — through the table. A pane showing a retry wedge or a
                # pending human decision now REFUSES this soft `/janitor-resume` instead of
                # queueing it behind the wall; no dedupe/coverage stamp is written then, so
                # dispatch keeps this session on the FAST cron (MF4 fail-open) and the cron
                # stays the trigger — the same shape the pre-existing guards above take.
                outcome = pane_actuate.act(
                    inst.terminal,
                    pane_actuate.Event.RESUME_WAKE,
                    command=fleet_inject.action_to_command("resume"),
                    command_plan=plan,
                    project_dir=root,
                    log=lambda m, _l=label: state.log_line("daemon", f"resume-wake: {_l} {m}"),
                )
                if outcome.status is pane_actuate.OutcomeStatus.DONE:
                    state.atomic_write(dedupe, str(since))  # dedupe: injected for THIS window
                    state.atomic_write(covered, str(now))   # coverage PROVEN → dispatch may demote
                    state.log_line(
                        "daemon", f"resume-wake: FIRED /janitor-resume → {plan['channel']} for {label}"
                    )
                else:
                    # The status word, not a binary: a policy refusal (NOOP) and a broken channel
                    # (FAILED) are different facts for the reader of this log (TRDD-C0RSMPRG).
                    state.log_line(
                        "daemon",
                        f"resume-wake: {outcome.status.value.upper()} /janitor-resume → "
                        f"{plan['channel']} for {label} (touched={outcome.touched})",
                    )
            else:
                # Already injected /janitor-resume for THIS window; the enqueued command is the
                # armed wake. Re-stamp coverage EVERY beat so the session's cron stays demoted
                # while the daemon keeps covering it (dispatch requires a FRESH stamp). Overwrite,
                # not append — the file just holds the latest ts, so it stays bounded (S3/S4).
                state.atomic_write(covered, str(now))


def _fire_fleet_stop(inst, plan: dict, flag_state: str, now: int) -> None:
    """Fire ONE fleet-stop injection through the validated tmux/iTerm channel, stamp on
    a successful fire (so a held flag hits each session once), and F3-audit (fail-open).
    Extracted from task_fleet_stop so the beat stays under the complexity cap; `inst`
    is the fleet Instance (for audit fields) or None."""
    # SOFT (no ESC, TRDD-0GPQROC1): a machine-wide pause/disarm should land at each
    # session's turn boundary — the enqueued command runs when the turn ends, so the
    # stop never destroys in-flight work (user directive 2026-07-10).
    #
    # EXCEPT a FROZEN target (code-review finding, 2026-07-11): a wedged turn never
    # ends, so a softly-typed /janitor-disarm would sit in its input queue forever —
    # yet fire() succeeds, record_fleet_injection stamps (pid, flag) as delivered, and
    # the stop is NEVER retried while the flag is held. The frozen session's cron would
    # keep firing billable turns straight through a machine-wide stop. The ESC IS the
    # unwedge, so reuse the SAME policy the gentle-recovery path uses (fleet_recovery.
    # injection_is_hard) instead of hard-coding soft. `inst` is None only when the
    # scanned fleet lost the pid between scan and fire — then stay soft (no diagnosis
    # to justify killing a turn).
    esc_first = fr.injection_is_hard(inst.diagnosis) if inst is not None else False
    cmd_plan = fleet_restart.command_injection_plan(
        plan["terminal"], plan["command"], esc_first=esc_first
    )
    if cmd_plan is None:
        state.log_line(
            "daemon",
            f"fleet-stop: pid {plan['pid']} UNREACHABLE ({plan['terminal']}) — "
            f"would {plan['command']}; skipped (no injection channel)",
        )
        return
    # TRDD-N954KWUC P3 — through the policy table. `esc_first` (the frozen-target unwedge)
    # and the command are the caller's payload; the table adds what only the SCREEN knows:
    # a wedged pane gets the full 1+queued ESC flush before the stop command instead of one
    # ESC, and a pane holding a human decision is left alone. A soft stop into a WORKING pane
    # is still allowed — it lands at the turn boundary and destroys no in-flight work (owner
    # directive 2026-07-10), which is exactly why this path was designed soft.
    ok = pane_actuate.act(
        plan["terminal"],
        pane_actuate.Event.STOP_FLAG,
        command=str(plan["command"]),
        esc_first=esc_first,
        command_plan=cmd_plan,
        project_dir=inst.project_root if inst is not None else None,
        # FAIL-OPEN, and only here: a stop must arrive even on a beat its pane cannot be read.
        # The table's default refuses to type into a readable-but-unanswering pane, which is
        # right for a keystroke that starts work and wrong for one that ends it — the kill
        # switch would stop propagating fleet-wide the moment pane capture broke, silently.
        fail_open=True,
        log=lambda m: state.log_line("daemon", f"fleet-stop: pid {plan['pid']} {m}"),
    ).status is pane_actuate.OutcomeStatus.DONE
    if ok:
        # Stamp ONLY on a successful fire, so a transient fire failure retries next beat.
        gs.record_fleet_injection(plan["pid"], flag_state, now)
    state.log_line(
        "daemon",
        f"fleet-stop: {'FIRED' if ok else 'FIRE-FAILED'} {plan['command']} → "
        f"{cmd_plan['channel']} for pid {plan['pid']} [{flag_state}]",
    )
    if inst is not None:
        try:
            ra.record_recovery(
                ts=now,
                project_root=inst.project_root,
                pid=inst.pid,
                tty=inst.tty,
                diagnosis=inst.diagnosis,
                rung=f"fleet-stop:{flag_state}",
                channel=str(cmd_plan["channel"]),
                outcome="fired" if ok else "fire_failed",
            )
        # WHY (TRDD-SWQXCIOS): record_recovery never raises (its whole body is one try), so only the
        # argument reads above (inst fields, cmd_plan channel) can fail. The audit is a side-channel.
        except Exception as exc:  # noqa: BLE001 -- an audit fault must NEVER crash the beat
            _log_swallowed("fleet-stop audit", exc)


def task_fleet_stop() -> None:
    """Daemon-driven fleet disarm/pause beat (TRDD-ME8V2YJF): when the machine-wide
    disarm (kill-switch) or pause flag is set, type the STOP command into every OTHER
    running janitor session so an ALREADY-armed fleet stops with NO human present — the
    reach-every-session half of the self-disarm story (RQ9FIFX6 is the in-session half,
    inert on crons baked before it shipped). REUSES the freeze-recovery machinery:
    fleet_scan discovery + the validated tmux/iTerm channel (fleet_restart) + fleet_inject.fire.

    SAFETY (three gates, mirroring the hard-restart rungs):
    1. DEFAULT-OFF — CLAUDE_PLUGIN_OPTION_FLEET_STOP_ENABLED=1 to arm. Typing into
       another session's pane is powerful, so it ships INERT (no-op until opted in).
    2. NEVER this process, the daemon, a non-claude pid, or a session whose transcript
       is ADVANCING (inst.active → the user's live work) — fleet_stop.is_injectable.
    3. DEDUPE per (pid, flag): a held flag injects each session exactly once
       (global_state stamps); clearing the flag forgets the stamps so a re-set re-injects.
    Never raises — a scan fault logs and returns.
    """
    if not fleet_stop.fleet_stop_enabled():
        return  # dormant until the user opts in — the whole capability ships inert
    flag_state = gs.fleet_stop_flag_state()
    if flag_state is None:
        # No fleet-stop flag set → forget every stamp so a FUTURE disarm/pause re-injects
        # each session fresh (else a stamp from a prior flag would suppress the next one).
        gs.clear_fleet_injections(None)
        return
    now = int(time.time())
    try:
        fleet = fleet_scan.gather_fleet(now=now)
    except Exception as exc:  # noqa: BLE001 - a scan error must never kill the beat
        state.log_line("daemon", f"fleet-stop: fleet scan failed: {exc}")
        return
    by_pid = {i.pid: i for i in fleet}
    sessions = [
        {
            "pid": i.pid,
            "command": i.command,
            "terminal": i.terminal,
            # Harness agents a live server owns get their global control from the
            # SERVER, never from this daemon's injection (TRDD-PZLVT2RN).
            "server_owned": i.diagnosis == "server_owned",
            # F2 delivery honesty: the selector refuses to enqueue a stop at a
            # frozen session (a stalled queue never delivers it) — see fleet_stop.
            "diagnosis": i.diagnosis,
        }
        for i in fleet
    ]
    # THE TYPING GATE (TRDD-6Q0OYYYH): while the human is at the keyboard (any HID event
    # within the presence window) EVERY session counts user-active — the stop-flag is held,
    # so deferring costs nothing (the next beat injects once they step away), while typing
    # a stop command under a working human is exactly the disturbance the owner banned.
    hid = user_intent.hid_idle_seconds()
    typing_now = hid is not None and hid <= user_intent.USER_PRESENT_IDLE_S
    plans = fleet_stop.select_stop_targets(
        sessions,
        flag_state=flag_state,
        self_pid=os.getpid(),
        daemon_pid=gs.daemon_pid(),
        already_injected=gs.fleet_injections_seen(),
        user_active_pids={i.pid for i in fleet} if typing_now
        else {i.pid for i in fleet if i.active},
    )
    for p in plans:
        _fire_fleet_stop(by_pid.get(p["pid"]), p, flag_state, now)


def task_oauth_recovery() -> None:
    """Switch the account after a rate limit, when a session asked for it.

    TRDD-6054NY8H, USER decision #2: *the daemon owns retry, because it must survive even
    the background process.*

    The mod of a session that died of a rate limit writes the request and starts nothing
    (hooks/turns/register.ts, askForRecovery). The rotation must happen outside a Claude turn,
    and a heartbeat fire IS a turn, so `dispatch` cannot own it. The daemon can: it is a plain
    background process, the 429 cannot reach it, and it is still here when the session is gone.
    Without it the account stays rate-limited until the window resets, which on a spent 7-day
    window is days.

    Running `auto` is SAFE BY CONSTRUCTION, which is what keeps this simple: it is
    self-guarding (no live credential, no SAFE alternate, or an anti-thrash dwell ⇒ no-op).
    So a session that still runs the Python hook of an older version, which starts a rotator
    of its own beside the request, costs at most one redundant no-op, and a second run cannot
    strand a session on an account near its own limit.
    """
    try:
        marker = gs.global_state_dir().parent / "oauth-rotator" / "recovery-requested.ts"
        if not marker.is_file():
            return
        opt_in = marker.parent / "opt-in.flag"
        if not opt_in.exists():
            # Rotation was disabled between the request and now. Drop the request rather than
            # act on it — an opt-in that stopped applying must not be honoured retroactively,
            # and on macOS reading a credential can raise a keychain prompt.
            with contextlib.suppress(Exception):
                marker.unlink()
            return
        try:
            requested = int((marker.read_text(encoding="utf-8") or "0").strip() or "0")
        except Exception:  # noqa: BLE001 — an unreadable marker is still a request
            requested = 0
        age = int(time.time()) - requested
        if 0 <= age < _OAUTH_RECOVERY_GRACE_S:
            return  # left to someone else; off since the mod starts no rotator of its own
    except Exception as exc:  # noqa: BLE001 — never let recovery bookkeeping kill the daemon
        state.log_line("daemon", f"  oauth-recovery: skipped: {exc}")
        return

    rotator = Path(__file__).resolve().parent / "oauth_rotator" / "rotator.py"
    if not rotator.is_file():
        with contextlib.suppress(Exception):
            marker.unlink()
        return
    state.log_line(
        "daemon", f"  oauth-recovery: servicing a {age}s-old request"
    )
    try:
        # `run_subprocess` never raises and returns None on timeout / missing binary, so the
        # None branch below is the real "the retry did not happen" signal, not an exception.
        proc = state.run_subprocess(
            ["uv", "run", "--script", "--quiet", str(rotator), "auto"], timeout=300,
        )
        rc = "timed out or uv missing" if proc is None else f"exited {proc.returncode}"
        state.log_line("daemon", f"  oauth-recovery: rotator auto {rc}")
    except Exception as exc:  # noqa: BLE001 — a failed retry must not kill the daemon
        state.log_line("daemon", f"  oauth-recovery: rotator auto failed: {exc}")
    # Clear either way. The marker records that a recovery was REQUESTED, not that one is
    # owed forever: leaving it after a failed attempt would re-run `auto` every 120s against
    # an account that is plainly not recoverable right now, which is the thrash the rotator's
    # own dwell exists to prevent. A genuinely still-limited account produces a fresh 429 and
    # a fresh marker.
    with contextlib.suppress(Exception):
        marker.unlink()


def task_integrity_repin() -> None:
    """Certify the newest cached version as C3 last-good — on a chore the server cannot absorb.

    TRDD-ZM5LZ24Y, USER decision #8 (2026-08-22). The self-heal itself is not new and is not
    duplicated here: `task_version_update` still calls `certify_newest_if_clean` on its own
    fires, and certify is a no-op once the pin is current, so the two callers cost nothing
    when both run. What is new is that ONE of them cannot be taken away.

    The defect this closes is an ownership one, not a logic one. `version-update` is in
    `SERVER_ABSORBED_TASKS`, so when the ai-maestro server claims it the janitor's task stops
    firing — and the C3 self-heal's only caller went with it. Measured: the anchor named
    0.59.0 while 3.3.x ran, pinned 2026-07-21 and frozen for a month, with the daemon healthy,
    on cadence, and logging `yielding to active ai-maestro server` every start. Nothing was
    broken; the caller had simply been absorbed away.

    `force=False` always: the F1 provenance gate stays, and a DECLINE is the normal, correct
    outcome whenever the newest cached version has no published release yet. Only a decline
    that PERSISTS is a fault, which is what the counter below is for.
    """
    plugin_root = Path(__file__).resolve().parent.parent
    declines_path = gs.control_dir() / "integrity-repin.declines"

    def _log(msg: str) -> None:
        state.log_line("daemon", f"  integrity-repin: {msg}")

    # Every reason certify gave for REFUSING this fire. certify returns None both when it
    # refuses AND when the pin already names the version the stub would exec — and it is
    # silent only in the second case (its documented contract: the steady state is not
    # logged). Collecting its reasons is how the two are told apart below.
    refusals: list[str] = []

    def _refused(msg: str) -> None:
        refusals.append(msg)
        _log(msg)

    try:
        import version_update_lib as vu  # noqa: PLC0415 — heavy; only on this chore's fire

        # Resolve provenance HERE rather than reusing version-update's value: this chore
        # runs on its own cadence and may be the only one running at all, which is the
        # entire reason it exists. Failure is fine — an unresolvable tag makes certify's
        # gate fail CLOSED, leaving the existing pin untouched rather than advancing it on
        # evidence we do not have.
        published = vu.resolve_latest_published(plugin_root, on_failure=_log)
        # resolve_cache_parent, NOT plugin_root.parent — from the staged DATA closure the
        # latter lists zero versions and certify's empty-installed path is a silent
        # return. That is precisely how the month-long freeze stayed invisible.
        cache_parent = vu.resolve_cache_parent(plugin_root)
        newly_pinned = vu.certify_newest_if_clean(cache_parent, published or None, log=_refused)
        if not newly_pinned and not refusals and not vu.list_installed_versions(cache_parent):
            # certify's OTHER silent return: nothing cached at all. That is the frozen-anchor
            # shape, not a current pin, so it must count as a decline — and say why.
            _refused(f"C3 re-pin declined — no cached versions under {cache_parent}")
    except Exception as exc:  # noqa: BLE001 — an integrity chore must never kill the daemon
        _log(f"skipped: {exc}")
        return

    if newly_pinned or not refusals:
        # A pin that is ALREADY CURRENT ends a decline streak exactly as a fresh pin does.
        # It used to fall through to the counter below, so every anchor was reported stuck
        # (SELFINT-004) three fires — 18 h — after it was successfully certified: ticket
        # T-JWYHOMMV, where the pin named the running 3.7.0 and "the reason logged above"
        # did not exist. Do not count a None from certify without a refusal reason.
        if newly_pinned:
            _log(f"certified last-good={newly_pinned} (C3 manifest-HMAC trust anchor refreshed)")
        with contextlib.suppress(Exception):
            declines_path.unlink()
        return

    # No pin advanced. Count it, and only escalate once the silence is long enough to be a
    # fault rather than a release in flight.
    try:
        prior = int((declines_path.read_text(encoding="utf-8") or "0").strip() or "0")
    except Exception:  # noqa: BLE001 — an unreadable counter restarts the count, never crashes
        prior = 0
    declines = prior + 1
    with contextlib.suppress(Exception):
        state.atomic_write(declines_path, str(declines))

    if declines != _REPIN_DECLINE_TICKET_AFTER:
        # `!=`, not `>=`: file the ticket EXACTLY once per stuck episode. `>=` would open a
        # fresh ticket every 6 h for as long as the condition lasts, and a queue full of the
        # same finding is how a real one stops being read.
        _log(f"declined to certify ({declines} consecutive) — see the reason logged above")
        return
    _log(f"declined {declines} consecutive fires — filing a ticket; the anchor is stuck")
    with contextlib.suppress(Exception):
        import issue_catalog  # noqa: PLC0415 — only on the escalation path

        issue_catalog.raise_issue(
            "SELFINT-004",
            declines=declines,
            dedupe_key="integrity-repin-stuck",
            where=str(gs.control_dir()),
        )


def task_gh_notify_inbox() -> None:
    """Fetch the account's GitHub notifications ONCE, fleet-wide, for every project to read.

    TRDD-079778RM. `GET /notifications` carries `X-Poll-Interval: 60` scoped to the ACCOUNT,
    and all N armed projects on this host share one owner identity — so the rate had to be
    capped machine-wide, and it was, with a single first-come stamp (janitor#215). The cap
    was right and the mechanism starved everyone: with 40 armed projects firing on
    synchronised 5-minute cron boundaries, the same early project won the token nearly every
    round and the whole `gh-reply-watch.log` held 3 non-deferred polls. The lane logged an
    entry every heartbeat while doing nothing, so a reply could sit unseen for weeks.

    The daemon is the right owner precisely because it is the host's singleton: one fetch
    here satisfies every project at once, instead of N projects competing to make the SAME
    account-scoped request. Projects keep their own `registry.json` filter, so sharing the
    fetch shares no data between them — no project's registry gains an entry, so no project
    can see another's threads.

    Runs in the foreground: it is one bounded HTTP call with a hard timeout, so it does not
    belong in the bulk lane where a 20-minute workload could delay it behind marketplace
    refreshes. Fail-open and SILENT — readers detect a stale inbox themselves and fall back
    to the old gated direct poll, so a broken token degrades the lane to its previous
    behaviour rather than spamming a log line every 60 s.
    """
    if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_GH_REPLY_WATCH_ENABLED", True):
        return
    try:
        count, err = gh_notify_inbox.fetch_and_publish()
    except Exception as exc:  # noqa: BLE001 — a notification lane must never kill the daemon
        state.log_line("daemon", f"gh-notify-inbox: unexpected failure: {exc}")
        return
    if err:
        # LOG IT, deduped. The first version of this chore swallowed every failure and
        # logged `done in 0s` on a 60 s cadence while writing nothing — a lane that looks
        # alive and does nothing is the exact defect TRDD-079778RM exists to fix, so
        # reproducing it one layer down would be the worst possible outcome. Deduped
        # because a broken token would otherwise write a line every minute forever.
        msg = dedupe.emit_once(
            gs.control_dir() / "gh-notify-inbox.err.seen",
            f"fetch-{err[:60]}",
            f"gh-notify-inbox: fetch failed — {err}",
        )
        if msg:
            state.log_line("daemon", msg)
        return
    # Recovered: forget the error keys, else an error text logged once is never logged again
    # when it returns weeks later (TRDD-ALEX1X2P). Best-effort.
    seen = gs.control_dir() / "gh-notify-inbox.err.seen"
    try:
        keys = [ln.strip() for ln in seen.read_text().splitlines() if ln.strip()]
    except (OSError, ValueError):  # ValueError: undecodable bytes; this lane never raises
        keys = []
    for k in keys:
        dedupe.emit_forget(seen, k)
    state.log_line("daemon", f"gh-notify-inbox: published {count} notification thread(s)")

def task_ticket_launch() -> None:
    """Launch due support tickets as background agents, fleet-wide (TRDD-JM1U649N).

    Owner order 2026-11-27: the janitor works its own tickets and never loads a project's main agent with them.
    The daemon owns it because it is the host's singleton, so the launch caps are machine-wide. It deliberately
    lets an exception out: a failed run is what feeds the daemon's streak and quarantine."""
    ticket_launch.run()


_commit_runner = commit_requests.Runner()


def task_commit_requests() -> None:
    """Serve the turn-end commit requests of the mod (TRDD-HYHUEHDK). Never waits for a commit."""
    _commit_runner.step()


def task_session_upkeep() -> None:
    """Rules, settings, memory mirror and half-written failed turns, machine-wide (TRDD-HYHUEHDK)."""
    session_upkeep.run()


class Task:
    """One periodic unit of work owned by the daemon.

    The cadence stamp (`last-run.ts`) lives under the global state dir so
    it survives daemon restarts (the next daemon picks up where the previous
    left off). `time_until_due()` lets the main loop sleep precisely until
    the soonest task is ready instead of busy-polling.
    """

    def __init__(
        self, name: str, interval_s: int, fn: Callable[[], None], *,
        background: bool = False, own_thread: bool = False,
        pressure_exempt: bool = False, run_at_start: bool = False,
    ) -> None:
        self.name = name
        self.interval_s = interval_s
        self.fn = fn
        # own_thread tasks are NEVER dispatched by the main loop (`_run_due_tasks` skips
        # them, `_sleep_seconds` ignores them): a thread of their own runs them.
        # `oauth-rotator-tick` (`_RotatorTickThread`) — a main-loop stall (2026-10-03: ~31 min
        # stuck outside `_run_due_tasks`) must not stop OAuth rotation. `commit-requests`
        # (`_CommitRequestThread`) — see its registration. `spawn-watch` (a second
        # `_RotatorTickThread`): its 20 s sample must not hold up the main loop.
        self.own_thread = own_thread
        # Background tasks run in ONE detached child at a time (the "bulk lane") so a
        # 20-minute bulk workload can never block the main loop's 60 s survival beats.
        # WHY: oauth-rotation starvation incident 2026-07-17 — two back-to-back ~1190 s
        # marketplace-refresh runs blinded the loop while an account hit its 5 h wall;
        # rotation that should have fired at ~15:46 never ran and the user had to
        # switch accounts by hand.
        self.background = background
        self._child: Optional[subprocess.Popen[bytes]] = None
        self._child_t0 = 0.0
        # WRITE to the fixed control plane (TRDD-QK7M2B0X phase B step 2): the completion
        # stamp is what a live ai-maestro server reads to see whether a chore is already
        # covered, so it must sit at a path a foreign process can stat literally.
        self.last_run_path = gs.last_run_path(name)
        # Consecutive-failure streak (Pillar 1) deliberately does NOT move: it is private
        # daemon state — no second owner acts on it — and the scope rule is AUDIENCE, not
        # kind. Moving it would widen the control plane for nothing.
        self.failcount_path = gs.global_state_dir() / f"{name}.failcount"
        # PRESSURE-EXEMPT (TRDD-C8SALZOO). A chore marked here is NEVER deferred by the
        # host-pressure gate in `_run_due_tasks`, however busy the host is.
        #
        # WHY IT IS A FLAG AND NOT A NAME COMPARISON. The exemption exists because a gate
        # that deferred the pressure-RELIEF chore would be a DEADLOCK: the runaway-kill
        # beat is the mechanism that ENDS the pressure, so the one chore that must always
        # run is the one a busy host would suppress — and the 2026-10-20 incident is
        # exactly when it is needed most. A name comparison (`task.name == "runaway-guard"`)
        # would work today and would be INVISIBLE in the registry: a reader of
        # `_build_tasks` would see an ordinary Task and could not tell that it is exempt.
        # The flag puts the exemption WHERE the registration is, so the registry shows it.
        #
        # WHY IT IS A DEFAULT-OFF FLAG AND NOT A DEFAULT-ON EXEMPT SET. An exempt SET
        # ("a new chore cannot be added to the exempt set by accident") would make the
        # exempt class a LIST someone edits, and a list is where a wrong entry hides. A
        # per-Task opt-in flag means the DEFAULT is "gated" — the safe side — and a chore
        # becomes exempt only by saying so at its own registration site, where the reason
        # can be written next to it. The exempt chores are `runaway-guard` (the
        # pressure-RELIEF beat) and the OAuth survival chain
        # (`oauth-rotator-supervisor`, `oauth-recovery`), and each one's reason is
        # written at its own registration.
        self.pressure_exempt = pressure_exempt
        # Due once when the daemon starts, whatever the stamp of the former daemon says.
        self._start_pending = run_at_start

    def _last_run(self) -> int:
        # Dual-read (NEWEST wins), not a plain read of `last_run_path`: during the upgrade
        # window a previous-release daemon still stamps global_state_dir(), and reading
        # only the new path would see 0 == "never ran" and re-run the chore immediately.
        return 0 if self._start_pending else gs.read_last_run(self.name)

    def _failcount(self) -> int:
        return state.read_int_state(self.failcount_path, 0)

    def _backoff_penalty(self, fails: int) -> int:
        """Quarantine backoff added on top of the cadence: 0 until
        _TASK_BACKOFF_AFTER_FAILS consecutive failures, then interval * 2**(fails-K),
        capped at _TASK_MAX_BACKOFF_SEC. Keeps a permanently-broken task from
        re-running every tick while still retrying a recovered one within the hour."""
        if fails < _TASK_BACKOFF_AFTER_FAILS:
            return 0
        shift = min(fails - _TASK_BACKOFF_AFTER_FAILS, 16)  # cap the exponent (2**16 is already huge)
        return min(self.interval_s * (2 ** shift), _TASK_MAX_BACKOFF_SEC)

    def time_until_due(self) -> int:
        if self._child is not None:
            # An unreaped background run is in flight: never "due" (a due task would be
            # respawned every loop) and never 0 (a 0 would clamp the main-loop sleep to
            # 1 s and busy-spin for the whole bulk run). Re-evaluated after the reap.
            return _BULK_RECHECK_SEC
        penalty = self._backoff_penalty(self._failcount())
        return max(0, self._last_run() + self.interval_s + penalty - int(time.time()))

    def is_due(self) -> bool:
        return self.time_until_due() == 0

    def child_alive(self) -> bool:
        """True iff this task's detached background child is still running."""
        return self._child is not None and self._child.poll() is None

    def spawn_background(self) -> None:
        """Start this task's fn in a DETACHED child (`daemon.py --run-task <name>`).

        The parent stamps last-run/failcount when the child is REAPED
        (`poll_background`), mirroring the foreground bookkeeping. A spawn failure is
        recorded as a failed run so the task retries on cadence, not every loop."""
        self._start_pending = False
        try:
            self._child = subprocess.Popen(
                [sys.executable, os.path.abspath(__file__), "--run-task", self.name],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,  # own pgroup → killpg reaps its subprocesses too
                # this child re-imports daemon.py, which recomputes every _env_interval
                # constant at import time — give it the mirror so it sees the same
                # settings.json knobs this process loaded (TRDD-XCJFCJUX).
                env={**os.environ, **state.plugin_options_env()},
            )
            self._child_t0 = time.time()
            state.log_line(
                "daemon", f"task '{self.name}' starting (background pid {self._child.pid})"
            )
        except Exception as exc:  # noqa: BLE001 - a spawn failure must not kill the loop
            self._child = None
            state.atomic_write(self.last_run_path, str(int(time.time())))
            state.atomic_write(self.failcount_path, str(self._failcount() + 1))
            state.log_line("daemon", f"task '{self.name}' background spawn FAILED: {exc}")

    @staticmethod
    def _notify_quarantine(name: str, fails: int) -> None:
        """Open a HARNESS ticket when a daemon task ENTERS quarantine (TRDD-JM1U649N).

        WHY a ticket and not a human push: owner rule — janitor issues never reach a human or a
        main agent; a background agent resolves them. A task in quarantine is a fault in the
        janitor's own machinery, which is exactly what a HARNESS ticket (DAEMON-002) is for. The
        ticket names the task and the failure count only, never log text: the agent reads
        daemon.log itself.

        Fires exactly ONCE per failure streak (at the quarantine threshold, not on every failure),
        so a task that keeps failing cannot open a ticket per run; the ticket layer dedupes on the
        task name as well. Best-effort: a fault here is logged and never breaks the reap/run path.

        When the quarantined task is `ticket-launch` itself the daemon cannot launch the ticket it
        just raised, so it starts the launcher detached, the same way the heartbeat does for
        DAEMON-001. The ticket lands in the DAEMON's own project state dir (`state.state_dir()`),
        and the launcher is handed that same project root."""
        if fails != _TASK_BACKOFF_AFTER_FAILS:
            return
        try:
            import issue_catalog  # noqa: PLC0415 — only when a task enters quarantine, which is rare

            raised = issue_catalog.raise_issue(
                "DAEMON-002",
                task=name,
                count=fails,
                where=f"daemon task {name}",
                evidence=[str(gs.global_state_dir() / "daemon.log")],
                dedupe_key=f"daemon-task-quarantine:{name}",
            )
            state.log_line(
                "daemon",
                f"  ticket[DAEMON-002:{name}]: {'opened' if raised.ok else 'refused'} ({raised.why})",
            )
            if raised.ok and name == "ticket-launch":
                Task._launch_tickets_detached()
        # WHY (TRDD-SWQXCIOS): the ticket path can raise (state dir, ticket store, catalog import).
        # The quarantine ticket is best-effort, so the failure is logged by exception type and the
        # task bookkeeping goes on.
        except Exception as exc:  # noqa: BLE001 -- the ticket must never break task bookkeeping
            _log_swallowed("quarantine-ticket[DAEMON-002]", exc)

    @staticmethod
    def _launch_tickets_detached() -> None:
        """Run `ticket_launch.py <project_root>` detached, its output kept in a bounded log: with the
        `ticket-launch` chore itself quarantined, this file is the only trace of a launch that failed.
        The launcher's own lock and caps bound it (same shape as dispatch._phase_crash_loop_rollback).

        Skipped while the host is over the pressure bar (the same `host_pressure` reading the chore gate
        uses): a new agent on a busy host is what the gate exists to delay. A skip is NOT retried by this
        path: `_notify_quarantine` fires once per streak, so the ticket then waits for another launch, i.e.
        the `ticket-launch` chore recovering on its own backoff retry (it launches due tickets). If that
        chore never recovers, the ticket stays unlaunched. `state.project_root()` is the project that holds
        the ticket, because `raise_issue` writes to `state.state_dir()` == `project_root()/.janitor/state`;
        whether that project has a live session is not checked here."""
        if host_pressure.read_pressure().over:
            state.log_line("daemon", "  quarantine-launch: skipped, host under pressure")
            return
        state.log_dir().mkdir(parents=True, exist_ok=True)
        state.rotate_log_if_big("quarantine-launch", max_bytes=65536)
        with open(state.log_dir() / "quarantine-launch.log", "a") as log:
            subprocess.Popen(
                [sys.executable, str(ticket_launch.__file__), str(state.project_root())],
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
            )

    def poll_background(self) -> None:
        """Reap a finished detached child: stamp last-run + failcount exactly as a
        foreground run would. No-op while it is still running or when none exists.
        A child running past the workload cap (+grace) is hard-killed — its own
        internal `_run_workload` caps should have ended it, so past that it is wedged."""
        if self._child is None:
            return
        rc = self._child.poll()
        if rc is None:
            if time.time() - self._child_t0 > _WORKLOAD_TIMEOUT_SEC + _BULK_CHILD_KILL_GRACE_SEC:
                try:
                    os.killpg(self._child.pid, signal.SIGKILL)
                except Exception:  # noqa: BLE001 - pgroup may already be gone
                    with contextlib.suppress(Exception):
                        self._child.kill()
                state.log_line(
                    "daemon",
                    f"task '{self.name}' background child pid {self._child.pid} "
                    f"exceeded the workload cap — killed",
                )
            return
        dt_s = int(time.time() - self._child_t0)
        self._child = None
        state.atomic_write(self.last_run_path, str(int(time.time())))
        if rc != 0:
            fails = self._failcount() + 1
            state.atomic_write(self.failcount_path, str(fails))
            penalty = self._backoff_penalty(fails)
            note = f" — quarantined, next run +{penalty}s" if penalty else ""
            state.log_line(
                "daemon",
                f"task '{self.name}' FAILED in {dt_s}s (background rc={rc}, "
                f"consecutive={fails}){note}",
            )
            self._notify_quarantine(self.name, fails)
        else:
            if self._failcount():
                state.atomic_write(self.failcount_path, "0")
            state.log_line("daemon", f"task '{self.name}' done in {dt_s}s (background)")

    def run(self) -> float:
        if self.child_alive():
            # Belt for the cadence-bypass callers (_consume_version_update_request):
            # a synchronous run while this task's background child is in flight would
            # double-run the chore the background lane exists to serialize.
            state.log_line(
                "daemon", f"task '{self.name}' skipped — background run already in flight"
            )
            return 0.0
        self._start_pending = False
        state.log_line("daemon", f"task '{self.name}' starting")
        t0 = time.time()
        failed = False
        # WHY (6CF3L7IJ): lets `_OverrunWatchThread` report this run WHILE it is going; the
        # budget line in `_run_due_tasks` only appears after the body returns. Bulk-lane
        # children never come through here (`_run_task_child` calls `fn()`), so they are excluded.
        # The monotonic start rides along: the watch measures elapsed with it, not the wall clock.
        _overrun_register(self.name, t0, time.monotonic())
        try:
            self.fn()
        except Exception as exc:  # noqa: BLE001 - never propagate a task error
            failed = True
            state.log_line("daemon", f"task '{self.name}' raised: {exc}")
        finally:
            # First, so nothing below can leave a finished run registered.
            _overrun_clear(self.name)
            # Wall-clock elapsed, kept as a float — the budget accumulator (below)
            # under-counted by up to 0.999s per body under the old int truncation,
            # and N sub-second bodies (e.g. reap-only passes) never accrued at all.
            # `dt` (int) survives only for the two log lines, which want whole seconds.
            elapsed = time.time() - t0
            dt = int(elapsed)
            state.atomic_write(self.last_run_path, str(int(time.time())))
            # Pillar-1 supervision: a success clears the streak; each consecutive
            # failure increments it so time_until_due() quarantines the task with
            # exponential backoff instead of re-running it every cadence.
            if failed:
                fails = self._failcount() + 1
                state.atomic_write(self.failcount_path, str(fails))
                penalty = self._backoff_penalty(fails)
                note = f" — quarantined, next run +{penalty}s" if penalty else ""
                state.log_line(
                    "daemon",
                    f"task '{self.name}' FAILED in {dt}s (consecutive={fails}){note}",
                )
                self._notify_quarantine(self.name, fails)
            else:
                if self._failcount():
                    state.atomic_write(self.failcount_path, "0")  # recovered → reset the streak
                state.log_line("daemon", f"task '{self.name}' done in {dt}s")
        return elapsed


def _build_tasks() -> list[Task]:
    # background=True marks the BULK chores (long network/CLI sweeps — a
    # fleet plugin sweep alone runs ~20 min at low priority). They execute in one
    # detached child at a time (the bulk lane), so the 60 s survival beats below
    # (oauth-rotator-tick above all) are never starved behind them — the
    # oauth-rotation starvation incident, 2026-07-17. One lane (not N children)
    # preserves the old single-loop serialization between the bulk chores
    # themselves; the cross-process file locks stay as the backstop.
    # marketplace-refresh chore retired 2026-09-17 (fseventsd 27 GB churn) — the
    # Task() entry that ran it is deleted here, not just yielded above.
    #
    # PRESSURE-EXEMPT REGISTRATION (TRDD-C8SALZOO). THREE chores carry
    # `pressure_exempt=True`, and each one is exempt for the SAME kind of
    # reason: it is the mechanism that keeps a session ALIVE, so deferring it
    # under pressure would starve the very thing the pressure is supposed to
    # protect.
    #
    # (1) `runaway-guard` — the runaway-KILL beat. The reason is the
    # anti-deadlock: that beat is the mechanism that ENDS host pressure, so a
    # gate that deferred it whenever the host is busy would suppress the one
    # chore that exists to relieve the busy. The 2026-10-20 incident is exactly
    # the situation where the kill daemon is needed most, and it is exactly the
    # situation a naive "defer every chore under pressure" rule would have
    # silenced.
    #
    # (2) `oauth-rotator-supervisor` and (3) `oauth-recovery` — the OAuth
    # survival chain. The rotator is what rotates a paid account before its
    # 5 h wall hits, and `oauth-recovery` is the lane that services a request
    # the hook could not clear. A BUSY HOST IS EXACTLY WHEN a session is most
    # likely to run out of usable accounts, so the anti-starvation argument
    # that exempts the kill beat applies here verbatim. The owner directive's
    # concern is the OTHER MAIN AGENTS struggling for CPU time; the rotator is
    # not one of them — it is the thing that keeps them alive.
    #
    # `oauth-rotator-tick` is NOT marked, and deliberately so: it is
    # `own_thread=True`, so the main loop NEVER dispatches it and the gate is
    # never reached for it. Marking it would be a false claim about a path that
    # does not exist.
    #
    # The exemption is a REGISTRATION-SITE flag, not a name comparison, so a
    # reader of this registry can SEE which chores are exempt and why; a chore
    # that is not exempt is gated, which is the safe default.
    #
    # EVERY OTHER CHORE IS GATED. The owner directive (2026-10-20) is explicit that
    # a chore slipping to the night is BETTER than a chore competing with the other
    # main agents for CPU time, and "every other chore" is the literal reading: a
    # chore that is heavy in one deployment and cheap in another is still deferred
    # when the host is over the bar, and the deferral is free — the chore stays DUE
    # and runs at the next calm beat.
    return [
        Task("fleet-plugins-update", _INTERVAL_FLEET_PLUGINS_UPDATE, task_fleet_plugins_update,
             background=True),
        Task("version-update", _INTERVAL_VERSION_UPDATE, task_version_update,
             background=True),
        # PRESSURE-EXEMPT (TRDD-C8SALZOO). The OAuth rotator is the mechanism that
        # keeps a SESSION ALIVE — it is what rotates a paid account before the
        # 5 h wall hits. The same anti-starvation argument that exempts the
        # runaway-KILL beat applies to it: a BUSY HOST IS EXACTLY WHEN a session
        # is most likely to run out of usable accounts, so deferring the rotator
        # under pressure starves the very sessions the pressure is supposed to
        # protect. The owner directive says the OTHER MAIN AGENTS are the ones
        # struggling for CPU time; the rotator is not one of them — it is the
        # thing that keeps them alive.
        Task("oauth-rotator-supervisor", _INTERVAL_OAUTH_SUPERVISOR,
             task_oauth_rotator_supervisor, pressure_exempt=True),
        # Run by its own thread (see _RotatorTickThread), never by the main loop.
        Task("oauth-rotator-tick", _INTERVAL_OAUTH_TICK, task_oauth_rotator_beat,
             own_thread=True),
        # ONE task per name. A second `memory-guard` line was shipped in e67f9b0c (the
        # runaway-kill commit) by mistake and removed on 2026-10-21. It was LATENT:
        # the cadence stamp is keyed by NAME, so the two instances shared one
        # `memory-guard.last-run.ts` and the second was skipped after the first
        # stamped it — invisible in the logs, and a real double-run the moment any
        # task grows per-instance state. Pinned by
        # tests/test_daemon_task_registry_unique.py, which asserts the registry
        # holds no duplicate name AND that deleting a chore cannot satisfy it.
        Task("memory-guard", _INTERVAL_MEMORY_GUARD, task_memory_guard),
        # The runaway-kill beat (TRDD-5G66S0HK) — DEFAULT-OFF, opt-in via
        # CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED. NOT background: it must
        # not queue behind the bulk lane, because the whole point is that it
        # acts while the host is under pressure. It is also the ONE chore
        # that is EXEMPT from the pressure-yield rule (TRDD-C8SALZOO) — it is
        # the mechanism that ENDS the pressure, so a gate that deferred it
        # when the host is busy would be a deadlock. `pressure_exempt=True` is
        # that exemption, declared HERE so the registry shows it.
        Task("runaway-guard", _INTERVAL_RUNAWAY_GUARD, task_runaway_guard,
             pressure_exempt=True),
        Task("cache-prune", _INTERVAL_CACHE_PRUNE, task_cache_prune),
        # Ends stale janitor script processes and reports zombies (TRDD-5CL130XL). Not background:
        # one ps, one lsof and one `claude agents --json`; at most ~20 s of sleeps when it acts.
        # Gated by the pressure rule like any cleanup: it is not the pressure-relief path.
        Task("process-reaper", _INTERVAL_PROCESS_REAPER, task_process_reaper),
        # Frees Herdr sessions stuck on a usage-limit wait after an account switch (TRDD-F6LC853D). background:
        # one pass calls `hc` per Claude terminal and `hc send` may hold 60 s for a person's draft.
        Task("herdr-recovery", _INTERVAL_HERDR_RECOVERY, task_herdr_recovery,
             background=True),
        # PRESSURE-EXEMPT (TRDD-JA7BSWQK): a process storm is what causes the pressure, so a busy host is
        # when this sample matters most. Own thread: it samples for 20 s. The thread already keeps it away
        # from the pressure gate; the flag states the intent should it ever move to the main loop.
        Task("spawn-watch", _INTERVAL_SPAWN_WATCH, task_spawn_watch,
             own_thread=True, pressure_exempt=True),
        Task("rules-cleanup", _INTERVAL_RULES_CLEANUP, task_rules_cleanup),
        Task("github-config-audit", _INTERVAL_GITHUB_CONFIG_AUDIT, task_github_config_audit,
             background=True),
        Task("session-liveness", _INTERVAL_SESSION_LIVENESS, task_session_liveness),
        Task("fleet-stop", _INTERVAL_FLEET_STOP, task_fleet_stop),
        Task("gh-notify-inbox", _INTERVAL_GH_NOTIFY_INBOX, task_gh_notify_inbox),
        # background: a fleet scan plus a launch that may wait 60 s. Not pressure-exempt: a new agent on a busy
        # host is exactly what the pressure gate exists to delay (TRDD-JM1U649N).
        Task("ticket-launch", _INTERVAL_TICKET_LAUNCH, task_ticket_launch,
             background=True),
        # NOT background: one stat-walk plus at most one `gh` call, and it must not queue
        # behind a 20-minute marketplace refresh in the bulk lane — the whole point is that
        # this chore keeps running when the others are taken away.
        Task("integrity-repin", _INTERVAL_INTEGRITY_REPIN, task_integrity_repin),
        # PRESSURE-EXEMPT (TRDD-C8SALZOO). Same reason as
        # `oauth-rotator-supervisor` above: this is the OAuth RECOVERY lane — the
        # path that services a rotation request the hook could not clear, and
        # the one that rescues a session whose token has already failed. A busy
        # host is exactly when a session is most likely to need it, so it is
        # never deferred by the pressure gate.
        Task("oauth-recovery", _INTERVAL_OAUTH_RECOVERY, task_oauth_recovery,
             pressure_exempt=True),
        # own_thread: not background, because the one bulk lane can be busy for 20 minutes and the mod gives up on a
        # request after 10; not a main-loop task, because that loop can stall and a request should not wait for its
        # next pass. The thread only takes requests and reaps: each commit runs in a child process of its own.
        Task("commit-requests", _INTERVAL_COMMIT_REQUESTS, task_commit_requests,
             own_thread=True),
        # background: a fleet scan and up to six `lean-ctx` calls. A late run costs nothing.
        Task("session-upkeep", _INTERVAL_SESSION_UPKEEP, task_session_upkeep,
             background=True, run_at_start=True),
    ]


# Which chores the ai-maestro SERVER owns while it RUNS — the roster and the claim logic
# are the SSOT in harness_backend (GLOBAL_CHORES / claimed_chores).
#
# OWNER RULING 2026-08-05 (janitor#134 — "does the server's responsibility mean ALIVE or
# CLAIMED?" → "it means both"): a chore is the server's only when the server is running AND
# has claimed it, and the target state is that ALL chores are passed to ai-maestro
# equivalents. This SUPERSEDES the 2026-07-17 binary rule ("if the server is running, those
# chores are its responsibility"), which was correct about direction and wrong about
# granularity: paired with the one-daemon-per-host exit it meant a server claiming 5 of 11
# chores silenced all 11, and the other 6 ran nowhere for 10-14 days (ai-maestro#111).
#
# ORDERING (read main() alongside this): R1 residency (TRDD-4XND73XD/ORH-30) removed the
# exit entirely — the daemon stays resident and this per-chore yield (now merged with the
# shared per-chore lease file, see `_apply_leases`) is what decides each one. No chore is
# ever run by both: the daemon yields exactly what the liveness claim AND an unexpired
# other-side lease say the server owns.
def _task_yielded_to_server(
    task_name: str, server_runs_chores: bool, claimed: AbstractSet[str]
) -> bool:
    """PURE: must the daemon yield `task_name` to the active ai-maestro server?

    `claimed` is now INJECTED rather than re-read here (TRDD-ARTTXA7P): the caller
    takes ONE `LivenessProbe` for the whole tick and derives both `server_runs_chores`
    and `claimed` from it, so the decision and the transition-log line it drives can
    never disagree about which read of the liveness file they describe.
    """
    # CLAIMED, not merely alive (owner ruling 2026-08-05, janitor#134: "it means both").
    # `claimed_chores()` fails toward coverage — an unrecognised or absent claim keeps the
    # chore here — so a server that claims nothing changes nothing, and the janitor can
    # never again yield a chore to a server that has not taken it (ai-maestro#111).
    return server_runs_chores and task_name in claimed


def _yielded_task_names(
    tasks: list[Task], server_runs_chores: bool, claimed: AbstractSet[str]
) -> set[str]:
    """The names in `tasks` yielded to the server for this loop iteration. A yielded
    task must be excluded from BOTH the due-loop AND the next-due sleep computation —
    a due-but-yielded task left in `time_until_due` would clamp the sleep to ~1 s and
    busy-spin the daemon for as long as the server stays up."""
    return {
        t.name for t in tasks if _task_yielded_to_server(t.name, server_runs_chores, claimed)
    }


def _chore_coordination_message(
    yielded: AbstractSet[str], probe: harness_backend.LivenessProbe
) -> str:
    # AbstractSet, not set: callers pass the frozenset `claimed_chores()` hands back as
    # readily as the set `_yielded_task_names` builds — pyright reddened on the former.
    """PURE: the transition-log line for a yield/resume flip (TRDD-HXZ8B0IS).

    Carries the liveness probe's `ts`/`age`/reason on BOTH directions so a flap
    attributes itself instead of leaving "why did this flip?" to a bare timestamp.
    """
    liveness = (
        f"liveness ts={probe.ts:.1f} age={probe.age:.1f}s reason={probe.describe()}"
        if probe.ts is not None
        else f"liveness reason={probe.describe()}"
    )
    if yielded:
        return f"chore-coordination: yielding to active ai-maestro server: {sorted(yielded)} ({liveness})"
    return f"chore-coordination: server no longer confirmed active — resuming singleton chores ({liveness})"


# ---------- R1 residency (TRDD-4XND73XD / ORH-30 of the joint handover spec) ----------
#
# ORH-30: the daemon stays resident while the server owns every chore — it idles on
# leased chores, does NOT exit, does NOT uninstall its OS keepalive, and takes over any
# chore whose lease lapses. This replaces the old §7.2 exit/uninstall at the
# owns_every_chore_from() gate and the keepalive teardown that keyed on the retired
# exit reason. The residency also closes the ai-maestro#111-shaped hole the exit
# left behind: a daemon that exited had to be resurrected by a session heartbeat before
# anything could take over a lapsed server lease, so a chore could sit ownerless for as
# long as no session fired.
#
# ORH-27: the lease decides; liveness is advisory. `_task_yielded_to_server` (the
# liveness-claim yield above) stays the fallback so the daemon keeps yielding to a
# server that has claimed a chore but not yet written its lease — the two sources
# combine per chore, and each chore yields if EITHER says the server owns it.

# How long a chore stays in the transition-dedupe set: it holds exactly the chores that
# had an unexpired lease LAST tick, so each lease→lapse and lapse→lease flip logs once.
# Bounded by one entry per chore name. First-call seeding (TRDD-4XND73XD review cure 2):
# on daemon restart the set starts empty, so an unseeded first tick computes
# stood_down = leased − ∅ = leased and logs a spurious "standing down" for every
# LIVE-leased chore — the daemon never held them, so it "gave up" nothing ("taking over"
# can never fire on tick 1: ∅ − leased = ∅). One false line per restart, in the log an
# outage reader scans. _leases_initialized skips logging on the first call only; the set
# itself still updates so the second tick compares against reality.
_chores_leased_last_tick: set[str] = set()
_leases_initialized: bool = False


def _server_owned_by_lease(
    task_name: str,
    leases: dict[str, harness_backend.ChoreLease],
    now: float,
) -> bool:
    """PURE: does an UNEXPIRED lease by another side own `task_name` right now?

    ORH-27: the lease decides — a lapsed lease owns nothing (that is the takeover
    trigger), and the janitor's own leases are excluded upstream by
    `read_owner_leases()`, so this never stands the daemon down from a chore it holds
    itself."""
    lease = leases.get(task_name)
    return lease is not None and lease.lease_until > now


def _lease_transition_message(taken_over: list[str], stood_down: list[str]) -> str:
    """PURE: the transition-log line for a lease flip (TRDD-HXZ8B0IS style: name what
    changed and why, log transitions, never per-tick spam)."""
    if taken_over:
        # "runs on its next due pass", not "runs now" (TRDD-4XND73XD review cure 1):
        # takeover is UNYIELD-only — whether the chore actually runs depends on
        # is_due(), the foreground budget, and any Pillar-1 quarantine backoff, so a
        # bare "taking over" would overclaim to the exact reader diagnosing an outage.
        return (
            f"chore-coordination: taking over lapsed server lease(s) — {sorted(taken_over)}"
            " (lease_until elapsed; each chore runs on its next due pass; the server"
            " re-claims on its next completed run)"
        )
    return f"chore-coordination: standing down on live server lease(s) — {sorted(stood_down)}"


def _apply_leases(
    tasks: list[Task],
    yielded: set[str],
    leases: dict[str, harness_backend.ChoreLease],
    now: float,
) -> set[str]:
    """Merge the shared lease file into `yielded` for THIS tick and log the flips.

    Returns the EXTENDED yielded set: every task the liveness-claim yield already
    handed to the server, plus every task an unexpired other-side lease owns (ORH-27 —
    the lease decides, liveness is advisory, so the two sources combine per chore).
    A LAPSED lease owns nothing: the task drops out of the returned set and the
    due-loop picks it up on this or the next pass — that IS the takeover, needing no
    separate code path, because `_run_due_tasks` and `_sleep_seconds` already run
    exactly the not-yielded chores.

    Logging is transition-only, keyed on `_chores_leased_last_tick` (per-process): a
    chore whose lease lapses logs "taking over" once; a chore that gains a live lease
    logs "standing down" once.
    """
    leased = {t.name for t in tasks if _server_owned_by_lease(t.name, leases, now)}
    taken_over = sorted(_chores_leased_last_tick - leased)
    stood_down = sorted(leased - _chores_leased_last_tick)
    global _leases_initialized
    if _leases_initialized:
        if taken_over:
            state.log_line("daemon", _lease_transition_message(taken_over, []))
        if stood_down:
            state.log_line("daemon", _lease_transition_message([], stood_down))
    _leases_initialized = True
    _chores_leased_last_tick.clear()
    _chores_leased_last_tick.update(leased)
    return leased | yielded


def _next_bulk_task(tasks: list[Task], yielded: set[str]) -> Task | None:
    """The due background task that gets the single bulk lane this pass — the
    LEAST-RECENTLY-RUN one, NOT the first in list order.

    Fixed list order starves. Every bulk task reads last-run 0 on a fresh state dir,
    so all four are due at once and the head of the list takes the lane on every
    pass. It then re-stamps its own last-run, and if its cadence is shorter than its
    runtime plus the reap beat it is due AGAIN by the time the lane frees — so the
    tasks queued behind it never run at all. That is the same starvation the bulk
    lane itself was built to cure (oauth-rotation incident, 2026-07-17), one level
    down: the lane stopped the bulk chores starving the 60 s survival beats, but
    nothing stopped a bulk chore starving its bulk siblings.

    It is not only a test artifact. In production `fleet-plugins-update` heads the
    list at a long cadence and runs ~20 min, so it normally yields the lane — but
    a sweep that stalls past its own cadence (a slow network is exactly what the
    1800 s workload cap exists for) makes it perpetually due, and `version-update`
    and `github-config-audit` then never run again while it keeps stalling.

    Oldest-last-run-first is starvation-free by construction: a task that just ran
    sorts last, so every due task reaches the lane within one round regardless of
    cadence. Ties — notably the all-zero fresh-install case — fall back to list
    order, which is `min`'s documented first-minimal-wins stability."""
    due = [t for t in tasks if t.background and t.name not in yielded and t.is_due()]
    return min(due, key=lambda t: t._last_run()) if due else None


# ---------- THE HOST-PRESSURE GATE (TRDD-C8SALZOO) --------------------------
#
# The owner directive (2026-10-20), verbatim: "make this rule for the janitor
# chores: never execute them when the system is under pressure. wait a moment
# when the system activity is low to launch them, and pause them as soon as the
# system becomes too busy again. even if they will slip to the night, it is
# better than having those chores executed while the other main agents are
# struggling for cpu time and resources!"
#
# THE GATE LIVES HERE, AT THE DISPATCH POINT, and not in each chore's body. One
# place covers every chore in the Task registry, and a chore added tomorrow is
# covered by construction. Putting the rule in each chore would be a rule that
# every future chore has to remember to honour — and the one chore that must
# NOT honour it (the runaway-kill beat) is the one most likely to be copied
# from a neighbour.
#
# THE SIGNAL IS THE RUNNABLE COUNT, not the load average. See
# `scripts/lib/host_pressure.py` for the measurement that settled it: on this
# host the load average sits permanently at 13x the core count and does not
# move with the condition the owner described, while the runnable count moved
# 427 vs 118-169 between the incident and a healthy busy host.
#
# FAIL-OPEN. An UNREADABLE reading NEVER blocks a chore. A janitor that
# silently stops working because one `ps` call failed is worse than one that
# runs a chore during a busy minute, so `HostPressure.over` is False for a None
# count and the gate is inert on a host whose reading cannot be taken.
#
# WHAT THIS GATE DOES NOT DO — THE "PAUSE" HALF OF THE DIRECTIVE (finding 8).
# The directive asks for two things: never START a chore under pressure, and
# PAUSE a running one when the host becomes too busy again. ONLY THE FIRST IS
# IMPLEMENTED, and the gap is stated here because a silent gap between the
# directive and the change is exactly what the next reader mistakes for a
# complete implementation.
#
# THE GATE GOVERNS LAUNCH, NOT INTERRUPTION. A chore already RUNNING is never
# paused, and no reading is taken while it runs. The reason is that pausing a
# running detector means KILLING A CHILD PROCESS MID-WRITE — a partially
# written ledger line, a half-updated index, a lock held by a corpse — and
# that is its own decision with its own risks, not something to smuggle in
# under a rule about when to start work. Mid-chore cancellation is a SEPARATE
# change and is OUT OF SCOPE here.

# THE EPISODE LATCH. The deferral must be VISIBLE (the card's acceptance (6):
# "a chore that slips to the night is VISIBLE and not silently starved") but it
# must NOT repeat on every beat — a per-beat line would drown the log in the
# exact situation the log is for. So the first deferral of an episode is
# logged, and the rest of the episode is silent.
#
# It is a PROCESS-LOCAL set, not a file, for one reason: the episode is a
# property of THIS daemon's own passes, and the daemon is a singleton. A file
# would outlive the daemon and make a NEW daemon's first deferral look like a
# repeat — which is exactly the "silently starved" failure the requirement
# forbids. A new daemon process therefore always logs the first deferral of
# its own episode, which is right: a reader who has not seen it yet should.
_pressure_deferral_logged: set[str] = set()

# THE RELEASE QUEUE (finding 9, "no thundering herd").
#
# The gate NEVER stamps last-run: a chore deferred for twelve hours stays DUE
# and would run at the FIRST moment the host dips under the bar — all the
# deferred chores at once, in one pass. A brief dip during an incident would
# therefore release the whole backlog simultaneously, which is the opposite of
# what the owner asked for.
#
# So the release is METERED. On a CALM pass, at most `_PRESSURE_RELEASES_PER_PASS`
# queued chores are released; the rest stay in the queue and are released on
# subsequent calm passes. The queue is the single source of truth for "who is
# still waiting its turn"; a chore that is NOT in the queue is never gated, so
# the ordinary path is unaffected.
#
# WHY ONE PER PASS AND NOT "ALL THE ONES WHOSE INTERVAL ELAPSED". A brief dip
# during an incident is exactly the situation that produces a backlog, and
# releasing the whole backlog at once re-creates the load spike the gate
# existed to prevent. One per pass turns the spike into a trickle the host can
# absorb, at the cost of a backlog of N draining over N calm passes.
#
# WHY IT IS A SEPARATE LIST AND NOT THE LATCH SET. The latch set answers
# "has this chore been ANNOUNCED?"; the queue answers "is this chore still
# WAITING FOR ITS TURN?". Merging them would make the hysteresis clear (which
# empties the latch) and the metered release (which empties the queue) the
# same operation — and the hysteresis clear would then release the whole
# backlog at once, which is the defect the meter exists to prevent.
_pressure_release_queue: list[str] = []

# THE RELEASE CAP. ONE chore per calm pass. A constant, not a literal buried in
# the loop, so the rule is visible and so the herd test can pin it.
_PRESSURE_RELEASES_PER_PASS = 1

# THE EPISODE SUMMARY (finding 12, "a mis-set bar must not be invisible").
#
# The fail-open contract covers an UNREADABLE reading. It does nothing for a
# MIS-SET BAR, which is the more likely failure: 300 is one measurement of one
# instantaneous quantity on one host. If a host's healthy baseline is above
# 300, the gate is permanently on, every chore is starved, and the ONLY
# symptom is one log line per episode in a log nobody reads.
#
# So the FIRST calm beat after an episode logs a SUMMARY carrying how long the
# episode lasted, how many chores were deferred during it, and how many are
# still queued. That gives a reader the signal — "the gate was closed for 6
# hours" — without building a supervisor subsystem.
#
# The full supervisor (a finding of its own: the host pressure is high for an
# unusually long time) is a SEPARATE change and is NOT in scope.
#
# KNOWN LIMIT, stated rather than hidden: a host whose baseline sits ABOVE the
# bar never produces a calm beat, so it never produces this summary either.
# That case — the purest mis-set bar — is what the supervisor would cover.
_pressure_episode_started_at: Optional[float] = None
_pressure_episode_deferred: list[str] = []
_pressure_episode_summarised = False


def _pressure_deferral_message(pressure: host_pressure.HostPressure) -> str:
    """The log line for a deferral episode. Names the chore and the reading."""
    return (
        f"host-pressure: deferring chore under host pressure — "
        f"{pressure.describe()}"
    )


def _log_pressure_deferral_once(
    task_name: str, pressure: host_pressure.HostPressure
) -> None:
    """Log the FIRST deferral of an episode for `task_name`, then stay silent.

    Once per episode, not once per beat: the daemon's loop runs every 60 s and a
    chore that is deferred for hours would otherwise write hundreds of identical
    lines — the same repetition the repo's `dedupe.emit_once` and the
    `host-load.py` "first fire of an episode" pattern exist to prevent.

    The latch is cleared when the host goes back genuinely calm AND the release
    backlog has drained, so a SECOND episode (a busy afternoon, then a busy
    evening) is announced again.
    """
    global _pressure_episode_started_at, _pressure_episode_deferred
    if task_name in _pressure_deferral_logged:
        return
    _pressure_deferral_logged.add(task_name)
    if task_name not in _pressure_episode_deferred:
        _pressure_episode_deferred.append(task_name)
    if _pressure_episode_started_at is None:
        _pressure_episode_started_at = time.time()
    state.log_line("daemon", f"{_pressure_deferral_message(pressure)} (chore '{task_name}')")


def _clear_pressure_deferrals(pressure: host_pressure.HostPressure) -> None:
    """End the deferral episode now that the host is GENUINELY calm.

    Called once per pass.

    THE LATCH IS CLEARED ONLY BELOW THE CLEAR THRESHOLD
    (`HostPressure.clear_at` — the bar's `DEFAULT_PRESSURE_CLEAR_FRACTION`),
    NOT merely below the bar. A host hovering at 299/300 would otherwise
    alternate busy -> announce -> clear -> busy -> announce, and the
    once-per-episode discipline would fail exactly in the band where it
    matters.

    AN UNREADABLE READING DOES NOT CLEAR THE LATCH. An unreadable reading is
    not evidence of a calm host — it is evidence of a failed `ps` — and
    clearing on it would announce a fresh episode on the next busy beat. Here
    the fail-open direction is INVERTED on purpose: fail-open means "do not
    change the latch", not "clear the latch".

    THE WHOLE LATCH IS CLEARED, AND THAT IS ACCEPTABLE. The previous
    docstring claimed a PER-CHORE clear ("the latch is cleared only for the
    chores that are no longer deferred, so a chore that stays deferred keeps
    its 'already said it' state") that the code never had — a docstring must
    never describe behaviour the code does not have, so the claim and the
    code are made to agree here, in the direction the code already went.

    WHY THE WHOLE-LATCH CLEAR IS ACCEPTABLE. The latch answers ONE question:
    "has this chore's deferral been ANNOUNCED in this episode?". An episode
    is a stretch of time the host was over the bar; it ENDS when the host
    goes genuinely calm. At that point every deferral that episode produced
    is over, and a later deferral of the same chore is a NEW deferral that
    deserves a new announcement — otherwise a chore starved by a host that is
    busy once a day would go silent forever after its first deferral.

    The chores that are still WAITING FOR THEIR RELEASE TURN are a separate
    fact, and they live in `_pressure_release_queue`, which this function
    does NOT touch. The queue is drained one chore per calm pass, so clearing
    the announcement latch does not release the backlog: the two duties are
    independent, and that is exactly why the whole-latch clear is safe.

    THE SUMMARY (finding 12) is logged ONCE per episode, on the first calm
    beat, and carries how long the episode lasted, how many chores were
    deferred and how many are still queued. It is the visible signal for a
    MIS-SET BAR, which the per-episode deferral line cannot show.
    """
    global _pressure_episode_started_at, _pressure_episode_deferred, _pressure_episode_summarised
    if not pressure.calm_enough_to_clear():
        return
    # The SUMMARY, once per episode (finding 12).
    if _pressure_episode_started_at is not None and not _pressure_episode_summarised:
        _pressure_episode_summarised = True
        duration = int(time.time() - _pressure_episode_started_at)
        hours, rest = divmod(duration, 3600)
        mins, secs = divmod(rest, 60)
        state.log_line(
            "daemon",
            f"host-pressure: episode over after {hours}h{mins}m{secs}s — "
            f"{len(_pressure_episode_deferred)} chore(s) deferred "
            f"({', '.join(_pressure_episode_deferred)}); "
            f"{len(_pressure_release_queue)} still queued for release",
        )
    # THE EPISODE IS OVER: the whole latch clears, and the episode bookkeeping
    # resets so the next episode is announced afresh.
    _pressure_deferral_logged.clear()
    _pressure_episode_started_at = None
    _pressure_episode_deferred = []
    _pressure_episode_summarised = False


def _pressure_queue_for_release(task_name: str) -> None:
    """Put a deferred chore on the release queue, once.

    The queue is the list of chores waiting for their turn to run. A chore
    already on it is not added twice, so a chore deferred on every beat of a
    long episode occupies ONE slot, not one per beat.
    """
    if task_name not in _pressure_release_queue:
        _pressure_release_queue.append(task_name)


def _pressure_next_release(tasks: list[Task], limit: int = _PRESSURE_RELEASES_PER_PASS) -> list[str]:
    """The queued chores allowed to run on THIS calm pass, in queue order.

    The queue's own order is the release order — a chore deferred first is
    released first, so the backlog drains in the order it was built.

    A queued chore that is NOT DUE does not consume the pass's turn: it is
    skipped and the next DUE queued chore takes the slot. Otherwise a chore
    with a long interval could hold the queue for hours while the chores
    behind it — which are due RIGHT NOW — waited with it.

    `limit` is `_PRESSURE_RELEASES_PER_PASS` (ONE). It is a parameter so the
    rule is testable as a rule, not as an accident of the loop.
    """
    if limit <= 0:
        return []
    due = {t.name for t in tasks if t.is_due()}
    chosen: list[str] = []
    for name in _pressure_release_queue:
        if name in due and len(chosen) < limit:
            chosen.append(name)
    return chosen


def _pressure_released(task_name: str) -> None:
    """A queued chore has run: take it off the queue.

    The "already announced" state is NOT touched here: the announcement
    belongs to the EPISODE, and the episode ends on a calm beat (see
    `_clear_pressure_deferrals`), not on this chore's release.
    """
    if task_name in _pressure_release_queue:
        _pressure_release_queue.remove(task_name)


def _pressure_gated(task: Task, pressure: host_pressure.HostPressure) -> bool:
    """Must this task be DEFERRED because the host is over the pressure bar?

    THE CLAUSE UNDER TEST IS THE ONLY ONE THAT CAN REFUSE THE SUBJECT. The
    exemption is checked FIRST and the reading SECOND, so a test of the gate
    cannot be satisfied by an earlier clause refusing the subject — the
    vacuous-test failure this repo has already produced three times.

    The exemption is the `Task.pressure_exempt` FLAG, not a name comparison:
    the runaway-kill beat is the mechanism that ENDS host pressure, so a gate
    that deferred it whenever the host is busy would suppress the one chore
    that exists to relieve the busy — a deadlock, and the 2026-10-20 incident
    is exactly the situation where it is needed most.
    """
    if task.pressure_exempt:
        return False
    if not pressure.over:
        return False
    return True


def _run_due_tasks(
    tasks: list[Task],
    yielded: set[str],
    pressure: Optional[host_pressure.HostPressure] = None,
) -> bool:
    """One due-pass over `tasks` (extracted from main() for testability after the
    2026-07-17 oauth-rotation starvation incident).

    Foreground tasks run synchronously as before, bounded by a per-beat foreground
    budget (TRDD-QJ5LP4W2): once cumulative foreground runtime this pass reaches
    _FOREGROUND_BUDGET_SEC, remaining non-floor foreground tasks are deferred to the
    next pass (their last-run untouched, so they stay due) rather than run now.
    _FOREGROUND_FLOOR tasks (the OAuth survival chain) always run regardless of
    budget. Background (bulk) tasks run in ONE detached child at a time — the bulk
    lane: finished children are reaped first (stamping last-run/failcount), then at
    most one due background task is spawned. One lane (not N children) preserves the
    old single-loop serialization between the bulk chores themselves. A due
    background task deferred by a busy lane stays due and is retried on the next
    pass. Returns whether the bulk lane is busy AFTER the pass, for the sleep
    computation.

    THE HOST-PRESSURE GATE (TRDD-C8SALZOO). A task whose `_pressure_gated` verdict
    is True does NOT run: it stays DUE (its last-run stamp is untouched) and runs at
    the next calm beat.

    THE PROBE IS TAKEN ONCE PER PASS, HERE, and not once per chore — the card's
    requirement (b): "the gate must not add a per-chore probe that costs a
    subprocess spawn each". `_run_due_tasks` IS the per-pass structure, so this is
    the single place the reading is taken and the single place it is consulted.

    `pressure` is an INJECTION POINT for the tests: a caller that passes a reading
    supplies it and no probe happens at all. A caller that passes None gets the
    real reading (the daemon's own path). The test seam for the real reading is
    the `JANITOR_RUNNABLE_COUNT` env var inside `host_pressure`.
    """
    if pressure is None:
        pressure = host_pressure.read_pressure()
    for task in tasks:
        if task.background:
            task.poll_background()  # reap even while yielded/paused — bookkeeping only
    bulk_busy = any(t.child_alive() for t in tasks if t.background)
    # Decided ONCE, before the loop, so the choice cannot depend on where we are in
    # list order — that dependence is exactly the starvation `_next_bulk_task` cures.
    bulk_next = None if bulk_busy else _next_bulk_task(tasks, yielded)
    # Dispatch order for the loop below: FLOOR TASKS FIRST, then oldest-last-run-first
    # among the rest. Floor-first is load-bearing, not cosmetic — an age-only sort
    # (the pre-fix bug) can place a floor task's dispatch AFTER a non-floor task that
    # merely ran longer ago, so the survival beat waits behind a legal foreground body
    # instead of the reverse. Registration order used to guarantee floor-first before
    # this sort existed; the two-key sort restores that guarantee while keeping the
    # age-based starvation fix for everything else — mirrors `_next_bulk_task`'s own
    # fix so a non-floor task near the tail of the fixed registration order isn't
    # structurally the one that always pays for an over-budget beat. Background
    # dispatch is unaffected by position (`bulk_next` is a fixed object, selected
    # above).
    dispatch_order = sorted(
        tasks, key=lambda t: (t.name not in _FOREGROUND_FLOOR, t._last_run())
    )
    budget_used = 0.0
    budget_exceeded_logged = False
    # The pressure latch is cleared when the host is GENUINELY calm (below the
    # hysteresis threshold), so a SECOND episode is announced again — a busy
    # afternoon and a busy evening are two episodes. A host hovering in the
    # hysteresis band keeps its latch, so the once-per-episode discipline holds.
    _clear_pressure_deferrals(pressure)
    # THE METERED RELEASE (finding 9, "no thundering herd"). On a calm pass, at
    # most ONE queued chore is released; the rest stay queued for later calm
    # passes. On a BUSY pass nothing is released at all, and every due chore is
    # deferred as usual.
    release_slot: list[str] = []
    if not pressure.over:
        release_slot = _pressure_next_release(tasks)
    for task in dispatch_order:
        # A kill-switch set mid-loop skips the REMAINING tasks NOW, not after the current
        # (up to 1800s) task finishes — TRDD-ME8V2YJF component B. Pause and maintenance
        # used to join it here; both are gone (owner directive 2026-07-31), so the only
        # thing that stops the chores is the stop that also stops the daemon.
        if not _running or gs.kill_switch_present():
            break
        if task.name in yielded:
            continue  # the active server owns this chore (Phase B2)
        if task.own_thread:
            continue  # its own thread runs it — never the main loop (2026-10-03 stall)
        if not task.is_due():  # a task with a live child is never due (time_until_due)
            continue
        # THE PRESSURE GATE. Checked AFTER the ownership/due checks (so a task that
        # is not due is not "deferred" — it was never going to run) and BEFORE the
        # dispatch. The gate NEVER stamps last-run: the chore stays DUE and runs at
        # the next calm beat, which is the card's acceptance (1).
        #
        # A QUEUED CHORE IS RELEASED, NOT GATED, ON A CALM PASS — but only the
        # ones that hold this pass's release slot. Every other queued chore stays
        # queued, so a backlog drains one chore per calm pass instead of all at
        # once (finding 9). A chore that was never deferred is not in the queue
        # and is dispatched normally.
        if task.name in _pressure_release_queue:
            if task.name not in release_slot:
                continue  # still waiting its turn — stays due, stays queued
            # It holds a slot: it runs, and it leaves the queue below.
        elif _pressure_gated(task, pressure):
            _log_pressure_deferral_once(task.name, pressure)
            _pressure_queue_for_release(task.name)
            continue
        if task.background:
            if bulk_busy or task is not bulk_next:
                continue  # one bulk lane: defer; the task stays due for the next pass
            task.spawn_background()
            bulk_busy = True
            _pressure_released(task.name)
            continue
        if task.name not in _FOREGROUND_FLOOR and budget_used >= _FOREGROUND_BUDGET_SEC:
            if not budget_exceeded_logged:
                state.log_line(
                    "daemon",
                    f"chore-coordination: foreground budget {_FOREGROUND_BUDGET_SEC}s "
                    f"exceeded ({budget_used:.0f}s used this pass) — deferring remaining "
                    "non-floor tasks",
                )
                budget_exceeded_logged = True
            continue  # stays due; last-run untouched, retried next pass
        budget_used += task.run()
        _pressure_released(task.name)
    return any(t.child_alive() for t in tasks if t.background)


def _sleep_seconds(tasks: list[Task], yielded: set[str], bulk_busy: bool) -> int:
    """Seconds the main loop should sleep before the next due-pass.

    Yielded tasks are excluded — a due-but-yielded task would report
    time_until_due()==0 and clamp the sleep to 1 s, a busy-spin for as long as the
    server stays up (Phase B2). A due background task deferred by a busy bulk lane
    contributes the recheck beat instead of 0 for the same reason."""

    def contribution(t: Task) -> int:
        ttd = t.time_until_due()
        if t.background and bulk_busy and ttd == 0:
            return _BULK_RECHECK_SEC
        return ttd

    next_due = min(
        (contribution(t) for t in tasks if t.name not in yielded),
        default=_LOOP_CEILING_SEC,
    )
    return max(1, min(_LOOP_CEILING_SEC, next_due))


def _report_foreign_era_daemon(self_pid: int, reported: set[int]) -> None:
    """Detect a SECOND daemon publishing itself at another era's path (TRDD-QK7M2B0X).

    `acquire_singleton_dual` is supposed to make this impossible — it holds every era's
    inode, so a peer of either era must lose. But "impossible by construction" is a claim,
    and an unverified claim about a singleton is exactly how the last two-daemon bug stayed
    hidden: `daemon.heartbeat.ts` kept advancing, so the host looked healthy while two
    processes ran the same chores. This costs one stat plus one `kill(pid, 0)` per era per
    tick and turns that silence into an indexed HIGH finding.

    `reported` is the caller's per-process dedupe set: the condition persists across every
    tick, and an append-only ledger growing by a line per tick is its own outage.
    """
    try:
        foreign = gs.foreign_era_daemons(self_pid)
    except Exception as exc:  # noqa: BLE001 — a diagnostic must never stop the loop
        state.log_line("daemon", f"foreign-era daemon check skipped: {exc}")
        return
    for era, pid in foreign:
        if pid in reported:
            continue
        reported.add(pid)
        msg = f"second daemon detected: pid {pid} published at the {era} era path (this daemon is {self_pid})"
        state.log_line("daemon", msg)
        try:
            findings_ledger.record(sev="HIGH", code="DAEMON-DOUBLE", src="daemon", msg=msg)
        except Exception as exc:  # noqa: BLE001 — an unfilable finding must not stop the loop
            state.log_line("daemon", f"DAEMON-DOUBLE ledger write failed: {exc}")


# 4 h is not a design default — it's the peer's own absorbed-beat cadence (the same 4 h
# floor the card's directive names): "no session raised the flag within one full absorbed
# beat" is that sentence made literal. TRDD-A70YJLXN.
_VERSION_UPDATE_ABSORBED_BEAT_SEC = 4 * 3600.0


def _floor_statement_due(
    now: float,
    server_owns_chore: bool,
    last_raised: int | None,
    logged_exists: bool,
    logged_value: int | None,
) -> bool:
    """True iff the yielded-host floor-mechanism statement (TRDD-A70YJLXN) should log now.

    Fires only when the server owns `version-update` AND no janitor session has raised
    `version-update-requested.flag` within one absorbed beat (4 h) — `last_raised` is the
    never-consumed sibling stamp (`global_state.version_update_last_raised`), not the flag
    itself: the peer's server-side consumer clears the flag within one poll, so on a
    perfectly healthy armed host "flag absent while yielded" is the NORMAL steady state
    between raises, not evidence that nobody is watching. AND only when `last_raised`
    differs from `(logged_exists, logged_value)` — the PERSISTED memory of which silence
    was already reported (`global_state.version_update_floor_logged_for`, not a module
    variable: a daemon restart must not repeat the line, and the corpus records a
    crash-loop failure mode where the daemon restarts every heartbeat — a module-only
    memory is exactly the state a restart erases) — so a permanently server-owned host
    prints the line once, not once an hour forever, and NOT again on every restart."""
    if not server_owns_chore:
        return False
    if last_raised is not None and (now - last_raised) < _VERSION_UPDATE_ABSORBED_BEAT_SEC:
        return False
    return not (logged_exists and logged_value == last_raised)


def _maybe_log_version_update_floor_statement(server_owns_chore: bool, now: float | None = None) -> bool:
    """Loop-side wrapper (TRDD-A70YJLXN): logs the floor statement via `_floor_statement_due`
    and persists the "logged for" memory to control_dir(). Reads `last_raised` from
    global-state itself (real epoch seconds — `now` must be the same clock, so both default
    to `time.time()`, injectable together for tests). Returns whether it logged.

    NOTE: can fire once during the ~90 s server-death liveness handover (the window before
    `server_owns_chore` itself flips back to False) — true at the time it fires (the server
    WAS the last confirmed owner and nobody had raised the flag), and harmless: the next
    loop iteration's re-evaluation is what actually matters, this is not a state machine
    that needs undoing."""
    if now is None:
        now = time.time()
    last_raised = gs.version_update_last_raised()
    logged_exists, logged_value = gs.version_update_floor_logged_for()
    if not _floor_statement_due(now, server_owns_chore, last_raised, logged_exists, logged_value):
        return False
    gs.set_version_update_floor_logged_for(last_raised)
    state.log_line(
        "daemon",
        "chore-coordination: version-update is server-owned on this host and no "
        "janitor session has raised version-update-requested.flag in the last 4 h — "
        "a newer release lands on the peer's 4 h absorbed beat until a session "
        "raises it (TRDD-A70YJLXN)",
    )
    return True


def _consume_version_update_request(tasks: list[Task]) -> bool:
    """Release-triggered self-update consume (TRDD-Y9KM5RCJ).

    If a session `version-update` detector raised the request flag (the plugin cache is
    behind the latest GitHub release), CLEAR it first — clear-before-run: a run that
    fails is re-signalled by the detector's next ~5 min fire, so a crash after a
    clear-after-run can never strand the request — then run the version-update Task
    exactly once via its `.run()` wrapper. Going through the Task (not a bare
    `task_version_update()` call) FORCES the run past the 6 h cadence yet keeps the
    normal bookkeeping: the last-run stamp resets the 6 h clock and the failcount/backoff
    supervision still applies. The detector only re-requests while genuinely behind, so on
    a successful update the requests stop (self-terminating); from the 3rd consecutive
    failure (vu.FORCED_RUN_BACKOFF_AFTER_FAILS) the request is cleared but the run waits
    until the Task is due on its own backoff (TRDD-2L6723F2): forcing it on every ~5 min
    re-raise looped 262 times on 2026-12-20.
    Returns True iff a request was consumed. Called from the main loop AFTER the
    stop/pause/maintenance branches — a stopped or idled daemon must never self-update."""
    if not gs.version_update_requested_present():
        return False
    gs.clear_version_update_request()
    for task in tasks:
        if task.name == "version-update":
            fails, due = task._failcount(), task.time_until_due()
            if vu.forced_run_blocked_by_backoff(fails, due):  # TRDD-2L6723F2
                _version_update_log(f"version-update: request cleared, run skipped (consecutive={fails}, due in {due}s)")
            else:
                task.run()
            break
    return True


class _RotatorTickThread(threading.Thread):
    """Runs the `own_thread` oauth-rotator-tick task on its own 1 s-polled cadence.

    WHY (incident 2026-10-03): the single-threaded main loop sat ~31 min inside a step
    OUTSIDE `_run_due_tasks` (prime suspect `_consume_plugin_update_requests`), and the 60 s
    rotator tick — which only the main loop ran — stopped with it. The tick now has its own
    thread; the task body (`task_oauth_rotator_beat`: the tick; the R4 alarm has its own `_RotatorAlertThread`) runs here
    after every tick, via `Task.run()` so failcount/backoff bookkeeping is unchanged.

    The thread NEVER writes the daemon heartbeat (`_thread_state.no_heartbeat`): the heartbeat
    must keep proving the MAIN loop is alive, or `_kill_wedged_daemon` could not detect a
    stuck main loop. Cross-process exclusion is unchanged: `rotator.py` takes its own
    non-blocking flock (a lock released by the OS on process death, so a killed daemon cannot
    lock out its successor); concurrent `oauth-recovery` / manual runs just skip. The tick
    child is a `_run_workload` subprocess (`start_new_session`, no `preexec_fn`) killed by the
    existing timeout ladder, which also stops it on shutdown (`_running`)."""

    def __init__(self, task: Task, name: str = "rotator-tick") -> None:
        super().__init__(name=name, daemon=True)  # `spawn-watch` runs on a second instance
        self._task = task
        self._stop_evt = threading.Event()
        self._wedge = threading.Event()
        self._yielded = threading.Event()

    def request_wedge_tick(self) -> None:
        self._wedge.set()

    def set_yielded(self, yielded: bool) -> None:
        """The ai-maestro server owns the tick while True (decided by the main loop)."""
        if yielded:
            self._yielded.set()
        else:
            self._yielded.clear()

    def shutdown(self, timeout: float) -> None:
        self._stop_evt.set()
        self.join(timeout)

    def run(self) -> None:
        _thread_state.no_heartbeat = True
        while not self._stop_evt.wait(1.0):
            if self._yielded.is_set() or gs.kill_switch_present():
                continue
            wedge = self._wedge.is_set()
            if not (wedge or self._task.is_due()):
                continue
            self._wedge.clear()
            # TRDD-PAHO6KWK: the wedge context is marked on this thread only. It used to be
            # os.environ["JANITOR_ROTATOR_WEDGE_TICK"], but os.environ is shared by every
            # daemon thread: any subprocess another thread spawned meanwhile inherited the flag,
            # and mutating the environment while another thread forks is not thread-safe.
            # `task_oauth_rotator_tick` (run on this thread) reads the mark and hands the flag
            # to the rotator subprocess alone.
            _thread_state.wedge_tick = wedge
            try:
                self._task.run()
            finally:
                _thread_state.wedge_tick = False


_ROTATOR_ALERT_INTERVAL_S = 60.0  # same cadence the alarm had when it rode the 60 s tick


class _RotatorAlertThread(threading.Thread):
    """Runs the rotator alert evaluation on its OWN small thread, every `interval_s`.

    WHY (USER ruling 2026-10-21, review of 6f3dd945): the evaluation used to run after the tick
    on the tick thread, so a hung tick also blocked its own tick-stalled alarm, and the main loop
    recorded a ~31 min stall on 2026-10-03. This thread shares neither. It reads state files only
    (never a keychain: `supervisor._slot_facts` stays out of this loop), notifies through
    `notify.notify_episode` (one notification per episode, shared sent-store), and is NOT
    yielded to the ai-maestro server: the daemon is the single notifier, so the user gets
    exactly one notification whoever runs the tick. While the server owns the tick only the
    tick-stalled check is switched off (`set_tick_yielded`). Never writes the daemon heartbeat."""

    def __init__(
        self,
        eval_fn: Optional[Callable[[bool], None]] = None,
        interval_s: float = _ROTATOR_ALERT_INTERVAL_S,
    ) -> None:
        super().__init__(name="rotator-alert", daemon=True)
        self._eval_fn = eval_fn or _evaluate_rotator_alert
        self._interval_s = interval_s
        self._stop_evt = threading.Event()
        self._tick_yielded = threading.Event()

    def set_tick_yielded(self, yielded: bool) -> None:
        if yielded:
            self._tick_yielded.set()
        else:
            self._tick_yielded.clear()

    def shutdown(self, timeout: float) -> None:
        self._stop_evt.set()
        self.join(timeout)

    def run_once(self) -> None:
        """One evaluation pass (the thread's loop body; tests call it directly)."""
        if gs.kill_switch_present() or not oauth_supervisor.opt_in_present():
            return
        # The server-owns probe is read here too, not only via set_tick_yielded: the FIRST pass runs at
        # thread start, before the main loop has published the yield state, and a server-owned tick
        # stamp is not ours to judge (a false tick-stalled alarm otherwise).
        self._eval_fn(not (self._tick_yielded.is_set() or oauth_supervisor._server_owns_chores()))

    def run(self) -> None:
        _thread_state.no_heartbeat = True
        while True:
            try:
                self.run_once()
            except Exception as exc:  # noqa: BLE001 - one bad pass must not end the thread
                state.log_line("daemon", f"rotator-alert: pass failed: {exc}")
            # One pass at thread start, then wait: a daemon restart must evaluate at once, not 60 s later.
            if self._stop_evt.wait(self._interval_s):
                return


def _own_thread_task(tasks: list[Task], name: str) -> Task:
    """By name, never by position: three chores have a thread of their own."""
    return next(t for t in tasks if t.own_thread and t.name == name)


class _CommitRequestThread(threading.Thread):
    """Serves the commit requests of the mod (TRDD-HYHUEHDK), polling once a second.

    The beat runs through `Task.run()`, so the stamp the mod reads as "a daemon serves requests" comes from this very
    thread. Between beats it steps only when there is work, without the two log lines of a task run. After a failed
    step it waits for the next beat, where the failure counts and the task backoff applies. Never writes the daemon
    heartbeat. On shutdown the commit children go on: each one is a whole commit in its own session."""

    def __init__(self, task: Task, runner: commit_requests.Runner) -> None:
        super().__init__(name="commit-requests", daemon=True)
        self._task = task
        self._runner = runner
        self._stop_evt = threading.Event()
        self._yielded = threading.Event()
        self._hold = False

    def set_yielded(self, yielded: bool) -> None:
        if yielded:
            self._yielded.set()
        else:
            self._yielded.clear()

    def shutdown(self, timeout: float) -> None:
        self._stop_evt.set()
        self.join(timeout)

    def poll(self) -> None:
        if self._yielded.is_set() or gs.kill_switch_present():
            return
        if self._task.is_due():
            self._hold = False
            self._task.run()
            return
        try:
            if not self._hold and self._runner.has_work():
                self._runner.step()
        except Exception as exc:  # noqa: BLE001 - one bad pass must not end the thread
            self._hold = True
            state.log_line("daemon", f"commit-requests: pass failed, next try at the next beat: {exc}")

    def run(self) -> None:
        _thread_state.no_heartbeat = True
        while not self._stop_evt.wait(1.0):
            try:
                self.poll()
            except Exception as exc:  # noqa: BLE001 - the stamp write of Task.run can fail; the thread must live
                _log_swallowed("commit-requests thread", exc)


def _consume_rotator_tick_request(ticker: "_RotatorTickThread") -> bool:
    """Wedge-triggered immediate rotator tick consume (TRDD-GXXKAGY6).

    The session-liveness beat RAISES `rotator-tick-requested.flag` when a confirmed retry
    wedge is on screen (the 429-shaped wall the rotator is the remedy for); this SIGNALS the
    rotator-tick thread to run the tick NOW instead of waiting for its next 60 s beat. It no
    longer runs the tick inline: the tick lives in its own thread so a stalled main loop
    cannot stop rotation (2026-10-03). Clear-before-signal, same shape as
    `_consume_version_update_request` (TRDD-Y9KM5RCJ): the flag is cleared first, a wedged
    pane that persists re-signals on the next detection pass. The wedge context rides to the
    rotator SUBPROCESS as `JANITOR_ROTATOR_WEDGE_TICK=1` in that subprocess's own env only
    (never the shared os.environ, TRDD-PAHO6KWK): the thread marks it on `_thread_state` around
    its `task.run()` and `task_oauth_rotator_tick` passes it to `_run_workload` — see
    `_RotatorTickThread`. Gated by the caller on the task NOT being yielded to the
    ai-maestro server. Returns True iff a request was consumed."""
    if not gs.rotator_tick_requested_present():
        return False
    gs.clear_rotator_tick_request()
    ticker.request_wedge_tick()
    return True


_PROCESS_SIZE_WATCH_INTERVAL_S = 5.0


def _process_size_watch_pass(
    alerted: set[tuple[int, int]],
    *,
    rows: Optional[list[proc_scan.ProcRow]] = None,
    runner: Optional[Callable[[list[str]], None]] = None,
    opener: Optional[Callable[[str, bytes], None]] = None,
    now: Optional[int] = None,
) -> None:
    """Tell the owner ONCE when a process of their own user is above the size ceiling.

    WHY (incident 2026-10-05): a same-user runaway grew unseen because the memory guard only
    looks at janitor-owned processes under system pressure. This only measures and notifies;
    it stops, signals and slows nothing. `rows=None` scans; tests pass real rows.
    """
    # Stamp FIRST on every pass: a deliberately idle pass (kill switch, setting off) must
    # not look like a dead thread to whoever reads the stamp. It is a liveness signal and
    # must never be the reason the watch does nothing (a full disk would otherwise kill every
    # pass at its first line), and one write a minute instead of one every 5 s keeps a
    # watched state folder quiet.
    stamp_rewritten = False
    try:
        stamp = gs.global_state_dir() / "process-size-watch.last-pass.ts"
        if not stamp.exists() or time.time() - stamp.stat().st_mtime > 60:
            state.atomic_write(stamp, str(int(time.time())))
            stamp_rewritten = True
    except OSError as exc:
        state.log_line("daemon", f"process-size-watch: stamp write failed: {exc}")
    if gs.kill_switch_present() or not state.is_truthy_env(
        "CLAUDE_PLUGIN_OPTION_MEMORY_GUARD_ENABLED", True
    ):
        return
    ceiling_mb = state.coerce_int(
        state.plugin_option("CLAUDE_PLUGIN_OPTION_PROCESS_SIZE_CEILING_MB"), 0
    )
    ceiling_b = ceiling_mb * (1 << 20) if ceiling_mb else proc_scan.default_ceiling_b()
    if ceiling_b <= 0:
        return
    if rows is None:
        rows = proc_scan.scan_same_user()
    # WHY (hang of 2026-10-05 left no evidence of which processes were large; TRDD-63BJOH4H):
    # one `process-top` line a minute (about 0.4 MB a day, so the 1 MiB log with one backup
    # holds two to five days) naming the 5 largest processes. Same-user processes only: that
    # is all the scan sees. A record, not an alert, so protected pids are included. Not
    # written when the ceiling is disabled (early return above), by choice.
    if stamp_rewritten and rows:
        try:
            t = now if now is not None else int(time.time())
            top = sorted(rows, key=lambda r: max(r.footprint_b, r.resident_b), reverse=True)[:5]
            state.log_line(
                "process-top",
                "top5: " + "; ".join(
                    f"pid={r.pid} {proc_scan.label_from_argv(r.exe, proc_scan.argv_of(r.pid))} "
                    f"footprint={r.footprint_b // (1 << 20)}MB resident={r.resident_b // (1 << 20)}MB "
                    f"age={max(0, t - r.start_s)}s"
                    for r in top
                ),
            )
        except Exception as exc:  # noqa: BLE001
            state.log_line("daemon", f"process-size-watch: top record failed: {exc}")
    protected = frozenset({os.getpid(), os.getppid()})
    mb = 1 << 20
    for r in proc_scan.over_ceiling(rows, ceiling_b, protected):
        key = (r.pid, r.start_s)
        if key in alerted:
            continue
        # Mark BEFORE log and push: a push that raises must not make the same process alert,
        # log and spawn a notifier again every 5 s for as long as it lives, and must not
        # hide the other oversized processes behind it.
        alerted.add(key)
        try:
            argv = proc_scan.argv_of(r.pid)
            label = proc_scan.label_from_argv(r.exe, argv)
            # WHY (TRDD-DYXXL1BG): age and the largest file among its absolute-path arguments
            # (the interpreter's script excluded) let a detection be judged afterwards (big
            # legitimate edit vs runaway on a small file). Size only: no argument text and no
            # file name reaches the line.
            largest = proc_scan.largest_arg_file_kb(
                argv[2:] if proc_scan.is_script_run(r.exe, argv) else argv[1:]
            )
            largest_txt = "none" if largest is None else f"{largest}kB"
            age_s = max(0, (now if now is not None else int(time.time())) - r.start_s)
            state.log_line(
                "daemon",
                f"process-size-watch: pid={r.pid} {label} footprint={r.footprint_b // mb}MB "
                f"resident={r.resident_b // mb}MB ceiling={ceiling_b // mb}MB "
                f"age={age_s}s largest_arg_file={largest_txt}",
            )
            outcome = notify.push(
                sev="CRITICAL", code="PROCESS-SIZE", project="process-size-watch",
                summary=proc_scan.alert_summary(r.pid, label, r.start_s),
                hint="check Activity Monitor", runner=runner, opener=opener, now=now,
            )
            state.log_line("daemon", f"process-size-watch: notify[PROCESS-SIZE]: {outcome}")
        except Exception as exc:  # noqa: BLE001
            state.log_line("daemon", f"process-size-watch: notify failed: {exc}")
    # An empty scan is an error or a foreign platform, not proof the processes are gone.
    if rows:
        alerted.intersection_update({(r.pid, r.start_s) for r in rows})


class _ProcessSizeWatchThread(threading.Thread):
    """Runs the process-size watch every few seconds, independent of the main loop.

    It never calls the heartbeat tick, so a stuck main loop stays detectable."""

    def __init__(
        self, pass_fn: Optional[Callable[[set[tuple[int, int]]], None]] = None
    ) -> None:
        super().__init__(name="process-size-watch", daemon=True)
        self._pass_fn = pass_fn or _process_size_watch_pass
        self._stop_evt = threading.Event()
        self._alerted: set[tuple[int, int]] = set()

    def shutdown(self, timeout: float) -> None:
        self._stop_evt.set()
        self.join(timeout)

    def run(self) -> None:
        _thread_state.no_heartbeat = True
        while not self._stop_evt.wait(_PROCESS_SIZE_WATCH_INTERVAL_S):
            try:
                self._pass_fn(self._alerted)
            except Exception as exc:  # noqa: BLE001
                # The incident was a guard that silently did not run: one bad pass must
                # not end the thread.
                state.log_line("daemon", f"process-size-watch: pass failed: {exc}")


_OVERRUN_WATCH_INTERVAL_S = 5.0
# thread id -> (task name, start epoch, start monotonic) of every `Task.run` in flight. The
# lock guards ONLY this dict. WHY (6CF3L7IJ): every Task.run takes the lock in its `finally`
# (main loop + rotator-tick thread), so disk I/O under it would let a stalled disk block every
# task's exit behind the watch: the observer would lengthen the stall it records.
_overrun_runs: dict[int, tuple[str, float, float]] = {}
_overrun_lock = threading.Lock()


def _overrun_stamp_path(name: str) -> Path:
    return gs.global_state_dir() / f"task-overrun.{name}.ts"


def _overrun_register(name: str, t0: float, m0: float) -> None:
    with _overrun_lock:
        _overrun_runs[threading.get_ident()] = (name, t0, m0)


def _overrun_clear(name: str) -> None:
    """Drop this thread's run and its stamp. Called from `Task.run`'s `finally`, so it must
    never raise: a stamp that cannot be removed is only a stale diagnostic file."""
    with _overrun_lock:
        _overrun_runs.pop(threading.get_ident(), None)
    # WHY unlink outside the lock: disk I/O under `_overrun_lock` would stall every task's exit
    # (see the registry comment). A stamp the watch writes after this pop is removed by the
    # watch's own re-check; a rare leftover is swept at the next daemon start.
    # Concurrent same-name runs could remove each other's stamp; the next pass rewrites it within
    # one interval, acceptable because each task name runs on one thread.
    with contextlib.suppress(OSError):
        _overrun_stamp_path(name).unlink()


def _overrun_sweep_stale() -> None:
    """At daemon start, drop stamps left by a previous daemon (first field is its pid).

    WHY: a daemon killed mid-overrun never ran `_overrun_clear`, and a stamp that outlives
    its run would claim a stall that is over. Stamp = `<pid> <task> <start epoch>`."""
    for stamp in gs.global_state_dir().glob("task-overrun.*.ts"):
        try:
            owner = stamp.read_text(encoding="utf-8").split(" ", 1)[0]
            if owner != str(os.getpid()):
                stamp.unlink()
        except OSError as exc:
            state.log_line("daemon", f"overrun-watch: stale stamp sweep failed: {exc}")


class _OverrunWatchThread(threading.Thread):
    """Records a task run that outlives the foreground budget WHILE it is still running.

    WHY (card 6CF3L7IJ): the 30 s budget is only reported after a long body returns, so a
    731 s stall left no trace while it happened. This only observes: it kills, interrupts
    and reschedules nothing. It never calls the heartbeat tick (`no_heartbeat`), so a stuck
    main loop stays detectable. Covers every `Task.run`, including the own-thread rotator
    tick, because registration happens inside `Task.run` itself."""

    def __init__(self) -> None:
        super().__init__(name="overrun-watch", daemon=True)
        self._stop_evt = threading.Event()
        self._reported: set[tuple[int, float]] = set()
        self._write_failed: set[tuple[int, float]] = set()
        self._failure_logged = False

    def shutdown(self, timeout: float) -> None:
        self._stop_evt.set()
        self.join(timeout)

    def _pass(self) -> None:
        # WHY monotonic (not time.time()): after a sleep/wake the wall clock jumps, so every
        # in-flight run would log "still running after ~40000s", and a backward step would
        # silence the line. The wall-clock epoch is kept only for the stamp content. On macOS
        # time.monotonic does not advance during system sleep, so elapsed time after a wake
        # excludes the sleep: that is intended (a sleeping laptop is not a stalled task).
        now = time.monotonic()
        with _overrun_lock:
            snapshot = dict(_overrun_runs)
        live = {(ident, m0) for ident, (_, _, m0) in snapshot.items()}
        self._reported.intersection_update(live)
        self._write_failed.intersection_update(live)
        for ident, entry in snapshot.items():
            name, t0, m0 = entry
            if now - m0 < _FOREGROUND_BUDGET_SEC:
                continue
            # WHY write outside the lock, then re-check: disk I/O under `_overrun_lock` would
            # block every Task.run exit on a stalled disk. If the run ended during the write,
            # `_overrun_clear` may already have unlinked, so remove the stamp we just wrote.
            stamp = _overrun_stamp_path(name)
            # WHY catch OSError around the write only: the stamp is a secondary artefact, the
            # "still running" log line is the signal. An uncaught write failure (missing folder,
            # full disk, permissions) used to end the whole pass, so this run's line and every
            # later entry's line were never written, and `_failure_logged` silenced the rest.
            # Logged once per run, not per pass, to avoid a line every interval.
            try:
                state.atomic_write(stamp, f"{os.getpid()} {name} {int(t0)}")
            except OSError as exc:
                if (ident, m0) not in self._write_failed:
                    self._write_failed.add((ident, m0))
                    state.log_line("daemon", f"overrun-watch: stamp write failed for '{name}': {exc}")
            with _overrun_lock:
                still_running = _overrun_runs.get(ident) == entry
            if not still_running:
                with contextlib.suppress(OSError):
                    stamp.unlink()
                continue
            if (ident, m0) in self._reported:
                continue
            self._reported.add((ident, m0))
            state.log_line(
                "daemon",
                f"task '{name}' still running after {int(now - m0)}s "
                f"(budget {_FOREGROUND_BUDGET_SEC}s)",
            )

    def run(self) -> None:
        _thread_state.no_heartbeat = True
        while not self._stop_evt.wait(_OVERRUN_WATCH_INTERVAL_S):
            try:
                self._pass()
            except Exception as exc:  # noqa: BLE001
                # A broken watch must never reach the main loop; say so once, keep waking
                # on the normal interval (no tight retry loop, no log flood).
                if not self._failure_logged:
                    self._failure_logged = True
                    with contextlib.suppress(Exception):
                        state.log_line("daemon", f"overrun-watch: pass failed: {exc}")


_PLUGIN_UPDATE_LOCK_TIMEOUT_SEC = 30
_PLUGIN_UPDATE_MAX_FAILS = 2
_PLUGIN_UPDATE_SKIP_SEC = 6 * 3600


def _plugin_update_failures_path() -> Path:
    return gs.global_state_dir() / "plugin-update-failures.json"


def _read_plugin_update_failures() -> dict[str, dict[str, int]]:
    """`{"<plugin_id>|<scope>": {fails, skip_until}}`; `{}` when missing or unreadable (the
    only cost of losing it is one extra attempt per request)."""
    try:
        data = json.loads(_plugin_update_failures_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_plugin_update_failures(failures: dict[str, dict[str, int]]) -> None:
    state.atomic_write(_plugin_update_failures_path(), json.dumps(failures))


def _consume_plugin_update_requests() -> int:
    """Universal per-plugin update consume (TRDD-YMTUPQER) — the single-writer half.

    The per-session `plugin-updates` detector cannot run `claude plugin update --scope user`
    itself (N sessions would stampede — issue #7 / PRRD S2.1), so it ENQUEUES a request; this
    consumes each one here (the daemon is the sole user-scope writer). For each queued request:
    clear-before-run (a run that fails is re-signalled by the detector's next ~5 min fire, so a
    daemon crash mid-run never strands it), then — DEFENSE-IN-DEPTH: `is_ai_maestro_plugin_id`
    excludes BOTH the janitor self (Y9KM5RCJ owns its own update) and every ai-maestro fleet
    plugin (fleet-skew lockstep — the USER decision) — run `claude plugin marketplace update
    <mkt>` + `claude plugin update <id> --scope user` under the shared marketplace lock. On a
    real version change, stamp the reload generation so the target's session picks it up.
    Returns the count actually updated. Called from the main loop AFTER the
    stop/pause/maintenance branches — a stopped or idled daemon must never act.

    Incident 2026-10-03: this step ran in the main loop with an UNBOUNDED queue-lock wait and
    two subprocesses (120 s + 180 s) that never refreshed the heartbeat, and the daemon sat
    ~31 min stuck until another session killed it as wedged. So: the queue lock has a timeout
    (a timeout logs and ends this pass), the subprocesses go through `_run_workload` (which
    refreshes the heartbeat), and a request that keeps failing — or kills the daemon mid-run,
    which counts as a failure because the attempt is recorded BEFORE the run — is skipped for
    6 h after 2 consecutive failures, so a restarted daemon does not replay the same wedge."""
    reqs = gs.plugin_update_requests()
    if not reqs:
        return 0
    updated = 0
    failures = _read_plugin_update_failures()
    try:
        for req in reqs:
            plugin_id = str(req.get("plugin_id") or "")
            scope = str(req.get("scope") or "")
            gs.clear_plugin_update_request(  # clear-before-run
                plugin_id, scope, lock_timeout=_PLUGIN_UPDATE_LOCK_TIMEOUT_SEC
            )
            if "@" not in plugin_id or scope != "user":
                continue
            if state.is_ai_maestro_plugin_id(plugin_id):
                state.log_line("daemon", f"plugin-update: skipping self/fleet plugin {plugin_id}")
                continue
            key = f"{plugin_id}|{scope}"
            now = int(time.time())
            rec = failures.get(key) or {}
            if rec.get("fails", 0) >= _PLUGIN_UPDATE_MAX_FAILS:
                if now < rec.get("skip_until", 0):
                    state.log_line(
                        "daemon",
                        f"plugin-update: {plugin_id} failed {rec['fails']}x in a row — "
                        f"skipping until {rec['skip_until']}",
                    )
                    continue
                rec = {}
            # Recorded BEFORE the run: a daemon killed mid-run still counts the attempt.
            failures[key] = {"fails": rec.get("fails", 0) + 1, "skip_until": now + _PLUGIN_UPDATE_SKIP_SEC}
            _write_plugin_update_failures(failures)
            marketplace = plugin_id.split("@", 1)[1]
            with gs.marketplace_lock() as got:
                if not got:
                    # Contention (not failure) — re-enqueue so a later loop retries without
                    # waiting for the detector's ~5 min re-signal.
                    failures.pop(key, None)
                    _write_plugin_update_failures(failures)
                    gs.request_plugin_update(
                        plugin_id, scope, str(req.get("reason") or ""),
                        lock_timeout=_PLUGIN_UPDATE_LOCK_TIMEOUT_SEC,
                    )
                    state.log_line("daemon", f"plugin-update deferred (marketplace lock held): {plugin_id}")
                    continue
                mkt = _run_workload(
                    ["claude", "plugin", "marketplace", "update", marketplace],
                    timeout=120, max_attempts=1,
                )
                up = None if mkt is None else _run_workload(
                    ["claude", "plugin", "update", plugin_id, "--scope", "user"],
                    timeout=180, max_attempts=1,
                )
            if up is None or up.returncode != 0:
                state.log_line(
                    "daemon",
                    f"plugin-update {plugin_id} failed ({failures[key]['fails']}/"
                    f"{_PLUGIN_UPDATE_MAX_FAILS} before a {_PLUGIN_UPDATE_SKIP_SEC // 3600} h skip)"
                    f"{'' if up is None else f' rc={up.returncode}'}",
                )
                continue
            failures.pop(key, None)
            _write_plugin_update_failures(failures)
            # Share the ROBUST matcher with the other two update paths in this file (audit
            # finding 4). A bare `"updated from"` substring made any CLI wording change —
            # "Updated from", "updated to vX", an arrow form, localized output — a false
            # negative: the plugin IS updated on disk, but no reload generation is stamped, so
            # every live session keeps running the OLD cached code until some other path
            # happens to set the flag.
            if _stdout_proves_plugin_updated(up.stdout or ""):
                gs.set_reload_flag(f"plugin-update@{plugin_id}")
                state.log_line("daemon", f"plugin-update: updated {plugin_id} [scope=user]; reload flag set")
                updated += 1
            else:
                state.log_line("daemon", f"plugin-update {plugin_id}: no change (rc={up.returncode})")
    except TimeoutError as exc:
        state.log_line("daemon", f"plugin-update: request-queue lock wait timed out — skipping this pass: {exc}")
    return updated


def _setup_os_keepalive() -> None:
    """Best-effort L0 OS-keepalive setup at daemon startup (singleton only — runs after the
    flock is held). Refresh the DATA closure from the FRESHEST cache so a future OS respawn
    runs current code, then register the OS service ONCE. Registration is gated on
    `not is_installed()` because re-running it on the launchd-spawned daemon's OWN startup
    would bootout the running process — a self-kill loop (TRDD-71ABD7V7). Never raises."""
    try:
        if not ka.opted_in():
            return
        src = ka.latest_cache_scripts_dir() or _HERE
        try:
            ka.restage(src)  # refresh DATA (safe: no OS activation, no bootout)
        except OSError as exc:
            state.log_line("daemon", f"os-keepalive restage skipped: {exc}")
        if not ka.is_installed():
            ok, msg = ka.activate()
            state.log_line("daemon", f"os-keepalive activate: ok={ok} ({msg})")
    except Exception as exc:  # noqa: BLE001 — keepalive must NEVER kill the daemon it protects
        state.log_line("daemon", f"os-keepalive setup skipped: {exc}")


def _keepalive_self_heal() -> bool:
    """For the OS-spawned (`--keepalive`) daemon ONLY: when a newer cache version exists,
    re-stage it into DATA and return True to signal a graceful exit so launchd respawns on
    the fresh code (the launched entry path is stable; only the daemon.py beside it is
    refreshed). Returns False (keep running) otherwise. Exits ONLY after verifying the
    re-stage actually made the staged code current, so a persistent copy failure can't loop
    exit→respawn→exit. Never raises."""
    if not _KEEPALIVE_INSTANCE:
        return False
    try:
        if not ka.opted_in():
            return False
        src = ka.latest_cache_scripts_dir()
        if src is None or ka.staged_is_current(src):
            return False
        ka.restage(src)
        if ka.staged_is_current(src):
            state.log_line("daemon", "os-keepalive: newer version staged → exit for respawn")
            return True
    except Exception as exc:  # noqa: BLE001
        state.log_line("daemon", f"os-keepalive self-heal skipped: {exc}")
    return False


def _uninstall_os_keepalive() -> None:
    """Best-effort: remove the OS keepalive on a machine-wide kill-switch stop so launchd
    never resurrects a daemon the user deliberately disarmed. A no-op if nothing was
    installed. Never raises."""
    try:
        ok, msg = ka.uninstall()
        state.log_line("daemon", f"os-keepalive uninstall: ok={ok} ({msg})")
    except Exception as exc:  # noqa: BLE001
        state.log_line("daemon", f"os-keepalive uninstall skipped: {exc}")


def _repair_tool_path() -> None:
    """Give this daemon a PATH that can actually find its tools (TRDD-VQ4LX7ND).

    A launchd/systemd child inherits a bare PATH with no `/opt/homebrew/bin`, so
    `tmux` was unresolvable and `fleet_scan._run` swallowed the FileNotFoundError
    into "" — the guardian saw zero panes and skipped every rearm IN SILENCE (254
    consecutive `UNREACHABLE ({})` beats, while the same code fired 93 injections
    from a session-spawned daemon that had a login PATH). Must run before ANY
    subprocess, so both the scan probes and the keystroke sends can resolve.

    The missing-tool line is the other half of the fix: a dead recovery channel is
    now VISIBLE at startup instead of degrading into a mute skip loop.
    FAIL-OPEN — a PATH fault must never brick the daemon.
    """
    try:
        added = daemon_path.ensure_tool_path()
        if added:
            state.log_line("daemon", f"PATH augmented with: {os.pathsep.join(added)}")
        missing = [t for t, p in daemon_path.resolve_injection_tools().items() if p is None]
        if missing:
            state.log_line(
                "daemon",
                f"injection tools MISSING from this daemon's PATH: {', '.join(missing)} "
                "— the matching recovery channels cannot fire",
            )
    except Exception as exc:  # noqa: BLE001 — PATH repair is best-effort, never fatal
        state.log_line("daemon", f"PATH augmentation skipped: {exc}")


def main() -> int:
    # The daemon is a machine-wide singleton, but state.log_line() defaults to
    # a PROJECT-scoped logs/ dir keyed on whatever tree spawned us — so the
    # "global" daemon's log used to scatter into a random project's .janitor/
    # logs/ (issue #9: the per-session watchdog pointed users at a daemon.log
    # under the legacy ~/.claude/janitor-global-state/, which never existed —
    # that legacy rung was later retired outright by TRDD-ULEGRT01). Pin the
    # daemon's log to the global-state dir BEFORE the first log_line() so it is
    # deterministic and the watchdog's `Inspect: <daemon.log>` path is real.
    # setdefault() lets tests/hosts override it.
    os.environ.setdefault("JANITOR_LOG_DIR", str(gs.global_state_dir()))

    gs.init_global_state()
    _repair_tool_path()

    # KEEPQRTN HIGH-2 — feed the crash-loop signal on the OS-respawn path. The crash-loop
    # breaker only counts spawn attempts written by the SESSION path (spawn_daemon_detached).
    # An OS keepalive (launchd/systemd) respawn execs this daemon directly, so a die-on-start
    # daemon respawned by the OS would loop forever invisibly to crash_loop_active() → C4
    # never quarantines the bad version. Record a spawn-attempt stamp HERE (earliest safe
    # point — after init_global_state so the state dir exists, before the flock so a daemon
    # that dies at/after the flock still counted its attempt) so the OS-driven crash loop is
    # visible to the breaker and C4 rolls the bad version back. ONLY on the keepalive path:
    # the session path already records via spawn_daemon_detached, so recording on both would
    # double-count and falsely trip the breaker. FAIL-OPEN: wrapped so a bookkeeping fault
    # can NEVER break daemon startup — this is the deepest immortality layer.
    if _KEEPALIVE_INSTANCE:
        try:
            gs.record_spawn_attempt()
        except Exception as exc:  # noqa: BLE001 — must never brick the OS-respawned daemon
            state.log_line("daemon", f"keepalive spawn-attempt record skipped: {exc}")

    # Singleton: the flock IS the truth. If we cannot acquire it, another
    # daemon is alive — exit silently. PID file / heartbeat are downstream
    # diagnostics; they cannot disagree with the kernel's flock state.
    # The OS-keepalive (L0) instance BLOCKS for the singleton instead of aborting: under
    # launchd/systemd KeepAlive, aborting on a held lock would busy-loop spawn→abort→respawn
    # while a session-spawned daemon holds it. Blocking makes it wait idle (zero churn) and
    # take over when the holder exits. A session-spawned daemon stays non-blocking (loser
    # exits). (TRDD-71ABD7V7.)
    # Dual-era (TRDD-QK7M2B0X phase B step 2): the singleton is held on control_dir()'s
    # daemon.flock AND the old global_state_dir() one for the transition window. A 0.6x
    # daemon knows only the old inode, and flock(2) excludes only processes contending on
    # the SAME file — so holding just the new path would let both eras believe they are the
    # machine's single writer, which is the two-daemon condition §7.2 exists to prevent.
    flock_handle = gs.acquire_singleton_dual(blocking=_KEEPALIVE_INSTANCE)
    if flock_handle is None:
        return 0

    # TRDD-2U8AH82F: one-time staged handover legacy → plugin DATA dir. Runs ONLY
    # here — holding the (legacy-path) singleton flock proves we are the machine's
    # single writer. On success we hold BOTH flocks for this daemon's lifetime
    # (flock-moves-LAST: the NEW lock is taken before the marker flips resolution),
    # and every gs.* call below — including write_daemon_pid — resolves the NEW dir.
    # `new_flock_fd` must stay referenced: closing it would release the NEW lock.
    new_flock_fd = None
    try:
        new_flock_fd = gs.migrate_global_state_to_data_dir()
    except Exception as exc:  # noqa: BLE001 — migration must never brick startup
        state.log_line("daemon", f"global-state migration skipped: {exc}")
    if new_flock_fd is not None:
        # Re-pin the daemon log to the post-migration dir (log_dir() is lru_cached
        # and was resolved against the legacy dir at the top of main()). This is a
        # read-modify-write of the janitor's OWN private override var (never a
        # runtime-hijack var like PATH/LD_*); the value is the internally computed
        # DATA-dir path — no external input ever reaches the environment here. The
        # prior pin is read first and logged so the migration leaves an audit trail
        # of exactly which dir the log moved from (TRDD-82OP4EN9 publish gate).
        log_dir_var = "JANITOR_LOG_DIR"
        previous_pin = os.environ.get(log_dir_var)  # pre-migration (legacy) pin
        os.environ[log_dir_var] = str(gs.global_state_dir())
        state.log_dir.cache_clear()
        state.log_line(
            "daemon",
            f"global state migrated to the plugin DATA dir: {gs.global_state_dir()} "
            f"(TRDD-2U8AH82F; legacy dir kept as read-fallback; "
            f"log re-pinned from {previous_pin})",
        )

    pid = os.getpid()
    # Install the graceful-shutdown handlers BEFORE publishing the pid file.
    # The pid file is the public "I'm alive" signal a supervisor waits on before
    # SIGTERM'ing a stale daemon (request_daemon_restart). If the pid were
    # written first and a SIGTERM arrived in the window before these handlers
    # were installed, the DEFAULT SIGTERM disposition would kill the process
    # outright — skipping the `finally` below that calls remove_daemon_pid() —
    # and orphan a stale pid file (the intermittent
    # test_daemon_sigterm_graceful_shutdown failure: process dead, pid file
    # left behind). Handlers-first guarantees that once the pid file exists, any
    # SIGTERM runs _on_signal and unwinds through the finally, so cleanup always
    # runs and the pid file is removed.
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    try:
        signal.signal(signal.SIGHUP, _on_signal)  # nice-to-have on Unix
    except (AttributeError, ValueError):
        pass

    gs.write_daemon_pid(pid)
    gs.write_heartbeat()
    tasks = _build_tasks()
    state.log_line(
        "daemon",
        f"started (pid={pid}, tasks={[t.name for t in tasks]}, "
        f"intervals={[t.interval_s for t in tasks]})",
    )

    # L0 reboot/crash survival (TRDD-71ABD7V7): install (once) + refresh the OS keepalive so
    # a launchd/systemd service respawns this daemon even with ZERO Claude sessions — the
    # deepest immortality layer, closing the all-sessions-frozen gap that caused the 20-hour
    # freeze. This was held back in v0.16.0 because the pre-#152 CPV persistence gate could
    # not resolve an in-tree OS-keepalive installer and (correctly) flagged it. Issue #152
    # added the plugin-data-sandbox fold, so the installer now points the OS service at the
    # in-tree, CPV-scanned, provably-inert daemon_keepalive_entry.py and the gate resolves it
    # as a CLEAN persistence target — the discriminator used AS DESIGNED, not gamed (the entry
    # is genuinely exec/eval/network/listen-free). Best-effort, never fatal; a no-op when
    # CLAUDE_PLUGIN_OPTION_DAEMON_OS_KEEPALIVE=0.
    _setup_os_keepalive()

    exit_reason = "signal"
    last_keepalive_check = 0.0  # wall-clock stamp gating the keepalive self-heal cadence
    foreign_daemons_reported: set[int] = set()  # per-process dedupe for DAEMON-DOUBLE
    chores_yielded_last_loop = False  # Phase B2 transition logging (yield ↔ resume), not per-tick spam
    # The rotator tick runs in its own thread so a stalled main loop cannot stop rotation
    # (incident 2026-10-03, see _RotatorTickThread). daemon=True: it can never block exit.
    ticker = _RotatorTickThread(_own_thread_task(tasks, "oauth-rotator-tick"))
    ticker.start()
    committer = _CommitRequestThread(_own_thread_task(tasks, "commit-requests"), _commit_runner)
    committer.start()
    spawn_watcher = _RotatorTickThread(_own_thread_task(tasks, "spawn-watch"), "spawn-watch")
    spawn_watcher.start()
    # Own thread for the alert evaluation: a hung tick must not suppress its own tick-stalled alarm.
    alerter = _RotatorAlertThread()
    alerter.start()
    size_watch = _ProcessSizeWatchThread()
    size_watch.start()
    # WHY (6CF3L7IJ): observes task runs that outlive the foreground budget while they run.
    _overrun_sweep_stale()
    overrun_watch = _OverrunWatchThread()
    overrun_watch.start()
    try:
        while _running:
            # Call-time knobs (enabled(), …) can change mid-run even though the
            # import-time intervals above never re-read. One stat per tick — cheap; the parse
            # only fires when refresh_plugin_options_if_changed() sees the mtime move.
            if _KEEPALIVE_INSTANCE:
                state.refresh_plugin_options_if_changed()
            if gs.kill_switch_present():
                # DISARM must reach every OTHER armed session BEFORE we exit: the loop
                # short-circuits here ahead of the task list, so the fleet-stop beat can
                # only act from this branch — a registered Task would NEVER run under a set
                # flag (the whole point of TRDD-ME8V2YJF's reach-every-session half). No-op
                # unless CLAUDE_PLUGIN_OPTION_FLEET_STOP_ENABLED=1 (ships dormant).
                task_fleet_stop()
                exit_reason = "kill-switch"
                break

            # ONE DAEMON PER HOST (TRDD-5ZVS1DDP, ARCHITECTURE §7.2; owner 2026-07-21:
            # "only one daemon can exist at the same time in the host ... otherwise they
            # will conflict and write at the same time in the same files, corrupting
            # them"). It used to be `server_is_alive()`, and that was a silent 6-chore
            # outage: the server advertises `family-a` = 5 of our 11, so a merely-ALIVE
            # server emptied the host of `memory-guard`, `cache-prune`, `rules-cleanup`,
            # `github-config-audit`, `session-liveness` and `fleet-stop` for 10-14 days
            # (ai-maestro#111). Worse, after the spawn gate moved to
            # `server_owns_every_chore()` in d45a843a the two DISAGREED, so
            # `ensure_daemon_running()` spawned a daemon that this branch killed ~4 s
            # later — a spawn/exit flap that burned a process per heartbeat and still
            # left the six chores dark.
            #
            # R1 RESIDENCY (TRDD-4XND73XD / ORH-30, joint handover spec): the old
            # TOTAL-CLAIM exit is REPLACED by standing down — the
            # daemon stays resident, holds the singleton flock, keeps the OS keepalive,
            # and idles on exactly the server-owned chores (the per-chore yield below,
            # now fed by BOTH the liveness claim AND the shared per-chore lease file).
            # Exiting was the one thing that made a lapsed lease unfixable: once the
            # daemon was gone, takeover of a chore the server stopped renewing had to
            # wait for a session heartbeat to respawn us — a chore ownerless for as
            # long as no session fired. A resident daemon also cannot spawn/exit-thrash
            # against the server (the reason the exit uninstalled the keepalive), so
            # the two-owner hazard §7.2 exists to prevent stays prevented by the
            # per-chore yield: no chore is ever run by both sides.
            #
            # Checked SECOND, right after the kill-switch: a deliberate human stop still
            # outranks everything.
            #
            # Detection is by FILE only. The server is "wherever the user installs
            # ai-maestro" and runs under pm2, so we can neither locate nor stop it; the
            # liveness file is the whole handshake.
            # TRDD-ARTTXA7P: THE tick's one liveness read. The yield decision and its
            # transition-log line below derive from this one object;
            # `server_owns_every_chore()` used to take two reads of its own here, ahead of
            # the tick's probe, which made "one read per tick" false at the stale/alive edge.
            probe = harness_backend.server_liveness_probe()

            # The global-MAINTENANCE and global-PAUSE branches stood here. Both idled the
            # daemon without tearing it down — every task workload skipped, heartbeat still
            # ticking so nobody saw us as wedged, sessions still firing on schedule. That
            # combination is precisely what made the silent-disable incident invisible
            # (owner directive 2026-07-31), so both flags and both branches are gone. A
            # machine-wide stop is now the kill-switch alone, which EXITS and is therefore
            # observable. Cost is answered by each session's cadence tier, which slows the
            # fires without stopping the work.

            # Phase B2 (TRDD-PZLVT2RN): while an ACTIVE ai-maestro server RUNS, yield
            # the absorbed chores — running them here too would be "doing the same
            # chores twice". BINARY since TRDD-LU0C5KAR (owner directive 2026-07-17):
            # a running server owns them ALL; its exit (the probe file goes stale
            # within 90 s) hands them ALL back. Resolved once per loop iteration.
            # TRDD-ARTTXA7P: ONE liveness read for the whole tick — `probe`, taken above.
            # The old code read the file up to three times per tick
            # (`server_runs_chores()`, `claimed_chores()` inside `_task_yielded_to_server`,
            # and the transition-log `server_liveness_probe()` call) — three chances for the
            # server's 30 s non-atomic rewrite to land between reads, so the logged reason
            # could describe a different read than the one that flipped the decision.
            # Deriving `server_chores` and `claimed` from the SAME probe object makes that
            # disagreement impossible by construction.
            server_chores = harness_backend.runs_chores_from(probe)
            claimed = harness_backend.claimed_chores_from(probe)
            yielded = _yielded_task_names(tasks, server_chores, claimed)
            # R1 (ORH-27/ORH-30): merge the shared per-chore lease file into the yield.
            # The lease DECIDES (a lapsed lease hands the chore back here, live), while
            # the liveness claim above stays the fallback for a server that has claimed
            # a chore but not yet written its lease. Read failure degrades to no leases
            # (fail toward coverage inside `read_owner_leases`).
            yielded = _apply_leases(
                tasks, yielded, harness_backend.read_owner_leases(), time.time()
            )
            ticker.set_yielded("oauth-rotator-tick" in yielded)
            spawn_watcher.set_yielded("spawn-watch" in yielded)
            alerter.set_tick_yielded("oauth-rotator-tick" in yielded)
            committer.set_yielded("commit-requests" in yielded)
            if bool(yielded) != chores_yielded_last_loop:  # log transitions, not every tick
                chores_yielded_last_loop = bool(yielded)
                # TRDD-HXZ8B0IS: a flap between "yielded" and "resumed" used to log with no
                # clue WHY the liveness read flipped. The probe's ts/age/reason turn that into
                # a one-line diagnosis (e.g. "reason=stale(age=91.2)" pins it to the 90 s
                # window rather than a restart). Still transition-only — no per-tick logging.
                state.log_line("daemon", _chore_coordination_message(yielded, probe))
                # TRDD-R8DRK3DG: the chore's own sink must also say why no `ran` line follows.
                if "version-update" in yielded:
                    _version_update_log("version-update: yielded to ai-maestro server")

            # The consume paths are cadence-bypass entrances to two absorbed tasks, so each
            # gates on ITS OWN task being yielded (not on "anything yielded" — that would
            # over-suppress if the absorbed set ever narrows). While the server owns the
            # update chores the requests stay QUEUED, not consumed — so the moment the
            # server drops, the takeover starts from the pending queue.
            if "version-update" not in yielded:
                # Release-triggered self-update (TRDD-Y9KM5RCJ): consume any pending request
                # from a session detector and run the janitor self-update NOW (≤ ~60 s) instead
                # of on the 6 h version-update beat. Placed AFTER the stop/pause/maintenance
                # branches above (each of which `break`s or `continue`s, so reaching here means
                # the daemon is actively working) and BEFORE the due-loop.
                _consume_version_update_request(tasks)
            else:
                # TRDD-A70YJLXN box 3: a no-armed-session host must not read a frozen
                # version-update.last-run.ts as healthy or broken without being told which
                # mechanism owns it. Runs every iteration (not budget/task-gated) so it
                # fires regardless of which other tasks happen to be due this tick. The
                # ownership argument is the gate's own membership test, not a constant, so
                # if `yielded` ever gains a second reason the helper's contract still holds.
                _maybe_log_version_update_floor_statement(
                    server_owns_chore="version-update" in yielded
                )
            # Universal per-plugin update (TRDD-YMTUPQER): consume USER-scope update requests
            # the plugin-updates detector enqueued and run them as the single writer (#7).
            # UNGATED since TRDD-E39YT9G6: the `user-plugins-update` sweep Task is retired,
            # so its name can never appear in `yielded` (yielded ⊆ live task names) — the
            # old `not in yielded` gate had become a dead always-true condition. The
            # consumer itself is daemon-owned by design; the server never reads our queue.
            _consume_plugin_update_requests()
            if "oauth-rotator-tick" not in yielded:
                # Wedge-triggered immediate rotator tick (TRDD-GXXKAGY6): consume any pending
                # request from the session-liveness beat's wedge detection and run the tick
                # NOW (≤ ~60 s) instead of on its 60 s beat. Same placement rationale as the
                # version-update consume above — AFTER the stop/pause branches (reaching here
                # means the daemon is actively working) and BEFORE the due-loop. While the
                # server owns the tick the request stays QUEUED, so the moment the server
                # drops, the wedge's tick runs.
                _consume_rotator_tick_request(ticker)

            bulk_busy = _run_due_tasks(tasks, yielded)

            gs.write_heartbeat()

            # Verify the singleton actually held, every tick. Placed right after the beat
            # because the beat is what made the last two-daemon incident invisible: it kept
            # advancing while two processes ran the same chores, so "the daemon looks alive"
            # was true and useless. Cheap, fail-open, deduped per process.
            _report_foreign_era_daemon(pid, foreign_daemons_reported)

            # L0 self-heal (OS-spawned daemon ONLY): on a slow cadence, re-stage + exit for
            # respawn when a newer cache version exists, so it converges to current code with
            # no session involvement. Instant no-op for a session-spawned daemon.
            now_s = time.time()
            if _KEEPALIVE_INSTANCE and now_s - last_keepalive_check >= _INTERVAL_KEEPALIVE_SELF_HEAL:
                last_keepalive_check = now_s
                if _keepalive_self_heal():
                    exit_reason = "self-update-respawn"
                    break

            # Sleep precisely until the next task is due, but in 1-second
            # increments so signals interrupt promptly. Yield + bulk-lane deferral
            # exclusions live in _sleep_seconds (Phase B2; bulk-lane incident).
            # Thread-owned tasks keep their own cadence; they must not clamp the main sleep.
            sleep_for = _sleep_seconds([t for t in tasks if not t.own_thread], yielded, bulk_busy)
            for _ in range(sleep_for):
                if not _running or gs.kill_switch_present():
                    break
                # A wedge request raised by THIS daemon's own session-liveness beat (or a
                # future external writer) must not wait out a full sleep window: break to
                # the top, where the consume above runs the tick. Cost: one extra loop
                # pass; the check is the same one-stat class as the kill-switch probe above.
                if gs.rotator_tick_requested_present():
                    break
                time.sleep(1)
    finally:
        # _run_workload kills the tick child within ~10 s once `_running` is False.
        ticker.shutdown(15)
        alerter.shutdown(5)
        committer.shutdown(5)
        # Daemon thread: without an explicit stop, a pass mid-scan or mid-notify at exit is killed part-way.
        size_watch.shutdown(5)
        overrun_watch.shutdown(5)
        spawn_watcher.shutdown(5)
        if exit_reason == "kill-switch":
            # A DELIBERATE stop, so the OS keepalive must go — launchd `KeepAlive: true`
            # / `ThrottleInterval: 30` and systemd `Restart=always` would otherwise
            # relaunch us within 30 s, forever, fighting the user's explicit disarm.
            # R1 (ORH-30): the retired total-claim exit reason left this pair — the
            # daemon no longer exits when the server owns every chore, it stands down
            # and stays resident, so the spawn→exit thrash the teardown existed to
            # prevent cannot happen. The other exits (signal, self-update-respawn) keep
            # the keepalive: an immediate respawn is exactly what they want.
            _uninstall_os_keepalive()
        # janitor#216: record this as a GRACEFUL exit only when the try block above
        # actually completed its own shutdown path — i.e. no exception is currently
        # propagating through this `finally`. `sys.exc_info()` inside a `finally` is
        # the correct way to tell "the loop broke/returned normally" from "an
        # unhandled exception is unwinding through here": every task body already
        # swallows its own exceptions (see the `except Exception` guards throughout
        # this file), so the only way to reach this `finally` WITH a propagating
        # exception is a genuine, unanticipated crash — exactly the case the
        # crash-loop breaker must still catch. A SIGKILL/OOM kill never reaches
        # this line at all, so it too is correctly left uncounted as "graceful".
        if sys.exc_info()[0] is None:
            gs.record_graceful_exit()
        state.log_line("daemon", f"stopping ({exit_reason})")
        gs.remove_daemon_pid()
        gs.release_singleton_dual(flock_handle)
        state.rotate_log_if_big("daemon")

    return 0


def _run_task_child(name: str) -> int:
    """`daemon.py --run-task <name>` — the detached background-lane child.

    Runs ONE task's fn to completion and exits; the PARENT daemon does all the
    bookkeeping (last-run stamp, failcount) from the observed exit code, so this
    deliberately calls `task.fn()` and NOT `task.run()`. No singleton flock, no pid
    file, no signal handlers — this is a worker, not a daemon. The cross-process
    file locks inside the fns (marketplace_lock etc.) remain the collision backstop.
    `noop` (and any `noop-*`) exits 0 without touching anything — the smoke-test of
    the child-exec path (also what the background-lane tests spawn so no real
    workload ever runs; the `noop-*` prefix lets tests use DISTINCT task names,
    since cadence stamps are keyed by name)."""
    if name == "noop" or name.startswith("noop-"):
        return 0
    for task in _build_tasks():
        if task.name == name:
            try:
                task.fn()
            except Exception as exc:  # noqa: BLE001 - the rc IS the report channel
                state.log_line("daemon", f"task '{name}' (background child) raised: {exc}")
                return 1
            return 0
    state.log_line("daemon", f"--run-task: unknown task '{name}'")
    return 3


if __name__ == "__main__":
    if "--run-task" in sys.argv:
        idx = sys.argv.index("--run-task")
        sys.exit(_run_task_child(sys.argv[idx + 1] if idx + 1 < len(sys.argv) else ""))
    sys.exit(main())
