"""Orphaned memory-maintenance pass detection (issue #238, TRDD-2112XCKO) — the PURE
decision layer.

The memory-maintenance SCHEDULER (`scripts/detectors/memory-maintenance.py`) stamps
`memory_settings.mark_ran(intervention, scope, root, now)` and, in the SAME instant,
writes `.janitor/state/memory-maint-pending.json` with that identical `now` as
`stamped_at`; the daemon launches an agent from the record (TRDD-JM1U649N; a printed
marker did that before). Nothing DELETES that file when the dispatched agent finishes — there is no
"consumed" flag the way `resume-after-compact.flag` has one. So an old pending file is
not by itself proof of anything: MOST of the time it is simply the record of the last
dispatch, quietly aging until the next one is due.

What DOES prove a drop is the combination of two facts, both readable from disk:

  1. This pending record is still the MACHINE-WIDE last word on its (intervention,
     scope, root) key — `memory_settings.read_last_run` for that key has not moved past
     `stamped_at`, i.e. nobody (this session or any other) has re-dispatched it since.
  2. Its age has exceeded several multiples of that intervention's own cadence — so
     whatever *should* have re-armed it (either the cron-turn's agent spawn completing
     and the next cadence window opening, or a healthy peer session picking up a shared
     scope) plainly has not.

Confirmed live on janitor#238 (an orchestrator peer session, four consecutive drops):
a plugin whose registry lost every `ai-maestro-janitor:*` agent (#232's partial-install
shape) still runs its heartbeat's PYTHON detectors fine — the agent-spawn step that
fails is downstream of this script — so the same broken-registry session that drops a
pass can also be the one that reports it, self-contained, no fleet scan required.

LOCAL vs USER/PROJECT (the load-bearing distinction from #238): a LOCAL scope's root
belongs to exactly one project, so ONLY that project's own sessions can ever re-dispatch
it — a drop there is not deferred, it is STRANDED until a healthy session returns. A
USER (or PROJECT) scope's root can be re-dispatched by any OTHER session sharing it, so
one missed window is not yet a pattern. `factor_for_scope` encodes that: LOCAL tolerates
one missed cadence, everything else tolerates three (mirroring
`orphaned_resume.stale_window`'s "one fire is a hiccup, three is a pattern").
"""

from __future__ import annotations

import json
import math
from pathlib import Path

PENDING_NAME = "memory-maint-pending.json"

# Staleness factors (multiples of the intervention's own cadence). LOCAL has no other
# session to recover it (#238's core finding), so it gets the tight bound; everything
# else can be legitimately re-dispatched elsewhere before it counts as a pattern.
DEFAULT_FACTOR = 3
LOCAL_FACTOR = 1

# The daemon's launches of a record (TRDD-JM1U649N). They live here, not in memory_launch.py, because the claim step
# and the orphan detector must judge a record exactly as the launcher does.
LAUNCHED_NAME = "memory-launched.json"
RELAUNCH_AFTER_S = 3600
MAX_LAUNCHES = 2  # per dispatch id: an agent that twice failed to claim it will not do so the third time

# Waiting for a turn is no fault (one launch at a time, a daily cap), but a week of it means the queue does not move.
WAITING_REPORT_S = 7 * 86400


def factor_for_scope(scope: str, *, default: int = DEFAULT_FACTOR, local: int = LOCAL_FACTOR) -> int:
    """The staleness factor (in cadences) for `scope`. See module docstring."""
    return local if (scope or "").strip().upper() == "LOCAL" else default


def _validate_record(data: object) -> dict | None:
    """`data` if it carries every field `is_orphaned`/`pending_is_current` needs, else
    None. Shared by `read_pending` (the legacy fixed slot) and `read_record` (any
    per-dispatch pool file) so the two can never disagree about what "well-formed"
    means."""
    if not isinstance(data, dict):
        return None
    try:
        # Fail loud rather than silently treating a partial record as complete.
        int(data["stamped_at"])
        str(data["intervention"])
        str(data["scope"])
        str(data["root"])
    except (ValueError, KeyError, TypeError):
        return None
    return data


def read_record(path: Path) -> tuple[dict | None, bool]:
    """The pending payload at `path` (legacy slot or one per-dispatch pool file).

    Returns `(payload, malformed)`:
      * `(dict, False)` — a well-formed payload with every field this module needs.
      * `(None, False)` — no file at `path` at all (nothing was ever dispatched, or —
        for a pool file — it was claimed/superseded/pruned between the glob and this
        read; either way, healthy, not a finding).
      * `(None, True)`  — the file EXISTS but cannot be parsed into the expected shape.
        That is itself a finding (absence-of-signal-is-not-health): a scheduler that
        writes garbage is at least as broken as one that writes nothing.
    """
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return None, False
    try:
        data = json.loads(raw)
    except ValueError:
        return None, True
    payload = _validate_record(data)
    if payload is None:
        return None, True
    return payload, False


