"""Tests for scripts/nudge_snapshot.py, the idle-nudge mod board snapshot (TRDD-GOLIQHY3).

The CLI runs as a subprocess against a fake board in tmp_path, with a fake `gh` first on
PATH (no network) and every janitor state dir in tmp_path. `NUDGE_SNAPSHOT_SCRIPT` may
point at another copy of the script (used to run these tests against deliberately broken
copies, to prove each test can fail).
"""

from __future__ import annotations

import importlib.util
import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest
from exe_path import exe

_REPO = Path(__file__).resolve().parent.parent
_SCRIPT = _REPO / "scripts" / "nudge_snapshot.py"

_GH_STUB = """#!/bin/sh
echo call >> "$FAKE_GH_LOG"
if [ -n "$FAKE_GH_FAIL" ]; then exit 1; fi
cat "$FAKE_GH_OUT"
"""


@pytest.fixture
def env(tmp_path: Path) -> dict[str, object]:
    project = tmp_path / "project"
    (project / "design" / "tasks").mkdir(parents=True)
    bindir = tmp_path / "bin"
    bindir.mkdir()
    gh = bindir / "gh"
    gh.write_text(_GH_STUB)
    gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
    gh_out = tmp_path / "gh-out.json"
    gh_out.write_text("[]")
    # Only what a child process needs: pytest prints this dict when a test fails, so a copy of the
    # whole environment would write the API keys of the machine into the log.
    e = {k: v for k, v in os.environ.items() if k in ("TMPDIR", "LANG", "LC_ALL", "SYSTEMROOT")}
    e.update(
        PATH=str(bindir) + os.pathsep + os.environ.get("PATH", ""),
        HOME=str(tmp_path / "home"),
        JANITOR_GLOBAL_STATE_DIR=str(tmp_path / "global"),
        JANITOR_CONTROL_DIR=str(tmp_path / "control"),
        PYTHONPATH=os.pathsep.join([str(_REPO / "scripts"), str(_REPO / "scripts" / "lib")]),
        FAKE_GH_LOG=str(tmp_path / "gh-calls.log"),
        FAKE_GH_OUT=str(gh_out),
    )
    return {"env": e, "project": project, "gh_out": gh_out, "gh_log": tmp_path / "gh-calls.log"}


def _card(project: Path, n: int, column: str, title: str | None = None) -> Path:
    uid = f"AAAA{n:04d}"
    path = project / "design" / "tasks" / f"TRDD-20261219_1200{n:02d}+0100-{uid}-card-{n}.md"
    shown = title or f"Card {n}"
    path.write_text(f"---\ntrdd-id: {uid}\ntitle: {shown}\ncolumn: {column}\n---\n\n# body\n")
    return path


def _run(env: dict[str, object], *args: str, sid: str | None = "sess-A") -> dict[str, object]:
    argv = [sys.executable, str(_SCRIPT)]
    if sid is not None:
        argv += ["--session-id", sid]
    argv += list(args) or ["--project-root", str(env["project"])]
    proc = subprocess.run(argv, env=env["env"], capture_output=True, text=True, timeout=60)  # type: ignore[call-overload]
    assert proc.returncode == 0, proc.stderr
    lines = proc.stdout.splitlines()
    assert len(lines) == 1, proc.stdout
    out = json.loads(lines[0])
    assert isinstance(out, dict)
    return out


def _gh_calls(env: dict[str, object]) -> int:
    log = env["gh_log"]
    assert isinstance(log, Path)
    return len(log.read_text().splitlines()) if log.exists() else 0


def _cache(env: dict[str, object]) -> Path:
    project = env["project"]
    assert isinstance(project, Path)
    return project / ".janitor" / "state" / "nudge-issues-cache.json"


