"""The UBS part of the commit gate: the committed skip list, the UBS limits and notices, and stopping UBS with the commit
(janitor#464, #438, #405, #409, #441).

Real git and the real installed hook, stub and secret scanner, as in test_shield_hook.py; `ubs` is replaced by a shell
script that records what it was given, so a test sees the exact file list and environment and can hang or fail on purpose.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
from exe_path import exe
from test_shield_hook import (
    GOOD_PY,
    HOOK_SCRIPT,
    NO_PATH_PREFIX,
    TOKEN,
    Box,
    _alive,
    _fake_ubs,
    _load_shield_hook,
    _out,
    _stage,
)

# ps and kill: the hook lists processes to find and stop UBS, and the tests stop a process that was re-parented.
pytestmark = [
    pytest.mark.real_subprocess("bun", "git", "ps", "kill", os.path.basename(sys.executable)),
    pytest.mark.skipif(shutil.which("bun", path=os.pathsep.join(["/opt/homebrew/bin", "/usr/local/bin", os.path.expanduser("~/.bun/bin"), os.environ.get("PATH", "")])) is None, reason="bun is not installed (brew install oven-sh/bun/bun): the shield scanner cannot run"),
]

SKIP = ".janitor-ubs-skip"
STUB = HOOK_SCRIPT.parent / "shield-hook-stub.py"
BIG_PY = GOOD_PY * 10  # 20 lines, against the 2 of GOOD_PY


@pytest.fixture
def box(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Box:
    """A fresh repo with the hook installed; UBS variables of the host are removed so each test sets its own."""
    for name in ("UBS_MODULE_TIMEOUT", "UBS_ALLOW_PARTIAL"):
        monkeypatch.delenv(name, raising=False)
    made = Box(tmp_path)
    made.init()
    assert made.hook("install").returncode == 0
    return made


def _ubs(box: Box, body: str = "") -> Path:
    """A fake ubs that appends its arguments to the returned log and then runs `body`."""
    log = _fake_ubs(box)
    (box.base / "fake-tools" / "ubs").write_text(f'#!/bin/sh\necho "$*" >> "{log}"\n{body}\n', encoding="utf-8")
    return log


def _wait_for(done: Callable[[], bool], what: str, seconds: float = 180) -> None:
    deadline = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < deadline, f"waited {seconds}s for {what}"
        time.sleep(0.1)


def test_listed_files_are_not_handed_to_ubs_and_are_named(box: Box) -> None:
    """janitor#464: an `any` entry (exact path or folder) drops the file from UBS and prints it; an entry new since HEAD is marked."""
    log = _ubs(box)
    (box.repo / "fixtures").mkdir()
    _stage(box, "fixtures/broken.py", "def (:\n")
    _stage(box, "one.py", GOOD_PY)
    _stage(box, "kept.py", GOOD_PY)
    _stage(box, SKIP, "# why these\nfixtures/\tany\tbroken on purpose\none.py\tany\tvendored\n")
    done = box.commit()
    assert done.returncode == 0, _out(done)
    assert "--files kept.py " in log.read_text(encoding="utf-8")
    assert "UBS skips fixtures/broken.py [entry new since HEAD]: broken on purpose" in _out(done)
    assert "UBS skips one.py [entry new since HEAD]: vendored" in _out(done)
    _stage(box, "fixtures/broken.py", "def )(:\n")
    again = box.commit()
    assert again.returncode == 0, _out(again)
    assert "UBS skips fixtures/broken.py: broken on purpose" in _out(again)
    # Everything staged was listed, so UBS was not run again, and never with an empty list.
    assert log.read_text(encoding="utf-8").count("--files") == 1


def test_a_blob_entry_covers_only_the_staged_content_it_names(box: Box) -> None:
    """janitor#405, #409: a generated file is skipped by its blob id and scanned again as soon as one byte changes."""
    log = _ubs(box)
    _stage(box, "gen.py", GOOD_PY)
    oid = box.git(box.repo, "rev-parse", ":gen.py").stdout.strip()
    _stage(box, SKIP, f"gen.py\tblob:{oid}\tbuilt from src\n")
    first = box.commit()
    assert first.returncode == 0, _out(first)
    assert "UBS skips gen.py" in _out(first) and not log.exists()
    _stage(box, "gen.py", GOOD_PY + "\n")
    second = box.commit()
    assert second.returncode == 0, _out(second)
    assert "--files gen.py " in log.read_text(encoding="utf-8") and "UBS skips" not in _out(second)


