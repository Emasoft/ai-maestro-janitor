"""Real-git, real-bun tests of the chained secret-shield pre-commit hook (TRDD-NYKNE7MY).

No mock unless a test says so: a test builds a git repo in tmp_path, runs scripts/shield_hook.py as a child process, and commits with
real git, so the installed hook, the DATA-dir stub and the real scanner (scripts/shield_scan/scan.ts under bun) all run.
The DATA dir, HOME and the global git config are the test own, so nothing is installed into the real repo or the real
DATA dir. Every fake credential is generated at call time (tests/_fake_secrets.py), never written as a literal.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import importlib.util
import json
import os
import pwd
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
import transcript_redact as tr
from _fake_secrets import secret
from exe_path import exe

# The suite denies every real binary by default (tests/sandbox_guard.py); these tests run the REAL git and bun.
# ubs runs inside the hook and itself spawns rg and ast-grep (measured with JANITOR_TEST_SANDBOX_DENYLOG: denied, ubs then exits 2), so those are opted in here.
pytestmark = [
    pytest.mark.real_subprocess("bun", "git", "ubs", "rg", "ast-grep"),
    pytest.mark.skipif(shutil.which("bun", path=os.pathsep.join(["/opt/homebrew/bin", "/usr/local/bin", os.path.expanduser("~/.bun/bin"), os.environ.get("PATH", "")])) is None, reason="bun is not installed (brew install oven-sh/bun/bun): the shield scanner cannot run"),
]
_UBS = shutil.which("ubs", path=os.pathsep.join(["/opt/homebrew/bin", "/usr/local/bin", os.path.expanduser("~/.local/bin"), os.environ.get("PATH", "")]))
# A skip, not a mock: the UBS step runs the real ubs, and a CI runner without it cannot exercise that step.
needs_ubs = pytest.mark.skipif(_UBS is None, reason="ubs is not installed (brew install dicklesworthstone/tap/ubs): the UBS step cannot run")

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
HOOK_SCRIPT = PLUGIN_ROOT / "scripts" / "shield_hook.py"
TIMEOUT_S = 240.0
TOKEN = secret("gh" + "p_", "shield-hook", 36)
AT = chr(64)
REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)  # the account home from the passwd entry: conftest points $HOME at a sandbox, which holds no ubs cache
NO_PATH_PREFIX = "JANITOR_SHIELD_PATH_PREFIX"  # shield_hook.py: replaces the default PATH prefix list; empty = none


class Box:
    """One test folders (repo, DATA dir, home, global git config) and the commands that run in them."""

    def __init__(self, base: Path) -> None:
        self.base = base.resolve()
        self.repo = self.base / "repo"
        self.home_dir = self.base / "home"
        self.home_dir.mkdir()
        # WHY these links: ubs keeps its module cache and the tools it installs under HOME, and with the box own empty HOME it would
        # download them all (measured: 2m47s on first use). The links point at the real caches, which the hook run by a committer uses anyway.
        for rel in (".local/share/ubs", ".local/share/uv", ".cache/ubs", ".cache/uv"):
            real = REAL_HOME / rel
            if real.is_dir():
                (self.home_dir / rel).parent.mkdir(parents=True, exist_ok=True)
                (self.home_dir / rel).symlink_to(real)
        # The DATA dir is where dispatcher-stub.py looks for the anchor (HOME is the box own), so both stubs and the anchor agree.
        self.data = self.home_dir / ".claude" / "plugins" / "data" / "ai-maestro-janitor-ai-maestro-plugins"
        self.gitconfig = self.base / "gitconfig"
        self.gitconfig.write_text(f"[user]\n\tname = hook test\n\temail = hook{AT}example.test\n", encoding="utf-8")
        self.bun_dir = str(Path(tr.resolve_bun()).parent)
        self.extra_env: dict[str, str] = {}  # per-test additions to every child environment

    def env(self, path: str | None = None) -> dict[str, str]:
        """The child environment: no GIT_* from the host, the box own HOME and global config, bun on PATH unless path is given."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update({"HOME": str(self.home_dir), "GIT_CONFIG_GLOBAL": str(self.gitconfig), "GIT_CONFIG_NOSYSTEM": "1"})
        env["PATH"] = path if path is not None else self.bun_dir + os.pathsep + env.get("PATH", "")
        env.update(self.extra_env)
        return env

    def git(self, cwd: Path, *args: str, check: bool = True, path: str | None = None) -> subprocess.CompletedProcess[str]:
        """Run git -C cwd; a failure raises unless check is False."""
        return subprocess.run([exe("git"), "-C", str(cwd), *args], check=check, capture_output=True, text=True, timeout=TIMEOUT_S, env=self.env(path))

    def init(self, commit: bool = True) -> Path:
        """Make the repo, with one committed file unless commit is False (a repo with no HEAD)."""
        self.repo.mkdir()
        self.git(self.repo, "init", "-q")
        # WHY this assertion in every test (init is the first call of each): the developer global git config sets core.hooksPath to the real shared
        # hooks folder; a repo that resolved its hooks there would have ensure/install write into the hooks of every repo on the machine.
        # GIT_CONFIG_GLOBAL is the box own file (no hooksPath), and the hooks folder must lie inside the box.
        assert self.hooks_dir().is_relative_to(self.base), f"hooks folder {self.hooks_dir()} is outside {self.base}"
        assert self.data.is_relative_to(self.base)
        if commit:
            (self.repo / "base.txt").write_text("base\n", encoding="utf-8")
            self.git(self.repo, "add", "base.txt")
            self.git(self.repo, "commit", "-q", "-m", "base")
        return self.repo

    def hook(self, command: str, cwd: Path | None = None, *extra: str, pin: bool = True) -> subprocess.CompletedProcess[str]:
        """Run shield_hook.py <command> with the box DATA dir; install pins the real plugin folder unless pin is False (then the stub verifies the box cache)."""
        args = [sys.executable, str(HOOK_SCRIPT), command, "--repo", str(cwd or self.repo), "--data-dir", str(self.data)]
        if command in ("install", "ensure") and pin:
            args += ["--plugin-root", str(PLUGIN_ROOT)]
        return subprocess.run([*args, *extra], capture_output=True, text=True, timeout=TIMEOUT_S, env=self.env(), check=False)

    def commit(self, message: str = "c", cwd: Path | None = None, path: str | None = None) -> subprocess.CompletedProcess[str]:
        """git commit; the hook runs inside it."""
        return self.git(cwd or self.repo, "commit", "-q", "-m", message, check=False, path=path)

    def commits(self, cwd: Path | None = None) -> int:
        """The number of commits reachable from HEAD."""
        return int(self.git(cwd or self.repo, "rev-list", "--count", "HEAD").stdout.strip())

    def hooks_dir(self) -> Path:
        """The effective hooks folder of the repo."""
        return Path(self.git(self.repo, "rev-parse", "--path-format=absolute", "--git-path", "hooks").stdout.strip())


@pytest.fixture
def box(tmp_path: Path) -> Box:
    """A fresh Box in tmp_path."""
    return Box(tmp_path)


def _out(done: subprocess.CompletedProcess[str]) -> str:
    """Everything the hook printed: git runs a hook with its stdout sent to stderr, but a direct run keeps them apart."""
    return done.stdout + done.stderr


def _stage(box: Box, name: str, text: str, cwd: Path | None = None) -> None:
    """Write a file and stage it."""
    where = cwd or box.repo
    (where / name).write_text(text, encoding="utf-8")
    box.git(where, "add", name)


def test_install_without_existing_hook(box: Box) -> None:
    """With no pre-commit, install writes an executable marked hook, copies the stub to the DATA dir, and chains nothing."""
    box.init()
    done = box.hook("install")
    assert done.returncode == 0, done.stderr
    hook = box.hooks_dir() / "pre-commit"
    assert hook.is_file() and os.access(hook, os.X_OK)
    assert "janitor-shield-hook" in hook.read_text(encoding="utf-8")
    assert (box.data / "shield-hook-stub.py").is_file()
    assert not (box.hooks_dir() / "pre-commit.pre-janitor").exists()
    status = box.hook("status").stdout
    assert "installed=yes" in status and "chained=no" in status and "stub=yes" in status


def test_existing_ubs_style_hook_is_kept_and_runs_first(box: Box) -> None:
    """An existing pre-commit is renamed byte for byte, still runs on every commit, and its failing exit code blocks the commit."""
    box.init()
    log = box.base / "ubs.log"
    original = f"#!/bin/sh\n# ubs-style gate\necho ran >> {log}\nexit 0\n"
    old = box.hooks_dir() / "pre-commit"
    old.write_text(original, encoding="utf-8")
    old.chmod(0o755)
    assert box.hook("install").returncode == 0
    chained = box.hooks_dir() / "pre-commit.pre-janitor"
    assert chained.read_text(encoding="utf-8") == original
    _stage(box, "a.txt", "plain text\n")
    assert box.commit().returncode == 0
    assert log.read_text(encoding="utf-8") == "ran\n"
    chained.write_text("#!/bin/sh\necho ubs-says-no >&2\nexit 7\n", encoding="utf-8")
    _stage(box, "b.txt", "more text\n")
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0 and "ubs-says-no" in blocked.stderr
    assert box.commits() == before


