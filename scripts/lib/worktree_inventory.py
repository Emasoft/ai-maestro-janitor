"""Non-destructive inventory of the linked git worktrees of ONE project (TRDD-3Q2S97DT, phase A).

Pure and testable: every function here only READS (git, lsof, ps, file mtimes) and returns plain
data. Nothing in this module removes, moves or modifies a worktree, a branch or a file of the
project; the detector (`scripts/detectors/worktree-janitor.py`) owns the lock and the one output
file. No `du` and no transcript TEXT is ever read: sizing a tree or reading a conversation is
exactly the cost the cheap-facts design avoids (an adversarial review of the design rejected both).

THE INVENTORY IS A LEAD, NEVER AUTHORITY. It is a snapshot taken minutes or hours ago, and an entry
may be stale, partial or wrong. Any later phase MUST re-check every fact at the moment of action
(process use, uncommitted and ignored files, the merge evidence, the lock) and MUST NEVER trust
`candidate`, `in_use` or `class` read back from the inventory file.

Why the facts are what they are (owner rulings, TRDD-3Q2S97DT approval log): "its not a question
of time" - age is only a TRIGGER for looking, never EVIDENCE that a worktree is finished. The
evidence is: no live process uses it, nothing uncommitted, and every commit it carries is already
in the default branch by patch identity (`git cherry`) or by ancestry (`merged`). Anything short of
that is a question for the project's own main agent, which a later phase asks; this phase only
records what it saw.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess
import time
from pathlib import Path
from typing import Any, NamedTuple, Optional

import memory_scopes
import trdd_common
from exe_path import exe

# Every git/lsof/ps call is bounded: a hung call on one worktree must not hang the heartbeat.
# 5 s keeps one hung call small against the detector budget (60 s of a 120 s detector timeout; the
# detector's clock also covers `main_checkout`); a call that times out is "unknown" for that fact,
# never a guess.
_TIMEOUT_S = 5

# A process snapshot smaller than this is treated as "the probe failed", not "nothing is running":
# a healthy macOS/Linux box always has far more than 5 working directories and 20 process lines.
_MIN_CWDS = 5
_MIN_PS_LINES = 20

# Environment variables that make git read a repo, index or object store other than the one `cwd`
# names, or see other commits (a shallow file or replace refs change the ancestor check), or
# inject config (`git -c` sets GIT_CONFIG_PARAMETERS; GIT_CONFIG_COUNT turns on
# GIT_CONFIG_KEY_n/VALUE_n). `_run` removes them from every child (TRDD-3Q2S97DT): a heartbeat run
# from inside a git hook or a scratch-index session must still inventory the worktrees asked about.
# GIT_CEILING_DIRECTORIES is not listed: it only limits how far up git searches for a repo.
GIT_REPO_SELECTORS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT",
    "GIT_SHALLOW_FILE",
    "GIT_REPLACE_REF_BASE",
    "GIT_NO_REPLACE_OBJECTS",
)

# Subjects of a branch reflog entry that mean THE BRANCH ITSELF recorded a commit (`git commit`,
# `--amend`, a merge commit made on it, the first commit, `git cherry-pick`, `git revert`,
# `git am`). "commit (" covers commit (amend):, commit (merge):, commit (initial): and
# commit (cherry-pick): (what git writes when `git commit` finishes a conflicted cherry-pick).
# "branch: Created", a fast-forward ("merge x: Fast-forward"), "pull" and "reset" move the tip
# without any own commit (TRDD-3Q2S97DT). Reflog entries expire (gc.reflogExpire, 90 days by
# default): a branch whose own-commit entries expired reads as `zero_ahead`, never as `merged`.
_OWN_COMMIT_SUBJECTS = (
    "commit:", "commit (", "cherry-pick:", "revert:", "am:",
)

CLASSES = (
    "prunable",
    "in_use",
    "locked",
    "dirty",
    "detached",
    "finished_by_evidence",
    "merged",
    "zero_ahead",
    "unmerged",
    "unknown",
)


class Snapshot(NamedTuple):
    cwds: list[str]
    ps_lines: list[str]


def _run(
    argv: list[str], cwd: Optional[Path | str] = None
) -> Optional[subprocess.CompletedProcess[str]]:
    """Run a read-only child. None on a missing binary or a timeout (caller treats as unknown)."""
    env = dict(os.environ)
    # WHY (TRDD-3Q2S97DT): a probe run from inside a git hook or a scratch-index session inherits
    # GIT_DIR/GIT_INDEX_FILE/... pointing at ANOTHER repo or index; git would then read that instead
    # of the worktree `cwd` names, and every fact would describe the wrong tree. Drop the repo
    # selectors so `cwd` alone decides which worktree is read.
    for var in GIT_REPO_SELECTORS:
        env.pop(var, None)
    # WHY: a read-only probe must not take .git/index.lock and collide with a concurrent commit
    # (janitor#245); and must never block on a credential prompt.
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        # ubs:ignore -- argv is a list, never a shell string; its items are fixed verbs, flags and git-dir names (index, logs/HEAD), plus refs and SHAs git itself listed; worktree paths go only as cwd; env is the parent environment minus inherited GIT_* repo selectors and config injection, plus GIT_OPTIONAL_LOCKS/GIT_TERMINAL_PROMPT
        return subprocess.run(
            argv,
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            env=env,
            timeout=_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def _git(args: list[str], cwd: Optional[Path | str] = None) -> Optional[subprocess.CompletedProcess[str]]:
    return _run([exe("git"), *args], cwd=cwd)


def main_checkout(project_dir: str | Path) -> Optional[Path]:
    """The MAIN checkout of the repo that `project_dir` belongs to, or None.

    None on any error (not a git repo, git missing, a hung `worktree list`): the detector then
    does nothing, because a wrong root would point the inventory and the lock at the wrong
    project's state (each project acts only on its own worktrees).
    """
    try:
        root = trdd_common._main_checkout_root(str(project_dir))  # pyright: ignore[reportPrivateUsage]
    except Exception:
        return None
    # `_main_checkout_root` returns a non-git folder unchanged; that is not a repo to inventory.
    probe = _git(["rev-parse", "--is-inside-work-tree"], cwd=root)
    if probe is None or probe.returncode != 0 or probe.stdout.strip() != "true":
        return None
    return Path(root)


def _resolve_ref(repo: Path, name: str) -> Optional[str]:
    """Full ref of branch `name`: the local branch, else origin's, else None."""
    for ref in (f"refs/heads/{name}", f"refs/remotes/origin/{name}"):
        proc = _git(["show-ref", "--verify", "--quiet", ref], cwd=repo)
        if proc is not None and proc.returncode == 0:
            return ref
    return None