def test_a_skip_list_outside_the_index_skips_nothing(box: Box) -> None:
    """An uncommitted, unstaged list has no effect: only what is committed can leave a file out."""
    log = _ubs(box)
    (box.repo / SKIP).write_text("a.py\tany\tnot staged\n", encoding="utf-8")
    _stage(box, "a.py", GOOD_PY)
    done = box.commit()
    assert done.returncode == 0, _out(done)
    assert "--files a.py " in log.read_text(encoding="utf-8") and "UBS skips" not in _out(done)
    # The same list, once staged, does skip the file: the check above is not passing because lists do nothing.
    box.git(box.repo, "add", SKIP)
    _stage(box, "a.py", GOOD_PY + "\n")
    staged = box.commit()
    assert staged.returncode == 0, _out(staged)
    assert "UBS skips a.py" in _out(staged)


@pytest.mark.parametrize(
    "line",
    [
        "*\tany\tr",
        "*.js\tany\tr",
        "a?.py\tany\tr",
        "/\tany\tr",
        "./\tany\tr",
        "a/../\tany\tr",
        "/abs.py\tany\tr",
        "gen/\tblob:" + "0" * 40 + "\tr",
        "a.py\tblob:abc\tr",
        "a.py\tall\tr",
        "a.py\tany",
        "a.py\tany\t ",
        "a.py any reason",
        "a.py\tany\tr\x1b[2K",
    ],
)
def test_a_line_that_is_not_an_exact_entry_is_refused(monkeypatch: pytest.MonkeyPatch, line: str) -> None:
    """Wildcards, the repository root, a partial blob id, a missing reason: each refuses, naming the line number."""
    hook = _load_shield_hook(monkeypatch)
    with pytest.raises(hook.HookError, match="line 2 is malformed"):
        hook._parse_skip(f"# comment\n{line}\n")


def test_a_malformed_skip_list_refuses_the_commit(box: Box) -> None:
    """The refusal reaches the commit."""
    _ubs(box)
    _stage(box, SKIP, "*\tany\teverything\n")
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0 and ".janitor-ubs-skip line 1 is malformed" in _out(blocked), _out(blocked)
    assert box.commits() == before


def test_a_listed_file_is_still_read_by_the_secret_scan(box: Box) -> None:
    """The skip list concerns UBS only: a made-up secret in a listed file is refused; without it the file is skipped."""
    log = _ubs(box)
    # The list goes in first, so that the listed file is the only staged one when the secret arrives.
    _stage(box, SKIP, "cfg.py\tany\tfixture\n")
    assert box.commit().returncode == 0
    _stage(box, "cfg.py", f'key = "{TOKEN}"\n')
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0 and "cfg.py:1  [github-token]" in _out(blocked), _out(blocked)
    assert box.commits() == before
    _stage(box, "cfg.py", GOOD_PY)
    done = box.commit()
    assert done.returncode == 0, _out(done)
    assert "UBS skips cfg.py" in _out(done) and not log.exists()


def test_a_skip_is_printed_from_a_linked_worktree_too(box: Box) -> None:
    """The skip is printed before the linked-worktree return."""
    _ubs(box)
    tree = box.base / "tree"
    box.git(box.repo, "worktree", "add", "-q", "-b", "side", str(tree))
    _stage(box, SKIP, "a.py\tany\tfixture\n", cwd=tree)
    _stage(box, "a.py", GOOD_PY, cwd=tree)
    _stage(box, "b.py", GOOD_PY, cwd=tree)
    done = box.commit(cwd=tree)
    assert done.returncode == 0, _out(done)
    assert "UBS skips a.py" in _out(done) and "UBS skipped in a linked worktree" in _out(done)


