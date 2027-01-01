"""Read-only classification of the pre-commit gate wiring: managed, repo-owned or unverified (TRDD-DLU7IZG2, janitor#400).

Shared by scripts/shield_hook.py (install, ensure, status) and the UserPromptSubmit hook
scripts/hooks/on-prompt-submit-precommit-gate.py, so the two can never disagree about whether the gate is wired.
WHY one module: the prompt hook used to accept a stub-name substring or an engine mention in any sibling file, and that
let a tracked hook whose normal successful path exits before the appended scan read as "gate present" (janitor#400).

It only reads files and asks git whether a folder is tracked; it never runs a hook program and never parses shell
control flow. It identifies wiring, it does not prove that a scan ran. Stdlib only (plus exe_path), because the
prompt hook imports it on its slow path.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from collections.abc import Iterable
from pathlib import Path

from exe_path import exe

MARKER = "# janitor-shield-hook: installed by /janitor-secrets-shield-scan --install-hook, remove with --uninstall-hook"
HOOK = "pre-commit"
STUB_NAME = "shield-hook-stub.py"
ENGINE_NAME = "staged_secret_scan.py"  # scripts/lib: the janitor commit-time secret engine (TRDD-FNPDFZWU)
ENGINE_REL = "scripts/lib/" + ENGINE_NAME  # the engine the repo-owned launcher runs, at the repository top
REPO_OWNER_DECLARATION = "janitor-gate: provided-by-repo"  # git-hooks/pre-commit: the repository owns the hook wiring
LAUNCHER = "prepare-commit-msg"  # the repo-owned fail-closed secret-scan launcher (contract: git-hooks/prepare-commit-msg)
GATE_MANAGED = "managed"
GATE_REPO_OWNED = "repo-owned"
GATE_INCOMPLETE = "incomplete"  # the pre-commit is managed, the second hook is not there (an installation from before janitor#470)
GATE_UNVERIFIED = "unverified"
# WHY a second hook (janitor#470, TRDD-DZCFY7X3): git runs no pre-commit for a merge without conflicts, a cherry-pick, a rebase pick or a
# commit --no-verify; it runs prepare-commit-msg for all of them. WHY not pre-merge-commit: MERGE_HEAD does not exist yet there, so the
# scan could not tell which lines a published parent already holds and would refuse normal merges.
SECOND_HOOK = LAUNCHER
# Set by the second hook alone. WHY an environment variable and not an argument: the stub in the DATA dir and an older cached plugin
# version refuse an argument they do not know, which would refuse every commit; they ignore this and run the full scan.
STAGE_ENV = "JANITOR_SHIELD_STAGE"
PATH_PREFIX_ENV = "JANITOR_SHIELD_PATH_PREFIX"
# "~" is $HOME: the hook text keeps it as $HOME (resolved when the hook runs), scan-staged expands it.
PATH_PREFIX = ("/opt/homebrew/bin", "/usr/local/bin", "~/.bun/bin", "~/.local/bin")
# WHY a whole comment line: a prose or echo mention of the phrase, a trailing comment on a code line, or a longer token
# must not be able to declare repo ownership; only a line that is nothing but this comment does.
_DECLARATION_LINE = re.compile(r"^[ \t]*#[ \t]*" + re.escape(REPO_OWNER_DECLARATION) + r"(?![\w-])", re.MULTILINE)
# The known fail-closed launcher body (git-hooks/prepare-commit-msg), statement by statement.
_LAUNCHER_STATEMENTS = (
    "set -euo pipefail",
    "cd \"$(git rev-parse --show-toplevel)\"",
    f"uv run python {ENGINE_REL} || {{",
    "echo \"prepare-commit-msg: secret scan blocked the commit (see output above).\"",
    "exit 1",
    "}",
)


def chained_name(hook: str) -> str:
    """The name an existing hook of the project is saved under."""
    return hook + ".pre-janitor"


def hook_text(stub: Path, plugin_root: Path | None, hook: str = HOOK) -> str:
    """The sh text of an installed hook. The stub path is baked in (absolute, quoted).

    The pre-commit text must not change by a byte: every installed hook is recognized by its whole text.
    """
    pin = f" --plugin-root {shlex.quote(str(plugin_root))}" if plugin_root else ""
    stub_q = shlex.quote(str(stub))
    chained = "$hook_dir/" + chained_name(hook)
    stage = "" if hook == HOOK else f"{STAGE_ENV}={hook}; export {STAGE_ENV}\n"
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
        f"{stage}exec {stub_q}{pin}\n"
    )


def read_text(path: Path) -> str | None:
    """The file text, or None when it is not a readable regular file."""
    try:
        return path.read_text(encoding="utf-8") if path.is_file() else None
    except (OSError, UnicodeDecodeError):
        return None


def executable(path: Path) -> bool:
    """True for an existing regular file (not a symlink) with the executable bit set."""
    return path.is_file() and not path.is_symlink() and os.access(path, os.X_OK)


def is_managed_text(text: str, stub: Path, plugin_root: Path | None, hook: str = HOOK) -> bool:
    """True when the hook text is EXACTLY the generated hook, unpinned or pinned to a plugin folder.

    WHY the whole text and not the marker: a wrapper someone edited still carries the marker, and overwriting it
    would silently drop their change. The generated text is the only shape this tool may repair or replace.
    """
    if text == hook_text(stub, None, hook) or (plugin_root is not None and text == hook_text(stub, plugin_root, hook)):
        return True
    # A pinned hook read without knowing its pin (status, the prompt hook): the pin is recovered from the last line and
    # the WHOLE text must still equal the generated one for that pin, so any other edit stays unverified.
    head = f"exec {shlex.quote(str(stub))} --plugin-root "
    lines = text.splitlines()
    last = lines[-1] if lines else ""
    if last.startswith(head):
        try:
            return text == hook_text(stub, Path(shlex.split(last[len(head):])[0]), hook)
        except (ValueError, IndexError):
            return False
    return False


def launcher_statements(text: str) -> list[str]:
    """The launcher non-comment statements, whitespace-normalized, so an indentation or spacing change alone does not decide."""
    return [re.sub(r"\s+", " ", line).strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]


def launcher_ok(text: str, repo: Path) -> bool:
    """True when the launcher is the known fail-closed shape AND the engine it runs exists at the repository top.

    WHY exact statements: a launcher that merely mentions the engine could end in `|| true`, which fails OPEN.
    """
    return launcher_statements(text) == list(_LAUNCHER_STATEMENTS) and (repo / ENGINE_REL).is_file()


def declares_repo_owner(text: str) -> bool:
    """True when the pre-commit carries the owner declaration as a whole comment line."""
    return _DECLARATION_LINE.search(text) is not None


def gate_state(target: Path, repo: Path, stubs: Path | Iterable[Path], plugin_root: Path | None) -> str:
    """managed, incomplete, repo-owned or unverified, from the hook wiring alone; read-only, never runs a hook program.

    incomplete: the pre-commit is the generated one and the second hook is not (janitor#470). It protects plain commits only.

    `target` is the EFFECTIVE hooks folder, `repo` the repository top (the launcher engine is looked up there),
    `stubs` the expected stub path (or several candidate spellings of the same DATA dir).
    WHY wiring identification and not a scan receipt: this says who owns the wiring, it does not prove a scan ran.
    WHY only the effective pre-commit and prepare-commit-msg: an unrelated sibling that mentions the engine (or a
    filename substring, or a comment) says nothing about what git runs on a commit.
    """
    hook = target / HOOK
    text = read_text(hook)
    candidates = [stubs] if isinstance(stubs, Path) else list(stubs)
    if text is not None and executable(hook):
        for stub in candidates:
            if executable(stub) and is_managed_text(text, stub, plugin_root):
                second = target / SECOND_HOOK
                second_text = read_text(second)
                both = second_text is not None and executable(second) and is_managed_text(second_text, stub, plugin_root, SECOND_HOOK)
                return GATE_MANAGED if both else GATE_INCOMPLETE
    launcher = target / LAUNCHER
    launcher_text = read_text(launcher)
    if (
        text is not None
        and declares_repo_owner(text)
        and executable(hook)
        and launcher_text is not None
        and executable(launcher)
        and launcher_ok(launcher_text, repo)
    ):
        return GATE_REPO_OWNED
    return GATE_UNVERIFIED


def tracked(directory: Path, timeout_s: float) -> bool:
    """True when git tracks any file in the folder. Asked from inside the folder, so a core.hooksPath
    that points into another repository is judged by that repository, not by a path prefix."""
    if not directory.is_dir():
        return False
    # Read-only: GIT_OPTIONAL_LOCKS=0 so this never takes .git/index.lock and collides with a commit in flight (janitor#245).
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        # janitor#245: read-only git must not take index.lock
        return subprocess.run([exe("git", env), "-C", str(directory), *args], capture_output=True, text=True, timeout=timeout_s, check=False, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})

    # WHY the work-tree check first: inside a .git folder (the default hooks folder) git is not in any work
    # tree and `ls-files -- .` lists the WHOLE index, which would read as tracked hooks.
    inside = git("rev-parse", "--is-inside-work-tree")
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        return False
    done = git("ls-files", "--", ".")
    return done.returncode == 0 and bool(done.stdout.strip())
