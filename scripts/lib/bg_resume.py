"""Continue the janitor's own background agents after a crash (TRDD-2880UP74).

Owner order 2026-12-26: an agent whose session was cut off must go on by itself, from where it was. Nothing did that:
Claude Code restarts such a session only when somebody writes to it, and the launcher waited for hours, spent an attempt
and started a new agent that knew nothing of the first. Called by ticket_launch.py at each beat, before a new launch.

What may be continued is decided here; bg_launch.resume() does it, inside the same caps as a launch.
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import bg_launch  # sibling in scripts/lib/
import jsonl_walk  # sibling in scripts/lib/
import state  # sibling in scripts/lib/
import tickets  # sibling in scripts/lib/

_TICKET_JOB = re.compile(r"(T-[0-9A-Z]{8})-(\d{10})")
_MEMORY_JOB = re.compile(r"memory-([a-z-]+)-(\d{10}-[0-9a-f]{8})-(\d{10})")
_TICKET_CLI = Path(__file__).resolve().parent.parent / "ticket_cli.py"
_TAIL_BYTES = 256 * 1024


@dataclass
class Job:
    """An unfinished job of an interrupted session. `mark` notes the resume where the job is kept and returns the undo."""

    label: str
    agent: str
    where: str
    mark: Callable[[], Callable[[], None]]


def resume_next(roots: Iterable[Path], *, now: int, with_tickets: bool, with_memory: bool) -> bool:
    """Continue the newest interrupted session whose job is unfinished; True if one may be running again."""
    for session in bg_launch.interrupted_sessions():
        if bg_launch.resume_refusal(session["name"], now):
            continue
        job = _unfinished_job(session["name"], roots, now, with_tickets=with_tickets, with_memory=with_memory)
        if job is None or _stopped_by_a_person(session["sessionId"]):
            continue
        undo = job.mark()
        try:
            bg_launch.resume(session, job.agent, _message(job))
        except bg_launch.LaunchUncertain as exc:
            _log(f"{job.label}: {exc.reason}")
        except Exception:
            undo()  # nothing runs, so the job must not look tended
            raise
        else:
            _log(f"resumed {session['name']} ({session.get('state')}) for {job.label}")
        return True
    return False


def _log(msg: str) -> None:
    state.log_line("daemon", f"bg-resume: {msg}")


def _unfinished_job(name: str, roots: Iterable[Path], now: int, *, with_tickets: bool, with_memory: bool) -> Job | None:
    """The job of the session `name` while it still belongs to that very launch, else None: closed, or given to another."""
    job_id = name.removeprefix(bg_launch.SESSION_PREFIX)
    if with_tickets and (m := _TICKET_JOB.fullmatch(job_id)):
        return _ticket_job(m[1], int(m[2]), roots, now)
    if with_memory and (m := _MEMORY_JOB.fullmatch(job_id)):
        return _memory_job(m[1], m[2], int(m[3]), roots, now)
    return None


def _ticket_job(ticket_id: str, launched_at: int, roots: Iterable[Path], now: int) -> Job | None:
    for root in roots:
        state_dir = root / ".janitor" / "state"
        t = tickets.load(ticket_id, state_dir)
        if t is None or t.status not in tickets.IN_FLIGHT or t.dispatched_at != launched_at:
            continue

        def mark(state_dir: Path = state_dir, before: int = t.resumed_at) -> Callable[[], None]:
            _set_resumed_at(ticket_id, state_dir, now)
            return lambda: _set_resumed_at(ticket_id, state_dir, before)

        show = f"CLAUDE_PROJECT_DIR={shlex.quote(str(root))} uv run --script --quiet {shlex.quote(str(_TICKET_CLI))} show {ticket_id}"
        return Job(f"{ticket_id} of {root}", f"ai-maestro-janitor:{t.agent}", f"`{show}` prints the ticket with your progress notes.", mark)
    return None


def _set_resumed_at(ticket_id: str, state_dir: Path, value: int) -> None:
    t = tickets.load(ticket_id, state_dir)  # read again: the agent may have changed it meanwhile
    if t is not None and t.status in tickets.IN_FLIGHT:
        t.resumed_at = value
        tickets.save(t, state_dir)


def _memory_job(chore: str, dispatch_id: str, launched_at: int, roots: Iterable[Path], now: int) -> Job | None:
    # Imported only here, as in ticket_launch._launch_memory: a fault in a memory module must not stop the tickets.
    import memory_launch  # noqa: PLC0415

    for root in roots:
        state_dir = root / ".janitor" / "state"
        launches, last = memory_launch.omm.read_launched(state_dir).get(dispatch_id, (0, 0))
        held = (state_dir / f"{memory_launch.claim.CLAIMED_PREFIX}{dispatch_id}.json").is_file()
        waiting = (state_dir / f"{memory_launch.claim.PENDING_PREFIX}{dispatch_id}.json").is_file()
        # `last` is the time of the newest launch or resume, so an older session of the same record is passed over.
        if not launches or last < launched_at or not (held or waiting):
            continue

        def mark(state_dir: Path = state_dir, before: tuple[int, int] = (launches, last)) -> Callable[[], None]:
            # A record still pending would otherwise get a second agent beside the resumed one.
            memory_launch.set_launched(state_dir, dispatch_id, (before[0], now))
            return lambda: memory_launch.set_launched(state_dir, dispatch_id, before)

        claimed = "You had claimed its record." if held else "Its record is not claimed yet, so claim it first."
        return Job(f"{chore} {dispatch_id} of {root}", f"ai-maestro-janitor:{memory_launch.AGENT}", claimed, mark)
    return None


def _message(job: Job) -> str:
    """Fixed text plus validated ids and paths, NEVER a word of the ticket (tickets.py, THE INJECTION BOUNDARY)."""
    return "\n".join(
        [
            "Your session was cut off before this job was finished, by a crash, a restart or a call that did not complete. Continue it now.",
            f"- Find out where you were. {job.where} `git status` and `git log -3` in your current folder show your edits, if it is a worktree.",
            "- Do not repeat a step that is done. A command that was cut off may have run: check its effect before you run it again.",
            "- Go on with the first step that is not done, up to the verdict, the report and the closing step of your skill.",
            "- If the claim is refused, stop: the job is no longer yours. If a guard refused another command, do not work around "
            "it: leave that step out, say so in the report, and finish the rest.",
            "- The limits of your first message still hold. You run unattended: never ask a question and never wait for a human.",
        ]
    )


def _stopped_by_a_person(session_id: str) -> bool:
    """True when a person interrupted the last turn or refused a call in it: what a person stopped stays stopped.

    A refusal may come from a guard that words it the same way, and the text does not tell. Then the session is left
    alone too: going on, with no permission prompts, against a refusal that was meant is the worse mistake.

    True as well when the conversation cannot be read: without it there is nothing to continue."""
    found = list(Path.home().glob(f".claude/projects/*/{session_id}.jsonl"))
    if not found:
        return True
    try:
        records = jsonl_walk.read_jsonl_tail(found[0], _TAIL_BYTES, malformed_lines=[])
    except OSError:
        return True
    for rec in reversed(records):
        message = rec.get("message")
        if rec.get("type") not in ("user", "assistant") or not isinstance(message, dict):
            continue
        content = message.get("content")
        blocks = [b for b in (content if isinstance(content, list) else [{"type": "text", "text": content}]) if isinstance(b, dict)]
        if any(str(b.get("text")).startswith("[Request interrupted by user") for b in blocks):
            return True
        if any(b.get("type") == "tool_result" and "The user doesn't want to" in json.dumps(b.get("content"), ensure_ascii=False) for b in blocks):
            return True
        if rec["type"] == "user" and any(b.get("type") == "text" for b in blocks):
            return False  # the prompt that began the last turn
    return not records


if __name__ == "__main__":  # pragma: no cover - by hand: what would be continued, without doing it
    for one in bg_launch.interrupted_sessions():
        print(one["name"], one.get("state"), bool(_unfinished_job(one["name"], [Path(p) for p in sys.argv[1:]], 0, with_tickets=True, with_memory=True)))
