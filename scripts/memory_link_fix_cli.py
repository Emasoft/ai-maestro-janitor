#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Add the missing back link for every one-sided `[[wikilink]]` in one memory scope (janitor#362).

The fix follows directly from the lint finding, so a script does it and no agent pass is needed:
`memgrep lint <root> --no-fix --select link-one-sided`, then `memgrep reference-mem-topic`.

    memory_link_fix_cli.py --scope LOCAL --root <memdir>

One line per finding: `linked\\t<target>\\t<source>` or `skipped\\t<target>\\t<source>\\t<why>`.
Exit 0 = ran (or refused by a setting), 2 = could not run.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import memory_content_precheck  # noqa: E402
import memory_scopes  # noqa: E402
import memory_settings  # noqa: E402
import memory_txn  # noqa: E402
import user_mem_lib  # noqa: E402

_FINDING_RE = re.compile(r"\[link-one-sided\] .*?`(?P<src>[^`]+)` links to `(?P<dst>[^`]+)`")


def _run(argv: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, timeout=60, check=False)  # noqa: S603


def _why_not_writable(root: Path, page: Path) -> str:
    """Empty when this pass may write `page`, else the reason."""
    # A symlink, or a path resolving outside the claimed root, would write ANOTHER scope (a USER
    # page published from PROJECT) and bypass edit_project_scope.
    if page.is_symlink() or not page.resolve().is_relative_to(root.resolve()):
        return "outside the claimed scope"
    try:
        text = page.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return "unreadable"
    # A back link written onto a tombstone stops it being one.
    if memory_content_precheck.is_merge_tombstone(text):
        return "merge tombstone"
    if not memory_scopes.is_note_file(page.name) or not memory_scopes.is_curated_wiki_page(text):
        return "harness-owned note"
    return ""


def fix_one_sided_links(scope: str, root: Path) -> list[str]:
    """Wire the back link for each one-sided pair under `root`; returns the report lines.

    Raises RuntimeError when lint cannot run, so "could not check" never reads as "clean"."""
    if not memory_txn.editor_enabled():
        return ["refused\\tthe wikimem editor is switched off"]
    if scope == "PROJECT" and not memory_settings.get("edit_project_scope"):
        return ["refused\\tedit_project_scope is off"]
    binary = user_mem_lib.find_memgrep()
    if not binary:
        raise RuntimeError("memgrep not found")
    # --no-fix: a plain lint writes to pages.
    lint = _run([binary, "lint", str(root), "--no-fix", "--select", "link-one-sided"])
    if lint.returncode not in (0, 1):
        raise RuntimeError(f"memgrep lint failed: {lint.stderr.strip()}")
    report: list[str] = []
    for found in _FINDING_RE.finditer(lint.stdout):
        src, dst = Path(found["src"]), Path(found["dst"])
        pair = f"{dst}\\t{src}"
        why = _why_not_writable(root, dst)
        if not why:
            try:
                if memory_content_precheck.is_merge_tombstone(src.read_text(encoding="utf-8")):
                    why = "the source is a merge tombstone"
            except (OSError, UnicodeError):
                # Skipped, not raised: the report must still name the pages already written.
                why = "the source is unreadable"
        if not why:
            # --page is the page that gains the link, because --base-sha256 guards --page only.
            argv = [binary, "reference-mem-topic", "--page", str(dst), "--to", str(src),
                    "--base-sha256", hashlib.sha256(dst.read_bytes()).hexdigest()]
            dry = _run([*argv, "--dry-run"])
            # A refusal prints nothing on stdout and would read as "nothing to add" (janitor#362).
            # The source already links, yet memgrep may still want to write it (a `[[page#part]]`
            # link is not recognised): never let that reach a harness-owned note.
            if dry.returncode != 0:
                why = f"memgrep refused: {dry.stderr.strip()}"
            elif "page gains a link" not in dry.stdout:
                why = "memgrep would add nothing to the target"
            elif "to gains a link" in dry.stdout and (src_why := _why_not_writable(root, src)):
                why = f"it would also write the source, a {src_why}"
            else:
                done = _run(argv)
                if done.returncode != 0:
                    why = f"memgrep refused: {done.stderr.strip()}"
        report.append(f"skipped\\t{pair}\\t{why}" if why else f"linked\\t{pair}")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--scope", required=True, choices=["LOCAL", "PROJECT", "USER"])
    parser.add_argument("--root", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        lines = fix_one_sided_links(args.scope, args.root.resolve())
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print(f"memory_link_fix_cli: {exc}", file=sys.stderr)
        return 2
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
