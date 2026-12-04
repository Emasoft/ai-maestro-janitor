#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""UserPromptSubmit hook — the one-line memory recall INVITE, ON by default.

On every ordinary user prompt, when the agent has a memory corpus in any of the three
scopes (LOCAL + PROJECT + USER), the hook injects ONE fixed line inviting the agent to
run `memgrep` itself before acting. It no longer recalls anything automatically.

History: issue #45 made the hook run `memgrep recall` on the raw prompt and inject the
top-3 note rows, because agents told only to recall often did not. Owner, 2026-12-03,
reversed that: the rows cost ~170-350 tokens on every prompt, re-billed on every later
turn, so the hook now only invites and the agent decides when to recall
("yes, let the agent decide").

Design contract (keep all of these):

  - ON BY DEFAULT. `CLAUDE_PLUGIN_OPTION_MEMORY_AUTORECALL=false|0|no|off` disables the
    whole hook; `CLAUDE_PLUGIN_OPTION_MEMORY_RECALL_INVITE=false` disables the invite.

  - Silent when there is nothing to recall: no memgrep binary, or no note in any scope.
    The corpus check counts ONLY the top-level `*.md` files of the LOCAL memory dir, so
    the PRIVATE user-mem store (`…/memory/user-mem/`) is never read (privacy boundary).

  - Never blocks, never crashes. Cron `[janitor-…]` prompts, slash commands, harness
    notifications and trivial prompts are skipped. Malformed stdin or ANY exception →
    exit 0 with empty stdout, so the user's turn always proceeds.

  - additionalContext is the ONLY channel used, and it carries only the constant invite
    (from OUR code, never from corpus data, naming no memory).
