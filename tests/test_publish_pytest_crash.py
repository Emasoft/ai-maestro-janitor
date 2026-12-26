"""A crashed xdist worker must fail the publish pytest gate, never hang it (TRDD-9KKPFYTP).

Each scenario runs in a child python with its own hard timeout, so a regression
cannot hang the suite that runs it. Survivors are checked by process-group id.
"""
from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
from pathlib import Path

import pytest
from exe_path import exe

ROOT = Path(__file__).resolve().parent.parent

_REPRO = """
import os, signal, time, pytest

@pytest.mark.parametrize("i", range(20))
def test_sleep(i):
    if i == 0:
        open(os.environ["PGID_FILE"], "w").write(str(os.getpgid(0)))
    time.sleep(3)

def test_kill():
    time.sleep(1)
    os.kill(os.getpid(), signal.SIGKILL)
"""

# Runs the real helper from publish.py; exit 3 = helper timed out and killed the group.
_DRIVER = """
import subprocess, sys
sys.path.insert(0, {scripts!r})
import publish
from pathlib import Path
cmd = ["uv", "run", "--project", {root!r}, "--extra", "dev", "pytest", {test!r},
       "--rootdir", {tmp!r}, "-p", "no:cacheprovider", "-x", "-q", "-n", "4",
       "--dist", "loadgroup", "--timeout=300", "--timeout-method=thread"] + {extra!r}
try:
    sys.exit(publish.run_pytest_in_own_session(cmd, Path({tmp!r}), {timeout}))
except subprocess.TimeoutExpired:
    sys.exit(3)
"""


def _run_scenario(tmp_path: Path, extra: list[str], timeout: int) -> tuple[int, int]:
    """Run the crash scenario; return (driver exit code, pgid of the pytest run)."""
    test = tmp_path / "test_repro.py"
    test.write_text(_REPRO)
    pgid_file = tmp_path / "pgid"
    driver = textwrap.dedent(_DRIVER).format(
        scripts=str(ROOT / "scripts"), root=str(ROOT), test=str(test),
        tmp=str(tmp_path), extra=extra, timeout=timeout)
    p = subprocess.run([sys.executable, "-c", driver], timeout=240,
                       env={**os.environ, "PGID_FILE": str(pgid_file)},
                       capture_output=True, text=True)
    return p.returncode, int(pgid_file.read_text())


def _group_states(pgid: int) -> list[str]:
    """The `ps` state of every process of the group; a dead one that is not collected yet starts with Z."""
    out = subprocess.run([exe("ps"), "-e", "-o", "pgid=", "-o", "stat="], capture_output=True, text=True, check=True).stdout
    return [r[1] for r in (ln.split() for ln in out.splitlines()) if len(r) == 2 and int(r[0]) == pgid]


def _has_live_member(pgid: int) -> bool:
    return any(not s.startswith("Z") for s in _group_states(pgid))


