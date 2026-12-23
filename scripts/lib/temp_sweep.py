"""Safe, plan-then-apply cleanup of rebuildable temp and dev-folder data (TRDD-MX696QSX).

The code here DELETES directory trees, so it is built as two steps: `plan` is pure-ish (reads
the disk, never writes) and lists candidates with a reason for every skipped path; `apply`
rebuilds a FRESH plan with a FRESH open-file snapshot for every path and only then deletes. A
plan is never trusted across time: between planning and deleting a build can start.

Every guard fails CLOSED: an unreadable snapshot, a walk that hit its cap, a path whose owner
cannot be read - all mean "do not delete". Stdlib only, no shell, no network.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import time
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass

try:
    from lib.exe_path import exe  # hook context: scripts/ on sys.path
except ImportError:
    from exe_path import exe  # type: ignore[no-redef]  # detector / test context: scripts/lib on sys.path

# A walk that has not finished is not evidence of idleness: the unseen part may hold the
# newest file. Both caps therefore turn into "not idle" (skip), never into "assume idle".
MAX_WALK_ENTRIES = 200_000
MAX_WALK_SECONDS = 20.0
LSOF_TIMEOUT_S = 30.0

# Names that are live system state, never cleanup targets. Entries ending in "-" are prefixes
# (`tmux-501`, `launch-XYZ`); the rest match exactly. `claude-*` and `com.apple.*` are added
# by prefix in `_never_name`.
NEVER_NAMES = ("claude", "tmux-", "launch-", ".X11-unix", ".DS_Store")

_ONE_GIB = 1024**3
_DEV_NAMES = frozenset(
    {"target", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
)
_BUILD_KINDS = frozenset({"cargo-target", "go-cache", "pytest", "dev-rebuildable"})
_GIT_DEPTH = 3


@dataclass(frozen=True)
class Candidate:
    path: str
    kind: str  # "cargo-target" | "go-cache" | "pytest" | "dev-rebuildable" | "scratch"
    tier: str  # "A" = rebuildable, may be deleted unattended; "B" = needs human approval
    size_bytes: int
    idle_s: int
    reason: str


@dataclass(frozen=True)
class Plan:
    candidates: tuple[Candidate, ...]
    skipped: tuple[tuple[str, str], ...]  # (path, reason)


@dataclass(frozen=True)
class OpenSnapshot:
    held_paths: frozenset[str]  # absolute paths of open files and cwds (lsof)
    # Path tokens under a scanned root, cut from the argv and environment of this user's
    # processes (ps). Only these tokens are kept: the command lines themselves carry live
    # environment secrets, so they are parsed in memory and dropped. See `_command_tokens`.
    held_in_commands: frozenset[str] = frozenset()


@dataclass(frozen=True)
class _Walk:
    newest_mtime: float
    size_bytes: int
    complete: bool
    has_git: bool


def free_bytes(path: str) -> int:
    st = os.statvfs(path)
    return int(st.f_bavail) * int(st.f_frsize)


def _forms(path: str) -> tuple[str, ...]:
    # WHY both spellings: on macOS `/tmp` is a symlink to `/private/tmp` and lsof prints the
    # resolved form. Comparing only the spelling the caller used would drop every lsof line and
    # make the held guard silently always-false on the real target.
    real = os.path.realpath(path)
    return (path,) if real == path else (path, real)


def _under(path: str, prefix: str) -> bool:
    base = prefix.rstrip(os.sep)
    return path == base or path.startswith(base + os.sep)


def snapshot_open_files(prefixes: Sequence[str], *, timeout_s: float = LSOF_TIMEOUT_S) -> OpenSnapshot | None:
    """Open files and cwds (lsof), plus argv/env path tokens (ps), under one of `prefixes`.

    None when the answer is unknown (timeout, missing binary, lsof or ps failure, empty output):
    "nothing is open" must never be inferred from a probe that did not work.
    """
    wanted: list[str] = []
    for prefix in prefixes:
        for form in _forms(prefix):
            if form not in wanted:
                wanted.append(form)
    try:
        proc = subprocess.run(
            [exe("lsof"), "-n", "-u", str(os.getuid()), "-Fn"],
            capture_output=True,
            text=True,
            # WHY surrogateescape, not replace: these are paths compared with paths from os.walk, which decodes the same way.
            # A replaced character would make a held file look free, and the sweep would delete it.
            errors="surrogateescape",
            timeout=timeout_s,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    # lsof exits 1 when it printed partial results (some process vanished or was unreadable):
    # accept that stdout. Any other non-zero code is a real failure.
    if proc.returncode not in (0, 1):
        return None
    # WHY empty stdout is a failure even for exit 0/1: lsof itself always holds a cwd, so a
    # working probe never prints nothing; empty output would read as "nothing is held".
    if not proc.stdout.strip():
        return None
    held: set[str] = set()
    for line in proc.stdout.splitlines():
        if not line.startswith("n/"):
            continue  # not a file name (pid, fd, network name): never kept
        name = line[1:]
        if any(_under(name, prefix) for prefix in wanted):
            held.add(name)
    # WHY a second probe: a build can name its output dir only in its argv
    # (`cargo build --target-dir /tmp/x-target`) or its environment (`CARGO_TARGET_DIR=...`)
    # before it opens any file there; with lsof alone that dir would read as free and be deleted.
    tokens = _command_tokens(wanted, timeout_s=timeout_s)
    if tokens is None:
        return None
    return OpenSnapshot(held_paths=frozenset(held), held_in_commands=tokens)


# Characters that may continue a file name. A ps token that continues a candidate with one of
# these names a DIFFERENT entry (`/tmp/x-target-2` is not `/tmp/x-target`); any other character
# (`/`, `:`, `=`, `;`, `,`, a quote) ends the name, so the candidate counts as named (held).
_NAME_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")


def _command_tokens(wanted: Sequence[str], *, timeout_s: float) -> frozenset[str] | None:
    """Path tokens under one of `wanted` named in the argv or environment of this user's processes.

    A token starts at `<root form>/` anywhere in a ps line (no leading boundary is required:
    over-matching only holds more) and runs to the next whitespace after that. The lines carry
    live environment secrets, so they are parsed here and dropped: only the tokens leave this
    function, never a line, a variable name, or a value that is not a path under a scanned root.

    None when the answer is unknown (timeout, missing binary, non-zero exit, empty output): ps
    always lists at least itself, so empty output can only mean a probe that did not work.

    Known blind spot: macOS hides the environment of Apple platform binaries (`/bin/sleep`
    showed its argv but no environment under `ps -E`, 2026-12-12); their argv is still seen.
    Third-party tools such as cargo, go and a venv python show both.
    """
    try:
        proc = subprocess.run(
            # -ww: never truncate a line; -E: append the environment (macOS ps).
            [exe("ps"), "-ww", "-E", "-u", str(os.getuid()), "-o", "command="],
            capture_output=True,
            text=True,
            errors="surrogateescape",  # paths again: see snapshot_open_files
            timeout=timeout_s,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    tokens: set[str] = set()
    # WHY IGNORECASE: the default macOS volume is case-insensitive, so `/TMP/X-Target` in argv is
    # the same dir as `/tmp/x-target`. A per-character regex fold keeps match offsets valid in the
    # original line (str.lower/casefold can change string length); over-matching only holds more.
    needles = [re.compile(re.escape(form.rstrip(os.sep) + os.sep), re.IGNORECASE) for form in wanted]
    for line in proc.stdout.splitlines():
        for needle in needles:
            match = needle.search(line)
            while match is not None:
                end = match.end()
                while end < len(line) and not line[end].isspace():
                    end += 1
                tokens.add(line[match.start() : end])
                match = needle.search(line, match.start() + 1)
    return frozenset(tokens)


def _names(token: str, form: str) -> bool:
    """True when the ps token `token` names `form` or a path inside it (case-insensitive).

    After `form` the token must end or go on with a character outside `_NAME_CHARS`. WHY the
    second branch: tokens are cut at whitespace, so `/tmp/my dir/x` arrives as `/tmp/my`; a
    token that stops exactly where `form` has whitespace is taken to name it (over-holding is
    the safe direction).
    """
    head = re.match(re.escape(form), token, re.IGNORECASE)
    if head is not None:
        return head.end() == len(token) or token[head.end()] not in _NAME_CHARS
    head = re.match(re.escape(token), form, re.IGNORECASE)
    return head is not None and head.end() < len(form) and form[head.end()].isspace()


def is_held(path: str, snap: OpenSnapshot) -> bool:
    for form in _forms(path):
        prefix = form.rstrip(os.sep) + os.sep
        for held in snap.held_paths:
            if held == form or held.startswith(prefix):
                return True
        if any(_names(token, form.rstrip(os.sep)) for token in snap.held_in_commands):
            return True
    return False


# The cache-directory-tag standard (bford.info/cachedir) fixes these first bytes of CACHEDIR.TAG.
_CACHEDIR_SIGNATURE = b"Signature: 8a477f597d28d172789f06886806bc55"
# The opening sentence of the README the Go toolchain writes into its build cache.
_GO_README_TEXT = b"cached build artifacts from the Go build system"


def _real_dir(path: str) -> bool:
    return os.path.isdir(path) and not os.path.islink(path)


def _is_cargo_tagged(path: str) -> bool:
    """True only when `path` holds a valid CACHEDIR.TAG AND Cargo's own layout.

    WHY both: "cargo-target" is deleted without asking, and pytest, ruff and other tools also
    write CACHEDIR.TAG, with the same signature. The tag must be a regular file (never a
    symlink, never a FIFO that would block the open) starting with the standard signature, and
    the folder must show cargo evidence: `.rustc_info.json`, or a real `debug/` or `release/`
    subdirectory holding `.fingerprint`.
    """
    tag = os.path.join(path, "CACHEDIR.TAG")
    try:
        if not stat.S_ISREG(os.lstat(tag).st_mode):
            return False
        fd = os.open(tag, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as fh:
            if fh.read(len(_CACHEDIR_SIGNATURE)) != _CACHEDIR_SIGNATURE:
                return False
    except OSError:
        return False
    rustc_info = os.path.join(path, ".rustc_info.json")
    if not os.path.islink(rustc_info) and os.path.isfile(rustc_info):
        return True
    return any(
        _real_dir(os.path.join(path, profile)) and _real_dir(os.path.join(path, profile, ".fingerprint"))
        for profile in ("debug", "release")
    )


def classify(path: str) -> str | None:
    """Kind of rebuildable data `path` is, or None when it is not recognizably one."""
    if not os.path.isdir(path):
        return None
    base = os.path.basename(path.rstrip(os.sep))
    if base.startswith("pytest-of-"):
        return "pytest"
    if _is_cargo_tagged(path):
        return "cargo-target"
    # WHY real dirs, not lexists: "cargo-target" is deleted without asking, and a symlink or a
    # plain file named .fingerprint is not evidence of a cargo profile dir.
    if base in ("debug", "release") and _real_dir(path) and _real_dir(os.path.join(path, ".fingerprint")):
        return "cargo-target"
    # WHY trim.txt alone is not enough: "go-cache" is deleted without asking, and any user folder
    # may hold a file named trim.txt. Require Go's cache layout too (hex buckets 00/ and ff/),
    # as real subdirectories: a symlink named 00 or ff may point anywhere.
    if os.path.lexists(os.path.join(path, "trim.txt")) and all(
        os.path.isdir(os.path.join(path, sub)) and not os.path.islink(os.path.join(path, sub))
        for sub in ("00", "ff")
    ):
        return "go-cache"
    # WHY this sentence: it is the opening of the README Go writes into its cache ("This directory
    # holds cached build artifacts from the Go build system."); "Go build cache" never appears there.
    try:
        with open(os.path.join(path, "README"), "rb") as fh:
            if _GO_README_TEXT in fh.read(200):
                return "go-cache"
    except OSError:
        pass
    return None


def _never_name(name: str) -> bool:
    if name.startswith(("claude-", "com.apple.")):
        return True
    for entry in NEVER_NAMES:
        if name == entry or (entry.endswith("-") and name.startswith(entry)):
            return True
    return False


def _walk(root: str) -> _Walk:
    """Bounded walk: newest mtime, summed lstat sizes, `.git` seen at depth <= 3.

    Never follows symlinks. `complete` is False when a cap was hit; the caller must then treat
    the tree as NOT idle. The caps are read from module globals at call time (tests lower them).
    """
    deadline = time.monotonic() + MAX_WALK_SECONDS
    try:
        top = os.lstat(root)
    except OSError:
        return _Walk(time.time(), 0, False, False)
    newest = top.st_mtime
    size = top.st_size
    seen = 0
    has_git = False
    stack: list[tuple[str, int]] = [(root, 0)]
    while stack:
        current, depth = stack.pop()
        try:
            it = os.scandir(current)
        except OSError:
            return _Walk(newest, size, False, has_git)  # unreadable dir: cannot call it idle
        with it:
            for entry in it:
                seen += 1
                if seen > MAX_WALK_ENTRIES or time.monotonic() > deadline:
                    return _Walk(newest, size, False, has_git)
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    return _Walk(newest, size, False, has_git)
                newest = max(newest, st.st_mtime)
                size += st.st_size
                if entry.name == ".git" and depth <= _GIT_DEPTH:
                    has_git = True  # `.git` may be a file (worktree/submodule): existence is enough
                if entry.is_dir(follow_symlinks=False):
                    stack.append((entry.path, depth + 1))
    return _Walk(newest, size, True, has_git)


def _root_problem(root: str) -> str | None:
    if not os.path.isabs(root):
        return "root is not absolute"
    if not os.path.isdir(root):
        return "root does not exist"
    if os.path.normpath(root) == os.sep or os.path.realpath(root) == os.sep:
        return "root is /"
    home = os.path.expanduser("~")
    if os.path.realpath(root) == os.path.realpath(home):
        return "root is the home folder"
    return None


def _find_dev_dirs(dev_root: str) -> tuple[list[str], bool]:
    """Rebuildable-named dirs under `dev_root`; never descends into a match or a symlink."""
    found: list[str] = []
    deadline = time.monotonic() + MAX_WALK_SECONDS
    seen = 0
    stack = [dev_root]
    while stack:
        current = stack.pop()
        try:
            it = os.scandir(current)
        except OSError:
            continue
        with it:
            for entry in sorted(it, key=lambda e: e.name):
                seen += 1
                if seen > MAX_WALK_ENTRIES or time.monotonic() > deadline:
                    return found, False
                try:
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                except OSError:
                    continue
                if entry.name in _DEV_NAMES:
                    found.append(entry.path)
                elif entry.name != ".git":
                    stack.append(entry.path)
    return found, True


def plan(
    *,
    temp_roots: Sequence[str],
    dev_roots: Sequence[str],
    now: float,
    build_idle_s: int,
    scratch_idle_s: int,
    snapshot: OpenSnapshot | None,
    only: Collection[str] | None = None,
) -> Plan:
    candidates: list[Candidate] = []
    skipped: list[tuple[str, str]] = []
    uid = os.getuid()
    only_norm = {os.path.normpath(p) for p in only} if only is not None else None

    def consider(path: str, name: str, forced_kind: str | None) -> None:
        # apply() needs a verdict for one path; without this, each candidate pays its tree walk.
        if only_norm is not None and os.path.normpath(path) not in only_norm:
            return
        # Guard 1: a symlink is never followed or deleted through (it may point anywhere).
        if os.path.islink(path):
            skipped.append((path, "symlink"))
            return
        # Guard 2: only the user's own files; a foreign owner means shared or system data.
        try:
            owner = os.lstat(path).st_uid
        except OSError:
            skipped.append((path, "cannot stat"))
            return
        if owner != uid:
            skipped.append((path, "not owned by this user"))
            return
        # Guard 3: live system state (sockets, tmux, launchd, Claude's own dirs, Finder).
        if _never_name(name):
            skipped.append((path, "protected name"))
            return
        kind = forced_kind or classify(path) or "scratch"
        # Guard 4: tier A is deleted without a human. With no open-file snapshot we cannot know
        # whether a build is running in it, so no tier A at all.
        if kind in _BUILD_KINDS and snapshot is None:
            skipped.append((path, "no open-file snapshot"))
            return
        walk = _walk(path)
        # Guard 5: a tree holding a git repo may be someone's work: demoted to scratch, tier B.
        if walk.has_git:
            kind = "scratch"
        # Guard 6: something has a file open or its cwd inside the tree.
        if snapshot is not None and is_held(path, snapshot):
            skipped.append((path, "held by a running process"))
            return
        # Guard 7: an incomplete walk proves nothing about idleness.
        if not walk.complete:
            skipped.append((path, "walk cap hit, not proven idle"))
            return
        idle_s = max(0, int(now - walk.newest_mtime))
        if kind in _BUILD_KINDS:
            if idle_s < build_idle_s:
                skipped.append((path, "not idle"))
                return
            candidates.append(Candidate(path, kind, "A", walk.size_bytes, idle_s, f"{kind} idle {idle_s}s"))
            return
        if idle_s >= scratch_idle_s or walk.size_bytes >= _ONE_GIB:
            why = "contains .git; " if walk.has_git else ""
            candidates.append(Candidate(path, "scratch", "B", walk.size_bytes, idle_s, f"{why}scratch idle {idle_s}s"))

    for root in temp_roots:
        problem = _root_problem(root)
        if problem:
            skipped.append((root, problem))
            continue
        try:
            names = sorted(os.listdir(root))
        except OSError:
            skipped.append((root, "root unreadable"))
            continue
        for name in names:  # top-level entries only: the root itself is never a candidate
            consider(os.path.join(root, name), name, None)
    for root in dev_roots:
        problem = _root_problem(root)
        if problem:
            skipped.append((root, problem))
            continue
        dirs, complete = _find_dev_dirs(root)
        if not complete:
            skipped.append((root, "dev-root walk cap hit, listing may be partial"))
        for path in dirs:
            consider(path, os.path.basename(path), "dev-rebuildable")
    return Plan(tuple(candidates), tuple(skipped))


def apply(
    paths: Sequence[str],
    *,
    temp_roots: Sequence[str],
    dev_roots: Sequence[str],
    now: float,
    build_idle_s: int,
    scratch_idle_s: int,
    approved_b: Collection[str],
    snapshot_fn: Callable[[Sequence[str]], OpenSnapshot | None] = snapshot_open_files,
) -> tuple[list[str], list[str], int]:
    """Delete `paths`, each only if it is a candidate of a plan rebuilt right now.

    A tier A candidate may be deleted unattended. A tier B candidate is deleted only when its
    path is in `approved_b` (a human or the pending file approved it) AND it passes every guard
    in the fresh plan; listing it in `paths` alone is never enough.
    Returns (removed, failed, freed_bytes); `failed` entries read "<path>: <reason>".
    """
    removed: list[str] = []
    failed: list[str] = []
    roots = [*temp_roots, *dev_roots]
    approved = {os.path.normpath(p) for p in approved_b}
    try:
        before = free_bytes(os.path.dirname(os.path.normpath(paths[0]))) if paths else 0
    except OSError:
        before = 0
    for path in paths:
        norm = os.path.normpath(path)
        snap = snapshot_fn(roots)
        if snap is None:
            failed.append(f"{path}: no open-file snapshot, nothing deleted")
            continue
        fresh = plan(
            temp_roots=temp_roots,
            dev_roots=dev_roots,
            now=now,
            build_idle_s=build_idle_s,
            scratch_idle_s=scratch_idle_s,
            snapshot=snap,
            only=[norm],
        )
        match = next((c for c in fresh.candidates if os.path.normpath(c.path) == norm), None)
        if match is None:
            failed.append(f"{path}: not a candidate in the fresh plan")
            continue
        if match.tier != "A" and norm not in approved:
            failed.append(f"{path}: not approved")
            continue
        # WHY re-check here: `plan` ran moments ago, but a swap to a symlink must never reach rmtree.
        if os.path.islink(norm):
            failed.append(f"{path}: became a symlink")
            continue
        try:
            shutil.rmtree(norm)
            removed.append(path)
        except OSError as exc:
            failed.append(f"{path}: {exc}")
    freed = 0
    if removed:
        try:
            freed = max(0, free_bytes(os.path.dirname(os.path.normpath(paths[0]))) - before)
        except OSError:
            freed = 0
    return removed, failed, freed