def test_columns_and_actionable_counts(env: dict[str, object]) -> None:
    p = env["project"]
    assert isinstance(p, Path)
    _card(p, 1, "todo")
    _card(p, 2, "todo")
    _card(p, 3, "design")
    _card(p, 4, "ai_review", "Review me")
    _card(p, 5, "verify_assumptions")
    _card(p, 6, "backburner")
    _card(p, 7, "blocked")
    _card(p, 8, "human_review")
    _card(p, 9, "complete")
    _card(p, 10, "testing")
    _card(p, 11, "dev")
    out = _run(env)
    assert "error" not in out, out
    assert out["columns"] == {
        "ai_review": 1, "backburner": 1, "blocked": 1, "design": 1, "dev": 1,
        "human_review": 1, "testing": 1, "todo": 2, "verify_assumptions": 1,
    }
    act = out["actionable"]
    assert isinstance(act, dict)
    assert act["count"] == 7
    assert [(c["id"], c["column"]) for c in act["top"]] == [
        ("AAAA0004", "ai_review"), ("AAAA0010", "testing"), ("AAAA0011", "dev"),
        ("AAAA0005", "verify_assumptions"), ("AAAA0001", "todo"),
    ]
    assert act["top"][0]["title"] == "Review me"
    assert out["non_actionable"] == {"count": 3}


def test_done_true_on_empty_board_with_zero_issues(env: dict[str, object]) -> None:
    out = _run(env)
    assert out["open_issues"] == 0
    assert out["issues_source"] == "live"
    assert out["done"] is True


def test_done_false_with_one_open_issue(env: dict[str, object]) -> None:
    gh_out = env["gh_out"]
    assert isinstance(gh_out, Path)
    gh_out.write_text(json.dumps([{"number": 7}]))
    out = _run(env)
    assert out["open_issues"] == 1
    assert out["done"] is False


def test_done_false_with_one_actionable_card(env: dict[str, object]) -> None:
    p = env["project"]
    assert isinstance(p, Path)
    _card(p, 1, "todo")
    out = _run(env)
    assert out["open_issues"] == 0
    assert out["done"] is False


def test_fresh_cache_is_not_refetched(env: dict[str, object]) -> None:
    cache = _cache(env)
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps({"count": 3, "epoch": int(time.time()) - 10}))
    out = _run(env)
    assert out["open_issues"] == 3
    assert out["issues_source"] == "cache"
    assert _gh_calls(env) == 0


def test_stale_cache_is_refetched_and_rewritten(env: dict[str, object]) -> None:
    cache = _cache(env)
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps({"count": 3, "epoch": int(time.time()) - 700}))
    gh_out = env["gh_out"]
    assert isinstance(gh_out, Path)
    gh_out.write_text(json.dumps([{"number": 1}, {"number": 2}]))
    out = _run(env)
    assert out["open_issues"] == 2
    assert out["issues_source"] == "live"
    assert _gh_calls(env) == 1
    assert json.loads(cache.read_text())["count"] == 2


def test_gh_failure_falls_back_to_cache(env: dict[str, object]) -> None:
    cache = _cache(env)
    cache.parent.mkdir(parents=True)
    cache.write_text(json.dumps({"count": 4, "epoch": int(time.time()) - 700}))
    env["env"]["FAKE_GH_FAIL"] = "1"  # type: ignore[index]
    out = _run(env)
    assert _gh_calls(env) == 1
    assert out["open_issues"] == 4
    assert out["issues_source"] == "cache"


def test_gh_failure_without_cache_uses_snapshot_then_none(env: dict[str, object]) -> None:
    env["env"]["FAKE_GH_FAIL"] = "1"  # type: ignore[index]
    out = _run(env)
    assert out["open_issues"] is None
    assert out["issues_source"] == "none"
    assert out["done"] is False  # unknown is not zero
    seen = _cache(env).parent / "issues-watch-seen.json"
    seen.write_text(json.dumps({"1": "a", "2": "b"}))
    out = _run(env)
    assert out["open_issues"] == 2
    assert out["issues_source"] == "snapshot"