def read_pending(state_dir: Path) -> tuple[dict | None, bool]:
    """The legacy pending payload for `state_dir`. See `read_record`."""
    return read_record(Path(state_dir) / PENDING_NAME)

def read_launched(state_dir: Path) -> dict[str, tuple[int, int]]:
    """dispatch id -> (launches, time of the last one), as the daemon's launcher marked them (memory_launch.py).

    Raises on a corrupt file: read as empty, it would make the launcher launch every record again."""
    path = Path(state_dir) / LAUNCHED_NAME
    if not path.exists():
        return {}
    return {str(k): (int(count), int(last)) for k, (count, last) in json.loads(path.read_text(encoding="utf-8")).items()}

def is_exhausted(mark: tuple[int, int], *, now: int) -> bool:
    """True iff the last launch allowed for this record was made, and its agent had RELAUNCH_AFTER_S to claim it."""
    count, last = mark
    return count >= MAX_LAUNCHES and now - last >= RELAUNCH_AFTER_S


def pending_age_s(payload: dict, *, now: int) -> int:
    """Seconds since this pending record was stamped. Never negative — a clock skew (or
    a fixture built against a frozen test clock) must not manufacture a negative age."""
    return max(0, now - int(payload["stamped_at"]))

def waiting_age_s(payload: dict, *, now: int) -> int:
    """Seconds this work has waited for an agent: `pending_age_s`, plus the age of the unclaimed records this one
    replaced. The scheduler replaces an unclaimed record at each cadence, so a record alone never gets old."""
    since = payload.get("waiting_since")
    return max(pending_age_s(payload, now=now), now - since if isinstance(since, int) else 0)


def pending_is_current(payload: dict, *, last_run: int) -> bool:
    """True iff no NEWER dispatch of the same (intervention, scope, root) has landed
    since this record was stamped — i.e. this record is still the authoritative last
    word on that key.

    `last_run` is `memory_settings.read_last_run(intervention, scope, root)` — a
    MACHINE-WIDE stamp (TRDD-c1397102): the scheduler calls `mark_ran` with the exact
    same `now` used for `stamped_at`, right before writing the pending file. A USER (or
    PROJECT) scope root can be re-dispatched by a DIFFERENT, healthy session on a
    different project; that healing shows up here as `last_run > stamped_at`, and this
    record must NOT be reported as orphaned even though it is, personally, old — the
    corpus WAS attended to, just not by the session that stamped this exact file.
    """
    try:
        return int(payload["stamped_at"]) >= last_run
    except (KeyError, TypeError, ValueError):
        return False


def is_orphaned(age_s: int, cadence_s: float, *, factor: int = DEFAULT_FACTOR) -> bool:
    """PURE: is a pending dispatch of this age, for an intervention with this cadence,
    orphaned? A disabled intervention (cadence == inf, 0/day) never orphans — nothing
    was ever expected to happen again, so an old record is simply history."""
    if not math.isfinite(cadence_s) or cadence_s <= 0:
        return False
    return age_s >= cadence_s * factor


def format_stale_claim(intervention: str, scope: str, age_s: int, cadence_s: float) -> str:
    """One ledger-ready line for a CLAIMED (not merely pending) dispatch that has
    outlived several cadences of its own chore — the agent that claimed it is presumed
    dead (janitor#242, 2026-09-15 fleet audit: 11 such records aged 16h-5d, permanently
    un-reclaimable). Distinct wording from `format_finding` because the remedy differs:
    a claim expires via `memory_dispatch_claim.expire_stale_claims`, it is not something
    a human restarts a session to re-dispatch."""
    hours = age_s / 3600.0
    age = f"{hours:.1f}h" if hours < 48 else f"{hours / 24:.1f}d"
    cadence_h = "disabled" if not math.isfinite(cadence_s) else f"{cadence_s / 3600:.1f}h"
    return (
        f"memory-maintenance pass '{intervention}' ({scope}) has been CLAIMED for {age} "
        f"(cadence {cadence_h}) with no completion recorded — its agent is presumed dead; "
        "expiring the claim so the next scheduler pass can re-dispatch it."
    )


def format_finding(intervention: str, scope: str, age_s: int, cadence_s: float) -> str:
    """One ledger-ready line for a record the daemon launched an agent for as often as it may."""
    hours = age_s / 3600.0
    age = f"{hours:.1f}h" if hours < 48 else f"{hours / 24:.1f}d"
    cadence_h = "disabled" if not math.isfinite(cadence_s) else f"{cadence_s / 3600:.1f}h"
    return (
        f"memory-maintenance pass '{intervention}' ({scope}) was scheduled {age} ago (cadence {cadence_h}): "
        f"the daemon launched an agent for it {MAX_LAUNCHES} times and none claimed it."
    )
