"""Shared TRDD-parsing helpers + the state-reconciliation checks (stdlib-only).

This module hoists the TRDD frontmatter/filename parsing that was duplicated
inline in `scripts/detectors/trdd-drift.py` and `trdd-reminder.py`, so all the
TRDD detectors share ONE source of truth for "what is a TRDD's column" and "what
is its id". It also implements the FIVE pure checks of the state-reconciliation
detector: the original FOUR (TRDD-15ECPBSA) — each a pure function over a parsed
`TrddRecord` plus an injectable `commit -> {tags}` map — plus Check 5
(TRDD-FDV1RQEB), which flags a STATE block citing a code symbol the tree no
longer has, via an injectable `token -> bool` seam. All are unit-testable with
zero git.

No I/O beyond reading the head of a TRDD file (`parse_trdd_state`); everything
else operates on already-read text + parsed structures.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

try:
    from lib.exe_path import exe  # hook context: scripts/ on sys.path
except ImportError:
    from exe_path import exe  # type: ignore[no-redef]  # detector / test context: scripts/lib on sys.path

# ── The two design SCOPES (the SSOT every TRDD consumer must route through) ──
#
# A TRDD's scope IS ITS PATH — exactly like a memory note. There is no `scope:`
# frontmatter field to keep in sync, and therefore none to get wrong:
#
#   PROJECT  <repo>/design/                       git-tracked + PUSHED — shared with
#                                                 every contributor.
#   LOCAL    <project_root>/.claude/local/design/  machine-private — gitignored by the
#                                                 same `.claude/**` pattern every
#                                                 consumer project already carries for
#                                                 `.claude/project/`.
#
# LOCAL used to live at `~/.claude/projects/<slug>/design/`, OUTSIDE the repo
# entirely. TRDD-WY198OIP moved it inside the project tree (owner directive
# ai-maestro#163 / GitHub issue #303): ai-maestro's own pillar resolver
# (`corpusRootFor` in ai-maestro/lib/pillar/kinds.ts) already resolved LOCAL to
# `<project_root>/.claude/local/design` — a split-brain where trddgrep and this
# janitor disagreed on where the SAME scope's cards live. Moving here, not
# there, because this repo can fix its own resolver; it cannot fix ai-maestro's.
# `scripts/hooks/on-session-start-trdd-state.py` migrates any pre-existing
# `~/.claude/projects/<slug>/design/` into the new location once, at
# SessionStart. The wikimem LOCAL *memory* dir (`.../memory/`, a different
# subsystem) is UNCHANGED by this move — the directive says it must stay
# separate, and `memory_scopes.resolve_local_dir_for` still owns it.
#
# LOCAL mirrors the repo's `design/` EXACTLY — the same three lifecycle folders
# (`proposals/ tasks/ archived/`; no refused/ — janitor#309), plus (as of TRDD-WY198OIP)
# `requirements/` and `specs/`, which carry no proposals/archived
# lifecycle of their own — see `NON_TASK_FOLDERS` below.
#
# WHY this is an SSOT and not a constant copied into each caller: before this, all
# eight consumers (trdd-drift, trdd-reminder, trdd-state-reconciliation,
# report-to-trdd-drift, fleet_status, and the session-start / pre-compact /
# post-compact hooks) each hardcoded `project_root / "design" / "tasks"` on their
# own. Adding a second root by copy-paste would silently miss one, and a TRDD
# consumer that cannot see a scope makes that scope's tasks invisible — the same
# "two input paths ≠ SSOT" shape that let the rotator's LOG_FILE diverge from its
# isolated ROOT and append to the production log.
LOCAL = "local"
PROJECT = "project"

# The three lifecycle folders, in pipeline order. Both scopes carry all three. There is NO
# `refused/` folder: owner ruling 2026-09-24 (janitor#309/#329) — refused is a `column:` value on
# a card that stays in `proposals/`.
DESIGN_FOLDERS = ("proposals", "tasks", "archived")

# Non-task folders with NO proposals/archived lifecycle of their own —
# kept OUT of DESIGN_FOLDERS so no consumer that iterates it accidentally
# treats them as having lifecycle siblings (owner directive ai-maestro#163).
NON_TASK_FOLDERS = ("requirements", "specs")


def _project_root(project_dir: str | None) -> Path:
    return Path(project_dir or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())


def project_tasks_dir(project_dir: str | None = None) -> Path | None:
    """The PROJECT tasks dir, honoring `CLAUDE_PLUGIN_OPTION_TRDD_PATH`.

    Returns None when the configured path ESCAPES the project root — a misconfigured
    option (absolute path, `../` escape, or a symlink out of the tree) must never make a
    detector scan outside the project. The well-formed default `design/tasks` always
    passes; only typo'd values fail. This containment check is hoisted verbatim from the
    detectors, which each carried their own copy.
    """
    root = _project_root(project_dir)
    subpath = os.environ.get("CLAUDE_PLUGIN_OPTION_TRDD_PATH", "design/tasks").rstrip("/")
    tasks = root / subpath
    try:
        tasks.resolve().relative_to(root.resolve())
    except (ValueError, OSError):
        return None
    return tasks


def project_design_root(project_dir: str | None = None) -> Path | None:
    """`<repo>/design` — the PROJECT (shared, git-tracked) design root.

    Derived as the PARENT of the resolved tasks dir, so a project that relocated its
    TRDDs via `CLAUDE_PLUGIN_OPTION_TRDD_PATH` keeps its whole lifecycle together (the
    option has only ever governed the tasks dir, and hardcoding `<root>/design` here
    would silently ignore it). None when the option escapes the root.
    """
    tasks = project_tasks_dir(project_dir)
    return None if tasks is None else tasks.parent


class GitRootError(RuntimeError):
    """git could not resolve the main checkout root inside a known repo."""


def git_root_error_reason(exc: BaseException) -> str:
    """One scrubbed line (machine paths -> <path>, 200-character cap) naming why git failed.

    TRDD-56FOY1U1: the single source of this fold/scrub/cap, shared by `exit_on_git_root_error`
    and the two TRDD hooks that report the same failure, so there is no second regex copy to
    drift. Machine paths must not reach an agent-visible line (janitor#342 item 2). A quoted path
    (spaces allowed) becomes "<path>" inside its quotes, one pass per quote kind, so an
    apostrophe in a double-quoted repr does not end the match. An unquoted absolute or ~ path
    becomes "<path>" after a bracket or "=", not when glued to a word, "." "-" or "/" (so
    "and/or" stays); it ends at whitespace, a quote, a bracket, "," or ";", and ":" stays in it
    when a path character follows. REMAINING limits: an unquoted path with a space is cut at the
    space (our messages quote their paths, git quotes its own); a quoted path ends at the next
    quote of its kind, so a path holding both kinds leaks its tail; Windows drive paths are not
    scrubbed; the "//host" part of a URL becomes "<path>"; the 200-character cut may split a
    "<path>" marker."""
    one_line = " ".join(str(exc).split())
    reason = re.sub(r"\x27(?:~[\w.-]*)?/[^\x27]*\x27", "\x27<path>\x27", one_line)
    reason = re.sub(r"\x22(?:~[\w.-]*)?/[^\x22]*\x22", "\x22<path>\x22", reason)
    return re.sub(r"(?<![\w/.~-])(?:~[\w.-]*)?/(?:[^\s\x27\x22`()\[\]{}<>,;:]|:(?=[^\s\x27\x22`()\[\]{}<>,;:]))+", "<path>", reason)[:200]


def exit_on_git_root_error(main_fn: Callable[[], int], name: str) -> int:
    """Run a detector `main_fn`; turn a GitRootError into ONE stderr line + exit code 1.

    TRDD-56FOY1U1: a failing `git worktree list` inside a known repo used to escape the five
    TRDD detectors as a multi-line traceback on the agent-visible stderr. It must be one visible
    line and a non-zero exit (dispatch records error:rc=1 and its 3-strike streak raises
    DETECTOR-FAIL) — never a traceback, and NEVER a fallback root: `_main_checkout_root` is
    lru_cached, so a returned fallback path would be memoised for the whole process lifetime
    and silently point a linked worktree at the wrong LOCAL design root. Any other exception
    propagates unchanged (fail fast). The cause is kept on the one line via
    `git_root_error_reason` (machine paths replaced by <path>, capped at 200 characters;
    janitor#342 item 2); the dispatcher records only the exit code."""
    try:
        return main_fn()
    except GitRootError as exc:
        print(
            f"{name}: git failed resolving the design root ({git_root_error_reason(exc)}); skipped this pass",
            file=sys.stderr,
        )
        return 1


@lru_cache(maxsize=None)
def _main_checkout_root(project_dir: str) -> Path:
    """Resolve `project_dir` to its MAIN git checkout, for the LOCAL design corpus.
    A linked worktree (`git worktree add`) shares one `.git` with its main checkout but
    is itself ephemeral — removed with `git worktree remove` (or a branch cleanup), at
    which point a LOCAL corpus rooted THERE would vanish along with every card in it.
    `git worktree list --porcelain`s FIRST `worktree <path>` line is always the main
    checkout (git guarantees this ordering) — read that line directly, never
    `awk {print $1}` on the plain-text `git worktree list` form, which truncates at the
    first space in a path (routine on macOS with iCloud/Google Drive).
    Outside a git repo the given root stands as-is — nothing to redirect to. INSIDE a
    known git repo, a non-zero `worktree list` exit (or output missing the expected
    line) is a real anomaly, not a reason to silently keep using the (possibly wrong)
    worktree path, so it raises rather than failing open.
    SUBMODULE checkouts (`.git` a FILE pointing at `<super>/.git/modules/<name>`) are a
    MEASURED git quirk, not a free ride: `git worktree list --porcelain` run inside a
    submodule reports that internal GITDIR as the "worktree" path
    (`<super>/.git/modules/<name>`), never the submodules real working-tree root
    (verified empirically — git 2.x on macOS). A path with a literal `.git` segment can
    never be a real working tree, so that shape is detected and recovered with
    `rev-parse --show-toplevel`, which DOES return the submodules own checkout root —
    keeping the LOCAL corpus inside the submodule, never hoisted into the superproject.
    See `test_local_design_root_of_a_submodule_stays_in_the_submodule`.
    `@lru_cache` memoises this per `project_dir` string for the process lifetime — the
    ~19 call sites of `local_design_root()` (dispatch.py, fleet_status.py, several
    per-beat detectors) would otherwise re-spawn `git` subprocesses on every call.

    All three probes below are read-only, so each child gets GIT_OPTIONAL_LOCKS=0
    (janitor#245): `rev-parse`/`worktree list` still WRITE .git/index.lock for an
    optional stat-cache write-back, which can collide with a concurrent writer (e.g.
    a publish.py commit) even though this function never touches the index itself.
    """
    path = Path(project_dir)
    git_env = dict(os.environ)
    git_env["GIT_OPTIONAL_LOCKS"] = "0"
    try:
        probe = subprocess.run(
            [exe("git"), "-C", project_dir, "rev-parse", "--is-inside-work-tree"],
            capture_output=True, text=True, timeout=5, env=git_env,
        )
    except (OSError, subprocess.TimeoutExpired):
        return path  # no git binary, or it hung — fall back to the given root
    if probe.returncode != 0:
        return path  # not a git repo at all — nothing to resolve
    try:
        result = subprocess.run(
            [exe("git"), "-C", project_dir, "worktree", "list", "--porcelain"],
            capture_output=True, text=True, timeout=5, env=git_env,
        )
    except subprocess.TimeoutExpired as exc:
        # janitor#342 item 2: a hung `worktree list` inside a known repo is the same anomaly as a
        # non-zero exit, so it raises the same GitRootError. NEVER return a fallback path here: the
        # lru_cache does not memoise a raised exception but WOULD memoise a returned path for the
        # whole process lifetime (the daemon reaches this), silently pointing a linked worktree at
        # the wrong LOCAL design root. A bare TimeoutExpired also printed a traceback to the agent.
        raise GitRootError(
            f"git worktree list --porcelain timed out after 5s inside known git repo {project_dir!r}"
        ) from exc
    if result.returncode != 0:
        raise GitRootError(
            f"git worktree list --porcelain failed (exit {result.returncode}) inside "
            f"known git repo {project_dir!r}: {result.stderr.strip()}"
        )
    for line in result.stdout.splitlines():
        if line.startswith("worktree "):
            candidate = Path(line[len("worktree "):])
            if ".git" in candidate.parts:
                # The submodule quirk (see docstring): recover the real checkout root.
                try:
                    toplevel = subprocess.run(
                        [exe("git"), "-C", project_dir, "rev-parse", "--show-toplevel"],
                        capture_output=True, text=True, timeout=5, env=git_env,
                    )
                except subprocess.TimeoutExpired as exc:
                    # janitor#396: same rule as `worktree list` above, a hang is a GitRootError, never a fallback path.
                    raise GitRootError(f"git rev-parse --show-toplevel timed out after 5s for {project_dir!r}") from exc
                if toplevel.returncode == 0 and toplevel.stdout.strip():
                    return Path(toplevel.stdout.strip())
                raise GitRootError(
                    f"git worktree list --porcelain reported a gitdir ({str(candidate)!r}) as "
                    f"the worktree for {project_dir!r}, and rev-parse --show-toplevel "
                    "failed to recover the real checkout root"
                )
            return candidate
    raise GitRootError(
        f"git worktree list --porcelain produced no worktree line for {project_dir!r}"
    )


def local_design_root(project_dir: str | None = None) -> Path:
    """`<main_checkout_root>/.claude/local/design` — the LOCAL (machine-private) design root.

    Moved INSIDE the project tree by TRDD-WY198OIP (was `~/.claude/projects/<slug>/design`)
    to match ai-maestro's own pillar resolver and end the split-brain — see the module
    docstring above `LOCAL`/`PROJECT`. Gitignored by the same `.claude/**` pattern every
    consumer project already carries; NOT the wikimem LOCAL memory dir, which is a
    different subsystem and still lives at `memory_scopes.resolve_local_dir_for(...)`.

    Routed through `_main_checkout_root` so a linked git worktree never gets its own
    LOCAL corpus that dies with the branch — see that function's docstring.
    """
    root = _project_root(project_dir)
    return _main_checkout_root(str(root)) / ".claude" / "local" / "design"


def design_roots(project_dir: str | None = None) -> list[tuple[str, Path]]:
    """Every design root that EXISTS, as `(scope, root)`, most-specific first.

    LOCAL before PROJECT, mirroring `memory_scopes.resolve_scope_dirs()`. A root that
    does not exist is simply absent — a project with no local design dir is the norm,
    not an error, and must never be reported as drift.
    """
    out: list[tuple[str, Path]] = []
    local = local_design_root(project_dir)
    if local.is_dir():
        out.append((LOCAL, local))
    proj = project_design_root(project_dir)
    if proj is not None and proj.is_dir():
        out.append((PROJECT, proj))
    return out


def scope_folder(scope: str, folder: str, project_dir: str | None = None) -> Path | None:
    """The concrete dir for one (scope, lifecycle-folder) pair, or None if unresolvable.

    PROJECT + `tasks` is the ONE case that cannot be derived by joining a folder name to
    a root: `CLAUDE_PLUGIN_OPTION_TRDD_PATH` names the tasks dir OUTRIGHT, so with
    `TRDD_PATH=docs/trdds` the design root is `docs/` and joining `tasks` onto it would
    look in `docs/tasks` — a dir that does not exist. Take the override's own path.
    """
    if scope == PROJECT:
        if folder == "tasks":
            return project_tasks_dir(project_dir)
        root = project_design_root(project_dir)
        return None if root is None else root / folder
    return local_design_root(project_dir) / folder


def trdd_files(
    folder: str = "tasks", project_dir: str | None = None
) -> list[tuple[str, Path]]:
    """Every `TRDD-*.md` in `folder` across BOTH scopes, as `(scope, path)`.

    This is what a consumer wants 99% of the time: "all the TRDDs on the board",
    regardless of which scope owns them. Sorted within each scope so output is stable.
    """
    out: list[tuple[str, Path]] = []
    for scope, _root in design_roots(project_dir):
        d = scope_folder(scope, folder, project_dir)
        if d is not None and d.is_dir():
            out.extend((scope, p) for p in sorted(d.glob("TRDD-*.md")))
    return out


def last_commit_epochs(project_dir: Path, *, detector_name: str) -> dict[str, int]:
    """File name -> time of the last commit that touched it, for every PROJECT card in `tasks/`.

    ONE `git log` for the whole board. trdd-drift and trdd-reminder used to start one `git log -1` per card: about 500
    processes per run on this repo, 229 s on a loaded host, which is past the detector time limit (owner order
    2026-12-24). Empty on any git failure, and a card without a commit is absent: the caller falls back to the mtime.
    Keyed by file name, which is unique on a board, so a symlinked project root cannot break the lookup.
    """
    import state  # noqa: PLC0415 - lazy, so that importing this module stays free of it

    tasks = project_tasks_dir(str(project_dir))
    if tasks is None:
        return {}
    proc = state.run_subprocess(
        # combined = a merge counts only when it changed the file against every parent, as `git log -1 -- <file>` does.
        ["git", "-c", "core.quotePath=false", "-C", str(project_dir), "log", "--no-renames", "--diff-merges=combined",
         "--name-only", "--format=%x00%ct", "--", str(tasks)],
        timeout=60,
        detector_name=detector_name,
    )
    if proc is None or proc.returncode != 0:
        return {}
    epochs: dict[str, int] = {}
    epoch = 0
    for line in proc.stdout.split("\n"):
        if line.startswith("\x00"):
            epoch = int(line[1:])
        elif line:
            epochs.setdefault(line.rsplit("/", 1)[-1], epoch)  # newest commit first
    return epochs


def ensure_local_design(project_dir: str | None = None) -> Path:
    """Create the LOCAL design root + its lifecycle + non-task folders. Returns the root.

    Only the TRDD-AUTHORING path calls this. Detectors must NOT: a read-only observer
    that materializes the thing it observes would make every project look like it has
    local design, and would write to disk on every heartbeat. Creates both
    `DESIGN_FOLDERS` (proposals/tasks/archived) and `NON_TASK_FOLDERS`
    (requirements/specs) — the full LOCAL layout, mirroring PROJECT's `design/`.
    """
    root = local_design_root(project_dir)
    for name in (*DESIGN_FOLDERS, *NON_TASK_FOLDERS):
        (root / name).mkdir(parents=True, exist_ok=True)
    # janitor#376: ledger-to-card files cards under .claude/local/design/proposals/. The
    # local_design_root docstring assumes every consumer gitignores `.claude/**`, but nothing
    # checks it, and an untracked card there would block publish.py's clean-tree stage. A
    # folder-level `*` ignores the folder and the .gitignore itself in ANY repo. Never
    # overwrite an existing file; temp file + os.replace so a reader never sees a partial one.
    ignore = root.parent / ".gitignore"
    if not ignore.exists():
        tmp = root.parent / f".gitignore.{os.getpid()}.tmp"
        try:
            tmp.write_text("*\n", encoding="utf-8")
            os.replace(tmp, ignore)
        except OSError:
            tmp.unlink(missing_ok=True)
    return root


# ── Filename id extraction ───────────────────────────────────────────────────
#
# ONE id matcher (TRDD-15ECPBSA consolidated what were briefly two). The modern
# id segment is the full base36 alphabet (UPPER + lower + digits), so an
# UPPERCASE base36 id like `15ECPBSA` is captured verbatim (case preserved). The
# earlier `[0-9a-f]{8}`-only matcher silently DROPPED every uppercase-base36 id
# the current TRDD spec mints, making stale v2 TRDDs invisible to trdd-drift /
# trdd-reminder — so all three TRDD detectors now share this single matcher via
# `extract_uid`.
#   * current spec filename:  TRDD-<YYYYMMDD_HHMMSS±HHMM>-<id8>-<slug>.md
#       → group(1) = the 8-char base36 id (case preserved)
#   * legacy filename:        TRDD-<full-UUID>-<slug>.md
#       → group(2) = the 36-char UUID
#   * bare v1-migrated:       TRDD-<id8>-<slug>.md (no timestamp prefix)
#       → group(3) = the 8-char base36 id (case preserved)
# Anchored to exactly 8 id chars + the mandatory `-<slug>.md`, so a stray
# `TRDD-deadbeef.md` (no slug) does NOT match; the timestamp and UUID branches
# are mutually exclusive (a `_` in the timestamp can't appear in a UUID).
# The bare branch MUST be tried after the legacy UUID branch: a UUID's 9th
# char is also `-` (8-4-4-4-12 grouping), so if bare were tried first it
# would match on just the UUID's first 8 hex chars and mis-capture a legacy
# id (TRDD-JDIJ76SW: peer measured the board count off-by-one because this
# bare shape — the v1-migrated form — wasn't matched at all; adding it
# ordered last keeps the legacy UUID capture correct).
_TRDD_ID_RE = re.compile(
    r"^TRDD-"
    r"(?:"
    r"\d{8}_\d{6}[+-]\d{4}-([0-9A-Za-z]{8})"  # current: <timestamp>-<id8 base36>
    r"|([0-9a-fA-F-]{36})"                     # legacy:  <full-uuid>
    r"|([0-9A-Za-z]{8})"                       # bare:    <id8> (v1-migrated, no timestamp)
    r")"
    r"-.+\.md$"
)


def extract_uid(filename: str) -> str | None:
    """Return a TRDD filename's id (UPPERCASE base36 OR legacy UUID), or None.

    This is the SINGLE id matcher every TRDD detector uses. It accepts the
    modern 8-char UPPERCASE base36 id (`A-Z` + `0-9`) the current TRDD spec uses,
    the legacy lowercase-hex/UUID id, and the bare v1-migrated
    `TRDD-<id8>-<slug>.md` shape (no timestamp prefix), preserving the id's
    case exactly as written so `git log --grep TRDD-<id>` and
    `git tag --contains` can match it. Returns None for a non-TRDD filename.
    """
    m = _TRDD_ID_RE.match(filename)
    if not m:
        return None
    return m.group(1) or m.group(2) or m.group(3)


# ── Frontmatter parsing ──────────────────────────────────────────────────────
#
# The canonical TRDD format (~/.claude/rules/trdd-design-tasks.md) puts the task
# state in YAML frontmatter — `status:` (v1) and/or `column:` (v2) — NOT a
# `**Status:**` markdown body line. We parse the frontmatter first and keep the
# legacy `**Status:**` body line as a fallback for pre-frontmatter TRDDs. All
# matches are anchored MULTILINE within the opening `---` block.
FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", re.DOTALL)
FM_STATUS_RE = re.compile(r"^status:[ \t]*(.+)$", re.MULTILINE)
FM_COLUMN_RE = re.compile(r"^column:[ \t]*(.+)$", re.MULTILINE)
FM_CREATED_RE = re.compile(r"^created:[ \t]*(.+)$", re.MULTILINE)
FM_UPDATED_RE = re.compile(r"^updated:[ \t]*(.+)$", re.MULTILINE)
FM_BLOCKED_BY_RE = re.compile(r"^blocked-by:[ \t]*(.+)$", re.MULTILINE)
# `depends-on:` belongs to the 3-pillars plugin: its tool computes `blocked-by:` and the `blocked` column from it (janitor#471).
FM_DEPENDS_ON_RE = re.compile(r"^depends-on:[ \t]*(.+)$", re.MULTILINE)
FM_IMPL_COMMITS_RE = re.compile(r"^implementation-commits:[ \t]*(.+)$", re.MULTILINE)
# `superseded-by:` — the replacement TRDD(s) a `column: superseded` card names
# (trdd-approval-tiers.md). Read by `_blocked_reason`'s depth-1 chase: a blocker that was
# itself superseded is not "gone", it moved — the dependent's real answer is the replacement's
# column, not a blind "unblockable".
FM_SUPERSEDED_BY_RE = re.compile(r"^superseded-by:[ \t]*(.+)$", re.MULTILINE)
# `npt:` (Necessary Prerequisite Tasks) — a card that must finish these BEFORE `dev` is
# legitimately stalled in `backburner`/`todo` on its own dependency chain, not forgotten
# (trdd-drift narrowing, janitor#189: a card with a stated precondition is not "drift").
FM_NPT_RE = re.compile(r"^npt:[ \t]*(.+)$", re.MULTILINE)
# `unblock-when:` (RTRS704K) — a machine-checkable predicate list that lets `trdd-drift`
# clear `column: blocked` on its own, instead of `blocked-by:` carrying descriptive tokens
# no tool can evaluate (janitor#288). `pre-block-column:` is the column to restore to.
FM_UNBLOCK_WHEN_RE = re.compile(r"^unblock-when:[ \t]*(.+)$", re.MULTILINE)
FM_PRE_BLOCK_COLUMN_RE = re.compile(r"^pre-block-column:[ \t]*(.+)$", re.MULTILINE)
# Legacy `**Status:** ...` markdown body line (pre-frontmatter TRDDs only).
LEGACY_STATUS_RE = re.compile(r"^\*\*Status:\*\*[ \t]*(.+)$", re.MULTILINE)

# Read only the head of the file — frontmatter lives at the very top, and a
# legacy `**Status:**` line sits just under the title. 4 KiB covers both
# without slurping a multi-thousand-line TRDD body.
HEAD_BYTES = 4096

# The reconciliation checks need to see the STATE block + checklist prose, which
# can sit well past the first 4 KiB. A larger budget keeps the full STATE head
# (and its NEXT-ACTION / checklist) in view without slurping a huge body.
RECONCILE_BYTES = 24576

# v2 `column:` values that mean "actively in flight". The WIDE set used by
# trdd-drift (any non-terminal column whose git state could have drifted,
# including the parked ENTRY/DESIGN columns). trdd-reminder deliberately uses a
# NARROWER set (only the WORK columns) — it keeps its own local constant.
ACTIVE_COLUMNS = frozenset(
    {
        "dev", "testing", "backburner", "todo", "dispatch", "ai_review", "human_review",
        # The 3.0.0 additions (widened 2026-08-28, ai-maestro's measured position). Two classes,
        # both belong: `verify_assumptions`/`plan` are ASSIGNEE-active — a card sitting there means
        # a worker stopped, exactly what drift exists to see. `approval`/`design_ai_review`/
        # `design_human_review` wait on an APPROVER, so drift measures approver latency instead —
        # still in scope, because `blocked` is the only licence to sit still and an approval queue
        # carries no `blocked-by:`, so an un-drained one reads as healthy today. The "approvals
        # legitimately wait days" objection is already answered by the shared 14-day threshold
        # (CLAUDE_PLUGIN_OPTION_TRDD_STALENESS_DAYS) plus `review-after:` per card — no second mute.
        "approval", "design_ai_review", "design_human_review", "verify_assumptions", "plan",
    }
)

# The ratified column vocabulary (3-pillars 3.0.0, USER-ratified 2026-08-23): 19 lifecycle +
# 3 exception (universal-kanban), plus the `proposal`/`planned` intake pair and the terminal
# archive values that BRACKET the pipeline — 27 legal `column:` values in total (3P-KAN-20).
# Any other value in a `column:`/`status:` is NOT a pipeline state.
#
# `archived` is deliberately ABSENT: it names the FOLDER a terminal card is moved into, never a
# column — every terminal column archives AS ITSELF (3P-ZON-05). Listing it here would have made
# `column: archived` read as a legitimate pipeline state and hidden a card that lost its real
# terminal value on the way in.
ALL_COLUMNS = frozenset(
    {
        "backburner", "approval", "design", "design_ai_review", "design_human_review",
        "todo", "verify_assumptions", "plan", "dispatch", "dev", "testing", "ai_review",
        "human_review", "complete", "publish", "published", "deploy", "live",
        "live_auditing",
        "blocked", "failed", "superseded",
        "proposal", "planned", "refused", "cancelled", "completed",
    }
)

# The v1 `status:` spellings of a PIPELINE state, and their v2 column. This map is the ONLY
# licence to read anything out of `status:` (3P-TRDD-09, spec 1.3.0).
V1_PIPELINE_STATUS_TO_COLUMN = {
    "not-started": "todo",
    "in-progress": "dev",
    "completed": "complete",
}


def is_pipeline_state_value(value: str) -> bool:
    """True iff `value` names a PIPELINE state — in either the v1 or the v2 spelling.

    THE PREDICATE EVERY `status:` READER MUST GATE ON (3P-TRDD-09). `status:` is a DISTINCT
    field, not a retired alias of `column:`: v1 spelled the pipeline state in it, v2 moved
    THAT ASPECT to `column:`, and the field itself stayed live for other aspects — the
    3-pillars spec documents carry `status: normative` right now.

    So the residue is a VALUE, never the field NAME. Keying on the name is the shape that
    cost ai-maestro a data-loss bug in `trdd-doctor.ts` (issue #135): it treated `status:`
    itself as retired and marked the rule autofixable, so its fixer deleted the line whatever
    it held, or rewrote it into a `column:` with an invented value when no column was present.
    Nothing was lost only because every live value happened to be a pipeline state.

    Centralised deliberately: their linter and fixer each had their own idea of the vocabulary
    and had already drifted, so the fixer repaired cases the report never mentioned — and the
    report is the only thing a human reviews before `--fix`.
    """
    v = norm_state(value)
    return v in V1_PIPELINE_STATUS_TO_COLUMN or v in ALL_COLUMNS


# v2 `column:` values that mean the TRDD is DONE / closed — a TRDD here has
# already shipped (or been abandoned/replaced), so Check 1 must NOT flag it.
# Superset of the "terminal" columns across all three release-via pipelines plus
# the proposal-stage rejection states (refused/cancelled) from the approval-tier
# rule. `complete` is included: a `complete` TRDD has met its requirements and is
# awaiting ship — re-surfacing it as "shipped but open" would be noise.
TERMINAL_COLUMNS = frozenset(
    {"published", "complete", "live", "failed", "superseded", "cancelled", "refused"}
)

# A blocker is "cleared" when it reaches one of these — a strict subset of
# TERMINAL_COLUMNS: a blocker that `failed`/`refused`/`cancelled` is gone (it is
# not going to land), but the load-bearing case the TRDD calls out is a blocker
# that SHIPPED. We treat any terminal blocker as stale, since none of them will
# ever unblock the dependent by completing.
BLOCKER_CLEARED_COLUMNS = TERMINAL_COLUMNS

# Strict subset of TERMINAL_COLUMNS meaning the TRDD actually SHIPPED (DONE), not merely
# closed-without-shipping. `completed` is the archived-bracket spelling some older cards use
# for the same state as `complete`. dispatch.py's `_blocked_reason` classifies a
# `failed`/`refused`/`cancelled`/`superseded` blocker as decision-needed (still a hold, a human
# must look) — only a DONE blocker clears a `blocked-by:` hold (RTRS704K). The
# `unblock-when: trdd:<id> terminal` PREDICATE deliberately keeps the wider `TERMINAL_COLUMNS`
# semantics its rule text documents; a card that wants "shipped" there says so via `blocked-by:`.
DONE_COLUMNS = frozenset({"complete", "completed", "published", "live"})


def norm_state(value: str) -> str:
    """Normalise a status/column token to lowercase kebab-case.

    Maps the legacy title-case body values (`In progress`, `Not started`) onto
    their frontmatter spellings (`in-progress`, `not-started`) by lowercasing
    and collapsing internal whitespace to a single hyphen, so a single
    membership set covers both formats.
    """
    return "-".join(value.strip().rstrip("\r").lower().split())


def parse_trdd_state(path: Path) -> tuple[str, str]:
    """Return (status, column) for a TRDD, both normalised kebab-case or ''.

    Reads the YAML frontmatter `status:`/`column:` keys (the documented
    location), falling back to a legacy `**Status:**` body line when the
    frontmatter has no `status:`. Returns ('', '') on any read error.
    """
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            head = f.read(HEAD_BYTES)
    except (FileNotFoundError, OSError):
        return ("", "")
    return parse_state_text(head)


def parse_state_text(head: str) -> tuple[str, str]:
    """Pure variant of parse_trdd_state over already-read text (the file head)."""
    status = ""
    column = ""
    fm = FRONTMATTER_RE.match(head)
    if fm:
        block = fm.group(1)
        sm = FM_STATUS_RE.search(block)
        if sm:
            status = norm_state(sm.group(1))
        cm = FM_COLUMN_RE.search(block)
        if cm:
            column = norm_state(cm.group(1))

    # Legacy fallback ONLY for a genuine v1 card — i.e. no `status:` key AND no `column:`.
    #
    # The `not column` half is load-bearing (issue #135). LEGACY_STATUS_RE scans the whole
    # head, which includes BODY prose, so on a v2 card whose body happens to contain a
    # `**Status:** …` line — a STATE block, a progress table, a quoted example — this
    # fabricated a v1 status the file does not have. Because the drift gate treats v1 status
    # as authoritative, a `column: complete` card was then reported as
    # `status='not-started'`: a value present nowhere in the file, asserted about a TRDD that
    # §12 forbids editing, so the finding could never be cleared.
    #
    # A card that declares a `column:` IS v2 by construction, and its own column is the only
    # state it has. Body prose must never outrank it.
    if not status and not column:
        lm = LEGACY_STATUS_RE.search(head)
        if lm:
            status = norm_state(lm.group(1))

    return (status, column)


def frontmatter_field(head: str, key: str) -> str:
    """The raw, stripped value of ONE frontmatter `key:` line in the file head, or "".

    Same head and the same `FRONTMATTER_RE` block as `parse_state_text`; it only reads the
    opening `---` block, so a `key:` line in the body can never match. No validation: the
    caller decides what a legal value is (e.g. dispatch's `owner-mandate:` date check).
    """
    fm = FRONTMATTER_RE.match(head)
    if not fm:
        return ""
    m = re.search(rf"^{re.escape(key)}:[ \t]*(.*)$", fm.group(1), re.MULTILINE)
    return m.group(1).strip() if m else ""


# A UTF-8 BOM, spelled as a code point on purpose. A literal BOM in this source
# would itself be invisible to anyone reading it — precisely the fault the
# function below exists to name. Never replace this with the character itself.
BOM = chr(0xFEFF)


def frontmatter_defect(head: str) -> str | None:
    """Why this TRDD's frontmatter is unreadable, or None when it parses.

    `FRONTMATTER_RE` is `\\A`-anchored, so the YAML block MUST open on byte 0.
    A single line above it — a stray `# title`, a leading blank, a UTF-8 BOM —
    makes EVERY machine field invisible at once: `parse_trdd_state` returns
    ('', ''), so the card silently drops off the board and out of every column
    filter, while `grep '^column:'` still finds the line and reports the file as
    healthy. That divergence is why the defect survives: the greppable view and
    the parsed view disagree, and only the parsed view drives the detectors.

    Learned from TRDD-WEBA1RMF (2026-07-26), authored by hand with its `#` title
    above the frontmatter. Nothing in the pipeline noticed until markdownlint
    reported the closing `---` as an MD003 setext heading and blocked a release
    — an incidental style rule catching a structural fault by luck.
    """
    if FRONTMATTER_RE.match(head):
        return None
    if not head.strip():
        return "file is empty"
    first = head.split("\n", 1)[0].rstrip("\r")
    if first.startswith(BOM):
        return "a UTF-8 BOM precedes the frontmatter"
    if first.strip() == "---":
        return "frontmatter opens on line 1 but never closes"
    return f"frontmatter does not open on line 1 (line 1 is {first[:48]!r})"


def repair_frontmatter_prelude(text: str) -> str | None:
    """`text` with meaningless bytes before the frontmatter removed, or None when this
    file is not a case that can be repaired MECHANICALLY (USER decision #12, 2026-08-22).

    The USER's rule is that TRDD/PRRD/SPEC **formatting** errors are always autofixed while
    their **content** is always notify-only, so the whole design problem is drawing that line
    somewhere a machine can be trusted with. It is drawn here at the narrowest possible place:
    this removes a UTF-8 BOM and whitespace-only lines that sit above the opening `---`, and
    NOTHING else. Both are invisible to a reader and carry no assertion, so the repaired file
    says exactly what the original said — which is the entire safety argument, and the reason
    the check below is an equality on the surviving bytes rather than a judgement call.

    Everything else `frontmatter_defect` can report is deliberately left to a human:
      * `file is empty` — nothing to repair.
      * `frontmatter opens on line 1 but never closes` — the fix requires knowing where the
        author meant it to end, and a guess silently re-partitions the file into frontmatter
        and body at a boundary nobody chose.
      * a real line above the block (the TRDD-WEBA1RMF case, a stray `# title`) — that line is
        CONTENT. Deleting it destroys an assertion, and moving it means deciding where it
        belongs. Either way a machine would be answering a question only the author can.

    NOTE FOR THE CALLER: a repair that changes no fact MUST NOT bump `updated:` (TRDD rule §7)
    — the board sorts on that field, so touching it here would silently reorder every card this
    ever fixes. Returning only the repaired text, with no frontmatter rewrite, is what makes
    that impossible rather than merely discouraged.
    """
    if FRONTMATTER_RE.match(text):
        return None  # already well-formed — nothing to do
    stripped = text.lstrip(BOM)
    while True:
        line, sep, rest = stripped.partition("\n")
        if not sep or line.strip():
            break
        stripped = rest
    if stripped == text or not FRONTMATTER_RE.match(stripped):
        # Either there was nothing removable, or removing it did not actually produce a
        # parseable file — in which case the real defect is something else and this is not
        # our case. Never return a partial "improvement": a file that still fails to parse
        # has been rewritten for nothing, and the next reader cannot tell it was touched.
        return None
    return stripped


def frontmatter_defect_for(path: Path) -> str | None:
    """File-reading wrapper around `frontmatter_defect`. None on a read error.

    A file we cannot read is not evidence of a malformed TRDD, so it stays
    silent here rather than emitting a defect the author cannot act on.
    """
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            head = f.read(HEAD_BYTES)
    except (FileNotFoundError, OSError):
        return None
    return frontmatter_defect(head)


# The ISO form the TRDD rule mandates for `created:`/`updated:` — `date +%Y-%m-%dT%H:%M:%S%z`.
# The offset is REQUIRED by that format, which is what makes the comparison below absolute and
# timezone-free: a naive value simply fails to parse and is passed over.
_UPDATED_FMT = "%Y-%m-%dT%H:%M:%S%z"


def future_updated(head: str, now_epoch: int, tolerance_s: int) -> str | None:
    """The raw `updated:` value when it is MORE THAN `tolerance_s` in the future, else None. PURE.

    `updated:` is the field the board sorts on, so a value ahead of the real clock pins its card
    to the top permanently, and it is read as "when was this last measured" — a stamp 77 minutes
    ahead makes every downstream inference from it wrong. Measured 2026-08-16: three cards carried
    HAND-TYPED stamps at +77/+79 minutes, all at round minutes (`:50:00`, `:05:00`), against the
    commits that wrote them. Nothing in the codebase read this field until now, which is precisely
    why nothing validated it.

    FAIL OPEN on anything unparseable — a missing, malformed, or differently-formatted value
    returns None rather than a second finding. `frontmatter_defect` already owns "this frontmatter
    is unreadable"; a date this cannot parse is not evidence the card is wrong, and a detector that
    fires on both would report one defect twice.

    NEVER auto-corrects, and the caller must not either: rewriting the field a check is auditing
    destroys the only evidence that it was wrong.
    """
    m = FM_UPDATED_RE.search(head or "")
    if m is None:
        return None
    raw = m.group(1).strip()
    try:
        stamp = int(datetime.strptime(raw, _UPDATED_FMT).timestamp())
    except (ValueError, OverflowError, OSError):
        return None
    return raw if stamp - now_epoch > tolerance_s else None


# ── TRDD id references in free text ──────────────────────────────────────────
#
# The STATE prose names blocker TRDDs as `TRDD-<id8>` (e.g. "publish BLOCKED on
# TRDD-3b9b2040"). This grabs the bare 8-char id of every such reference so
# Check 4 can ask whether a prose-named blocker is now terminal. Word-boundaried
# so it doesn't bite into a longer token.
_TRDD_REF_RE = re.compile(r"\bTRDD-([0-9A-Za-z]{8})\b")


def extract_trdd_refs(text: str) -> list[str]:
    """Return every `TRDD-<id8>` id referenced in `text` (order-preserving, deduped)."""
    seen: list[str] = []
    for m in _TRDD_REF_RE.finditer(text):
        uid = m.group(1)
        if uid not in seen:
            seen.append(uid)
    return seen


# ── YAML flow-list parsing (blocked-by / implementation-commits) ─────────────

_TRDD_REF_TOKEN_RE = re.compile(r"TRDD-([0-9A-Za-z]{8})")


def parse_flow_list(raw: str) -> list[str]:
    """Parse a YAML flow-style list value into its raw element strings.

    `[a, b, c]` → ['a', 'b', 'c']; `[]`, `null` and `~` → []; a bare scalar `x` → ['x'].
    Quotes and surrounding whitespace are stripped from each element. This is
    the grep-first flow-list the TRDD frontmatter invariants guarantee (one
    field per line, flow-style lists), so a tiny splitter beats a YAML dep.
    """
    s = raw.strip().rstrip("\r")
    # WHY: YAML spells an empty field this way; read as one entry, `depends-on: null` kept a card blocked for good (janitor#471).
    if s in ("null", "Null", "NULL", "~"):
        return []
    if s.startswith("[") and s.endswith("]"):
        s = s[1:-1]
    out: list[str] = []
    for part in s.split(","):
        tok = part.strip().strip("'\"").strip()
        if tok:
            out.append(tok)
    return out


def blocked_by_ids(raw: str) -> list[str]:
    """Extract the blocker TRDD ids from a `blocked-by:` flow-list value.

    Accepts both the `TRDD-<id8>` spelling and a bare id element. Returns the
    8-char ids (case preserved). An empty list value yields [].
    """
    ids: list[str] = []
    for el in parse_flow_list(raw):
        m = _TRDD_REF_TOKEN_RE.search(el)
        if m:
            ids.append(m.group(1))
        elif re.fullmatch(r"[0-9A-Za-z]{8}", el):
            ids.append(el)
    return ids


def superseded_by_ids(head: str) -> list[str]:
    """Extract the replacement TRDD ids from a `superseded-by:` flow-list value in `head`.

    Mirrors `blocked_by_ids`, but reads the field directly off the frontmatter head text
    (searched the same way `_blocked_reason` searches for `blocked-by:` in the caller) rather
    than from a pre-extracted match group — the shape the depth-1 supersession chase needs.
    """
    m = FM_SUPERSEDED_BY_RE.search(head)
    if not m:
        return []
    ids: list[str] = []
    for el in parse_flow_list(m.group(1)):
        rm = _TRDD_REF_TOKEN_RE.search(el)
        if rm:
            ids.append(rm.group(1))
        elif re.fullmatch(r"[0-9A-Za-z]{8}", el):
            ids.append(el)
    return ids


def has_blocked_by_value(head: str) -> bool:
    """True iff the frontmatter declares a NON-EMPTY `blocked-by:`, whatever the elements look like.

    Deliberately NOT `blocked_by_ids`, and the difference is the whole reason this exists: that
    function extracts TRDD-SHAPED ids only, so every non-TRDD blocker this board actually uses —
    `ai-maestro#102`, `publish-of-7ceab3f`, `user-decision-run-the-clear` — parses to an EMPTY
    list and reads as "names no blocker". Measured 2026-08-13: 5 of 9 blocked cards name a
    non-TRDD condition, so any check keyed on the id list fires on a majority of correctly-filled
    cards, which is how a check gets switched off (TRDD-F4IBIDB6).

    A blocker that is not another card is a legitimate, common shape — an upstream issue, a
    pending release, a decision only the user can make. What matters for "is the stall
    EXPLAINED" is that something is named, not that a resolver can chase it.
    """
    fm = FRONTMATTER_RE.match(head)
    if not fm:
        return False
    bm = FM_BLOCKED_BY_RE.search(fm.group(1))
    return bool(bm and parse_flow_list(bm.group(1)))


def has_stated_precondition(head: str) -> bool:
    """True iff `head` declares WHY it is stalled — a non-empty `blocked-by:` or `npt:`.

    trdd-drift narrowing (janitor#189): a `backburner`/`todo` card whose staleness is
    EXPLAINED — it is waiting on another TRDD (`blocked-by:`) or on its own prerequisite
    tasks (`npt:`) — is not "forgotten work", it is correctly parked pending that stated
    condition. A card with neither field populated has no on-file excuse and stays
    drift-eligible: this narrows the false-positive shape (issue #189's 31/32) without
    exempting the whole column, so a genuinely-forgotten backburner card still fires.
    """
    fm = FRONTMATTER_RE.match(head)
    if not fm:
        return False
    block = fm.group(1)
    # ANY non-empty blocked-by value, not just TRDD-shaped ids — via `has_blocked_by_value`,
    # the SSOT for that predicate rather than a third inline copy of it: keying on the id list
    # made `blocked-by: [ai-maestro#102]` read as "no on-file excuse" and left a correctly-parked
    # card drift-eligible, and a predicate re-spelled at three call sites is a defect that only
    # ever gets fixed at two of them.
    if has_blocked_by_value(head):
        return True
    nm = FM_NPT_RE.search(block)
    if nm and parse_flow_list(nm.group(1)):
        return True
    return False


def unblock_when_predicates(head: str) -> list[str]:
    """Extract the raw predicate tokens from an `unblock-when:` flow-list value in `head`.

    Pure text extraction only — evaluating a predicate needs project state (other TRDDs'
    columns, a GitHub issue snapshot, the filesystem) this module has no access to;
    `trdd-drift` owns evaluation. An empty/absent field yields [] — no field, nothing to
    auto-unblock.
    """
    fm = FRONTMATTER_RE.match(head)
    if not fm:
        return []
    m = FM_UNBLOCK_WHEN_RE.search(fm.group(1))
    if not m:
        return []
    return parse_flow_list(m.group(1))


def pre_block_column(head: str) -> str:
    """The `pre-block-column:` value in `head`, or "" when absent — the column to restore to
    when every `unblock-when:` predicate turns true."""
    fm = FRONTMATTER_RE.match(head)
    if not fm:
        return ""
    m = FM_PRE_BLOCK_COLUMN_RE.search(fm.group(1))
    return m.group(1).strip() if m else ""


def impl_commit_shas(raw: str) -> list[str]:
    """Extract commit SHAs from an `implementation-commits:` flow-list value.

    Keeps only hex tokens of length ≥ 7 (short or full SHAs); ignores `null`,
    placeholders, and anything non-hex.
    """
    out: list[str] = []
    for el in parse_flow_list(raw):
        if re.fullmatch(r"[0-9a-fA-F]{7,40}", el):
            out.append(el)
    return out


# ── The parsed record the checks operate on ──────────────────────────────────


@dataclass
class TrddRecord:
    """Everything the four reconciliation checks need, parsed from ONE TRDD.

    Pure data — no I/O. Build via `parse_trdd_record` (reads a file) or
    `parse_record_text` (over already-read text, for unit tests).
    """

    uid: str | None
    column: str
    status: str
    blocked_by: list[str] = field(default_factory=list)
    impl_commits: list[str] = field(default_factory=list)
    # The STATE / body text the prose-based checks scan (Check 2's NEXT-ACTION,
    # Check 3's "blocked" prose, Check 4's prose-named blockers).
    body: str = ""
    # Whether `blocked-by:` carries ANY element — TRDD-shaped or not (`ai-maestro#102`,
    # `publish-of-7ceab3f`). `blocked_by` above holds only the resolvable TRDD ids, so it is
    # empty for the majority of this board's real blockers; Check 6 needs the raw fact.
    declares_blocker: bool = False
    # Frontmatter `created:` date — the last-resort "time in testing" clock (see `testing_age_days`).
    created: date | None = None


def parse_record_text(text: str, *, uid: str | None) -> TrddRecord:
    """Build a TrddRecord from a TRDD's text (frontmatter + body head)."""
    status, column = parse_state_text(text)
    blocked_by: list[str] = []
    impl_commits: list[str] = []
    declares_blocker = False
    created: date | None = None
    fm = FRONTMATTER_RE.match(text)
    body = text
    if fm:
        block = fm.group(1)
        body = text[fm.end():]
        cm = FM_CREATED_RE.search(block)
        created = _first_iso_date(cm.group(1)) if cm else None
        bm = FM_BLOCKED_BY_RE.search(block)
        if bm:
            blocked_by = blocked_by_ids(bm.group(1))
        declares_blocker = bool(bm and parse_flow_list(bm.group(1)))
        im = FM_IMPL_COMMITS_RE.search(block)
        if im:
            impl_commits = impl_commit_shas(im.group(1))
    return TrddRecord(
        uid=uid,
        column=column,
        status=status,
        blocked_by=blocked_by,
        declares_blocker=declares_blocker,
        impl_commits=impl_commits,
        body=body,
        created=created,
    )


def parse_trdd_record(path: Path) -> TrddRecord:
    """Read a TRDD file and build its TrddRecord (uses RECONCILE_BYTES head)."""
    uid = extract_uid(path.name)
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            head = f.read(RECONCILE_BYTES)
    except (FileNotFoundError, OSError):
        return TrddRecord(uid=uid, column="", status="")
    return parse_record_text(head, uid=uid)


# ── The four checks (all PURE) ───────────────────────────────────────────────


def is_terminal_column(column: str) -> bool:
    """True iff `column` is one of the DONE/closed terminal columns."""
    return column in TERMINAL_COLUMNS


def is_done_column(column: str) -> bool:
    """True iff `column` means the TRDD actually SHIPPED — see `DONE_COLUMNS`."""
    return column in DONE_COLUMNS


# Markers in a STATE block that say the latest work is DONE/SHIPPED. A ✅ /
# DONE / SHIPPED / COMPLETE marker on the most-recent STATE status line means
# the NEXT-ACTION is satisfied — so it does NOT count as remaining work.
_DONE_MARKER_RE = re.compile(
    r"(✅|\bDONE\b|\bSHIPPED\b|\bCOMPLETE\b|\bCOMPLETED\b|\bPUBLISHED\b)",
    re.IGNORECASE,
)
# An unchecked `- [ ]` OR PARTIAL `- [~]` task box = remaining in-scope work.
#
# `[~]` is this board's marker for a box whose author judged that NEITHER `[x]` nor `[ ]`
# was honest — work is under way but the criterion is not met (a tally still accumulating,
# a superseded framing). Matching only `[ ]` read such a card as having nothing left, so a
# card carrying one `[~]` and no unchecked box was labelled a CLOSEABLE CANDIDATE. Measured
# on the real board 2026-08-21: TRDD-JEEQCHFG returned False here while its `[~]` prose read
# "Deliberately not ticked … closes only once enough real firings have been classified".
# That is the failure direction this module already treats as the expensive one — a card the
# board calls closeable is a card nobody re-reads.
_UNCHECKED_BOX_RE = re.compile(r"^[ \t]*[-*][ \t]+\[[ ~]\][ \t]", re.MULTILINE)
# A NEXT-ACTION / NEXT STEP line in the STATE block — its presence means the
# author recorded a concrete remaining step. It only counts as "remaining" when
# it is NOT annotated as done.
_NEXT_ACTION_RE = re.compile(r"^.*\bNEXT[ \t-]*ACTION(S)?\b.*$", re.IGNORECASE | re.MULTILINE)
# Prose that asserts a block the frontmatter may not encode (Check 3).
#
# The word must stand on its own as a CURRENT-STATE declaration — not appear
# spliced into a code identifier, script/file name, or path. The original
# letter-only boundary let `block` leak through whenever a code-token connector
# (`- . / _`) glued it to surrounding alnums: `DECOUPLE-BLOCKED` (a greppable
# code-tag), `amp-task-blocked.sh` (a script name), `done/blocked` (a slashed
# token) all fired a spurious prose-frontmatter-mismatch (issue #65 class b). The
# two extra look-arounds reject "block" when an alnum<connector> precedes it
# (mid-identifier left) or a connector<alnum> follows it (mid-identifier /
# filename right) — while still firing on a real sentence-ending "…is blocked."
# (period followed by space/EOL, NOT connector+alnum). Backtick inline-code is
# masked before matching (see `_mask_inline_code`) so a `code sample` mentioning
# block is ignored too. Verified MUST-fire: "BLOCKED on GROUP B", "blocked by the
# migration", "(blocked)", "is blocked."; MUST-NOT: the three code-token cases
# above + `is_blocked_flag`.
_BLOCKED_PROSE_RE = re.compile(
    r"(?<![A-Za-z])"               # original: not glued to a letter on the left
    r"(?<![A-Za-z0-9][-./])"      # NEW: not <alnum><connector>block… (mid-identifier left)
    r"(blocked(?:[ \t]+on| on| by)?|BLOCKED|hostage[ \t]+to|blocked-on)"
    r"(?![A-Za-z])"               # original: not glued to a letter on the right
    r"(?![-_./][A-Za-z0-9])",     # NEW: not block…<connector><alnum> (mid-identifier / filename right)
    re.IGNORECASE,
)

# Backtick-fenced inline-code span: `like this`. Masked to same-length blanks
# before the blocked-prose scan so a "block" inside a `code sample` (a code
# identifier, not a state declaration) cannot trip Check 3 (issue #65 class b).
_INLINE_CODE_RE = re.compile(r"`[^`]*`")


def _mask_inline_code(text: str) -> str:
    """Replace backtick-fenced inline-code spans with same-length spaces.

    Length-preserving (not deletion) so byte offsets of the surrounding prose are
    unchanged. Used by Check 3 so 'block' appearing inside `inline code` (a code
    token quoted as code, never a live block declaration) is not matched.

    The length-preserving property is also what lets Check 4 slice the ORIGINAL
    body at offsets computed on the MASKED body (see `_paragraph_spans`).
    """
    return _INLINE_CODE_RE.sub(lambda m: " " * len(m.group(0)), text)


def _paragraph_spans(text: str) -> list[tuple[int, int]]:
    """`(start, end)` offsets of the blank-line-separated paragraphs in `text`.

    Offsets rather than substrings because the caller matches on the MASKED body
    and extracts ids from the ORIGINAL one; `_mask_inline_code` preserves length,
    so one set of offsets indexes both.
    """
    spans: list[tuple[int, int]] = []
    start: int | None = None
    pos = 0
    for line in text.splitlines(keepends=True):
        if line.strip():
            if start is None:
                start = pos
        elif start is not None:
            spans.append((start, pos))
            start = None
        pos += len(line)
    if start is not None:
        spans.append((start, pos))
    return spans


def check1_shipped_but_open(record: TrddRecord, commit_in_released_tag) -> bool:
    """Check 1 — the keystone. Non-terminal TRDD whose commits are in a released tag.

    `commit_in_released_tag(sha) -> bool` is the injectable membership seam (in
    production: `git tag --contains <sha>` returns ≥1 `v*` tag). The commit set
    is the union of `implementation-commits:` and any SHAs the caller resolved
    by grepping `TRDD-<id8>` in commit subjects (passed in via `record.impl_commits`
    — the detector merges both sources before calling).

    Returns True iff the column is NON-terminal AND at least one of the TRDD's
    commits is contained in a released tag.
    """
    if is_terminal_column(record.column):
        return False
    if not record.impl_commits:
        return False
    return any(commit_in_released_tag(sha) for sha in record.impl_commits)


def check2_has_remaining_work(record: TrddRecord) -> bool:
    """Check 2 — the remaining-work gate that suppresses Check-1 over-claims.

    True iff the TRDD still encodes unfinished in-scope work — ANY of:
      * `column: blocked`;
      * an unchecked `- [ ]` or PARTIAL `- [~]` task box in the body;
      * a NEXT-ACTION line whose OWN text carries no DONE/SHIPPED/✅ marker
        (scoped to the line, so a ✅ on a finished SUB-part can't mask a still-
        pending next action).

    This is what separates "closeable candidate" (Check1 & !remaining) from
    "partially shipped, review" (Check1 & remaining) — the exact distinction
    that prevents the audit over-claim the TRDD was written to stop.
    """
    if record.column == "blocked":
        return True
    if _UNCHECKED_BOX_RE.search(record.body):
        return True
    # Scope the done-marker check to the NEXT-ACTION line(s) THEMSELVES, not the
    # whole body: a ✅ on a finished SUB-part (e.g. "g1 ✅ DONE") must not mask a
    # still-pending NEXT-ACTION ("implement the two residuals", a "USER-GATED"
    # item). The real-board smoke test proved the whole-body check mislabeled
    # standing / partly-done TRDDs as closeable (TRDD-15ECPBSA precision fix).
    #
    # ANY-PENDING, not NONE-DONE (TRDD-N7NZOYAK). This was `not any(done)` — i.e.
    # "remaining only if NONE of these lines is done" — so ONE done-marked
    # next-action line masked every still-pending one, which is the same masking
    # the per-line scoping above was added to stop, just one level down. A STATE
    # block that records progress normally carries both shapes at once, so the
    # trigger is ordinary authoring, and the failure direction is the expensive
    # one: nobody re-reads a card the board has labelled closeable.
    na_lines = [m.group(0) for m in _NEXT_ACTION_RE.finditer(record.body)]
    if any(not _DONE_MARKER_RE.search(ln) for ln in na_lines):
        return True
    return False


def check3_prose_frontmatter_mismatch(record: TrddRecord) -> bool:
    """Check 3 — STATE prose claims a block the machine fields do not encode.

    True iff the body contains blocked/BLOCKED/hostage-to/blocked-on prose, but
    the frontmatter `column != blocked` AND `blocked-by: []` (empty). The human
    prose and the machine state disagree — reconcile one to the other.

    A TERMINAL TRDD is excluded (mirrors Check 4's guard): it is CLOSED, so a
    historical "blocked" mention in its settled STATE is not live board drift.
    The real-board smoke test proved Check 3 was flagging `complete` TRDDs whose
    prose said "blocked on a CPV" (about a long-shipped version) — TRDD-15ECPBSA.
    """
    if is_terminal_column(record.column):
        return False
    if record.column == "blocked":
        return False
    if record.blocked_by:
        return False
    # Mask inline-code before the scan so 'block' inside `code`/code-tags/script
    # names is not read as a live block declaration (issue #65 class b).
    #
    # SCOPE (janitor#332 / TRDD-8BNV75TV): 8 of 10 flags on the real board were false because
    # the word was matched ANYWHERE in the body — it described other cards, past transitions
    # in the append-only `## Approval log`, a count of cards, or the card's own subject. Only
    # a declaration about THIS card counts, so scan the STATE head block alone; a card with
    # no STATE block falls back to the body minus its Approval log (never silent).
    scope = extract_state_block(record.body) or _APPROVAL_LOG_RE.sub("", record.body)
    return any(
        _declares_own_block(line, record.uid)
        for line in _mask_inline_code(scope).splitlines()
    )


_ISO_DATE_RE = re.compile(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)")  # not \b: it must also match "2026-08-08T10:…"


def _iso_dates(text: str) -> list[date]:
    """Every valid `YYYY-MM-DD` in `text`; an impossible date (2026-13-45) is skipped."""
    out: list[date] = []
    for m in _ISO_DATE_RE.finditer(text):
        try:
            out.append(date.fromisoformat(m.group(1)))
        except ValueError:
            continue
    return out


def _first_iso_date(text: str) -> date | None:
    dates = _iso_dates(text)
    return dates[0] if dates else None


# `## Approval log` section: up to the next top-level heading or EOF. Append-only history of
# past transitions ("column -> blocked by …"), never a statement of the card's current state.
_APPROVAL_LOG_RE = re.compile(r"^##[ \t]+Approval log\b.*?(?=^##[ \t]+\S|\Z)", re.MULTILINE | re.DOTALL)
# What may sit right before the word to make it history or a tally, not a live declaration.
_BLOCKED_NOT_LIVE_BEFORE_RE = re.compile(
    r"(?:\b\d+|\bwas|\bwere|\bhad been|\bfirst|\bonce|->|→|=>)[ \t]*$", re.IGNORECASE
)


# What may sit between a card id and "blocked" for that id to be the subject of the word.
_SUBJECT_TAIL_RE = re.compile(
    r"[`)\]]*[ \t:,-]*\(?[ \t]*(?:(?:is|are|was|were|stays?|remains?|still|currently|now|also)[ \t]+)*$",
    re.IGNORECASE,
)


def _declares_own_block(line: str, own_uid: str | None) -> bool:
    """True iff `line` has a blocked-prose match that is a live declaration about THIS card.

    A match is skipped when ANOTHER card id precedes it on the line (that card is the subject
    of "blocked"; an id AFTER the match is the blocker, so "this card is blocked on
    TRDD-XXXXXXXX" stays a true positive), or when it is a count ("11 blocked") or past tense
    ("was blocked", "column -> blocked").
    """
    for m in _BLOCKED_PROSE_RE.finditer(line):
        before = line[: m.start()]
        # Skip only when ANOTHER card is the SUBJECT of "blocked" - the nearest id directly
        # precedes it ("TRDD-X is blocked", "TRDD-X (blocked"). Round 2, janitor#332: skipping on
        # ANY earlier id hid "Unblocked by TRDD-A; this card is still blocked on TRDD-B".
        refs = list(_TRDD_REF_RE.finditer(before))
        if (
            refs
            and refs[-1].group(1).upper() != (own_uid or "").upper()
            and _SUBJECT_TAIL_RE.match(before[refs[-1].end():])
        ):
            continue
        if _BLOCKED_NOT_LIVE_BEFORE_RE.search(before):
            continue
        return True
    return False


def check4_stale_blockers(record: TrddRecord, column_of) -> list[str]:
    """Check 4 — blockers (frontmatter OR prose-named) that are now terminal.

    `column_of(uid) -> str` resolves another TRDD's current column (in
    production: parsed from that TRDD's file; '' when unknown). Returns the list
    of blocker ids whose column is now terminal (shipped/cleared) — "blocker
    cleared; re-evaluate / unblock". Only meaningful when the TRDD itself is not
    yet terminal.
    """
    if is_terminal_column(record.column):
        return []
    candidates: list[str] = list(record.blocked_by)
    # Prose-named blockers count only when the TRDD prose actually says blocked
    # (inline-code masked, so a code-tag like `DECOUPLE-BLOCKED` doesn't qualify —
    # issue #65 class b; the same discrimination Check 3 uses).
    #
    # SCOPED TO THE PARAGRAPH, not the whole body (TRDD-FR4NS7I4). The two
    # conditions used to be asked independently of the entire body — "does the
    # prose say blocked ANYWHERE" and "is an id mentioned ANYWHERE" — so on a card
    # that IS legitimately held, every id it cited became one of its blockers.
    # Measured on the live corpus: 52 prose-named candidates -> 23, with the two
    # open held cards going to zero (TRDD-2C8XFOW9 4 -> 0, TRDD-AM8JD9SG 8 -> 0)
    # while the corpus's true positive survives (TRDD-3XS3PDCF -> ab232dbd).
    #
    # A paragraph, NOT a line: that true positive wraps — "stays BLOCKED … see
    # TRDD-xxxx" spans two lines — which is the ordinary shape of a real blocker
    # declaration, so a same-line rule would have dropped the one case the
    # widening exists for.
    masked = _mask_inline_code(record.body)
    if _BLOCKED_PROSE_RE.search(masked):
        spans = _paragraph_spans(masked)
        for i, (lo, hi) in enumerate(spans):
            if not _BLOCKED_PROSE_RE.search(masked[lo:hi]):
                continue
            # Match on the masked slice, read ids from the ORIGINAL one: masking is
            # length-preserving, so the same offsets index both.
            ids_here = [
                uid for uid in extract_trdd_refs(record.body[lo:hi]) if uid != record.uid
            ]
            # ADJACENT-LIST fallback (2026-08-02 review finding): "blocked by the
            # following:" with the ids as a LIST in the NEXT paragraph is an
            # ordinary declaration shape the paragraph scoping dropped entirely.
            # Gated THREE ways so the measured FP wins of the scoping (52→23; the
            # held cards' scattered reuse citations) stay excluded: the blocked
            # paragraph names no ids itself, only the single immediately-following
            # paragraph is read, and — the discriminator — the blocked paragraph
            # must END WITH THE ANNOUNCING COLON. A prose sentence ("BLOCKED on an
            # upstream answer.") ends with a period and never takes the fallback;
            # only a declaration that syntactically promises a list does.
            if not ids_here and masked[lo:hi].rstrip().endswith(":") and i + 1 < len(spans):
                nlo, nhi = spans[i + 1]
                ids_here = [
                    uid
                    for uid in extract_trdd_refs(record.body[nlo:nhi])
                    if uid != record.uid
                ]
            for uid in ids_here:
                if uid not in candidates:
                    candidates.append(uid)
    stale: list[str] = []
    for uid in candidates:
        if column_of(uid) in BLOCKER_CLEARED_COLUMNS:
            stale.append(uid)
    return stale


# ── Check 5 — STATE block cites a symbol the tree no longer has ─────────────
#
# STATE header per trdd-design-tasks.md rule 10: '## ⏵ STATE — READ THIS FIRST
# ON RESUME ...'. The ⏵ is optional in the match (some authored TRDDs predate the
# glyph convention or lose it to encoding) — the load-bearing anchor is
# 'STATE' immediately after a top-level '##' heading.
_STATE_HEADER_RE = re.compile(r"^##[ \t]+\S*[ \t]*STATE\b.*$", re.MULTILINE)
# Any top-level '## ' heading — used to find where the STATE block ENDS (the
# next top-level heading after the STATE header itself, or EOF).
_TOP_HEADING_RE = re.compile(r"^##[ \t]+\S", re.MULTILINE)
# A backtick-fenced token that is EXACTLY identifier-shaped: starts with a
# letter/underscore, then 4+ more letters/digits/underscores (min length 5, per
# the TRDD spec) — no dots, slashes, or spaces, so a file path (`scripts/x.py`)
# or a quoted prose phrase (`the old behavior`) never matches. The backticks
# must wrap the token EXACTLY (no trailing junk) so `foo()` or `foo.bar` are
# rejected outright rather than partially matched.
_BACKTICK_TOKEN_RE = re.compile(r"`([A-Za-z_][A-Za-z0-9_]{4,})`")

# A deletion verb that, on the SAME LINE as a cited token, means the card is
# RECORDING the death rather than relying on the symbol still existing
# (TRDD-Q4AMWYCY). Deliberately narrow (the exact vocabulary the spec named) —
# widening this risks swallowing a genuine "should be removed" instruction.
# An imperative deletion verb BEFORE the token in its sentence ("delete `x` once the removed caller
# is gone") makes the sentence a pending instruction, not an obituary, even though it also carries
# a past-tense obituary word. `\b` keeps past tenses ("deleted") from matching. janitor#332 follow-up.
# `drop(?!-)`: `\b` treats "-" as a boundary, so "drop-in replacement" (an adjective inside an
# obituary sentence) matched as the imperative `drop` and re-fired the finding (janitor#332).
_IMPERATIVE_BEFORE_TOKEN_RE = re.compile(r"\b(?:delete|remove|drop(?!-)|rename|retire|kill)\b", re.IGNORECASE)
_OBITUARY_VERB_RE = re.compile(
    # `zero hits` (janitor#332): "X return zero hits under scripts/" is how a card records a
    # verified deletion; TRDD-AR9IUGIJ's obituary used it and re-fired every week.
    r"\b(?:deleted|removed|retired|gutted|gone)\b|no longer exists?|\bzero\s+hits\b",
    re.IGNORECASE,
)
# A commit SHA (7-40 hex chars) on the token's own line — citing the commit
# that removed a symbol is, by construction, already "done the homework".
#
# TWO narrowings, both measured, because a bare `\b[0-9a-f]{7,40}\b` swallows far
# more than commits and every false hit SILENCES a real dead-symbol finding:
#   * LEGACY TRDD IDS ARE 8 HEX CHARS. `TRDD-32acd15f`, `TRDD-dfc0959a` and their
#     kin appear on ordinary STATE-block lines all over this board, so the bare
#     pattern classified any line citing one as an "obituary" and dropped its
#     citations. TRDD citations are therefore stripped from the line first.
#   * A run that is ALL LETTERS is an English word, not a SHA (`acceded`,
#     `defaced`, `effaced` are all a-f only); a run that is ALL DIGITS is a
#     number or a date. Requiring at least one of each keeps real SHAs and drops
#     both classes.
_TRDD_CITATION_RE = re.compile(r"\bTRDD-[0-9A-Za-z]{8}\b", re.IGNORECASE)
_COMMIT_SHA_RE = re.compile(
    r"\b(?=[0-9a-f]*[0-9])(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b", re.IGNORECASE
)


@dataclass
class DeadSymbolCitation:
    """One backtick-quoted token in a STATE block that the tree no longer has.

    `severity` is `'high'` when the citation sits inside the STATE block's
    NEXT-ACTION paragraph (it blocks the card), `'low'` otherwise (it only
    misleads — e.g. a worked-example illustration).
    """

    token: str
    severity: str


def extract_state_block(body: str) -> str:
    """Return the TRDD's `## ⏵ STATE` block substring of `body`, or `""` if absent.

    Runs from just after the STATE header line to the next top-level `## `
    heading (or EOF) — i.e. the whole STATE section, NEXT-ACTION included.
    """
    m = _STATE_HEADER_RE.search(body)
    if not m:
        return ""
    start = m.end()
    nxt = _TOP_HEADING_RE.search(body, start)
    end = nxt.start() if nxt else len(body)
    return body[start:end]


# A sentence boundary: terminal punctuation before whitespace/end, a blank line, or the newline
# that precedes a list bullet (a bullet is its own unit even without a full stop).
_SENTENCE_BOUNDARY_RE = re.compile(
    r"[.!?](?=\s|$)|\n[ \t]*\n|\n(?=[ \t]*(?:[-*+]|\d+[.)])[ \t])"
)


def _sentence_span(text: str, pos: int) -> tuple[int, int]:
    """The `(start, end)` offsets of the sentence in `text` that contains `pos`.

    Used to check a citation for an obituary marker SENTENCE-scoped (janitor#332): a
    hard-wrapped obituary sentence is one statement, so its deletion verb / SHA on line 3
    must exempt a token on line 1. It is still NOT paragraph-scoped (TRDD-Q4AMWYCY): a
    genuine stale NEXT ACTION in a separate sentence under an unrelated obituary must fire.
    """
    lo, hi = 0, len(text)
    for m in _SENTENCE_BOUNDARY_RE.finditer(text):
        if m.end() <= pos:
            lo = m.end()
        elif m.start() >= pos:
            hi = m.start()
            break
    return (lo, hi)


def _is_obituary_line(line: str) -> bool:
    """True iff `line` already RECORDS a deletion rather than citing live code.

    A deletion verb (`deleted`, `removed`, `retired`, `gutted`, `gone`, "no
    longer exists") or a commit SHA (7-40 hex chars) on the token's own line
    means the card has already done the finding's job — repeating "cites an
    absent symbol" is noise, not signal (TRDD-Q4AMWYCY).

    TRDD citations are stripped before the SHA probe: a legacy id8 IS 8 hex
    chars, so a line that merely cites `TRDD-32acd15f` is not an obituary and
    must not silence the citations that share it (see `_COMMIT_SHA_RE`).
    """
    if _OBITUARY_VERB_RE.search(line):
        return True
    return _COMMIT_SHA_RE.search(_TRDD_CITATION_RE.sub(" ", line)) is not None


# A markdown list marker plus its indent. NO `^` anchor: these are matched with
# `.match(text, pos)`, which already anchors at `pos`, whereas a `^` in a pattern
# compiled without re.MULTILINE would only ever match at offset 0 and silently
# report every line as a non-bullet.
_BULLET_RE = re.compile(r"([ \t]*)(?:[-*+]|\d+[.)])[ \t]+")


def _bullet_span(text: str, lo: int, hi: int, pos: int) -> tuple[int, int] | None:
    """Narrow `(lo, hi)` to the single markdown bullet containing `pos`.

    None when `pos` is not inside a bullet — the caller then keeps the paragraph
    span, so non-list prose behaves exactly as before.
    """
    starts: list[int] = []
    p = lo
    for line in text[lo:hi].splitlines(keepends=True):
        starts.append(p)
        p += len(line)
    if not starts:
        return None

    idx = 0
    for i, s in enumerate(starts):
        if s > pos:
            break
        idx = i

    # The bullet `pos` belongs to is the nearest marker at or above its line: a
    # continuation line carries no marker of its own.
    bullet = indent = None
    for i in range(idx, -1, -1):
        m = _BULLET_RE.match(text, starts[i], hi)
        if m:
            bullet, indent = i, len(m.group(1))
            break
    if bullet is None or indent is None:
        return None

    end = hi
    for i in range(bullet + 1, len(starts)):
        m = _BULLET_RE.match(text, starts[i], hi)
        if m and len(m.group(1)) <= indent:
            end = starts[i]  # a sibling or shallower bullet ends this one
            break
    return (starts[bullet], end)


def _next_action_span(state_block: str) -> tuple[int, int] | None:
    """The span (within `state_block`) that carries a NEXT-ACTION line.

    Scoped to the NEXT-ACTION **bullet** when the block is a markdown list, and to
    its blank-line paragraph otherwise, so a token cited in the SAME place as
    "NEXT ACTION" — not merely anywhere in the STATE block — earns the higher
    severity. Returns None when the STATE block names no NEXT-ACTION line at all.

    The bullet step is load-bearing, not a refinement. Paragraph scope alone
    (Check 4's rule, inherited here) means blank-line-separated — but a STATE
    block is written as a TIGHT bullet list, so the whole block is one paragraph.
    Measured on TRDD-GZXTSJSR: the span came back `(2, 3248)` of a 3249-char
    block, i.e. everything. Every dead symbol anywhere in such a block was graded
    `high`, and the `high`/`low` split this function exists to draw silently
    became a property of whether the author left blank lines between bullets
    rather than of where the symbol actually sits.
    """
    m = _NEXT_ACTION_RE.search(state_block)
    if not m:
        return None
    for lo, hi in _paragraph_spans(state_block):
        if lo <= m.start() < hi:
            return _bullet_span(state_block, lo, hi, m.start()) or (lo, hi)
    return None


def candidate_dead_symbol_tokens(record: TrddRecord) -> set[str]:
    """Every backtick-quoted, identifier-shaped token Check 5 WOULD examine for `record`.

    A superset of what `check5_dead_symbol_citations` ultimately scores (it skips no
    obituary-line filtering here — a few extra harmless tokens in the caller's
    presence-check batch cost nothing) so the detector can collect every candidate
    token across the WHOLE board first and resolve "present at HEAD?" for all of them
    in ONE batched git call, instead of one `git grep` per token per record (measured
    ~2985 unique tokens on this board — the CI 60s-cap killer, TRDD-TWF7DXXR).
    """
    if is_terminal_column(record.column):
        return set()
    state_block = extract_state_block(record.body)
    if not state_block:
        return set()
    return {m.group(1) for m in _BACKTICK_TOKEN_RE.finditer(state_block)}


def check5_dead_symbol_citations(record: TrddRecord, token_is_dead) -> list[DeadSymbolCitation]:
    """Check 5 — a STATE block cites a code symbol the tree no longer has (TRDD-FDV1RQEB).

    `token_is_dead(token) -> bool` is the injectable git seam (in production: the
    token is ABSENT from `scripts/`+`tests/` at HEAD, AND was found once via
    `git log -S<token>` — i.e. deleted, not a typo or an external name; see the
    detector for the real implementation). Only backtick-quoted, identifier-shaped
    tokens (`[A-Za-z_][A-Za-z0-9_]{4,}` — no dots/slashes/spaces, so a path or a
    prose phrase never qualifies) inside the TRDD's own STATE block are considered;
    a TRDD with no STATE block yields nothing.

    Severity depends on WHERE the token sits (the prototype's refinement, measured
    2026-08-12): a dead symbol inside the STATE block's NEXT-ACTION paragraph
    blocks the card outright (`high`) — a dead symbol elsewhere in the STATE block
    (e.g. a worked-example illustration) only misleads (`low`). A token cited more
    than once takes the HIGHEST severity of any of its occurrences.

    An occurrence whose OWN SENTENCE is an obituary — it already names a deletion
    verb or a commit SHA — is excluded entirely (TRDD-Q4AMWYCY, widened from
    line to sentence by janitor#332): the card has already said the thing this
    check exists to tell it, so counting that occurrence would only produce
    dismissible noise. This is sentence-scoped, not paragraph-scoped, on
    purpose: a genuine stale NEXT ACTION a few lines below an unrelated
    obituary must still fire. A token with SOME genuine (non-
    obituary) occurrence still fires normally on those occurrences.

    Returns [] for a terminal TRDD (mirrors every other check's terminal guard) or
    a TRDD whose body carries no STATE block at all.
    """
    if is_terminal_column(record.column):
        return []
    state_block = extract_state_block(record.body)
    if not state_block:
        return []
    na_span = _next_action_span(state_block)

    order: list[str] = []
    in_next_action: dict[str, bool] = {}
    for m in _BACKTICK_TOKEN_RE.finditer(state_block):
        token = m.group(1)
        sent_lo, sent_hi = _sentence_span(state_block, m.start())
        if _is_obituary_line(state_block[sent_lo:sent_hi]) and not _IMPERATIVE_BEFORE_TOKEN_RE.search(
            state_block[sent_lo : m.start()]
        ):
            continue
        hit_in_na = bool(na_span and na_span[0] <= m.start() < na_span[1])
        if token not in in_next_action:
            order.append(token)
            in_next_action[token] = hit_in_na
        elif hit_in_na:
            in_next_action[token] = True

    findings: list[DeadSymbolCitation] = []
    for token in order:
        if not token_is_dead(token):
            continue
        findings.append(
            DeadSymbolCitation(
                token=token,
                severity="high" if in_next_action[token] else "low",
            )
        )
    return findings


# ── Verdict orchestration ────────────────────────────────────────────────────


@dataclass
class ReconcileVerdict:
    """The reconciliation outcome for ONE TRDD — which checks fired + the label.

    `label` is one of: 'closeable-candidate', 'partially-shipped-review',
    'prose-frontmatter-mismatch', 'stale-blocker', 'blocked-without-blocker',
    'shipped-unreleased-review', or '' when nothing fired. A TRDD can fire
    multiple checks; `label` is the single most-actionable one, but `fired`
    lists them all and the evidence fields carry the details.
    """

    uid: str | None
    column: str
    label: str
    fired: list[str] = field(default_factory=list)
    shipped: bool = False
    has_remaining: bool = False
    prose_mismatch: bool = False
    stale_blockers: list[str] = field(default_factory=list)
    # Check 6: `column: blocked` naming no blocker at all.
    unnamed_blocker: bool = False
    # Check 7: a WORK column claiming activity nobody is providing (TRDD-F4IBIDB6).
    idle_work: bool = False
    # Which of the TRDD's commits were found in a released tag (evidence).
    shipped_commits: list[str] = field(default_factory=list)
    # Check 8: commits reachable from HEAD but not (yet) in ANY released tag — the
    # lower-confidence rung Check 1 goes blind to between releases (TRDD-4ZSYW21E).
    shipped_unreleased: bool = False
    # Which of the TRDD's commits are reachable from HEAD but untagged (evidence).
    unreleased_commits: list[str] = field(default_factory=list)

    @property
    def fires(self) -> bool:
        return bool(self.fired)


#: The columns that assert work is happening RIGHT NOW. `todo`/`backburner` assert only that
#: something is queued, and the terminal columns assert nothing ongoing at all — so idleness is
#: a lie in exactly these three and nowhere else.
WORK_COLUMNS = frozenset({"dev", "testing", "ai_review"})

#: Days a WORK card may go untouched before its column is calling itself a liar. Generous on
#: purpose: check 7's one fatal failure mode is firing on a card somebody IS working, because
#: that is what gets a board detector switched off wholesale.
DEFAULT_WORK_IDLE_DAYS = 3.0


def check7_work_column_without_work(
    record: TrddRecord,
    *,
    idle_days: float | None,
    threshold_days: float = DEFAULT_WORK_IDLE_DAYS,
) -> bool:
    """Check 7 — a WORK column claiming activity nobody is providing (TRDD-F4IBIDB6).

    `dev`/`testing`/`ai_review` assert that someone is working the card RIGHT NOW. When that is
    false the board's most-populated columns become its least honest ones, and the stall is
    invisible from the only view anyone consults — worse than an unstarted card, which at least
    does not claim to be handled. Measured on ai-maestro 2026-08-01: 37 cards in `dev`, exactly
    one touched that day.

    `idle_days` is INJECTED rather than derived here, like check 1's `commit_in_released_tag` and
    check 4's `column_of`: the freshest touch is an I/O question (frontmatter `updated:` vs the
    file's real mtime) and this layer stays pure and testable at a threshold.

    `None` ⇒ FALSE. An unknown age is not evidence of a stall, and inventing one would fire on
    exactly the cards whose metadata is hardest to read.

    Distinct from `trdd-drift`, which reports IDLENESS (age) on any card. This reports a
    contradicted CLAIM, which is why it is scoped to the three columns that make one.
    """
    if record.column not in WORK_COLUMNS:
        return False
    if idle_days is None:
        return False
    return idle_days >= threshold_days


def check6_blocked_without_blocker(record: TrddRecord) -> bool:
    """Check 6 — `column: blocked` while naming NO blocker (TRDD-F4IBIDB6).

    `blocked` is the board's one licence to sit still, and the pipeline rule states the price of
    it: the claim must be TRUE — a non-empty `blocked-by:` naming something that is itself still
    open. A blocked card that names nothing is indistinguishable from an abandoned one, and it is
    worse than an unstarted card, because the column asserts that the stall is understood.

    Exact, and needs no threshold — which is why it ships ahead of the staleness half of that
    card. Measured on this corpus 2026-08-13: 2 of 9 blocked cards failed it, one of them written
    an hour earlier by the session that then had to notice it by hand.

    Prose is deliberately NOT consulted. Check 3 already reads prose-declared blocks, and a card
    whose BODY explains the hold while its frontmatter stays empty is exactly the case this
    exists to surface: the board is greppable, the prose is not.
    """
    if is_terminal_column(record.column):
        return False
    return norm_state(record.column) == "blocked" and not record.declares_blocker


def check8_shipped_unreleased(record: TrddRecord, commit_at_head) -> bool:
    """Check 8 — lower-confidence rung: commits at HEAD, no released tag yet (TRDD-4ZSYW21E).

    Check 1 requires a commit to be CONTAINED IN A RELEASED TAG — necessary so the check does
    not fire on a card that is legitimately mid-flight (it has commits at HEAD by construction).
    Between releases that keystone goes BLIND to every card whose work already landed but hasn't
    been tagged yet — measured on this repo 2026-08-13: 136 commits since the last tag, and four
    shipped-but-open cards found only by hand that night, none by the detector. A publish freeze
    is exactly when shipped-but-open cards pile up fastest, which is exactly when Check 1 goes
    quiet — the correlation that makes this worth a second rung rather than a wider Check 1.

    `commit_at_head(sha) -> bool` is the injectable membership seam (in production:
    `git merge-base --is-ancestor <sha> HEAD`) — broader than `commit_in_released_tag`, so it is
    true of every tagged commit too. `reconcile()` only evaluates this check when Check 1 did
    NOT already fire, so a tagged card still reports Check 1's stronger verdict — this rung only
    ever surfaces the untagged residue.

    Same remaining-work gate as Check 1 (`check2_has_remaining_work`): a card that still has
    open in-scope work stays silent. That gate is what stops this firing on every ordinary card
    mid-flight in `dev` — the exact false-positive storm the tag requirement exists to prevent
    (F4IBIDB6).

    Returns True iff the column is NON-terminal, at least one of the TRDD's commits is reachable
    from HEAD, and the TRDD has no remaining in-scope work.
    """
    if is_terminal_column(record.column):
        return False
    if not record.impl_commits:
        return False
    if not any(commit_at_head(sha) for sha in record.impl_commits):
        return False
    return not check2_has_remaining_work(record)


def _commit_never_at_head(sha: str) -> bool:  # noqa: ARG001 - fixed seam signature
    """Default `commit_at_head` seam when the caller supplies none: never fires Check 8.

    Keeps every pre-existing `reconcile()` call site (production and tests) that predates Check 8
    behaviourally UNCHANGED — Check 8 simply stays silent rather than raising a TypeError over a
    missing argument.
    """
    return False


#: A `testing` card whose STATE names a pending live event is "correctly waiting" only while a
#: dated field check is this fresh. Two weeks: a weekly detector sees at least one fresh check
#: per wait, and a check older than that no longer shows anyone is still looking.
FIELD_CHECK_FRESH_DAYS = 14

#: Hard ceiling on time in `testing`. Dated field-check notes silence the closeable flag, so
#: without a ceiling a card could be kept quiet forever by appending a note every two weeks;
#: past this it is flagged "waiting too long - decide" whatever the notes say.
MAX_TESTING_DAYS = 40

_LIVE_EVENT_RE = re.compile(
    r"\b(?:live|field|real)\b[^\n]{0,60}\b(?:event|observation|observe[ds]?|firing)\b"
    r"|\bwaiting[ \t]+(?:on|for)\b[^\n]{0,40}\b(?:live|field|real)\b"
    # The phrasings the real board's testing cards use for a still-pending closing event.
    r"|\bremaining[ \t]+event\b|\bnamed[ \t]+(?:live[ \t]+)?event\b",
    re.IGNORECASE,
)
_FIELD_CHECK_LINE_RE = re.compile(r"^.*\bfield[ \t-]check\b.*$", re.IGNORECASE | re.MULTILINE)
_MOVED_TO_TESTING_RE = re.compile(r"^.*(?:->|→)[ \t]*testing\b.*$", re.IGNORECASE | re.MULTILINE)


def testing_age_days(record: TrddRecord, today: date) -> int | None:
    """Days the card has been in `testing`, or None when unknowable.

    Best available clock: the newest dated `column -> testing` line of the `## Approval log`
    (the real move); failing that the frontmatter `created:` date. NOT `updated:` (round 2,
    janitor#332): any edit resets it, so a weekly note kept every card under the ceiling forever.
    `created:` can only overstate the age, which flags more cards - the safe side for a ceiling.
    """
    log = _APPROVAL_LOG_RE.search(record.body)
    moves = _iso_dates(" ".join(_MOVED_TO_TESTING_RE.findall(log.group(0)))) if log else []
    since = max(moves) if moves else record.created
    return (today - since).days if since else None


def waiting_on_live_event(record: TrddRecord, today: date) -> bool:
    """True iff a `testing` card's STATE names a pending live event AND records a fresh field check."""
    if record.column != "testing":
        return False
    state = extract_state_block(record.body)
    if not _LIVE_EVENT_RE.search(state):
        return False
    return any(
        (today - d).days <= FIELD_CHECK_FRESH_DAYS
        for line in _FIELD_CHECK_LINE_RE.findall(state)
        for d in _iso_dates(line)
    )


def reconcile(
    record: TrddRecord,
    commit_in_released_tag,
    column_of,
    *,
    idle_days: float | None = None,
    work_idle_threshold_days: float = DEFAULT_WORK_IDLE_DAYS,
    commit_at_head=None,
    today: date | None = None,
) -> ReconcileVerdict:
    """Run every check on one record; return the consolidated verdict.

    `commit_in_released_tag(sha) -> bool` and `column_of(uid) -> str` are the
    two mandatory injectable seams (git-backed in production, fakes in tests).
    `commit_at_head(sha) -> bool` is OPTIONAL (default: never-fires — see
    `_commit_never_at_head`) so every call site written before Check 8 existed
    keeps behaving exactly as before. The label precedence is: shipped+remaining
    (partially-shipped-review) and shipped+clean (closeable-candidate) are the
    keystone outcomes, evaluated first; the prose-mismatch, stale-blocker,
    unnamed-blocker and idle-work checks are independent signals that surface
    next; Check 8 (shipped-unreleased-review) is evaluated LAST and only when
    Check 1 did NOT fire — it is deliberately the lowest-confidence signal (an
    untagged commit is weaker evidence than every other check here), so it never
    buries a stronger signal out of the single `label`, and it only ever becomes
    `label` when nothing else fired.
    """
    # AUTHORITATIVE terminal guard (issue #65 class a): a TRDD in a terminal
    # column (published/complete/live/failed/superseded/cancelled/refused) is
    # DONE — its body is frozen by the TRDD rules and it is NEVER a board-drift
    # candidate. The four checks each carry their own terminal guard, but this
    # single early-return is the SINGLE SOURCE OF TRUTH so a future check added
    # without that guard can't leak a terminal TRDD into the report. Do NOT
    # remove: it is what keeps `published`/`complete` TRDDs (whose settled STATE
    # often mentions a historical block) off the candidate board.
    if is_terminal_column(record.column):
        return ReconcileVerdict(uid=record.uid, column=record.column, label="")

    shipped = check1_shipped_but_open(record, commit_in_released_tag)
    shipped_commits = (
        [sha for sha in record.impl_commits if commit_in_released_tag(sha)]
        if shipped
        else []
    )
    has_remaining = check2_has_remaining_work(record)
    prose_mismatch = check3_prose_frontmatter_mismatch(record)
    stale_blockers = check4_stale_blockers(record, column_of)

    today = today or date.today()
    fired: list[str] = []
    if shipped:
        # Check 2 gates the Check-1 verdict: shipped+remaining is a WEAKER
        # "review", shipped+clean is the STRONG "closeable". This is the
        # load-bearing distinction (3b9b2040 / ab232dbd) — never call a
        # still-working TRDD "closeable".
        #
        # A `testing` card correctly waiting on a live event that cannot be forced (janitor#332,
        # TRDD-8BNV75TV) is not closeable: a commit in a released tag only proves the code
        # landed, and the card's own STATE says the closing evidence has not happened yet.
        # Flagging it weekly re-surfaced the same ~16 cards. Fresh field check required, so a
        # card nobody is watching is still flagged.
        if has_remaining:
            fired.append("partially-shipped-review")
        elif not waiting_on_live_event(record, today):
            fired.append("closeable-candidate")
    if prose_mismatch:
        fired.append("prose-frontmatter-mismatch")
    if stale_blockers:
        fired.append("stale-blocker")
    unnamed_blocker = check6_blocked_without_blocker(record)
    if unnamed_blocker:
        fired.append("blocked-without-blocker")
    idle_work = check7_work_column_without_work(
        record, idle_days=idle_days, threshold_days=work_idle_threshold_days
    )
    if idle_work:
        fired.append("work-column-without-work")
    if record.column == "testing":
        testing_days = testing_age_days(record, today)
        if testing_days is not None and testing_days > MAX_TESTING_DAYS:
            fired.append("testing-too-long")

    # Check 8 (TRDD-4ZSYW21E): only evaluated when Check 1 did NOT already fire, so a card
    # whose commits ARE in a released tag always reports Check 1's stronger verdict, never
    # this weaker one — "Check 1 wins when both apply" per the card's acceptance criteria.
    # Appended LAST, after every other check: it is deliberately the lowest-confidence signal
    # (an untagged commit is much weaker evidence than a tagged one, a prose mismatch, a stale
    # blocker, or an unnamed/idle claim), so it must never bury a stronger signal out of the
    # single-label summary — it only ever becomes `label` when nothing else fired.
    # MEMOIZED per reconcile() call. Check 8 probes the seam once inside
    # `check8_shipped_unreleased` and the evidence list re-probes EVERY commit right after, so an
    # un-memoized production seam (`git merge-base --is-ancestor`, one subprocess per call) pays
    # for each SHA twice. The detector happens to memoize its own seam; a caller that does not
    # would silently double its git cost, so the guarantee belongs here, next to the double call.
    _raw_seam = commit_at_head if commit_at_head is not None else _commit_never_at_head
    _head_cache: dict[str, bool] = {}

    def _head_seam(sha: str) -> bool:
        if sha not in _head_cache:
            _head_cache[sha] = _raw_seam(sha)
        return _head_cache[sha]

    shipped_unreleased = False
    unreleased_commits: list[str] = []
    if not shipped:
        shipped_unreleased = check8_shipped_unreleased(record, _head_seam)
        if shipped_unreleased:
            unreleased_commits = [sha for sha in record.impl_commits if _head_seam(sha)]
            fired.append("shipped-unreleased-review")

    label = fired[0] if fired else ""
    return ReconcileVerdict(
        uid=record.uid,
        column=record.column,
        label=label,
        fired=fired,
        shipped=shipped,
        has_remaining=has_remaining,
        prose_mismatch=prose_mismatch,
        stale_blockers=stale_blockers,
        shipped_commits=shipped_commits,
        unnamed_blocker=unnamed_blocker,
        idle_work=idle_work,
        shipped_unreleased=shipped_unreleased,
        unreleased_commits=unreleased_commits,
    )
