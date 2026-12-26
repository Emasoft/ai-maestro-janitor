#!/usr/bin/env python3
"""Install the janitor pre-commit gate (secret engine + UBS) as a chained git pre-commit hook (TRDD-NYKNE7MY, TRDD-DCAE3039).

    shield_hook.py install   [--repo DIR] [--data-dir DIR] [--plugin-root DIR]
    shield_hook.py ensure    [--repo DIR] [--data-dir DIR] [--plugin-root DIR]   (idempotent install, for the repair agent)
    shield_hook.py uninstall [--repo DIR]
    shield_hook.py status    [--repo DIR] [--data-dir DIR]
    shield_hook.py scan-staged --plugin-root DIR      (what the installed hook runs)

The hook runs the janitor commit-time secret engine, scripts/lib/staged_secret_scan.py, on the index (its report and exit code
are the hook's: the HEAD baseline, the index-read `.janitor-secret-allow` list, and `--print-allow-entries` to write an entry
all live there, and nowhere else), then UBS on the staged code files. Nothing printed holds a secret value.
UBS is bounded by a 900 s timeout, changed with `git config janitor.precommitUbsTimeout <seconds>` (60 to 3600; any other value
refuses); it is a git config key because a plugin option never reaches a commit made outside Claude Code. UBS reads files with a
known extension and extensionless sh/bash scripts. The plugin option precommit_ubs_mode (env CLAUDE_PLUGIN_OPTION_PRECOMMIT_UBS_MODE) is `block`
(default: a critical finding refuses the commit) or `advisory` (a critical finding is printed, the commit goes through; a UBS
error, a timeout or a missing ubs still refuse). In a linked worktree UBS is skipped with a printed line (shared module cache).

`ensure` exit codes: 0 `ok: <hook>` (gate already present, nothing changed) or `installed: <hook>[; chained ...]`;
4 `missing: <tool> (<install hint>)` per absent tool (bun, ubs), nothing changed: a gate that would refuse every commit is never armed;
3 `tracked: <folder>` + manual-review guidance (the hooks folder is git-tracked and the hook is not verified as
managed or repo-owned, so no line is pasted into it); 1 any refusal or error, reason on stderr. Never a silent success.
`ensure` also prints `repo-owned: <hook>` and exits 0 when the repository owns the wiring (its pre-commit declares
`janitor-gate: provided-by-repo` and its prepare-commit-msg runs the engine fail-closed): nothing is changed.
`status` prints `gate-state=managed|repo-owned|unverified`; `installed=yes` only in the managed state.
Chaining: an existing pre-commit is renamed to pre-commit.pre-janitor (a rename, so byte for byte and
mode kept) and the new pre-commit runs it first and honours its exit code. Uninstall renames it back.

Tool lookup: the hook (and scan-staged itself) puts /opt/homebrew/bin, /usr/local/bin, ~/.bun/bin and
~/.local/bin in front of PATH, so a commit from a minimal-PATH process still finds python3, bun and ubs.
JANITOR_SHIELD_PATH_PREFIX replaces that default list (an empty value means no prefix at all).
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE / "lib"))

import transcript_redact  # noqa: E402
from arm_prepare import install_stub, resolve_data_dir  # noqa: E402
from exe_path import exe  # noqa: E402

# WHY imported, not defined here: the prompt hook (scripts/hooks/on-prompt-submit-precommit-gate.py) classifies the same
# wiring, and one shared definition keeps the two from disagreeing about the gate state (TRDD-DLU7IZG2, janitor#400).
from precommit_wiring import (  # noqa: E402
    CHAINED,
    ENGINE_NAME,
    GATE_MANAGED,
    GATE_REPO_OWNED,
    HOOK,
    MARKER,
    PATH_PREFIX,
    PATH_PREFIX_ENV,
    STUB_NAME,
    hook_text,
)
from precommit_wiring import gate_state as _gate_state  # noqa: E402
from precommit_wiring import is_managed_text as _is_managed_text  # noqa: E402
from precommit_wiring import read_text as _read_text  # noqa: E402
from precommit_wiring import tracked as _tracked_dir  # noqa: E402
from staged_secret_scan import ScannerError, _disclose_exemptions, _report, scan_index  # noqa: E402

BUN_INSTALL = "brew install oven-sh/bun/bun"
UBS_INSTALL = "brew install dicklesworthstone/tap/ubs"
UPDATE_JANITOR = "claude plugin update ai-maestro-janitor@ai-maestro-plugins --scope user"
GIT_TIMEOUT_S = 60
PRINT_ENTRIES = "--print-allow-entries"  # the engine's helper that prints a ready allow-list line
ALLOW_FILE = ".janitor-secret-allow"  # the engine's allow-list, at the repository top, read from the index
# Raised from 300 s: the old limit refused a legitimate single-file commit on a large clean file
# (janitor issues #405, #412). Bounded on purpose — a timeout still REFUSES the commit (fail closed), it is never treated as a pass.
UBS_TIMEOUT_S = 900
LOCK_WAIT_S = 120
# The languages UBS analyses (ubs --only); any other staged file is not handed to it.
UBS_EXTENSIONS = frozenset(
    {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".py", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".rs", ".go", ".java", ".kt", ".kts", ".rb", ".swift", ".cs", ".ex", ".exs", ".sh", ".bash", ".php", ".sql"}
)
# UBS would re-download its module cache from these when set (shared per-machine cache, see the ultimate-bug-scanner skill).
UBS_UNSET_ENV = ("UBS_REPO_RAW_BASE", "UBS_AST_GREP_BASE_URL", "UBS_TOON_BASE_URL")
# Plugin option precommit_ubs_mode (plugin.json userConfig): "block" refuses a commit on a UBS critical finding, "advisory" prints it and lets the commit go.
UBS_MODE_ENV = "CLAUDE_PLUGIN_OPTION_PRECOMMIT_UBS_MODE"
UBS_MODES = ("block", "advisory")
KILL_WAIT_S = 10  # how long to wait for the output pipe after the UBS processes were killed
# Git config key for the UBS timeout, with its bounds: a value outside them refuses the commit (see _ubs_timeout_s).
UBS_TIMEOUT_KEY = "janitor.precommitUbsTimeout"
UBS_TIMEOUT_MIN_S = 60
UBS_TIMEOUT_MAX_S = 3600
# A first line that runs sh or bash, directly or through env: such a file is shell code even with no extension (janitor#432).
SHELL_SHEBANG = re.compile(rb"#![ \t]*(?:\S*/)?(?:env[ \t]+(?:(?:-\S+|[A-Za-z_]\w*=\S*)[ \t]+)*(?:\S*/)?)?(?:ba)?sh(?!\S)")


class HookError(Exception):
    """A refusal that is shown to the user verbatim and ends the command with exit 1."""


# -- git plumbing -------------------------------------------------------------


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run git -C repo with the caller environment (a hook run needs GIT_DIR and GIT_INDEX_FILE kept)."""
    # Read-only: GIT_OPTIONAL_LOCKS=0 so this never takes .git/index.lock and collides with the commit in flight (janitor#245).
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    return subprocess.run([exe("git"), "-C", str(repo), *args], capture_output=True, text=True, timeout=GIT_TIMEOUT_S, check=False, env=env)