def test_tracked_hooks_dir_is_refused_and_no_line_is_printed(box: Box) -> None:
    """A core.hooksPath folder that git tracks is not written: install exits 1 with manual-review guidance and NO line to paste.

    WHY no line (janitor#400): a pasted line after the existing checks never runs when the hook exits 0 early.
    """
    box.init()
    tracked = box.repo / "git-hooks"
    tracked.mkdir()
    (tracked / "pre-push").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    box.git(box.repo, "add", "git-hooks/pre-push")
    box.git(box.repo, "commit", "-q", "-m", "hooks")
    box.git(box.repo, "config", "core.hooksPath", "git-hooks")
    done = box.hook("install")
    assert done.returncode == 1
    assert "refused" in done.stdout and "review" in done.stdout, done.stdout
    assert "shield-hook-stub.py" not in done.stdout and "|| exit $?" not in done.stdout and "add this line" not in done.stdout
    assert sorted(p.name for p in tracked.iterdir()) == ["pre-push"]


def test_core_hooks_path_untracked_folder_is_the_target(box: Box) -> None:
    """core.hooksPath pointing at an untracked folder makes that folder the install target, not .git/hooks."""
    box.init()
    box.git(box.repo, "config", "core.hooksPath", "myhooks")
    (box.repo / "myhooks").mkdir()
    assert box.hook("install").returncode == 0
    assert (box.repo / "myhooks" / "pre-commit").is_file()
    assert not (box.repo / ".git" / "hooks" / "pre-commit").exists()


def test_reinstall_is_idempotent_and_keeps_the_original(box: Box) -> None:
    """Installing twice leaves one hook, and the saved original keeps its bytes and mode (the hook is never saved as the original)."""
    box.init()
    original = "#!/bin/sh\n# original\nexit 0\n"
    old = box.hooks_dir() / "pre-commit"
    old.write_text(original, encoding="utf-8")
    old.chmod(0o750)
    assert box.hook("install").returncode == 0
    first = (box.hooks_dir() / "pre-commit").read_bytes()
    again = box.hook("install")
    assert again.returncode == 0, again.stderr
    chained = box.hooks_dir() / "pre-commit.pre-janitor"
    assert (box.hooks_dir() / "pre-commit").read_bytes() == first
    assert chained.read_text(encoding="utf-8") == original
    assert stat.S_IMODE(chained.stat().st_mode) == 0o750


def test_uninstall_restores_the_original_byte_for_byte(box: Box) -> None:
    """Uninstall puts the original back under its own name with the same bytes and mode, and removes the saved copy."""
    box.init()
    original = b"#!/bin/sh\n# odd bytes \xff\xfe and no final newline\nexit 0"
    old = box.hooks_dir() / "pre-commit"
    old.write_bytes(original)
    old.chmod(0o755)
    assert box.hook("install").returncode == 0
    assert box.hook("uninstall").returncode == 0
    assert old.read_bytes() == original
    assert stat.S_IMODE(old.stat().st_mode) == 0o755
    assert not (box.hooks_dir() / "pre-commit.pre-janitor").exists()


def test_uninstall_without_an_original_removes_the_hook_and_refuses_a_foreign_hook(box: Box) -> None:
    """With no original, uninstall leaves no pre-commit; a pre-commit the janitor did not install is refused and untouched."""
    box.init()
    assert box.hook("install").returncode == 0
    assert box.hook("uninstall").returncode == 0
    assert not (box.hooks_dir() / "pre-commit").exists()
    foreign = box.hooks_dir() / "pre-commit"
    foreign.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    refused = box.hook("uninstall")
    assert refused.returncode == 1 and "not installed by the janitor" in refused.stderr
    assert foreign.read_text(encoding="utf-8") == "#!/bin/sh\nexit 0\n"


def test_install_refuses_a_hook_it_cannot_chain(box: Box) -> None:
    """A symlinked pre-commit, or a pre-commit next to an existing pre-commit.pre-janitor, is refused and nothing changes."""
    box.init()
    hooks = box.hooks_dir()
    real = box.base / "real-hook"
    real.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (hooks / "pre-commit").symlink_to(real)
    assert box.hook("install").returncode == 1
    assert (hooks / "pre-commit").is_symlink()
    (hooks / "pre-commit").unlink()
    (hooks / "pre-commit").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (hooks / "pre-commit.pre-janitor").write_text("saved\n", encoding="utf-8")
    refused = box.hook("install")
    assert refused.returncode == 1 and "would overwrite" in refused.stderr
    assert (hooks / "pre-commit.pre-janitor").read_text(encoding="utf-8") == "saved\n"


def test_staged_secret_blocks_even_when_the_working_copy_is_clean(box: Box) -> None:
    """A secret in the staged blob blocks the commit though the working file no longer holds it; the output names rule, path, line and never the value."""
    box.init()
    assert box.hook("install").returncode == 0
    _stage(box, "cfg.txt", "one\ntwo\nk = " + TOKEN + "\n")
    (box.repo / "cfg.txt").write_text("one\ntwo\nclean\n", encoding="utf-8")
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0
    assert "cfg.txt:3  [github-token]" in _out(blocked)
    assert TOKEN not in blocked.stdout + blocked.stderr
    assert box.commits() == before


def test_working_tree_only_secret_does_not_block(box: Box) -> None:
    """A secret added to the working file AFTER staging a clean version is not committed, so the commit passes."""
    box.init()
    assert box.hook("install").returncode == 0
    _stage(box, "cfg.txt", "clean\n")
    (box.repo / "cfg.txt").write_text("k = " + TOKEN + "\n", encoding="utf-8")
    before = box.commits()
    done = box.commit()
    assert done.returncode == 0, done.stderr
    assert box.commits() == before + 1


def test_hidden_staged_file_is_scanned(box: Box) -> None:
    """A staged dotfile (.env style) is in scope of the scan."""
    box.init()
    assert box.hook("install").returncode == 0
    _stage(box, ".env.local", "k = " + TOKEN + "\n")
    blocked = box.commit()
    assert blocked.returncode != 0 and ".env.local:1  [github-token]" in _out(blocked)


def test_missing_scanner_fails_closed_naming_the_install_command(box: Box) -> None:
    """A plugin folder without scripts/shield_scan/scan.ts refuses the commit and says what is missing, the command that fixes it, and what to do next."""
    box.init()
    fake = box.base / "fakeplugin"
    (fake / "scripts").mkdir(parents=True)
    (fake / "scripts" / "shield_hook.py").symlink_to(HOOK_SCRIPT)
    # A plugin folder that ships the hook script and the stub but no scripts/shield_scan/scan.ts, pinned into the hook.
    shutil.copyfile(PLUGIN_ROOT / "scripts" / "shield-hook-stub.py", fake / "scripts" / "shield-hook-stub.py")
    pinned = subprocess.run(
        [sys.executable, str(fake / "scripts" / "shield_hook.py"), "install", "--repo", str(box.repo), "--data-dir", str(box.data), "--plugin-root", str(fake)],
        capture_output=True, text=True, timeout=TIMEOUT_S, env=box.env(), check=False,
    )
    assert pinned.returncode == 0, pinned.stderr
    _stage(box, "a.txt", "plain\n")
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0
    assert "shield scanner is missing" in blocked.stderr
    assert "claude plugin update ai-maestro-janitor@ai-maestro-plugins --scope user" in blocked.stderr
    assert "run the same `git commit` again" in blocked.stderr
    assert box.commits() == before


def test_missing_bun_fails_closed_naming_the_tool_and_install_command(box: Box) -> None:
    """With bun off PATH the commit is refused; the message names bun, gives the brew command, and says to run the same commit again."""
    box.init()
    assert box.hook("install").returncode == 0
    tools = box.base / "tools"
    tools.mkdir()
    (tools / "python3").symlink_to(sys.executable)
    (tools / "git").symlink_to(exe("git"))
    no_bun_path = str(tools) + os.pathsep + "/usr/bin" + os.pathsep + "/bin"
    box.extra_env[NO_PATH_PREFIX] = ""  # the hook puts /opt/homebrew/bin in front of PATH by default, where bun lives; empty = no prefix
    assert shutil.which("bun", path=no_bun_path) is None
    _stage(box, "a.txt", "plain\n")
    before = box.commits()
    blocked = box.commit(path=no_bun_path)
    assert blocked.returncode != 0
    assert "bun is not on PATH" in blocked.stderr
    assert "brew install oven-sh/bun/bun" in blocked.stderr
    assert "run the same `git commit` again" in blocked.stderr
    assert box.commits() == before


