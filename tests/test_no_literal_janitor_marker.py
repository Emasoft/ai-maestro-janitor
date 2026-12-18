"""No tracked file may hold a full literal secret-shield marker (TRDD-0Y3UW1NF).

The write-back guard in hooks/secret-shield/register.ts denies every Edit, Write, NotebookEdit or Bash
call whose payload holds a full marker, with no counting and no allowlist. That flat rule blocks no
legitimate edit only while no tracked file holds a literal marker: tests build theirs with mark(kind)
or concatenation, and docs and cards write the placeholder with <kind> in angle brackets, which the
marker grammar (MARK_BODY in hooks/secret-shield/patterns.ts) does not match. This tripwire fails on
the first tracked file that gains one, and names every file:line. No allowlist, by design.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent

# The marker grammar of MARK_BODY as a POSIX ERE, split so this file holds no full marker itself.
_PATTERN = r"\[" + "JANITOR" + r"-REDACTED:[A-Za-z0-9_-]+\]"


def _git_grep(cwd: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    git = shutil.which("git")
    assert git is not None, "git is needed to list tracked files"
    return subprocess.run(
        [git, "-C", str(cwd), "grep", "-n", "-I", "-E", "-e", _PATTERN, *extra],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )


def test_the_pattern_finds_a_full_marker_and_not_the_placeholder(tmp_path: Path) -> None:
    # WHY: a broken pattern would make the tripwire below pass on everything.
    marker = "[" + "JANITOR-REDACTED:" + "github-token]"
    placeholder = "[" + "JANITOR-REDACTED:" + "<kind>]"
    (tmp_path / "hit.txt").write_text(f"token={marker}\n", encoding="utf-8")
    (tmp_path / "miss.txt").write_text(f"shown as {placeholder}, or JANITOR-REDACTED bare\n", encoding="utf-8")
    hit = _git_grep(tmp_path, "--no-index", "--", "hit.txt")
    miss = _git_grep(tmp_path, "--no-index", "--", "miss.txt")
    assert hit.returncode == 0, hit.stderr
    assert miss.returncode == 1, miss.stdout + miss.stderr


def test_no_tracked_file_holds_a_literal_marker() -> None:
    if not (_REPO / ".git").exists():
        pytest.skip("not a git checkout: there are no tracked files to check")
    # Archived cards are immutable (ruling on TRDD-0Y3UW1NF), so design/archived is not checked.
    found = _git_grep(_REPO, "--", ":(exclude)design/archived")
    # git grep exits 1 when nothing matched, 0 on a match, and above 1 on an error.
    assert found.returncode in (0, 1), found.stderr
    assert found.returncode == 1, (
        "tracked files hold a literal secret-shield marker; build it with mark(kind) or concatenation, "
        "or write the <kind> placeholder in docs:\n" + found.stdout
    )
