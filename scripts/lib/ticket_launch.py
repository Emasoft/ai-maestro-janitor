"""Launch the janitor's due support tickets as `claude --bg` agents (TRDD-JM1U649N).

Called by the daemon chore `ticket-launch` (daemon.py). The project's main agent takes no part: no heartbeat
token, no printed line. Each beat visits every project that has a live Claude session, brings its ticket store
up to date, and launches at most ONE agent machine-wide, for the worst ticket found.

Every ticket function is called with the OTHER project's own state dir. The cached `state.state_dir()` names
the daemon's project, so it must never be used here.
"""

from __future__ import annotations

import re
import shlex
import shutil
import sys
import time
from collections.abc import Callable, Iterable
from pathlib import Path

import bg_launch  # sibling in scripts/lib/
import fleet_scan  # sibling in scripts/lib/
import global_state  # sibling in scripts/lib/
import state  # sibling in scripts/lib/
import tickets  # sibling in scripts/lib/

# The job id this module gives a launch: the ticket id plus the launch epoch. Unique per launch, so a leftover
# path or branch never blocks a retry; and it is what proves a scratch folder was created here.
_JOB_RE = re.compile(r"T-[0-9A-Z]{8}-(\d{10})")
_SCRATCH_MAX_AGE_S = 86400


def _log(msg: str) -> None:
    state.log_line("daemon", f"ticket-launch: {msg}")


def run() -> None:
    """One beat of the daemon chore. Raises when something failed, so the daemon counts a failed run."""
    if not tickets.config("TICKETS_ENABLED"):
        return
    now = int(time.time())
    launch_due({inst.project_root for inst in fleet_scan.gather_fleet(now=now) if inst.project_root}, now=now)


def launch_due(roots: Iterable[str], *, now: int) -> None:
    """Launch at most one due ticket among the projects at `roots`, then sweep old scratch folders.

    Skip-if-held: the lock also serializes the store updates below against any other launcher. One project's
    broken store, or one failed step, must not stop the others, so errors are collected and raised at the end."""
    errors: list[Exception] = []
    with global_state.ticket_dispatch_lock() as held:
        if not held:
            return
        due: list[tuple[tickets.Ticket, Path]] = []
        for root in sorted({Path(r) for r in roots}):
            state_dir = root / ".janitor" / "state"
            # A project its user disarmed is left alone entirely: no launch, no store update.
            if (state_dir / state.DISARMED_FLAG).is_file() or not tickets.tickets_dir(state_dir).is_dir():
                continue
            try:
                due += [(t, root) for t in _due(state_dir, now)]
            except Exception as exc:  # noqa: BLE001 - collected, re-raised below
                _log(f"{root}: {exc}")
                errors.append(exc)
        due.sort(key=lambda row: (-tickets.SEVERITY_RANK.get(row[0].severity, 0), row[0].opened_at))
        steps: list[Callable[[], None]] = [lambda: _sweep_scratch(now)]
        if due:
            # One launch per beat: each one can cost about 150k tokens.
            steps.insert(0, lambda: _launch(*due[0], now))
        for step in steps:
            try:
                step()
            except Exception as exc:  # noqa: BLE001 - collected, re-raised below
                errors.append(exc)
    if errors:
        raise RuntimeError("; ".join(f"{type(e).__name__}: {e}" for e in errors)) from errors[0]


def _save(t: tickets.Ticket, state_dir: Path, now: int) -> None:
    tickets.save(t, state_dir)
    if t.status == tickets.PARKED:
        # Parked here means no agent gave a verdict, so the refusal that stops its detector from re-opening it expires.
        tickets.record_refusal(t, now=now, state_dir=state_dir, exhausted=True)


def _due(state_dir: Path, now: int) -> list[tickets.Ticket]:
    """Update one project's store, then return its launchable tickets."""
    # Old needs_human tickets leave that retired state: rescue the archived ones (TRDD-1AD5FF36), close the ones
    # whose finding a later ticket already fixed (TRDD-YRK51PGW), and give each of the rest one evaluation or park it.
    tickets.migrate_needs_human(state_dir)
    for t in tickets.supersede_needs_human(tickets.load_all(state_dir), tickets.load_archived(state_dir), now=now):
        _save(t, state_dir, now)
        _log(f"closed {t.id} as {t.status}: {t.resolution}")
    for t in tickets.load_all(state_dir):
        if t.status == tickets.NEEDS_HUMAN:
            _save(tickets.triage_needs_human(t, now=now), state_dir, now)
            _log(f"old needs_human {t.id} is now {t.status}")
    # Without this a ticket whose agent died stays in flight forever and the queue quietly stops working.
    for t in tickets.reclaim_stale(tickets.load_all(state_dir), now=now, stale_s=int(tickets.config("TICKET_STALE_S"))):
        _save(t, state_dir, now)
        _log(f"reclaimed {t.id} ({t.resolution}); attempt {t.attempts}")
    live = tickets.load_all(state_dir)
    due = tickets.select_due(
        live,
        now=now,
        per_fire=int(tickets.config("TICKETS_PER_HEARTBEAT")),
        budget_left=tickets.budget_left(tickets.read_ledger(state_dir), now=now, per_day=int(tickets.config("TICKETS_PER_DAY"))),
        inflight=sum(1 for t in live if t.status in tickets.IN_FLIGHT),
    )
    # The id reaches an agent prompt and a path, and it comes from a file in the project: only a valid one may.
    return [t for t in due if tickets.is_ticket_id(t.id)]