def default_branch_ref(repo: Path) -> Optional[tuple[str, str]]:
    """`(name, full ref)` of the default branch, or None when it cannot be told.

    origin/HEAD first; else `main`, else `master`, if that branch exists. None means UNKNOWN, and
    every worktree is then classed `unknown` (never finished): guessing a default would make
    `git cherry` compare against the wrong branch and could mark unmerged work as finished. The
    caller resolves this ONCE per run and hands the ref to `facts` (it is the same for every worktree).
    """
    proc = _git(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], cwd=repo)
    candidates: list[str] = []
    if proc is not None and proc.returncode == 0:
        name = proc.stdout.strip()
        if name.startswith("origin/"):
            name = name[len("origin/"):]
        if name:
            candidates.append(name)
    candidates += ["main", "master"]
    for name in candidates:
        ref = _resolve_ref(repo, name)
        if ref is not None:
            return name, ref
    return None


def default_branch(repo: Path) -> Optional[str]:
    """Name of the default branch (see `default_branch_ref`), or None when it cannot be told."""
    found = default_branch_ref(repo)
    return found[0] if found else None


def process_snapshot() -> Optional[Snapshot]:
    """Working directories (`lsof`) and command lines (`ps`) of the processes visible now.

    None when either probe looks failed (fewer than 5 cwds or 20 ps lines). WHY None and never an
    empty snapshot: with no snapshot "in use" is UNKNOWN, and unknown is never a candidate - an
    empty list would read as "nothing uses any worktree" and wrongly clear every one of them.
    """
    lsof = _run([exe("lsof"), "-a", "-d", "cwd", "-Fn"])
    ps = _run([exe("ps"), "-axww", "-o", "command="])
    if lsof is None or ps is None or lsof.returncode not in (0, 1) or ps.returncode != 0:
        return None
    cwds = [ln[1:] for ln in lsof.stdout.splitlines() if ln.startswith("n") and len(ln) > 1]
    ps_lines = [ln for ln in ps.stdout.splitlines() if ln.strip()]
    if len(cwds) < _MIN_CWDS or len(ps_lines) < _MIN_PS_LINES:
        return None
    return Snapshot(cwds, ps_lines)


