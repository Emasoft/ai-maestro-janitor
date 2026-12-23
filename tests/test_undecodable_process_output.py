"""A process name with a byte that is not UTF-8 must not blind or crash the janitor (TRDD-712RJSZ7).

`ps` cuts long command lines, sometimes inside a multi-byte character. On 2026-12-23 that raised UnicodeDecodeError out of
git_utils and stopped a release; in fleet_scan the same error read as "no process is running".
"""

from __future__ import annotations

import ast
import os
import re
import sys
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent
_SCRIPTS = _REPO / "scripts"
sys.path.insert(0, str(_SCRIPTS / "lib"))

import fleet_scan  # noqa: E402
import git_utils  # noqa: E402
import memory_guard  # noqa: E402
import runaway_guard  # noqa: E402
import state  # noqa: E402
import temp_sweep  # noqa: E402


@pytest.fixture()
def fake_tool(tmp_path: Path):
    """Returns a maker of executables that print the given bytes, whatever their arguments."""

    def make(name: str, output: bytes) -> str:
        data = tmp_path / f"{name}.out"
        data.write_bytes(output)
        tool = tmp_path / name
        tool.write_text(f'#!/bin/sh\nexec /bin/cat "{data}"\n', encoding="utf-8")
        tool.chmod(0o755)
        return str(tool)

    return make


def test_fleet_scan_probe_keeps_the_other_processes(fake_tool) -> None:
    """One bad line must not turn the whole process list into an empty one."""
    out = fleet_scan._run([fake_tool("ps", b"  11 ttys001 caf\xe2 cut\n  12 ttys002 claude --continue\n")])
    assert "12 ttys002 claude --continue" in out


def test_run_subprocess_returns_the_output(fake_tool) -> None:
    """state.run_subprocess promises never to raise."""
    proc = state.run_subprocess([fake_tool("ps", b"bad \xe2 line\ngood line\n")])
    assert proc is not None and "good line" in proc.stdout


def test_git_lock_check_still_sees_a_running_git(fake_tool, monkeypatch: pytest.MonkeyPatch) -> None:
    """The snapshot is taken, and a git process listed after the bad line is still found."""
    tool = fake_tool("ps", b"  PID  PPID ELAPSED COMMAND\n   11     1   00:01 node caf\xe2\n   12     1   00:02 /usr/bin/git status\n")
    monkeypatch.setattr(git_utils, "exe", lambda _name: tool)
    snapshot = git_utils._gather_ps_snapshot()
    assert snapshot is not None and git_utils._live_git_pids(snapshot) == [12]


@pytest.mark.parametrize("guard", [runaway_guard, memory_guard])
def test_guards_still_read_the_process_table(guard, fake_tool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both guards read the table back from a file, which must be decoded as leniently."""
    table = b"  PID  PPID    RSS ELAPSED COMMAND\n   11     1   1000   00:01 node caf\xe2\n   12     1   2000   00:02 python3 job.py\n"
    monkeypatch.setattr(guard, "exe", lambda _name, tool=fake_tool("ps", table): tool)
    rows = guard.snapshot_processes(str(tmp_path / "snapshot.txt"))
    assert 12 in {row.pid for row in rows}


def test_temp_sweep_still_knows_a_held_file_with_a_bad_name(fake_tool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A held path decodes exactly as the file system functions decode it; a changed one would read as free and be deleted."""
    root = tmp_path / "root"
    root.mkdir()
    name = b"caf\xe2-target"
    tool = fake_tool("lsof", b"p1\nn" + str(root).encode() + b"/" + name + b"\n")
    monkeypatch.setattr(temp_sweep, "exe", lambda _name: tool)
    held = temp_sweep.snapshot_open_files([str(root)], timeout_s=30)
    assert held is not None and any(path.endswith(os.fsdecode(name)) for path in held.held_paths)


def test_every_ps_and_lsof_call_says_how_to_decode() -> None:
    """A new `ps` or `lsof` call that decodes strictly fails here, before a strange process name finds it."""
    # publish.py is the one exception: the ubs scanner cannot finish on it, so no commit can change it. It runs by hand,
    # where a crash is seen, and not in the daemon.
    strict: list[str] = []
    seen = 0
    for path in sorted(_SCRIPTS.rglob("*.py")):
        if path == _SCRIPTS / "publish.py":
            continue
        source = path.read_text(encoding="utf-8")
        if not re.search(r'"(ps|lsof)"', source):
            continue
        for node in ast.walk(ast.parse(source)):
            if not (isinstance(node, ast.Call) and ast.unparse(node.func) == "subprocess.run" and node.args):
                continue
            if not re.match(r"\[(exe\()?'(ps|lsof)'", ast.unparse(node.args[0])):
                continue
            seen += 1
            names = {kw.arg for kw in node.keywords}
            if "text" in names and "errors" not in names:
                strict.append(f"{path.relative_to(_REPO)}:{node.lineno}")
    assert seen >= 15, "the search no longer finds the calls it checks"
    assert strict == []
