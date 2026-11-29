"""gitignore_guard.py ensure: the janitor fixes a missing credential ignore rule itself (TRDD-V4DQJ1NV).

Real git repositories in tmp_path and the real script run as a subprocess; no mocks. Every git call and
subprocess gets HOME and XDG_CONFIG_HOME inside tmp_path, GIT_CONFIG_GLOBAL set to an empty file there and
GIT_CONFIG_NOSYSTEM=1: the machine's global git config points hooks and excludes elsewhere, and git's
default excludes file ($XDG_CONFIG_HOME/git/ignore) would otherwise decide what counts as "uncovered".
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.real_subprocess("git", "python3")

_ROOT = Path(__file__).resolve().parents[1]
_GUARD = _ROOT / "scripts" / "gitignore_guard.py"
sys.path.insert(0, str(_ROOT / "scripts" / "lib"))

import gitignore_coverage as gc  # noqa: E402
from exe_path import exe  # noqa: E402

_ALL_PATTERNS = [".env", ".env.*", "id_rsa*", "*.pem", "*.key"]


class Sandbox:
    """One repo in tmp_path with a hermetic git environment."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.repo = tmp / "repo"
        self.repo.mkdir()
        (tmp / "gitconfig").write_text("")
        (tmp / "home").mkdir()
        (tmp / "xdg").mkdir()
        self.env = {
            **os.environ,
            "HOME": str(tmp / "home"),
            "XDG_CONFIG_HOME": str(tmp / "xdg"),
            "GIT_CONFIG_GLOBAL": str(tmp / "gitconfig"),
            "GIT_CONFIG_NOSYSTEM": "1",
            "JANITOR_DATA_DIR": str(tmp / "data"),
            "JANITOR_GLOBAL_STATE_DIR": str(tmp / "global-state"),
            "CLAUDE_PLUGIN_DATA": str(tmp / "data"),
        }
        self.git("init", "-q")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        hooks = Path(self.git("rev-parse", "--path-format=absolute", "--git-path", "hooks").strip())
        assert hooks.resolve().is_relative_to(tmp.resolve()), f"hooks folder {hooks} is outside {tmp}"

    def git(self, *args: str) -> str:
        done = subprocess.run([exe("git"), "-C", str(self.repo), *args], capture_output=True, text=True,
                              timeout=60, check=True, env=self.env)
        return done.stdout

    def guard(self, repo: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(_GUARD), "ensure", "--repo", str(repo or self.repo)],
                              capture_output=True, text=True, timeout=60, check=False, env=self.env)

    @property
    def ignore(self) -> Path:
        return self.repo / ".gitignore"

    def ignored(self, path: str) -> bool:
        done = subprocess.run([exe("git"), "-C", str(self.repo), "check-ignore", "-q", "--no-index", path],
                              capture_output=True, text=True, timeout=60, check=False, env=self.env)
        return done.returncode == 0


@pytest.fixture
def box(tmp_path: Path) -> Sandbox:
    return Sandbox(tmp_path)


def test_the_credential_flag_marks_exactly_the_credential_rows_of_the_one_table() -> None:
    """One source: the guard patterns come from PRIVATE_CLASSES, and only the credential rows carry the flag."""
    assert [c.pattern for c in gc.CREDENTIAL_CLASSES] == _ALL_PATTERNS
    assert {c.name for c in gc.PRIVATE_CLASSES if not c.credential} >= {"local-settings", "dev-dirs", "logs"}


def test_an_absent_gitignore_is_created_with_one_marked_block(box: Sandbox) -> None:
    """No .gitignore: it is created holding one begin/end block with every credential pattern, and git agrees."""
    done = box.guard()
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.splitlines() == ["added: " + ", ".join(_ALL_PATTERNS)]
    lines = box.ignore.read_text().splitlines()
    assert lines[0].startswith("# >>> ai-maestro-janitor") and "TRDD-V4DQJ1NV" in lines[0]
    assert lines[-1].startswith("# <<< ai-maestro-janitor") and "TRDD-V4DQJ1NV" in lines[-1]
    assert lines[1:-1] == _ALL_PATTERNS
    for probe in (".env", ".env.local", "id_rsa", "server.pem", "signing.key"):
        assert box.ignored(probe), probe


def test_a_second_run_changes_nothing(box: Sandbox) -> None:
    """Idempotent: the second run reports ok and leaves the bytes identical."""
    assert box.guard().returncode == 0
    first = box.ignore.read_bytes()
    done = box.guard()
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout.startswith("ok: ")
    assert box.ignore.read_bytes() == first


def test_existing_lines_are_kept_byte_for_byte_and_in_order(box: Sandbox) -> None:
    """Never removes or reorders: the old bytes stay the exact prefix, odd lines and a negation included."""
    old = b"# mine\n\n  node_modules/  \n!keep.log\n*.log\n\n\n"
    box.ignore.write_bytes(old)
    assert box.guard().returncode == 0
    new = box.ignore.read_bytes()
    assert new.startswith(old) and len(new) > len(old)