def hooks_dir(repo: Path) -> Path:
    """The EFFECTIVE hooks folder: honours core.hooksPath, and in a linked worktree is the shared one."""
    done = _git(repo, "rev-parse", "--path-format=absolute", "--git-path", "hooks")
    if done.returncode != 0:
        raise HookError(f"{repo} is not inside a git repository: {done.stderr.strip()}")
    return Path(done.stdout.strip())


def _tracked(directory: Path) -> bool:
    """True when git tracks any file in the folder (precommit_wiring.tracked, with this tool's git timeout)."""
    return _tracked_dir(directory, GIT_TIMEOUT_S)


def _repo_top(repo: Path) -> Path:
    """The work-tree top of `repo`, or `repo` itself when git names none (a bare repository).

    WHY: the repo-owned launcher runs scripts/lib/staged_secret_scan.py from the repository top, so the classifier must
    look for that engine there; a `--repo` that names a subfolder would otherwise read a real repo-owned gate as unverified.
    """
    done = _git(repo, "rev-parse", "--show-toplevel")
    return Path(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip() else repo


def _is_linked_worktree(repo: Path) -> bool:
    """True in a linked worktree (its git dir differs from the common one)."""
    git_dir = _git(repo, "rev-parse", "--path-format=absolute", "--git-dir")
    common = _git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if git_dir.returncode != 0 or common.returncode != 0:
        raise HookError(f"git could not tell whether {repo} is a linked worktree: {git_dir.stderr.strip()} {common.stderr.strip()}")
    return os.path.realpath(git_dir.stdout.strip()) != os.path.realpath(common.stdout.strip())


# -- tool lookup --------------------------------------------------------------


def _tool_path() -> str:
    """PATH with the Homebrew, bun and ~/.local folders in front, so bun and ubs are found from a minimal-PATH process."""
    default = os.pathsep.join(os.path.expanduser(p) for p in PATH_PREFIX)
    prefix = os.environ.get(PATH_PREFIX_ENV, default)
    return os.pathsep.join(p for p in (prefix, os.environ.get("PATH", "")) if p)


def _missing_tools() -> list[tuple[str, str]]:
    """(tool, install hint) of each tool the gate needs and the hardened PATH does not find."""
    path = _tool_path()
    return [(tool, hint) for tool, hint in (("bun", BUN_INSTALL), ("ubs", UBS_INSTALL)) if shutil.which(tool, path=path) is None]


# -- hook text: hook_text() and the wiring classifier live in scripts/lib/precommit_wiring.py --------------------


def _is_ours(path: Path) -> bool:
    """True when the file is a regular file carrying the marker line."""
    try:
        return path.is_file() and not path.is_symlink() and MARKER in path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return False


# -- install / ensure / uninstall / status -------------------------------------


def _prepare_stubs(plugin_root: Path, data_dir: Path, pin: bool) -> Path:
    """Copy the stub into the DATA dir (and dispatcher-stub.py when absent and the hook is unpinned); return the stub path."""
    stub = install_stub(plugin_root, data_dir, STUB_NAME)
    if not pin and not (data_dir / "dispatcher-stub.py").is_file():
        # Only when absent: that file is the heartbeat cron entry point, and an install of this hook must not overwrite (or downgrade) it.
        # The stub verifies the cached version with dispatcher-stub.py routines, loaded from beside it.
        install_stub(plugin_root, data_dir)
    return stub


def _write_hook(target: Path, stub: Path, plugin_root: Path, pin: bool) -> str:
    """Write the chained hook into the (untracked) hooks folder and return the `installed: ...` line."""
    hook = target / HOOK
    chained = target / CHAINED
    if hook.is_symlink() or (hook.exists() and not hook.is_file()):
        raise HookError(f"refused: {hook} is a symlink or not a regular file, so it cannot be chained safely; nothing was changed.")
    text = _read_text(hook)
    # WHY the exact managed text and not the marker: a wrapper someone edited still carries the marker, and replacing it
    # would drop their change. A modified wrapper is chained as the original instead, byte for byte.
    ours = text is not None and _is_managed_text(text, stub, plugin_root if pin else None)
    if hook.exists() and not ours and chained.exists():
        # WHY refuse: renaming would overwrite the saved original, losing it for good.
        raise HookError(f"refused: {hook} exists and so does {chained}; chaining would overwrite {chained}. Resolve by hand; nothing was changed.")
    target.mkdir(parents=True, exist_ok=True)
    tmp = target / f".{HOOK}.janitor-tmp.{os.getpid()}"
    tmp.write_text(hook_text(stub, plugin_root if pin else None), encoding="utf-8")
    tmp.chmod(0o755)
    try:
        if hook.exists() and not ours:
            os.rename(hook, chained)  # a rename keeps the original bytes and mode exactly
        os.replace(tmp, hook)
    finally:
        tmp.unlink(missing_ok=True)
    return f"installed: {hook}" + (f"; chained the existing hook as {chained}" if chained.exists() else "")


def cmd_install(repo: Path, data_dir: Path, plugin_root: Path, pin: bool) -> int:
    """Install the chained hook; idempotent; refuses a tracked hooks folder and a hook it cannot chain."""
    target = hooks_dir(repo)
    if _tracked(target):
        # WHY first, before any write: a tracked hooks folder (husky style) belongs to the project, and writing there
        # edits the project tree for every cloner. WHY no "add this line" recipe any more (janitor#400): a line appended
        # after the existing checks never runs when the hook exits 0 on its normal successful path, so the recipe could
        # leave the shield unreachable while looking installed. Only a human who reads the hook can place the call.
        print(f"refused: the hooks folder {target} holds git-tracked files; nothing was written there.")
        print(f"  review {target / HOOK} by hand: the shield must run on every path that ends in a successful commit,")
        print("  not only after the last check; `status` reports gate-state (managed, repo-owned or unverified).")
        # WHY no stub install here: a refusal must change nothing at all, not even the DATA dir.
        return 1
    stub = _prepare_stubs(plugin_root, data_dir, pin)
    print(_write_hook(target, stub, plugin_root, pin))
    return 0


def _lock(data_dir: Path) -> int:
    """Take the machine-wide install lock; return its fd (closing it releases the lock)."""
    lock_dir = data_dir / "global-state"
    lock_dir.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_dir / "precommit-gate-install.lock", os.O_RDWR | os.O_CREAT, 0o600)
    deadline = time.monotonic() + LOCK_WAIT_S
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            if time.monotonic() > deadline:
                os.close(fd)
                raise HookError(f"refused: another install held {lock_dir / 'precommit-gate-install.lock'} for more than {LOCK_WAIT_S}s; nothing was changed.") from None
            time.sleep(0.1)