def _prompt(t: tickets.Ticket, root: Path) -> str:
    """The launch prompt: the validated ticket id, the project root and fixed text, NEVER the ticket's own words.

    Those words come from filenames, dependency names and issue titles, and this agent runs with no permission
    prompts: they must reach it only as data it reads itself (tickets.py, THE INJECTION BOUNDARY)."""
    here = shlex.quote(str(root))
    if t.domain == tickets.PROJECT:
        scope = (
            "Your current folder is a git worktree made for this ticket. Work only in it and commit on its branch. Do not merge."
        )
    else:
        scope = (
            "Your current folder is a scratch folder. Do not edit any file in that project's checkout other than your "
            "report and the ticket store. If the fix needs a source change, write a line starting with NEEDS-TRDD: in "
            "the report that says what must change, and close the ticket superseded."
        )
    return "\n".join(
        [
            f"Work janitor support ticket {t.id} of the project at {here}.",
            "Load the skill ai-maestro-janitor:janitor-support-work-ticket and follow it. Where this message is stricter, it wins:",
            f"- Prefix every ticket_cli.py command with CLAUDE_PROJECT_DIR={here}",
            f"- Write your report under {shlex.quote(str(root / 'reports_dev' / t.agent))}/",
            "- You run unattended: never ask a question and never wait for a human.",
            "- Never push, merge, publish, post to GitHub, touch credentials, or kill processes by pattern.",
            f"- {scope}",
        ]
    )


def _launch(t: tickets.Ticket, root: Path, now: int) -> None:
    state_dir = root / ".janitor" / "state"
    previous = t.dispatched_at
    # Saved BEFORE the launch: the agent's `ticket_cli start` refuses a ticket that is not dispatched. And NOT saved
    # again after a successful launch: the agent may already have changed it.
    t.status = tickets.DISPATCHED
    t.dispatched_at = t.updated_at = now
    tickets.save(t, state_dir)
    try:
        bg_launch.launch(
            root, f"ai-maestro-janitor:{t.agent}", f"{t.id}-{now}", _prompt(t, root), worktree=t.domain == tickets.PROJECT
        )
    except bg_launch.LaunchDeferred as exc:
        _reopen(t.id, state_dir, dispatched_at=previous)
        _log(f"{t.id} waits: {exc.reason}")
        return
    except bg_launch.LaunchUncertain as exc:
        # An agent may be running, so the ticket stays dispatched. If none claims it, reclaim_stale must not charge
        # an attempt for a launch that may never have happened.
        fresh = tickets.load(t.id, state_dir)
        if fresh is not None and fresh.status == tickets.DISPATCHED:
            fresh.launch_uncertain = True
            tickets.save(fresh, state_dir)
        _log(f"{t.id}: {exc.reason}")
    except Exception as exc:
        _reopen(t.id, state_dir, dispatched_at=previous, not_before=now + int(tickets.config("TICKET_BACKOFF_S")))
        _log(f"launching {t.id} failed: {exc}")
        raise
    else:
        _log(f"launched {t.agent} for {t.id} ({t.kind}) of {root}")
    tickets.record_dispatch(t.id, now=now, state_dir=state_dir)


def _reopen(ticket_id: str, state_dir: Path, *, dispatched_at: int, not_before: int | None = None) -> None:
    """Undo the dispatch of a ticket whose launch started nothing. No attempt is spent: the ticket did nothing wrong."""
    t = tickets.load(ticket_id, state_dir)
    if t is None or t.status != tickets.DISPATCHED:
        return  # someone closed it meanwhile
    t.status = tickets.OPEN
    t.dispatched_at = dispatched_at
    if not_before is not None:
        t.not_before = not_before
    tickets.save(t, state_dir)


def _sweep_scratch(now: int) -> None:
    """Remove the day-old scratch folders of finished launches made here. Never a worktree, a branch or a symlink."""
    base = bg_launch.scratch_root()
    if base.is_symlink() or not base.is_dir():
        return
    old: list[Path] = []
    for path in base.iterdir():
        m = _JOB_RE.fullmatch(path.name)
        if m is None or path.is_symlink() or not path.is_dir():
            continue
        if now - max(int(m.group(1)), int(path.stat().st_mtime)) > _SCRATCH_MAX_AGE_S:
            old.append(path)
    if not old:
        return
    try:
        live = set(bg_launch.live_sessions())
    except bg_launch.LaunchDeferred:
        return  # no listing, so no proof that a session is finished
    for path in old:
        if bg_launch.SESSION_PREFIX + path.name not in live:
            shutil.rmtree(path)


if __name__ == "__main__":
    # Run detached by dispatch.py for a project whose crash-looping daemon cannot launch its own ticket.
    launch_due(sys.argv[1:], now=int(time.time()))
