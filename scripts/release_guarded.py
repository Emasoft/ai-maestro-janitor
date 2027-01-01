#!/usr/bin/env python3
"""Guarded release wrapper: check every release precondition, then run publish.py.

Steps, in order. Each step is logged to stdout and appended to
<repo>/reports_dev/publish/<stamp>-release-guarded.log, where stamp is local time
with its UTC offset (%Y%m%d_%H%M%S%z).
  1. Parse args: exactly one of --patch, --minor, --major (required); --busy-max
     (default 70, percent of the usable cores in use); --max-wait-min (default 720);
     --poll-s (default 15); --patterns FILE (LOCAL leak patterns, one regex per line,
     # comments; default <main checkout>/.claude/local/release-leak-patterns.txt); a LOCAL
     file that is missing, whether named with --patterns or the default, is refused
     with exit 2, because a missing file would silently drop every LOCAL pattern;
     --no-local-patterns (the explicit opt-out: scan with the built-in patterns only,
     and say so; cannot be combined with --patterns); --dry-run (run every check,
     skip the wait and publish.py). The repo root is git rev-parse --show-toplevel of
     the directory that holds this script.
  2. Require a named branch that holds all of origin/main (a linked worktree is fine:
     publish.py pushes HEAD to the default branch) and an empty git status --porcelain.
     Record PIN = HEAD.
  3. uv sync --extra dev --locked in the repo (fails on a stale lock and writes
     nothing); abort on non-zero; then re-check that the tree is still clean.
  4. Board: list the cards with column: dev under design/tasks and design/proposals.
     Informational only: it never aborts.
  5. Identity: every commit in origin/main..HEAD has author and committer email equal
     to git config user.email; otherwise abort and list the short hashes.
  6. Leak scan of origin/main..HEAD: each commit message and every added diff line,
     against the built-in patterns plus the LOCAL patterns file. A hit prints as
     "<BLOCK|WARN> <short sha> <file or MSG> <BUILTIN#n|LOCAL#n>": the pattern INDEX
     (n is the 1-based order among the built-in list or among the file's pattern
     lines), never the pattern text or the matched text. Two tiers: BLOCK hits
     (home-path built-ins and every LOCAL pattern) abort with exit 8; WARN hits
     (phrase heuristics) are printed and never abort.
  7. Unless --dry-run: wait until two readings in a row say that at most --busy-max
     percent of the usable cores are in use, one every --poll-s seconds, for at most
     --max-wait-min minutes; on timeout, or when the use cannot be read, abort without
     publishing.
  8. Re-check that HEAD equals PIN, reload the patterns file from disk and re-run the
     leak scan (so an edit of the patterns file during the wait is honoured). With
     --dry-run the run ends here: it prints the exact publish command it would run
     and returns 0.
  9. Unless --dry-run: run uv run --extra dev --directory <repo> scripts/publish.py
     with --patch, --minor or --major, its output appended to the log; capture its exit
     code once. The test run gets 60% of the cores unless JANITOR_PUBLISH_PYTEST_WORKERS
     is already set. The CI preflight is step 4b of publish.py, so it is not repeated here.
  10. Print the commits that reached origin beyond PIN, then exit with publish.py exit code.

Exit codes: 0 ok, 2 usage or precondition, 7 CPU wait timeout, 8 leak hits, 9 HEAD moved,
any other code is the exit code of publish.py itself (it is printed as such).
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

EXIT_USAGE = 2
EXIT_LOAD = 7
EXIT_LEAK = 8
EXIT_MOVED = 9

# WHY (tiers): a BLOCK pattern is proof of machine data (a home path, or any LOCAL
# pattern) and counts toward exit 8. A WARN pattern is a phrase heuristic and only
# prints a WARN line. The janitor is a machine-wide tool and its own docs routinely
# carry the phrase this heuristic looks for, so a hit is a prompt for review, not proof
# of leaked machine data; letting it block made every release with such feature text
# exit 8. LOCAL patterns are literal fragments, so each of them BLOCKs.
BLOCK = "BLOCK"
WARN = "WARN"

# Built-in leak patterns, as (tier, regex). The character classes in [r] and [m] keep
# this file from matching its own patterns when a commit that carries it is scanned
# later. Per-machine strings never go here: they live only in the LOCAL patterns file,
# so this tracked script stays clean (WHY: the 2026-11-29 pre-push history scrub).
BUILTIN_PATTERNS: list[tuple[str, str]] = [
    (BLOCK, r"/Use[r]s/[^/\s]+"),
    (BLOCK, r"/ho[m]e/[^/\s]+"),
    (WARN, r"\bon this (machine|host)\b"),
]

# WHY: a plain uv run re-syncs the venv without the dev extras and removes pytest, and
# pyright then fails on every test file. Every uv call here therefore passes --extra dev.
DEV_SYNC = ["--extra", "dev"]

TRDD_NAME = re.compile(r"TRDD-\d{8}_\d{6}[+-]\d{4}-([A-Z0-9]{8})-")
DEV_COLUMN = re.compile(r"column:\s*dev\s*")

# Rule: (pattern label, tier, regex). Hit: (short sha, MSG or file, pattern label, tier,
# sha256 prefix of the matched line). A hit never carries pattern source or line text.
Rule = tuple[str, str, re.Pattern[str]]
Hit = tuple[str, str, str, str, str]

LOG_PATH: Path | None = None


class Refused(Exception):
    """A precondition, gate or publish failure: stop the run with this exit code."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def say(message: str) -> None:
    """Print one step line to stdout and append it to the run log."""
    print(message, flush=True)
    if LOG_PATH is not None:
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(message + "\n")