def cmd_ensure(repo: Path, data_dir: Path, plugin_root: Path, pin: bool) -> int:
    """Idempotent install: 0 ok/installed/repo-owned, 3 tracked hooks folder not verified (manual review), 4 a tool is missing, HookError (exit 1) otherwise."""
    target = hooks_dir(repo)
    stub_path = data_dir / STUB_NAME
    pinned_root = plugin_root if pin else None
    # WHY a flock: many repos share one hooks folder (core.hooksPath) and one DATA dir, and the repair agents of
    # several sessions run at once; two unlocked installs could rename each other's temp file or chain the janitor hook onto itself.
    fd = _lock(data_dir)
    try:
        state = _gate_state(target, _repo_top(repo), stub_path, pinned_root)
        if state == GATE_MANAGED:
            print(f"ok: {target / HOOK}")
            return 0
        if state == GATE_REPO_OWNED:
            # WHY no change: the repository owns its pre-commit and its fail-closed launcher; rewriting them would edit the project tree.
            print(f"repo-owned: {target / HOOK} (the repository owns the hook wiring; the launcher runs the secret scan, nothing was changed)")
            return 0
        # WHY before anything is written: a gate whose bun or ubs is missing refuses every commit in the repo, so it is not armed.
        # The install of the tools comes with increment 2; until then the caller reports the missing tool and the hint.
        absent = _missing_tools()
        if absent:
            for tool, hint in absent:
                print(f"missing: {tool} ({hint})")
            return 4
        stub = _prepare_stubs(plugin_root, data_dir, pin)
        state = _gate_state(target, _repo_top(repo), stub, pinned_root)
        if state == GATE_MANAGED:
            # The pre-commit already names the stub (the owner added the line) and only the DATA-dir stub was missing.
            print(f"ok: {target / HOOK}")
            return 0
        if state == GATE_REPO_OWNED:
            print(f"repo-owned: {target / HOOK} (the repository owns the hook wiring; the launcher runs the secret scan, nothing was changed)")
            return 0
        if _tracked(target):
            # WHY no add recipe: an unverified tracked hook must be read by a human first; pasting a line into it could run the
            # shield after a check that never fails, which is exactly the unreachable-scanner case this classification exists for.
            print(f"tracked: {target}")
            print(f"  review {target / HOOK} by hand: the shield runs only when the hook reaches its last command on a successful path.")
            print("  `status` reports the gate state (gate-state=unverified here).")
            return 3
        print(_write_hook(target, stub, plugin_root, pin))
        return 0
    finally:
        os.close(fd)


