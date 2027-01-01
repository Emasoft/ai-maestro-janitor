"""TRDD-7KPG2PCO: the three operator CLIs print one stderr line, not a traceback, when git fails resolving the design root."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

import pytest
from exe_path import exe

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
FINDINGS_CLI = SCRIPTS / "findings_cli.py"
TICKET_CLI = SCRIPTS / "ticket_cli.py"
FLEET_STATUS = SCRIPTS / "fleet_status.py"


def _project(tmp_path: Path) -> Path:
    """A temp git repo with a `.janitor` dir (so the fleet scan treats it as a janitor project)."""
    project = tmp_path / "proj"
    (project / "design" / "tasks").mkdir(parents=True)
    (project / ".janitor").mkdir()
    subprocess.run([exe("git"), "init", "-q"], cwd=project, check=True, capture_output=True)
    return project


def _env(project: Path, failing_path: str) -> dict[str, str]:
    """Environment whose `git` fails `worktree list`; /usr/sbin is appended so `lsof` still resolves."""
    env = dict(os.environ)
    env["CLAUDE_PROJECT_DIR"] = str(project)
    env["CLAUDE_SESSION_ID"] = "abcdefab-cdef-4abc-8def-abcdefabcdef"
    env["PATH"] = f"{failing_path}:/usr/sbin:/sbin"
    env.pop("CLAUDE_PLUGIN_OPTION_TRDD_PATH", None)
    return env


def _assert_one_line(proc: subprocess.CompletedProcess[str], name: str, tmp_path: Path) -> None:
    """Exit 1, exactly one stderr line naming the CLI and the git failure, no traceback, no temp path."""
    assert proc.returncode == 1, proc.stderr
    assert "Traceback" not in proc.stderr, proc.stderr
    lines = [ln for ln in proc.stderr.splitlines() if ln.strip()]
    assert len(lines) == 1, proc.stderr
    assert lines[0].startswith(f"{name}:"), proc.stderr
    assert "git failed resolving the design root" in lines[0], proc.stderr
    assert str(tmp_path) not in proc.stderr, proc.stderr


def _slow_probe(pid: int) -> str:
    """Name the fleet-scan probe that now takes half of its own limit or more (fleet_scan.py: ps 10 s, lsof 8 s), or ""."""
    for limit, cmd in ((10, ["ps", "-eo", "pid=,tty=,command="]), (8, ["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"])):
        start = time.monotonic()
        try:
            subprocess.run(cmd, capture_output=True, check=False, timeout=limit)
        except subprocess.TimeoutExpired:
            return f"{cmd[0]} gave no answer within its {limit} s limit"
        took = time.monotonic() - start
        if took >= limit / 2:
            return f"{cmd[0]} took {took:.1f} s of its {limit} s limit"
    return ""


@contextmanager
def _fake_claude_session(tmp_path: Path, project: Path) -> Iterator[subprocess.Popen[bytes]]:
    """A live process the fleet scan reads as a claude session (a `/share/claude/versions/` launcher path) with cwd `project`.

    Not named `claude`: the suite sandbox denies that binary name by default."""
    link_dir = tmp_path / "share" / "claude" / "versions"
    link_dir.mkdir(parents=True)
    link = link_dir / "2.0.0"
    shutil.copy("/bin/sleep", link)  # a tmp-resolved binary: the suite sandbox auto-allows it, a symlink to /bin/sleep it denies
    if sys.platform == "darwin":
        # janitor#466: macOS 27 kills a copied system program at launch (launch constraint); an ad hoc signature of its own lifts that.
        signed = subprocess.run(["/usr/bin/codesign", "-f", "-s", "-", str(link)], check=False, capture_output=True, text=True, timeout=60)
        assert signed.returncode == 0, f"codesign could not sign the fake claude session: {signed.stderr}"
    proc = subprocess.Popen([str(link), "900"], cwd=project)  # longer than all the scans: at 300 s it could end before the last one
    try:
        # A fake session that died at launch must not be read as a busy host by the scans that then miss it.
        with suppress(subprocess.TimeoutExpired):
            pytest.fail(f"the fake claude session ended at launch with status {proc.wait(timeout=2)}")
        yield proc
    finally:
        proc.kill()
        proc.wait()


def test_findings_cli_show_reports_git_failure_in_one_line(tmp_path: Path, failing_worktree_list_git_path: str) -> None:
    """findings_cli `show TRDD-<id>` exits 1 with one stderr line when `git worktree list` fails."""
    project = _project(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(FINDINGS_CLI), "show", "TRDD-ABCDEFGH"],
        cwd=project, capture_output=True, text=True, env=_env(project, failing_worktree_list_git_path), timeout=60,
    )
    _assert_one_line(proc, "findings_cli", tmp_path)


def test_ticket_cli_proposals_reports_git_failure_in_one_line(tmp_path: Path, failing_worktree_list_git_path: str) -> None:
    """ticket_cli `proposals` exits 1 with one stderr line when `git worktree list` fails."""
    project = _project(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(TICKET_CLI), "proposals"],
        cwd=project, capture_output=True, text=True, env=_env(project, failing_worktree_list_git_path), timeout=60,
    )
    _assert_one_line(proc, "ticket_cli", tmp_path)


# Why timeout(450): the last fleet_status run starts within 300 s and may take 90 s, plus fixture and process
# setup; the old 3 x 120 s loop bound would exceed the suite-wide --timeout=300 (ci.yml and
# scripts/publish.py _PYTEST_CMD, thread method), which kills the whole xdist worker ("node
# down"). 450 s covers 300 s + 90 s with headroom; the kill is inferred, not observed.
@pytest.mark.timeout(450)
@pytest.mark.real_subprocess("codesign")  # signs one throwaway file in tmp_path, see _fake_claude_session
@pytest.mark.skipif(
    sys.platform != "darwin" or shutil.which("lsof", path="/usr/bin:/bin:/usr/sbin:/sbin") is None,
    reason="fleet_status end to end is checked on macOS only: its fleet probes (ps, lsof, osascript, tmux) were never run on Linux and the test asserts exactly one stderr line",
)
def test_fleet_status_reports_git_failure_in_one_line(tmp_path: Path, failing_worktree_list_git_path: str) -> None:
    """fleet_status exits 1 with one stderr line when `git worktree list` fails while gathering the kanban."""
    project = _project(tmp_path)
    # Why the precondition check: fleet_status only reaches the kanban git call for a session
    # the fleet scan SAW. The scan probes with `ps` (timeout 10 s, fleet_scan.py `_run`) and
    # `lsof` (timeout 8 s, `_cwd_of`); both swallow a timeout into "" (fail-open), so under
    # heavy suite load the fake session is silently missed, the git call never happens and
    # fleet_status exits 0 with an "empty fleet" headline. That is a missed precondition,
    # not the git behaviour under test. When the session was seen, the headline printed by
    # scripts/fleet_status.py:742 reads "<n> running claude instance(s)"; retry a missed
    # scan once, and if it stays missed fail naming the precondition instead of a misleading
    # "exit 0 != 1" on the git assertion. The fake session is created ONCE, outside the
    # loop: `_fake_claude_session` mkdirs without exist_ok, so re-entering it would raise.
    scan_missed = True
    proc: subprocess.CompletedProcess[str] | None = None
    with _fake_claude_session(tmp_path, project) as fake:
        # Up to 6 scans, none started after 300 s: on 2026-12-22 a host at 100% CPU missed both of the 2 allowed before and blocked
        # a release. A missed scan only means the check could not start; the check itself is unchanged and runs once.
        give_up = time.monotonic() + 300
        slow_probe = ""
        for _attempt in range(6):
            if _attempt > 0 and time.monotonic() > give_up:
                break
            proc = subprocess.run(
                [sys.executable, str(FLEET_STATUS), "--text", "--no-open"],
                cwd=project, capture_output=True, text=True, env=_env(project, failing_worktree_list_git_path), timeout=90,
            )
            scan_missed = proc.returncode == 0 and "running claude instance(s)" not in proc.stdout
            if not scan_missed:
                break
            assert fake.poll() is None, f"the fake claude session died with status {fake.returncode}, so no scan can see it"
            slow_probe = _slow_probe(fake.pid)  # the last reading decides: one slow moment must not excuse a broken scan
    assert proc is not None
    if scan_missed and slow_probe:
        # Every scan missed and the probe it depends on is measurably too slow here: the check cannot start on this host now.
        # A scan that misses with fast probes still fails below, so a broken scan is never skipped.
        pytest.skip(f"the host is too busy for the fleet scan: {slow_probe}")
    assert not scan_missed, (
        "precondition failed: the fleet scan never saw the fake claude session "
        f"(ps/lsof probe timed out or was denied), so no git call was made. stdout: {proc.stdout!r}"
    )
    _assert_one_line(proc, "fleet_status", tmp_path)
