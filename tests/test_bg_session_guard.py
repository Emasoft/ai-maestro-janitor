"""Recursion guard for janitor-launched background sessions (TRDD-JM1U649N).

A background Claude session the janitor launches carries JANITOR_BG_SESSION=1. Its SessionStart
hook and the heartbeat dispatcher must then do no heartbeat-shaped work, or the background session
would re-arm the heartbeat and dispatch more sessions. The security/integrity steps of the hook
(rules install) must still run. Real subprocess runs in a sandbox HOME/project, no mocks.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "lib"))

import bg_session  # noqa: E402

HOOK = REPO / "scripts" / "hooks" / "on-session-start.py"
DISPATCH = REPO / "scripts" / "dispatch.py"


def _sandbox(tmp_path: Path, bg: bool) -> tuple[dict[str, str], Path, Path]:
    """Build an isolated env (HOME, project, global state); return (env, project, home)."""
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text(
        # pluginConfigs declares a knob whose CLAUDE_PLUGIN_OPTION_* env var is absent: the harness
        # self-test then reports a delivery break, which gives it an observable drift line + stamp.
        json.dumps(
            {
                "enabledPlugins": {"ai-maestro-janitor@ai-maestro-plugins": True},
                "pluginConfigs": {"ai-maestro-janitor@ai-maestro-plugins": {"heartbeat_cron_fast": "x"}},
            }
        ),
        encoding="utf-8",
    )
    project = tmp_path / "project"
    project.mkdir()
    global_state = tmp_path / "global-state"
    global_state.mkdir()
    env = {
        **{k: v for k, v in os.environ.items() if k not in (bg_session.ENV_VAR, "CLAUDE_PLUGIN_OPTION_HEARTBEAT_CRON_FAST")},
        "HOME": str(home),
        "CLAUDE_PLUGIN_ROOT": str(REPO),
        "CLAUDE_PROJECT_DIR": str(project),
        "JANITOR_GLOBAL_STATE_DIR": str(global_state),
        "CLAUDE_PLUGIN_OPTION_DAEMON_ENABLED": "false",
        "CLAUDE_PLUGIN_OPTION_OS_KEEPALIVE_ENABLED": "false",
    }
    if bg:
        env[bg_session.ENV_VAR] = "1"
    return env, project, home


def _run_hook(env: dict[str, str], project: Path) -> subprocess.CompletedProcess[str]:
    """Run on-session-start.py with a minimal startup SessionStart payload on stdin."""
    payload = {"session_id": "bg-guard-test", "source": "startup", "hook_event_name": "SessionStart"}
    return subprocess.run(  # noqa: S603 -- fixed argv, no shell
        [sys.executable, str(HOOK)],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
        cwd=str(project),
    )


@pytest.mark.parametrize(("value", "expected"), [("1", True), ("0", False), ("true", False), ("", False)])
def test_is_janitor_bg_session_accepts_only_exact_one(value: str, expected: bool) -> None:
    """Only the exact string "1" marks a janitor background session; unset is False too."""
    assert bg_session.is_janitor_bg_session({bg_session.ENV_VAR: value}) is expected
    assert bg_session.is_janitor_bg_session({}) is False


def test_dispatch_is_a_no_op_in_a_bg_session(tmp_path: Path) -> None:
    """dispatch.py with JANITOR_BG_SESSION=1 exits 0, prints nothing and creates no project state."""
    env, project, _home = _sandbox(tmp_path, bg=True)
    proc = subprocess.run(  # noqa: S603 -- fixed argv, no shell
        [sys.executable, str(DISPATCH)], capture_output=True, text=True, timeout=120, env=env, cwd=str(project)
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == ""
    assert not (project / ".janitor").exists(), "dispatch reached state.init_state() inside a bg session"


def test_session_start_skips_heartbeat_steps_but_keeps_security_steps_in_a_bg_session(tmp_path: Path) -> None:
    """In a bg session the hook prints no heartbeat/findings/resume text and seeds no state, yet still installs rules."""
    env, project, home = _sandbox(tmp_path, bg=True)
    proc = _run_hook(env, project)
    assert proc.returncode == 0, proc.stderr
    for forbidden in ("heartbeat", "/janitor-arm", "[janitor", "findings", "resume"):
        assert forbidden not in proc.stdout, f"bg session stdout carries {forbidden!r}: {proc.stdout!r}"
    assert not (project / ".janitor" / "state" / "reload-acked.ts").exists(), "reload-ack seeded inside a bg session"
    # KEEP step (security/integrity): the plugin's shipped rules are still installed into the user scope.
    assert (home / ".claude" / "rules" / "janitor-footprint.md").is_file(), "rules install was skipped in a bg session"
    # The harness self-test would report the undelivered knob; in a bg session it must not run.
    assert not (project / ".janitor" / "state" / "harness-selftest-seen").exists(), "self-test ran in a bg session"


def test_session_start_runs_past_the_guard_without_the_env_var(tmp_path: Path) -> None:
    """Without JANITOR_BG_SESSION the hook runs fully: session-start.log is written and the arm nudge prints."""
    env, project, _home = _sandbox(tmp_path, bg=False)
    proc = _run_hook(env, project)
    assert proc.returncode == 0, proc.stderr
    log = project / ".janitor" / "logs" / "session-start.log"
    assert log.is_file() and log.read_text(encoding="utf-8").strip(), "hook wrote no session-start.log line"
    assert "heartbeat" in proc.stdout, f"expected the arm nudge past the guard: {proc.stdout!r}"
    assert (project / ".janitor" / "state" / "reload-acked.ts").is_file()
    assert (project / ".janitor" / "state" / "harness-selftest-seen").is_file(), "self-test did not run (guard test would be vacuous)"