def test_missing_stub_fails_closed_naming_the_stub_and_the_fix(box: Box) -> None:
    """If the DATA-dir stub is gone the commit is refused and the message names the stub and the reinstall command."""
    box.init()
    assert box.hook("install").returncode == 0
    (box.data / "shield-hook-stub.py").unlink()
    _stage(box, "a.txt", "plain\n")
    blocked = box.commit()
    assert blocked.returncode != 0
    assert "shield-hook-stub.py is missing" in blocked.stderr
    assert "/janitor-secrets-shield-scan --install-hook" in blocked.stderr


def test_linked_worktree_installs_into_the_shared_hooks_and_blocks_there(box: Box) -> None:
    """Install run from a linked worktree writes the shared hooks folder, and a commit made in that worktree is scanned (clean passes, staged secret blocks)."""
    box.init()
    tree = box.base / "tree"
    box.git(box.repo, "worktree", "add", "-q", "-b", "side", str(tree))
    assert box.hook("install", cwd=tree).returncode == 0
    assert (box.repo / ".git" / "hooks" / "pre-commit").is_file()
    _stage(box, "w.txt", "plain\n", cwd=tree)
    assert box.commit(cwd=tree).returncode == 0
    _stage(box, "x.txt", "k = " + TOKEN + "\n", cwd=tree)
    before = box.commits(cwd=tree)
    blocked = box.commit(cwd=tree)
    assert blocked.returncode != 0 and "x.txt:1  [github-token]" in _out(blocked)
    assert box.commits(cwd=tree) == before



def test_first_commit_with_no_head_is_scanned(box: Box) -> None:
    """In a repo with no commit yet, a staged secret blocks the first commit and a clean first commit passes."""
    box.init(commit=False)
    assert box.hook("install").returncode == 0
    _stage(box, "cfg.txt", "k = " + TOKEN + "\n")
    blocked = box.commit()
    assert blocked.returncode != 0 and "cfg.txt:1  [github-token]" in _out(blocked)
    assert box.git(box.repo, "rev-parse", "--verify", "-q", "HEAD", check=False).returncode != 0
    _stage(box, "cfg.txt", "clean\n")
    assert box.commit().returncode == 0


def test_partial_commit_with_a_temporary_index_is_scanned(box: Box) -> None:
    """`git commit <path>` builds a temporary GIT_INDEX_FILE; a secret in that path is blocked, so the hook reads the live index and not .git/index."""
    box.init()
    (box.repo / "t.txt").write_text("clean\n", encoding="utf-8")
    box.git(box.repo, "add", "t.txt")
    box.git(box.repo, "commit", "-q", "-m", "t")
    assert box.hook("install").returncode == 0
    (box.repo / "t.txt").write_text("k = " + TOKEN + "\n", encoding="utf-8")
    before = box.commits()
    blocked = box.git(box.repo, "commit", "-q", "-m", "partial", "t.txt", check=False)
    assert blocked.returncode != 0 and "t.txt:1  [github-token]" in _out(blocked)
    assert box.commits() == before


def test_missing_python3_fails_closed_naming_the_install_command(box: Box) -> None:
    """With python3 off PATH the hook text itself refuses the commit, names python3, gives the brew command and the way on."""
    box.init()
    assert box.hook("install").returncode == 0
    tools = box.base / "pytools"
    tools.mkdir()
    (tools / "dirname").symlink_to(exe("dirname"))
    box.extra_env[NO_PATH_PREFIX] = ""  # the hook puts /opt/homebrew/bin in front of PATH by default, where python3 lives; empty = no prefix
    assert shutil.which("python3", path=str(tools)) is None
    _stage(box, "a.txt", "plain\n")
    before = box.commits()
    blocked = box.commit(path=str(tools))
    assert blocked.returncode != 0
    assert "python3 is not on PATH" in blocked.stderr and "brew install python" in blocked.stderr
    assert "run the same git commit again" in blocked.stderr
    assert box.commits() == before


# -- the integrity gate of the stub: unpinned installs verify the cached janitor ------------------------------


def _make_cache(box: Box, version: str, *, manifest: bool = True) -> Path:
    """A cached janitor version in the box HOME: symlinks to the real scanner pieces, plus a real README.md the manifest hashes."""
    vdir = box.home_dir / ".claude" / "plugins" / "cache" / "ai-maestro-plugins" / "ai-maestro-janitor" / version
    vdir.mkdir(parents=True)
    for name in ("scripts", "hooks", ".claude-plugin", "bunfig.toml", "package.json"):
        if (PLUGIN_ROOT / name).exists():
            (vdir / name).symlink_to(PLUGIN_ROOT / name)
    (vdir / "README.md").write_text("readme\n", encoding="utf-8")
    if manifest:
        (vdir / ".integrity").mkdir()
        digest = hashlib.sha256((vdir / "README.md").read_bytes()).hexdigest()
        (vdir / ".integrity" / "manifest-sha256.json").write_text(json.dumps({"version": 1, "files": {"README.md": digest}}), encoding="utf-8")
    return vdir


def _anchor(box: Box, vdir: Path, pinned_version: str | None = None) -> None:
    """The C3 anchor: a DATA-dir key and a last-good pin holding the HMAC of the version manifest, in the format the daemon writes."""
    key = bytes(range(32))
    box.data.mkdir(parents=True, exist_ok=True)
    (box.data / ".integrity-key").write_bytes(key)
    mac = base64.b64encode(hmac.new(key, (vdir / ".integrity" / "manifest-sha256.json").read_bytes(), hashlib.sha256).digest()).decode("ascii")
    (box.data / "integrity").mkdir(exist_ok=True)
    (box.data / "integrity" / "last-good.json").write_text(json.dumps({"version": pinned_version or vdir.name, "manifest_hmac": mac}), encoding="utf-8")


def _gate(box: Box) -> None:
    """Install unpinned (both stubs land in the DATA dir) and stage a secret; the caller commits."""
    box.init()
    assert box.hook("install", pin=False).returncode == 0
    _stage(box, "cfg.txt", "k = " + TOKEN + "\n")


def test_verified_cached_version_runs_with_both_stubs_side_by_side(box: Box) -> None:
    """A version that passes manifest and anchor runs the scanner (a staged secret is found); the DATA dir holds both stubs."""
    vdir = _make_cache(box, "9.9.9")
    _anchor(box, vdir)
    _gate(box)
    assert (box.data / "shield-hook-stub.py").is_file() and (box.data / "dispatcher-stub.py").is_file()
    blocked = box.commit()
    assert blocked.returncode != 0 and "cfg.txt:1  [github-token]" in _out(blocked)
    _stage(box, "cfg.txt", "clean\n")
    assert box.commit().returncode == 0



def test_install_leaves_an_existing_dispatcher_stub_untouched(box: Box) -> None:
    """An unpinned install does not overwrite a dispatcher-stub.py already in the DATA dir (the armed cron fires it)."""
    box.init()
    box.data.mkdir(parents=True)
    existing = box.data / "dispatcher-stub.py"
    existing.write_text("# armed dispatcher, must survive\n", encoding="utf-8")
    assert box.hook("install", pin=False).returncode == 0
    assert existing.read_text(encoding="utf-8") == "# armed dispatcher, must survive\n"
    assert (box.data / "shield-hook-stub.py").is_file()


def test_tampered_manifest_listed_file_is_refused(box: Box) -> None:
    """A manifest-listed file changed in the cache refuses the commit, naming the mismatch and the repair command; the scanner never ran."""
    vdir = _make_cache(box, "9.9.9")
    _anchor(box, vdir)
    _gate(box)
    (vdir / "README.md").write_text("tampered\n", encoding="utf-8")
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0
    assert "mismatch:README.md" in blocked.stderr and "/janitor-repin-integrity" in blocked.stderr
    assert "run the same `git commit` again" in blocked.stderr and "[github-token]" not in _out(blocked)
    assert box.commits() == before


def test_manifest_rewritten_against_the_anchor_is_refused(box: Box) -> None:
    """A manifest rewritten after it was anchored (a pin naming this version whose HMAC differs) refuses the commit."""
    vdir = _make_cache(box, "9.9.9")
    _anchor(box, vdir)
    _gate(box)
    manifest = vdir / ".integrity" / "manifest-sha256.json"
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["files"]["extra.md"] = ""
    manifest.write_text(json.dumps(data), encoding="utf-8")
    blocked = box.commit()
    assert blocked.returncode != 0 and "pin-mismatch" in blocked.stderr and "[github-token]" not in _out(blocked)


def test_stale_anchor_naming_another_version_is_accepted(box: Box) -> None:
    """The anchor this host leaves stale (a pin for another version) does not block: the scanner runs and a clean commit passes."""
    vdir = _make_cache(box, "9.9.9")
    _anchor(box, vdir, pinned_version="1.0.0")
    _gate(box)
    assert "cfg.txt:1  [github-token]" in _out(box.commit())
    _stage(box, "cfg.txt", "clean\n")
    assert box.commit().returncode == 0