def test_the_hook_limit_reaches_ubs_and_a_partial_pass_is_not_inherited(box: Box) -> None:
    """janitor#405: UBS_MODULE_TIMEOUT follows the git config limit unless exported; UBS_ALLOW_PARTIAL never reaches UBS."""
    log = _ubs(box, f'echo "limit=$UBS_MODULE_TIMEOUT partial=${{UBS_ALLOW_PARTIAL-unset}}" >> "{box.base / "ubs-args.log"}"')
    box.extra_env["UBS_ALLOW_PARTIAL"] = "1"

    def seen(name: str) -> str:
        _stage(box, name, GOOD_PY)
        done = box.commit()
        assert done.returncode == 0, _out(done)
        return log.read_text(encoding="utf-8").splitlines()[-1]

    assert seen("a.py") == "limit=870 partial=unset"
    box.git(box.repo, "config", "janitor.precommitUbsTimeout", "1200")
    assert seen("b.py") == "limit=1170 partial=unset"
    box.extra_env["UBS_MODULE_TIMEOUT"] = "77"
    assert seen("c.py") == "limit=77 partial=unset"


def test_a_ubs_config_that_narrows_the_scan_is_announced(box: Box) -> None:
    """An uncommitted .ubs.json that turns checks off is named; an empty field and a plain one are not."""
    _ubs(box)
    (box.repo / ".ubs.json").write_text('{"only": [], "skip_by_lang": {"py": ["1"]}, "category": "resource-lifecycle", "profile": "loose"}', encoding="utf-8")
    _stage(box, "a.py", GOOD_PY)
    done = box.commit()
    assert done.returncode == 0, _out(done)
    assert ".ubs.json in the working tree sets skip_by_lang, category, profile loose, so UBS checks less" in _out(done), _out(done)
    (box.repo / ".ubs.json").write_text('{"version": 1, "profile": "strict"}', encoding="utf-8")
    _stage(box, "b.py", GOOD_PY)
    assert ".ubs.json" not in _out(box.commit())


def test_a_module_timeout_runs_once_and_lists_the_largest_file_first(box: Box) -> None:
    """janitor#438, #441: no second run under the same limit; the refusal names both sizes, the setting and the skip list."""
    log = _ubs(box, 'echo "MODULE_TIMEOUT: py"\nexit 2')
    _stage(box, "a.py", GOOD_PY)
    _stage(box, "big.py", BIG_PY)
    blocked = box.commit()
    out = _out(blocked)
    assert blocked.returncode != 0 and log.read_text(encoding="utf-8").count("--files") == 1, out
    assert "UBS could not complete its scan (exit 2) on: big.py (20 lines), a.py (2 lines)" in out, out
    assert "git config janitor.precommitUbsTimeout" in out and SKIP in out and "no time per file" in out, out


@pytest.mark.parametrize(("code", "words"), [("1", "is for generated or broken-on-purpose files only"), ("2", "can be left out of UBS in .janitor-ubs-skip")])
def test_a_ubs_refusal_names_the_skip_list_in_its_own_words(box: Box, code: str, words: str) -> None:
    """A finding must not read as something the list is for; an unfinished scan says how to list a file."""
    _ubs(box, f"exit {code}")
    _stage(box, "a.py", GOOD_PY)
    blocked = box.commit()
    assert blocked.returncode != 0 and words in _out(blocked), _out(blocked)


