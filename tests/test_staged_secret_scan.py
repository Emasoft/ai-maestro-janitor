"""Real-git, real-bun tests of the commit-time secret scan (TRDD-FNPDFZWU increment 1).

scripts/lib/staged_secret_scan.py scans what a commit would contain (the index, or the commit message)
with the shield scanner. Every test runs the real script, the real scan.ts under real bun and real git
in tmp_path; nothing is mocked. Fake credentials are built at call time by `_fake_secrets.secret` from
fragmented prefixes, so no secret-shaped literal sits in this file (tests/test_secret_fixture_hygiene.py).
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from _fake_secrets import secret
from exe_path import exe

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import publish  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts" / "lib"))
import staged_secret_scan as scanner  # noqa: E402

SCRIPT = REPO / "scripts" / "lib" / "staged_secret_scan.py"
KIND = "github-token"
FAKE = secret("gh" + "p_", "fnpdfzwu-a", 36)
FAKE2 = secret("gh" + "p_", "fnpdfzwu-b", 36)
DATA_REL = Path(".claude") / "plugins" / "data" / "ai-maestro-janitor-ai-maestro-plugins"
# The suite denies every real binary by default (tests/sandbox_guard.py); this file runs the real git, bun and python.
pytestmark = pytest.mark.real_subprocess("git", "bun", os.path.basename(sys.executable))


def _env(home: Path, tmp: Path) -> dict[str, str]:
    """Environment of a hook run: a private HOME (the DATA dir decides active/inert), a private TMPDIR, no inherited GIT_* repo vars."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["HOME"] = str(home)
    env["TMPDIR"] = str(tmp)
    # Use only fixture Git config so host hook settings cannot reach these repositories.
    env["GIT_CONFIG_GLOBAL"] = str(home / ".gitconfig")
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    return env


class Box:
    """One scratch repo plus the private HOME and TMPDIR a scan runs under."""

    def __init__(self, root: Path) -> None:
        self.fakehome = root / "home"
        self.tmp = root / "scantmp"
        self.repo = root / "repo"
        self.hooks = root / "hooks"
        for d in (self.fakehome, self.tmp, self.repo, self.hooks):
            d.mkdir()
        (self.fakehome / DATA_REL).mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test" + "@" + "users.noreply.github.com")
        self.git("config", "commit.gpgsign", "false")

    def git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run([exe("git"), *args], cwd=self.repo, env=_env(self.fakehome, self.tmp), capture_output=True, text=True, check=check)

    def write(self, rel: str, text: str) -> None:
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def stage(self, rel: str, text: str) -> None:
        self.write(rel, text)
        self.git("add", rel)

    def scan(self, *args: str, script: Path = SCRIPT) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(script), *args], cwd=self.repo, env=_env(self.fakehome, self.tmp), capture_output=True, text=True, check=False)

    def install_hook(self, name: str, tail: str = "") -> None:
        hook = self.hooks / name
        hook.write_text(f"#!/bin/sh\nexec {sys.executable} {SCRIPT} {tail}\n", encoding="utf-8")
        hook.chmod(0o755)
        self.git("config", "core.hooksPath", str(self.hooks))

    def commits(self) -> int:
        r = self.git("rev-list", "--count", "HEAD", check=False)
        return int(r.stdout.strip()) if r.returncode == 0 else 0


@pytest.fixture
def box(tmp_path: Path) -> Box:
    return Box(tmp_path)


def _no_value(out: str) -> None:
    assert FAKE not in out and FAKE[-10:] not in out and FAKE2 not in out


def test_new_secret_staged_blocks_with_file_line_kind_and_no_value(box: Box) -> None:
    """A new secret line in the index exits 1 naming path, line and kind, never the value, and leaves no temp dir."""
    box.stage("notes/a.md", f"line one\ntoken = {FAKE}\nline three\n")
    r = box.scan()
    out = r.stdout + r.stderr
    assert r.returncode == 1, out
    assert "notes/a.md:2" in out and KIND in out
    _no_value(out)
    assert list(box.tmp.iterdir()) == []


