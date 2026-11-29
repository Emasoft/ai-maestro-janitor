#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""Repoint MEMORY.md links at a merged-away page: consolidate agents may edit memory only through sanctioned commands, and MEMORY.md is the harness index (janitor#182).

A pointer left at a retired page reads as MISSING instead of MERGED. This is the one sanctioned
non-verb edit of MEMORY.md: it rewrites only the link target inside the markdown link, so every
title and hook survives byte-for-byte.

Usage: uv run --script "${CLAUDE_PLUGIN_ROOT}/scripts/memory_md_redirect.py" <MEMORY.md> --retired <slug> --survivor <slug> [--dry-run]
The survivor page (<survivor>.md) must sit next to MEMORY.md, and in the same sub-folder as any sub-path link to the retired page (sub/<retired>.md is rewritten to sub/<survivor>.md). A link with a #fragment or ?query is left unchanged with a warning.
Exit 0 on success (also when there is nothing to redirect), 2 on bad arguments, a missing file, an unedited REPLACE-WITH- placeholder slug, a missing survivor page (a --dry-run only warns about it), or MEMORY.md changing during the redirect (rerun), 3 when the written file still has a dangling MEMORY.md reference (a defensive check; a correct run does not reach it).
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import memory_edit_verify as mev  # noqa: E402 - lib path is inserted above


def _slug_arg(value: str) -> str:
    slug = value.strip()
    if not slug or "/" in slug or slug.endswith(".md"):
        raise argparse.ArgumentTypeError(f"expected a bare page slug (no path, no .md), got {value!r}")
    return slug


def _reread(path: Path) -> bytes:
    return path.read_bytes()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("memory_md", type=Path, help="the MEMORY.md to repair")
    ap.add_argument("--retired", required=True, type=_slug_arg, help="slug of the merged-away page")
    ap.add_argument("--survivor", required=True, type=_slug_arg, help="slug of the page the merge keeps")
    ap.add_argument("--dry-run", action="store_true", help="report what would change; write nothing")
    args = ap.parse_args()
    if args.retired == args.survivor:
        ap.error("--retired and --survivor name the same page")
    if not args.memory_md.is_file():
        ap.error(f"no such file: {args.memory_md}")
    for slug in (args.retired, args.survivor):
        if slug.startswith("REPLACE-WITH-"):
            print(f"memory_md_redirect: unedited placeholder {slug!r}: retype it as the real page slug", file=sys.stderr)
            return 2
    # This check cannot enforce "run only after the merge commits": a survivor that exists says
    # nothing about whether the merge has committed. Enforcing that needs the structural tombstone
    # marker of TRDD-BP8DG8CZ (refuse unless <retired>.md is absent or a tombstone).
    survivor_page = args.memory_md.parent / f"{args.survivor}.md"
    if not survivor_page.is_file():
        if args.dry_run:
            print(
                f"memory_md_redirect: warning: survivor page {survivor_page.name} not present yet; "
                "a real run refuses until the merge has created it",
                file=sys.stderr,
            )
        else:
            print(
                f"memory_md_redirect: survivor page {survivor_page.name} not found in {args.memory_md.parent}: "
                "the merge must have created it first",
                file=sys.stderr,
            )
            return 2
    try:
        original = args.memory_md.read_bytes()
        text = original.decode("utf-8")
    except UnicodeDecodeError as exc:
        ap.error(f"not UTF-8: {args.memory_md} ({exc})")
    # A link with a #fragment or ?query is skipped by the redirect: say so, never skip silently.
    for _skipped in mev.skipped_memory_md_links(text, args.retired):
        print(
            f"memory_md_redirect: warning: link to {args.retired}.md with a fragment/sub-path left unchanged; fix it by hand",
            file=sys.stderr,
        )
    # Count the links the redirect will rewrite (one per matching link, not per distinct name).
    count = mev.count_memory_md_links(text, args.retired)
    # A sub-path link (sub/<retired>.md) is rewritten to sub/<survivor>.md, so that page must exist too.
    link_targets = mev.memory_md_link_targets(text, args.retired)
    for prefix in sorted({t[: len(t) - len(t.rsplit("/", 1)[-1])] for t in link_targets} - {""}):
        sub_survivor = args.memory_md.parent / prefix / f"{args.survivor}.md"
        if sub_survivor.is_file():
            continue
        if args.dry_run:
            print(
                f"memory_md_redirect: warning: survivor page {prefix}{args.survivor}.md not present yet; "
                "a real run refuses until it exists",
                file=sys.stderr,
            )
        else:
            print(
                f"memory_md_redirect: survivor page {prefix}{args.survivor}.md not found under {args.memory_md.parent}: "
                "a sub-path link would be left dangling",
                file=sys.stderr,
            )
            return 2
    if count == 0:
        print(f"memory_md_redirect: no MEMORY.md link to {args.retired}.md in {args.memory_md}; nothing written")
        return 0
    if args.dry_run:
        print(
            f"memory_md_redirect: dry-run, would redirect {count} link(s) to "
            f"{args.retired}.md -> {args.survivor}.md in {args.memory_md}; nothing written"
        )
        return 0
    new_text = mev.redirect_memory_md_links(text, [args.retired], args.survivor)
    tmp_name: str | None = None
    try:
        # Temp file in the same folder (os.replace stays atomic), with MEMORY.md's mode kept.
        with tempfile.NamedTemporaryFile(
            dir=args.memory_md.parent, prefix=".MEMORY.md.", suffix=".redirect-tmp", delete=False
        ) as fh:
            tmp_name = fh.name
            fh.write(new_text.encode("utf-8"))
        shutil.copymode(args.memory_md, tmp_name)
        # A concurrent writer must not be overwritten: re-read just before the swap.
        if _reread(args.memory_md) != original:
            os.unlink(tmp_name)
            tmp_name = None
            print("memory_md_redirect: MEMORY.md changed during the redirect; rerun", file=sys.stderr)
            return 2
        os.replace(tmp_name, args.memory_md)
        tmp_name = None
    finally:
        if tmp_name is not None and os.path.exists(tmp_name):
            os.unlink(tmp_name)
    print(
        f"memory_md_redirect: redirected {count} link(s) to {args.retired}.md -> "
        f"{args.survivor}.md in {args.memory_md}"
    )
    # Verify the file as it now stands on disk: the redirect counts as done only when nothing dangles.
    written = args.memory_md.read_bytes().decode("utf-8")
    ok, left = mev.no_dangling_memory_md_refs(written, [args.retired], args.survivor)
    if not ok:
        names = ", ".join(left)
        print(
            f"memory_md_redirect: dangling MEMORY.md references remain: {names}",
            file=sys.stderr,
        )
        return 3
    print("no dangling MEMORY.md references")
    return 0


if __name__ == "__main__":
    sys.exit(main())