def cmd_uninstall(repo: Path) -> int:
    """Remove the janitor hook and put the original back under its own name, byte for byte."""
    target = hooks_dir(repo)
    hook = target / HOOK
    chained = target / CHAINED
    if not _is_ours(hook):
        raise HookError(f"refused: {hook} was not installed by the janitor (no marker line); nothing was changed.")
    hook.unlink()
    if chained.exists():
        os.rename(chained, hook)
    print(f"uninstalled: {hook}" + (" (original hook restored)" if hook.exists() else ""))
    return 0


def cmd_status(repo: Path, data_dir: Path) -> int:
    """Print the state as key=value lines; read-only, so it exits 0 in every gate state."""
    target = hooks_dir(repo)
    yes_no = {True: "yes", False: "no"}
    state = _gate_state(target, _repo_top(repo), data_dir / STUB_NAME, None)
    print(f"hooks-dir={target}")
    # WHY installed means managed only: a repo-owned or unverified hook is not this tool's install, whatever its marker says.
    print(f"installed={yes_no[state == GATE_MANAGED]}")
    print(f"gate-state={state}")
    print(f"chained={yes_no[(target / CHAINED).exists()]}")
    print(f"tracked-hooks-dir={yes_no[_tracked(target)]}")
    print(f"stub={yes_no[(data_dir / STUB_NAME).is_file()]}")
    return 0