def test_a_hit_with_no_line_because_of_the_time_limit_is_an_unfinished_scan_that_still_blocks(
    box: Box, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """janitor#458: a locate timeout exits 2 naming the file, never "secret in what this commit"; a blob: entry still clears it."""
    box.stage("base.txt", "base\n")
    box.git("commit", "-q", "-m", "base")
    box.stage("big.js", "generated bundle\n")
    marked = {"type": "finding", "path": "big.js", "line": None, "kind": KIND, "count": 1, "locate_timeout": True}
    monkeypatch.setattr(scanner, "_run_scanner", lambda tree, findings_file: [marked])
    monkeypatch.setenv("HOME", str(box.fakehome))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(box.fakehome / ".gitconfig"))
    monkeypatch.chdir(box.repo)

    assert scanner.main([]) == 2
    out = capsys.readouterr().out
    assert "could not finish" in out and "big.js" in out
    assert "secret in what this commit" not in out

    oid = box.git("rev-parse", ":big.js").stdout.strip()
    box.stage(".janitor-secret-allow", f"{KIND}\tbig.js\tblob:{oid}\treviewed fake\n")
    assert scanner.main([]) == 0


def test_clean_staged_file_passes(box: Box) -> None:
    """A staged file with no secret exits 0."""
    box.stage("a.md", "nothing here\n")
    r = box.scan()
    assert r.returncode == 0, r.stdout + r.stderr


def test_hidden_staged_file_is_scanned(box: Box) -> None:
    """A staged dotfile (.env) is scanned: the scan runs with --all."""
    box.stage(".env", f"A=1\nTOKEN={FAKE}\n")
    r = box.scan()
    assert r.returncode == 1 and ".env:2" in r.stdout + r.stderr


def test_same_line_already_at_head_passes_and_is_counted(box: Box) -> None:
    """A secret line already in the HEAD blob of the same path does not block; the pre-existing count is disclosed."""
    box.stage("fixture.txt", f"key = {FAKE}\n")
    box.git("commit", "-q", "-m", "seed")
    box.stage("fixture.txt", f"key = {FAKE}\nadded clean line\n")
    r = box.scan()
    out = r.stdout + r.stderr
    assert r.returncode == 0, out
    assert "pre-existing" in out
    _no_value(out)


def test_a_second_new_secret_next_to_an_old_one_blocks(box: Box) -> None:
    """Only the new line blocks: the old secret line is pre-existing, the added one is not."""
    box.stage("fixture.txt", f"key = {FAKE}\n")
    box.git("commit", "-q", "-m", "seed")
    box.stage("fixture.txt", f"key = {FAKE}\nother = {FAKE2}\n")
    r = box.scan()
    out = r.stdout + r.stderr
    assert r.returncode == 1 and "fixture.txt:2" in out and "fixture.txt:1" not in out
    _no_value(out)


def test_renamed_file_is_compared_with_its_source_blob(box: Box) -> None:
    """A pure rename keeps its secret line pre-existing: the baseline is the rename source at HEAD."""
    box.stage("old.txt", f"key = {FAKE}\nmore text to keep similarity high\nand more\n")
    box.git("commit", "-q", "-m", "seed")
    box.git("mv", "old.txt", "new.txt")
    r = box.scan()
    assert r.returncode == 0, r.stdout + r.stderr


def test_commit_dash_a_is_blocked_by_the_real_hook(box: Box) -> None:
    """`git commit -a` builds its index inside git; the prepare-commit-msg hook still sees it and blocks the commit."""
    box.stage("a.md", "clean\n")
    box.git("commit", "-q", "-m", "seed")
    box.install_hook("prepare-commit-msg")
    box.write("a.md", f"clean\nkey = {FAKE}\n")
    r = box.git("commit", "-a", "-q", "-m", "add", check=False)
    out = r.stdout + r.stderr
    assert r.returncode != 0 and "a.md:2" in out, out
    assert box.commits() == 1
    _no_value(out)