def spellings(path: str | Path) -> list[str]:
    """Every spelling a process may know `path` by.

    The path as given, its realpath, and the swap between `$HOME/Code` and the folder it points to:
    a home `Code` folder may be a symlink to another volume. Only the `$HOME/Code` alias is
    swapped; any other symlinked root relies on realpath. A process started through one spelling
    shows the other in `lsof`/`ps`, and matching only one would call a live worktree idle.
    """
    out: list[str] = []

    def add(value: str) -> None:
        if value and value not in out:
            out.append(value)

    alias = str(Path.home() / "Code")
    real_code = os.path.realpath(alias)
    base = [str(path), os.path.realpath(str(path))]
    for item in base:
        add(item)
        for src, dst in ((alias, real_code), (real_code, alias)):
            if src != dst and item.startswith(src + "/"):
                add(dst + item[len(src):])
    return out


def in_use(path: str | Path, snap: Snapshot) -> bool:
    """A process has its cwd in `path` (or below), or `path` appears in a command line.

    The ps match needs a boundary after the path: the path may be followed by anything EXCEPT a
    path character (a letter, digit, underscore, dot or dash), so `/x/wt` matches `/x/wt/`, `/x/wt`, `/x/wt'`, `/x/wt,`
    and `--dir=/x/wt` but not `/x/wt-2` or `/x/wt.bak`. The cwd match is equality or the path plus
    `/`. A false "not in use" is the unsafe direction, hence the generous ps boundary.
    """
    for sp in spellings(path):
        for cwd in snap.cwds:
            if cwd == sp or cwd.startswith(sp + "/"):
                return True
        pattern = re.compile(re.escape(sp) + r"(?![\w.-])")
        for line in snap.ps_lines:
            if pattern.search(line):
                return True
    return False


def list_worktrees(main: Path) -> Optional[list[dict[str, Any]]]:
    """Blocks of `git worktree list --porcelain` run from the MAIN checkout, or None on failure."""
    proc = _git(["worktree", "list", "--porcelain"], cwd=main)
    if proc is None or proc.returncode != 0:
        return None
    blocks: list[dict[str, Any]] = []
    cur: dict[str, Any] = {}
    for line in proc.stdout.splitlines() + [""]:
        if line.startswith("worktree "):
            if cur:
                blocks.append(cur)
            cur = {"path": line[len("worktree "):], "branch": None, "detached": False,
                   "locked": False, "prunable": False, "bare": False, "head": None}
        elif not line:
            if cur:
                blocks.append(cur)
            cur = {}
        elif not cur:
            continue
        elif line.startswith("HEAD "):
            cur["head"] = line[len("HEAD "):].strip() or None
        elif line.startswith("branch refs/heads/"):
            cur["branch"] = line[len("branch refs/heads/"):]
        elif line == "detached":
            cur["detached"] = True
        elif line == "locked" or line.startswith("locked "):
            cur["locked"] = True
        elif line == "prunable" or line.startswith("prunable "):
            cur["prunable"] = True
        elif line == "bare":
            cur["bare"] = True
    return blocks


def _canon(path: str | Path) -> str:
    try:
        return os.path.realpath(str(path))
    except OSError:
        return str(path)