def test_missing_anchor_and_key_are_accepted(box: Box) -> None:
    """With a valid manifest but no anchor files at all, the version is accepted (uncertain, not proven bad)."""
    _make_cache(box, "9.9.9")
    _gate(box)
    assert "cfg.txt:1  [github-token]" in _out(box.commit())


def test_version_without_manifest_is_skipped_and_alone_refuses(box: Box) -> None:
    """A newest version with no manifest is rejected and the walk goes to the older verified one; as the only version it refuses the commit."""
    older = _make_cache(box, "9.9.8")
    _anchor(box, older)
    _make_cache(box, "9.9.9", manifest=False)
    _gate(box)
    assert "cfg.txt:1  [github-token]" in _out(box.commit())
    shutil.rmtree(older)
    alone = box.commit()
    assert alone.returncode != 0
    assert "no usable integrity manifest (no-manifest)" in alone.stderr and "[github-token]" not in _out(alone)


def test_walk_goes_down_past_a_tampered_newest_version(box: Box) -> None:
    """A tampered newest version is passed over for the older acceptable one, so the scanner still runs."""
    older = _make_cache(box, "9.9.8")
    newest = _make_cache(box, "9.9.9")
    _anchor(box, older)
    (newest / "README.md").write_text("tampered\n", encoding="utf-8")
    _gate(box)
    assert "cfg.txt:1  [github-token]" in _out(box.commit())


def test_missing_dispatcher_stub_in_data_dir_refuses_and_never_loads_the_repo_copy(box: Box) -> None:
    """Without dispatcher-stub.py beside the stub in the DATA dir the commit is refused with a clear message, though the repo has its own copy."""
    vdir = _make_cache(box, "9.9.9")
    _anchor(box, vdir)
    _gate(box)
    (box.data / "dispatcher-stub.py").unlink()
    assert (PLUGIN_ROOT / "scripts" / "dispatcher-stub.py").is_file()
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0
    assert "dispatcher-stub.py (the integrity verifier) is missing" in blocked.stderr and "/janitor-secrets-shield-scan --install-hook" in blocked.stderr
    assert "[github-token]" not in _out(blocked) and box.commits() == before



def test_dispatcher_stub_too_old_for_the_verifier_refuses_naming_janitor_arm(box: Box) -> None:
    """A dispatcher-stub.py that loads but lacks the verifier routines refuses the commit and names /janitor-arm, which refreshes it."""
    vdir = _make_cache(box, "9.9.9")
    _anchor(box, vdir)
    _gate(box)
    # The real dispatcher stub of this plugin, minus _pin_rejects: loads fine, lacks one routine the gate calls.
    old = (PLUGIN_ROOT / "scripts" / "dispatcher-stub.py").read_text(encoding="utf-8").replace("def _pin_rejects(", "def _pin_rejects_removed(")
    (box.data / "dispatcher-stub.py").write_text(old, encoding="utf-8")
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0
    assert "lacks the verifier routines" in blocked.stderr and "/janitor-arm" in blocked.stderr
    assert "[github-token]" not in _out(blocked) and box.commits() == before


def test_no_cached_version_refuses_with_the_update_command(box: Box) -> None:
    """An unpinned hook with no cached janitor refuses the commit and names the update command."""
    _gate(box)
    blocked = box.commit()
    assert blocked.returncode != 0
    assert "no cached ai-maestro-janitor version ships the shield hook script" in blocked.stderr
    assert "claude plugin update ai-maestro-janitor@ai-maestro-plugins --scope user" in blocked.stderr



# -- ensure: the idempotent install the repair agent runs (TRDD-DCAE3039) -----------------------------------------


@needs_ubs
def test_ensure_installs_once_and_is_idempotent(box: Box) -> None:
    """ensure installs the gate (`installed: <hook>`, exit 0), and a second run changes nothing (`ok: <hook>`, exit 0)."""
    box.init()
    first = box.hook("ensure")
    hook = box.hooks_dir() / "pre-commit"
    assert first.returncode == 0, first.stderr
    assert first.stdout.startswith(f"installed: {hook}"), first.stdout
    before = hook.read_bytes()
    again = box.hook("ensure")
    assert again.returncode == 0, again.stderr
    assert again.stdout.strip() == f"ok: {hook}"
    assert hook.read_bytes() == before
    assert (box.data / "shield-hook-stub.py").is_file()
    assert (box.data / "global-state" / "precommit-gate-install.lock").is_file()


@needs_ubs
def test_ensure_chains_the_existing_hook_and_keeps_its_bytes(box: Box) -> None:
    """ensure over an existing pre-commit renames it to pre-commit.pre-janitor byte for byte and says so on stdout."""
    box.init()
    original = b"#!/bin/sh\n# the project own check \xff\nexit 0\n"
    old = box.hooks_dir() / "pre-commit"
    old.write_bytes(original)
    old.chmod(0o755)
    done = box.hook("ensure")
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("installed: ") and "; chained" in done.stdout
    assert (box.hooks_dir() / "pre-commit.pre-janitor").read_bytes() == original


@needs_ubs
def test_ensure_on_a_tracked_hooks_folder_exits_3_with_manual_review_and_writes_nothing(box: Box) -> None:
    """A git-tracked core.hooksPath folder: exit 3, `tracked: <folder>` and manual-review guidance, NO add recipe; the folder is untouched."""
    box.init()
    tracked = box.repo / "git-hooks"
    tracked.mkdir()
    (tracked / "pre-push").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    box.git(box.repo, "add", "git-hooks/pre-push")
    box.git(box.repo, "commit", "-q", "-m", "hooks")
    box.git(box.repo, "config", "core.hooksPath", "git-hooks")
    done = box.hook("ensure")
    assert done.returncode == 3, done.stderr
    lines = done.stdout.splitlines()
    assert lines[0] == f"tracked: {tracked}"
    # WHY no add line: an unverified tracked hook must be read by a human; pasting a line into it can run the shield after a check that never fails.
    assert not any(line.startswith("add: ") for line in lines), done.stdout
    assert any("review" in line for line in lines[1:]), done.stdout
    assert sorted(p.name for p in tracked.iterdir()) == ["pre-push"]


def test_ensure_with_a_missing_tool_exits_4_and_changes_nothing(box: Box) -> None:
    """With bun and ubs off the hardened PATH, ensure exits 4 naming each tool and its install command; no hook and no stub are written."""
    box.init()
    box.extra_env["PATH"] = "/usr/bin:/bin"
    box.extra_env[NO_PATH_PREFIX] = ""
    assert shutil.which("bun", path="/usr/bin:/bin") is None and shutil.which("ubs", path="/usr/bin:/bin") is None
    done = box.hook("ensure")
    assert done.returncode == 4, done.stderr
    assert "missing: bun (brew install oven-sh/bun/bun)" in done.stdout
    assert "missing: ubs (brew install dicklesworthstone/tap/ubs)" in done.stdout
    assert not (box.hooks_dir() / "pre-commit").exists()
    assert not (box.data / "shield-hook-stub.py").exists()


def test_a_minimal_path_commit_still_finds_python3_and_bun_and_scans(box: Box) -> None:
    """A commit from `env -i HOME PATH=/usr/bin:/bin` still runs the gate: the hook text puts the Homebrew and bun folders in front of PATH."""
    box.init()
    assert box.hook("install").returncode == 0
    minimal = {"HOME": str(box.home_dir), "PATH": "/usr/bin:/bin", "GIT_CONFIG_GLOBAL": str(box.gitconfig), "GIT_CONFIG_NOSYSTEM": "1"}
    assert shutil.which("bun", path="/usr/bin:/bin") is None
    # WHY the link: the hook puts /opt/homebrew/bin, /usr/local/bin and $HOME/.bun/bin in front of PATH. On a Linux CI
    # runner setup-bun installs bun under the REAL home's .bun/bin, and this commit runs with the box's own HOME, so no
    # prefix folder held bun (CI run 46294124337, TRDD-U10M95PQ). Linking it into the box home's .bun/bin, where bun's
    # own installer puts it, keeps this test exercising the hook's PATH prefix on Linux instead of skipping it.
    bun_link = box.home_dir / ".bun" / "bin" / "bun"
    bun_link.parent.mkdir(parents=True, exist_ok=True)
    bun_link.symlink_to(Path(tr.resolve_bun()).resolve(strict=True))
    assert bun_link.resolve(strict=True).is_file() and os.access(bun_link, os.X_OK), bun_link
    _stage(box, "cfg.txt", "k = " + TOKEN + "\n")
    before = box.commits()
    blocked = subprocess.run([exe("git"), "-C", str(box.repo), "commit", "-q", "-m", "c"], capture_output=True, text=True, timeout=TIMEOUT_S, env=minimal, check=False)
    assert blocked.returncode != 0 and "cfg.txt:1  [github-token]" in _out(blocked), _out(blocked)
    assert box.commits() == before
    _stage(box, "cfg.txt", "clean\n")
    clean = subprocess.run([exe("git"), "-C", str(box.repo), "commit", "-q", "-m", "c"], capture_output=True, text=True, timeout=TIMEOUT_S, env=minimal, check=False)
    assert clean.returncode == 0, _out(clean)