# -- scan-staged (run by the hook) --------------------------------------------


def _staged(repo: Path) -> list[tuple[str, str]]:
    """(index blob sha, path) of every staged added/copied/modified file, from the live index (GIT_INDEX_FILE honoured)."""
    # GIT_OPTIONAL_LOCKS=0: the commit that runs this hook holds the index lock (janitor#245); GIT_INDEX_FILE etc. stay inherited.
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    done = subprocess.run(
        [exe("git"), "diff", "--cached", "--raw", "-z", "--no-renames", "--no-abbrev", "--diff-filter=ACM"],
        cwd=repo,
        capture_output=True,
        timeout=GIT_TIMEOUT_S,
        check=False,
        env=env,
    )
    if done.returncode != 0:
        raise HookError("git diff --cached failed, so the staged content cannot be listed")
    fields = done.stdout.decode("utf-8", "surrogateescape").split("\0")
    out: list[tuple[str, str]] = []
    for i in range(0, len(fields) - 1, 2):
        meta, path = fields[i].split(), fields[i + 1]
        if meta[1] == "160000":  # a submodule pointer has no blob to scan
            continue
        out.append((meta[3], path))
    return out


def _require_scanner(plugin_root: Path) -> None:
    """Refuse, naming the fix, when bun or the plugin files the secret engine needs are missing."""
    scanner = plugin_root / "scripts" / "shield_scan" / "scan.ts"
    engine = plugin_root / "scripts" / "lib" / ENGINE_NAME
    # WHY fail closed, and WHY each message carries install + proceed: this gate will sit in many repos;
    # a bare "scanner missing" leaves the committer stuck, and a silent pass defeats the gate.
    if shutil.which("bun", path=_tool_path()) is None:
        raise HookError(f"commit REFUSED, bun is not on PATH.\n  install it:  {BUN_INSTALL}\n  then proceed: run the same `git commit` again.")
    for needed in (scanner, engine):
        if not needed.is_file():
            raise HookError(f"commit REFUSED, the shield scanner is missing ({needed}).\n  install it:  {UPDATE_JANITOR}\n  then proceed: run the same `git commit` again.")


def _secret_scan(repo: Path) -> int:
    """The secret part of the gate: the janitor commit-time engine (staged_secret_scan.scan_index) on the index, with the engine's own report.

    WHY a thin wrapper and not a scanner of our own: the engine already owns the staged-blob export, the HEAD baseline, the
    index-read `.janitor-secret-allow` list and the report text; a second copy of that logic and of the allow-list format would drift.
    0 clean, 1 a secret was found, 2 the scan could not run (also a refusal: a scan that did not run is not a clean scan).
    """
    # WHY no PATH write here: the installed hook text already exports the hardened PATH before this runs (hook_text), and
    # transcript_redact.resolve_bun falls back to the standard bun locations; writing os.environ is flagged as env injection.
    try:
        res = scan_index(_toplevel(repo))
    except (ScannerError, transcript_redact.RedactionUnavailable) as exc:
        print(f"BLOCKED: the secret scan could not run — {exc}")
        return 2
    except Exception as exc:  # noqa: BLE001 - fail closed; the type name only, the message could quote file text
        print(f"BLOCKED: the secret scan stopped on an internal error ({type(exc).__name__})")
        return 2
    _disclose_exemptions(res)
    if res.findings:
        _report(res.findings, res.pre_existing)
        # WHY this line: only an unchanged line already in HEAD passes on its own; an edited or new fixture line blocks, and the
        # committer needs the way to record a reviewed fake (the engine's allow-list, read from the index).
        print(f"If the value is a fake test fixture, run staged_secret_scan.py {PRINT_ENTRIES}, review the printed entry, add it to {ALLOW_FILE} and stage that file.")
        return 1
    if res.pre_existing:
        print(f"clean · {res.pre_existing} pre-existing finding(s) already at HEAD, not blocking")
    return 0


def _toplevel(repo: Path) -> Path:
    """The work-tree top of the repository the hook runs in."""
    done = _git(repo, "rev-parse", "--show-toplevel")
    if done.returncode != 0 or not done.stdout.strip():
        raise HookError(f"{repo} is not inside a git repository: {done.stderr.strip()}")
    return Path(done.stdout.strip())