def test_lease_held_by_first_session_only(env: dict[str, object]) -> None:
    assert _run(env, sid="sess-A")["lease"] == {"held": True}
    assert _run(env, sid="sess-B")["lease"] == {"held": False}
    assert _run(env, sid="sess-A")["lease"] == {"held": True}


def test_signature_changes_when_a_card_changes_column(env: dict[str, object]) -> None:
    p = env["project"]
    assert isinstance(p, Path)
    card = _card(p, 1, "todo")
    first = _run(env)["signature"]
    assert _run(env)["signature"] == first  # stable when nothing moved
    card.write_text(card.read_text().replace("column: todo", "column: dev"))
    assert _run(env)["signature"] != first


def test_error_path_prints_one_json_line(env: dict[str, object], tmp_path: Path) -> None:
    out = _run(env, "--project-root", str(env["project"]), sid=None)
    assert set(out) == {"error"}
    out = _run(env, "--project-root", str(tmp_path / "missing"))
    assert set(out) == {"error"}

def _hermetic_git(env: dict[str, object]) -> None:
    """No inherited GIT_* (a hook sets GIT_DIR) and no repository found above tmp_path."""
    e = env["env"]
    project = env["project"]
    assert isinstance(e, dict) and isinstance(project, Path)
    for key in [k for k in e if k.startswith("GIT_")]:
        del e[key]
    e.update(GIT_CEILING_DIRECTORIES=str(project.parent), GIT_CONFIG_NOSYSTEM="1")


def _repo(env: dict[str, object]) -> Path:
    """The fake project as a clean repository with one commit."""
    _hermetic_git(env)
    project, e = env["project"], env["env"]
    assert isinstance(project, Path) and isinstance(e, dict)
    (project / ".gitignore").write_text(".janitor/\n")
    (project / "tracked.txt").write_text("a\n")
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false"]
    for args in (["init", "-q"], ["add", ".gitignore", "tracked.txt"], ["commit", "-q", "-m", "baseline"]):
        subprocess.run([exe("git"), *identity, *args], cwd=str(project), env=e, capture_output=True, check=True, timeout=30)
    return project


def test_uncommitted_counts_git_status_entries(env: dict[str, object]) -> None:
    p = _repo(env)
    assert _run(env)["uncommitted"] == 0
    (p / "tracked.txt").write_text("changed\n")
    for n in range(3):
        (p / f"new-{n}.txt").write_text("x\n")
    assert _run(env)["uncommitted"] == 4


def test_uncommitted_does_not_change_the_signature(env: dict[str, object]) -> None:
    p = _repo(env)
    clean = _run(env)
    (p / "new.txt").write_text("x\n")
    dirty = _run(env)
    assert (clean["uncommitted"], dirty["uncommitted"]) == (0, 1)
    assert dirty["signature"] == clean["signature"]


def test_uncommitted_is_null_outside_a_repository(env: dict[str, object]) -> None:
    _hermetic_git(env)
    out = _run(env)
    assert "error" not in out, out
    assert out["uncommitted"] is None


def test_uncommitted_is_null_without_git(env: dict[str, object]) -> None:
    gh_log = env["gh_log"]
    assert isinstance(gh_log, Path)
    env["env"]["PATH"] = str(gh_log.parent / "bin")  # type: ignore[index]
    out = _run(env)
    assert "error" not in out, out
    assert out["uncommitted"] is None


def test_uncommitted_is_null_when_git_status_times_out(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The 5 s limit is read from the call itself: a wall-clock bound would depend on machine load."""
    monkeypatch.syspath_prepend(str(_SCRIPT.parent / "lib"))
    spec = importlib.util.spec_from_file_location("nudge_snapshot_under_test", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    seen: list[tuple[list[str], object]] = []

    def time_out(cmd: list[str], **kwargs: object) -> None:
        seen.append((cmd, kwargs.get("timeout")))
        raise subprocess.TimeoutExpired(cmd, 5)

    monkeypatch.setattr(subprocess, "run", time_out)
    assert module._uncommitted(tmp_path) is None
    assert seen == [(["git", "status", "--porcelain"], 5)]
