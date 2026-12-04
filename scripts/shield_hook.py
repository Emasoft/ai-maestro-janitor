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
UBS is bounded by a 300 s timeout; the plugin option precommit_ubs_mode (env CLAUDE_PLUGIN_OPTION_PRECOMMIT_UBS_MODE) is `block`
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
import fcntl
import os
import re
import shlex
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
from staged_secret_scan import ScannerError, _disclose_exemptions, _report, scan_index  # noqa: E402

MARKER = "# janitor-shield-hook: installed by /janitor-secrets-shield-scan --install-hook, remove with --uninstall-hook"
HOOK = "pre-commit"
CHAINED = "pre-commit.pre-janitor"
STUB_NAME = "shield-hook-stub.py"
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
ENGINE_NAME = "staged_secret_scan.py"  # scripts/lib: the janitor commit-time secret engine (TRDD-FNPDFZWU), run by the hook as is
ENGINE_REL = "scripts/lib/" + ENGINE_NAME  # the engine the launcher runs, at the repository top
REPO_OWNER_DECLARATION = "janitor-gate: provided-by-repo"  # git-hooks/pre-commit: the repository owns the hook wiring
LAUNCHER = "prepare-commit-msg"  # the repo-owned fail-closed secret-scan launcher
GATE_MANAGED = "managed"
GATE_REPO_OWNED = "repo-owned"
GATE_UNVERIFIED = "unverified"
PATH_PREFIX_ENV = "JANITOR_SHIELD_PATH_PREFIX"
# "~" is $HOME: the hook text keeps it as $HOME (resolved when the hook runs), scan-staged expands it.
PATH_PREFIX = ("/opt/homebrew/bin", "/usr/local/bin", "~/.bun/bin", "~/.local/bin")
# The languages UBS analyses (ubs --only); any other staged file is not handed to it.
UBS_EXTENSIONS = frozenset(
    {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".py", ".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".rs", ".go", ".java", ".kt", ".kts", ".rb", ".swift", ".cs", ".ex", ".exs", ".sh", ".bash", ".php", ".sql"}
)
# UBS would re-download its module cache from these when set (shared per-machine cache, see the ultimate-bug-scanner skill).
UBS_UNSET_ENV = ("UBS_REPO_RAW_BASE", "UBS_AST_GREP_BASE_URL", "UBS_TOON_BASE_URL")
# Plugin option precommit_ubs_mode (plugin.json userConfig): "block" refuses a commit on a UBS critical finding, "advisory" prints it and lets the commit go.
UBS_MODE_ENV = "CLAUDE_PLUGIN_OPTION_PRECOMMIT_UBS_MODE"
UBS_MODES = ("block", "advisory")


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
    """True when git tracks any file in the folder. Asked from inside the folder, so a core.hooksPath
    that points into another repository is judged by that repository, not by a path prefix."""
    if not directory.is_dir():
        return False
    # WHY the work-tree check first: inside a .git folder (the default hooks folder) git is not in any work
    # tree and `ls-files -- .` lists the WHOLE index, which would read as tracked hooks.
    inside = _git(directory, "rev-parse", "--is-inside-work-tree")
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        return False
    done = _git(directory, "ls-files", "--", ".")
    return done.returncode == 0 and bool(done.stdout.strip())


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


# -- hook text ----------------------------------------------------------------


def hook_text(stub: Path, plugin_root: Path | None) -> str:
    """The sh text of the installed pre-commit. The stub path is baked in (absolute, quoted)."""
    pin = f" --plugin-root {shlex.quote(str(plugin_root))}" if plugin_root else ""
    stub_q = shlex.quote(str(stub))
    chained = "$hook_dir/" + CHAINED
    default_prefix = ":".join("$HOME" + p[1:] if p.startswith("~") else p for p in PATH_PREFIX)
    # WHY the PATH export comes first: git runs the hook with the PATH of whoever committed, and a minimal one
    # (an agent harness, a GUI client, cron) has neither python3, bun nor ubs. Every later line, the chained original
    # included, needs them. `${v:+$v:}` avoids a leading colon, which would put the current directory on PATH.
    # WHY ${VAR-default}: only an UNSET variable takes the default, so the tests (and a user) can set it empty.
    # WHY the stub and python3 checks live in the sh text: a missing stub or python3 must not turn into a
    # silent pass, nor into a bare "command not found"; the committer gets the tool, the command, the next step.
    return (
        "#!/bin/sh\n"
        f"{MARKER}\n"
        f"janitor_path=${{{PATH_PREFIX_ENV}-{default_prefix}}}\n"
        'PATH="${janitor_path:+$janitor_path:}$PATH"; export PATH\n'
        "hook_dir=$(dirname \"$0\")\n"
        f"if [ -x \"{chained}\" ]; then\n"
        f"  \"{chained}\" \"$@\" || exit $?\n"
        "fi\n"
        f"if [ ! -x {stub_q} ]; then\n"
        f"  echo \"janitor shield pre-commit: commit REFUSED, the stub {stub} is missing.\" >&2\n"
        "  echo \"  install it:  /janitor-secrets-shield-scan --install-hook   (run in Claude Code, in this repository)\" >&2\n"
        "  echo \"  then proceed: run the same git commit again.\" >&2\n"
        "  exit 1\n"
        "fi\n"
        "if ! command -v python3 >/dev/null 2>&1; then\n"
        "  echo \"janitor shield pre-commit: commit REFUSED, python3 is not on PATH.\" >&2\n"
        "  echo \"  install it:  brew install python\" >&2\n"
        "  echo \"  then proceed: run the same git commit again.\" >&2\n"
        "  exit 1\n"
        "fi\n"
        f"exec {stub_q}{pin}\n"
    )


def _is_ours(path: Path) -> bool:
    """True when the file is a regular file carrying the marker line."""
    try:
        return path.is_file() and not path.is_symlink() and MARKER in path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return False


def _read_text(path: Path) -> str | None:
    """The file text, or None when it is not a readable regular file."""
    try:
        return path.read_text(encoding="utf-8") if path.is_file() else None
    except (OSError, UnicodeDecodeError):
        return None


def _executable(path: Path) -> bool:
    """True for an existing regular file with the executable bit set."""
    return path.is_file() and not path.is_symlink() and os.access(path, os.X_OK)


def _is_managed_text(text: str, stub: Path, plugin_root: Path | None) -> bool:
    """True when the hook text is EXACTLY the generated hook, unpinned or pinned to a plugin folder.

    WHY the whole text and not the marker: a wrapper someone edited still carries the marker, and overwriting it
    would silently drop their change. The generated text is the only shape this tool may repair or replace.
    """
    if text == hook_text(stub, None) or (plugin_root is not None and text == hook_text(stub, plugin_root)):
        return True
    # A pinned hook read without knowing its pin (status): the pin is recovered from the last line and the WHOLE text
    # must still equal the generated one for that pin, so any other edit stays unverified.
    head = f"exec {shlex.quote(str(stub))} --plugin-root "
    last = text.splitlines()[-1] if text.splitlines() else ""
    if last.startswith(head):
        try:
            return text == hook_text(stub, Path(shlex.split(last[len(head):])[0]))
        except (ValueError, IndexError):
            return False
    return False


def _launcher_statements(text: str) -> list[str]:
    """The launcher non-comment statements, whitespace-normalized, so an indentation or spacing change alone does not decide."""
    return [re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]


def _launcher_ok(text: str, repo: Path) -> bool:
    """True when the launcher is the known fail-closed shape AND the engine it runs exists at the repository top.

    WHY exact statements: a launcher that merely mentions the engine could end in `|| true`, which fails OPEN.
    """
    expected = [
        "set -euo pipefail",
        "cd \"$(git rev-parse --show-toplevel)\"",
        f"uv run python {ENGINE_REL} || {{",
        "echo \"prepare-commit-msg: secret scan blocked the commit (see output above).\"",
        "exit 1",
        "}",
    ]
    return _launcher_statements(text) == expected and (repo / ENGINE_REL).is_file()


def _gate_state(target: Path, repo: Path, stub: Path, plugin_root: Path | None) -> str:
    """managed, repo-owned or unverified, from the hook wiring alone; read-only, never runs a hook program.

    WHY wiring identification and not a scan receipt: this says who owns the wiring, it does not prove a scan ran.
    """
    hook = target / HOOK
    text = _read_text(hook)
    if text is not None and _executable(hook) and _executable(stub) and _is_managed_text(text, stub, plugin_root):
        return GATE_MANAGED
    launcher = target / LAUNCHER
    launcher_text = _read_text(launcher)
    if (
        text is not None
        and REPO_OWNER_DECLARATION in text
        and _executable(hook)
        and launcher_text is not None
        and _executable(launcher)
        and _launcher_ok(launcher_text, repo)
    ):
        return GATE_REPO_OWNED
    return GATE_UNVERIFIED


# -- install / ensure / uninstall / status -------------------------------------


def _prepare_stubs(plugin_root: Path, data_dir: Path, pin: bool) -> Path:
    """Copy the stub into the DATA dir (and dispatcher-stub.py when absent and the hook is unpinned); return the stub path."""
    stub = install_stub(plugin_root, data_dir, STUB_NAME)
    if not pin and not (data_dir / "dispatcher-stub.py").is_file():
        # Only when absent: that file is the heartbeat cron entry point, and an install of this hook must not overwrite (or downgrade) it.
        # The stub verifies the cached version with dispatcher-stub.py routines, loaded from beside it.
        install_stub(plugin_root, data_dir)
    return stub


def _tracked_line(stub: Path, plugin_root: Path, pin: bool) -> str:
    """The exact line the owner adds to a tracked pre-commit, after its existing checks."""
    return shlex.quote(str(stub)) + (f" --plugin-root {shlex.quote(str(plugin_root))}" if pin else "") + " || exit $?"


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
        # edits the project tree for every cloner. The owner adds the line by hand instead.
        print(f"refused: the hooks folder {target} holds git-tracked files; nothing was written there.")
        print(f"add this line to {target}/{HOOK}, after the existing checks, to run the shield on staged content:")
        # WHY no stub install here: a refusal must change nothing at all, not even the DATA dir.
        print(f"  {_tracked_line(data_dir / STUB_NAME, plugin_root, pin)}")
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
        state = _gate_state(target, repo, stub_path, pinned_root)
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
        state = _gate_state(target, repo, stub, pinned_root)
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
            print(f"  the managed hook text and the expected {LAUNCHER} launcher are printed by `status` (gate-state=unverified here).")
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
    state = _gate_state(target, repo, data_dir / STUB_NAME, None)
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

def _ubs_scan(repo: Path, items: list[tuple[str, str]]) -> int:
    """Run UBS on the staged code files; 0 pass, 1 blocked (critical finding, UBS error, timeout, or ubs missing)."""
    # WHY the WORKING-TREE copy of each staged path: UBS must run from the real checkout (its module cache is shared per machine,
    # see the ultimate-bug-scanner skill), never from an export in a temp folder. The staged and working copies differ only when
    # the committer staged part of a file; the secret scan above is the one that reads the exact staged bytes.
    # WHY the mode is read and checked before anything else: a typo in the option must refuse, never fall back to a mode the owner did not choose.
    mode = os.environ.get(UBS_MODE_ENV) or "block"
    if mode not in UBS_MODES:
        raise HookError(f"commit REFUSED, {UBS_MODE_ENV}={mode!r} is not one of {UBS_MODES}.\n  then proceed: set the plugin option precommit_ubs_mode to block or advisory and run the same `git commit` again.")
    files = sorted(path for _, path in items if Path(path).suffix.lower() in UBS_EXTENSIONS and (repo / path).is_file())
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
    # start_new_session: UBS runs module children; on a timeout the whole group of THIS child is killed, nothing else.
    proc = subprocess.Popen(
        [ubs, "--files", ",".join(files), "--format=text"], cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", env=env, start_new_session=True
    )
    try:
        output, _ = proc.communicate(timeout=UBS_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        sys.stderr.write(f"janitor shield pre-commit: commit REFUSED, UBS did not finish in {UBS_TIMEOUT_S}s; a gate that cannot scan blocks.\n  then proceed: run the same `git commit` again.\n")
        return 1
    # exit 0 pass; 3 = nothing analysable (not a pass of any file, but nothing to refuse either); 1 critical; 2 error or partial run.
    if proc.returncode == 1 and mode == "advisory":
        # WHY only exit 1 is softened: it is a finding the owner may judge. Exit 2 (error, refused scan, partial run), a timeout and a
        # missing ubs mean the scan did not happen, and an advisory gate that passes an unscanned commit is no gate.
        listed = ", ".join(files)
        sys.stderr.write(f"janitor shield pre-commit: UBS reported critical findings on: {listed} (advisory mode, {UBS_MODE_ENV}=advisory: the commit goes through)\n")
        sys.stderr.write(output)
        return 0
    if proc.returncode in (0, 3):
        return 0
    sys.stderr.write(f"janitor shield pre-commit: commit REFUSED, UBS reported critical findings or could not complete (exit {proc.returncode}) on: {', '.join(files)}\n")
    sys.stderr.write(output)
    sys.stderr.write("  fix the finding, or mark an intended one with `ubs:ignore` in a comment on that line, then run `git commit` again.\n")
    return 1


def cmd_scan_staged(plugin_root: Path) -> int:
    """Scan the staged content: the secret engine first, then UBS; 0 clean, nonzero blocked (a finding, or a scan that could not complete)."""
    repo = Path.cwd()
    # WHY no inert test (no kill-switch, no DATA-dir check): owner order, the installed gate keeps working whatever the state of the
    # janitor. staged_secret_scan.main() goes inert with exit 0 on either, which is why this calls the engine's scan function instead.
    # WHY before looking at what is staged: a host without bun, or a plugin folder without the scanner, must learn it on the first commit, not on the first commit that has content.
    _require_scanner(plugin_root)
    items = _staged(repo)
    if not items:
        return 0
    code = _secret_scan(repo)
    if code != 0:
        return code
    return _ubs_scan(repo, items)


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
        if args.command == "install":
            # An explicit --plugin-root pins the hook to that folder (a plugin update then needs a reinstall); the default does not.
            return cmd_install(repo, data_dir, plugin_root, pin=bool(args.plugin_root))
        if args.command == "ensure":
            return cmd_ensure(repo, data_dir, plugin_root, pin=bool(args.plugin_root))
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
