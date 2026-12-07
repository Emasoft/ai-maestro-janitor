#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""ticket-dispatch — the reminder for PROJECT findings awaiting approval (TRDD-CGYMUKO6).

It no longer dispatches anything (TRDD-JM1U649N): the daemon launches due tickets as background agents
(`lib/ticket_launch.py`), so the project's main agent sees no ticket marker and no ticket line. The name stays
because the dispatcher's registry, its interval option and its state files are keyed on it.

What is left is the janitor's ONE reminder channel for PROJECT findings awaiting approval. Those cannot be
fixed until a human (or the main Claude) approves them, so they must not be announced once and
forgotten — the one line that WAS printed may well have landed inside a compaction. Reminding from
each producing detector would be wrong twice over: a content-hashing detector goes silent exactly when
nothing changes (the case where the standing finding matters most), and a per-fire detector would nag
288 times a day. So the reminder lives here — driven by the board, capped, and rate-limited.

Emits nothing at all when there is no work, which is the common case (the zero-output contract).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent / "lib"))

import issue_catalog  # noqa: E402
import state  # noqa: E402
import ticket_proposal  # noqa: E402
import tickets  # noqa: E402
import trdd_common  # noqa: E402

_REMIND_EVERY_S = 3600  # a standing finding is re-surfaced hourly, not every fire
_REMIND_CAP = 3  # …and never more than a handful of lines; the rest are counted, not listed


def _proposal_reminder(now: int) -> list[str]:
    """The standing "these are waiting on YOU" lines, or [] when it is not time (or nothing waits)."""
    # First, drop the proposals nobody can ever act on. A PROJECT finding is withdrawn only by the
    # detector that raises its code, so a code that stops being raised strands every proposal already
    # on the board: nothing re-raises them, nothing withdraws them, and this reminder nags about work
    # that has no producer left. Doing it HERE — the one channel that surfaces standing proposals,
    # driven by the board rather than by any detector — is what makes it independent of whichever
    # detector was retired. See issue_catalog.RETIRED_CODES.
    for code, uid in issue_catalog.reconcile_retired():
        state.log_line("ticket-dispatch", f"withdrew TRDD-{uid} — {code} is retired")

    waiting = ticket_proposal.pending()
    stamp = state.state_dir() / "ticket-remind-at.ts"
    if not waiting:
        # Nothing pending → drop the stamp, so the NEXT finding is announced immediately rather than
        # being swallowed by a cooldown left over from a batch that has since been approved.
        stamp.unlink(missing_ok=True)
        return []
    if now - state.read_int_state(stamp, 0) < _REMIND_EVERY_S:
        return []
    state.atomic_write(stamp, str(now))

    out = [
        f"[ticket] {len(waiting)} janitor proposal(s) await YOUR approval — nothing is fixed until one is approved:"
    ]
    for p in waiting[:_REMIND_CAP]:
        out.append(f"  ({p.severity}) {p.title[:100]} → {p.command}")
    if len(waiting) > _REMIND_CAP:
        out.append(f"  …and {len(waiting) - _REMIND_CAP} more → /janitor-support-tickets proposals")
    return out


def main() -> int:
    if not tickets.config("TICKETS_ENABLED"):
        return 0
    state.init_state()
    now = int(time.time())
    # janitor#342 item 2: `_proposal_reminder` reaches `trdd_common._main_checkout_root`, which raises
    # GitRootError when `git worktree list` hangs or exits non-zero inside a known repo. Fail fast and
    # loud, but compactly: NO fallback root (a guess could be memoised and point a linked worktree at the
    # wrong LOCAL design root), and NO traceback (the inherited stderr lands in the agent context). Exit 1
    # so the dispatcher records error:rc=1 and the 3-strike DETECTOR-FAIL streak still counts.
    # TRDD-A8I95PPV: the stderr reason comes from trdd_common.git_root_error_reason, the one shared scrubber
    # (machine paths to <path>, 200-character cap). Do not copy its regex here: a second copy drifts.
    try:
        lines = _proposal_reminder(now)
    except trdd_common.GitRootError as exc:
        print(
            f"ticket-dispatch: git failed resolving the design root ({trdd_common.git_root_error_reason(exc)}); proposal reminder skipped this pass",
            file=sys.stderr,
        )
        state.log_line("ticket-dispatch", f"git failed resolving the design root: {exc}")
        return 1

    if lines:
        print("\n".join(lines), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
