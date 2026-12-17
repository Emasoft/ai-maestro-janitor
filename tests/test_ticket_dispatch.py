"""ticket-dispatch (TRDD-CGYMUKO6) — no reminder and no ticket output (TRDD-JM1U649N, TRDD-PMCQ2765).

Owner order 2026-12-17 (TRDD-PMCQ2765): the janitor daemon approves PROJECT proposals itself, so the detector
no longer reminds a human or a main agent to approve anything and prints nothing at all. The first test here
is that decision written down, so a reminder cannot come back: a PROJECT finding produces a PROPOSAL and no
ticket, and the heartbeat stays silent about it.

The detector is run as a SUBPROCESS on purpose: it resolves its state through `lru_cache`d paths, which are
process-global. Testing it in-process would test a carefully-mocked shape, not the thing that runs on the
heartbeat.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DETECTOR = ROOT / "scripts" / "detectors" / "ticket-dispatch.py"
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import state  # noqa: E402
import ticket_proposal  # noqa: E402
import tickets  # noqa: E402

NOW = 1_784_000_000


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """An isolated project + HOME + global-state dir, so no test touches the real queue or the real
    machine-wide flock."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(tmp_path / "gs"))
    for cached in (state.project_root, state.janitor_root, state.state_dir, state.log_dir):
        cached.cache_clear()
    yield tmp_path
    for cached in (state.project_root, state.janitor_root, state.state_dir, state.log_dir):
        cached.cache_clear()


