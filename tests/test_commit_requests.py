"""Commit requests of the janitor mod, served by the daemon (scripts/lib/commit_requests.py, TRDD-HYHUEHDK points 1 to 3).

Real git repositories in tmp_path and real child processes. The secret scan of the child is a fake scanner in a
throwaway plugin tree, because the real one needs bun. No test waits for a machine-speed deadline: a wait ends when
the child ended, and its limit only stops a test that hangs.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import commit_requests as cr
import pytest
from exe_path import exe

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
DATA_REL = Path(".claude") / "plugins" / "data" / "ai-maestro-janitor-ai-maestro-plugins"
HANG_LIMIT_S = 600
pytestmark = pytest.mark.real_subprocess("git", os.path.basename(sys.executable))


def _git(root: Path, *args: str) -> str:
    return subprocess.run([exe("git"), *args], cwd=root, capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An active janitor in a private HOME, with no host git configuration and no quiet window."""
    base = tmp_path.resolve() / "home"
    (base / DATA_REL).mkdir(parents=True)
    store = tmp_path.resolve() / "store"
    store.mkdir()
    (store / "auto-commit-settings.json").write_text(json.dumps({"settings": {"quiet_window_s": 0}, "projects": {}}))
    monkeypatch.setenv("HOME", str(base))
    monkeypatch.setenv("JANITOR_AUTO_COMMIT_DIR", str(store))
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(base / DATA_REL / "global-state"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(base / ".gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    return base


def _repo(root: Path, *, janitor: bool = True) -> Path:
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.name", "Test")
    _git(root, "config", "user.email", "test" + "@" + "users.noreply.github.com")
    _git(root, "config", "commit.gpgsign", "false")
    (root / "a.txt").write_text("a\n")
    (root / ".gitignore").write_text(".janitor/\n")
    _git(root, "add", "a.txt", ".gitignore")
    _git(root, "commit", "-qm", "init")
    if janitor:
        (root / ".janitor").mkdir()
    return root


@pytest.fixture
def repo(home: Path) -> Path:
    return _repo(home.parent / "repo")


@pytest.fixture
def tree(home: Path) -> Path:
    """A plugin tree with this repo's Python and a scanner that finds nothing."""
    base = home.parent / "plugin"
    shutil.copytree(SCRIPTS / "lib", base / "scripts" / "lib", ignore=shutil.ignore_patterns("__pycache__", "repomap"))
    shutil.copy(SCRIPTS / "auto_commit_cli.py", base / "scripts" / "auto_commit_cli.py")
    (base / "scripts" / "shield_scan").mkdir()
    scanner = base / "scripts" / "lib" / "staged_secret_scan.py"
    scanner.write_text(scanner.read_text().replace('if __name__ == "__main__":', 'if __name__ == "__main__":\n    raise SystemExit(0)\nif False:'))
    return base


@pytest.fixture
def lines() -> list[str]:
    return []


@pytest.fixture
def runner(tree: Path, lines: list[str]) -> cr.Runner:
    return cr.Runner(tree=lambda: tree, log=lines.append)


def _request(repo: Path | str, /, **changes: Any) -> Path:
    folder = cr.requests_dir()
    folder.mkdir(parents=True, exist_ok=True)
    data = {"version": 1, "root": str(repo), "session": "s-1", "requested_at": 1_800_000_000, **changes}
    path = folder / f"{cr.request_key(repo)}.json"
    path.write_text(json.dumps(data))
    return path


def _settle(runner: cr.Runner) -> None:
    limit = time.monotonic() + HANG_LIMIT_S
    runner.step()
    while runner.children:
        assert time.monotonic() < limit, "the commit child hangs"
        time.sleep(0.05)
        runner.step()

def test_the_mod_follows_the_contract(tmp_path: Path) -> None:
    """hooks/turns/auto-commit.ts writes the requests: its names and limits are the ones the docstring gives, the key in
    its test is the one this module computes, and a request as it writes it is accepted."""
    hooks = Path(__file__).resolve().parent.parent / "hooks"
    block = re.search(r"^export const REQUEST = \{(.*?)^\} as const", (hooks / "turns" / "auto-commit.ts").read_text(encoding="utf-8"), re.MULTILINE | re.DOTALL)
    assert block is not None
    values = dict(re.findall(r'(\w+): "?([^",]+)"?,', block.group(1)))
    assert values == {
        "folder": cr.requests_dir().name, "beat": "commit-requests.last-run.ts", "version": str(cr.VERSION),
        "beatMaxS": "180", "deniedS": "3600", "waitMaxS": "600",
    }
    contract = " ".join((cr.__doc__ or "").split())
    for limit in ("commit-requests.last-run.ts (epoch seconds as text)", "is less than 180 seconds old", "denied_at is less than 3600 seconds old", "requested_at is more than 600 seconds old"):
        assert limit in contract, limit
    key = cr.request_key("/p")
    assert f'const KEY = "{key}"' in (hooks / "tests" / "turns-rules.test.ts").read_text(encoding="utf-8")
    request = tmp_path / f"{key}.json"
    request.write_text('{"version":1,"root":"/p","session":"abcdefgh-1","requested_at":1790000000}', encoding="utf-8")
    assert cr.read_request(request, key) == cr.Request("/p", "abcdefgh-1", 1790000000.0)


def test_a_request_is_committed_and_removed(runner: cr.Runner, repo: Path) -> None:
    (repo / "a.txt").write_text("changed\n")
    _request(repo)
    _settle(runner)
    assert _git(repo, "log", "-1", "--format=%s").startswith("chore: automatic turn-end checkpoint")
    assert _git(repo, "show", "HEAD:a.txt") == "changed"
    assert list(cr.requests_dir().iterdir()) == []


def test_the_hooks_of_the_repository_run_with_the_path_of_the_daemon(
    runner: cr.Runner, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also when the daemon's own environment carries a git setting that switches hooks off."""
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text('#!/bin/sh\nprintf "%s" "$PATH" > "$(git rev-parse --show-toplevel)/.janitor/hook-path"\n')
    hook.chmod(0o755)
    monkeypatch.setenv("PATH", os.environ["PATH"] + os.pathsep + "/daemon-extra-dir")
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.hooksPath")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "/dev/null")
    (repo / "a.txt").write_text("changed\n")
    _request(repo)
    _settle(runner)
    assert "/daemon-extra-dir" in (repo / ".janitor" / "hook-path").read_text().split(os.pathsep)


def test_a_paused_repository_is_not_committed(runner: cr.Runner, repo: Path, home: Path) -> None:
    """run_once checks the switches again: the request alone gives no right to commit."""
    before = _git(repo, "rev-parse", "HEAD")
    (repo / ".no-auto-commit").write_text("")
    (repo / "a.txt").write_text("changed\n")
    _request(repo)
    _settle(runner)
    assert _git(repo, "rev-parse", "HEAD") == before
    assert "skipped" in (repo / ".janitor" / "logs" / "auto-commit.log").read_text()


def test_step_does_not_wait_for_a_commit_and_a_second_repository_is_served_meanwhile(runner: cr.Runner, repo: Path, home: Path) -> None:
    gate = home.parent / "gate"
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text(f'#!/bin/sh\nwhile [ ! -e "{gate}" ]; do sleep 0.1; done\n')
    hook.chmod(0o755)
    (repo / "a.txt").write_text("changed\n")
    slow = cr.request_key(repo)
    _request(repo)
    runner.step()
    assert set(runner.children) == {slow}
    other = _repo(home.parent / "other")
    (other / "a.txt").write_text("changed too\n")
    _request(other)
    limit = time.monotonic() + HANG_LIMIT_S
    try:
        runner.step()
        while cr.request_key(other) in runner.children:
            assert time.monotonic() < limit
            time.sleep(0.05)
            runner.step()
        assert _git(other, "show", "HEAD:a.txt") == "changed too"
        assert slow in runner.children
    finally:
        gate.write_text("")
        _settle(runner)


def test_a_request_written_during_a_commit_is_kept_and_served_next(runner: cr.Runner, repo: Path, home: Path) -> None:
    gate = home.parent / "gate"
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text(f'#!/bin/sh\n: > "{gate}.reached"\nwhile [ ! -e "{gate}" ]; do sleep 0.1; done\n')
    hook.chmod(0o755)
    (repo / "a.txt").write_text("first\n")
    _request(repo)
    limit = time.monotonic() + HANG_LIMIT_S
    runner.step()
    try:
        while not Path(f"{gate}.reached").exists():
            assert time.monotonic() < limit
            time.sleep(0.05)
        (repo / "a.txt").write_text("second\n")
        newer = _request(repo, requested_at=1_800_000_100)
        runner.step()
        assert newer.exists() and len(runner.children) == 1
    finally:
        gate.write_text("")
    _settle(runner)
    assert _git(repo, "show", "HEAD:a.txt") == "second"
    assert _git(repo, "show", "HEAD^:a.txt") == "first"


@pytest.mark.parametrize(
    "changes",
    [
        {"version": 2},
        {"version": True},
        {"root": "relative/path"},
        {"root": 5},
        {"requested_at": "now"},
        {"requested_at": True},
        {"session": ["x"]},
    ],
)
def test_a_malformed_request_starts_nothing_and_is_removed(runner: cr.Runner, repo: Path, changes: dict[str, Any], lines: list[str]) -> None:
    _request(repo, **changes)
    runner.step()
    assert runner.children == {} and list(cr.requests_dir().iterdir()) == []
    assert len(lines) == 1 and "refused" in lines[0]


@pytest.mark.parametrize("text", ["not json", "[]"])
def test_a_file_that_is_no_json_object_is_refused(runner: cr.Runner, repo: Path, text: str) -> None:
    _request(repo).write_text(text)
    runner.step()
    assert runner.children == {} and list(cr.requests_dir().iterdir()) == []


def test_a_request_over_the_size_limit_is_refused(runner: cr.Runner, repo: Path) -> None:
    path = _request(repo)
    path.write_text(path.read_text() + " " * cr.MAX_REQUEST_BYTES)
    runner.step()
    assert runner.children == {} and list(cr.requests_dir().iterdir()) == []


def test_a_request_under_the_name_of_another_root_is_refused(runner: cr.Runner, repo: Path) -> None:
    path = _request(repo)
    path.rename(path.with_name("0" * 16 + ".json"))
    runner.step()
    assert runner.children == {}


def test_a_link_is_not_followed(runner: cr.Runner, repo: Path, home: Path) -> None:
    path = _request(repo)
    target = home.parent / "elsewhere.json"
    path.rename(target)
    path.symlink_to(target)
    runner.step()
    assert runner.children == {} and target.exists() and not os.path.lexists(path)


def test_a_file_of_another_owner_is_refused(runner: cr.Runner, repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = _request(repo).parent
    real = os.getuid()
    calls = iter([real])  # the folder check sees the real owner, the file check another one
    monkeypatch.setattr(cr.os, "getuid", lambda: next(calls, real + 1))
    runner.step()
    assert runner.children == {} and list(folder.iterdir()) == []


def test_the_folder_itself_may_not_be_a_link(runner: cr.Runner, repo: Path, home: Path) -> None:
    folder = _request(repo).parent
    folder.rename(home.parent / "moved")
    folder.symlink_to(home.parent / "moved")
    with pytest.raises(RuntimeError):
        runner.step()
    assert runner.children == {}


def test_a_root_that_is_no_janitor_repository_is_never_committed(runner: cr.Runner, home: Path, lines: list[str]) -> None:
    """No .janitor folder, a linked .janitor, no git, a folder inside a repository, a linked root, a root below a link, a missing root."""
    base = home.parent
    plain = _repo(base / "plain", janitor=False)
    linked = _repo(base / "linked", janitor=False)
    (base / "real-janitor").mkdir()
    (linked / ".janitor").symlink_to(base / "real-janitor")
    (base / "nogit" / ".janitor").mkdir(parents=True)
    good = _repo(base / "good")
    (good / "sub" / ".janitor").mkdir(parents=True)
    (base / "alias").symlink_to(good)
    (base / "alias-parent").symlink_to(base)
    roots = [plain, linked, base / "nogit", good / "sub", base / "missing", base / "alias", base / "alias-parent" / "good"]
    heads = {root: _git(root, "rev-parse", "HEAD") for root in (plain, linked, good)}
    for root in (plain, linked, good):
        (root / "a.txt").write_text("changed\n")
    for root in roots:
        _request(root)
    _settle(runner)
    while runner.has_work():
        _settle(runner)
    assert {root: _git(root, "rev-parse", "HEAD") for root in heads} == heads
    assert list(cr.requests_dir().iterdir()) == [] and len(lines) == len(roots)


def test_no_value_of_the_file_reaches_a_shell(runner: cr.Runner, home: Path) -> None:
    root = _repo(home.parent / "a; touch pwned; $(touch pwned) `touch pwned`")
    (root / "a.txt").write_text("changed\n")
    _request(root, session="$(touch pwned); --root /")
    _settle(runner)
    assert _git(root, "show", "HEAD:a.txt") == "changed"
    assert not [p for p in (home.parent, root, Path.cwd()) if (p / "pwned").exists()]


@pytest.mark.skipif(os.getuid() == 0, reason="root reads every folder")
def test_a_refused_root_leaves_a_note_that_the_next_success_removes(runner: cr.Runner, repo: Path) -> None:
    (repo / "a.txt").write_text("changed\n")
    key = cr.request_key(repo)
    note = cr.requests_dir() / f"{key}.denied"
    _request(repo)
    repo.chmod(0)
    try:
        _settle(runner)
    finally:
        repo.chmod(0o755)
    data = json.loads(note.read_text())
    assert data["version"] == 1 and data["root_hash"] == key and abs(data["denied_at"] - time.time()) < HANG_LIMIT_S
    assert str(repo) not in note.read_text()
    assert [p.name for p in cr.requests_dir().iterdir()] == [note.name]
    _request(repo)
    _settle(runner)
    assert not note.exists() and _git(repo, "show", "HEAD:a.txt") == "changed"


def test_a_request_taken_by_a_daemon_that_died_is_served_by_the_next(runner: cr.Runner, repo: Path) -> None:
    (repo / "a.txt").write_text("changed\n")
    path = _request(repo)
    path.rename(path.with_suffix(".running"))
    _settle(runner)
    assert _git(repo, "show", "HEAD:a.txt") == "changed" and list(cr.requests_dir().iterdir()) == []


def test_a_child_over_its_time_limit_is_ended(tree: Path, repo: Path, home: Path, lines: list[str]) -> None:
    hook = repo / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nsleep 900\nexit 1\n")  # ends by itself, so a broken limit leaves nothing behind for good
    hook.chmod(0o755)
    before = _git(repo, "rev-parse", "HEAD")
    (repo / "a.txt").write_text("changed\n")
    _request(repo)
    runner = cr.Runner(tree=lambda: tree, log=lines.append, child_limit_s=0.0)
    _settle(runner)
    assert _git(repo, "rev-parse", "HEAD") == before
    assert any("time limit" in line for line in lines)


def test_a_request_stays_when_no_worker_can_start(repo: Path, lines: list[str]) -> None:
    """The mod sees it grow old and commits by itself, so the commit is not lost."""
    path = _request(repo)
    with pytest.raises(RuntimeError):
        cr.Runner(tree=lambda: None, log=lines.append).step()
    assert path.exists()


# --------------------------------------------------------------------------- the daemon side


@pytest.fixture
def daemon(home: Path) -> Any:
    from test_daemon import _import_daemon_module  # type: ignore[import-not-found]

    return _import_daemon_module()


def test_the_chore_has_its_own_thread_and_is_no_bulk_task(daemon: Any) -> None:
    task = {t.name: t for t in daemon._build_tasks()}["commit-requests"]
    assert task.own_thread and not task.background


def test_the_rotator_thread_still_gets_the_rotator_task(daemon: Any) -> None:
    assert daemon._own_thread_task(daemon._build_tasks(), "oauth-rotator-tick").name == "oauth-rotator-tick"
    assert daemon._own_thread_task(daemon._build_tasks(), "commit-requests").name == "commit-requests"


class _FakeRunner:
    def __init__(self) -> None:
        self.pending = threading.Event()
        self.stepped = threading.Event()
        self.fail = False

    def has_work(self) -> bool:
        return self.pending.is_set()

    def step(self) -> None:
        self.stepped.set()
        if self.fail:
            raise RuntimeError("broken")


def test_the_thread_serves_a_new_request_before_the_next_beat(daemon: Any) -> None:
    fake = _FakeRunner()
    task = daemon.Task("commit-requests", 86400, fake.step, own_thread=True)
    daemon.state.atomic_write(task.last_run_path, str(int(time.time())))
    thread = daemon._CommitRequestThread(task, fake)
    fake.pending.set()
    thread.start()
    try:
        assert fake.stepped.wait(HANG_LIMIT_S)
    finally:
        thread.shutdown(HANG_LIMIT_S)
    assert daemon.gs.read_heartbeat() == 0, "the thread must not write the heartbeat of the main loop"


def test_the_thread_leaves_the_requests_to_a_server_that_claimed_the_chore(daemon: Any) -> None:
    fake = _FakeRunner()
    fake.pending.set()
    thread = daemon._CommitRequestThread(daemon.Task("commit-requests", 0, fake.step, own_thread=True), fake)
    thread.set_yielded(True)
    thread.poll()
    assert not fake.stepped.is_set()
    thread.set_yielded(False)
    thread.poll()
    assert fake.stepped.is_set()


def test_the_thread_stops_under_the_kill_switch(daemon: Any) -> None:
    fake = _FakeRunner()
    fake.pending.set()
    daemon.gs.set_kill_switch("test")
    daemon._CommitRequestThread(daemon.Task("commit-requests", 0, fake.step, own_thread=True), fake).poll()
    assert not fake.stepped.is_set()


def test_a_failing_step_waits_for_the_next_beat(daemon: Any) -> None:
    fake = _FakeRunner()
    fake.pending.set()
    fake.fail = True
    task = daemon.Task("commit-requests", 86400, fake.step, own_thread=True)
    daemon.state.atomic_write(task.last_run_path, str(int(time.time())))
    thread = daemon._CommitRequestThread(task, fake)
    thread.poll()
    assert fake.stepped.is_set()
    fake.stepped.clear()
    thread.poll()
    assert not fake.stepped.is_set()


def test_main_starts_and_stops_the_thread(daemon: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real main(), with only the two thread tasks and nothing that looks at this machine."""
    started: list[str] = []
    fake = _FakeRunner()

    def step() -> None:
        fake.stepped.set()
        daemon.gs.set_kill_switch("test")  # ends the main loop

    class NoThread:
        def __init__(self, *_a: Any, **_k: Any) -> None: ...
        def start(self) -> None: ...
        def shutdown(self, _timeout: float) -> None: ...
        def set_tick_yielded(self, _yielded: bool) -> None: ...

    class Tick(NoThread):
        def __init__(self, task: Any) -> None:
            started.append(task.name)

        def set_yielded(self, _yielded: bool) -> None: ...

    tasks = [daemon.Task("commit-requests", 60, step, own_thread=True), daemon.Task("oauth-rotator-tick", 60, step, own_thread=True)]
    monkeypatch.setattr(daemon, "_build_tasks", lambda: tasks)
    monkeypatch.setattr(daemon, "_commit_runner", fake)
    monkeypatch.setattr(daemon, "_RotatorTickThread", Tick)
    for name in ("_RotatorAlertThread", "_ProcessSizeWatchThread", "_OverrunWatchThread"):
        monkeypatch.setattr(daemon, name, NoThread)
    for name in ("_setup_os_keepalive", "_uninstall_os_keepalive", "task_fleet_stop", "_repair_tool_path"):
        monkeypatch.setattr(daemon, name, lambda: None)
    monkeypatch.setenv("JANITOR_LOG_DIR", str(daemon.gs.global_state_dir()))
    handlers = {number: signal.getsignal(number) for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
    stop = threading.Timer(HANG_LIMIT_S, daemon.gs.set_kill_switch, ("the thread never ran",))
    stop.start()
    try:
        assert daemon.main() == 0
    finally:
        stop.cancel()
        for number, handler in handlers.items():
            signal.signal(number, handler)
    assert fake.stepped.is_set() and started == ["oauth-rotator-tick"]
    assert not [t for t in threading.enumerate() if t.name == "commit-requests"]
