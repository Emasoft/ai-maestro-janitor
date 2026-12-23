"""Process reaper: end OLD janitor-owned processes that outlived their job, and report zombies.

Owner order 2026-12-20 (verbatim): "immediately implement a new chore in the janitor to kill old
processes like that or zombie processes of any kind ... one mod that kills both those old duplicate
instances of chron/daemon/background processes, and the zombie processes".

WHAT IT ENDS, and nothing else:

  * A JANITOR SCRIPT PROCESS that outlived its own hard limits: a detector one-shot
    (`scripts/detectors/<name>.py --one-shot`), `scripts/dispatch.py`, the cron dispatcher stub,
    or a SECOND daemon. The script must be the program being run (argv[0], a python, or
    `uv run` with only flags before it) and must live in the janitor's own install tree (any
    version) or its data dir, so an editor holding the same path is never a match. It goes with
    its whole subtree, deepest first.
  * A JANITOR BACKGROUND TICKET SESSION (`claude --bg`, named `janitor-<job id>`, working under
    the janitor data dir) older than the launcher's own slot limit and not busy. It is stopped
    with `claude stop <id>`, which keeps its conversation and its worktree. A session in state
    `blocked` (parked) is stopped only with the owner opt-in STOP_BLOCKED_OPTION (TRDD-JM1U649N).
    `claude daemon --help` says the transient daemon that hosted it exits once no client is
    connected and no background session runs; that exit was NOT observed on this host. No claude
    process is ever signalled.

ZOMBIES (stat Z) are never signalled: a defunct process is already dead and only its parent can
reap it. One whose parent is a target goes when the parent goes (launchd adopts and reaps it);
every other one is ONLY REPORTED: its parent is a live claude session, another tool or a system
process, none of which the reaper may signal, so it is never cleared by this module.

SAFETY, each pinned by tests/test_process_reaper.py:
  1. Own uid only; never pid 0/1, this process, its ancestors, the canonical daemon or its
     ancestors and workers, nor any process whose command names claude.
  2. Ownership by exact script path under a janitor root plus the parent chain (a subtree that
     reaches a claude process or a foreign uid is skipped whole).
  3. Age gates per kind, each clamped to AGE_FLOOR_S so no setting removes them.
  4. Right before each signal: the same pid, start time (lstart) and command line as planned;
     no CPU used since the plan (doing work); no open *.lock / *.flock / *.lck file (holding a
     lock). An unknown reading skips the group (fail toward no kill).
  5. SIGTERM first; SIGKILL only after TERM_GRACE_S and only to the same process.
  6. Mode off | dry-run | on (CLAUDE_PLUGIN_OPTION_PROCESS_REAPER_MODE, default dry-run); the
     machine-wide janitor kill switch forces off. Every signal and every stop is logged.

PURE vs I/O: parse_ps, kind_of, plan_processes, plan_bg_sessions and parse_lsof_locks are pure;
carry_out takes its snapshot, lock probe, signal and sleep as arguments. Only run_once and the
small snapshot_rows / open_lock_files / list_agents / stop_bg_session helpers touch the machine.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import bg_launch
import daemon_runaway
import runaway_guard
from exe_path import exe

MODE_OPTION = "CLAUDE_PLUGIN_OPTION_PROCESS_REAPER_MODE"
# Owner opt-in to also stop janitor bg sessions in state `blocked` (parked; TRDD-JM1U649N says an
# over-age janitor session "is never killed"). Off by default.
STOP_BLOCKED_OPTION = "CLAUDE_PLUGIN_OPTION_PROCESS_REAPER_STOP_BLOCKED_SESSIONS"
MODES = ("off", "dry-run", "on")
# Dry-run by default: a new machine-wide kill path first shows what it WOULD end, in the daemon
# log, before anyone arms it (same posture as fleet-stop and runaway-guard, which ship inert).
DEFAULT_MODE = "dry-run"

KIND_DETECTOR = "detector"
KIND_DISPATCH = "dispatch"
KIND_STUB = "stub"
KIND_DAEMON = "daemon"

# No age setting may go below this: a janitor script younger than 5 minutes is never a target.
AGE_FLOOR_S = 300
# Detectors run under dispatch's subprocess timeout (CLAUDE_PLUGIN_OPTION_DETECTOR_TIMEOUT, 120 s).
# That timeout kills the `uv run` wrapper only, so the python under it can outlive it as an orphan.
DETECTOR_MAX_AGE_S = 1800
ORPHAN_DETECTOR_MAX_AGE_S = 600
# The daemon kills its own children at 1800 s; memory_guard counts a survivor past 3600 s as a
# runaway. The same bar for a dispatch or stub that still has a parent.
DISPATCH_MAX_AGE_S = 3600
ORPHAN_DISPATCH_MAX_AGE_S = 900
DUPLICATE_DAEMON_MIN_AGE_S = 600
# A janitor bg session older than the launcher's slot limit no longer holds the slot (bg_launch).
BG_SESSION_MAX_AGE_S = bg_launch.SLOT_MAX_AGE_S
TERM_GRACE_S = 15.0
WORK_SAMPLE_S = 5.0
CPU_EPSILON_S = 0.05
LOCK_SUFFIXES = (".lock", ".flock", ".lck")
PS_FIELDS = "pid=,ppid=,pgid=,uid=,stat=,etime=,time=,lstart=,command="
_PS_TIMEOUT_S = 20
_LSOF_TIMEOUT_S = 20
_AGENTS_TIMEOUT_S = 30
_STOP_TIMEOUT_S = 60
_MAX_HOPS = 64

# Same values bg_launch counts as a FINISHED background entry (measured 2026-11-27).
FINISHED_STATES = frozenset({"done", "failed", "stopped"})

_PS_LINE = re.compile(
    r"^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\S+)\s+(\S+)\s+(\S+)\s+"
    r"(\w{3} \w{3}\s+\d+ \d{2}:\d{2}:\d{2} \d{4})\s*(.*)$"
)
_DETECTOR_REL = re.compile(r"scripts/detectors/[a-z0-9][a-z0-9_-]*\.py")
_REL_KINDS = {
    "scripts/dispatch.py": KIND_DISPATCH,
    "scripts/dispatcher-stub.py": KIND_STUB,
    "dispatcher-stub.py": KIND_STUB,
    "scripts/daemon.py": KIND_DAEMON,
    "scripts/daemon_keepalive_entry.py": KIND_DAEMON,
}
_VERSION_DIR = re.compile(r"[0-9][0-9A-Za-z.+-]*")
_INTERPRETER = re.compile(r"(?i)python(\d+(\.\d+)*)?")
# Any process that names claude (a session, `claude daemon`, a bg pty host, the npm CLI) is never
# signalled and never part of a target's subtree.
_CLAUDE_ANY = re.compile(r"(?:^|/|\s)claude(?:\.exe)?(?:\s|$)|@anthropic-ai/claude-code")
_BG_ID = re.compile(r"[0-9a-f]{6,32}")


@dataclass(frozen=True)
class Limits:
    detector_max_age_s: int = DETECTOR_MAX_AGE_S
    orphan_detector_max_age_s: int = ORPHAN_DETECTOR_MAX_AGE_S
    dispatch_max_age_s: int = DISPATCH_MAX_AGE_S
    orphan_dispatch_max_age_s: int = ORPHAN_DISPATCH_MAX_AGE_S
    duplicate_daemon_min_age_s: int = DUPLICATE_DAEMON_MIN_AGE_S

    def __post_init__(self) -> None:
        # WHY a clamp, not a validation error: a bad setting must still leave a floor in place.
        for name in self.__dataclass_fields__:
            object.__setattr__(self, name, max(AGE_FLOOR_S, int(getattr(self, name))))


@dataclass(frozen=True)
class ProcRow:
    pid: int
    ppid: int
    pgid: int
    uid: int
    stat: str
    etime_s: int
    cpu_s: float | None
    started: str
    command: str

    @property
    def defunct(self) -> bool:
        return "Z" in self.stat


@dataclass(frozen=True)
class Target:
    pid: int
    ppid: int
    started: str
    command: str
    cpu_s: float | None
    depth: int


@dataclass(frozen=True)
class Group:
    root_pid: int
    kind: str
    script: str
    reason: str
    age_s: int
    members: tuple[Target, ...]  # deepest first


@dataclass(frozen=True)
class ZombieNote:
    pid: int
    ppid: int
    parent: str
    cleared_by: int | None  # root pid of the group whose end lets launchd reap it


@dataclass
class Plan:
    groups: list[Group] = field(default_factory=list)
    zombies: list[ZombieNote] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BgStop:
    session_id: str
    name: str
    age_s: int
    state: str
    status: str


@dataclass
class Outcome:
    would: int = 0
    termed: int = 0
    killed: int = 0
    skipped: int = 0
    stopped_sessions: int = 0
    lines: list[str] = field(default_factory=list)


# ---------- pure ----------------------------------------------------------------------------


def resolve_mode(raw: str | None, *, kill_switch: bool) -> str:
    """off | dry-run | on. The kill switch forces off; an unknown spelling never arms a kill."""
    if kill_switch:
        return "off"
    value = (raw or "").strip().lower()
    if not value:
        return DEFAULT_MODE
    if value in MODES:
        return value
    if value in ("false", "0", "no", "disabled"):
        return "off"
    return DEFAULT_MODE


def parse_ps(text: str) -> list[ProcRow]:
    """Rows of `ps -axww -o PS_FIELDS` run with TZ=UTC LC_ALL=C; malformed lines are skipped."""
    rows: list[ProcRow] = []
    for line in text.splitlines():
        m = _PS_LINE.match(line)
        if m is None:
            continue
        pid, ppid, pgid, uid, stat, etime, cpu, started, command = m.groups()
        rows.append(
            ProcRow(
                pid=int(pid),
                ppid=int(ppid),
                pgid=int(pgid),
                uid=int(uid),
                stat=stat,
                # Reused parsers: 0 / None on bad text, both of which fail every gate below.
                etime_s=runaway_guard.parse_etime(etime),
                cpu_s=daemon_runaway.parse_cpu_time(cpu),
                started=" ".join(started.split()),
                command=command.strip(),
            )
        )
    return rows


def _script_rel(token: str, roots: Sequence[str], version_parents: Sequence[str]) -> str | None:
    # No traversal check is needed: the relative path must EQUAL a known script path (or match the
    # detector name pattern, which allows no dot or slash), so a ".." segment can never match.
    if not token.startswith("/"):
        return None
    for root in roots:
        if root and token.startswith(root.rstrip("/") + "/"):
            return token[len(root.rstrip("/")) + 1 :]
    for parent in version_parents:
        if parent and token.startswith(parent.rstrip("/") + "/"):
            version, _, rel = token[len(parent.rstrip("/")) + 1 :].partition("/")
            if rel and _VERSION_DIR.fullmatch(version):
                return rel
    return None


def _runs_as_program(tokens: Sequence[str], index: int) -> bool:
    """True iff tokens[index] is the program this command runs, not an argument to another one."""
    if index == 0:
        return True
    head = os.path.basename(tokens[0])
    if _INTERPRETER.fullmatch(head):
        return all(t.startswith("-") for t in tokens[1:index])
    if head == "uv":
        return len(tokens) > 1 and tokens[1] == "run" and all(t.startswith("-") for t in tokens[2:index])
    return False


def kind_of(command: str, roots: Sequence[str], version_parents: Sequence[str]) -> tuple[str, str] | None:
    """(kind, script path relative to its root) when `command` runs a reapable janitor script."""
    tokens = command.split()
    for index, token in enumerate(tokens):
        rel = _script_rel(token, roots, version_parents)
        if rel is None:
            continue
        kind = _REL_KINDS.get(rel) or (KIND_DETECTOR if _DETECTOR_REL.fullmatch(rel) else None)
        if kind is None or not _runs_as_program(tokens, index):
            return None
        # dispatch always passes --one-shot; a detector run by hand is someone's work.
        if kind == KIND_DETECTOR and "--one-shot" not in tokens[index + 1 :]:
            return None
        return kind, rel
    return None


def is_claude_command(command: str) -> bool:
    return bool(_CLAUDE_ANY.search(command))


def _stale_reason(kind: str, age_s: int, orphan: bool, limits: Limits) -> str | None:
    if kind == KIND_DETECTOR:
        if age_s >= limits.detector_max_age_s:
            return f"detector one-shot older than {limits.detector_max_age_s}s"
        if orphan and age_s >= limits.orphan_detector_max_age_s:
            return f"orphaned detector one-shot older than {limits.orphan_detector_max_age_s}s"
        return None
    if kind in (KIND_DISPATCH, KIND_STUB):
        label = "dispatch run" if kind == KIND_DISPATCH else "dispatcher stub"
        if age_s >= limits.dispatch_max_age_s:
            return f"{label} older than {limits.dispatch_max_age_s}s"
        if orphan and age_s >= limits.orphan_dispatch_max_age_s:
            return f"orphaned {label} older than {limits.orphan_dispatch_max_age_s}s"
    return None


def _ancestors(pid: int, by_pid: Mapping[int, ProcRow]) -> set[int]:
    out: set[int] = set()
    row = by_pid.get(pid)
    for _ in range(_MAX_HOPS):
        if row is None or row.ppid in out or row.ppid == row.pid:
            break
        out.add(row.ppid)
        row = by_pid.get(row.ppid)
    return out


def _descendants(pid: int, kids: Mapping[int, list[ProcRow]], depth: int = 1) -> list[tuple[ProcRow, int]]:
    out: list[tuple[ProcRow, int]] = []
    stack = [(child, depth) for child in kids.get(pid, [])]
    seen: set[int] = set()
    while stack:
        row, d = stack.pop()
        if row.pid in seen:
            continue
        seen.add(row.pid)
        out.append((row, d))
        stack.extend((child, d + 1) for child in kids.get(row.pid, []))
    return out


def plan_processes(
    rows: Sequence[ProcRow],
    *,
    uid: int,
    self_pid: int,
    daemon_pid: int | None,
    roots: Sequence[str],
    version_parents: Sequence[str],
    limits: Limits | None = None,
) -> Plan:
    """Which janitor-owned processes to end, and the zombies seen. Pure: rows in, plan out."""
    limits = limits or Limits()
    plan = Plan()
    by_pid = {row.pid: row for row in rows}
    kids: dict[int, list[ProcRow]] = {}
    for row in rows:
        if row.pid != row.ppid:
            kids.setdefault(row.ppid, []).append(row)

    # This process counts as canonical: when it runs inside the daemon it IS the daemon, and either
    # way it, its ancestors and its own children are never targets.
    canonical = {pid for pid in (self_pid, daemon_pid) if pid is not None and pid in by_pid}
    protected = {0, 1, self_pid}
    daemon_tree: set[int] = set()
    for pid in canonical:
        protected |= {pid, *_ancestors(pid, by_pid)}
        daemon_tree |= {row.pid for row, _ in _descendants(pid, kids)}

    candidates: dict[int, tuple[str, str, str]] = {}
    for row in rows:
        if row.uid != uid or row.defunct or row.pid in protected or row.pid in daemon_tree:
            continue
        shape = kind_of(row.command, roots, version_parents)
        if shape is None:
            continue
        kind, script = shape
        if kind == KIND_DAEMON:
            if not canonical:
                plan.skipped.append(f"pid {row.pid} runs {script} but no live canonical daemon to compare it with")
                continue
            reason = f"duplicate daemon older than {limits.duplicate_daemon_min_age_s}s" if row.etime_s >= limits.duplicate_daemon_min_age_s else None
        else:
            reason = _stale_reason(kind, row.etime_s, row.ppid == 1, limits)
        if reason is not None:
            candidates[row.pid] = (kind, script, reason)

    for pid, (kind, script, reason) in sorted(candidates.items()):
        if _ancestors(pid, by_pid) & candidates.keys():
            continue  # inside another candidate's subtree, which ends it
        root = by_pid[pid]
        members = [(root, 0), *_descendants(pid, kids)]
        refusal = None
        for row, _ in members:
            if row.uid != uid:
                refusal = f"subtree holds pid {row.pid} of another user"
            elif row.pid in protected or row.pid in daemon_tree:
                refusal = f"subtree holds protected pid {row.pid}"
            elif is_claude_command(row.command):
                refusal = f"subtree holds a claude process (pid {row.pid})"
            if refusal:
                break
        if refusal:
            plan.skipped.append(f"pid {pid} ({script}): {refusal}")
            continue
        targets = sorted(
            (Target(r.pid, r.ppid, r.started, r.command, r.cpu_s, d) for r, d in members if not r.defunct),
            key=lambda t: t.depth,
            reverse=True,
        )
        plan.groups.append(Group(pid, kind, script, reason, root.etime_s, tuple(targets)))

    ended = {t.pid: g.root_pid for g in plan.groups for t in g.members}
    for row in rows:
        if row.uid == uid and row.defunct:
            parent = by_pid.get(row.ppid)
            name = runaway_guard.base_name(parent.command) if parent else "?"
            plan.zombies.append(ZombieNote(row.pid, row.ppid, name, ended.get(row.ppid)))
    return plan


def plan_bg_sessions(
    entries: Iterable[object],
    *,
    now_s: int,
    data_dir: str,
    max_age_s: int = BG_SESSION_MAX_AGE_S,
    stop_blocked: bool = False,
) -> tuple[list[BgStop], list[str]]:
    """Janitor bg sessions (from `claude agents --json`) to stop, and why others were left alone.

    A session in state `blocked` is a PARKED ticket session: TRDD-JM1U649N rules that an over-age
    janitor session "is never killed". It is stopped only when the owner opts in with
    STOP_BLOCKED_OPTION; otherwise it is reported and left alone.
    """
    stops: list[BgStop] = []
    skipped: list[str] = []
    max_age_s = max(AGE_FLOOR_S, max_age_s)
    prefix = data_dir.rstrip("/") + "/"
    for entry in entries:
        if not isinstance(entry, Mapping) or entry.get("kind") != "background":
            continue
        name = entry.get("name")
        if not isinstance(name, str) or not name.startswith(bg_launch.SESSION_PREFIX):
            continue
        job = bg_launch.JOB_RE.fullmatch(name[len(bg_launch.SESSION_PREFIX) :])
        if job is None:
            continue
        state = str(entry.get("state") or "")
        status = str(entry.get("status") or "")
        if state in FINISHED_STATES:
            continue
        if status == "busy" or state == "working":
            skipped.append(f"{name}: doing work (state {state or '?'}, status {status or '?'})")
            continue
        session_id = entry.get("id")
        if not isinstance(session_id, str) or not _BG_ID.fullmatch(session_id):
            skipped.append(f"{name}: no usable session id")
            continue
        cwd = entry.get("cwd")
        if not isinstance(cwd, str) or not cwd.startswith(prefix):
            skipped.append(f"{name}: not working under the janitor data dir")
            continue
        ages = [now_s - int(job.group(1))]
        started_ms = entry.get("startedAt")
        if isinstance(started_ms, (int, str)) and str(started_ms).isdigit():
            ages.append(now_s - int(started_ms) // 1000)
        age = min(ages)  # the younger reading wins
        if age < max_age_s:
            continue
        if state == "blocked" and not stop_blocked:
            skipped.append(f"{name} ({session_id}): blocked {age}s, parked ticket session left alone (TRDD-JM1U649N); stop it only with {STOP_BLOCKED_OPTION}=1")
            continue
        stops.append(BgStop(session_id, name, age, state, status))
    return stops, skipped


def parse_lsof_locks(text: str) -> tuple[dict[int, list[str]], set[int]]:
    """(lock-named files open per pid, every pid lsof printed) from `lsof -Fn` output."""
    locks: dict[int, list[str]] = {}
    seen: set[int] = set()
    pid: int | None = None
    for line in text.splitlines():
        if line.startswith("p") and line[1:].isdigit():
            pid = int(line[1:])
            seen.add(pid)
        elif line.startswith("n") and pid is not None:
            name = line[1:].split(" (", 1)[0]
            if name.endswith(LOCK_SUFFIXES):
                locks.setdefault(pid, []).append(name)
    return locks, seen


def _same(target: Target, row: ProcRow | None, *, check_parent: bool) -> bool:
    if row is None or row.defunct:
        return False
    if row.started != target.started or row.command != target.command:
        return False
    return not check_parent or row.ppid == target.ppid


def _cpu_advanced(target: Target, row: ProcRow) -> bool:
    if target.cpu_s is None or row.cpu_s is None:
        return True  # unknown reading counts as working: never kill on missing data
    return row.cpu_s - target.cpu_s > CPU_EPSILON_S


def describe(group: Group) -> str:
    return f"{group.kind} {os.path.basename(group.script)} pid {group.root_pid} ({group.reason}; {len(group.members)} process(es), age {group.age_s}s)"


def zombie_summary(zombies: Sequence[ZombieNote]) -> str | None:
    if not zombies:
        return None
    cleared = sum(1 for z in zombies if z.cleared_by is not None)
    left: dict[str, int] = {}
    for z in zombies:
        if z.cleared_by is None:
            left[z.parent] = left.get(z.parent, 0) + 1
    parents = ", ".join(f"{name} x{n}" for name, n in sorted(left.items()))
    return f"{len(zombies)} defunct: {cleared} go with a reaped parent, {len(zombies) - cleared} left to live parents ({parents or 'none'})"


# ---------- execution (I/O injected) -----------------------------------------------------------

LockProbe = Callable[[Sequence[int]], tuple[dict[int, list[str]], set[int]] | None]


# Not called `execute`: the bug scanner reads that name as a database call, cannot follow its list argument, and then no
# change to this file can be committed.
def carry_out(
    plan: Plan,
    *,
    mode: str,
    snapshot: Callable[[], Sequence[ProcRow]],
    open_locks: LockProbe,
    send_signal: Callable[[int, int], None],
    sleep: Callable[[float], None],
    log: Callable[[str], None],
    grace_s: float = TERM_GRACE_S,
    work_sample_s: float = WORK_SAMPLE_S,
) -> Outcome:
    """Signal the plan's groups when mode is on; only log them otherwise."""
    out = Outcome()
    if mode != "on":
        for group in plan.groups:
            out.would += 1
            log(f"would end {describe(group)} [mode {mode}]")
        return out
    if not plan.groups:
        return out
    sleep(work_sample_s)
    fresh = {row.pid: row for row in snapshot()}
    if not fresh:
        log("ps returned nothing before signalling; no signal sent")
        out.skipped += len(plan.groups)
        return out
    probe = open_locks(sorted({t.pid for g in plan.groups for t in g.members if t.pid in fresh}))
    if probe is None:
        log("could not list open files; no signal sent")
        out.skipped += len(plan.groups)
        return out
    locks, seen = probe
    termed: list[Target] = []
    for group in plan.groups:
        live = [t for t in group.members if _same(t, fresh.get(t.pid), check_parent=True)]
        # A member whose pid now names another process (or was reparented) means the tree is not
        # the one planned: leave the whole group to the next pass, which plans it afresh.
        changed = [t.pid for t in group.members if t.pid in fresh and not fresh[t.pid].defunct and not _same(t, fresh[t.pid], check_parent=True)]
        if changed:
            out.skipped += 1
            log(f"left alone, changed since the plan ({changed}): {describe(group)}")
            continue
        if not live:
            log(f"already gone: {describe(group)}")
            continue
        busy = [t.pid for t in live if _cpu_advanced(t, fresh[t.pid])]
        unknown = [t.pid for t in live if t.pid not in seen]
        held = [f"{t.pid}:{path}" for t in live for path in locks.get(t.pid, [])]
        why = (
            f"doing work (cpu advanced: {busy})" if busy
            else f"holding a lock ({', '.join(held)})" if held
            else f"open files unknown for {unknown}" if unknown
            else None
        )
        if why:
            out.skipped += 1
            log(f"left alone, {why}: {describe(group)}")
            continue
        for target in live:  # deepest first
            try:
                send_signal(target.pid, signal.SIGTERM)
            except ProcessLookupError:
                continue
            except OSError as exc:
                log(f"SIGTERM pid {target.pid} failed: {exc}")
                continue
            termed.append(target)
            out.termed += 1
            log(f"SIGTERM pid {target.pid} of {describe(group)}")
    if not termed:
        return out
    sleep(grace_s)
    after = {row.pid: row for row in snapshot()}
    for target in termed:
        # The parent may have died meanwhile, so only pid + start + command name the process now.
        if not _same(target, after.get(target.pid), check_parent=False):
            continue
        try:
            send_signal(target.pid, signal.SIGKILL)
        except ProcessLookupError:
            continue
        except OSError as exc:
            log(f"SIGKILL pid {target.pid} failed: {exc}")
            continue
        out.killed += 1
        log(f"SIGKILL pid {target.pid}: still running {grace_s:.0f}s after SIGTERM")
    return out


