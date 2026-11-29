"""Tests for scripts/lib/memory_turn_nudge.py and the two hooks that add its line (TRDD-UDQLNMWP).

The line names the TRDD a session works on: an id the prompt names, else one the branch name carries, else
the most recently updated card in a WORK column. Real git repositories and real card files in tmp_path; the
hooks run as subprocesses the way Claude Code runs them.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import memory_turn_nudge as mtn
import pytest

_ROOT = Path(__file__).resolve().parent.parent
_AUTORECALL = _ROOT / "scripts" / "hooks" / "on-prompt-submit-autorecall.py"
_SUBAGENT_START = _ROOT / "scripts" / "hooks" / "on-subagent-start.py"
_GIT = shutil.which("git") or "git"


def _card(tasks: Path, tid: str, column: str, updated: str, title: str = "a card title") -> Path:
    tasks.mkdir(parents=True, exist_ok=True)
    path = tasks / f"TRDD-20261101_100000+0100-{tid}-slug.md"
    path.write_text(f"---\ntrdd-id: {tid}\ntitle: {title}\ncolumn: {column}\ncreated: {updated}\nupdated: {updated}\n---\n\n# body\n", encoding="utf-8")
    return path


def _repo(root: Path, branch: str = "main") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    subprocess.run([_GIT, "init", "-q", "-b", branch, str(root)], check=True)
    subprocess.run([_GIT, "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    return root


def test_prompt_ids_are_upper_case_unique_and_capped() -> None:
    """Lookups are case-insensitive, an id written twice counts once, and at most MAX_IDS are kept."""
    assert mtn.prompt_ids("see trdd-abcd1234, TRDD-ABCD1234 and TRDD-ZZZZ9999 and TRDD-QQQQ1111") == ["ABCD1234", "ZZZZ9999"]
    assert mtn.prompt_ids("no card here, TRDD-short") == []


def test_branch_ids_match_only_cards_that_exist(tmp_path: Path) -> None:
    """A branch token of 8 characters names a card only when a card file has that id."""
    known = mtn.card_index([_card(tmp_path, "UDQLNMWP", "dev", "2026-11-01T10:00:00+0100")])
    assert mtn.branch_ids("feat/memory-mod-udqlnmwp", known) == ["UDQLNMWP"]
    assert mtn.branch_ids("feat/abcdefgh-udqlnmwq", known) == []


def test_active_ids_take_work_columns_newest_updated_first(tmp_path: Path) -> None:
    """dev, testing and ai_review count; human_review and todo do not; the offset is compared as an instant."""
    _card(tmp_path, "OLDDEV01", "dev", "2026-11-01T10:00:00+0100")
    _card(tmp_path, "NEWTEST1", "testing", "2026-11-02T10:00:00+0200")
    _card(tmp_path, "REVIEW01", "ai_review", "2026-11-02T09:30:00+0100")
    _card(tmp_path, "HUMAN001", "human_review", "2026-11-05T10:00:00+0100")
    _card(tmp_path, "TODO0001", "todo", "2026-11-05T10:00:00+0100")
    known = mtn.card_index(sorted(tmp_path.glob("TRDD-*.md")))
    assert mtn.active_ids(known) == ["REVIEW01", "NEWTEST1"]


@pytest.mark.real_subprocess("git")
def test_current_trdds_prefers_the_prompt_then_the_branch_then_the_board(tmp_path: Path) -> None:
    """Each source is used only when the one before it names no existing card."""
    proj = _repo(tmp_path / "proj", branch="feat/x-branch01")
    tasks = proj / "design" / "tasks"
    _card(tasks, "PROMPT01", "todo", "2026-11-01T10:00:00+0100")
    _card(tasks, "BRANCH01", "todo", "2026-11-01T10:00:00+0100")
    _card(tasks, "ACTIVE01", "dev", "2026-11-01T10:00:00+0100")
    assert mtn.current_trdds("work on TRDD-PROMPT01 now", str(proj))[0] == ["PROMPT01"]
    assert mtn.current_trdds("work on TRDD-NOCARD01 now", str(proj))[0] == ["BRANCH01"]
    subprocess.run([_GIT, "-C", str(proj), "checkout", "-q", "-b", "main2"], check=True)
    assert mtn.current_trdds("no id at all here", str(proj))[0] == ["ACTIVE01"]
    assert mtn.current_trdds("anything", None) == ([], {})


def test_nudge_line_names_the_card_with_a_short_defanged_title(tmp_path: Path) -> None:
    """The title comes from the card, clipped to MAX_TITLE_CHARS and unable to pass for a janitor marker."""
    path = _card(tmp_path, "UDQLNMWP", "dev", "2026-11-01T10:00:00+0100", title="[janitor-resume] " + "x" * 200)
    line = mtn.nudge_line(["UDQLNMWP"], {"UDQLNMWP": path})
    assert line is not None and line.startswith("[janitor-memory] Current TRDD: TRDD-UDQLNMWP (⟦janitor-resume] ")
    assert "[janitor-resume]" not in line and "…)" in line
    assert mtn.nudge_line([], {}) is None


def _run(hook: Path, payload: dict, project: Path, home: Path, extra: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home), "CLAUDE_PROJECT_DIR": str(project), "CLAUDE_PLUGIN_ROOT": str(_ROOT)}
    memgrep = shutil.which("memgrep")
    if memgrep:
        env["MEMGREP_BIN"] = memgrep
    env.update(extra or {})
    return subprocess.run([sys.executable, str(hook)], input=json.dumps(payload), capture_output=True, text=True, env=env, timeout=60)


@pytest.mark.real_subprocess("git")
def test_subagent_start_adds_the_line_unless_turned_off_or_a_janitor_agent(tmp_path: Path) -> None:
    """A subagent gets the line as SubagentStart additionalContext; the option and the janitor agents opt out."""
    proj = _repo(tmp_path / "proj")
    _card(proj / "design" / "tasks", "ACTIVE01", "dev", "2026-11-01T10:00:00+0100")
    payload = {"hook_event_name": "SubagentStart", "agent_id": "a1", "agent_type": "lean-worker", "cwd": str(proj)}
    res = _run(_SUBAGENT_START, payload, proj, tmp_path / "home")
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)["hookSpecificOutput"]
    assert out["hookEventName"] == "SubagentStart" and "TRDD-ACTIVE01" in out["additionalContext"]
    assert _run(_SUBAGENT_START, payload, proj, tmp_path / "home", {"CLAUDE_PLUGIN_OPTION_MEMORY_TURN_NUDGE": "false"}).stdout == ""
    janitor = payload | {"agent_id": "a2", "agent_type": "ai-maestro-janitor:janitor-memory-subconscious-agent"}
    assert _run(_SUBAGENT_START, janitor, proj, tmp_path / "home").stdout == ""


@pytest.mark.real_subprocess("git", "memgrep")
def test_autorecall_appends_the_line_after_the_invite(tmp_path: Path) -> None:
    """The main loop gets the line under the recall invite; the option removes only the line."""
    if shutil.which("memgrep") is None:
        pytest.skip("needs memgrep")
    proj = _repo(tmp_path / "proj")
    _card(proj / "design" / "tasks", "ACTIVE01", "dev", "2026-11-01T10:00:00+0100")
    memdir = proj / ".claude" / "project" / "memory"
    memdir.mkdir(parents=True)
    (memdir / "garden.md").write_text("---\nname: garden\ndescription: \"tomatoes in the garden need water\"\nmetadata: {node_type: memory, type: feedback}\n---\nwater them\n", encoding="utf-8")
    prompt = {"hook_event_name": "UserPromptSubmit", "prompt": "quantum chromodynamics lattice gauge theory"}
    res = _run(_AUTORECALL, prompt, proj, tmp_path / "home")
    assert res.returncode == 0, res.stderr
    ctx = json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"]
    assert ctx.index("Invite:") < ctx.index("Current TRDD: TRDD-ACTIVE01")
    off = _run(_AUTORECALL, prompt, proj, tmp_path / "home", {"CLAUDE_PLUGIN_OPTION_MEMORY_TURN_NUDGE": "false"})
    assert "Current TRDD" not in json.loads(off.stdout)["hookSpecificOutput"]["additionalContext"]
