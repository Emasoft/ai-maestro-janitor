"""Watch for process storms and tell the culprit (TRDD-JA7BSWQK, owner order 2026-12-24).

WHY: 6,923 process starts in 40 s were measured on the owner's Mac, most of them from a status line and
two plugins, and nothing noticed. `ps` in a loop saw only a fifth of them, so the sampler polls the pid
list itself every few ms: libproc on macOS, /proc on Linux, nothing on any other platform.

Pure parts (`attribute`, `is_storm`, `notice_due`, `notice_text`) are separate from the sampler. This
module only observes: it never stops, signals or slows a process.

PRIVACY: an argument can hold a secret. No argument value reaches a notice, the log or the state file;
an inline command is kept there only as a hash and as its `shape` (program and option names).
"""

from __future__ import annotations

import collections
import ctypes
import hashlib
import json
import os
import re
import struct
import sys
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Sequence

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import cross_project_issue  # noqa: E402
import env_detect  # noqa: E402
import findings_ledger  # noqa: E402
import fleet_scan  # noqa: E402
import global_state as gs  # noqa: E402
import notify  # noqa: E402
import proc_scan  # noqa: E402
import state  # noqa: E402

ENABLED_OPTION = "CLAUDE_PLUGIN_OPTION_SPAWN_WATCH_ENABLED"
STATE_NAME = "spawn-watch.json"
SAMPLE_S = 20.0
POLL_S = 0.003
CPU_SHARE = 0.15  # the sampler sleeps long enough to stay under this share of one core (the card allows 0.20)
STORM_RATE, STORM_SAMPLES = 8.0, 2
SESSION_RATE, SESSION_SAMPLES = 40.0, 3  # a test suite is not an anomaly
MAX_SAMPLE_GAP_S = 45 * 60  # samples further apart (daemon off, laptop asleep) are not "in a row"
NOTICE_WINDOW_S = 7 * 86400
RETURN_AFTER_S = 86400
SEARCH_BUDGET_S = 15.0  # naming inline commands, per beat, all of them together; one search takes 4 to 10 s
CACHE_MAX = 200
HEARTBEAT_FRESH_S = 3600
JANITOR = "ai-maestro-janitor"
CODE_JANITOR, CODE_PLUGIN, CODE_SESSION, CODE_OTHER = "STORM-001", "STORM-002", "STORM-003", "STORM-004"

_PLUGIN_RE = re.compile(r"/plugins/cache/([^/\s'\"]+)/([^/\s'\"]+)/([^/\s'\"]+)")
_JANITOR_DATA = f"/plugins/data/{JANITOR}-"
_MOD_RE = re.compile(r"/\.config/herdr-app/mods/([^/\s'\"]+)")
_SNAPSHOT = "/shell-snapshots/snapshot-"  # sourced by every command a session's own Bash tool runs
_SCRIPT_EXT = (".sh", ".bash", ".zsh", ".py", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl")
_SHELLS = frozenset({"sh", "bash", "zsh", "dash", "ksh", "fish"})
_RUNTIMES = frozenset({"node", "bun", "deno", "ruby", "perl", "osascript", "tsx"})
_LAUNCHERS = frozenset({"uv", "uvx", "env", "npx", "bunx", "timeout", "nohup", "nice", "caffeinate"})
_OPTIONS_WITH_VALUE = frozenset(
    {"-X", "-W", "-r", "--require", "--import", "--loader", "--with", "--python", "--project", "--directory"}
)
# `claude plugin update` and friends are commands a session runs, not a session of their own.
_CLAUDE_COMMANDS = frozenset({"plugin", "plugins", "mcp", "update", "install", "doctor", "config", "agents", "setup-token"})
# Programs whose first plain word is a subcommand, so it may be shown; any other word may be a value.
_SUBCOMMANDED = frozenset({"git", "gh", "npm", "pnpm", "yarn", "uv", "cargo", "docker", "brew", "claude", "go", "launchctl"})


@dataclass
class Proc:
    pid: int
    ppid: int
    comm: str
    argv: list[str] = field(default_factory=list)
    new: bool = False


@dataclass(frozen=True)
class Culprit:
    kind: str  # plugin | mod | script | program | session | inline
    name: str  # stable identity; never holds an argument
    label: str  # what a person reads
    version: str = ""
    folder: str = ""  # the project folder of a session, or of a script inside one
    text: tuple[str, ...] = field(default=(), compare=False)  # inline command, in memory only

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.name}"


# ---------------------------------------------------------------- pure: what a command line is


def _program(argv: Sequence[str]) -> str:
    return os.path.basename(argv[0].lstrip("-")) if argv and argv[0] else ""