"""

from __future__ import annotations

import json
import os
import subprocess  # git is invoked with a fixed argv (shell=False); no untrusted command string
import sys
from pathlib import Path

# How long the git lookup of the project root may run before the hook gives up.
_TIMEOUT_S = 4.0
# Triviality guard (issue #45). Now that recall is ON by default it fires on every
# user turn, so a sub-threshold prompt ("yes", "ok", "do it", "go", "push") — which
# carries no recall signal — must NOT trigger a recall+injection, or it would add
# noise to every trivial confirmation. Prompts shorter than this are skipped.
_MIN_PROMPT_CHARS = 12

def _load_libs():
    """Import `user_mem_lib` (for find_memgrep + the agent-memdir resolution) and
    `state` (for is_truthy_env), whether running via the plugin (CLAUDE_PLUGIN_ROOT
    set) or directly (tests). Returns (user_mem_lib, state) or (None, None) when
    the libs cannot be found — in which case the hook becomes a no-op rather than
    crashing the session."""
    candidates: list[Path] = []
    plugin_root = os.environ.get("CLAUDE_PLUGIN_ROOT", "").strip()
    if plugin_root:
        candidates.append(Path(plugin_root) / "scripts" / "lib")
    # Fallback: resolve relative to this file (scripts/hooks/ → scripts/lib/).
    candidates.append(Path(__file__).resolve().parent.parent / "lib")
    for lib_dir in candidates:
        if (lib_dir / "user_mem_lib.py").is_file() and (lib_dir / "state.py").is_file():
            sys.path.insert(0, str(lib_dir))
            try:
                import state  # noqa: E402  -- local module, not PyPI
                import user_mem_lib  # noqa: E402  -- local module, not PyPI

                return user_mem_lib, state
            except Exception:  # pragma: no cover - defensive
                return None, None
    return None, None


def _agent_memdir(um, project_dir: str | None) -> Path:
    """The AGENT memory corpus dir: `~/.claude/projects/<slug>/memory/`.

    Derived as the PARENT of the user-mem store so the slug/HOME resolution stays
    in ONE place (user_mem_lib.resolve_user_mem_dir) — the agent corpus is the
    sibling of, and never includes, the private `user-mem/` subtree.
    """
    return um.resolve_user_mem_dir(project_dir=project_dir).parent


def _agent_notes(memdir: Path) -> list[str]:
    """The top-level real NOTE files of the agent corpus — the search set.

    ONLY the direct children of `memdir`; never the `user-mem/` subdirectory.
    Returns absolute paths sorted for determinism. An unreadable dir yields []
    (the caller then no-ops). This is the structural privacy boundary: by handing
    recall explicit FILE paths we guarantee the recursive walk never reaches the
    private user-mem subtree (recall walks directories, not files).

    F15 (wikimem audit 2026-07-07): each file is ALSO filtered through the
    memory_scopes SSOT `is_note_file` — the LOCAL root's TOP-LEVEL files include
    `MEMORY.md`, `memory-index.md`, and the detectors' `*-proposed.md` reports,
    none of which are notes; a proposal report's gloss lines used to be
    rankable and injectable into agent context as if they were memory.
    """
    import memory_scopes  # importable only after _load_libs put lib on sys.path

    try:
        return sorted(
            str(p) for p in memdir.glob("*.md")
            if p.is_file() and memory_scopes.is_note_file(p)
        )
    except OSError:  # pragma: no cover - defensive
        return []


def _scope_pages(root: Path) -> list[str]:
    """The recallable real NOTE pages of a PROJECT or USER memory root.

    The memory system has THREE scopes (TRDD-c77dae09): LOCAL (the agent corpus,
    handled by `_agent_notes` with its user-mem exclusion), PROJECT
    (`<git-root>/.claude/project/memory/`, git-tracked + pushed), and USER (the
    janitor's FIXED data dir — see `_user_memdir`). PROJECT/USER pages may live
    in subdirectories, so the scan recurses — via the memory_scopes SSOT
    `iter_note_files` (F15), which excludes the generated/index files, the
    `*-proposed.md` detector-report family, `.memgrep/`, `.maint-staging/`, and
    the private `user-mem/` subtree. Absolute paths, sorted; an absent or
    unreadable root yields [].
    """
    import memory_scopes  # importable only after _load_libs put lib on sys.path

    return [str(p) for p in memory_scopes.iter_note_files(root)]


def _project_memdir(project_dir: str | None) -> Path | None:
    """The PROJECT-scope memory root: `<git-root>/.claude/project/memory/`, or None
    when the cwd is not in a git repo. In-repo + namespaced under `.claude/` (a
    bare `memory/` collides with the very common GitHub root-folder name; the
    `.claude/project/memory` path is collision-free). Resolved via
    `git rev-parse --show-toplevel` so a worktree / sub-directory cwd still finds
    the repo root."""
    from exe_path import exe  # noqa: E402  -- local module, not PyPI
    cwd = (project_dir or os.getcwd()).strip() or None
    try:
        # Read-only: GIT_OPTIONAL_LOCKS=0 so this never takes .git/index.lock
        # and collides with a concurrent `publish.py` commit (janitor#245).
        git_env = dict(os.environ)
        git_env["GIT_OPTIONAL_LOCKS"] = "0"
        proc = subprocess.run(
            [exe("git"), "rev-parse", "--show-toplevel"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_S,
            check=False,
            env=git_env,
        )
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if proc.returncode != 0:
        return None
    top = proc.stdout.strip()
    return (Path(top) / ".claude" / "project" / "memory") if top else None


def _user_memdir() -> Path:
    """The USER-scope (global) memory root: the janitor's FIXED plugin-DATA dir
    `~/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory/` —
    untouchable, survives plugin updates + `--keep-data` uninstall (NOT a
    `~/.claude/<custom>/` folder a cleanup pass could wipe). Not created.

    Resolved through the `memory_scopes` SSOT (M-11, wikimem audit 2026-07-07 —
    never a re-derived literal), which hard-codes the path EXPLICITLY and NEVER
    reads ``${CLAUDE_PLUGIN_DATA}``: that env var holds the *currently-running*
    plugin's data dir, which is the janitor ONLY inside the janitor's own plugin
    hooks. This is a UserPromptSubmit hook fired in the host session where
    ``CLAUDE_PLUGIN_DATA`` is unset or points at whatever plugin owns the turn —
    not necessarily the janitor — so reading it would route USER recall to the
    wrong plugin's dir. Only called AFTER `_load_libs` put scripts/lib on
    sys.path (user_mem_lib itself imports memory_scopes, so it is importable).
    """
    import memory_scopes  # noqa: PLC0415 — importable only after _load_libs

    return memory_scopes.resolve_user_dir()

# The one-line recall INVITE (TRDD-7B1THXTB). Constant, from OUR code — never from
# corpus data — and it names no memory: the agent decides itself whether to recall.
# Wording is the owner's own (2026-12-03), with the tool name spelled correctly; it
# rides every non-trivial prompt, so keep it to this one line.
_INVITE = (
    "[janitor-memory] You are invited to proactively use memgrep to check the wikimem "
    "for related memories to the actions you plan to do, in order to avoid REPEATING "
    "the same mistakes did before."
)


def _invite_enabled(state) -> bool:
    """The invite's own opt-out (default ON), separate from AUTORECALL's."""
    return state.is_truthy_env("CLAUDE_PLUGIN_OPTION_MEMORY_RECALL_INVITE", default=True)


def main() -> int:
    # ON BY DEFAULT (issue #45): there is no off-by-default early-out. The toggle is
    # resolved below via `is_truthy_env(default=True)` once `state` is imported, so
    # an unset/empty env var means recall is ON and only an explicit false value
    # (`false|0|no|off`) opts out. A no-corpus install still no-ops cheaply (no
    # notes → return before the recall subprocess), so default-ON is not costly.
    try:
        raw = sys.stdin.read()
    except Exception:  # pragma: no cover - stdin closed
        return 0
    if not raw or not raw.strip():
        return 0
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return 0
    if not isinstance(payload, dict):
        return 0

    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return 0

    um, state = _load_libs()
    if um is None or state is None:
        return 0

    # Honour the env var via the shared spelling-of-false rules — DEFAULT TRUE
    # (issue #45): unset/empty → recall is ON; `false`/`0`/`no`/`off` opts out.
    if not state.is_truthy_env("CLAUDE_PLUGIN_OPTION_MEMORY_AUTORECALL", default=True):
        return 0

    stripped = prompt.strip()
    # Skip our own cron heartbeats (`[janitor-…]`) and any slash command — neither
    # is a user question, and recalling on them would inject noise every tick.
    if stripped.startswith("[janitor-") or stripped.startswith("/"):
        return 0
    # Harness-injected events (background-task completions) arrive on this hook as "prompts"
    # but nobody asked anything (janitor#326): recalling on their XML only produced the
    # "reads like the ANSWER's jargon" warning plus the invite, burning context per event.
    if stripped.startswith(("<task-notification>", "[SYSTEM NOTIFICATION")):
        return 0
    # Triviality guard (issue #45): now that recall is ON by default it fires on
    # every turn, so a very short prompt ("yes", "do it", "push") — which carries no
    # recall signal — is skipped, or it would inject notes on bare confirmations.
    if len(stripped) < _MIN_PROMPT_CHARS:
        return 0

    memgrep = um.find_memgrep()
    if not memgrep:
        # No binary → cannot recall; stay a silent no-op (issue #16: "no-op when
        # memgrep is absent").
        return 0

    project_dir = (os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or "").strip() or None

    # Compose ALL THREE memory scopes into ONE recall (TRDD-c77dae09): LOCAL (the
    # agent corpus, with its structural user-mem exclusion) → PROJECT
    # (`<git-root>/.claude/project/memory/`) → USER (the janitor's FIXED data dir,
    # see `_user_memdir`). recall takes explicit
    # FILE paths and only walks DIRECTORIES, so passing files keeps the private
    # `user-mem/` subtree untraversed AND lets one invocation rank across all
    # roots. Ordering is most-specific-first so that, all else equal, a local note
    # precedes a project/user note in the input order. A scope whose dir is absent
    # contributes nothing.
    local_dir = _agent_memdir(um, project_dir)
    note_paths: list[str] = []
    if local_dir.is_dir():
        note_paths.extend(_agent_notes(local_dir))  # top-level *.md only (user-mem excluded)
    project_dir_mem = _project_memdir(project_dir)
    if project_dir_mem is not None:
        note_paths.extend(_scope_pages(project_dir_mem))
    note_paths.extend(_scope_pages(_user_memdir()))
    if not note_paths:
        # No notes in any scope (empty/absent corpora, or only the private
        # user-mem store) → nothing the agent may recall, so stay silent.
        return 0

    # Owner, 2026-12-03: no automatic recall. Injecting the top-3 note rows on every
    # prompt cost ~170-350 tokens per turn, re-billed on every later turn, so the hook
    # now only INVITES the agent to recall by itself; the agent decides when.
    if not _invite_enabled(state):
        return 0
    context = _INVITE

    sys.stdout.write(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "UserPromptSubmit",
                    "additionalContext": context,
                }
            }
        )
    )
    return 0


if __name__ == "__main__":
    # Bare main() so the module is importable without side effects; the hook
    # always exits 0 (any internal failure degrades to a no-op, never aborting
    # the user's turn).
    main()