def _run(project: Path) -> str:
    env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(project / "home"),
        "CLAUDE_PROJECT_DIR": str(project),
        "JANITOR_GLOBAL_STATE_DIR": str(project / "gs"),
    }
    proc = subprocess.run(
        [sys.executable, str(DETECTOR)], capture_output=True, text=True, env=env, cwd=project
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


def _propose(project: Path, title: str, *, severity: str = "high", key: str = "") -> str:
    out = ticket_proposal.propose(
        kind="security-workflow",
        title=title,
        detail="…",
        severity=severity,
        dedupe_key=key or title,
        origin="test",
        project_dir=str(project),
        now=NOW,
    )
    assert out is not None
    return out[0]


def test_a_PROJECT_proposal_prints_no_approval_reminder(project: Path) -> None:
    """Owner order 2026-12-17 (TRDD-PMCQ2765): nobody — human or main agent — is asked to approve a proposal.
    A PROJECT finding makes a proposal and no ticket, and the heartbeat says nothing about it: the janitor
    daemon approves it itself. The proposal stays on the board for the daemon to pick up."""
    uid = _propose(project, "attacker-controlled expression in a run: block")
    assert tickets.load_all() == [], "a PROJECT finding must NOT create a ticket"

    out = _run(project)

    assert out == ""
    (waiting,) = ticket_proposal.pending(str(project))
    assert uid in waiting.trdd, "the proposal must stay on the board for the daemon"


def test_a_standing_proposal_is_never_reminded(project: Path) -> None:
    """The old hourly "await YOUR approval" nag is gone: a standing proposal is silent on every fire, and the
    cooldown stamp the old reminder kept is dropped."""
    _propose(project, "a workflow is vulnerable")
    stamp = state.state_dir() / "ticket-remind-at.ts"
    stamp.parent.mkdir(parents=True, exist_ok=True)
    stamp.write_text(str(NOW), encoding="utf-8")

    assert _run(project) == ""
    assert _run(project) == ""
    assert not stamp.exists(), "the old reminder stamp must be deleted"


def test_many_proposals_print_nothing(project: Path) -> None:
    """A repo with 5 findings puts no line at all into the session context: there is no reminder to cap."""
    for i in range(5):
        _propose(project, f"finding number {i}", key=f"k{i}")

    assert _run(project) == ""



def test_an_old_needs_human_ticket_is_not_shown_to_the_main_agent(project: Path) -> None:
    """TRDD-JM1U649N: the daemon evaluates or parks it, so the heartbeat never names it."""
    t, _ = tickets.open_ticket(kind="index-corruption", title="a memgrep index fails validation", now=int(time.time()))
    assert t is not None
    t.status = tickets.NEEDS_HUMAN
    tickets.save(t)

    assert _run(project) == ""


def test_an_APPROVED_finding_stops_being_reminded(project: Path) -> None:
    """Approval moves a finding from the reminder channel into the queue, which the daemon works (TRDD-JM1U649N):
    the nag stops and no marker asks the main agent to spawn anything."""
    uid = _propose(project, "a workflow is vulnerable")
    ok, _ = ticket_proposal.approve(uid, project_dir=str(project), now=NOW)
    assert ok

    assert _run(project) == ""
    (t,) = tickets.load_all()
    assert t.status == tickets.OPEN


def test_a_HARNESS_finding_is_never_shown_to_the_main_agent(project: Path) -> None:
    """TRDD-JM1U649N: the daemon launches an agent for it, so the heartbeat prints nothing and leaves the ticket alone."""
    import issue_catalog

    r = issue_catalog.raise_issue("MEMGREP-001", where="local", scope="local", now=NOW)
    assert r.ticket_id and not r.trdd, "a harness incident needs no approving TRDD"
    assert r.line == ""

    assert _run(project) == ""
    t = tickets.load(r.ticket_id)
    assert t is not None and t.status == tickets.OPEN


def test_nothing_pending_nothing_printed(project: Path) -> None:
    """The zero-output contract: a quiet fire costs the reader nothing."""
    assert _run(project) == ""


@pytest.fixture
def hanging_git(project: Path) -> Path:
    """A git repo in `project` plus a fake `git` for the PATH. `rev-parse --is-inside-work-tree` answers at
    once; ONLY `worktree list` hangs (exec sleep, so no orphan holds a pipe); everything else is the real
    git. The real git is resolved BEFORE any PATH override. Returns the fake-bin dir."""
    real_git = shutil.which("git")
    assert real_git is not None, "git must be installed to run this test"
    init = subprocess.run([real_git, "init", "-q"], capture_output=True, text=True, cwd=project)
    assert init.returncode == 0, init.stderr
    fake_bin = project / "fakebin"
    fake_bin.mkdir()
    fake_git = fake_bin / "git"
    fake_git.write_text(
        "#!/bin/sh\n"
        "case \" $* \" in\n"
        "  *\" rev-parse --is-inside-work-tree \"*) echo true; exit 0;;\n"
        "  *\" worktree list \"*) exec sleep 30;;\n"
        "esac\n"
        f"exec \"{real_git}\" \"$@\"\n",
        encoding="utf-8",
    )
    fake_git.chmod(0o755)
    return fake_bin


def _path_with_fake_git(fake_bin: Path) -> str:
    """Fake git first, then the real git's dir and the system dirs `sleep`/`sh` live in."""
    real_git = shutil.which("git")
    assert real_git is not None
    return f"{fake_bin}:{Path(real_git).parent}:/usr/bin:/bin"


def test_a_hung_git_is_one_stderr_line_and_exit_1_not_a_traceback(project: Path, hanging_git: Path) -> None:
    """janitor#342 item 2: `git worktree list` hanging past its 5 s timeout used to escape
    `_main_checkout_root` as a TimeoutExpired traceback on the agent-visible stderr. The detector must
    say ONE line on stderr and exit 1 so the dispatcher records error:rc=1 and its 3-strike streak counts
    (a quiet exit 0 would hide the failure). Slow (~5 s: the real timeout)."""
    env = {
        "PATH": _path_with_fake_git(hanging_git),
        "HOME": str(project / "home"),
        "CLAUDE_PROJECT_DIR": str(project),
        "JANITOR_GLOBAL_STATE_DIR": str(project / "gs"),
    }

    proc = subprocess.run([sys.executable, str(DETECTOR)], capture_output=True, text=True, env=env, cwd=project)

    assert proc.returncode == 1, proc.stderr
    assert "Traceback" not in proc.stderr
    detector_lines = [ln for ln in proc.stderr.splitlines() if ln.startswith("ticket-dispatch:")]
    assert len(detector_lines) == 1, proc.stderr
    assert "git failed resolving the design root" in detector_lines[0]
    assert proc.stdout == ""


def test_a_failed_git_worktree_list_is_one_scrubbed_stderr_line_with_no_machine_path(project: Path) -> None:
    """A `git worktree list` that exits non-zero inside a known repo raises GitRootError in the detector
    process. Its one stderr line must carry the scrubbed `<path>` marker and never the raw machine path:
    the reason comes from the one shared scrubber, trdd_common.git_root_error_reason (TRDD-A8I95PPV).
    Exit 1, no traceback."""
    real_git = shutil.which("git")
    assert real_git is not None, "git must be installed to run this test"
    init = subprocess.run([real_git, "init", "-q"], capture_output=True, text=True, cwd=project)
    assert init.returncode == 0, init.stderr
    fake_bin = project / "fakebin"
    fake_bin.mkdir()
    fake_git = fake_bin / "git"
    fake_git.write_text(
        "#!/bin/sh\n"
        "case \" $* \" in\n"
        "  *\" rev-parse --is-inside-work-tree \"*) echo true; exit 0;;\n"
        "  *\" worktree list \"*) echo \"fatal: /fake/fake-repo-x/sub: broken\" >&2; exit 128;;\n"
        "esac\n"
        f"exec \"{real_git}\" \"$@\"\n",
        encoding="utf-8",
    )
    fake_git.chmod(0o755)
    env = {
        "PATH": _path_with_fake_git(fake_bin),
        "HOME": str(project / "home"),
        "CLAUDE_PROJECT_DIR": str(project),
        "JANITOR_GLOBAL_STATE_DIR": str(project / "gs"),
    }

    proc = subprocess.run([sys.executable, str(DETECTOR)], capture_output=True, text=True, env=env, cwd=project)

    assert proc.returncode == 1, proc.stderr
    assert "Traceback" not in proc.stderr
    detector_lines = [ln for ln in proc.stderr.splitlines() if ln.startswith("ticket-dispatch: git failed resolving the design root (")]
    assert len(detector_lines) == 1, proc.stderr
    assert "<path>" in detector_lines[0], detector_lines[0]
    assert "/fake/fake-repo-x" not in detector_lines[0], detector_lines[0]


@pytest.mark.no_timeout_scale  # the 5 s timeout IS the subject; the suite otherwise scales it away
def test_main_checkout_root_raises_gitrooterror_when_worktree_list_hangs(
    project: Path, hanging_git: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The timeout surfaces as GitRootError (same type as the non-zero-exit branch), never as a bare
    TimeoutExpired and never as a returned fallback path (lru_cache would memoise a returned path).
    Slow (~5 s: the real timeout)."""
    import trdd_common

    monkeypatch.setenv("PATH", _path_with_fake_git(hanging_git))
    trdd_common._main_checkout_root.cache_clear()
    try:
        with pytest.raises(trdd_common.GitRootError, match="timed out after 5s"):
            trdd_common._main_checkout_root(str(project))
    finally:
        trdd_common._main_checkout_root.cache_clear()