def test_the_hook_timeout_lists_the_largest_file_first(box: Box, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """janitor#438: when the hook's own limit ends the run. UBS is replaced: the shortest accepted limit is 60 s."""
    _ubs(box)
    for key, value in box.env().items():
        if key in ("HOME", "PATH", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", NO_PATH_PREFIX):
            monkeypatch.setenv(key, value)
    hook = _load_shield_hook(monkeypatch)

    class SlowUbs:
        returncode = 0

        def __init__(self, argv: list[str], **kwargs: object) -> None:
            self.calls = 0

        def communicate(self, timeout: float | None = None) -> tuple[str, None]:
            self.calls += 1
            if self.calls == 1:
                raise subprocess.TimeoutExpired("ubs", timeout or 0)
            return "", None

    fake = SimpleNamespace(
        Popen=SlowUbs, run=subprocess.run, PIPE=subprocess.PIPE, STDOUT=subprocess.STDOUT,
        TimeoutExpired=subprocess.TimeoutExpired, SubprocessError=subprocess.SubprocessError,
    )
    monkeypatch.setattr(hook, "subprocess", fake)
    monkeypatch.setattr(hook, "_kill_tree", lambda proc: None)
    (box.repo / "a.py").write_text(GOOD_PY, encoding="utf-8")
    (box.repo / "big.py").write_text(BIG_PY, encoding="utf-8")
    assert hook._ubs_scan(box.repo, [("0" * 40, "a.py"), ("1" * 40, "big.py")]) == 1
    err = capsys.readouterr().err
    assert "did not finish in 900s on: big.py (20 lines), a.py (2 lines)" in err and SKIP in err, err


@pytest.mark.parametrize("how", ["ctrl-c", "git killed"])
def test_stopping_the_commit_leaves_no_ubs_process(box: Box, how: str) -> None:
    """janitor#438: UBS is in a session of its own, so both a Ctrl-C and a killed git must reach it through the hook."""
    pids = box.base / "pids"
    _ubs(box, f'sleep 120 &\necho "$$ $!" > "{pids}.tmp"\nmv "{pids}.tmp" "{pids}"\nwait')
    _stage(box, "a.py", GOOD_PY)
    before = box.commits()
    with (box.base / "commit.log").open("w", encoding="utf-8") as out:
        git = subprocess.Popen([exe("git"), "-C", str(box.repo), "commit", "-q", "-m", "c"], env=box.env(), stdout=out, stderr=out, start_new_session=True)
    started: list[int] = []
    try:
        _wait_for(pids.exists, "the hook to start UBS")
        started = [int(field) for field in pids.read_text(encoding="utf-8").split()]
        if how == "ctrl-c":
            os.killpg(git.pid, signal.SIGINT)
        else:
            git.kill()
        git.wait(timeout=180)
        _wait_for(lambda: not any(_alive(pid) for pid in started), f"the UBS processes {started} to end", 60)
        assert box.commits() == before
    finally:
        # Only what this test started: the group of its own git, and the two processes its fake ubs reported.
        with contextlib.suppress(OSError):
            os.killpg(git.pid, signal.SIGKILL)
        for pid in started:
            if _alive(pid):
                os.kill(pid, signal.SIGKILL)
        git.wait()


@pytest.mark.parametrize("whole_group", [True, False])
def test_the_stub_lets_the_scan_finish_after_an_interrupt(tmp_path: Path, whole_group: bool) -> None:
    """janitor#438: the stub waits for the script (which is stopping UBS) instead of killing it, and still refuses."""
    scripts = tmp_path / "plugin" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "shield_hook.py").write_text(
        "import signal, time\n"
        "from pathlib import Path\n"
        "here = Path(__file__).resolve().parent\n"
        "stop = []\n"
        "signal.signal(signal.SIGINT, lambda *args: stop.append(1))\n"
        "(here / 'ready').touch()\n"
        "while not stop:\n"
        "    time.sleep(0.05)\n"
        "time.sleep(2)  # the time it needs to stop UBS\n"
        "(here / 'done').touch()\n",
        encoding="utf-8",
    )
    proc = subprocess.Popen([sys.executable, str(STUB), "--plugin-root", str(scripts.parent)], start_new_session=True)
    try:
        _wait_for((scripts / "ready").exists, "the script to start")
        (os.killpg if whole_group else os.kill)(proc.pid, signal.SIGINT)
        assert proc.wait(timeout=60) != 0
        assert (scripts / "done").exists(), "the stub killed the script before it was done"
    finally:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def test_the_kill_finishes_when_the_hook_is_killed_meanwhile(tmp_path: Path) -> None:
    """A stub installed by an earlier version SIGKILLs the script 0.25 s after Ctrl-C; the kill of UBS must still happen."""
    script = (
        "import os, signal, subprocess, sys, time\n"
        f"sys.path.insert(0, {str(HOOK_SCRIPT.parent)!r})\n"
        "import shield_hook as hook\n"
        "me, real = os.getpid(), hook._kill_tree\n"
        "def slow(proc):\n"
        "    os.kill(me, signal.SIGKILL)\n"
        "    time.sleep(0.5)\n"
        "    real(proc)\n"
        "hook._kill_tree = slow\n"
        "proc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
        "print(proc.pid, flush=True)\n"
        "hook._kill_tree_detached(proc)\n"
    )
    done = subprocess.run([sys.executable, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120, check=False)
    assert done.stdout.strip(), done.stderr
    child = int(done.stdout.split()[0])
    try:
        assert done.returncode == -signal.SIGKILL, done.stderr
        _wait_for(lambda: not _alive(child), f"process {child} to end", 30)
    finally:
        if _alive(child):
            os.kill(child, signal.SIGKILL)
