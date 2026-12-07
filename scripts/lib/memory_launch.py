"""Launch the janitor's due memory chores as `claude --bg` agents (TRDD-JM1U649N).

Called by the beat in ticket_launch.py. The `memory-maintenance` detector decides what is due and writes a pending
record in its project's state dir; this module starts an agent for the oldest one. It never claims a record: the
agent does, with memory_dispatch_claim.py, so a record still goes to exactly one agent.

Like ticket_launch.py it works on OTHER projects, so it must never use the cached `state.state_dir()`. The two
settings it reads are machine-wide: `memory_txn.editor_enabled()` (the kill switch and an environment option) and
`memory_settings` (one file in the plugin data dir).
"""

from __future__ import annotations

import json
import re
import shlex
import sys
from collections.abc import Iterable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # scripts/, where memory_dispatch_claim.py lives

import bg_launch  # noqa: E402
import dedupe  # noqa: E402
import memory_dispatch_claim as claim  # noqa: E402
import memory_settings  # noqa: E402
import memory_txn  # noqa: E402
import orphaned_memory_maint as omm  # noqa: E402
import state  # noqa: E402

AGENT = "janitor-memory-subconscious-agent"
LAUNCHED_NAME = "memory-launched.json"
RELAUNCH_AFTER_S = 3600
MAX_LAUNCHES = 2  # per dispatch id: an agent that twice failed to claim it will not do so the third time
_LAUNCHED_KEEP = 40

_DISPATCH_ID_RE = re.compile(r"(\d{10})-[0-9a-f]{8}")


def _log(msg: str) -> None:
    state.log_line("daemon", f"memory-launch: {msg}")


def enabled() -> bool:
    return memory_txn.editor_enabled()


def launch_next(roots: Iterable[Path], *, now: int, errors: list[Exception]) -> bool:
    """Launch an agent for the oldest due record among the projects at `roots`; True if a session may have started.

    One project's broken state is added to `errors` and does not stop the others. A failed launch raises."""
    due: list[tuple[str, str, Path]] = []
    for root in roots:
        try:
            due += [(dispatch_id, chore, root) for dispatch_id, chore in due_records(root / ".janitor" / "state", now)]
        except Exception as exc:  # noqa: BLE001 - reported by the caller at the end of the beat
            _log(f"{root}: {exc}")
            errors.append(exc)
    if not due:
        return False
    dispatch_id, chore, root = min(due, key=lambda row: row[0])  # an id starts with its epoch
    return _launch(dispatch_id, chore, root, now)


def due_records(state_dir: Path, now: int) -> list[tuple[str, str]]:
    """(dispatch id, chore) of each record an agent launched now would claim: at most one per chore."""
    launched = _read_launched(state_dir)
    out: list[tuple[str, str]] = []
    # Only these names: the chore reaches a prompt, and the record is a file in the project.
    for chore in memory_settings.INTERVENTIONS:
        path = claim.peek_one(state_dir, chore, now)
        if path is None:
            continue
        record, _malformed = omm.read_record(path)
        if record is not None and record["scope"] == "PROJECT":
            # PROJECT memory is files in the owner's checkout: not edited by a session nobody watches (the claim step
            # refuses it there too). The record stays pending.
            if dedupe.emit_once(state_dir / "memory-launch-seen.txt", "project-scope", "x"):
                _log(f"{state_dir}: PROJECT-scope records are left pending")
            path = claim.peek_one(state_dir, chore, now, exclude_scope="PROJECT")
            if path is None:
                continue
            record, _malformed = omm.read_record(path)
        dispatch_id = path.name[len(claim.PENDING_PREFIX) : -len(".json")]
        if record is None or not _DISPATCH_ID_RE.fullmatch(dispatch_id) or claim.names_other_state_dir(record, state_dir.resolve()):
            continue
        # read_record accepts any type here. An agent must not be spent on a record that names no real memory folder.
        if record["scope"] not in ("LOCAL", "USER") or not isinstance(record["root"], str) or not record["root"]:
            continue
        # The same work may be in another agent's hands already.
        if any(
            omm.pending_age_s(held, now=now) < claim.claim_threshold_s(state_dir, held_id, held, now=now)
            for held_id, held in claim.claims_blocking_marker(state_dir, chore, str(record["scope"]), str(record["root"]))
        ):
            continue
        # Launched already: its agent may not have claimed it yet.
        count, last = launched.get(dispatch_id, (0, 0))
        if count >= MAX_LAUNCHES or (count and now - last < RELAUNCH_AFTER_S):
            continue
        out.append((dispatch_id, chore))
    return out