def _is_runtime(program: str) -> bool:
    return program in _RUNTIMES or program.lower().startswith("python")


def script_or_text(argv: Sequence[str]) -> tuple[str, str]:
    """(script path, inline text) of a command line; at most one is non-empty.

    Only the script POSITION counts: a plugin path handed to `grep` as an argument is data.
    """
    program = _program(argv)
    if not program:
        return "", ""
    shell, runtime = program in _SHELLS, _is_runtime(program)
    if not (shell or runtime or program in _LAUNCHERS):
        path = argv[0]
        known = _PLUGIN_RE.search(path) or _MOD_RE.search(path) or path.endswith(_SCRIPT_EXT)
        return (path, "") if known else ("", "")
    skip = False
    inline = False
    for arg in argv[1:]:
        if skip:
            skip = False
        elif shell and re.fullmatch(r"-[a-z]*c[a-z]*", arg):
            inline = True  # zsh -c -l <text>: the text is the first word that is not an option
        elif runtime and arg in ("-c", "-e", "--eval", "-p", "--print"):
            inline = True
        elif inline and not arg.startswith("-"):
            return "", arg
        elif arg in _OPTIONS_WITH_VALUE:
            skip = True
        elif arg.startswith("-"):
            continue
        elif shell or runtime or "/" in arg or arg.endswith(_SCRIPT_EXT):
            return arg, ""
    return "", ""


def is_claude(argv: Sequence[str]) -> bool:
    """A Claude Code session. By argv[0], not by process name: its built-in `ugrep` is named claude too."""
    if not argv:
        return False
    named = _program(argv) in ("claude", "claude.exe") or "/claude/versions/" in argv[0]
    return named and not (len(argv) > 1 and argv[1] in _CLAUDE_COMMANDS)


def _is_herdr(argv: Sequence[str]) -> bool:
    return _program(argv).lower().startswith("herdr")


def _is_interactive_shell(argv: Sequence[str]) -> bool:
    return _program(argv) in _SHELLS and all(a in ("-l", "-i", "-il", "-li", "--login") for a in argv[1:])


def shape(argv: Sequence[str]) -> str:
    """Program, subcommand and option names. Never a value: `-psecret` gives `-p`, `--key=x` gives `--key`."""
    program = _program(argv)
    if not re.fullmatch(r"[\w.+-]{1,40}", program):
        return "?"
    script, text = script_or_text(argv)
    if script:
        base = os.path.basename(script)
        return base if base == program else f"{program} {base}"
    if text:
        return f"{program} -c"
    out = [program]
    if program in _SUBCOMMANDED and len(argv) > 1 and re.fullmatch(r"[a-z][a-z-]{1,14}", argv[1]):
        out.append(argv[1])
    for arg in argv[1:]:
        m = re.match(r"--[a-z][a-z-]{0,24}(?==|$)|-[A-Za-z](?!-)", arg)
        if m and m.group(0) not in out and len(out) < 4:
            out.append(m.group(0))
    return " ".join(out)


# ---------------------------------------------------------------- pure: attribution


def _plugin_or_mod(where: str) -> Optional[Culprit]:
    if _JANITOR_DATA in where:
        return Culprit("plugin", JANITOR, JANITOR)
    m = _PLUGIN_RE.search(where)
    if m:
        name = JANITOR if m.group(2) == JANITOR else f"{m.group(2)}@{m.group(1)}"
        return Culprit("plugin", name, f"plugin {m.group(2)}", version=m.group(3))
    m = _MOD_RE.search(where)
    return Culprit("mod", m.group(1), f"Herdr mod {m.group(1)}") if m else None


def _inline(argv: Sequence[str], text: str) -> Culprit:
    # Paths, numbers and quoted values change from call to call, so they do not take part in the identity.
    stable = re.sub(r"'[^']*'|\"[^\"]*\"|/\S+|\d+", "_", text or shape(argv))
    digest = hashlib.sha256(f"{_program(argv)} {stable}".encode("utf-8", "replace")).hexdigest()[:12]
    return Culprit("inline", digest, f"unnamed command ({shape(argv)})", text=(text,) if text else tuple(argv))


def _session(folder: str) -> Culprit:
    return Culprit("session", folder or "?", f"own command in {os.path.basename(folder) or '?'}", folder=folder)