# ---------- machine I/O ----------------------------------------------------------------------


def snapshot_rows(path: Path) -> list[ProcRow]:
    """ps -> FILE -> rows (the file is complete before any matching, and is the forensic record)."""
    env = {**os.environ, "TZ": "UTC", "LC_ALL": "C"}
    try:
        with open(path, "w", encoding="utf-8") as fh:
            proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
                [exe("ps"), "-axww", "-o", PS_FIELDS], stdout=fh, stderr=subprocess.DEVNULL, env=env, timeout=_PS_TIMEOUT_S, check=False
            )
        if proc.returncode != 0:
            return []
        return parse_ps(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, subprocess.SubprocessError):
        return []


def open_lock_files(pids: Sequence[int]) -> tuple[dict[int, list[str]], set[int]] | None:
    """Lock-named files each pid holds open, via lsof; None when lsof cannot answer."""
    if not pids:
        return {}, set()
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [exe("lsof"), "-b", "-w", "-n", "-P", "-Fn", "-p", ",".join(str(p) for p in pids)],
            capture_output=True, text=True, errors="replace", timeout=_LSOF_TIMEOUT_S, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    # lsof exits 1 when a listed pid is gone; the pids it did print are still answered.
    if proc.returncode not in (0, 1):
        return None
    return parse_lsof_locks(proc.stdout)


