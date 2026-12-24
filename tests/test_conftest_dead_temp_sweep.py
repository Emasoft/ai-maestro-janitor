"""janitor#420: a killed test run leaves its `janitor-*` temp folders; the next session removes the dead ones."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from conftest import _sweep_dead_temp_folders


def _folder(root: Path, name: str, age_s: int) -> Path:
    folder = root / name
    folder.mkdir()
    (folder / "made-up.txt").write_text("x")
    then = time.time() - age_s
    os.utime(folder, (then, then))
    return folder


def test_only_old_folders_of_dead_processes_are_removed(tmp_path: Path) -> None:
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    done.wait()
    two_days = 2 * 86400
    dead_session = _folder(tmp_path, f"janitor-test-session-{done.pid}-abc_1234", two_days)
    dead_probe = _folder(tmp_path, f"janitor-probe-kc-{done.pid}-abc_1234", two_days)
    live = _folder(tmp_path, f"janitor-test-session-{os.getpid()}-abc_1234", two_days)
    recent = _folder(tmp_path, f"janitor-test-session-{done.pid}-new_5678", 3600)
    unowned = _folder(tmp_path, "janitor-test-session-abc_1234", two_days)
    outside = _folder(tmp_path, "keep-me", two_days)
    (tmp_path / f"janitor-test-session-{done.pid}-link_000").symlink_to(outside)
    _sweep_dead_temp_folders(tmp_path)
    assert not dead_session.exists() and not dead_probe.exists()
    assert live.exists() and recent.exists() and unowned.exists() and (outside / "made-up.txt").exists()