def linked_blocks(main: Path, blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The LINKED worktrees only: no bare entry and not the main checkout, in git's listing order.

    The detector indexes this list with its resume cursor, so the main checkout (never inventoried)
    must not occupy an index.
    """
    return [
        b for b in blocks
        if b.get("path") and not b.get("bare") and _canon(str(b["path"])) != _canon(main)
    ]


def _mtime(path: Path) -> Optional[float]:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _git_path_mtime(wt: str, name: str) -> tuple[Optional[float], bool]:
    """`(mtime, complete)` of git's own `name` file (`index`, `logs/HEAD`) of worktree `wt`.

    `complete` False = the probe itself failed (git hung/missing/errored, or the file could not be
    stat'ed for a reason other than "it does not exist"). A file that does not exist (a worktree
    that never wrote `logs/HEAD`) is legitimate: `(None, True)`.
    """
    proc = _git(["rev-parse", "--git-path", name], cwd=wt)
    if proc is None or proc.returncode != 0 or not proc.stdout.strip():
        return None, False
    target = Path(proc.stdout.strip())
    if not target.is_absolute():
        target = Path(wt) / target
    try:
        return target.stat().st_mtime, True
    except (FileNotFoundError, NotADirectoryError):
        return None, True
    except OSError:
        return None, False


def _session_mtime(wt: str) -> Optional[float]:
    """Newest `*.jsonl` mtime under the worktree's own Claude project folder (mtime only, never read)."""
    newest: Optional[float] = None
    root = Path.home() / ".claude" / "projects"
    for sp in spellings(wt):
        folder = root / memory_scopes.project_slug(sp)
        try:
            entries = list(folder.glob("*.jsonl"))
        except OSError:
            continue
        for entry in entries:
            mt = _mtime(entry)
            if mt is not None and (newest is None or mt > newest):
                newest = mt
    return newest


def _dirty_count(wt: str) -> Optional[int]:
    proc = _git(["status", "--porcelain=v1", "-z"], cwd=wt)
    if proc is None or proc.returncode != 0:
        return None
    return len([part for part in proc.stdout.split("\0") if part])


def _exists(path: str) -> Optional[bool]:
    """True = a directory; False = gone (or not a directory); None = cannot tell.

    WHY `os.stat` and not `os.path.isdir`: `isdir` is False on EACCES/EIO/an unmounted volume too,
    and "cannot tell" must never be read as "the folder is gone" (that would make a live worktree
    on a flaky volume `prunable`, hence a candidate).
    """
    try:
        return stat.S_ISDIR(os.stat(path).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return None


# Bounds of the ignored-content summary (TRDD-93VV5M1K change 3). WHY a CAP and not `du`: the module
# contract is "no du, no tree sizing" (a node_modules or .venv can hold 100k files and one worktree
# must not eat the heartbeat budget), yet the owner decides about a removal with the SIZE of what
# `git worktree remove` would delete for good. So the size is a bounded lstat walk: at most
# _IGNORED_WALK_MAX_FILES files in total per worktree, never following symlinks, stopping at the
# detector deadline; when a bound is hit the numbers are a LOWER bound and `truncated` says so.
_IGNORED_WALK_MAX_FILES = 2000
_IGNORED_TOP_N = 5


def _ignored_entries(wt: str) -> Optional[list[str]]:
    """Top-level git-IGNORED entries of the worktree (a directory ends with `/`), None on failure.

    WHY one call for both the fact and the summary: `ignored_present` and the summary describe the
    same thing, and a second git call per worktree is exactly the cost the budget design avoids.
    """
    proc = _git(["ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z"], cwd=wt)
    if proc is None or proc.returncode != 0:
        return None
    return [part for part in proc.stdout.split("\0") if part]


def _ignored_summary(
    wt: str, entries: list[str], deadline: Optional[float] = None
) -> dict[str, Any]:
    """Count and size of the ignored top-level entries: `{count, files, bytes, truncated, top}`.

    `top` holds the `_IGNORED_TOP_N` biggest entries as `{name, files, bytes}`. Only names relative
    to the worktree are stored. A bound reached (see `_IGNORED_WALK_MAX_FILES`) or the deadline
    passing sets `truncated`: the sizes are then at least that much, never an exact figure.
    """
    budget = _IGNORED_WALK_MAX_FILES
    truncated = False
    sized: list[dict[str, Any]] = []
    for name in entries:
        rel = name.rstrip("/")
        target = os.path.join(wt, rel)
        files = 0
        size = 0
        stack = [target]
        while stack:
            if budget <= 0 or (deadline is not None and time.monotonic() >= deadline):
                truncated = True
                break
            cur = stack.pop()
            try:
                st = os.lstat(cur)
            except OSError:
                continue
            if stat.S_ISDIR(st.st_mode):
                budget -= 1  # a directory costs too: a tree of empty folders must not walk unbounded
                try:
                    with os.scandir(cur) as it:
                        stack.extend(e.path for e in it)
                except OSError:
                    continue
            else:
                files += 1
                size += st.st_size
                budget -= 1
        sized.append({"name": rel, "files": files, "bytes": size})
    sized.sort(key=lambda item: (-int(item["bytes"]), str(item["name"])))
    return {
        "count": len(entries),
        "files": sum(int(item["files"]) for item in sized),
        "bytes": sum(int(item["bytes"]) for item in sized),
        "truncated": truncated,
        "top": sized[:_IGNORED_TOP_N],
    }


def facts(
    main: Path,
    wt_block: dict[str, Any],
    default: Optional[str],
    default_ref: Optional[str],
    snap: Optional[Snapshot],
    now: float,
    deadline: Optional[float] = None,
) -> Optional[dict[str, Any]]:
    """Cheap facts for ONE linked worktree; None for the main checkout (never inventoried).

    `default_ref` is the full ref of the default branch, resolved ONCE per run by the caller (it is
    the same for every worktree, so resolving it here would spend two git calls per worktree).
    `deadline` is a `time.monotonic()` value: it is checked before every git call, and once it has
    passed the remaining git calls are skipped and the dict carries `"partial": True` with only the
    facts gathered so far (None = not gathered). WHY: the detector budget has to hold even inside
    one slow worktree, not only between worktrees.
    """
    path = str(wt_block.get("path") or "")
    if not path or wt_block.get("bare") or _canon(path) == _canon(main):
        return None
    head: Optional[str] = wt_block.get("head")
    exists = _exists(path)
    git_prunable = bool(wt_block.get("prunable"))
    # prunable = git says so, or the folder is verifiably gone (a stale registration `git worktree
    # prune` drops). exists None (cannot tell) leaves it to git's own flag.
    prunable = git_prunable or exists is False

    partial = False

    def late() -> bool:
        nonlocal partial
        if deadline is not None and time.monotonic() >= deadline:
            partial = True
        return partial

    # WHY (TRDD-3Q2S97DT): a worktree folder whose .git entry is gone is not a repo any more; git
    # run inside it would find the main checkout above it and report THAT tree's state. Such a
    # folder gets no per-worktree git probe; those facts stay None.
    has_git = exists is True and os.path.lexists(os.path.join(path, ".git"))
    dirty = _dirty_count(path) if has_git and not late() else None
    # WHY one `ls-files` call feeds both facts, and the summary is skipped past the deadline: the
    # bounded size walk is extra work that must never push the scan over its budget.
    ignored_entries = _ignored_entries(path) if has_git and not late() else None
    ignored_present: Optional[bool] = None if ignored_entries is None else bool(ignored_entries)
    ignored: Optional[dict[str, Any]] = (
        _ignored_summary(path, ignored_entries, deadline) if ignored_entries and not late() else None
    )

    ahead: Optional[int] = None
    all_pe = False
    if default_ref and head and not late():
        proc = _git(["cherry", default_ref, head], cwd=main)
        if proc is not None and proc.returncode == 0:
            marks = [ln for ln in proc.stdout.splitlines() if ln.strip()]
            ahead = len(marks)
            # '-' = an equivalent patch is already in the default; '+' = not in it.
            all_pe = ahead > 0 and all(ln.startswith("-") for ln in marks)

    # merged: `git cherry` prints NOTHING when HEAD is already reachable from the default branch (a
    # normal merge or a fast-forward), so ahead == 0 alone cannot tell "merged" from "never
    # started". HEAD an ancestor of the default AND the branch itself recorded at least one own
    # commit (a reflog subject in `_OWN_COMMIT_SUBJECTS`) = work was done and landed. WHY not "the
    # tip moved": a branch that never committed but was fast-forwarded, pulled, merged with main or
    # reset to a newer main also has a moved tip and would be called merged (TRDD-3Q2S97DT). An
    # empty reflog, or one with no own commit, stays `zero_ahead`; a reflog git cannot read leaves
    # `merged` unknown (None). A fact only.
    merged: Optional[bool] = None
    branch = wt_block.get("branch")
    if ahead == 0 and branch and head and default_ref and not late():
        anc = _git(["merge-base", "--is-ancestor", head, default_ref], cwd=main)
        if anc is not None and anc.returncode == 1:
            merged = False
        elif anc is not None and anc.returncode == 0 and not late():
            rl = _git(["reflog", "show", "--format=%gs", f"refs/heads/{branch}"], cwd=main)
            if rl is not None and rl.returncode == 0:
                merged = any(ln.strip().startswith(_OWN_COMMIT_SUBJECTS) for ln in rl.stdout.splitlines())

    # activity_complete: every stamp that CAN be gathered was. A probe that failed (timeout, missing
    # binary, a non-zero exit, an unreadable file) silently drops a stamp and a busy worktree would
    # look older than it is; such a worktree is never a candidate. A missing `logs/HEAD` file is
    # legitimate and is not a failure.
    # A worktree with no .git entry has no index or logs stamps: its activity picture is incomplete.
    activity_complete = exists is not None and bool(head) and (has_git or not exists)
    stamps: list[float] = []
    if head and not late():
        proc = _git(["log", "-1", "--format=%ct", head], cwd=main)
        if proc is not None and proc.returncode == 0 and proc.stdout.strip().isdigit():
            stamps.append(float(proc.stdout.strip()))
        else:
            activity_complete = False
    if has_git:
        for name in ("index", "logs/HEAD"):
            if late():
                break
            mt, ok = _git_path_mtime(path, name)
            if not ok:
                activity_complete = False
            if mt is not None:
                stamps.append(mt)
    sess = _session_mtime(path)  # filesystem only, no git call
    if sess is not None:
        stamps.append(sess)
    if partial:
        activity_complete = False

    return {
        "path": path,
        "exists": exists,
        "branch": branch,
        "detached": bool(wt_block.get("detached")) or not wt_block.get("branch"),
        "head": head,
        "locked": bool(wt_block.get("locked")),
        "git_prunable": git_prunable,
        "prunable": prunable,
        "dirty": dirty,
        "ignored_present": ignored_present,
        # Count/size of the top ignored entries (None when none or unknown), so the report can say what
        # a worktree removal would delete (TRDD-93VV5M1K change 3).
        "ignored": ignored,
        "ahead": ahead,
        "all_patch_equivalent": all_pe,
        "merged": merged,
        "last_activity": max(stamps) if stamps else None,
        "activity_complete": activity_complete,
        # None = unknown (no process snapshot); only an explicit False can make a candidate.
        "in_use": in_use(path, snap) if snap is not None else None,
        "default_branch": default,
        "partial": partial,
        "stale": False,
        "generated_at": now,
    }


def classify(f: dict[str, Any]) -> str:
    """One class per worktree, first match wins (see CLASSES)."""
    if f.get("prunable"):
        return "prunable"
    if f.get("in_use") is None:
        return "unknown"  # no process snapshot: "in use" is unknown, so nothing can be called finished
    if f.get("in_use") is True:
        return "in_use"
    if f.get("locked"):
        return "locked"
    dirty = f.get("dirty")
    if dirty is None:
        return "unknown"  # status failed: cannot claim clean
    if dirty > 0:
        return "dirty"
    if f.get("detached"):
        return "detached"
    ahead = f.get("ahead")
    if ahead is None:
        return "unknown"  # default branch unknown (or cherry failed): never "finished"
    if ahead > 0 and f.get("all_patch_equivalent") and dirty == 0:
        return "finished_by_evidence"
    if ahead == 0:
        return "merged" if f.get("merged") is True else "zero_ahead"
    return "unmerged"


def is_candidate(f: dict[str, Any], min_idle_s: float, now: float) -> bool:
    """Worth a look by a later phase: not in use, not locked, idle at least `min_idle_s`.

    Age is ONLY the trigger that decides whether to look; the class says what was found. A
    worktree with `in_use` None (no process snapshot), `exists` None (the folder could not be
    stat'ed) or an incomplete activity picture is NEVER a candidate: unknown must not be read as
    "free" or "idle". A prunable entry (folder already gone) has nothing left to be in use and
    stays a candidate so the owner sees the stale registration.
    """
    if f.get("exists") is None:
        return False
    if not (f.get("exists") or f.get("prunable")):
        return False
    if f.get("in_use") is not False:
        return False
    if f.get("locked"):
        return False
    if f.get("activity_complete") is not True:
        return False
    last = f.get("last_activity")
    if last is None:
        return False
    return (now - float(last)) >= min_idle_s