def test_a_missing_final_newline_is_completed_not_glued(box: Sandbox) -> None:
    """A last line with no newline gets one before the block; the block does not join onto it."""
    box.ignore.write_bytes(b"build/")
    assert box.guard().returncode == 0
    text = box.ignore.read_text()
    assert text.startswith("build/\n# >>> ai-maestro-janitor")


def test_a_crlf_file_stays_crlf_and_gets_a_crlf_block(box: Sandbox) -> None:
    """The existing CRLF bytes are untouched and the appended block uses the file's own line ending."""
    old = b"build/\r\ndist/\r\n"
    box.ignore.write_bytes(old)
    assert box.guard().returncode == 0
    new = box.ignore.read_bytes()
    assert new.startswith(old)
    assert new[len(old):].count(b"\n") == new[len(old):].count(b"\r\n") > 0
    assert box.ignored(".env")


def test_only_the_missing_patterns_are_added(box: Sandbox) -> None:
    """Rules the owner already has are not repeated: `.env` and `*.pem` exist, the other three are added."""
    box.ignore.write_text(".env\n*.pem\n")
    done = box.guard()
    assert done.stdout.splitlines()[0] == "added: .env.*, id_rsa*, *.key"
    assert box.ignore.read_text().count(".env\n") == 1


def test_a_fully_covered_repo_is_left_alone(box: Sandbox) -> None:
    """Owner rules that already cover every class: ok, and the file is not touched."""
    box.ignore.write_text(".env*\nid_rsa*\n*.pem\n*.key\n")
    before = box.ignore.read_bytes()
    done = box.guard()
    assert (done.returncode, done.stdout.startswith("ok: ")) == (0, True)
    assert box.ignore.read_bytes() == before


def test_a_tracked_credential_file_is_named_and_never_untracked_or_deleted(box: Sandbox) -> None:
    """The rule does not untrack: a tracked .env stays in the index and on disk, and is reported for a human."""
    (box.repo / ".env").write_text("A=1\n")
    box.git("add", ".env")
    box.git("commit", "-qm", "seed")
    done = box.guard()
    assert done.returncode == 0
    assert "tracked-credential-file: .env" in done.stdout.splitlines()
    assert box.git("ls-files").split() == [".env"]
    assert (box.repo / ".env").read_text() == "A=1\n"
    assert box.guard().stdout.splitlines()[1:] == ["tracked-credential-file: .env"]  # still reported on the next run


def test_a_tracked_template_and_a_re_included_fixture_are_not_reported(box: Sandbox) -> None:
    """`.env.example` is a template, and a path the owner re-includes with a `!` line is deliberate."""
    (box.repo / "tests").mkdir()
    (box.repo / ".env.example").write_text("A=\n")
    (box.repo / "tests" / "fixture.pem").write_text("public test certificate\n")
    box.ignore.write_text("*.pem\n!tests/fixture.pem\n")
    box.git("add", ".gitignore", ".env.example", "tests/fixture.pem")
    box.git("commit", "-qm", "seed")
    done = box.guard()
    assert done.returncode == 0
    assert not [ln for ln in done.stdout.splitlines() if ln.startswith("tracked-credential-file")]


def test_a_block_that_does_not_take_effect_fails_and_never_grows_the_file(box: Sandbox) -> None:
    """A later `!.env` defeats the block: exit 1 with the reason, nothing appended, however often it runs."""
    assert box.guard().returncode == 0
    with box.ignore.open("a", newline="") as fh:
        fh.write("!.env\n")
    before = box.ignore.read_bytes()
    for _ in range(2):
        done = box.guard()
        assert done.returncode == 1
        assert "not effective" in done.stderr and ".env" in done.stderr
        assert box.ignore.read_bytes() == before


def test_a_folder_that_is_not_a_repo_fails_and_writes_nothing(tmp_path: Path, box: Sandbox) -> None:
    """Not inside a git work tree: exit 1 with a reason, and no .gitignore appears."""
    plain = tmp_path / "plain"
    plain.mkdir()
    done = box.guard(plain)
    assert done.returncode == 1 and done.stderr.startswith("error: ")
    assert not (plain / ".gitignore").exists()


def test_a_subfolder_resolves_to_the_repo_top(box: Sandbox) -> None:
    """--repo inside a subfolder: the block goes into the TOP .gitignore, not into the subfolder."""
    sub = box.repo / "pkg"
    sub.mkdir()
    assert box.guard(sub).returncode == 0
    assert box.ignore.is_file() and not (sub / ".gitignore").exists()


def test_the_script_never_runs_a_git_write_command(box: Sandbox) -> None:
    """It only writes .gitignore: the index and the commit history are as they were."""
    (box.repo / "a.txt").write_text("x\n")
    box.git("add", "a.txt")
    box.git("commit", "-qm", "seed")
    head = box.git("rev-parse", "HEAD")
    status_before = box.git("status", "--porcelain")
    assert box.guard().returncode == 0
    assert box.git("rev-parse", "HEAD") == head
    assert box.git("status", "--porcelain").splitlines() == [*status_before.splitlines(), "?? .gitignore"]
