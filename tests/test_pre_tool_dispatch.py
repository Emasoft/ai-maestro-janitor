"""scripts/hooks/pre-tool-dispatch.py: every PreToolUse guard in one process (TRDD-HZUV1NCX, janitor#419).

The guards keep their own tests. These cover what sharing a process adds: who runs for which tool, how the
answers become one, and that a broken or slow guard costs only itself.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "lib"))

from exe_path import exe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / "scripts" / "hooks"
HOOKS_JSON = ROOT / "hooks" / "hooks.json"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("pre_tool_dispatch", HOOKS / "pre-tool-dispatch.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


dispatch = _load()


def _says(**out: str) -> str:
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **out}})


def _run(answers: dict[str, object], tool: str = "Bash") -> tuple[int, dict, list[str], list[str]]:
    """Run the real loop over stand-in guards: a str is stdout, a tuple the whole result, an exception is raised."""
    asked: list[str] = []

    def guard(name: str, _raw: str) -> tuple[int, str, str]:
        asked.append(name)
        got = answers.get(name, "")
        if isinstance(got, BaseException):
            raise got
        return got if isinstance(got, tuple) else (0, str(got), "")

    code, out, problems = dispatch.run("{}", tool, guard)
    return code, json.loads(out)["hookSpecificOutput"] if out else {}, problems, asked


def test_hooks_json_starts_one_process_for_every_tool_call() -> None:
    groups = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    hooks = [h for g in groups for h in g["hooks"]]
    assert [g.get("matcher", "*") for g in groups] == ["*"]
    assert len(hooks) == 1 and hooks[0]["command"].endswith("scripts/hooks/pre-tool-dispatch.py")
    assert hooks[0]["timeout"] > dispatch.DEADLINE_S + 10, "the deadline must fire well before the kill of the harness"


def test_every_pre_tool_guard_on_disk_is_listed_and_exists() -> None:
    """A guard file that nobody lists runs never and looks shipped."""
    listed = [name for name, _ in dispatch.GUARDS]
    on_disk = {p.stem for p in HOOKS.glob("pre-*.py")} - {"pre-tool-dispatch"}
    assert set(listed) == on_disk and len(listed) == len(set(listed))


@pytest.mark.parametrize(
    ("tool", "want"),
    [
        ("Bash", {"pre-bash-safety", "pre-tool-wikimem-write-path", "pre-tool-agent-generator-guard", "pre-tool-pkg-guard", "pre-tool-token-budget", "pre-tool-release-age-guard"}),
        ("Edit", {"pre-tool-wikimem-write-path", "pre-tool-publish-lock", "pre-tool-pkg-guard", "pre-tool-token-budget"}),
        ("Write", {"pre-tool-wikimem-write-path", "pre-tool-publish-lock", "pre-tool-pkg-guard", "pre-tool-token-budget"}),
        ("NotebookEdit", {"pre-tool-wikimem-write-path", "pre-tool-publish-lock", "pre-tool-token-budget"}),
        ("Read", {"pre-tool-token-budget"}),
    ],
)
def test_each_tool_gets_the_guards_it_had(tool: str, want: set[str]) -> None:
    assert set(_run({}, tool)[3]) == want


def test_nothing_to_say_prints_nothing() -> None:
    assert _run({}) == (0, {}, [], _run({})[3])


def test_the_network_guard_runs_last() -> None:
    assert dispatch.GUARDS[-1][0] == "pre-tool-release-age-guard"


def test_a_deny_ends_the_run_and_wins_over_an_earlier_ask() -> None:
    code, out, problems, asked = _run({"pre-bash-safety": _says(permissionDecision="ask", permissionDecisionReason="sure?"), "pre-tool-pkg-guard": _says(permissionDecision="deny", permissionDecisionReason="no")})
    assert (code, out["permissionDecision"], out["permissionDecisionReason"], problems) == (0, "deny", "no", [])
    assert asked[-1] == "pre-tool-pkg-guard"


def test_an_ask_is_kept_with_every_reason_and_every_note() -> None:
    _, out, _, _ = _run({"pre-bash-safety": _says(permissionDecision="ask", permissionDecisionReason="one"), "pre-tool-pkg-guard": _says(permissionDecision="ask", permissionDecisionReason="two"), "pre-tool-token-budget": _says(additionalContext="long turn"), "pre-tool-release-age-guard": _says(additionalContext="new package")})
    assert out == {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "one\ntwo", "additionalContext": "long turn\nnew package"}


def test_exit_2_of_a_guard_is_passed_on_as_a_deny_with_its_reason() -> None:
    code, out, problems, _ = _run({"pre-tool-pkg-guard": (2, "", "blocked: why")})
    assert (code, out, problems) == (2, {}, ["blocked: why"])


@pytest.mark.parametrize("broken", [RuntimeError("boom"), ImportError("gone"), (0, "not json", ""), (1, "", "died")])
def test_a_broken_guard_is_reported_and_the_others_still_decide(broken: object) -> None:
    code, out, problems, _ = _run({"pre-bash-safety": broken, "pre-tool-pkg-guard": _says(permissionDecision="deny", permissionDecisionReason="no")})
    assert (code, out["permissionDecision"]) == (0, "deny")
    assert len(problems) == 1 and problems[0].startswith("pre-bash-safety: ")


def test_a_guard_cut_by_the_deadline_keeps_the_answers_given_before() -> None:
    code, out, problems, _ = _run({"pre-tool-token-budget": _says(additionalContext="long turn"), "pre-tool-release-age-guard": dispatch.OutOfTime()})
    assert (code, out["additionalContext"]) == (0, "long turn")
    assert "did not finish" in problems[0]


def _real(tmp_path: Path, payload: object, **env: str) -> subprocess.CompletedProcess[str]:
    full = {**os.environ, "HOME": str(tmp_path), "CLAUDE_PROJECT_DIR": str(tmp_path), **env}
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run([sys.executable, str(HOOKS / "pre-tool-dispatch.py")], input=raw, capture_output=True, text=True, timeout=60, env=full, check=False)


def test_the_real_guards_load_and_stay_silent_on_a_harmless_command(tmp_path: Path) -> None:
    done = _real(tmp_path, {"tool_name": "Bash", "tool_input": {"command": "ls -la"}, "cwd": str(tmp_path)})
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")


def test_a_real_guard_still_denies_through_the_dispatcher(tmp_path: Path) -> None:
    done = _real(tmp_path, {"tool_name": "Bash", "tool_input": {"command": "npx playwright init-agents"}, "cwd": str(tmp_path)})
    out = json.loads(done.stdout)["hookSpecificOutput"]
    assert (done.returncode, out["permissionDecision"]) == (0, "deny")
    assert "agent-generator-guard" in out["permissionDecisionReason"]


def test_an_unreadable_payload_allows(tmp_path: Path) -> None:
    for raw in ("", "not json", "[]"):
        done = _real(tmp_path, raw)
        assert (done.returncode, done.stdout) == (0, ""), raw


def test_the_deadline_stops_a_guard_that_hangs(tmp_path: Path) -> None:
    """A real alarm on a guard that sleeps, in a copy of the hooks folder with a short deadline."""
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    text = (HOOKS / "pre-tool-dispatch.py").read_text(encoding="utf-8")
    text, n = re.subn(r"^DEADLINE_S = 45\.0$", "DEADLINE_S = 0.5", text, flags=re.MULTILINE)
    assert n == 1
    (hooks / "pre-tool-dispatch.py").write_text(text, encoding="utf-8")
    for name, _ in dispatch.GUARDS:
        body = "    return 0\n"
        if name == "pre-tool-token-budget":
            body = f"    print({_says(additionalContext=chr(107))!r})\n    return 0\n"
        if name == "pre-tool-release-age-guard":
            body = "    import time\n    try:\n        time.sleep(30)\n    except Exception:\n        pass\n    return 0\n"
        (hooks / f"{name}.py").write_text(f"def main():\n{body}", encoding="utf-8")
    raw = json.dumps({"tool_name": "Bash", "tool_input": {"command": "x"}})
    done = subprocess.run([sys.executable, str(hooks / "pre-tool-dispatch.py")], input=raw, capture_output=True, text=True, timeout=20, check=False)
    assert done.returncode == 0 and json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"] == "k"
    assert "did not finish" in done.stderr


# What a weakened package-manager file looks like: yarn install scripts switched back on.
_YARN_WEAKENED = "enableScripts: true\n"


def test_no_package_is_declared_because_one_that_cannot_be_fetched_stops_every_guard() -> None:
    header = (HOOKS / "pre-tool-dispatch.py").read_text(encoding="utf-8").split("# ///")[1]
    assert re.search(r"^# dependencies = \[\]$", header, re.MULTILINE)


@pytest.mark.real_subprocess("uv")
def test_every_guard_still_works_offline_with_an_empty_package_cache(tmp_path: Path) -> None:
    raw = json.dumps({"tool_name": "Bash", "tool_input": {"command": "npx playwright init-agents"}, "cwd": str(tmp_path)})
    env = {**os.environ, "HOME": str(tmp_path), "CLAUDE_PROJECT_DIR": str(tmp_path), "UV_CACHE_DIR": str(tmp_path / "uv"), "UV_OFFLINE": "1", "UV_PYTHON": sys.executable}
    done = subprocess.run([exe("uv"), "run", "--script", "--quiet", str(HOOKS / "pre-tool-dispatch.py")], input=raw, capture_output=True, text=True, timeout=60, env=env, check=False)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_a_guard_that_lacks_a_package_is_asked_again_in_its_own_process(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real pkg-guard on a real .yarnrc.yml, in a process where yaml cannot be imported."""
    raw = json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(tmp_path / ".yarnrc.yml"), "content": _YARN_WEAKENED}, "cwd": str(tmp_path)})
    monkeypatch.setitem(sys.modules, "yaml", None)
    alone: list[tuple[str, str]] = []

    def record(name: str, payload: str) -> tuple[int, str, str]:
        alone.append((name, payload))
        return 0, _says(permissionDecision="deny", permissionDecisionReason="alone"), ""

    monkeypatch.setattr(dispatch, "ask_alone", record)
    code, out, problems = dispatch.run(raw, "Write")
    assert alone == [("pre-tool-pkg-guard", raw)]
    assert (code, json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"], problems) == (0, "alone", [])


@pytest.mark.real_subprocess("uv", "bash")
def test_the_guard_asked_alone_gives_its_real_verdict(tmp_path: Path) -> None:
    payload = {"tool_name": "Write", "tool_input": {"file_path": str(tmp_path / ".yarnrc.yml"), "content": _YARN_WEAKENED}, "cwd": str(tmp_path)}
    code, out, err = dispatch.ask_alone("pre-tool-pkg-guard", json.dumps(payload))
    assert code == 0, err
    assert "enableScripts" in json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]