def _group_gone(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        # WHY: macOS answers "permission denied" for a group whose members are all dead but not yet
        # collected by the system, which a loaded host does late. Only `ps` can tell that from a survivor.
        pass
    # WHY for a plain success too: Linux accepts the signal for a group that holds only dead, uncollected
    # members, so "the group exists" is not "something survived" there either.
    return not _has_live_member(pgid)


@pytest.mark.skipif(not hasattr(os, "killpg"), reason="needs POSIX process groups")
def test_group_check_accepts_dead_members_and_refuses_a_survivor(monkeypatch: pytest.MonkeyPatch) -> None:
    """A killed but uncollected leader alone counts as gone; with a live member beside it, it does not."""
    real_killpg = os.killpg

    def linux_killpg(pgid: int, sig: int) -> None:
        """Answer the existence check as Linux does: a group of dead members still exists."""
        if sig != 0:
            real_killpg(pgid, sig)

    leader = subprocess.Popen([exe("sh"), "-c", "sleep 60 & wait"], start_new_session=True)
    try:
        deadline = time.monotonic() + 30
        while len(_group_states(leader.pid)) < 2 and time.monotonic() < deadline:
            time.sleep(0.05)
        os.kill(leader.pid, signal.SIGKILL)  # the leader stays a zombie: nobody waits for it yet
        while "Z" not in {s[0] for s in _group_states(leader.pid)} and time.monotonic() < deadline:
            time.sleep(0.05)
        assert _has_live_member(leader.pid)
        assert not _group_gone(leader.pid)
        os.killpg(leader.pid, signal.SIGKILL)
        while _has_live_member(leader.pid) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert _group_states(leader.pid), "the dead leader must still be listed, or this proves nothing"
        assert _group_gone(leader.pid)
        with monkeypatch.context() as patched:
            patched.setattr(os, "killpg", linux_killpg)
            assert _group_gone(leader.pid)
    finally:
        with contextlib.suppress(OSError):
            os.killpg(leader.pid, signal.SIGKILL)
        leader.wait(timeout=30)


def test_crash_fails_promptly_with_restart_limit(tmp_path: Path) -> None:
    """With the gate's real flags a killed worker ends the run non-zero, nothing survives."""
    sys.path.insert(0, str(ROOT / "scripts"))
    import publish
    assert "--max-worker-restart=0" in publish._PYTEST_CMD
    code, pgid = _run_scenario(tmp_path, ["--max-worker-restart=0"], timeout=120)
    assert code not in (0, 3)
    assert _group_gone(pgid)


@pytest.mark.skipif(not hasattr(os, "killpg"), reason="needs POSIX process groups")
def test_hung_run_is_killed_as_a_group_on_timeout(tmp_path: Path) -> None:
    """Without the restart limit the run hangs; the timeout must kill every descendant."""
    code, pgid = _run_scenario(tmp_path, [], timeout=25)
    assert code == 3
    assert _group_gone(pgid)

_SIGNAL_DRIVER = """
import sys
sys.path.insert(0, {scripts!r})
import publish
from pathlib import Path
child = "import os, time; open(" + repr({pgid!r}) + ", 'w').write(str(os.getpid())); time.sleep(300)"
publish.run_pytest_in_own_session([sys.executable, "-c", child], Path({tmp!r}), 600)
"""


def _pgids_alive() -> set[int]:
    fd, snap_name = tempfile.mkstemp(prefix="ps-snapshot-", suffix=".txt")
    os.close(fd)
    snap = Path(snap_name)
    try:
        with snap.open("w") as f:
            subprocess.run([exe("ps"), "-eo", "pid,pgid"], stdout=f, check=True)
        rows = [ln.split() for ln in snap.read_text().splitlines()[1:]]
    finally:
        snap.unlink(missing_ok=True)
    return {int(r[1]) for r in rows}


@pytest.mark.skipif(not hasattr(os, "killpg"), reason="needs POSIX process groups")
@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGHUP])
def test_terminating_signal_reaps_the_helper_group(tmp_path: Path, sig: signal.Signals) -> None:
    """SIGTERM or SIGHUP to the publisher must not orphan the session-isolated pytest group."""
    pgid_file = tmp_path / "pgid"
    driver = textwrap.dedent(_SIGNAL_DRIVER).format(
        scripts=str(ROOT / "scripts"), pgid=str(pgid_file), tmp=str(tmp_path))
    p = subprocess.Popen([sys.executable, "-c", driver])
    try:
        deadline = time.monotonic() + 30
        # The child's open("w") creates the file before the write lands, so existence alone is
        # not readiness (seen as int("") under load in the 3.8.10 push gate).
        while not (pgid_file.exists() and pgid_file.read_text().strip()) and time.monotonic() < deadline:
            time.sleep(0.1)
        pgid = int(pgid_file.read_text().strip())
        p.send_signal(sig)
        p.wait(timeout=30)
        deadline = time.monotonic() + 30
        while pgid in _pgids_alive() and time.monotonic() < deadline:
            time.sleep(0.5)
        assert pgid not in _pgids_alive()
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