def test_pathspec_commit_is_blocked_by_the_real_hook(box: Box) -> None:
    """`git commit <path>` builds a temporary index from the working file; prepare-commit-msg judges that index."""
    box.stage("a.md", "clean\n")
    box.stage("b.md", "clean\n")
    box.git("commit", "-q", "-m", "seed")
    box.install_hook("prepare-commit-msg")
    box.write("a.md", f"clean\nkey = {FAKE}\n")
    r = box.git("commit", "-q", "-m", "add", "a.md", check=False)
    out = r.stdout + r.stderr
    assert r.returncode != 0 and "a.md:2" in out, out
    assert box.commits() == 1
    _no_value(out)


def test_partly_staged_file_is_judged_by_the_index_both_ways(box: Box) -> None:
    """The scan reads the staged blob: a secret staged then removed from the working file blocks; one only in the working file passes."""
    box.stage("a.md", f"key = {FAKE}\n")
    box.write("a.md", "clean now\n")
    assert box.scan().returncode == 1
    box.stage("b.md", "clean staged\n")
    box.write("b.md", f"clean staged\nkey = {FAKE}\n")
    box.git("reset", "-q", "a.md")
    assert box.scan().returncode == 0


def test_secret_only_in_the_commit_message_blocks(box: Box) -> None:
    """--message-file: any finding blocks (the message has no baseline) and the value is not printed; a clean message passes."""
    msg = box.repo / "msg.txt"
    msg.write_text(f"fix: rotate {FAKE}\n", encoding="utf-8")
    r = box.scan("--message-file", str(msg))
    out = r.stdout + r.stderr
    assert r.returncode == 1 and KIND in out and "commit message:1" in out, out
    _no_value(out)
    msg.write_text("fix: rotate the token\n", encoding="utf-8")
    assert box.scan("--message-file", str(msg)).returncode == 0
    assert list(box.tmp.iterdir()) == []


def test_secret_in_the_message_is_blocked_by_the_real_commit_msg_hook(box: Box) -> None:
    """A commit whose message holds a secret is refused by commit-msg, so it never reaches the changelog."""
    box.install_hook("commit-msg", tail='--message-file "$1"')
    box.stage("a.md", "clean\n")
    r = box.git("commit", "-q", "-m", f"add {FAKE}", check=False)
    out = r.stdout + r.stderr
    assert r.returncode != 0 and box.commits() == 0, out
    assert "commit message:1" in out and KIND in out, out
    _no_value(out)

def test_merge_that_brings_a_new_secret_is_blocked_by_the_real_hook(box: Box) -> None:
    """`git merge --no-ff` runs prepare-commit-msg, not pre-commit; a side branch that adds a secret is refused."""
    box.stage("a.md", "clean\n")
    box.git("commit", "-q", "-m", "seed")
    box.git("checkout", "-q", "-b", "side")
    box.stage("side.md", f"key = {FAKE}\n")
    box.git("commit", "-q", "-m", "side")
    box.git("checkout", "-q", "main")
    box.stage("main.md", "clean main\n")
    box.git("commit", "-q", "-m", "main work")
    box.install_hook("prepare-commit-msg")
    before = box.commits()
    r = box.git("merge", "--no-ff", "-m", "merge side", "side", check=False)
    out = r.stdout + r.stderr
    assert r.returncode != 0 and "side.md:1" in out, out
    assert box.commits() == before
    _no_value(out)


def _side_branch_with(box: Box, rel: str, text: str) -> str:
    """Commit `rel` on a side branch off a seeded main, return to main, and return the side commit sha."""
    box.stage("a.md", "clean\n")
    box.git("commit", "-q", "-m", "seed")
    box.git("checkout", "-q", "-b", "side")
    box.stage(rel, text)
    box.git("commit", "-q", "-m", "side")
    sha = box.git("rev-parse", "HEAD").stdout.strip()
    box.git("checkout", "-q", "main")
    return sha