def _ubs_timeout_s(repo: Path) -> int:
    """The UBS timeout in seconds: git config janitor.precommitUbsTimeout, else UBS_TIMEOUT_S.

    WHY a git config key and not a plugin option (janitor#405): git starts this hook, so it sees only what the committing
    process inherited; a plugin option never reaches a commit made from a plain terminal, a GUI client or cron.
    WHY refuse and never fall back: a typo must not silently become the default, 0 s or an endless hang.
    """
    done = _git(repo, "config", "--get", UBS_TIMEOUT_KEY)
    if done.returncode == 1:  # the key is not set
        return UBS_TIMEOUT_S
    value = done.stdout.strip()
    if done.returncode == 0 and value.isascii() and value.isdigit() and UBS_TIMEOUT_MIN_S <= int(value) <= UBS_TIMEOUT_MAX_S:
        return int(value)
    raise HookError(
        f"commit REFUSED, git config {UBS_TIMEOUT_KEY}={value!r} is not a whole number of seconds from {UBS_TIMEOUT_MIN_S} to {UBS_TIMEOUT_MAX_S}.\n"
        f"  then proceed: fix or remove it (git config --unset {UBS_TIMEOUT_KEY}) and run the same `git commit` again."
    )


def _is_ubs_code(file: Path) -> bool:
    """True when UBS should scan this file: a known extension, or no extension and a sh/bash shebang (janitor#432)."""
    if not file.is_file():
        return False
    if file.suffix:
        return file.suffix.lower() in UBS_EXTENSIONS
    try:
        with file.open("rb") as handle:
            first_line = handle.readline(256)
    except OSError as exc:
        # WHY refuse: a file that cannot be read cannot be ruled out as code, and skipping it would be a hole in the gate.
        raise HookError(f"commit REFUSED, {file} is staged but cannot be read ({type(exc).__name__}).\n  then proceed: make it readable and run the same `git commit` again.") from None
    return SHELL_SHEBANG.match(first_line) is not None


def _kill_tree(proc: subprocess.Popen[str]) -> None:
    """SIGKILL proc, its process group and every descendant of it (janitor#412).

    WHY descendants and not the group alone: UBS runs its modules under `timeout`, which moves them to a process group of
    their own, so killpg left them running. WHY the snapshot comes first: once a parent dies its children are re-parented
    to pid 1 and can no longer be traced back to this run.
    """
    try:
        table = subprocess.run([exe("ps"), "-A", "-o", "pid=,ppid="], capture_output=True, text=True, errors="replace", timeout=GIT_TIMEOUT_S, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        table = ""
        sys.stderr.write("janitor shield pre-commit: the processes could not be listed, so a UBS child may still be running.\n")
    children: dict[int, list[int]] = {}
    for row in table.splitlines():
        child_field, parent_field = row.split()
        children.setdefault(int(parent_field), []).append(int(child_field))
    descendants: list[int] = []
    todo = [proc.pid]
    while todo:
        found = children.get(todo.pop(), [])
        descendants += found
        todo += found
    # WHY parents first: every pid is already listed, and a parent that outlives its child could start the next UBS module.
    # The group comes first of all, for members started after the listing; `descendants` holds each parent before its children.
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)
    for pid in descendants:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, signal.SIGKILL)


def _name_the_hook(repo: Path) -> None:
    """On a refusal, say which hook file refused and in which repository.

    WHY (janitor#395): a global core.hooksPath runs this gate in repositories that never asked for it, such as a test
    fixture in a temp folder, and the refusal must point at the file that did it.
    """
    try:
        hook = hooks_dir(repo) / HOOK
    except (HookError, OSError, subprocess.SubprocessError):
        return  # the refusal itself is already printed; this line is only a pointer
    sys.stderr.write(f"janitor shield pre-commit: refused by the hook {hook} in repository {repo}\n")


