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
import math
import re
import shlex
import sys
from collections.abc import Iterable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # scripts/, where memory_dispatch_claim.py lives

import bg_launch  # noqa: E402
import memory_dispatch_claim as claim  # noqa: E402
import memory_settings  # noqa: E402
import memory_txn  # noqa: E402
import orphaned_memory_maint as omm  # noqa: E402
import state  # noqa: E402

AGENT = "janitor-memory-subconscious-agent"
# The effort the owner set per chore; every other chore runs at "high".
_EFFORT = {"repair": "low", "enrich": "low", "atomize": "medium", "relocate": "medium"}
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
    launched = omm.read_launched(state_dir)
    scopes = {"LOCAL", "USER"} | ({"PROJECT"} if memory_settings.get("edit_project_scope") else set())
    out: list[tuple[str, str]] = []
    # Only these names: the chore reaches a prompt, and the record is a file in the project.
    for chore in memory_settings.INTERVENTIONS:
        # A rate of 0 switches the chore off (#442). The detector then writes no new record, but one written before
        # the user switched it off stays pending and would still cost a whole background session.
        if memory_settings.interval_s_for(chore) == math.inf:
            continue
        path = claim.peek_one(state_dir, chore, now)
        if path is None:
            continue
        record, _malformed = omm.read_record(path)
        dispatch_id = path.name[len(claim.PENDING_PREFIX) : -len(".json")]
        if record is None or not _DISPATCH_ID_RE.fullmatch(dispatch_id) or claim.names_other_state_dir(record, state_dir.resolve()):
            continue
        # read_record accepts any type here. An agent must not be spent on a record that names no real memory folder.
        if str(record["scope"]) not in scopes or not isinstance(record["root"], str) or not record["root"]:
            continue
        # The same work may be in another agent's hands already.
        if any(
            claim.claim_age_s(held, now=now) < claim.claim_threshold_s(state_dir, held_id, held, now=now)
            for held_id, held in claim.claims_blocking_marker(state_dir, chore, str(record["scope"]), str(record["root"]))
        ):
            continue
        # Launched already: its agent may not have claimed it yet.
        count, last = launched.get(dispatch_id, (0, 0))
        if count >= omm.MAX_LAUNCHES or (count and now - last < omm.RELAUNCH_AFTER_S):
            continue
        out.append((dispatch_id, chore))
    return out


def set_launched(state_dir: Path, dispatch_id: str, value: tuple[int, int]) -> None:
    """Record the launches of `dispatch_id`; (0, 0) forgets them."""
    marks = omm.read_launched(state_dir)
    marks[dispatch_id] = value
    newest = sorted(((k, v) for k, v in marks.items() if v[0]), reverse=True)
    # The mark of a record still pending is never trimmed: the record would be launched again from zero.
    kept = [row for i, row in enumerate(newest) if i < _LAUNCHED_KEEP or (state_dir / f"{claim.PENDING_PREFIX}{row[0]}.json").exists()]
    state.atomic_write(state_dir / omm.LAUNCHED_NAME, json.dumps(dict(kept)))


def _launch(dispatch_id: str, chore: str, root: Path, now: int) -> bool:
    state_dir = root / ".janitor" / "state"
    before = omm.read_launched(state_dir).get(dispatch_id, (0, 0))
    # Marked BEFORE the launch: a crash in between costs one retry hour, never a second agent on the same record.
    set_launched(state_dir, dispatch_id, (before[0] + 1, now))
    try:
        bg_launch.launch(
            root,
            f"ai-maestro-janitor:{AGENT}",
            f"memory-{chore}-{dispatch_id}-{now}",
            _prompt(chore, root),
            worktree=False,
            lane="memory",
            effort=_EFFORT.get(chore, "high"),
        )
    except bg_launch.LaunchUncertain as exc:
        _log(f"{chore} {dispatch_id}: {exc.reason}")
    except Exception:
        set_launched(state_dir, dispatch_id, before)  # nothing started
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
