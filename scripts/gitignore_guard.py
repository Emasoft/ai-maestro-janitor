#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""gitignore-guard — keep the credential classes covered by the repo's .gitignore (TRDD-V4DQJ1NV).

OWNER, 2026-11-29: the janitor owns the `.gitignore`, yet a public repo went 76 days with no
`.env` rule because the janitor only filed a quiet LOW advisory that waited for approval. A
missing credential rule is now fixed by the janitor itself, through this script, which the
background repair agent of the prompt hook runs and which a person can run too:

    gitignore_guard.py ensure --repo DIR

`ensure` appends ONE marked block with the missing credential patterns to the repo's top
`.gitignore` (creating the file when absent) and writes nothing else. It is idempotent, never
removes or reorders an existing line, and never untracks or deletes anything: a credential file
that is already tracked is only NAMED (`tracked-credential-file: <path>`) for a human decision,
because a rule does not untrack and `git rm --cached` plus a rotation is the owner's call.

Which classes are credential classes, and what "covered" means (`git check-ignore`, never a
hand-rolled parser), is owned by `scripts/lib/gitignore_coverage.py`; this script adds no list.

Exit 0 with `ok: <path>` (nothing missing) or `added: <patterns>`; exit 1 with the reason on
stderr and nothing written when git cannot answer or the rule does not take effect; exit 2 on
wrong usage. The commit of the changed `.gitignore` is the caller's job (by name, never `-A`).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import gitignore_coverage as gc  # noqa: E402
from exe_path import exe  # noqa: E402  # sibling in scripts/lib/ (bandit B607)

BLOCK_BEGIN = "# >>> ai-maestro-janitor: credential ignore rules (TRDD-V4DQJ1NV) >>>"
BLOCK_END = "# <<< ai-maestro-janitor: credential ignore rules (TRDD-V4DQJ1NV) <<<"


def _git_lines(root: Path, *args: str) -> list[str]:
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"  # read-only call: never contend for .git/index.lock (janitor#245)
    try:
        # bandit B607: start git by resolved path, not by bare name.
        done = subprocess.run(
            [exe("git", env), "-C", str(root), *args], capture_output=True, text=True, check=False, timeout=30, env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise gc.GitError(f"git {args[0]} could not run: {exc}") from exc
    if done.returncode != 0:
        raise gc.GitError(f"git {args[0]} failed (rc={done.returncode}): {done.stderr.strip()}")
    return [p for p in done.stdout.split("\0") if p] if "-z" in args else done.stdout.splitlines()


def _top(repo: Path) -> Path:
    lines = _git_lines(repo, "rev-parse", "--show-toplevel")
    if not lines:
        raise gc.GitError(f"{repo} is not inside a git work tree")
    return Path(lines[0])


def _tracked_credentials(top: Path) -> list[str]:
    tracked = _git_lines(top, "ls-files", "-z")
    verdicts = gc.ignore_verdicts(top, tracked)
    return gc.credential_offenders(tracked, lambda p: verdicts.get(p) == "negated")


def _block(patterns: list[str], eol: str) -> str:
    return eol.join([BLOCK_BEGIN, *patterns, BLOCK_END]) + eol


def ensure(repo: Path) -> int:
    top = _top(repo)
    gitignore = top / ".gitignore"
    # newline="" on read and write: universal-newline mode would turn CRLF into LF and rewrite
    # every existing line ending, which is the "never reorders or changes existing lines" promise.
    current = ""
    if gitignore.is_file():
        with gitignore.open(encoding="utf-8", newline="") as fh:
            current = fh.read()
    uncovered = gc.uncovered_credential_classes(top)
    tracked = _tracked_credentials(top)

    if uncovered:
        # WHY refuse instead of appending a second block: the marked block is already there and the
        # class is STILL uncovered, so a later line (a negation, an override) defeats it. Appending
        # again would grow the file on every run without ever converging; a human must look.
        if BLOCK_BEGIN in current:
            names = ", ".join(c.pattern for c in uncovered)
            raise gc.GitError(f"the janitor block is present but still not effective for: {names}")
        patterns = [c.pattern for c in uncovered]
        eol = "\r\n" if "\r\n" in current else "\n"
        # APPEND, never re-join: the existing bytes stay as found; only a missing final newline is completed.
        separator = "" if not current or current.endswith(("\n", "\r")) else eol
        text = current + separator + _block(patterns, eol)
        tmp = gitignore.with_name(f"{gitignore.name}.tmp.{os.getpid()}")
        tmp.write_text(text, encoding="utf-8", newline="")
        os.replace(tmp, gitignore)
        # The rule must now actually cover every probe; if not, say so loudly instead of reporting success.
        still = gc.uncovered_credential_classes(top)
        if still:
            raise gc.GitError(f"appended {BLOCK_BEGIN!r} but still not effective for: " + ", ".join(c.pattern for c in still))
        print("added: " + ", ".join(patterns))
    else:
        print(f"ok: {gitignore}")
    for path in tracked:
        print(f"tracked-credential-file: {path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    sub = parser.add_subparsers(dest="command", required=True)
    ens = sub.add_parser("ensure", help="append the missing credential ignore rules")
    ens.add_argument("--repo", required=True, help="a path inside the git repository")
    args = parser.parse_args()
    try:
        return ensure(Path(args.repo).resolve())
    except (gc.GitError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