def _hook_notes(repo: Path) -> None:
    """After a successful install or ensure, warn about where the hook landed. Warnings only: never changes the outcome."""
    try:
        target = hooks_dir(repo)
        hook = target / HOOK
        scope = _git(repo, "config", "--show-scope", "--get", "core.hooksPath").stdout.partition("\t")[0]
        if scope in ("global", "system"):
            # WHY (janitor#395): the installer never said that one global hooks folder arms the gate in every repository.
            sys.stderr.write(
                f"note: the hooks folder {target} comes from the {scope} core.hooksPath, so this gate also runs in every repository that sets "
                "none of its own, throwaway test repositories included. Isolate one with: git config core.hooksPath .git/hooks\n"
            )
        top = _repo_top(repo).resolve()
        common = Path(_git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout.strip()).resolve()
        real = hook.resolve()
        # WHY check-ignore must answer exactly 1 (not ignored): the hook text bakes in an absolute home path, so a `git add` of this
        # folder would publish the user name and break every other clone (janitor#394, #411).
        if _is_ours(hook) and real.is_relative_to(top) and not real.is_relative_to(common) and not _tracked(target) and _git(repo, "check-ignore", "-q", str(real)).returncode == 1:
            sys.stderr.write(f"warning: {hook} is inside the work tree and holds an absolute path under your home folder: do not commit it (add it to .git/info/exclude).\n")
    except (HookError, OSError, subprocess.SubprocessError):
        # WHY swallowed: the install already succeeded; a failed advisory question must not turn it into a failure.
        sys.stderr.write("note: the hooks folder could not be checked for where it lies; the install itself succeeded.\n")