# -- the secret part is the janitor engine (staged_secret_scan.py): its allow-list, its baseline, never inert --------


ENGINE = PLUGIN_ROOT / "scripts" / "lib" / "staged_secret_scan.py"


def _allow_entry(box: Box) -> str:
    """The ready allow-list line the engine prints for the staged findings, its REVIEW-ME reason replaced by a reviewer reason."""
    done = subprocess.run([sys.executable, str(ENGINE), "--print-allow-entries"], cwd=box.repo, capture_output=True, text=True, timeout=TIMEOUT_S, env=box.env(), check=False)
    assert done.returncode == 1 and done.stdout.count("\n") == 1, done.stdout + done.stderr
    return done.stdout.strip().replace("REVIEW-ME", "synthetic test value") + "\n"


def test_a_blocked_secret_names_the_way_to_record_a_fake_fixture(box: Box) -> None:
    """The refusal ends with the line that tells how to allow a fake fixture: --print-allow-entries, .janitor-secret-allow, stage the file."""
    box.init()
    assert box.hook("install").returncode == 0
    _stage(box, "fixture.txt", "k = " + TOKEN + "\n")
    blocked = box.commit()
    assert blocked.returncode != 0
    assert "If the value is a fake test fixture, run staged_secret_scan.py --print-allow-entries, review the printed entry, add it to .janitor-secret-allow and stage that file." in _out(blocked)
    assert TOKEN not in _out(blocked)


def test_a_reviewed_allow_entry_in_the_index_passes_and_anything_else_still_blocks(box: Box) -> None:
    """An entry in the STAGED .janitor-secret-allow clears that path, kind and line only; an unstaged list, another path or an edited line still block."""
    box.init()
    assert box.hook("install").returncode == 0
    _stage(box, "fixture.txt", "k = " + TOKEN + "\n")
    entry = _allow_entry(box)
    (box.repo / ".janitor-secret-allow").write_text(entry, encoding="utf-8")
    before = box.commits()
    assert box.commit().returncode != 0, "a list that is only in the working tree exempts nothing"
    box.git(box.repo, "add", ".janitor-secret-allow")
    done = box.commit()
    assert done.returncode == 0, _out(done)
    assert "exempted by .janitor-secret-allow" in _out(done)
    assert box.commits() == before + 1
    _stage(box, "other.txt", "k = " + TOKEN + "\n")
    assert box.commit().returncode != 0, "the same line under another path is not exempted"
    _stage(box, "other.txt", "plain\n")
    _stage(box, "fixture.txt", "k = " + secret("gh" + "p_", "edited-fixture", 36) + "\n")
    blocked = box.commit()
    assert blocked.returncode != 0 and "fixture.txt:1  [github-token]" in _out(blocked), "an edited line is a new line and blocks"


def test_a_malformed_allow_list_refuses_the_commit(box: Box) -> None:
    """A staged .janitor-secret-allow with a line that is not 4 TAB fields refuses (exit 2, fails closed) and names the line number only."""
    box.init()
    assert box.hook("install").returncode == 0
    _stage(box, ".janitor-secret-allow", "this line is not a valid entry\n")
    _stage(box, "a.txt", "plain\n")
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0 and ".janitor-secret-allow line 1 is malformed" in _out(blocked)
    assert box.commits() == before


def test_the_kill_switch_does_not_open_the_gate(box: Box) -> None:
    """With the janitor kill-switch file present (either location), a staged synthetic secret is still refused: the installed gate never goes inert."""
    box.init()
    assert box.hook("install").returncode == 0
    flag = box.home_dir / ".claude" / "janitor-control" / "kill-switch.flag"
    flag.parent.mkdir(parents=True)
    flag.write_text("stop\n", encoding="utf-8")
    (box.data / "global-state").mkdir(exist_ok=True)
    (box.data / "global-state" / "kill-switch.flag").write_text("stop\n", encoding="utf-8")
    _stage(box, "cfg.txt", "k = " + TOKEN + "\n")
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0 and "cfg.txt:1  [github-token]" in _out(blocked), _out(blocked)
    assert "inert" not in _out(blocked)
    assert box.commits() == before


# -- the UBS step -------------------------------------------------------------------------------------------------

UBS_MODE = "CLAUDE_PLUGIN_OPTION_PRECOMMIT_UBS_MODE"
BAD_PY = "def run(x):\n    return ev" + "al(x)\n"  # a critical UBS finding; the call is assembled so this file does not hold it
GOOD_PY = "def add(a, b):\n    return a + b\n"


@needs_ubs
def test_ubs_critical_finding_refuses_the_commit_and_a_clean_file_passes(box: Box) -> None:
    """In the default (block) mode a staged .py with a critical UBS finding refuses the commit, printing the UBS report; a clean one commits."""
    box.init()
    assert box.hook("install").returncode == 0
    _stage(box, "bad.py", BAD_PY)
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0
    assert "commit REFUSED, UBS reported critical findings" in _out(blocked) and "bad.py" in _out(blocked)
    assert box.commits() == before
    _stage(box, "bad.py", GOOD_PY)
    assert box.commit().returncode == 0


@needs_ubs
def test_ubs_advisory_mode_prints_the_findings_and_lets_the_commit_through(box: Box) -> None:
    """With precommit_ubs_mode=advisory a critical finding is printed but the commit goes through."""
    box.init()
    assert box.hook("install").returncode == 0
    box.extra_env[UBS_MODE] = "advisory"
    _stage(box, "bad.py", BAD_PY)
    before = box.commits()
    done = box.commit()
    assert done.returncode == 0, _out(done)
    assert "advisory mode" in _out(done) and "bad.py" in _out(done)
    assert box.commits() == before + 1


def test_an_unknown_ubs_mode_refuses(box: Box) -> None:
    """A value other than block or advisory refuses the commit naming the option: never a silent fall back to another mode."""
    box.init()
    assert box.hook("install").returncode == 0
    box.extra_env[UBS_MODE] = "off"
    _stage(box, "good.py", GOOD_PY)
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0 and "CLAUDE_PLUGIN_OPTION_PRECOMMIT_UBS_MODE='off' is not one of" in _out(blocked)
    assert box.commits() == before


def test_a_commit_of_code_without_ubs_is_refused_with_the_install_command(box: Box) -> None:
    """A staged code file and no ubs on the hardened PATH refuses the commit and names the brew command; a text-only commit still passes."""
    box.init()
    assert box.hook("install").returncode == 0
    tools = box.base / "tools"
    tools.mkdir()
    (tools / "python3").symlink_to(sys.executable)
    (tools / "git").symlink_to(exe("git"))
    (tools / "bun").symlink_to(Path(tr.resolve_bun()))
    no_ubs_path = str(tools) + os.pathsep + "/usr/bin" + os.pathsep + "/bin"
    box.extra_env[NO_PATH_PREFIX] = ""
    assert shutil.which("ubs", path=no_ubs_path) is None
    _stage(box, "good.py", GOOD_PY)
    before = box.commits()
    blocked = box.commit(path=no_ubs_path)
    assert blocked.returncode != 0
    assert "ubs (the Ultimate Bug Scanner) is not on PATH" in blocked.stderr and "brew install dicklesworthstone/tap/ubs" in blocked.stderr
    assert box.commits() == before
    box.git(box.repo, "reset", "-q")
    _stage(box, "notes.txt", "plain\n")
    assert box.commit(path=no_ubs_path).returncode == 0


@needs_ubs
def test_ubs_is_skipped_in_a_linked_worktree_but_the_secret_scan_still_runs(box: Box) -> None:
    """In a linked worktree UBS is skipped with a printed line (shared module cache); a staged secret there is still refused."""
    box.init()
    tree = box.base / "tree"
    box.git(box.repo, "worktree", "add", "-q", "-b", "side", str(tree))
    assert box.hook("install", cwd=tree).returncode == 0
    _stage(box, "bad.py", BAD_PY, cwd=tree)
    done = box.commit(cwd=tree)
    assert done.returncode == 0, _out(done)
    assert "UBS skipped in a linked worktree" in _out(done)
    _stage(box, "cfg.txt", "k = " + TOKEN + "\n", cwd=tree)
    blocked = box.commit(cwd=tree)
    assert blocked.returncode != 0 and "cfg.txt:1  [github-token]" in _out(blocked)



# -- the wiring classifier: managed, repo-owned, unverified (TRDD-DLU7IZG2, janitor#400) --------------------------

