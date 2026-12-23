#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Repoint the harness `MEMORY.md` links of merged-away pages at the survivor (janitor#386, #182).

    memory_md_redirect_cli.py --root <memdir> --retired <slug> [--retired <slug>] --survivor <slug>

`MEMORY.md` is the harness's file, not a wikimem page: `memgrep update-mem-topic` refuses it, so
this is the one sanctioned non-verb edit of a memory pass. Only the `](<retired>.md)` TARGET
changes (`memory_edit_verify.redirect_memory_md_links`); no line is added, removed or reordered.

Exit 0: done, including nothing to redirect. Exit 2: refused, nothing written.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import memory_edit_verify  # noqa: E402


def _slug(value: str) -> str:
    return value.strip().removesuffix(".md")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="memory_md_redirect_cli.py")
    ap.add_argument("--root", required=True, help="the memory scope folder that holds MEMORY.md")
    ap.add_argument("--retired", action="append", required=True, help="slug of a merged-away page")
    ap.add_argument("--survivor", required=True, help="slug of the page that now holds the content")
    args = ap.parse_args(argv)

    root = Path(args.root).expanduser()
    survivor = _slug(args.survivor)
    retired = [_slug(s) for s in args.retired]
    # A redirect to a page that is not there would only move the dangling link.
    if not survivor or not (root / f"{survivor}.md").is_file():
        print(f"memory_md_redirect_cli: refused: no survivor page {survivor}.md in {root}", file=sys.stderr)
        return 2

    index = root / "MEMORY.md"
    if not index.is_file():
        print("redirected 0 link(s): no MEMORY.md")
        return 0
    target = index.resolve()  # a symlinked index is edited at its home, never replaced by a plain file
    old = target.read_bytes().decode("utf-8")  # bytes: line endings survive untouched
    new = memory_edit_verify.redirect_memory_md_links(old, retired, survivor)
    count = sum(1 for a, b in zip(old.splitlines(), new.splitlines()) if a != b)
    if new != old:
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_bytes(new.encode("utf-8"))
        shutil.copymode(target, tmp)
        os.replace(tmp, target)
    print(f"redirected {count} line(s) in MEMORY.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