# WHY: resolve each executable once with shutil.which and refuse when it is absent,
# so no subprocess call relies on a bare command name looked up at call time.
@functools.cache
def tool_path(name: str) -> str:
    """Return the absolute path of an executable, or raise Refused when missing."""
    found = shutil.which(name)
    if found is None:
        raise Refused(EXIT_USAGE, f"{name} not found on PATH")
    return found


def git(repo: Path, *args: str) -> str:
    """Return the stdout of a git command, or raise Refused when it fails."""
    proc = subprocess.run(
        [tool_path("git"), "-C", str(repo), *args],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        joined = " ".join(args)
        raise Refused(EXIT_USAGE, f"git {joined} failed: {proc.stderr.strip()}")
    return proc.stdout


def run_logged(cmd: list[str], cwd: Path) -> int:
    """Run cmd with stdout and stderr appended to the run log; return its exit code."""
    if LOG_PATH is None:
        raise Refused(EXIT_USAGE, "no run log yet")
    with LOG_PATH.open("a", encoding="utf-8") as handle:
        handle.write("$ " + " ".join(cmd) + "\n")
        handle.flush()
        proc = subprocess.run(
            cmd, cwd=cwd, stdout=handle, stderr=subprocess.STDOUT, check=False
        )
    return proc.returncode


def card_id(name: str) -> str:
    """The 8-char id after the timestamp in a TRDD file name, or the whole name."""
    match = TRDD_NAME.match(name)
    return match.group(1) if match else name


def is_dev_card(card: Path) -> bool:
    """True when the frontmatter between the opening and closing --- has column: dev."""
    with card.open(encoding="utf-8", errors="replace") as handle:
        if handle.readline().rstrip("\r\n") != "---":
            return False
        for raw in handle:
            line = raw.rstrip("\r\n")
            if line == "---":
                return False
            if DEV_COLUMN.fullmatch(line):
                return True
    return False


def board_check(repo: Path) -> None:
    ids: list[str] = []
    for sub in ("design/tasks", "design/proposals"):
        folder = repo / sub
        if folder.is_dir():
            for card in sorted(folder.glob("*.md")):
                if is_dev_card(card):
                    ids.append(card_id(card.name))
    say(f"board: {len(ids)} card(s) in dev")
    for ref in ids:
        say(f"  {ref}")


def identity_check(repo: Path) -> None:
    # WHY (known limit, accepted): a cherry-picked commit keeps its original author, so it
    # is refused by design: re-author it before the release. origin/main was fetched in step 2.
    mine = git(repo, "config", "user.email").strip()
    bad: list[str] = []
    log = git(repo, "log", "--format=%h%x09%ae%x09%ce", "origin/main..HEAD")
    for line in log.splitlines():
        short, author, committer = line.split("\t")
        if author != mine or committer != mine:
            bad.append(short)
    if bad:
        raise Refused(
            EXIT_USAGE,
            "commit identity differs from git config user.email: " + " ".join(bad),
        )
    say("identity: every commit in origin/main..HEAD matches git config user.email")


def load_rules(patterns_file: Path | None) -> list[Rule]:
    """Built-in rules plus the LOCAL patterns file; None means built-ins only.

    A file that is not a regular file is refused: a missing LOCAL file must never
    silently drop every LOCAL pattern (the caller passes None for the explicit opt-out).
    """
    # WHY: a hit names its pattern by index (BUILTIN#n, LOCAL#n), never by source: the
    # LOCAL patterns are mostly literal fragments of the strings they guard, so printing
    # the source would print the leak itself into the console and the run log.
    entries: list[tuple[str, str, str]] = []
    for number, (tier, source) in enumerate(BUILTIN_PATTERNS, start=1):
        entries.append((f"BUILTIN#{number}", tier, source))
    if patterns_file is not None:
        if not patterns_file.is_file():
            raise Refused(
                EXIT_USAGE,
                f"LOCAL patterns file not found: {patterns_file} "
                "(create it, or pass --no-local-patterns for built-in patterns only)",
            )
        number = 0
        for raw in patterns_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                number += 1
                entries.append((f"LOCAL#{number}", BLOCK, line))
    rules: list[Rule] = []
    for label, tier, source in entries:
        try:
            rules.append((label, tier, re.compile(source)))
        except re.error as exc:
            raise Refused(
                EXIT_USAGE, f"invalid leak pattern {label} ({exc.msg}) in {patterns_file}"
            ) from None
    return rules


def scan_line(short: str, where: str, line: str, rules: list[Rule]) -> list[Hit]:
    """Return one Hit per matching rule and print it by tier and pattern index only."""
    hits: list[Hit] = []
    digest = hashlib.sha256(line.encode("utf-8", errors="replace")).hexdigest()[:16]
    for label, tier, rx in rules:
        if rx.search(line):
            say(f"{tier} {short} {where} {label}")
            hits.append((short, where, label, tier, digest))
    return hits


def count_tiers(hits: list[Hit]) -> tuple[int, int]:
    """Return (BLOCK count, WARN count) of the given hits."""
    blocks = sum(1 for hit in hits if hit[3] == BLOCK)
    return blocks, len(hits) - blocks


def leak_scan(repo: Path, rules: list[Rule]) -> list[Hit]:
    """Scan every commit message and every added text line of origin/main..HEAD.

    Not scanned: binary files (git shows no added lines for them), and the text that
    publish.py adds later (its version-bump commit and the CHANGELOG entry).
    """
    hits: list[Hit] = []
    for short in git(repo, "log", "--format=%h", "origin/main..HEAD").split():
        for line in git(repo, "log", "-1", "--format=%B", short).splitlines():
            hits.extend(scan_line(short, "MSG", line, rules))
        where = "?"
        # WHY: the file name comes only from the "+++ " line that directly follows a
        # "--- " line inside a diff header. Any other line that starts with "+" is
        # added content, including one whose own text starts with "++" (it shows as
        # "+++ ..."), which the old prefix test skipped and so never scanned. The state
        # resets on every "diff --git" header, and a removed line that starts with
        # "-- " can never be taken for a header because only a header-state line counts.
        state = "body"
        diff = git(repo, "show", "--format=", "--first-parent", "-m", "--unified=0", short)
        for line in diff.splitlines():
            if line.startswith("diff --git "):
                state = "header"
                where = "?"
            elif state == "header" and line.startswith("--- "):
                state = "minus"
            elif state == "minus" and line.startswith("+++ "):
                state = "body"
                name = line[4:].split("\t")[0]
                where = "?" if name == "/dev/null" else name.removeprefix("b/")
            elif line.startswith("+"):
                # WHY: drop the diff marker so a ^-anchored pattern matches the file text.
                hits.extend(scan_line(short, where, line[1:], rules))
    return hits


def busy_percent() -> int:
    """How much of the cores the system lets us use is in use now, in percent.

    WHY not the load average: it counts sleeping low-priority threads too. On 2026-12-26 it read 613 while
    most of those threads took nothing from a release (the owner limit is 70% of the CPU, TRDD-I0CU257A).
    WHY the usable cores: macOS parks cores to save power, and a parked core is not free capacity. With 6 of
    14 parked the plain reading said 50% while every usable core was full.
    """
    if sys.platform == "darwin":
        def sysctl(key: str) -> int:
            return int(subprocess.check_output([tool_path("sysctl"), "-n", key], text=True, timeout=30))

        # The second sample: the first one averages since boot.
        top = subprocess.check_output([tool_path("top"), "-l", "2", "-n", "0", "-s", "1"], text=True, timeout=60)
        idle = float(re.findall(r"([\d.]+)% idle", top)[-1])
        total = sysctl("hw.ncpu")
        usable = bin(sysctl("kern.sched_recommended_cores")).count("1") or total
        return min(100, round((100 - idle) * total / usable))

    def sample() -> tuple[int, int]:
        fields = [int(x) for x in Path("/proc/stat").read_text(encoding="ascii").splitlines()[0].split()[1:9]]
        return sum(fields), fields[3] + fields[4]  # idle + iowait

    total0, idle0 = sample()
    time.sleep(1)
    total1, idle1 = sample()
    return round(100 * (1 - (idle1 - idle0) / max(1, total1 - total0)))


def wait_for_cpu(busy_max: int, max_wait_min: int, poll_s: int) -> bool:
    """True once two readings in a row are at or below busy_max, False when the time is up."""
    deadline = time.monotonic() + max_wait_min * 60
    calm = 0
    failed = 0
    last = ""
    while True:
        try:
            busy = busy_percent()
            failed = 0
        except (OSError, subprocess.SubprocessError, ValueError, IndexError) as exc:
            # WHY: an unreadable CPU is not a calm one. One reading can time out on a full computer, so only five
            # in a row end the wait.
            failed += 1
            if failed == 5:
                raise Refused(EXIT_LOAD, f"the CPU use cannot be read ({type(exc).__name__}); nothing published") from None
            busy = 100
        calm = calm + 1 if busy <= busy_max else 0
        state = "calm" if calm else "busy"
        if state != last:  # one line per change: a wait of hours must not fill the log
            say(f"CPU {busy}% in use (limit {busy_max})")
            last = state
        if calm >= 2:
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(poll_s, remaining))


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Guarded release: check every precondition, then run publish.py."
    )
    bump = parser.add_mutually_exclusive_group(required=True)
    bump.add_argument("--patch", dest="bump", action="store_const", const="patch")
    bump.add_argument("--minor", dest="bump", action="store_const", const="minor")
    bump.add_argument("--major", dest="bump", action="store_const", const="major")
    parser.add_argument(
        "--busy-max",
        type=int,
        default=70,
        help="proceed only while at most this percent of the usable cores is in use (default 70)",
    )
    parser.add_argument(
        "--max-wait-min",
        type=int,
        default=720,
        help="longest wait, in minutes, for the CPU to fall to --busy-max; "
        "on timeout nothing is published and the exit code is 7 (default 720)",
    )
    parser.add_argument(
        "--poll-s",
        type=int,
        default=15,
        help="seconds between CPU readings while waiting (default 15)",
    )
    parser.add_argument(
        "--patterns",
        type=Path,
        default=None,
        help="LOCAL leak-pattern file, one regex per line, # comments "
        "(default <main checkout>/.claude/local/release-leak-patterns.txt); "
        "a missing file is refused with exit 2, never skipped",
    )
    parser.add_argument(
        "--no-local-patterns",
        action="store_true",
        help="explicit opt-out: scan with the built-in patterns only and say so "
        "(cannot be combined with --patterns)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="run every check, skip the CPU wait, print the publish command, "
        "do not run publish.py",
    )
    args = parser.parse_args(argv)
    if args.max_wait_min < 0 or args.poll_s < 1 or not 1 <= args.busy_max <= 100:
        parser.error("--max-wait-min must be >= 0, --poll-s >= 1 and --busy-max between 1 and 100")
    if args.no_local_patterns and args.patterns is not None:
        parser.error("--no-local-patterns cannot be combined with --patterns")
    return args