def _read_launched(state_dir: Path) -> dict[str, tuple[int, int]]:
    """dispatch id -> (launches, time of the last one)."""
    path = state_dir / LAUNCHED_NAME
    if not path.exists():
        return {}
    # A corrupt file raises: read as empty, it would launch every record again.
    return {str(k): (int(count), int(last)) for k, (count, last) in json.loads(path.read_text(encoding="utf-8")).items()}


def _mark(state_dir: Path, dispatch_id: str, value: tuple[int, int]) -> None:
    """Record the launches of `dispatch_id`; (0, 0) forgets them."""
    marks = _read_launched(state_dir)
    marks[dispatch_id] = value
    newest = sorted(((k, v) for k, v in marks.items() if v[0]), reverse=True)[:_LAUNCHED_KEEP]
    state.atomic_write(state_dir / LAUNCHED_NAME, json.dumps(dict(newest)))


def _launch(dispatch_id: str, chore: str, root: Path, now: int) -> bool:
    state_dir = root / ".janitor" / "state"
    before = _read_launched(state_dir).get(dispatch_id, (0, 0))
    # Marked BEFORE the launch: a crash in between costs one retry hour, never a second agent on the same record.
    _mark(state_dir, dispatch_id, (before[0] + 1, now))
    try:
        bg_launch.launch(
            root,
            f"ai-maestro-janitor:{AGENT}",
            f"memory-{chore}-{dispatch_id}-{now}",
            _prompt(chore, root),
            worktree=False,
            lane="memory",
        )
    except bg_launch.LaunchUncertain as exc:
        _log(f"{chore} {dispatch_id}: {exc.reason}")
    except Exception:
        _mark(state_dir, dispatch_id, before)  # nothing started
        raise
    else:
        _log(f"launched {chore} {dispatch_id} of {root}")
    return True


def _prompt(chore: str, root: Path) -> str:
    """The launch prompt: the chore name, the project root and fixed text, NEVER a word from the record."""
    here = shlex.quote(str(root))
    return "\n".join(
        [
            f"Run the memory chore {chore} for the project at {here}.",
            f"STATE_DIR={shlex.quote(str(root / '.janitor' / 'state'))}",
            f"Load the skill ai-maestro-janitor:janitor-memory-{chore} and follow it. Where this message is stricter, it wins:",
            '- Claim first, with scripts/memory_dispatch_claim.py --state-dir "$STATE_DIR", as the skill shows. If nothing is claimable, stop.',
            "- After the claim, the skill's candidate step decides whether there is work.",
            # memgrep and the janitor's scripts find the LOCAL and PROJECT scopes from CLAUDE_PROJECT_DIR; the skills also
            # derive folders from the current one, which here is a scratch folder.
            f"- Your current folder is a scratch folder. Prefix every memgrep and script command with CLAUDE_PROJECT_DIR={here}",
            f"- Wherever a step takes a folder from the current one (pwd, git rev-parse, $MAIN_ROOT, the project slug), use {here} instead.",
            f"- Write your report under {shlex.quote(str(root / 'reports_dev' / AGENT))}/",
            "- You run unattended: never ask a question and never wait for a human.",
            "- Never commit, push, publish, post to GitHub, or kill processes by pattern.",
        ]
    )
