"""Runs the bun tests of scripts/shield_scan (janitor#454).

WHY a pytest file: nothing in the release gate or in CI started `bun test` on that folder, so its tests
could fail for weeks without anyone seeing it. One of them was red the first time it ran.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "lib"))

from exe_path import exe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "scripts" / "shield_scan" / "tests"


@pytest.mark.real_subprocess("bun")
@pytest.mark.skipif(shutil.which("bun") is None, reason="needs bun")
def test_every_bun_test_of_shield_scan_passes() -> None:
    files = sorted(p.name for p in SUITE.glob("*.test.ts"))
    assert files, "the folder of the bun tests moved"
    done = subprocess.run([exe("bun"), "test", str(SUITE)], cwd=ROOT, capture_output=True, text=True, timeout=300, check=False)
    output = done.stdout + done.stderr
    assert done.returncode == 0, output[-4000:]
    ran = re.search(r"Ran (\d+) tests? across (\d+) files?", output)
    assert ran is not None and int(ran[2]) == len(files), output[-2000:]