REPO_OWNED_PRE_COMMIT = "#!/usr/bin/env bash\n# janitor-gate: provided-by-repo  (this repo scans secrets in git-hooks/prepare-commit-msg)\nset -euo pipefail\nexit 0\n"
REPO_OWNED_LAUNCHER = (
    "#!/usr/bin/env bash\n"
    "# prepare-commit-msg hook: the index secret scan.\n"
    "set -euo pipefail\n"
    "cd \"$(git rev-parse --show-toplevel)\"\n"
    "uv run python scripts/lib/staged_secret_scan.py || {\n"
    "  echo \"prepare-commit-msg: secret scan blocked the commit (see output above).\"\n"
    "  exit 1\n"
    "}\n"
)


def _repo_owned_wiring(box: Box) -> Path:
    """A core.hooksPath folder wired like this repository: a declared pre-commit, the fail-closed launcher, the engine at the top."""
    box.init()
    hooks = box.repo / "git-hooks"
    hooks.mkdir()
    for name, text in (("pre-commit", REPO_OWNED_PRE_COMMIT), ("prepare-commit-msg", REPO_OWNED_LAUNCHER)):
        (hooks / name).write_text(text, encoding="utf-8")
        (hooks / name).chmod(0o755)
    engine = box.repo / "scripts" / "lib" / "staged_secret_scan.py"
    engine.parent.mkdir(parents=True)
    engine.write_text("# the engine, never run by these tests\n", encoding="utf-8")
    box.git(box.repo, "config", "core.hooksPath", "git-hooks")
    return hooks


def _snapshot(directory: Path) -> dict[str, tuple[bytes, int]]:
    """Every file in the folder: its bytes and its mode."""
    return {p.name: (p.read_bytes(), stat.S_IMODE(p.stat().st_mode)) for p in sorted(directory.iterdir()) if p.is_file()}


@needs_ubs
def test_ensure_and_status_report_a_managed_gate(box: Box) -> None:
    """The generated hook installed by ensure is MANAGED: ensure 0, status installed=yes and gate-state=managed."""
    box.init()
    done = box.hook("ensure")
    assert done.returncode == 0, done.stdout + done.stderr
    status = box.hook("status").stdout
    assert "installed=yes" in status and "gate-state=managed" in status, status


def test_repo_owned_wiring_is_recognized_and_left_alone(box: Box) -> None:
    """The repository own declared pre-commit plus the fail-closed launcher: ensure 0 `repo-owned:`, status gate-state=repo-owned, nothing changed."""
    hooks = _repo_owned_wiring(box)
    before = _snapshot(hooks)
    done = box.hook("ensure")
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.startswith("repo-owned: "), done.stdout
    assert "ok:" not in done.stdout
    assert _snapshot(hooks) == before
    status = box.hook("status").stdout
    assert "gate-state=repo-owned" in status and "installed=no" in status, status


def test_a_launcher_merely_mentioning_the_engine_is_unverified(box: Box) -> None:
    """A sibling file that only mentions the engine is not the launcher shape: gate-state=unverified."""
    hooks = _repo_owned_wiring(box)
    (hooks / "prepare-commit-msg").write_text("#!/usr/bin/env bash\n# someday: staged_secret_scan.py runs here\nexit 0\n", encoding="utf-8")
    (hooks / "prepare-commit-msg").chmod(0o755)
    status = box.hook("status").stdout
    assert "gate-state=unverified" in status and "installed=no" in status, status


@needs_ubs
def test_ensure_reports_an_unverified_tracked_hook_and_pastes_nothing(box: Box) -> None:
    """A tracked pre-commit whose UBS path succeeds before an appended launcher: exit 3, no `add:` recipe, bytes and mode unchanged."""
    box.init()
    tracked = box.repo / "git-hooks"
    tracked.mkdir()
    hook = tracked / "pre-commit"
    # WHY this shape (janitor#400): the normal clean path exits 0 right after UBS, so the stub call appended below it is
    # unreachable; a stub-name or engine-name test would call this hook wired. Static text only: no hook program runs here.
    stub = box.data / "shield-hook-stub.py"
    hook.write_text(
        "#!/bin/sh\n# ubs-style check that succeeds\nif ubs --staged; then\n  exit 0\nfi\nexit 1\n"
        f"\x27{stub}\x27 || exit $?\n# staged_secret_scan.py\n",
        encoding="utf-8",
    )
    hook.chmod(0o750)
    box.git(box.repo, "add", "git-hooks/pre-commit")
    box.git(box.repo, "commit", "-q", "-m", "hooks")
    box.git(box.repo, "config", "core.hooksPath", "git-hooks")
    before = (hook.read_bytes(), stat.S_IMODE(hook.stat().st_mode))
    done = box.hook("ensure")
    assert done.returncode == 3, done.stdout + done.stderr
    assert done.stdout.startswith(f"tracked: {tracked}\n"), done.stdout
    assert "add:" not in done.stdout
    assert "review" in done.stdout
    assert (hook.read_bytes(), stat.S_IMODE(hook.stat().st_mode)) == before
    # The stub the appended line names is present, so only the reachability of that line keeps this unverified.
    assert stub.is_file()
    status = box.hook("status").stdout
    assert "gate-state=unverified" in status and "installed=no" in status, status


def test_direct_install_refuses_a_tracked_hooks_dir_and_leaves_the_hook(box: Box) -> None:
    """install on a tracked hooks folder exits 1 before touching the existing pre-commit, and installs no stub."""
    box.init()
    tracked = box.repo / "git-hooks"
    tracked.mkdir()
    hook = tracked / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    hook.chmod(0o755)
    box.git(box.repo, "add", "git-hooks/pre-commit")
    box.git(box.repo, "commit", "-q", "-m", "hooks")
    box.git(box.repo, "config", "core.hooksPath", "git-hooks")
    done = box.hook("install")
    assert done.returncode == 1, done.stdout + done.stderr
    assert hook.read_text(encoding="utf-8") == "#!/bin/sh\nexit 0\n"
    assert not (tracked / "pre-commit.pre-janitor").exists()
    assert not (box.data / "shield-hook-stub.py").exists()


def test_a_successful_chained_hook_still_reaches_the_shield(box: Box) -> None:
    """A chained hook that exits 0 does not short-circuit the shield: a staged secret is still refused."""
    box.init()
    old = box.hooks_dir() / "pre-commit"
    old.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    old.chmod(0o755)
    assert box.hook("install").returncode == 0
    _stage(box, "cfg.txt", "k = " + TOKEN + "\n")
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0 and "cfg.txt:1  [github-token]" in _out(blocked), _out(blocked)
    assert box.commits() == before

# -- refusal pointers, UBS file list, UBS timeout and kill (janitor#394, #395, #405, #412, #432) --------


def _fake_ubs(box: Box) -> Path:
    """A `ubs` that records its arguments and passes, put in front of the hook PATH; returns the argument log."""
    tools = box.base / "fake-tools"
    tools.mkdir()
    log = box.base / "ubs-args.log"
    ubs = tools / "ubs"
    ubs.write_text(f'#!/bin/sh\necho "$*" >> "{log}"\n', encoding="utf-8")
    ubs.chmod(0o755)
    box.extra_env[NO_PATH_PREFIX] = str(tools)
    return log