def _ubs_scan(repo: Path, items: list[tuple[str, str]]) -> int:
    """Run UBS on the staged code files; 0 pass, 1 blocked (critical finding, UBS error, timeout, or ubs missing)."""
    # WHY the WORKING-TREE copy of each staged path: UBS must run from the real checkout (its module cache is shared per machine,
    # see the ultimate-bug-scanner skill), never from an export in a temp folder. The staged and working copies differ only when
    # the committer staged part of a file; the secret scan above is the one that reads the exact staged bytes.
    # WHY the mode is read and checked before anything else: a typo in the option must refuse, never fall back to a mode the owner did not choose.
    mode = os.environ.get(UBS_MODE_ENV) or "block"
    if mode not in UBS_MODES:
        raise HookError(f"commit REFUSED, {UBS_MODE_ENV}={mode!r} is not one of {UBS_MODES}.\n  then proceed: set the plugin option precommit_ubs_mode to block or advisory and run the same `git commit` again.")
    # WHY read here, before the file list: a bad value must refuse whatever is staged, like a bad mode above.
    timeout_s = _ubs_timeout_s(repo)
    files = sorted(path for _, path in items if _is_ubs_code(repo / path))
    if not files:
        return 0
    if _is_linked_worktree(repo):
        # WHY skip: a scan from a linked worktree rewrites the shared module cache (poisons it when another UBS version ran there).
        sys.stderr.write("janitor shield pre-commit: UBS skipped in a linked worktree (shared module cache); the secret scan ran, run UBS from the main checkout.\n")
        return 0
    tool_path = _tool_path()
    ubs = shutil.which("ubs", path=tool_path)
    if ubs is None:
        raise HookError(f"commit REFUSED, ubs (the Ultimate Bug Scanner) is not on PATH.\n  install it:  {UBS_INSTALL}\n  then proceed: run the same `git commit` again.")
    if any("," in f for f in files):
        # ubs --files takes a comma list, so such a name cannot be passed; skipping it silently would be a hole in the gate.
        raise HookError("commit REFUSED, a staged code file name contains a comma, which `ubs --files` cannot take.\n  then proceed: rename the file and run the same `git commit` again.")
    # WHY these env settings: no auto-update (a hook must not fetch code), and no alternate download bases (a poisoned env must not redirect the module fetch).
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k not in UBS_UNSET_ENV}
    env.update({"PATH": tool_path, "UBS_NO_AUTO_UPDATE": "1", "NO_COLOR": "1"})
    # WHY a second run after exit 2 (janitor#447): on a loaded host UBS could not start one of its helpers ("Operation not permitted"),
    # ended with a partial scan, and a clean commit was refused. Exit 1 (a finding) is never run again, and a second exit 2 refuses.
    output = ""
    returncode = 2  # "scan not completed" until a run says otherwise, so a path that sets nothing refuses
    for attempt in (1, 2):
        # start_new_session: UBS runs module children; on a timeout the whole group of THIS child is killed, nothing else.
        proc = subprocess.Popen(
            [ubs, "--files", ",".join(files), "--format=text"], cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", env=env, start_new_session=True
        )
        try:
            output, _ = proc.communicate(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            try:
                # WHY bounded: a process that escaped the kill (its parent had already exited) may still hold the pipe open.
                proc.communicate(timeout=KILL_WAIT_S)
            except subprocess.TimeoutExpired:
                sys.stderr.write("janitor shield pre-commit: a UBS child process survived the kill and may still be running.\n")
            sys.stderr.write(
                f"janitor shield pre-commit: commit REFUSED, UBS did not finish in {timeout_s}s on: {', '.join(files)}; a gate that cannot scan blocks.\n"
                f"  then proceed: run the same `git commit` again, or set the limit: git config {UBS_TIMEOUT_KEY} <seconds> "
                f"(now {timeout_s}, from {UBS_TIMEOUT_MIN_S} to {UBS_TIMEOUT_MAX_S}).\n"
            )
            return 1
        returncode = proc.returncode
        if returncode != 2 or attempt == 2:
            break
        sys.stderr.write("janitor shield pre-commit: UBS did not complete its scan (exit 2); running it once more.\n")
    # exit 0 pass; 3 = nothing analysable (not a pass of any file, but nothing to refuse either); 1 critical; 2 error or partial run.
    if returncode == 1 and mode == "advisory":
        # WHY only exit 1 is softened: it is a finding the owner may judge. Exit 2 (error, refused scan, partial run), a timeout and a
        # missing ubs mean the scan did not happen, and an advisory gate that passes an unscanned commit is no gate.
        listed = ", ".join(files)
        sys.stderr.write(f"janitor shield pre-commit: UBS reported critical findings on: {listed} (advisory mode, {UBS_MODE_ENV}=advisory: the commit goes through)\n")
        sys.stderr.write(output)
        return 0
    if returncode in (0, 3):
        return 0
    if returncode == 1:
        reason, remedy = "UBS reported critical findings", "fix the finding, or mark an intended one with `ubs:ignore` in a comment on that line"
    else:
        reason, remedy = "UBS could not complete its scan", "read the UBS error above and repair its cause; this is not a finding in your code"
    sys.stderr.write(f"janitor shield pre-commit: commit REFUSED, {reason} (exit {returncode}) on: {', '.join(files)}\n")
    sys.stderr.write(output)
    sys.stderr.write(f"  {remedy}, then run `git commit` again.\n")
    return 1


def cmd_scan_staged(plugin_root: Path) -> int:
    """Scan the staged content: the secret engine first, then UBS; 0 clean, nonzero blocked (a finding, or a scan that could not complete)."""
    repo = Path.cwd()
    # WHY no inert test (no kill-switch, no DATA-dir check): owner order, the installed gate keeps working whatever the state of the
    # janitor. staged_secret_scan.main() goes inert with exit 0 on either, which is why this calls the engine's scan function instead.
    # WHY before looking at what is staged: a host without bun, or a plugin folder without the scanner, must learn it on the first commit, not on the first commit that has content.
    refused = True  # stays True when a step raises: every exception refuses, so the hook is named for it too
    try:
        _require_scanner(plugin_root)
        items = _staged(repo)
        code = _secret_scan(repo) if items else 0
        if code == 0 and items:
            code = _ubs_scan(repo, items)
        refused = code != 0
        return code
    finally:
        if refused:
            _name_the_hook(repo)


def main() -> int:
    """CLI entry; a HookError prints its text on stderr and exits 1."""
    ap = argparse.ArgumentParser(prog="shield_hook")
    ap.add_argument("command", choices=["install", "ensure", "uninstall", "status", "scan-staged"])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--data-dir", default="")
    ap.add_argument("--plugin-root", default="")
    args = ap.parse_args()
    repo = Path(args.repo).resolve()
    data_dir = Path(args.data_dir) if args.data_dir else resolve_data_dir()
    plugin_root = Path(args.plugin_root) if args.plugin_root else _HERE.parent
    try:
        if args.command in ("install", "ensure"):
            # An explicit --plugin-root pins the hook to that folder (a plugin update then needs a reinstall); the default does not.
            run = cmd_install if args.command == "install" else cmd_ensure
            code = run(repo, data_dir, plugin_root, pin=bool(args.plugin_root))
            if code == 0:
                _hook_notes(repo)
            return code
        if args.command == "uninstall":
            return cmd_uninstall(repo)
        if args.command == "status":
            return cmd_status(repo, data_dir)
        return cmd_scan_staged(plugin_root)
    except HookError as err:
        sys.stderr.write(f"shield-hook: {err}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