def attribute(
    chain: Sequence[Proc], *, own_pid: int = 0, cwd: Callable[[int], str] = lambda _pid: "",
    project_of: Callable[[str], str] = lambda _path: "",
) -> Optional[Culprit]:
    """Who caused `chain[0]` to start. `chain` runs from that process up to its last known ancestor.

    The culprit is the outermost known program below the nearest Claude session, Herdr, the daemon or
    launchd. None when it cannot be told: a guess would accuse somebody. A script inside a project (as
    `project_of` tells it) stays a script, and carries that folder.
    """
    members: list[Proc] = []
    boundary: Optional[Proc] = None
    for proc in chain:
        if own_pid and proc.pid == own_pid:
            return Culprit("plugin", JANITOR, JANITOR)
        # The started process is never its own boundary: a new claude was started by somebody.
        if members and (is_claude(proc.argv) or _is_herdr(proc.argv)):
            boundary = proc
            break
        members.append(proc)
    if not members:
        return None
    broken = boundary is None and members[-1].ppid > 1  # an ancestor ended before it could be read

    unnamed: Optional[Culprit] = None
    for proc in reversed(members):
        script, text = script_or_text(proc.argv)
        if unnamed is None and not broken:
            if text and _SNAPSHOT in text and _program(proc.argv) in _SHELLS:
                return _session(cwd(boundary.pid if boundary and is_claude(boundary.argv) else proc.pid))
            if _is_interactive_shell(proc.argv):
                return _session(cwd(proc.pid))
        found = _plugin_or_mod(script or text)
        if found:
            return found
        if broken or unnamed is not None:
            continue
        if script:
            path = script if os.path.isabs(script) else os.path.join(cwd(proc.pid), script)
            # An unknown folder leaves the path relative, which would resolve against the watcher's own folder.
            project = project_of(path) if os.path.isabs(path) else ""
            # In a project the full path is the identity: the same relative path in two projects is two scripts.
            name = os.path.normpath(path) if project else script
            unnamed = Culprit("script", name, f"script {os.path.basename(script)}", folder=project)
            break  # the outermost script is the culprit, whatever it calls
        if text:
            unnamed = _inline(proc.argv, text)  # keep looking: it may run a plugin's script
    if unnamed is not None or broken:
        return unnamed
    outer = members[-1]
    if boundary is not None and is_claude(boundary.argv):
        return _inline(outer.argv, "") if outer.argv else None
    # A lone process under launchd is mostly an orphan whose real parent is already gone.
    if len(members) < 2 or not _program(outer.argv):
        return None
    program = _program(outer.argv)
    return Culprit("program", program, f"program {program}")


# ---------------------------------------------------------------- pure: decisions and text


def limits_for(key: str) -> tuple[float, int]:
    return (SESSION_RATE, SESSION_SAMPLES) if key.startswith("session:") else (STORM_RATE, STORM_SAMPLES)


def is_storm(samples: Sequence[dict[str, Any]], key: str) -> bool:
    """True when `key` was over its limit in each of its last N samples, taken in a row."""
    rate, needed = limits_for(key)
    last = samples[-needed:]
    if len(last) < needed or any(s["rates"].get(key, 0.0) < rate for s in last):
        return False
    return all(b["ts"] - a["ts"] <= MAX_SAMPLE_GAP_S for a, b in zip(last, last[1:]))


def notice_due(record: Optional[dict[str, Any]], now: float) -> bool:
    """One notice per culprit and version in 7 days, unless the storm had ended for a day."""
    if not record:
        return True
    ended = record.get("ended") or 0
    return now - record["told"] >= NOTICE_WINDOW_S or bool(ended and now - ended >= RETURN_AFTER_S)


def notice_text(culprit: Culprit, rate: float, share: float, shapes: Sequence[str], times: Sequence[float]) -> str:
    """One line, most important first: the ledger keeps only the first 120 characters."""
    at = ", ".join(time.strftime("%H:%M", time.localtime(t)) for t in times)
    who = f"{culprit.label} {culprit.version}".strip()[:46]
    return f"{who}: {rate:.0f} process starts/s, {share:.0%} of all, at {at}; mostly {', '.join(shapes)}"


# ---------------------------------------------------------------- sampler


