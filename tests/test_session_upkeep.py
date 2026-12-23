"""The machine upkeep the SessionStart hook did, as a daemon task (scripts/lib/session_upkeep.py, TRDD-HYHUEHDK points 6 and 7)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import global_state as gs
import pytest
import rules_installer as ri
import session_upkeep as su

DATA_REL = Path(".claude") / "plugins" / "data" / "ai-maestro-janitor-ai-maestro-plugins"
NOW = 1_800_000_000
MARKED = f"<!-- {ri.PROVENANCE_MARKER} -->\nrule text\n"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    base = tmp_path.resolve() / "home"
    (base / DATA_REL).mkdir(parents=True)
    monkeypatch.setenv("HOME", str(base))
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(base / DATA_REL / "global-state"))
    monkeypatch.setenv("JANITOR_DATA_DIR", str(base / DATA_REL))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_SESSION_UPKEEP_ENABLED", "1")
    monkeypatch.setattr(su.leanctx_allowlist, "ensure_janitor_allowed", lambda: [])  # it would run the real lean-ctx
    return base


@pytest.fixture
def plugin(home: Path) -> Path:
    base = home.parent / "plugin"
    (base / "rules" / "references").mkdir(parents=True)
    (base / "rules" / "demo.md").write_text(MARKED)
    (base / "rules" / "references" / "demo-full.md").write_text("reference\n")
    return base


def _project(home: Path, name: str, *, installed: bool) -> Path:
    root = home.parent / name
    (root / ".janitor" / "state").mkdir(parents=True)
    (root / ".claude").mkdir()
    if installed:
        (root / ".claude" / "settings.json").write_text('{"enabledPlugins": {"ai-maestro-janitor@x": true}}')
    return root


def _install_for_user(home: Path) -> Path:
    path = home / ".claude" / "settings.json"
    path.write_text('{"enabledPlugins": {"ai-maestro-janitor@x": true}}')
    return path


# --------------------------------------------------------------------------- point 7


def test_rules_of_a_project_install_go_to_each_live_project(home: Path, plugin: Path) -> None:
    one, two = _project(home, "one", installed=True), _project(home, "two", installed=True)
    other = _project(home, "other", installed=False)
    su.upkeep(plugin, [str(one), str(two), str(other)])
    assert (one / ".claude" / "rules" / "demo.md").is_file() and (two / ".claude" / "rules" / "demo.md").is_file()
    assert not (other / ".claude" / "rules").exists() and not (home / ".claude" / "rules").exists()


def test_a_user_install_gets_rules_references_settings_and_the_memory_mirror(home: Path, plugin: Path) -> None:
    settings = _install_for_user(home)
    memory = home / DATA_REL / "memory"
    memory.mkdir()
    (memory / "note.md").write_text("---\nname: note\n---\ntext\n")
    su.upkeep(plugin, [])
    assert (home / ".claude" / "rules" / "demo.md").is_file()
    assert (home / DATA_REL / "rules-reference" / "demo-full.md").is_file()
    assert "env" in json.loads(settings.read_text())
    assert (home / ".claude" / "ai-maestro-janitor-memory" / "note.md").is_file()


def test_an_orphaned_rule_leaves_a_live_project_and_a_rule_of_the_person_stays(home: Path, plugin: Path) -> None:
    _install_for_user(home)
    root = _project(home, "one", installed=False)
    rules = root / ".claude" / "rules"
    rules.mkdir()
    (rules / "demo.md").write_text(MARKED)
    (rules / "mine.md").write_text("mine\n")
    su.upkeep(plugin, [str(root)])
    assert [p.name for p in rules.iterdir()] == ["mine.md"]


def test_the_allowlist_step_runs(home: Path, plugin: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _install_for_user(home)
    calls: list[int] = []
    monkeypatch.setattr(su.leanctx_allowlist, "ensure_janitor_allowed", lambda: calls.append(1) or [])
    su.upkeep(plugin, [])
    assert calls == [1]


def test_one_failing_step_does_not_stop_the_others_and_is_reported(home: Path, plugin: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _install_for_user(home)

    def broken(*_a: Any, **_k: Any) -> list[str]:
        raise OSError("disk")

    monkeypatch.setattr(su.ri, "install_rules", broken)
    with pytest.raises(RuntimeError, match="install_rules"):
        su.upkeep(plugin, [])
    assert (home / DATA_REL / "rules-reference" / "demo-full.md").is_file()


def test_an_uninstalled_plugin_changes_nothing(home: Path, plugin: Path) -> None:
    """After an uninstall the daemon lives on for days: it must not put settings or rules back."""
    settings = home / ".claude" / "settings.json"
    settings.write_text("{}")
    root = _project(home, "one", installed=False)
    su.upkeep(plugin, [str(root)])
    assert settings.read_text() == "{}" and not (home / DATA_REL / "rules-reference").exists()


def test_the_kill_switch_stops_the_whole_beat(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gs.set_kill_switch("test")
    monkeypatch.setattr(su, "live_project_roots", lambda now: pytest.fail("ran under the kill switch"))
    su.run()


def test_the_option_switches_the_whole_beat_off(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_SESSION_UPKEEP_ENABLED", "0")
    monkeypatch.setattr(su, "live_project_roots", lambda now: pytest.fail("ran while switched off"))
    su.run()


def test_the_beat_hands_the_live_roots_to_both_steps(home: Path, plugin: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _project(home, "one", installed=True)
    (root / ".janitor" / "state" / "rate-limited.flag").touch()
    os.utime(root / ".janitor" / "state" / "rate-limited.flag", (NOW, NOW))
    monkeypatch.setattr(su, "live_project_roots", lambda now: [str(root)])
    monkeypatch.setattr(su, "recent_project_roots", lambda now: [])
    monkeypatch.setattr(su, "plugin_tree", lambda *required: plugin)
    monkeypatch.setattr(su.time, "time", lambda: NOW + 600)
    su.run()
    assert (root / ".claude" / "rules" / "demo.md").is_file()
    assert (root / ".janitor" / "state" / "rate-limited-since.ts").read_text() == str(NOW)


def test_live_roots_leave_out_the_agents_of_a_running_server(monkeypatch: pytest.MonkeyPatch) -> None:
    class Inst:
        def __init__(self, root: str, diagnosis: str) -> None:
            self.project_root, self.diagnosis = root, diagnosis

    monkeypatch.setattr(su.fleet_scan, "gather_fleet", lambda *, now: [Inst("/b", "healthy"), Inst("/a", "server_owned"), Inst("/b", "unarmed")])
    assert su.live_project_roots(NOW) == ["/b"]


# --------------------------------------------------------------------------- rules_installer: the project parameter


def test_the_default_project_is_still_the_one_of_the_session(home: Path, plugin: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session, named = _project(home, "session", installed=True), _project(home, "named", installed=True)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(session))
    ri.install_rules(plugin)
    assert (session / ".claude" / "rules" / "demo.md").is_file()
    ri.install_rules(plugin, project=named)
    assert (named / ".claude" / "rules" / "demo.md").is_file()


def test_an_empty_project_means_no_project(home: Path, plugin: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session = _project(home, "session", installed=True)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(session))
    assert ri.install_rules(plugin, project="") == []
    assert not (session / ".claude" / "rules").exists()


def test_a_home_folder_under_a_second_name_keeps_its_rules(home: Path, plugin: Path) -> None:
    """The fleet scan names roots by their real path, which can differ from $HOME."""
    _install_for_user(home)
    ri.install_rules(plugin, project="")
    alias = home.parent / "alias"
    alias.symlink_to(home)
    assert ri.remove_orphaned_rules(project=alias) == []
    assert (home / ".claude" / "rules" / "demo.md").is_file()


# --------------------------------------------------------------------------- point 6


def _flagged(home: Path, *, opt_in: bool = True) -> tuple[Path, Path]:
    state_dir = _project(home, "limited", installed=False) / ".janitor" / "state"
    flag = state_dir / "rate-limited.flag"
    flag.touch()
    os.utime(flag, (NOW, NOW))
    rotator = home / DATA_REL / "oauth-rotator"
    rotator.mkdir()
    if opt_in:
        (rotator / "opt-in.flag").touch()
    return state_dir, rotator / "recovery-requested.ts"


def test_a_flag_without_its_since_file_becomes_a_failure_once(home: Path) -> None:
    state_dir, request = _flagged(home)
    root = str(state_dir.parent.parent)
    assert su.repair_rate_limited([root], NOW + 600) == [root]
    assert (state_dir / "rate-limited-since.ts").read_text() == str(NOW) == request.read_text()
    request.unlink()
    assert su.repair_rate_limited([root], NOW + 1200) == [] and not request.exists()


def test_a_flag_the_hook_is_still_working_on_is_left_alone(home: Path) -> None:
    state_dir, request = _flagged(home)
    assert su.repair_rate_limited([str(state_dir.parent.parent)], NOW + 5) == []
    assert not (state_dir / "rate-limited-since.ts").exists() and not request.exists()


def test_no_recovery_is_asked_for_without_the_opt_in(home: Path) -> None:
    state_dir, request = _flagged(home, opt_in=False)
    su.repair_rate_limited([str(state_dir.parent.parent)], NOW + 600)
    assert (state_dir / "rate-limited-since.ts").is_file() and not request.exists()


def test_a_waiting_recovery_request_is_not_replaced(home: Path) -> None:
    state_dir, request = _flagged(home)
    request.write_text("7")
    su.repair_rate_limited([str(state_dir.parent.parent)], NOW + 600)
    assert request.read_text() == "7"


def test_a_disarmed_project_is_not_touched(home: Path) -> None:
    state_dir, request = _flagged(home)
    (state_dir / "disarmed.flag").touch()
    assert su.repair_rate_limited([str(state_dir.parent.parent)], NOW + 600) == []
    assert not (state_dir / "rate-limited-since.ts").exists() and not request.exists()


def test_a_session_that_already_ended_is_found_by_its_transcript(home: Path) -> None:
    """`claude -p` leaves no process to scan: the transcript names its folder."""
    fresh, old = _project(home, "fresh", installed=False), _project(home, "old", installed=False)
    (fresh / "sub").mkdir()
    for slug, cwd, age in (("a", fresh / "sub", 60), ("b", old, 90_000)):
        folder = home / ".claude" / "projects" / slug
        folder.mkdir(parents=True)
        transcript = folder / "s.jsonl"
        transcript.write_text(json.dumps({"cwd": str(cwd)}) + "\n" + json.dumps({"type": "summary"}) + "\n")
        os.utime(transcript, (NOW - age, NOW - age))
    assert su.recent_project_roots(NOW) == [str(fresh)]


# --------------------------------------------------------------------------- the daemon task


@pytest.fixture
def daemon(home: Path) -> Any:
    from test_daemon import _import_daemon_module  # type: ignore[import-not-found]

    return _import_daemon_module()


def test_the_chore_is_a_background_task_every_600_seconds(daemon: Any) -> None:
    task = {t.name: t for t in daemon._build_tasks()}["session-upkeep"]
    assert task.background and task.interval_s == 600


def test_it_is_due_at_daemon_start_even_right_after_a_run_and_then_on_its_beat(daemon: Any) -> None:
    ran: list[int] = []
    task = daemon.Task("session-upkeep", 86400, lambda: ran.append(1), run_at_start=True)
    daemon.state.atomic_write(task.last_run_path, str(int(time.time())))
    assert task.is_due()
    task.run()
    assert ran == [1] and not task.is_due()
