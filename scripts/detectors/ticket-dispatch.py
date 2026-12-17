#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""ticket-dispatch — no longer reminds anyone to approve anything (TRDD-CGYMUKO6, TRDD-PMCQ2765).

It no longer dispatches anything (TRDD-JM1U649N): the daemon launches due tickets as background agents
(`lib/ticket_launch.py`), so the project's main agent sees no ticket marker and no ticket line. The name stays
because the dispatcher's registry, its interval option and its state files are keyed on it.

It no longer reminds anyone about PROJECT proposals either (owner order 2026-12-17, TRDD-PMCQ2765): the janitor
daemon approves them itself and runs a bounded agent on each, so there is no human or main-agent approval to
wait for and no standing "awaiting YOUR approval" line to print. What is left is the board housekeeping that
used to ride along: withdrawing the proposals of a retired code (`issue_catalog.reconcile_retired`) and
dropping the old reminder's stamp file.

Emits nothing at all, ever (the zero-output contract).
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent / "lib"))

import issue_catalog  # noqa: E402
import state  # noqa: E402
import tickets  # noqa: E402
import trdd_common  # noqa: E402


def _proposal_reminder(now: int) -> list[str]:
    """Always [] — nobody is reminded to approve anything (owner order 2026-12-17, TRDD-PMCQ2765).

    The janitor daemon approves PROJECT proposals itself, so there is no standing "awaiting YOUR approval" line any more.
    What remains is the housekeeping the old reminder did on the way: withdrawing retired proposals and dropping its stamp.
    `now` stays in the signature because `main` passes it."""
    # Drop the proposals nobody can ever act on. A PROJECT finding is withdrawn only by the
    # detector that raises its code, so a code that stops being raised strands every proposal already
    # on the board: nothing re-raises them and nothing withdraws them. Doing it HERE — the one place
    # driven by the board rather than by any detector — keeps it independent of whichever
    # detector was retired. See issue_catalog.RETIRED_CODES.
    for code, uid in issue_catalog.reconcile_retired():
        state.log_line("ticket-dispatch", f"withdrew TRDD-{uid} — {code} is retired")
    # The stamp only ever served the removed reminder; a copy left by an older version is dead state.
    (state.state_dir() / "ticket-remind-at.ts").unlink(missing_ok=True)
    return []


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