class _Mac:
    """Pid list, parent, name, arguments and folder of a process through libproc and sysctl; no root needed."""

    def __init__(self) -> None:
        self._lp, self._lc = proc_scan._libs()  # noqa: SLF001 -- the one loader of these two libraries
        self._pids = (ctypes.c_int * 65536)()
        self._short = ctypes.create_string_buffer(64)  # struct proc_bsdshortinfo
        self._args = ctypes.create_string_buffer(1 << 20)
        self._last: tuple[bytes, set[int]] = (b"", set())

    def pids(self) -> set[int]:
        got = self._lp.proc_listpids(1, 0, self._pids, ctypes.sizeof(self._pids))
        raw = ctypes.string_at(self._pids, max(got, 0))
        if raw != self._last[0]:  # an unchanged list is the common case: skip building the set
            self._last = (raw, set(self._pids[: len(raw) // 4]) - {0})
        return self._last[1]

    def read(self, pid: int) -> Optional[Proc]:
        # Flavor 13 also answers for other users' processes, and argument 1 for ones that already ended but
        # are not reaped: measured 1,790 of 1,970 starts read, against 1,476 with the full record (flavor 3).
        if self._lp.proc_pidinfo(pid, 13, 1, self._short, 64) != 64:
            return None
        raw = self._short.raw
        comm = raw[16:32].split(b"\0")[0].decode("utf-8", "replace")
        return Proc(pid, struct.unpack_from("I", raw, 4)[0], comm, self.argv(pid))

    def argv(self, pid: int) -> list[str]:
        size = ctypes.c_size_t(len(self._args))
        mib = (ctypes.c_int * 3)(1, 49, pid)
        if self._lc.sysctl(mib, 3, self._args, ctypes.byref(size), None, 0) != 0 or size.value < 8:
            return []
        raw = ctypes.string_at(self._args, size.value)
        argc = struct.unpack_from("i", raw)[0]
        _exe, _, rest = raw[4:].partition(b"\0")
        # Only argc words: the environment follows them and must never be read as arguments.
        return [a.decode("utf-8", "replace") for a in rest.lstrip(b"\0").split(b"\0", argc)[:argc]]

    def cwd(self, pid: int) -> str:
        buf = ctypes.create_string_buffer(2352)  # struct proc_vnodepathinfo; the folder path starts at 152
        if self._lp.proc_pidinfo(pid, 9, 0, buf, 2352) != 2352:
            return ""
        return buf.raw[152:1176].split(b"\0")[0].decode("utf-8", "replace")


class _Linux:
    def pids(self) -> set[int]:
        return {int(name) for name in os.listdir("/proc") if name.isdigit()}

    def read(self, pid: int) -> Optional[Proc]:
        try:
            stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
            # The name is in brackets and may itself hold brackets and spaces.
            head, _, tail = stat.rpartition(")")
            return Proc(pid, int(tail.split()[1]), head.partition("(")[2], self.argv(pid))
        except (OSError, ValueError, IndexError):
            return None

    def argv(self, pid: int) -> list[str]:
        try:
            raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError:
            return []
        return [a.decode("utf-8", "replace") for a in raw.split(b"\0")[:-1]]

    def cwd(self, pid: int) -> str:
        try:
            return os.readlink(f"/proc/{pid}/cwd")
        except OSError:
            return ""


def source() -> "_Mac | _Linux | None":
    if sys.platform == "darwin":
        return _Mac()
    return _Linux() if sys.platform.startswith("linux") else None


@dataclass
class Sample:
    table: dict[int, Proc]
    started: list[Proc]
    unread: int
    seconds: float
    cpu_s: float
    polls: int


def take_sample(src: "_Mac | _Linux", seconds: float, stop: Callable[[], bool] = lambda: False) -> Optional[Sample]:
    """Every process start seen in `seconds`; None when stopped early."""
    table = {p.pid: p for p in (src.read(pid) for pid in src.pids()) if p}
    known = set(table) | src.pids()
    started: list[Proc] = []
    fresh: list[tuple[Proc, float]] = []
    unread = polls = 0
    begin, cpu0 = time.monotonic(), time.thread_time()
    while (elapsed := time.monotonic() - begin) < seconds:
        if stop():
            return None
        current = src.pids()
        polls += 1
        # Between fork and exec a process shows its parent's arguments, and during exec none at all; on a busy
        # host that outlasts one poll. Read again until they are its own, for at most a second.
        waiting = []
        for proc, since in fresh:
            if proc.pid not in current:
                continue
            proc.argv = src.argv(proc.pid) or proc.argv
            parent = table.get(proc.ppid)
            if elapsed - since < 1.0 and (not proc.argv or (parent and parent.argv == proc.argv)):
                waiting.append((proc, since))
        fresh = waiting
        for pid in current - known:
            proc_or_none = src.read(pid)
            if proc_or_none is None:
                unread += 1  # ended before it could be read: counted, never attributed
                table.pop(pid, None)  # the number may have belonged to an older process
                continue
            proc_or_none.new = True
            table[pid] = proc_or_none
            started.append(proc_or_none)
            fresh.append((proc_or_none, elapsed))
        known = current
        owed = (time.thread_time() - cpu0) / CPU_SHARE - elapsed
        time.sleep(min(max(POLL_S, owed), 0.25))
    return Sample(table, started, unread, time.monotonic() - begin, time.thread_time() - cpu0, polls)


def chain_of(table: dict[int, Proc], proc: Proc) -> list[Proc]:
    chain, seen = [proc], {proc.pid}
    while (parent := table.get(chain[-1].ppid)) and parent.pid > 1 and parent.pid not in seen:
        chain.append(parent)
        seen.add(parent.pid)
    return chain


@dataclass
class Tally:
    culprit: Culprit
    count: int = 0
    versions: collections.Counter[str] = field(default_factory=collections.Counter)
    shapes: collections.Counter[str] = field(default_factory=collections.Counter)

    def add(self, other: "Tally") -> None:
        self.count += other.count
        self.versions.update(other.versions)
        self.shapes.update(other.shapes)


def tally(sample: Sample, cwd: Callable[[int], str]) -> dict[str, Tally]:
    folders: dict[int, str] = {}
    projects: dict[str, str] = {}

    def folder(pid: int) -> str:
        if pid not in folders:
            folders[pid] = cwd(pid)
        return folders[pid]

    def project_of(script: str) -> str:
        """The project a script lies in; `.git` too, since the home folder and a parent of projects hold `.janitor`."""
        where = os.path.dirname(script)
        if where not in projects:
            root = fleet_scan.find_janitor_root(where) or ""
            projects[where] = root if root and os.path.exists(os.path.join(root, ".git")) else ""
        return projects[where]

    out: dict[str, Tally] = {}
    for proc in sample.started:
        culprit = attribute(chain_of(sample.table, proc), own_pid=os.getpid(), cwd=folder, project_of=project_of)
        if culprit is None:
            continue
        entry = out.setdefault(culprit.key, Tally(culprit))
        entry.add(Tally(culprit, 1, collections.Counter([culprit.version]), collections.Counter([shape(proc.argv)])))
    return out


def _plugins_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "plugins"


def _mods_dir() -> Path:
    return Path.home() / ".config" / "herdr-app" / "mods"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def installed_roots() -> list[Path]:
    """The folder of every installed plugin version and every Herdr mod."""
    plugins = _read_json(_plugins_dir() / "installed_plugins.json").get("plugins")
    entries = [e for group in plugins.values() for e in group] if isinstance(plugins, dict) else []
    roots = {Path(e["installPath"]) for e in entries if isinstance(e, dict) and e.get("installPath")}
    try:
        roots.update(p for p in _mods_dir().iterdir() if p.is_dir())
    except OSError:
        pass  # no Herdr on this machine
    return sorted(roots)


def _needles(text: Sequence[str]) -> list[bytes]:
    """The longest pieces of a command that its source may hold literally, longest first."""
    if len(text) == 1:
        # A shell text: quotes and variables may be written differently in the source, paths and numbers may
        # be filled in at run time. So try whole lines, then the pieces between those.
        parts = [p for cut in (r"\n", r"[\x27\"\\\n`$]", r"[\x27\"\\\n`$]|/\S+|\d+") for p in re.split(cut, text[0])]
        least = 16
    else:  # an argument list: each argument stands alone in the source
        parts, least = list(text[1:]), 12
    return [p.strip().encode() for p in sorted(set(parts), key=len, reverse=True) if len(p.strip()) >= least][:6]


def find_inline_owner(
    text: Sequence[str], roots: Iterable[Path], *, max_files: int = 20_000, max_bytes: int = 512 << 20,
    deadline: float | None = None,
) -> Optional[Culprit]:
    """The ONE installed plugin or mod whose source holds this command; None when none or several do.

    Also None when a limit or the deadline (a `time.monotonic()` value) stops the search: without the
    rest, "only one" is not proven.
    """
    return _search_inline_owner(text, roots, max_files=max_files, max_bytes=max_bytes, deadline=deadline)[0]


def _search_inline_owner(
    text: Sequence[str], roots: Iterable[Path], *, max_files: int = 20_000, max_bytes: int = 512 << 20,
    deadline: Optional[float] = None,
) -> tuple[Optional[Culprit], bool]:
    """(owner, searched to the end). `deadline` is a `time.monotonic()` value, looked at before each file."""
    needles = _needles(text)
    if not needles:
        return None, True
    owners: list[set[str]] = [set() for _ in needles]
    files = size = 0
    for root in roots:
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d not in ("node_modules", ".git", "target", "tests", "docs", "__pycache__")]
            for name in names:
                # Of the JSON files only manifests hold commands; the data files are most of the bytes.
                if not name.endswith((*_SCRIPT_EXT, "hooks.json", "plugin.json", "mcp.json")):
                    continue
                if deadline is not None and time.monotonic() >= deadline:
                    return None, False
                try:
                    path = os.path.join(folder, name)
                    length = os.path.getsize(path)
                    if length > 4 << 20:
                        continue
                    files, size = files + 1, size + length
                    if files > max_files or size > max_bytes:
                        return None, False
                    with open(path, "rb") as handle:
                        data = handle.read()
                except OSError:
                    continue
                for needle, owner in zip(needles, owners):
                    if needle in data:
                        owner.add(str(root))
    for needle, owner in zip(needles, owners):  # the longest piece first
        found = {c.key: c for c in (_plugin_or_mod(f"{root}/") for root in owner) if c}
        if len(found) == 1:
            # The proving piece goes back in memory with the answer; `name_inline` keeps only its hash.
            return replace(next(iter(found.values())), text=(needle.decode("utf-8", "replace"),)), True
    return None, True


def _slug(source_field: object) -> str:
    """`owner/repo` from a manifest `repository` or a marketplace `source`, in any of their written forms."""
    if isinstance(source_field, dict):
        repo = source_field.get("repo")
        if isinstance(repo, str) and re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
            return repo
        source_field = source_field.get("url")
    url = source_field if isinstance(source_field, str) else ""
    return env_detect.github_slug(url.removeprefix("git+")) or ""


def repo_of(culprit: Culprit) -> str:
    """The GitHub repository of a plugin: its manifest, else its marketplace entry.

    Not `branch_protection_lib.detect_repo_slug`: that falls back to the git remote of the folder, and a
    plugin cache inside a versioned ~/.claude would then name the owner's own settings repository.
    """
    if culprit.kind != "plugin" or "@" not in culprit.name:
        return ""  # a Herdr mod's manifest names no repository
    plugin, _, market = culprit.name.rpartition("@")
    root = _plugins_dir() / "cache" / market / plugin / culprit.version
    slug = _slug(_read_json(root / ".claude-plugin" / "plugin.json").get("repository"))
    if slug:
        return slug
    known = _read_json(_plugins_dir() / "known_marketplaces.json").get(market)
    if not isinstance(known, dict):
        return ""
    folder = Path(str(known.get("installLocation") or _plugins_dir() / "marketplaces" / market))
    listed = _read_json(folder / ".claude-plugin" / "marketplace.json").get("plugins")
    for entry in listed if isinstance(listed, list) else []:
        if isinstance(entry, dict) and entry.get("name") == plugin:
            src = entry.get("source")
            # A relative path means the plugin lives inside the marketplace's own repository.
            return _slug(known.get("source")) if isinstance(src, str) and src.startswith(".") else _slug(src)
    return ""


# ---------------------------------------------------------------- telling the culprit


def _heartbeat_is_live(folder: str) -> bool:
    """A janitor heartbeat fired in this project lately, so a session there will show a new finding."""
    try:
        beat = os.path.getmtime(os.path.join(folder, ".janitor", "logs", "heartbeat-fires.log"))
    except OSError:
        return False
    return time.time() - beat <= HEARTBEAT_FRESH_S


def _janitor_project() -> str:
    """The main checkout of the janitor's own repository among the folders Claude Code knows; "" when there is none."""
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    known = _read_json((Path(config) if config else Path.home()) / ".claude.json").get("projects")
    found = [
        folder for folder in (known if isinstance(known, dict) else {})
        # `.git` as a folder, not a file: a linked worktree of the repository goes away with its branch.
        if os.path.isdir(os.path.join(folder, ".janitor")) and os.path.isdir(os.path.join(folder, ".git"))
        and _read_json(Path(folder) / ".claude-plugin" / "plugin.json").get("name") == JANITOR
    ]
    # Several clones: one where a heartbeat fired lately is the one somebody will read.
    return max(found, key=_heartbeat_is_live, default="")


def tell(culprit: Culprit, message: str, *, again: str = "") -> str:
    """Send one notice to whoever can act on it. Returns what was done, for the daemon log."""
    if culprit.name == JANITOR:
        # src "daemon" is the source the ticket system maps to the janitor's own repair agents. The project is named
        # because the daemon's own is whichever project spawned it, so the finding landed there (TRDD-JA7BSWQK).
        home = _janitor_project()
        findings_ledger.record(sev="HIGH", code=CODE_JANITOR, src="daemon", msg=message, project_dir=home or None)
        if home:
            return "janitor finding"
        pushed = notify.push(sev="HIGH", code=CODE_JANITOR, project="this machine", summary=message)
        return f"janitor finding, push {pushed}"
    code = CODE_PLUGIN if culprit.kind in ("plugin", "mod") else CODE_OTHER
    if culprit.kind == "session":
        root = fleet_scan.find_janitor_root(culprit.folder)
        if root:
            findings_ledger.record(sev="MEDIUM", code=CODE_SESSION, src="spawn-watch", msg=message, project_dir=root)
            return "project finding"
        code = CODE_SESSION  # no janitor in that folder: nobody would read a finding written there
    if culprit.kind == "script" and culprit.folder:
        # A script inside a project is that project to fix: a finding there, which its next heartbeat shows.
        findings_ledger.record(sev="HIGH", code=CODE_OTHER, src="spawn-watch", msg=message, project_dir=culprit.folder)
        if _heartbeat_is_live(culprit.folder):
            return "project finding"
        pushed = notify.push(sev="HIGH", code=CODE_OTHER, project=os.path.basename(culprit.folder), summary=message)
        return f"project finding, push {pushed}"
    slug = repo_of(culprit)
    if slug:
        # file_finding refuses another owner's repository, a repeat and a mention.
        outcome, _detail = cross_project_issue.file_finding(
            slug=slug, code=code, key=f"{culprit.name}/{culprit.version}{again}",
            title=f"Process storm: {culprit.label} starts too many processes",
            detail=f"{message}.\n\nCounted by polling the process list for {SAMPLE_S:.0f} s per sample. "
                   "Very short processes are missed, so the real number is higher.",
            detector="spawn-watch", observed_in="the janitor daemon",
        )
        if outcome in ("filed", "duplicate"):
            return f"issue {outcome}"
    findings_ledger.record(sev="HIGH", code=code, src="daemon", msg=message, actor="human")
    pushed = notify.push(sev="HIGH", code=code, project="this machine", summary=message)
    return f"finding, push {pushed}"


# ---------------------------------------------------------------- one run


def judge(
    saved: dict[str, Any], tallies: dict[str, Tally], sample: Sample, now: float,
    send: Callable[..., str], log: Callable[[str], None],
) -> dict[str, Any]:
    """Add this sample to the history, send the notices that are due, return the new state."""
    total = len(sample.started) + sample.unread
    rates = {k: round(t.count / sample.seconds, 1) for k, t in tallies.items()}
    samples: list[dict[str, Any]] = [*saved.get("samples", []), {"ts": now, "rates": {k: r for k, r in rates.items() if r >= STORM_RATE}}]
    samples = samples[-SESSION_SAMPLES:]
    notices = {k: v for k, v in saved.get("notices", {}).items() if now - max(v["told"], v.get("ended") or 0) < 30 * 86400}
    for ident, record in notices.items():
        if rates.get(record["key"], 0.0) < limits_for(record["key"])[0]:
            record["ended"] = record.get("ended") or now
    for key, entry in tallies.items():
        if not is_storm(samples, key):
            continue
        version = entry.versions.most_common(1)[0][0]
        culprit = replace(entry.culprit, version=version)
        ident = f"{key}|{version}"
        record = notices.get(ident)
        if notice_due(record, now):
            message = notice_text(
                culprit, rates[key], entry.count / max(total, 1), [s for s, _ in entry.shapes.most_common(3)],
                [s["ts"] for s in samples[-limits_for(key)[1]:]],
            )
            returned = bool(record and record.get("ended"))
            again = time.strftime("/again-%Y%m%d", time.localtime(now)) if returned else ""
            log(f"storm: {message} -> {send(culprit, message, again=again)}")
            notices[ident] = {"key": key, "told": now, "ended": None}
        elif record:
            record["ended"] = None  # it came back within a day: still the same storm
    return {"samples": samples, "notices": notices}


def _mark(piece: str) -> list[Any]:
    """[length, hash] of the piece of a command that proved its owner: the state file never holds the text itself."""
    return [len(piece), hashlib.sha256(piece.encode("utf-8", "replace")).hexdigest()]


def _holds(text: Sequence[str], mark: list[Any]) -> bool:
    """True when the marked piece is somewhere in this command."""
    size, digest = mark
    whole = "\n".join(text)
    return any(_mark(whole[i : i + size])[1] == digest for i in range(len(whole) - size + 1))


def _remember(store: dict[str, Any], digest: str, value: Any) -> None:
    store.pop(digest, None)  # newest last, so the oldest is dropped first
    store[digest] = value
    while len(store) > CACHE_MAX:
        del store[next(iter(store))]


def name_inline(tallies: dict[str, Tally], seconds: float, cache: Optional[dict[str, Any]] = None) -> dict[str, Tally]:
    """Give an unnamed inline command over the limit its plugin's name, when exactly one plugin holds it.

    `cache` is kept between beats: `owners` holds the answer of each finished search (an owner by command digest,
    "nobody" by digest and searched pieces), `tried` the time of each cut one, `nobody` the time of each finished one
    that named nobody. All searches of a beat share one time budget. Commands never searched go first, then those
    searched longest ago, so neither a slow command nor one whose numbers change at every beat, and which is
    therefore searched again every time, can starve the others.
    """
    cache = {} if cache is None else cache
    out = {k: t for k, t in tallies.items() if t.culprit.kind != "inline"}
    inline = [(k, t) for k, t in tallies.items() if t.culprit.kind == "inline"]
    inline.sort(key=lambda item: max(cache.get(store, {}).get(item[1].culprit.name, 0.0) for store in ("tried", "nobody")))
    deadline = time.monotonic() + SEARCH_BUDGET_S
    roots: Optional[list[Path]] = None
    searched = False
    for key, entry in inline:
        owner = None
        if entry.count / seconds >= STORM_RATE:
            if roots is None:
                roots = installed_roots()
                listed = hashlib.sha256("\n".join(sorted(map(str, roots))).encode("utf-8", "replace")).hexdigest()
                if cache.get("roots") != listed:  # a plugin came, went or changed version
                    cache.clear()
                    cache.update(roots=listed, owners={}, tried={}, nobody={})
            digest, owners, tried = entry.culprit.name, cache["owners"], cache["tried"]
            hit = owners.get(digest)
            # WHY (TRDD-JA7BSWQK): the digest blanks quoted strings, paths and digits, so another command can share it.
            # A remembered owner counts only when the piece of source that proved it is in THIS command too. A
            # "nobody" counts only for the same searched pieces, and has its own key so it never replaces an owner.
            pieces = hashlib.sha256(b"\n".join(_needles(entry.culprit.text))).hexdigest()
            unowned = f"{digest} {pieces}"
            if hit and len(hit) > 4 and _holds(entry.culprit.text, hit[4]):
                owner = Culprit(hit[3], hit[0], hit[1], version=hit[2])
            elif unowned not in owners and time.monotonic() < deadline:
                owner, finished = _search_inline_owner(entry.culprit.text, roots, deadline=deadline)
                if finished:
                    tried.pop(digest, None)
                    answer = [owner.name, owner.label, owner.version, owner.kind, *map(_mark, owner.text)] if owner else None
                    _remember(owners, digest if owner else unowned, answer)
                    if owner is None:
                        _remember(cache.setdefault("nobody", {}), digest, time.time())
                elif not searched or time.monotonic() < deadline:
                    # Cut with the whole budget, or by its own limit: it goes to the back. One that only got
                    # what another left keeps its place, so that it gets a whole budget next.
                    _remember(tried, digest, time.time())
                searched = True
        if owner is None:
            out[key] = entry
            continue
        entry.versions = collections.Counter({owner.version: entry.count})
        out.setdefault(owner.key, Tally(owner)).add(entry)
    return out


def run_once(stop: Callable[[], bool] = lambda: False) -> None:
    """The daemon chore: one sample, one judgement. Does nothing when switched off or on another platform."""
    if not state.is_truthy_env(ENABLED_OPTION, True):
        return
    src = source()
    sample = take_sample(src, SAMPLE_S, stop) if src else None
    if src is None or sample is None:
        return
    path = gs.global_state_dir() / STATE_NAME
    saved = _read_json(path)
    cache = saved.get("inline_owners")
    cache = cache if isinstance(cache, dict) else {}
    tallies = name_inline(tally(sample, src.cwd), sample.seconds, cache)

    def log(line: str) -> None:
        state.log_line("daemon", f"spawn-watch: {line}")

    total = len(sample.started) + sample.unread
    log(f"{total / sample.seconds:.0f} starts/s, {sample.unread} unread, {sample.cpu_s / sample.seconds:.0%} of a core")
    saved = judge(saved, tallies, sample, time.time(), tell, log)
    state.atomic_write(path, json.dumps({**saved, "inline_owners": cache}))


def main() -> int:
    """Print one sample's largest culprits. Tells nobody and writes nothing."""
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else SAMPLE_S
    src = source()
    sample = take_sample(src, seconds) if src else None
    if src is None or sample is None:
        print("spawn-watch: this platform is not supported")
        return 1
    raw = tally(sample, src.cwd)
    begin = time.monotonic()
    tallies = name_inline(raw, sample.seconds)
    total = len(sample.started) + sample.unread
    known = sum(t.count for t in tallies.values())
    print(f"{total} starts in {sample.seconds:.1f} s, {sample.unread} unread, {len(sample.started) - known} unattributed, "
          f"{sample.polls} polls, {sample.cpu_s / sample.seconds:.1%} of a core, naming {time.monotonic() - begin:.1f} s")
    for entry in sorted(tallies.values(), key=lambda t: -t.count)[:10]:
        shapes = ", ".join(s for s, _ in entry.shapes.most_common(3))
        print(f"{entry.count:5d} {entry.count / sample.seconds:6.1f}/s  {entry.culprit.label}  [{shapes}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
