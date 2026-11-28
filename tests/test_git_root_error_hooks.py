"""TRDD-56FOY1U1: the two TRDD hooks must say so when git fails resolving the design root.

Both hooks run as real subprocesses (no mocks). The `failing_worktree_list_git_path` fixture
puts a fake `git` first on PATH whose `worktree list` exits 1. Assertions read output text
only: the hooks import `lib.trdd_common` while a test would import bare `trdd_common`, which
are two module objects, so an exception class or a cache state cannot be compared here.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_SESSION_HOOK = _ROOT / "scripts" / "hooks" / "on-session-start-trdd-state.py"
_CARD_ID = "ABCDEFGH"
_SESSION_LINE_START = "[janitor-trdd] git failed resolving the design root ("
_SESSION_LINE_END = (
    "); LOCAL-scope cards are not shown this time "
    "(informational; not a task - do not investigate unless asked)"
)


def _project(tmp_path: Path) -> Path:
    """A temp project holding one in-progress PROJECT card."""
    project = tmp_path / "project"
    tasks = project / "design" / "tasks"
    tasks.mkdir(parents=True)
    (tasks / f"TRDD-20260602_044555+0200-{_CARD_ID}-x.md").write_text(
        "---\n"
        f"trdd-id: {_CARD_ID}\n"
        "title: Active thing\n"
        "column: dev\n"
        "created: 2026-06-02T04:45:55+0200\n"
        "updated: 2026-06-02T05:00:00+0200\n"
        "---\n\n"
        "## STATE\n\n### NEXT ACTION\nDo the next step.\n",
        encoding="utf-8",
    )
    return project


def _env(tmp_path: Path, project: Path, path: str, plugin_root: Path) -> dict[str, str]:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return {
        "PATH": path,
        "HOME": str(home),
        "CLAUDE_PLUGIN_ROOT": str(plugin_root),
        "CLAUDE_PROJECT_DIR": str(project),
    }


def _run(hook: Path, project: Path, env: dict[str, str], payload: dict[str, str]) -> subprocess.CompletedProcess[str]:
    body = json.dumps({"cwd": str(project), **payload})
    return subprocess.run(
        [sys.executable, str(hook)], input=body, capture_output=True, text=True, env=env, timeout=60,
    )


def _plugin_root_without_trdd_common(tmp_path: Path) -> Path:
    """A plugin root whose scripts/lib has everything except trdd_common.py, with the SessionStart hook copied in.

    WHY the hooks are copied (TRDD-3MUWV3PJ): the SessionStart hook resolves the git toplevel of the
    payload cwd first (_git_toplevel, added by a5b7027e), which puts ITS OWN scripts/ on sys.path and
    imports `lib.exe_path`; that caches the `lib` package of the tree the hook lives in. A hook run
    from the real tree therefore finds the real trdd_common whatever CLAUDE_PLUGIN_ROOT says (observed
    with an import spy: the first lib import is lib.exe_path at the _git_toplevel call; the test file
    passes at a5b7027e^ and failed from a5b7027e on). Running the copy from inside this stripped root
    is what makes trdd_common truly unimportable.
    """
    root = tmp_path / "plugin-no-trdd-common"
    shutil.copytree(
        _ROOT / "scripts" / "lib", root / "scripts" / "lib", ignore=shutil.ignore_patterns("__pycache__"),
    )
    (root / "scripts" / "lib" / "trdd_common.py").unlink()
    (root / "scripts" / "hooks").mkdir()
    shutil.copy2(_SESSION_HOOK, root / "scripts" / "hooks" / _SESSION_HOOK.name)
    return root


def test_session_start_says_git_failed_first_and_still_injects_project_card(
    tmp_path: Path, failing_worktree_list_git_path: str
) -> None:
    """SessionStart: git failure is the FIRST stdout line, the PROJECT card is still injected, exit 0."""
    project = _project(tmp_path)
    env = _env(tmp_path, project, failing_worktree_list_git_path, _ROOT)
    proc = _run(_SESSION_HOOK, project, env, {"source": "startup", "hook_event_name": "SessionStart"})
    assert proc.returncode == 0, proc.stderr
    first = proc.stdout.splitlines()[0]
    assert first.startswith(_SESSION_LINE_START) and first.endswith(_SESSION_LINE_END), proc.stdout
    assert "boom" in first and "<path>" in first and str(tmp_path) not in first, first
    assert _CARD_ID in proc.stdout, proc.stdout
    assert "Traceback" not in proc.stdout + proc.stderr


def test_session_start_import_broken_empty_plugin_root_exits_0_without_traceback(
    tmp_path: Path, failing_worktree_list_git_path: str
) -> None:
    """SessionStart with an empty plugin root: exit 0, no traceback, PROJECT card still injected."""
    project = _project(tmp_path)
    empty = tmp_path / "empty-plugin"
    empty.mkdir()
    env = _env(tmp_path, project, failing_worktree_list_git_path, empty)
    proc = _run(_SESSION_HOOK, project, env, {"source": "startup", "hook_event_name": "SessionStart"})
    assert proc.returncode == 0, proc.stderr
    assert "Traceback" not in proc.stdout + proc.stderr
    assert _CARD_ID in proc.stdout, proc.stdout


def test_session_start_without_trdd_common_falls_back_to_project_glob_silently(
    tmp_path: Path, failing_worktree_list_git_path: str
) -> None:
    """SessionStart when only trdd_common is missing: no NameError, no git line, PROJECT card injected."""
    project = _project(tmp_path)
    plugin_root = _plugin_root_without_trdd_common(tmp_path)
    env = _env(tmp_path, project, failing_worktree_list_git_path, plugin_root)
    hook = plugin_root / "scripts" / "hooks" / _SESSION_HOOK.name
    proc = _run(hook, project, env, {"source": "startup", "hook_event_name": "SessionStart"})
    assert proc.returncode == 0, proc.stderr
    assert "Traceback" not in proc.stdout + proc.stderr
    assert "git failed resolving" not in proc.stdout + proc.stderr
    assert _CARD_ID in proc.stdout, proc.stdout