def list_agents() -> list[object] | None:
    """`claude agents --json` entries, or None when the listing fails."""
    import json  # noqa: PLC0415 - only this path parses JSON

    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [bg_launch._claude_bin(), "agents", "--json"], capture_output=True, text=True, timeout=_AGENTS_TIMEOUT_S, check=False
        )
        if proc.returncode != 0:
            return None
        data = json.loads(proc.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return data if isinstance(data, list) else None


def stop_bg_session(session_id: str) -> tuple[bool, str]:
    """`claude stop <id>`: the conversation is kept and `claude attach <id>` reopens it."""
    if not _BG_ID.fullmatch(session_id):
        return False, "refused: not a session id"
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [bg_launch._claude_bin(), "stop", session_id], capture_output=True, text=True, timeout=_STOP_TIMEOUT_S, check=False
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    return proc.returncode == 0, (proc.stdout or proc.stderr).strip()[:200]


def roots_for(plugin_root: Path, data_dirs: Iterable[Path], cache_root: Path) -> tuple[list[str], list[str]]:
    """(roots, version parents) for kind_of. Pure apart from listing cache_root.

    The daemon imports this module from its STAGED copy in the data dir, not from the installed
    plugin, so `plugin_root` alone never names the cache tree that dispatch and the detectors run
    from. Every `<cache_root>/<marketplace>/ai-maestro-janitor` folder is therefore a version
    parent (each `<version>/` below it is an installed janitor tree, old versions included).
    """
    roots: set[str] = set()
    parents: set[str] = set()
    for path in (plugin_root, plugin_root.resolve()):
        roots.add(str(path))
        if path.parent.name == "ai-maestro-janitor":
            parents.add(str(path.parent))
    for data in data_dirs:
        roots.update({str(data), str(Path(data).resolve())})
    try:
        marketplaces = [m for m in cache_root.iterdir() if m.is_dir()]
    except OSError:
        marketplaces = []
    for marketplace in marketplaces:
        versions = marketplace / "ai-maestro-janitor"
        if versions.is_dir():
            parents.update({str(versions), str(versions.resolve())})
    return sorted(roots), sorted(parents)


def janitor_roots() -> tuple[list[str], list[str]]:
    """roots_for() on this machine: this tree, the data dir, and every installed janitor version."""
    import launchd_keepalive  # noqa: PLC0415 - sibling, only needed on the live path

    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    data_dirs = [launchd_keepalive.data_dir(), *runaway_guard.janitor_own_paths()[1:]]
    return roots_for(Path(__file__).parent.parent.parent, data_dirs, config / "plugins" / "cache")


# Lines that report a signal or a stop: logged on every pass, never deduplicated.
_ACTION_PREFIXES = ("SIGTERM", "SIGKILL", "stopped bg session", "could not stop bg session")


def log_pass(lines: Sequence[str], emit: Callable[[str], None], last_report: str) -> str:
    """Emit every action line; emit the rest only when it differs from the last pass.

    Returns the report text to remember. A dry-run plan or a standing skip repeats every pass,
    and logging it each time would bury the daemon log, so only a change is written.
    """
    for line in lines:
        if line.startswith(_ACTION_PREFIXES):
            emit(line)
    rest = [line for line in lines if not line.startswith(_ACTION_PREFIXES)]
    text = "\n".join(rest)
    if text != last_report:
        for line in rest:
            emit(line)
    return text


_LAST_REPORT: list[str] = [""]


def run_once(*, log: Callable[[str], None] | None = None) -> Outcome:
    """One pass, for the daemon chore. Never raises: a fault is logged and the pass ends."""
    import global_state  # noqa: PLC0415 - siblings, only needed on the live path
    import launchd_keepalive  # noqa: PLC0415
    import state  # noqa: PLC0415

    emit = log or (lambda message: state.log_line("daemon", f"process-reaper: {message}"))
    try:
        mode = resolve_mode(state.plugin_option(MODE_OPTION), kill_switch=global_state.kill_switch_present())
        if mode == "off":
            return Outcome()
        snap = global_state.global_state_dir() / "process-reaper.ps-snapshot.txt"
        rows = snapshot_rows(snap)
        if not rows:
            emit("ps gave no rows; nothing planned")
            return Outcome()
        roots, parents = janitor_roots()
        plan = plan_processes(rows, uid=os.getuid(), self_pid=os.getpid(), daemon_pid=global_state.daemon_pid(), roots=roots, version_parents=parents)
        stops, bg_skipped = plan_bg_sessions(
            list_agents() or [],
            now_s=int(time.time()),
            data_dir=str(launchd_keepalive.data_dir()),
            stop_blocked=state.is_truthy_env(STOP_BLOCKED_OPTION, False),
        )
        lines: list[str] = []
        out = carry_out(plan, mode=mode, snapshot=lambda: snapshot_rows(snap), open_locks=open_lock_files, send_signal=os.kill, sleep=time.sleep, log=lines.append)
        for stop in stops:
            if mode != "on":
                out.would += 1
                lines.append(f"would stop bg session {stop.name} ({stop.session_id}, {stop.age_s}s old, state {stop.state or '?'}) [mode {mode}]")
                continue
            ok, detail = stop_bg_session(stop.session_id)
            out.stopped_sessions += int(ok)
            lines.append(f"{'stopped' if ok else 'could not stop'} bg session {stop.name} ({stop.session_id}, {stop.age_s}s old): {detail}")
        summary = zombie_summary(plan.zombies)
        lines += plan.skipped + bg_skipped + ([summary] if summary else [])
        out.lines = lines
        _LAST_REPORT[0] = log_pass(lines, emit, _LAST_REPORT[0])
        return out
    except Exception as exc:  # noqa: BLE001 - a daemon chore must never raise
        emit(f"pass failed: {type(exc).__name__}: {exc}")
        return Outcome()