def run(args: argparse.Namespace) -> int:
    global LOG_PATH
    here = Path(__file__).resolve().parent
    repo = Path(git(here, "rev-parse", "--show-toplevel").strip())
    stamp = time.strftime("%Y%m%d_%H%M%S%z")
    # WHY: the run log is created BEFORE the clean-tree check below. That is safe only
    # because reports_dev/ is gitignored, so the new log never shows in git status
    # --porcelain; if reports_dev/ were ever tracked, this run would dirty its own tree.
    log_dir = repo / "reports_dev" / "publish"
    log_dir.mkdir(parents=True, exist_ok=True)
    LOG_PATH = log_dir / (stamp + "-release-guarded.log")
    say(f"release-guarded --{args.bump} dry_run={args.dry_run} log={LOG_PATH}")

    # WHY: branch and tree are checked BEFORE the sync, so a wrong branch or a dirty
    # tree is refused without touching the environment; --locked makes uv sync fail on
    # a stale lock instead of rewriting uv.lock, and the tree is re-checked after it.
    say("step 2: branch and tree")
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()
    if branch == "HEAD":
        raise Refused(EXIT_USAGE, "HEAD is detached: release from a named branch")
    git(repo, "fetch", "--quiet", "origin", "main")
    # WHY: HEAD becomes the new main, so a commit that is only on origin/main would be refused at the push,
    # after an hour of tests. git() raises on the non-zero exit of --is-ancestor.
    try:
        git(repo, "merge-base", "--is-ancestor", "origin/main", "HEAD")
    except Refused:
        raise Refused(EXIT_USAGE, f"origin/main has commits that {branch} does not hold; merge them first") from None
    if git(repo, "status", "--porcelain").strip():
        raise Refused(EXIT_USAGE, "working tree is not clean (git status not empty)")
    pin = git(repo, "rev-parse", "HEAD").strip()
    say("PIN " + pin)

    say("step 3: uv sync --extra dev --locked")
    uv = tool_path("uv")
    if run_logged([uv, "sync", *DEV_SYNC, "--locked"], repo) != 0:
        raise Refused(
            EXIT_USAGE,
            "uv sync --extra dev --locked failed (output in the log); "
            "the lock is stale: run `uv lock` and commit uv.lock first",
        )
    if git(repo, "status", "--porcelain").strip():
        raise Refused(EXIT_USAGE, "working tree is not clean after uv sync")

    say("step 4: board")
    board_check(repo)

    say("step 5: commit identities")
    identity_check(repo)

    say("step 6: leak scan of origin/main..HEAD")
    patterns: Path | None = None
    if args.no_local_patterns:
        say("LOCAL patterns skipped (--no-local-patterns): built-in patterns only")
    else:
        patterns = args.patterns
        if patterns is None:
            # WHY the main checkout: .claude/local is not tracked, so a linked worktree never has it.
            common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
            patterns = Path(common).parent / ".claude" / "local" / "release-leak-patterns.txt"
    rules = load_rules(patterns)
    blocks, warns = count_tiers(leak_scan(repo, rules))
    if blocks:
        raise Refused(EXIT_LEAK, f"{blocks} BLOCK leak hit(s) in origin/main..HEAD")
    say(f"leak scan: 0 BLOCK hits, {warns} WARN hit(s)")

    if args.dry_run:
        say("step 7: skipped (--dry-run)")
    else:
        say(f"step 7: waiting until at most {args.busy_max}% of the usable cores is in use")
        if not wait_for_cpu(args.busy_max, args.max_wait_min, args.poll_s):
            raise Refused(EXIT_LOAD, "the CPU stayed over the limit; nothing published")

    say("step 8: re-check PIN and re-scan")
    if git(repo, "rev-parse", "HEAD").strip() != pin:
        raise Refused(EXIT_MOVED, "HEAD moved since PIN; nothing published")
    # WHY: reload from disk so a pattern added to the file during the wait is honoured.
    rules = load_rules(patterns)
    blocks, warns = count_tiers(leak_scan(repo, rules))
    if blocks:
        raise Refused(EXIT_LEAK, f"{blocks} BLOCK leak hit(s) in origin/main..HEAD on re-scan")
    say(f"re-scan: 0 BLOCK hits, {warns} WARN hit(s)")

    # WHY: the command is built before the dry-run return so a dry run prints exactly
    # what a real run would execute; the dry-run return stays ahead of any publish call.
    cmd = [uv, "run", *DEV_SYNC, "--directory", str(repo), "scripts/publish.py", "--" + args.bump]
    if args.dry_run:
        say("dry-run: would run: " + shlex.join(cmd))
        say("dry-run: every check passed; publish.py not run")
        return 0

    say("step 9: publish.py --" + args.bump)
    # WHY (janitor#468): "auto" starts one test process per core and takes the whole of a shared computer.
    os.environ.setdefault("JANITOR_PUBLISH_PYTEST_WORKERS", str(max(1, (os.cpu_count() or 1) * 6 // 10)))
    rc = run_logged(cmd, repo)
    say(f"publish.py exit {rc} (code from publish.py, not from this wrapper)")

    say("step 10: commits on origin beyond PIN")
    try:
        say(git(repo, "log", "--format=%h %an %s", pin + "..origin/main").rstrip())
    except Refused as exc:
        say("could not list " + pin + "..origin/main: " + str(exc))
    return rc


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        return run(args)
    except Refused as exc:
        say("REFUSED exit " + str(exc.code) + ": " + str(exc))
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
