#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""Dirty-tree detector — Python port of dirty-tree.sh.

Nudges Claude Code to commit when the working tree has been dirty for
longer than the configured threshold. Frequent commits are the recovery
net: every commit is a restore point if a later change introduces a bug.
When the git safety guard blocks a destructive op, the right moves are
per-file or additive ONLY: move files to a `_dev/` folder, `git rm` to
stage a recoverable deletion, or a backup branch. Never a bare `git stash`
(#188) — on a concurrent-agent host it silently swallows every other
agent's uncommitted work; path-scoped `git stash push -u -- <paths>` is
the narrow escape hatch (`-u` because without it an untracked path ERRORS
instead of stashing).
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

# Locate scripts/lib relative to this file so the detector works regardless
# of the user's cwd. The same idiom is reused by every Python detector.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import dedupe  # noqa: E402
import state  # noqa: E402
from exe_path import exe  # noqa: E402

# `git status --porcelain` line: 2 status chars, a space, then the path (`?? design/proposals/x.md`).
# A rename prints `old -> new`; we key on the NEW path, which is the one on disk.
_PROPOSAL_PREFIX = "design/proposals/"


def _is_janitor_proposal(status_line: str) -> bool:
    """True iff this dirty line is a proposal TRDD the JANITOR itself authored.

    The janitor is a GUEST in the user's repo: on a PROJECT-domain finding it may only PROPOSE,
    which means writing a TRDD into `design/proposals/` — and it is forbidden to commit that file,
    because running the approval command IS the approval. So the janitor creates a file it cannot
    clear, and this detector then counted it as the user's uncommitted work and nagged about it
    every window, forever. Observed on a real host: the same single item nagged from 443 to 487
    minutes, unclearable, while the ticket channel reported the SAME object as "awaiting your
    approval". One item, two unrelated-looking alarms, neither actionable by the reader.

    Reported by the Claude developing AgentlensPro, who diagnosed it exactly: *"the janitor's own
    proposals cause the dirty-tree nag, and neither can clear until you approve or refuse. It's a
    self-sustaining loop, not two problems."*

    Only `TRDD-*.md` directly under `design/proposals/` is excluded — a human's own edits anywhere
    else in that tree are still real dirty work, and the proposal itself is still surfaced, by the
    channel that can actually act on it.
    """
    path = status_line[3:] if len(status_line) > 3 else ""
    path = path.split(" -> ")[-1].strip().strip('"')
    if not path.startswith(_PROPOSAL_PREFIX):
        return False
    tail = path[len(_PROPOSAL_PREFIX) :]
    return "/" not in tail and tail.startswith("TRDD-") and tail.endswith(".md")


def main() -> int:
    state.init_state()

    seen = state.state_dir() / "dirty-tree-seen.txt"
    dirty_since = state.state_dir() / "dirty-tree-since.ts"
    threshold = state.coerce_int(os.environ.get("CLAUDE_PLUGIN_OPTION_DIRTY_TREE_THRESHOLD"), 1800)

    # Read-only calls only: GIT_OPTIONAL_LOCKS=0 stops `git status` from taking
    # .git/index.lock for its optional stat-cache write-back, which otherwise
    # collides with a concurrent `publish.py` commit (janitor#245 — this is the
    # named repro site: a heartbeat `git status` killed a real publish).
    git_env = dict(os.environ)
    git_env["GIT_OPTIONAL_LOCKS"] = "0"

    proc = subprocess.run(
        [exe("git"), "rev-parse", "--git-dir"],
        cwd=str(state.project_root()),
        capture_output=True,
        text=True,
        check=False,
        env=git_env,
    )
    if proc.returncode != 0:
        # TRDD-IEBZ4JC5 (a): a non-repo root with a registered track-repo probes THAT
        # repo; nothing registered → the skip is logged, not silent.
        if state.tracked_repo(str(state.project_root())) is None:
            state.log_line(
                "dirty-tree",
                "project root is not a git repo and no .janitor/track-repo is registered — skipping",
            )
            return 0
        repo_dir = state.tracked_repo(str(state.project_root()))
        # why: explicit raise, not assert: the check must survive python -O
        if repo_dir is None:
            raise AssertionError("tracked_repo returned None after a non-None answer for the same root")
    else:
        repo_dir = state.project_root()

    status = subprocess.run(
        # `-uall` lists untracked FILES individually. Without it git collapses a wholly-untracked
        # directory to a single `?? design/` line, so the per-file proposal exclusion below never
        # sees a TRDD name — and that collapsed form is exactly the live case, because a project
        # whose first janitor proposal just landed has no tracked `design/` yet. It also makes the
        # "N uncommitted change(s)" count mean what it says. Ignored files are still skipped, so
        # this does not walk node_modules.
        [exe("git"), "status", "--porcelain", "-uall"],
        cwd=str(repo_dir),
        capture_output=True,
        text=True,
        check=False,
        env=git_env,
    )
    dirty_lines = [line for line in status.stdout.splitlines() if line and not _is_janitor_proposal(line)]

    if not dirty_lines:
        # Clean tree — clear state and rearm so the next dirty window
        # produces a fresh nudge instead of immediately re-emitting an
        # already-seen bucket key.
        try:
            dirty_since.unlink()
        except FileNotFoundError:
            pass
        if seen.exists():
            seen.write_text("")
        return 0

    now = int(time.time())
    if not dirty_since.exists():
        state.atomic_write(dirty_since, str(now))
        since = now
    else:
        since = state.read_int_state(dirty_since, now)
    age = now - since

    if age < threshold:
        return 0

    # Re-emit once per threshold-sized window so a long-ignored dirty tree
    # keeps nudging. Floor at 60s to guard against THRESHOLD=0 misconfig
    # (which would divide-by-zero on the bucket calc).
    window = max(threshold, 60)
    bucket = age // window
    age_m = age // 60

    # The nudge must NEVER recommend a bare `git stash` (#188): it fires on a dirty tree —
    # exactly when uncommitted work exists to be destroyed — and on a concurrent-agent host a
    # whole-tree stash swallows every OTHER agent's in-flight edits silently (a swallowed edit
    # does not error; it just is not there any more). Every recommended move below is per-file
    # or additive, so none can touch work the reader does not own. The near-miss that proved
    # this is recorded in the issue: an agent ran `git stash` while two others were mid-edit,
    # and only quiet-tree TIMING, not safety, made the pop clean.
    # janitor#390: untracked files may be scratch output or another agent's, so they are counted apart and, when they
    # are all there is, the nudge does not tell the reader to commit. The age is how long the tree has not been clean,
    # not how old any edit is.
    untracked = sum(1 for entry in dirty_lines if entry.startswith("??"))
    tracked = len(dirty_lines) - untracked
    if tracked:
        head = (
            f"({tracked} uncommitted change(s), {untracked} untracked file(s)). "
            f"Commit now — frequent commits are the recovery net. Stage specific files by name (never 'git add -A'). "
        )
    else:
        head = f"({untracked} untracked file(s)). Stage only your own files by name (never 'git add -A'), or gitignore them. "

    line = dedupe.emit_once(
        seen,
        f"dirty@b{bucket}",
        f"[dirty-tree] Working tree has not been clean for ~{age_m}min {head}"
        f"If git safety blocks a destructive op: move files to a _dev/ folder, use 'git rm' to stage a recoverable "
        f"deletion, or create a backup branch. Never bare 'git stash' — other agents may have uncommitted work "
        # -u is required, not decorative: without it a path-scoped stash ERRORS on an untracked
        # file ("did not match any file(s) known to git" — verified empirically), and untracked
        # files are exactly what a dirty-tree nudge is usually about (PR-206 review finding).
        f"in this tree; if you must park files, 'git stash push -u -- <paths you own>'.",
    )
    if line is not None:
        print(line)

    state.rotate_log_if_big("dirty-tree")
    return 0


if __name__ == "__main__":
    # `--one-shot` is the historical flag from the bash port. We accept it
    # as a no-op for backward compatibility — every Python detector is
    # one-shot by construction (no daemon mode).
    sys.exit(main())
