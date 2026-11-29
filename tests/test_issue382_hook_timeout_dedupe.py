"""janitor#382: HOOK-001 is keyed on the hook command too, and a hook the janitor does not ship is human-only.

Real detector subprocess over real transcript files in tmp_path; synthetic ids and commands.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

_DETECTOR = Path(__file__).resolve().parent.parent / "scripts" / "detectors" / "hook-timeout-scan.py"
_SESSION = "11111111-2222-3333-4444-555555555555"
_OWN_CMD = "bash ${CLAUDE_PLUGIN_ROOT}/hooks/hook-run.sh ${CLAUDE_PLUGIN_ROOT}/scripts/hooks/fake-hook.py"
_OTHER_PLUGIN_CMD = "bash ${CLAUDE_PLUGIN_ROOT}/hooks/hook-run.sh ${CLAUDE_PLUGIN_ROOT}/scripts/hooks/third-party.py"
_BARE_CMD = "python3 /somewhere/else/computer-use-stop.py"


class _Env:
    def __init__(self, tmp: Path) -> None:
        self.fakehome = tmp / "home"
        self.project = tmp / "proj"
        self.plugin = tmp / "plugin"
        self.project.mkdir()
        (self.plugin / "hooks").mkdir(parents=True)
        (self.plugin / "hooks" / "hooks.json").write_text(
            json.dumps({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": _OWN_CMD, "timeout": 10}]}]}}),
            encoding="utf-8",
        )
        slug = re.sub(r"[^A-Za-z0-9]", "-", str(self.project))
        self.tdir = self.fakehome / ".claude" / "projects" / slug
        self.tdir.mkdir(parents=True)

    def write(self, *lines: str) -> None:
        (self.tdir / f"{_SESSION}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def run(self) -> None:
        env = dict(os.environ)
        env.update(
            HOME=str(self.fakehome),
            CLAUDE_PROJECT_DIR=str(self.project),
            CLAUDE_SESSION_ID="hooktimeoutsess",
            CLAUDE_PLUGIN_ROOT=str(self.plugin),
        )
        res = subprocess.run([sys.executable, str(_DETECTOR)], capture_output=True, text=True, env=env, timeout=60)
        assert res.returncode == 0, f"detector exited {res.returncode}; stderr:\n{res.stderr}"

    def entries(self) -> list[dict]:
        p = self.project / ".janitor" / "state" / "findings-ledger.ndjsonl"
        if not p.exists():
            return []
        return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]

    def hook_001(self) -> list[dict]:
        return [e for e in self.entries() if e["code"] == "HOOK-001"]


def _killed(command: str, hook_name: str = "Stop") -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    att = {
        "type": "hook_cancelled", "hookName": hook_name, "hookEvent": hook_name, "command": command,
        "timedOut": True, "durationMs": 10519, "timeoutMs": 10000,
    }
    return json.dumps({"type": "attachment", "sessionId": _SESSION, "timestamp": ts, "attachment": att})


def test_two_hooks_sharing_a_hook_name_are_two_records(tmp_path: Path) -> None:
    """A third-party Stop hook killed first must not hide the janitor's own Stop hook (janitor#382)."""
    e = _Env(tmp_path)
    e.write(_killed(_BARE_CMD), _killed(_OWN_CMD))
    e.run()
    assert len(e.hook_001()) == 2


def test_same_hook_killed_twice_in_one_session_is_one_record(tmp_path: Path) -> None:
    e = _Env(tmp_path)
    e.write(_killed(_OWN_CMD), _killed(_OWN_CMD))
    e.run()
    assert len(e.hook_001()) == 1


def test_legacy_seen_entry_does_not_suppress_or_crash(tmp_path: Path) -> None:
    """A seen-file line in the old key shape is ignored: the new key is a different exact line."""
    e = _Env(tmp_path)
    state_dir = e.project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    (state_dir / "hook-timeout-scan-seen.txt").write_text(f"HOOK-001@{_SESSION}@Stop\n", encoding="utf-8")
    e.write(_killed(_OWN_CMD))
    e.run()
    assert len(e.hook_001()) == 1
    e.run()
    assert len(e.hook_001()) == 1


def test_third_party_hook_record_is_human_only(tmp_path: Path) -> None:
    """Both a non-plugin-root command and another plugin's ${CLAUDE_PLUGIN_ROOT} script are not ours."""
    e = _Env(tmp_path)
    e.write(_killed(_BARE_CMD), _killed(_OTHER_PLUGIN_CMD))
    e.run()
    rows = e.hook_001()
    assert len(rows) == 2
    assert all(r.get("actor") == "human" for r in rows)


def test_janitor_shipped_hook_record_has_no_actor(tmp_path: Path) -> None:
    e = _Env(tmp_path)
    e.write(_killed(_OWN_CMD))
    e.run()
    rows = e.hook_001()
    assert len(rows) == 1
    assert "actor" not in rows[0]


def test_unreadable_hooks_json_keeps_default_routing(tmp_path: Path) -> None:
    e = _Env(tmp_path)
    (e.plugin / "hooks" / "hooks.json").write_text("not json", encoding="utf-8")
    e.write(_killed(_BARE_CMD))
    e.run()
    rows = e.hook_001()
    assert len(rows) == 1
    assert "actor" not in rows[0]



def _expanded(e: _Env, command: str) -> str:
    """The same command with the plugin-root variable already expanded to this plugin's absolute root."""
    return command.replace("${CLAUDE_PLUGIN_ROOT}", str(e.plugin))


def test_script_rel_literal_and_expanded_forms_agree(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("hook_timeout_scan_under_test", str(_DETECTOR))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    plugin = tmp_path / "plugin"
    plugin.mkdir()
    literal = mod._script_rel(_OWN_CMD)
    assert literal == "scripts/hooks/fake-hook.py"
    expanded_cmd = _OWN_CMD.replace("${CLAUDE_PLUGIN_ROOT}", str(plugin))
    assert mod._script_rel(expanded_cmd, plugin) == literal
    assert mod._script_rel(expanded_cmd) is None  # no root given: the old behaviour
    assert mod._script_rel(_BARE_CMD, plugin) is None


def test_expanded_form_of_a_janitor_hook_is_not_foreign(tmp_path: Path) -> None:
    """HOOK-001 for a janitor hook whose command carries the expanded absolute root keeps the default routing."""
    e = _Env(tmp_path)
    e.write(_killed(_expanded(e, _OWN_CMD)))
    e.run()
    rows = e.hook_001()
    assert len(rows) == 1
    assert "actor" not in rows[0]


def test_expanded_and_literal_forms_of_one_hook_are_one_record(tmp_path: Path) -> None:
    e = _Env(tmp_path)
    e.write(_killed(_OWN_CMD), _killed(_expanded(e, _OWN_CMD)))
    e.run()
    assert len(e.hook_001()) == 1


def test_hook_002_still_works_for_literal_and_expanded_forms(tmp_path: Path) -> None:
    """A slow-but-alive janitor hook (>= 80% of its budget) is recorded once per hour, in either spelling."""
    e = _Env(tmp_path)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")

    def slow(command: str) -> str:
        att = {"type": "hook_success", "hookName": "Stop", "hookEvent": "Stop", "command": command, "durationMs": 9000}
        return json.dumps({"type": "attachment", "sessionId": _SESSION, "timestamp": ts, "attachment": att})

    e.write(slow(_OWN_CMD), slow(_expanded(e, _OWN_CMD)))
    e.run()
    rows = [x for x in e.entries() if x["code"] == "HOOK-002"]
    assert len(rows) == 1