def _load_shield_hook(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """scripts/shield_hook.py as a module; it imports arm_prepare from its own folder, which a child run gets as sys.path[0]."""
    monkeypatch.syspath_prepend(str(HOOK_SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("shield_hook_under_test", HOOK_SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_an_extensionless_shell_script_is_handed_to_ubs(box: Box) -> None:
    """janitor#432: a shebang script with no extension reaches UBS; an extensionless text file does not."""
    box.init()
    assert box.hook("install").returncode == 0
    log = _fake_ubs(box)
    (box.repo / "bin").mkdir()
    _stage(box, "bin/tool", "#!/usr/bin/env bash\necho hi\n")
    _stage(box, "bin/notes", "plain text that mentions sh\n")
    done = box.commit()
    assert done.returncode == 0, _out(done)
    args = log.read_text(encoding="utf-8")
    assert "--files bin/tool " in args and "bin/notes" not in args, args


@pytest.mark.parametrize(("exits", "committed", "runs"), [("2 0", True, 2), ("2 2", False, 2), ("2 1", False, 2), ("1 0", False, 1)])
def test_a_ubs_scan_that_could_not_complete_is_run_once_more(box: Box, exits: str, committed: bool, runs: int) -> None:
    """janitor#447: exit 2 (partial scan) gets one more run; a finding (exit 1) is final and a second exit 2 still refuses."""
    box.init()
    assert box.hook("install").returncode == 0
    log = _fake_ubs(box)
    ubs = box.base / "fake-tools" / "ubs"
    ubs.write_text(f'#!/bin/sh\necho run >> "{log}"\nset -- {exits}\n[ "$(grep -c run "{log}")" -eq 1 ] || shift\nexit "$1"\n', encoding="utf-8")
    _stage(box, "a.py", GOOD_PY)
    done = box.commit()
    assert (done.returncode == 0) is committed, _out(done)
    assert log.read_text(encoding="utf-8").count("run") == runs
    if not committed:
        finding = exits != "2 2"
        assert ("UBS reported critical findings" in _out(done)) is finding, _out(done)
        assert ("UBS could not complete its scan" in _out(done)) is not finding, _out(done)


@pytest.mark.parametrize("value", ["abc", "59", "3601"])
def test_a_bad_ubs_timeout_in_git_config_refuses_the_commit(box: Box, value: str) -> None:
    """janitor#405: a timeout that is not a whole number of seconds from 60 to 3600 refuses, naming the git config key."""
    box.init()
    assert box.hook("install").returncode == 0
    box.git(box.repo, "config", "janitor.precommitUbsTimeout", value)
    _stage(box, "notes.txt", "plain\n")
    before = box.commits()
    blocked = box.commit()
    assert blocked.returncode != 0, _out(blocked)
    assert "janitor.precommitUbsTimeout" in _out(blocked) and "is not a whole number of seconds" in _out(blocked), _out(blocked)
    # The refusal is raised, not returned: the hook must be named on that path too.
    assert "refused by the hook" in _out(blocked), _out(blocked)
    assert box.commits() == before


def test_the_configured_ubs_timeout_reaches_the_wait_and_the_refusal_names_the_files(box: Box, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """janitor#405: the git config value is the wait given to UBS (900 when unset); a timeout refuses, naming files and key.

    The UBS process is replaced: the shortest accepted limit is 60 s, too long to wait for in a test.
    """
    box.init()
    _fake_ubs(box)  # only so that the PATH lookup finds a ubs
    for key, value in box.env().items():
        if key in ("HOME", "PATH", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", NO_PATH_PREFIX):
            monkeypatch.setenv(key, value)
    hook = _load_shield_hook(monkeypatch)
    waits: list[float | None] = []

    class SlowUbs:
        returncode = 0

        def __init__(self, argv: list[str], **kwargs: object) -> None:
            pass

        def communicate(self, timeout: float | None = None) -> tuple[str, None]:
            waits.append(timeout)
            if len(waits) == 1:
                raise subprocess.TimeoutExpired("ubs", timeout or 0)
            return "", None

    fake = SimpleNamespace(
        Popen=SlowUbs, run=subprocess.run, PIPE=subprocess.PIPE, STDOUT=subprocess.STDOUT,
        TimeoutExpired=subprocess.TimeoutExpired, SubprocessError=subprocess.SubprocessError,
    )
    monkeypatch.setattr(hook, "subprocess", fake)
    monkeypatch.setattr(hook, "_kill_tree", lambda proc: None)
    (box.repo / "a.py").write_text(GOOD_PY, encoding="utf-8")
    box.git(box.repo, "config", "janitor.precommitUbsTimeout", "1200")
    assert hook._ubs_scan(box.repo, [("0" * 40, "a.py")]) == 1
    assert waits == [1200, hook.KILL_WAIT_S]
    err = capsys.readouterr().err
    assert "did not finish in 1200s on: a.py" in err and "git config janitor.precommitUbsTimeout" in err, err
    box.git(box.repo, "config", "--unset", "janitor.precommitUbsTimeout")
    waits.clear()
    assert hook._ubs_scan(box.repo, [("0" * 40, "a.py")]) == 1
    assert waits[0] == 900


# "kill" lets the cleanup signal the grandchild by its recorded PID even after it was re-parented.
@pytest.mark.real_subprocess("ps", "kill", os.path.basename(sys.executable))
def test_the_timeout_kill_reaches_a_child_in_its_own_process_group(monkeypatch: pytest.MonkeyPatch) -> None:
    """janitor#412: a grandchild that left the process group (as under `timeout`) is killed with the rest."""
    hook = _load_shield_hook(monkeypatch)
    child = (
        "import subprocess, sys, time\n"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], start_new_session=True, stdout=subprocess.DEVNULL)\n"
        "print(p.pid, flush=True)\n"
        "time.sleep(120)\n"
    )
    proc = subprocess.Popen([sys.executable, "-c", child], stdout=subprocess.PIPE, text=True, start_new_session=True)
    assert proc.stdout is not None
    escaped = int(proc.stdout.readline())
    try:
        assert os.getpgid(escaped) != os.getpgid(proc.pid)
        hook._kill_tree(proc)
        proc.communicate(timeout=60)
        deadline = time.monotonic() + 60
        while _alive(escaped):
            assert time.monotonic() < deadline, f"the grandchild {escaped} survived the kill"
            time.sleep(0.1)
    finally:
        if _alive(escaped):
            os.kill(escaped, signal.SIGKILL)
        proc.kill()
        proc.communicate()


def test_a_git_killed_during_the_secret_scan_never_starts_ubs(box: Box) -> None:
    """janitor#438: a commit whose git died before UBS was reached must not start UBS, and the hook refuses."""
    box.init()
    assert box.hook("install").returncode == 0
    ubs_log = _fake_ubs(box)
    started, go, hook_log = box.base / "scan-started", box.base / "scan-go", box.base / "commit.log"
    # A bun that holds the secret scan until git is dead, then runs the real one. Its wait is bounded, so it cannot linger for ever.
    bun = box.base / "fake-tools" / "bun"
    bun.write_text(
        f'#!/bin/sh\ntouch "{started}"\nn=0\nwhile [ ! -f "{go}" ] && [ $n -lt 1800 ]; do sleep 0.1; n=$((n+1)); done\nexec "{tr.resolve_bun()}" "$@"\n',
        encoding="utf-8",
    )
    bun.chmod(0o755)
    _stage(box, "a.py", GOOD_PY)
    before = box.commits()
    with hook_log.open("w", encoding="utf-8") as out:
        git = subprocess.Popen([exe("git"), "-C", str(box.repo), "commit", "-q", "-m", "c"], env=box.env(), stdout=out, stderr=out, start_new_session=True)
    try:
        deadline = time.monotonic() + TIMEOUT_S
        while not started.exists():
            assert time.monotonic() < deadline, hook_log.read_text(encoding="utf-8")
            time.sleep(0.1)
        git.kill()
        git.wait()  # reaped: a zombie still answers as alive
        go.touch()
        deadline = time.monotonic() + TIMEOUT_S
        # The hook was re-parented, so nothing can wait for it: it is done when it names itself, or it has already reached UBS.
        while "refused by the hook" not in hook_log.read_text(encoding="utf-8") and not ubs_log.exists():
            assert time.monotonic() < deadline, hook_log.read_text(encoding="utf-8")
            time.sleep(0.1)
        assert not ubs_log.exists(), "UBS was started for a commit whose git was already gone"
        assert "the git that started the hook is gone" in hook_log.read_text(encoding="utf-8")
        assert box.commits() == before
    finally:
        go.touch()
        # Only the process group of the git this test started.
        with contextlib.suppress(OSError):
            os.killpg(git.pid, signal.SIGKILL)
        git.wait()


def test_a_global_hooks_folder_is_announced_and_a_refusal_names_the_hook(box: Box) -> None:
    """janitor#395: ensure says the folder comes from the global core.hooksPath; a refused commit names the hook and repo."""
    box.init()
    _fake_ubs(box)
    box.git(box.repo, "config", "--global", "core.hooksPath", str(box.base / "global-hooks"))
    done = box.hook("ensure")
    assert done.returncode == 0, _out(done)
    assert "comes from the global core.hooksPath" in done.stderr, _out(done)
    _stage(box, "cfg.txt", "k = " + TOKEN + "\n")
    blocked = box.commit()
    assert blocked.returncode != 0, _out(blocked)
    assert f"refused by the hook {box.hooks_dir() / 'pre-commit'} in repository {box.repo}" in _out(blocked), _out(blocked)


def test_a_hooks_folder_inside_the_work_tree_warns_until_it_is_ignored(box: Box) -> None:
    """janitor#394, #411: the hook holds an absolute home path, so an in-tree untracked folder gets a do-not-commit warning."""
    box.init()
    default = box.hook("install")
    assert default.returncode == 0 and "do not commit" not in default.stderr, _out(default)
    box.git(box.repo, "config", "core.hooksPath", str(box.repo / "my-hooks"))
    in_tree = box.hook("install")
    assert in_tree.returncode == 0 and "do not commit it" in in_tree.stderr, _out(in_tree)
    with (box.repo / ".git" / "info" / "exclude").open("a", encoding="utf-8") as exclude:
        exclude.write("my-hooks/\n")
    ignored = box.hook("install")
    assert ignored.returncode == 0 and "do not commit" not in ignored.stderr, _out(ignored)


# -- the second hook: commits git runs no pre-commit for (janitor#470, TRDD-DZCFY7X3) ------------


def _counted_bun(box: Box) -> Path:
    """Put a bun in front that logs each start of the secret scanner and then runs the real one; return the log."""
    log = box.base / "scans.log"
    folder = box.base / "counted"
    folder.mkdir()
    wrapper = folder / "bun"
    wrapper.write_text(f'#!/bin/sh\ncase "$*" in *scan.ts*) echo scan >> "{log}";; esac\nexec "{box.bun_dir}/bun" "$@"\n', encoding="utf-8")
    wrapper.chmod(0o755)
    box.extra_env[NO_PATH_PREFIX] = str(folder)
    return log


def _scans(log: Path) -> int:
    """How often the secret scanner has started so far."""
    return len(log.read_text(encoding="utf-8").splitlines()) if log.exists() else 0


def _two_branches(box: Box, *, published: bool) -> str:
    """main and side with one commit each, the one on side holding TOKEN and made before the gate; return the branch main sits on."""
    box.init()
    main = box.git(box.repo, "branch", "--show-current").stdout.strip()
    box.git(box.repo, "switch", "-q", "-c", "side")
    _stage(box, "side.txt", "k = " + TOKEN + "\n")
    box.git(box.repo, "commit", "-q", "-m", "side")
    if published:
        box.git(box.repo, "update-ref", "refs/remotes/origin/side", "HEAD")
    box.git(box.repo, "switch", "-q", main)
    _stage(box, "main.txt", "main\n")
    box.git(box.repo, "commit", "-q", "-m", "main")
    done = box.hook("install")
    assert done.returncode == 0, done.stderr
    return main


def test_a_merge_that_brings_in_an_unpublished_secret_is_refused_and_can_be_finished(box: Box) -> None:
    """Git runs no pre-commit for it. The merge stays open, and goes through once the secret is out of the file."""
    _two_branches(box, published=False)
    before = box.commits()
    refused = box.git(box.repo, "merge", "--no-edit", "side", check=False)
    assert refused.returncode != 0 and "side.txt:1  [github-token]" in _out(refused), _out(refused)
    assert TOKEN not in _out(refused)
    assert "prepare-commit-msg in repository" in _out(refused) and "the merge is still open" in _out(refused)
    assert box.commits() == before
    _stage(box, "side.txt", "nothing secret\n")
    done = box.commit("merge side")
    assert done.returncode == 0, _out(done)
    assert len(box.git(box.repo, "rev-list", "--parents", "-1", "HEAD").stdout.split()) == 3  # a real merge commit


@pytest.mark.parametrize("command", [("merge", "--no-edit", "side"), ("cherry-pick", "side")], ids=["merge", "cherry-pick"])
def test_a_line_that_a_published_commit_already_holds_goes_through(box: Box, command: tuple[str, ...]) -> None:
    """Refusing it would hide nothing (janitor#430): the line is public already."""
    _two_branches(box, published=True)
    done = box.git(box.repo, *command, check=False)
    assert done.returncode == 0, _out(done)
    assert (box.repo / "side.txt").exists()


def test_a_cherry_pick_and_a_no_verify_commit_with_a_secret_are_refused(box: Box) -> None:
    """Git runs no pre-commit for either of them."""
    _two_branches(box, published=False)
    before = box.commits()
    picked = box.git(box.repo, "cherry-pick", "side", check=False)
    assert picked.returncode != 0 and "side.txt:1  [github-token]" in _out(picked), _out(picked)
    box.git(box.repo, "cherry-pick", "--abort")
    _stage(box, "cfg.txt", "k = " + TOKEN + "\n")
    skipped = box.git(box.repo, "commit", "-q", "--no-verify", "-m", "c", check=False)
    assert skipped.returncode != 0 and "cfg.txt:1  [github-token]" in _out(skipped), _out(skipped)
    assert box.commits() == before


def test_each_commit_is_scanned_once_and_changed_content_is_scanned_again(box: Box) -> None:
    """The second hook skips only the exact content the pre-commit of the same commit has seen."""
    log = _counted_bun(box)
    box.init()
    assert box.hook("install").returncode == 0
    _stage(box, "a.txt", "one\n")
    assert box.commit().returncode == 0
    assert _scans(log) == 1
    _stage(box, "a.txt", "two\n")
    assert box.git(box.repo, "commit", "-q", "--no-verify", "-m", "c", check=False).returncode == 0
    assert _scans(log) == 2
    # A note about other content must not open the gate: same file, same HEAD, a secret staged after the note was written.
    _stage(box, "b.txt", "fine\n")
    hook = box.hooks_dir() / "pre-commit"
    assert subprocess.run([str(hook)], cwd=box.repo, env=box.env(), capture_output=True, text=True, timeout=TIMEOUT_S, check=False).returncode == 0
    _stage(box, "b.txt", "k = " + TOKEN + "\n")
    refused = box.git(box.repo, "commit", "-q", "--no-verify", "-m", "c", check=False)
    assert refused.returncode != 0 and "b.txt:1  [github-token]" in _out(refused)


def test_a_deleted_allow_list_is_not_covered_by_the_note_of_the_scan_before(box: Box) -> None:
    """The allow-list is part of what the scan depends on: content that passed with it is scanned again once it is staged away."""
    box.init()
    assert box.hook("install").returncode == 0
    _stage(box, "cfg.txt", "k = " + TOKEN + "\n")
    entry = _allow_entry(box)
    box.git(box.repo, "reset", "-q")
    _stage(box, ".janitor-secret-allow", entry)
    assert box.commit("allow").returncode == 0
    box.git(box.repo, "add", "cfg.txt")
    hook = box.hooks_dir() / "pre-commit"
    passed = subprocess.run([str(hook)], cwd=box.repo, env=box.env(), capture_output=True, text=True, timeout=TIMEOUT_S, check=False)
    assert passed.returncode == 0, _out(passed)
    box.git(box.repo, "rm", "-q", "--cached", ".janitor-secret-allow")
    refused = box.git(box.repo, "commit", "-q", "--no-verify", "-m", "c", check=False)
    assert refused.returncode != 0 and "cfg.txt:1  [github-token]" in _out(refused), _out(refused)


def test_a_prepare_commit_msg_of_the_project_still_runs_with_its_arguments_and_comes_back(box: Box) -> None:
    """It runs first, gets what git passes, its exit code counts, and uninstall puts it back byte for byte."""
    box.init()
    log = box.base / "args.log"
    original = f'#!/bin/sh\necho "$# $2" >> "{log}"\nexit 0\n'.encode() + b"# odd bytes \xff and no final newline"
    own = box.hooks_dir() / "prepare-commit-msg"
    own.write_bytes(original)
    own.chmod(0o750)
    assert box.hook("install").returncode == 0
    _stage(box, "a.txt", "one\n")
    assert box.commit().returncode == 0
    assert log.read_text(encoding="utf-8") == "2 message\n"
    saved = box.hooks_dir() / "prepare-commit-msg.pre-janitor"
    saved.write_text("#!/bin/sh\necho project-says-no >&2\nexit 7\n", encoding="utf-8")
    _stage(box, "b.txt", "two\n")
    refused = box.commit()
    assert refused.returncode != 0 and "project-says-no" in _out(refused)
    saved.write_bytes(original)
    assert box.hook("uninstall").returncode == 0
    assert own.read_bytes() == original and stat.S_IMODE(own.stat().st_mode) == 0o750
    assert not saved.exists() and not (box.hooks_dir() / "pre-commit").exists()


@needs_ubs
def test_an_older_installation_is_incomplete_still_protects_and_is_completed_by_ensure(box: Box) -> None:
    """It has the pre-commit only. Until ensure adds the second hook, plain commits must stay scanned."""
    box.init()
    assert box.hook("ensure").returncode == 0
    second = box.hooks_dir() / "prepare-commit-msg"
    first_text = (box.hooks_dir() / "pre-commit").read_bytes()
    second.unlink()
    status = box.hook("status").stdout
    assert "gate-state=incomplete" in status and "installed=no" in status, status
    _stage(box, "cfg.txt", "k = " + TOKEN + "\n")
    refused = box.commit()
    assert refused.returncode != 0 and "cfg.txt:1  [github-token]" in _out(refused)
    done = box.hook("ensure")
    assert done.returncode == 0 and done.stdout.startswith("installed: "), _out(done)
    assert "gate-state=managed" in box.hook("status").stdout
    assert second.exists() and (box.hooks_dir() / "pre-commit").read_bytes() == first_text
    assert not (box.hooks_dir() / "pre-commit.pre-janitor").exists()


def test_a_second_hook_that_cannot_be_chained_leaves_both_untouched(box: Box) -> None:
    """Both hooks are judged before the first one is written."""
    box.init()
    real = box.base / "real-hook"
    real.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (box.hooks_dir() / "prepare-commit-msg").symlink_to(real)
    refused = box.hook("install")
    assert refused.returncode == 1 and "symlink" in refused.stderr
    assert not (box.hooks_dir() / "pre-commit").exists()
