"""Default-branch fast-forward for a release pushed from a side branch (used by scripts/publish.py).

WHY: the release push is `git push --atomic origin HEAD <tags>`, and `HEAD`
updates only the same-named branch. Published from a non-default branch
(release/janitor-next), origin main never moved, and the marketplace resolves
the plugin from the default branch: installs kept seeing plugin.json 3.11.1
while 3.12.0 and 3.13.0 existed only as tags.

WHY a separate module: scripts/publish.py is so large that the pre-commit
`ubs` header_injection detector exceeds its 250000-step limit ("header flow
exceeded 250000 evaluation steps") and blocks the commit. This feature lives
here so publish.py grows only by its few wiring lines.

Every git call here is READ-ONLY except the explicit tracking-ref fetch, and
runs with GIT_OPTIONAL_LOCKS=0 (the same env as publish.py `_readonly_git_env`,
janitor#245) so it never steals `.git/index.lock` from the release commit.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

try:
    from lib.exe_path import exe  # publish context: scripts/ on sys.path
except ImportError:
    from exe_path import exe  # type: ignore[no-redef]  # test context: scripts/lib on sys.path


def _env() -> dict[str, str]:
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    return env


def _git(root: Path, *args: str, timeout: int = 15) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [exe("git"), *args], capture_output=True, text=True, cwd=str(root),
        check=False, timeout=timeout, env=_env(),
    )


def _note(why: str) -> None:
    color = not os.environ.get("NO_COLOR") and hasattr(sys.stdout, "isatty") and sys.stdout.isatty()
    yellow, nc = ("\033[1;33m", "\033[0m") if color else ("", "")
    print(f"  {yellow}Not fast-forwarding the default branch: {why}{nc}", flush=True)


def fast_forward_ref(root: Path, *, fetch: bool = True) -> str | None:
    """The refspec that also fast-forwards origin's DEFAULT branch, or None.

    Returned only for a PURE fast-forward (origin/<default> is an ancestor of
    HEAD), so the same atomic push advances the default branch or nothing
    lands. Never a force, never a merge. Every doubt (detached HEAD, already
    on the default branch, unresolvable default, failed fetch, diverged
    history, any exception) returns None with a printed reason: the publish
    then proceeds exactly as before, it never fails toward an unexpected push.
    """
    try:
        head = _git(root, "symbolic-ref", "--short", "-q", "HEAD")
        current = head.stdout.strip()
        if head.returncode != 0 or not current:
            _note("HEAD is detached.")
            return None
        default = ""
        sym = _git(root, "symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD")
        sym_out = sym.stdout.strip()
        if sym.returncode == 0 and sym_out.startswith("origin/"):
            default = sym_out[len("origin/"):]
        if not default:
            # Fallback to `main` ONLY when origin really has it: a guessed name
            # would push a brand-new branch instead of advancing the default.
            probe = _git(root, "ls-remote", "--exit-code", "origin", "refs/heads/main", timeout=60)
            if probe.returncode == 0:
                default = "main"
        if not default:
            _note("origin's default branch cannot be resolved (no origin/HEAD, no main on origin).")
            return None
        if current == default:
            _note(f"the current branch is the default branch '{default}'; pushing HEAD already updates it.")
            return None
        # Explicit refspec so the tracking ref is refreshed even without a
        # configured remote.origin.fetch; the ancestry check below must see
        # the CURRENT tip on origin, not a stale local copy. A dry run
        # (fetch=False) changes nothing locally and reads the tracking ref as is.
        if fetch:
            fetched = _git(root, "fetch", "--quiet", "origin",
                           f"+refs/heads/{default}:refs/remotes/origin/{default}", timeout=120)
            if fetched.returncode != 0:
                _note(f"`git fetch origin {default}` failed (exit {fetched.returncode}).")
                return None
        anc = _git(root, "merge-base", "--is-ancestor", f"refs/remotes/origin/{default}", "HEAD")
        if anc.returncode != 0:
            _note(f"origin/{default} is not an ancestor of HEAD (diverged, or the check "
                  f"failed: exit {anc.returncode}); it is never forced and never merged.")
            return None
    except Exception as exc:  # any surprise falls back to the old push, never a new one
        _note(f"the check raised {type(exc).__name__}: {exc}.")
        return None
    return f"HEAD:refs/heads/{default}"


def _commit(root: Path, rev: str) -> str:
    # `^{commit}` peels an annotated tag to its commit (same as publish._rev_parse_commit).
    try:
        r = _git(root, "rev-parse", "--verify", f"{rev}^{{commit}}", timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "?"
    out = r.stdout.strip()
    return out if r.returncode == 0 and out else "?"


def ff_summary(root: Path, ff_ref: str) -> str:
    """`'main' <old sha> -> <new sha>` for the fast-forward line printed before the push."""
    default = ff_ref.split("refs/heads/", 1)[1]
    old = _commit(root, f"refs/remotes/origin/{default}")
    new = _commit(root, "HEAD")
    return f"'{default}' {old[:12]} -> {new[:12]}"