def test_cherry_pick_of_a_commit_with_a_new_secret_is_refused(box: Box) -> None:
    """`git cherry-pick` runs only prepare-commit-msg; picking a commit that adds a secret is refused and the value is not printed."""
    sha = _side_branch_with(box, "side.md", f"key = {FAKE}\n")
    box.install_hook("prepare-commit-msg")
    before = box.commits()
    r = box.git("cherry-pick", sha, check=False)
    out = r.stdout + r.stderr
    assert r.returncode != 0 and "side.md:1" in out, out
    assert box.commits() == before
    _no_value(out)


def test_commit_no_verify_with_a_new_secret_is_refused(box: Box) -> None:
    """`git commit --no-verify` skips pre-commit but not prepare-commit-msg, so a new secret is still refused."""
    box.stage("a.md", "clean\n")
    box.git("commit", "-q", "-m", "seed")
    box.install_hook("prepare-commit-msg")
    box.stage("b.md", f"key = {FAKE}\n")
    r = box.git("commit", "--no-verify", "-q", "-m", "add", check=False)
    out = r.stdout + r.stderr
    assert r.returncode != 0 and "b.md:1" in out, out
    assert box.commits() == 1
    _no_value(out)


def test_clean_cherry_pick_succeeds(box: Box) -> None:
    """A cherry-pick of a commit with no secret passes the prepare-commit-msg scan and creates the commit."""
    sha = _side_branch_with(box, "side.md", "clean side\n")
    box.install_hook("prepare-commit-msg")
    before = box.commits()
    r = box.git("cherry-pick", sha, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert box.commits() == before + 1


def test_bunfig_preload_in_the_repo_does_not_run_and_does_not_disarm_the_scan(box: Box) -> None:
    """A bunfig.toml preload in the committing repo must not run: bun starts in the plugin folder (TRDD-6E2I17HN)."""
    marker = box.repo / "preload-ran.txt"
    box.write("pre.ts", f"await Bun.write({str(marker)!r}, \"ran\")\n")
    box.write("bunfig.toml", "preload = [\"./pre.ts\"]\n")
    box.stage("a.md", f"key = {FAKE}\n")
    r = box.scan()
    assert r.returncode == 1, r.stdout + r.stderr
    assert not marker.exists()


def test_inert_when_the_janitor_data_dir_is_absent(box: Box) -> None:
    """No DATA dir (plugin uninstalled): one inert line, exit 0, even with a secret staged."""
    shutil.rmtree(box.fakehome / ".claude")
    box.stage("a.md", f"key = {FAKE}\n")
    r = box.scan()
    assert r.returncode == 0 and "inert" in r.stdout + r.stderr


def test_inert_when_the_kill_switch_exists(box: Box) -> None:
    """The kill-switch flag stops the janitor machine-wide: the scan is inert."""
    flag = box.fakehome / ".claude" / "janitor-control" / "kill-switch.flag"
    flag.parent.mkdir(parents=True)
    flag.write_text("", encoding="utf-8")
    box.stage("a.md", f"key = {FAKE}\n")
    r = box.scan()
    assert r.returncode == 0 and "inert" in r.stdout + r.stderr


def test_scanner_missing_while_active_exits_2(box: Box, tmp_path: Path) -> None:
    """A plugin copy with no scripts/shield_scan: the scan cannot run, exits 2 and blocks."""
    lib = tmp_path / "plugin" / "scripts" / "lib"
    lib.mkdir(parents=True)
    for name in ("staged_secret_scan.py", "transcript_redact.py", "exe_path.py"):
        shutil.copy2(REPO / "scripts" / "lib" / name, lib / name)
    box.stage("a.md", "clean\n")
    r = box.scan(script=lib / "staged_secret_scan.py")
    assert r.returncode == 2 and "BLOCKED" in r.stdout + r.stderr, r.stdout + r.stderr

def _plugin_with_fake_scanner(tmp_path: Path, scan_ts: str) -> Path:
    """A plugin copy whose scan.ts is a fixture script run by the real bun, so the exit-code handling of the scan is exercised."""
    lib = tmp_path / "plugin" / "scripts" / "lib"
    lib.mkdir(parents=True)
    for name in ("staged_secret_scan.py", "transcript_redact.py", "exe_path.py"):
        shutil.copy2(REPO / "scripts" / "lib" / name, lib / name)
    shield = tmp_path / "plugin" / "scripts" / "shield_scan"
    shield.mkdir()
    (shield / "scan.ts").write_text(scan_ts, encoding="utf-8")
    return lib / "staged_secret_scan.py"


FAKE_OUT = "const out = process.argv[process.argv.indexOf(\"--out\") + 1]\n"


def test_incomplete_scan_exit_3_is_cannot_run_never_clean(box: Box, tmp_path: Path) -> None:
    """A scanner that exits 3 (a file skipped) makes the scan exit 2 and names the skipped path; it is never read as clean."""
    script = _plugin_with_fake_scanner(
        tmp_path,
        "import { writeFileSync } from \"node:fs\"\n" + FAKE_OUT
        + "writeFileSync(out, JSON.stringify({ type: \"skip\", path: \"big.bin\", reason: \"over-size\" }) + \"\\n\")\nprocess.exit(3)\n",
    )
    box.stage("a.md", "clean\n")
    r = box.scan(script=script)
    out = r.stdout + r.stderr
    assert r.returncode == 2 and "big.bin" in out, out


def test_scanner_exit_0_without_a_complete_summary_is_cannot_run(box: Box, tmp_path: Path) -> None:
    """Exit 0 with no summary record is not a clean scan: exit 2."""
    script = _plugin_with_fake_scanner(
        tmp_path,
        "import { writeFileSync } from \"node:fs\"\n" + FAKE_OUT + "writeFileSync(out, \"\")\nprocess.exit(0)\n",
    )
    box.stage("a.md", "clean\n")
    r = box.scan(script=script)
    assert r.returncode == 2 and "BLOCKED" in r.stdout + r.stderr


def test_shipped_hooks_are_wired() -> None:
    """pre-commit no longer runs the index scan; commit-msg passes the message file; prepare-commit-msg runs the index scan; all are executable."""
    pre = (REPO / "git-hooks" / "pre-commit").read_text(encoding="utf-8")
    run = "uv run python scripts/lib/"
    assert "staged_secret_scan.py" not in pre
    assert pre.index(run + "redact_staged_reports.py") < pre.index(run + "staged_privacy_scan.py")
    msg_hook = REPO / "git-hooks" / "commit-msg"
    assert os.access(msg_hook, os.X_OK)
    assert "staged_secret_scan.py --message-file" in msg_hook.read_text(encoding="utf-8")
    assert not (REPO / "git-hooks" / "pre-merge-commit").exists()
    index_hook = REPO / "git-hooks" / "prepare-commit-msg"
    assert os.access(index_hook, os.X_OK)
    assert "staged_secret_scan.py" in index_hook.read_text(encoding="utf-8")

def test_install_hook_installs_the_new_hooks(tmp_path: Path) -> None:
    """publish.install_hook copies commit-msg and prepare-commit-msg into .git/hooks, executable."""
    root = tmp_path / "plugin"
    (root / ".git").mkdir(parents=True)
    (root / "git-hooks").mkdir()
    for name in ("pre-push", "pre-commit", "commit-msg", "prepare-commit-msg"):
        shutil.copy2(REPO / "git-hooks" / name, root / "git-hooks" / name)
    assert publish.install_hook(root) == 0
    for name in ("commit-msg", "prepare-commit-msg"):
        assert os.access(root / ".git" / "hooks" / name, os.X_OK)


@pytest.mark.parametrize("marker", ["directory", "file", "dangling-symlink"])
def test_temp_base_inside_worktree_is_rejected_with_alias(tmp_path: Path, marker: str) -> None:
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    git_marker = checkout / ".git"
    if marker == "directory":
        git_marker.mkdir()
    elif marker == "file":
        git_marker.write_text("gitdir: elsewhere\\n", encoding="utf-8")
    else:
        git_marker.symlink_to(checkout / "missing-git-dir")
    alias = tmp_path / "checkout-alias"
    alias.symlink_to(checkout, target_is_directory=True)

    assert scanner._outside_worktree_dir(checkout) is None
    assert scanner._outside_worktree_dir(alias) is None


def test_outside_worktree_rejects_unreadable_ancestor_marker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Positive control first: a plain ancestor chain with no .git marker is accepted.
    clean = tmp_path / "clean" / "scratch"
    clean.mkdir(parents=True)
    assert scanner._outside_worktree_dir(clean) == clean.resolve()

    checkout = tmp_path / "checkout"
    base = checkout / "scratch"
    base.mkdir(parents=True)
    (checkout / ".git").mkdir()
    original_lstat = Path.lstat
    asked: list[Path] = []

    def denied_marker(path: Path) -> os.stat_result:
        asked.append(path)
        if path == checkout / ".git":
            raise PermissionError("synthetic marker denial")
        return original_lstat(path)

    monkeypatch.setattr(Path, "lstat", denied_marker)
    assert scanner._outside_worktree_dir(base) is None
    # Proves the PermissionError branch was reached, not a shortcut rejection.
    assert checkout / ".git" in asked


def test_temp_bases_use_environment_and_explicit_posix_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    configured = tmp_path / "configured"
    additional = tmp_path / "additional"
    monkeypatch.setenv("TMPDIR", str(configured))
    monkeypatch.setenv("TEMP", "")
    monkeypatch.setenv("TMP", str(additional))

    assert scanner._temp_bases() == [configured, additional, Path("/tmp"), Path("/var/tmp"), Path("/usr/tmp")]  # nosec B108 -- asserts the deliberate POSIX temp roots; nothing is created there


def test_scan_uses_safe_fallback_and_cleans_private_mirror(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / ".git").mkdir()
    alias = tmp_path / "checkout-alias"
    alias.symlink_to(checkout, target_is_directory=True)
    safe = tmp_path / "safe-temp"
    safe.mkdir()
    monkeypatch.setattr(scanner, "_temp_bases", lambda: [checkout, alias, safe])
    payload = b"synthetic staged bytes\\n"
    observed: list[Path] = []

    mirrored: list[Path] = []
    original_mirror = scanner._mirror

    def recording_mirror(tree: Path, rel: str, content: bytes) -> None:
        mirrored.append(tree / rel)
        original_mirror(tree, rel, content)

    def fake_scanner(tree: Path, findings_file: Path) -> list[dict[str, object]]:
        observed.append(tree.parent)
        assert tree.parent.parent == safe
        # The allocated scratch dir must be owner-only (mkdtemp default).
        assert stat.S_IMODE(os.stat(tree.parent).st_mode) == 0o700
        assert (tree / "small.txt").read_bytes() == payload
        return [{"type": "finding", "path": "small.txt", "line": 1, "kind": "synthetic"}]

    monkeypatch.setattr(scanner, "_mirror", recording_mirror)
    monkeypatch.setattr(scanner, "_run_scanner", fake_scanner)
    result = scanner._scan_tree({"small.txt": payload})

    assert result == [scanner.Finding("small.txt", 1, "synthetic")]
    assert len(observed) == 1
    assert not observed[0].exists()
    assert list(safe.iterdir()) == []
    # Every mirrored destination landed under the safe base, never inside the worktree.
    assert mirrored
    assert all(str(p).startswith(str(safe) + os.sep) for p in mirrored)
    assert not any(str(p).startswith(str(checkout)) for p in mirrored)


def test_only_unsafe_temp_bases_fail_before_mirroring_or_scanning(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / ".git").write_text("gitdir: elsewhere\\n", encoding="utf-8")
    alias = tmp_path / "checkout-alias"
    alias.symlink_to(checkout, target_is_directory=True)
    monkeypatch.setattr(scanner, "_temp_bases", lambda: [checkout, alias])

    def unexpected(*args: object, **kwargs: object) -> None:
        raise AssertionError("unsafe scratch failure must happen before copying or scanning")

    monkeypatch.setattr(scanner, "_mirror", unexpected)
    monkeypatch.setattr(scanner, "_run_scanner", unexpected)
    with pytest.raises(scanner.ScannerError, match="no safe temporary directory is available outside Git worktrees"):
        scanner._scan_tree({"small.txt": b"synthetic staged bytes\\n"})


def test_scratch_revets_each_base_before_allocating(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A base that stops being safe between the first vetting and allocation is skipped, not used."""
    safe = tmp_path / "safe-temp"
    safe.mkdir()
    resolved = safe.resolve()
    calls: list[Path] = []

    def flaky(directory: Path) -> Path | None:
        # WHY count calls: the first vetting accepts the base, the re-vet right before
        # allocation (with the same base) rejects it; without the re-vet mkdtemp would run.
        calls.append(directory)
        return resolved if len(calls) == 1 else None

    def forbidden_mkdtemp(*args: object, **kwargs: object) -> str:
        raise AssertionError("mkdtemp must not run once the base failed its re-vet")

    monkeypatch.setattr(scanner, "_temp_bases", lambda: [safe])
    monkeypatch.setattr(scanner, "_outside_worktree_dir", flaky)
    monkeypatch.setattr(scanner.tempfile, "mkdtemp", forbidden_mkdtemp)
    with pytest.raises(scanner.ScannerError, match="no safe temporary directory"):
        scanner._scratch_dir()
    assert calls == [safe, resolved]


def test_a_temp_base_below_a_linked_worktree_reached_by_an_alias_falls_back_and_leaves_the_checkout_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """TMPDIR names a symlink to a SUBFOLDER of a linked worktree (`.git` is a file): rejected, the scan runs in the safe base.

    WHY a subfolder and an alias (TRDD-U0CP02AS): the `.git` entry sits on an ANCESTOR of the canonical path, not on the
    path the environment names, so only a walk over the resolved ancestry finds it.
    """
    checkout = tmp_path / "linked-checkout"
    nested = checkout / "build" / "tmp"
    nested.mkdir(parents=True)
    (checkout / ".git").write_text("gitdir: /nonexistent/worktrees/x\n", encoding="utf-8")
    alias = tmp_path / "tmp-alias"
    alias.symlink_to(nested, target_is_directory=True)
    safe = tmp_path / "safe-temp"
    safe.mkdir()
    monkeypatch.setattr(scanner, "_temp_bases", lambda: [alias, safe])
    before = sorted(str(p.relative_to(checkout)) for p in checkout.rglob("*"))
    trees: list[Path] = []

    def fake_scanner(tree: Path, findings_file: Path) -> list[dict[str, object]]:
        trees.append(tree)
        assert (tree / "a.txt").read_bytes() == b"synthetic\n"
        return [{"type": "finding", "path": "a.txt", "line": 1, "kind": "synthetic"}]

    monkeypatch.setattr(scanner, "_run_scanner", fake_scanner)
    assert scanner._scan_tree({"a.txt": b"synthetic\n"}) == [scanner.Finding("a.txt", 1, "synthetic")]
    assert len(trees) == 1 and trees[0].parent.parent == safe.resolve()
    # Nothing was created in the checkout, and the private scratch dir is gone.
    assert sorted(str(p.relative_to(checkout)) for p in checkout.rglob("*")) == before
    assert list(safe.iterdir()) == []
