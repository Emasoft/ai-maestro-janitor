"""TRDD-MX696QSX step 2: the temp-sweep lib. Everything lives under tmp_path with roots passed
explicitly; the real /tmp, the real lsof and the real process table are never consulted.

Every guard test builds a fixture that WOULD be a tier A candidate without the guard, and
asserts the same fixture without the trigger IS listed (positive control), so a test cannot
pass vacuously and fails the moment its guard is removed.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import temp_sweep as ts

NOW = 2_000_000_000.0
OLD = NOW - 10 * 86400
YOUNG = NOW - 10
BUILD_IDLE = 3600
SCRATCH_IDLE = 7 * 86400
EMPTY = ts.OpenSnapshot(held_paths=frozenset())


def _set_tree_mtime(path: Path, stamp: float) -> None:
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        for name in (*dirnames, *filenames):
            child = os.path.join(dirpath, name)
            if not os.path.islink(child):
                os.utime(child, (stamp, stamp))
    os.utime(path, (stamp, stamp))


def _mk_build(root: Path, name: str, *, stamp: float = OLD, marker: bool = True) -> Path:
    d = root / name
    (d / "deps").mkdir(parents=True)
    (d / "deps" / "a.o").write_text("x")
    if marker:
        (d / "CACHEDIR.TAG").write_text(CARGO_TAG)
        (d / ".rustc_info.json").write_text("{}")
    _set_tree_mtime(d, stamp)
    return d


def _plan(
    temp: Sequence[Path] = (),
    dev: Sequence[Path] = (),
    snapshot: ts.OpenSnapshot | None = EMPTY,
    scratch_idle_s: int = SCRATCH_IDLE,
) -> ts.Plan:
    return ts.plan(
        temp_roots=[str(p) for p in temp],
        dev_roots=[str(p) for p in dev],
        now=NOW,
        build_idle_s=BUILD_IDLE,
        scratch_idle_s=scratch_idle_s,
        snapshot=snapshot,
    )


def _paths(p: ts.Plan) -> dict[str, ts.Candidate]:
    return {c.path: c for c in p.candidates}


def _skipped(p: ts.Plan) -> dict[str, str]:
    return dict(p.skipped)


def _root(tmp_path: Path) -> Path:
    r = tmp_path / "troot"
    r.mkdir()
    return r


# ---- classify ---------------------------------------------------------------------------

CARGO_TAG = (
    "Signature: 8a477f597d28d172789f06886806bc55\n"
    "# This file is a cache directory tag created by cargo.\n"
    "# For information about cache directory tags see https://bford.info/cachedir/\n"
)


def _mk_tagged(d: Path, *, rustc_info: bool = True) -> Path:
    d.mkdir(parents=True)
    (d / "CACHEDIR.TAG").write_text(CARGO_TAG)
    if rustc_info:
        (d / ".rustc_info.json").write_text("{}")
    return d


def test_classify_cargo_target(tmp_path: Path) -> None:
    tagged = _mk_tagged(tmp_path / "t1")
    assert ts.classify(str(tagged)) == "cargo-target"
    for profile in ("debug", "release"):
        by_layout = _mk_tagged(tmp_path / f"t4-{profile}", rustc_info=False)
        (by_layout / profile / ".fingerprint").mkdir(parents=True)
        assert ts.classify(str(by_layout)) == "cargo-target"
        prof = tmp_path / "t2" / profile
        (prof / ".fingerprint").mkdir(parents=True)
        assert ts.classify(str(prof)) == "cargo-target"
    other = tmp_path / "t3" / "other"
    (other / ".fingerprint").mkdir(parents=True)
    assert ts.classify(str(other)) is None


def test_classify_symlinked_cachedir_tag_is_not_cargo(tmp_path: Path) -> None:
    real = _mk_tagged(tmp_path / "real")
    assert ts.classify(str(real)) == "cargo-target"  # positive control
    d = tmp_path / "linked"
    d.mkdir()
    (d / ".rustc_info.json").write_text("{}")
    (d / "CACHEDIR.TAG").symlink_to(real / "CACHEDIR.TAG")
    assert ts.classify(str(d)) is None


def test_classify_cachedir_tag_not_a_regular_file_is_not_cargo(tmp_path: Path) -> None:
    d = tmp_path / "t"
    d.mkdir()
    (d / ".rustc_info.json").write_text("{}")
    (d / "CACHEDIR.TAG").mkdir()
    assert ts.classify(str(d)) is None
    (d / "CACHEDIR.TAG").rmdir()
    (d / "CACHEDIR.TAG").write_text(CARGO_TAG)  # positive control
    assert ts.classify(str(d)) == "cargo-target"


def test_classify_cachedir_tag_wrong_signature_is_not_cargo(tmp_path: Path) -> None:
    d = _mk_tagged(tmp_path / "t")
    (d / "CACHEDIR.TAG").write_text("\n" + CARGO_TAG)
    assert ts.classify(str(d)) is None
    (d / "CACHEDIR.TAG").write_text(CARGO_TAG)  # positive control
    assert ts.classify(str(d)) == "cargo-target"


def test_classify_cachedir_tag_without_cargo_layout_is_not_cargo(tmp_path: Path) -> None:
    # pytest and ruff write a CACHEDIR.TAG with the same signature into their own caches.
    d = _mk_tagged(tmp_path / ".pytest_cache", rustc_info=False)
    (d / "v" / "cache").mkdir(parents=True)
    (d / "debug").mkdir()  # a debug/ without .fingerprint is not cargo evidence
    assert ts.classify(str(d)) is None
    (d / ".rustc_info.json").write_text("{}")  # positive control
    assert ts.classify(str(d)) == "cargo-target"


def test_classify_symlinked_rustc_info_is_not_cargo(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere.json"
    elsewhere.write_text("{}")
    d = _mk_tagged(tmp_path / "t", rustc_info=False)
    (d / ".rustc_info.json").symlink_to(elsewhere)
    assert ts.classify(str(d)) is None
    (d / ".rustc_info.json").unlink()
    (d / ".rustc_info.json").write_text("{}")  # positive control
    assert ts.classify(str(d)) == "cargo-target"


def test_classify_symlinked_profile_or_fingerprint_is_not_cargo(tmp_path: Path) -> None:
    real = tmp_path / "real-debug"
    (real / ".fingerprint").mkdir(parents=True)
    linked_profile = _mk_tagged(tmp_path / "t1", rustc_info=False)
    (linked_profile / "debug").symlink_to(real)
    assert ts.classify(str(linked_profile)) is None
    linked_fp = _mk_tagged(tmp_path / "t2", rustc_info=False)
    (linked_fp / "release").mkdir()
    (linked_fp / "release" / ".fingerprint").symlink_to(real / ".fingerprint")
    assert ts.classify(str(linked_fp)) is None
    (linked_fp / "release" / ".fingerprint").unlink()
    (linked_fp / "release" / ".fingerprint").mkdir()  # positive control
    assert ts.classify(str(linked_fp)) == "cargo-target"


def test_classify_bare_profile_needs_real_fingerprint_dir(tmp_path: Path) -> None:
    # A bare debug/ or release/ (no CACHEDIR.TAG) is cargo-target only with a REAL .fingerprint dir.
    real_fp = tmp_path / "elsewhere" / ".fingerprint"
    real_fp.mkdir(parents=True)
    linked = tmp_path / "t1" / "debug"
    linked.mkdir(parents=True)
    (linked / ".fingerprint").symlink_to(real_fp)
    assert ts.classify(str(linked)) is None
    plain = tmp_path / "t2" / "release"
    plain.mkdir(parents=True)
    (plain / ".fingerprint").write_text("x")
    assert ts.classify(str(plain)) is None
    (plain / ".fingerprint").unlink()
    (plain / ".fingerprint").mkdir()  # positive control
    assert ts.classify(str(plain)) == "cargo-target"


GO_README = "This directory holds cached build artifacts from the Go build system.\n"


def test_classify_go_cache(tmp_path: Path) -> None:
    by_readme = tmp_path / "g1"
    by_readme.mkdir()
    (by_readme / "README").write_text(GO_README)
    assert ts.classify(str(by_readme)) == "go-cache"
    by_trim = tmp_path / "g2"
    by_trim.mkdir()
    (by_trim / "trim.txt").write_text("1")
    (by_trim / "00").mkdir()
    (by_trim / "ff").mkdir()
    assert ts.classify(str(by_trim)) == "go-cache"
    plain = tmp_path / "g3"
    plain.mkdir()
    (plain / "README").write_text("my project notes")
    assert ts.classify(str(plain)) is None


def test_classify_readme_naming_go_build_cache_is_not_go_cache(tmp_path: Path) -> None:
    d = tmp_path / "notes"
    d.mkdir()
    (d / "README").write_text("Notes about the Go build cache.")
    assert ts.classify(str(d)) is None
    (d / "README").write_text(GO_README)  # positive control
    assert ts.classify(str(d)) == "go-cache"


def test_classify_trim_txt_alone_is_not_go_cache(tmp_path: Path) -> None:
    d = tmp_path / "user-folder"
    d.mkdir()
    (d / "trim.txt").write_text("1")
    assert ts.classify(str(d)) is None
    (d / "00").mkdir()
    assert ts.classify(str(d)) is None


def test_classify_trim_txt_with_go_layout_is_go_cache(tmp_path: Path) -> None:
    d = tmp_path / "go-build"
    d.mkdir()
    (d / "trim.txt").write_text("1")
    (d / "00").mkdir()
    (d / "ff").mkdir()
    assert ts.classify(str(d)) == "go-cache"
    # A symlink named ff (to a real dir) is not Go's layout.
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / "trim.txt").write_text("1")
    (linked / "00").mkdir()
    (linked / "ff").symlink_to(d / "ff")
    assert ts.classify(str(linked)) is None


def test_classify_pytest_dir(tmp_path: Path) -> None:
    d = tmp_path / "pytest-of-someone"
    d.mkdir()
    assert ts.classify(str(d)) == "pytest"
    plain = tmp_path / "pytest-notes"
    plain.mkdir()
    assert ts.classify(str(plain)) is None


# ---- guards -----------------------------------------------------------------------------

def test_symlink_never_a_candidate(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    target = _mk_build(elsewhere, "real")
    root = _root(tmp_path)
    ok = _mk_build(root, "plain")
    (root / "link").symlink_to(target)
    p = _plan(temp=[root])
    assert str(ok) in _paths(p)  # positive control
    assert str(root / "link") not in _paths(p)
    assert _skipped(p)[str(root / "link")] == "symlink"


def test_foreign_uid_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    ok = _mk_build(root, "mine")
    foreign = _mk_build(root, "theirs")
    assert str(foreign) in _paths(_plan(temp=[root]))  # positive control, real owner
    real_lstat = os.lstat

    def fake_lstat(path: Any, *a: Any, **k: Any) -> Any:
        st = real_lstat(path, *a, **k)
        if str(path) == str(foreign):
            return SimpleNamespace(
                st_uid=os.getuid() + 1, st_mode=st.st_mode, st_mtime=st.st_mtime, st_size=st.st_size
            )
        return st

    monkeypatch.setattr(ts.os, "lstat", fake_lstat)
    p = _plan(temp=[root])
    assert str(ok) in _paths(p)
    assert str(foreign) not in _paths(p)
    assert _skipped(p)[str(foreign)] == "not owned by this user"


def test_never_names_skipped(tmp_path: Path) -> None:
    root = _root(tmp_path)
    ok = _mk_build(root, "build-ok")
    names = ("claude-501", "com.apple.x", "tmux-1", "launch-abc", ".X11-unix", "claude")
    for name in names:
        _mk_build(root, name)
    p = _plan(temp=[root])
    assert str(ok) in _paths(p)  # positive control
    for name in names:
        assert str(root / name) not in _paths(p), name
        assert _skipped(p)[str(root / name)] == "protected name"


def test_git_dir_is_never_tier_a(tmp_path: Path) -> None:
    root = _root(tmp_path)
    plain = _mk_build(root, "plain")
    with_git = _mk_build(root, "withgit")
    (with_git / "a" / "b").mkdir(parents=True)
    (with_git / "a" / "b" / ".git").write_text("gitdir: elsewhere")  # a FILE: existence is enough
    _set_tree_mtime(with_git, OLD)
    deep = _mk_build(root, "deepgit")
    (deep / "a" / "b" / "c" / "d").mkdir(parents=True)
    (deep / "a" / "b" / "c" / "d" / ".git").mkdir()  # depth 4: outside the guard, still tier A
    _set_tree_mtime(deep, OLD)
    p = _plan(temp=[root], scratch_idle_s=10)
    cands = _paths(p)
    assert cands[str(plain)].tier == "A"  # positive control
    assert cands[str(deep)].tier == "A"
    assert cands[str(with_git)].tier == "B"
    assert cands[str(with_git)].kind == "scratch"
    assert "A" not in {c.tier for c in p.candidates if c.path == str(with_git)}


def test_held_dir_skipped(tmp_path: Path) -> None:
    root = _root(tmp_path)
    held = _mk_build(root, "busy")
    free = _mk_build(root, "free")
    cwd_held = _mk_build(root, "cwd")
    assert str(held) in _paths(_plan(temp=[root], snapshot=EMPTY))  # positive control
    snap = ts.OpenSnapshot(frozenset({str(held / "deps" / "a.o"), str(cwd_held)}))
    p = _plan(temp=[root], snapshot=snap)
    assert str(free) in _paths(p)
    assert str(held) not in _paths(p)
    assert str(cwd_held) not in _paths(p)
    assert _skipped(p)[str(held)] == "held by a running process"


def test_held_guard_matches_symlinked_root(tmp_path: Path) -> None:
    # macOS: /tmp -> /private/tmp and lsof prints the resolved path.
    real = tmp_path / "real_tmp"
    real.mkdir()
    link = tmp_path / "link_tmp"
    link.symlink_to(real)
    _mk_build(real, "b1")
    resolved_hold = ts.OpenSnapshot(frozenset({str(real / "b1" / "deps" / "a.o")}))
    assert str(link / "b1") in _paths(_plan(temp=[link], snapshot=EMPTY))  # control; symlinked root allowed
    p = _plan(temp=[link], snapshot=resolved_hold)
    assert str(link / "b1") not in _paths(p)
    assert _skipped(p)[str(link / "b1")] == "held by a running process"


def test_young_dir_kept_old_dir_listed(tmp_path: Path) -> None:
    root = _root(tmp_path)
    old = _mk_build(root, "old", stamp=OLD)
    young = _mk_build(root, "young", stamp=YOUNG)
    # a file inside an otherwise old tree is what makes it young
    fresh = _mk_build(root, "fresh-inside", stamp=OLD)
    (fresh / "deps" / "a.o").touch()
    os.utime(fresh / "deps" / "a.o", (YOUNG, YOUNG))
    p = _plan(temp=[root])
    cands = _paths(p)
    assert cands[str(old)].tier == "A"
    assert cands[str(old)].kind == "cargo-target"
    assert cands[str(old)].idle_s >= BUILD_IDLE
    assert cands[str(old)].size_bytes > 0
    assert str(young) not in cands
    assert str(fresh) not in cands
    assert _skipped(p)[str(young)] == "not idle"


def test_snapshot_none_yields_no_tier_a(tmp_path: Path) -> None:
    root = _root(tmp_path)
    build = _mk_build(root, "build")
    scratch = root / "scratchy"
    scratch.mkdir()
    (scratch / "f").write_text("x")
    _set_tree_mtime(scratch, OLD)
    assert str(build) in _paths(_plan(temp=[root], snapshot=EMPTY))  # positive control
    p = _plan(temp=[root], snapshot=None)
    assert not [c for c in p.candidates if c.tier == "A"]
    assert _skipped(p)[str(build)] == "no open-file snapshot"
    assert _paths(p)[str(scratch)].tier == "B"  # tier B may still be listed


def test_walk_cap_means_not_idle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    big = _mk_build(root, "big")
    for i in range(5):
        (big / f"f{i}").write_text("x")
    _set_tree_mtime(big, OLD)
    assert str(big) in _paths(_plan(temp=[root]))  # positive control: all old, cap not hit
    monkeypatch.setattr(ts, "MAX_WALK_ENTRIES", 2)
    p = _plan(temp=[root])
    assert str(big) not in _paths(p)
    assert "walk cap" in _skipped(p)[str(big)]


def test_walk_time_cap_means_not_idle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    big = _mk_build(root, "big")
    assert str(big) in _paths(_plan(temp=[root]))
    monkeypatch.setattr(ts, "MAX_WALK_SECONDS", -1.0)
    p = _plan(temp=[root])
    assert str(big) not in _paths(p)
    assert "walk cap" in _skipped(p)[str(big)]


def test_root_must_be_absolute_and_not_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    good = tmp_path / "good"
    good.mkdir()
    build = _mk_build(good, "b")
    _mk_build(home, "homebuild")
    p = ts.plan(
        temp_roots=["relative/dir", "/", str(home), str(tmp_path / "missing"), str(good)],
        dev_roots=["also/relative"],
        now=NOW, build_idle_s=BUILD_IDLE, scratch_idle_s=SCRATCH_IDLE, snapshot=EMPTY,
    )
    assert list(_paths(p)) == [str(build)]
    sk = _skipped(p)
    assert sk["relative/dir"] == "root is not absolute"
    assert sk["/"] == "root is /"
    assert sk[str(home)] == "root is the home folder"
    assert sk[str(tmp_path / "missing")] == "root does not exist"
    assert sk["also/relative"] == "root is not absolute"


# ---- dev roots --------------------------------------------------------------------------

def _mk_dev_project(tmp_path: Path) -> Path:
    dev = tmp_path / "proj_dev"
    for rel in (
        "a/target/deps", "b/node_modules/pkg", "c/.venv/lib", "c/venv/lib", "d/__pycache__",
        "d/.pytest_cache", "e/.mypy_cache", "e/.ruff_cache", "f/target/inner/target",
        "keep/build", "keep/src", "keep/targets",
    ):
        (dev / rel).mkdir(parents=True)
        (dev / rel / "x.txt").write_text("x")
    (dev / "a" / "main.py").write_text("print()")
    (dev / "keep" / "src" / "lib.rs").write_text("fn main(){}")
    (dev / "readme.md").write_text("hi")
    _set_tree_mtime(dev, OLD)
    return dev


def test_dev_root_only_matches_rebuildable_names(tmp_path: Path) -> None:
    dev = _mk_dev_project(tmp_path)
    p = _plan(dev=[dev])
    got = {os.path.relpath(c.path, dev) for c in p.candidates}
    assert got == {
        "a/target", "b/node_modules", "c/.venv", "c/venv", "d/__pycache__", "d/.pytest_cache",
        "e/.mypy_cache", "e/.ruff_cache", "f/target",
    }  # f/target/inner/target is not descended into
    assert {c.tier for c in p.candidates} == {"A"}
    assert {c.kind for c in p.candidates} == {"dev-rebuildable"}


def test_dev_root_normal_files_untouched(tmp_path: Path) -> None:
    dev = _mk_dev_project(tmp_path)
    kwargs: dict[str, Any] = {
        "temp_roots": [], "dev_roots": [str(dev)], "now": NOW,
        "build_idle_s": BUILD_IDLE, "scratch_idle_s": SCRATCH_IDLE,
    }
    listed = [c.path for c in _plan(dev=[dev]).candidates]
    removed, failed, _freed = ts.apply(listed, approved_b=[], snapshot_fn=lambda _r: EMPTY, **kwargs)
    assert failed == []
    assert sorted(removed) == sorted(listed)
    for rel in ("a/main.py", "keep/src/lib.rs", "readme.md", "keep/build/x.txt", "keep/targets/x.txt"):
        assert (dev / rel).exists(), rel
    for c in listed:
        assert not os.path.exists(c)


def test_dev_root_symlinked_dir_not_followed(tmp_path: Path) -> None:
    dev = tmp_path / "p_dev"
    dev.mkdir()
    outside = tmp_path / "outside"
    (outside / "target").mkdir(parents=True)
    (dev / "ln").symlink_to(outside)
    (dev / "real" / "target").mkdir(parents=True)
    _set_tree_mtime(dev, OLD)
    got = {os.path.relpath(c.path, dev) for c in _plan(dev=[dev]).candidates}
    assert got == {"real/target"}


# ---- scratch (tier B) -------------------------------------------------------------------

def test_scratch_listed_when_idle_or_large(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    old = root / "old-scratch"
    young = root / "young-scratch"
    bigyoung = root / "big-young"
    for d in (old, young, bigyoung):
        d.mkdir()
        (d / "f").write_text("x" * 50)
    _set_tree_mtime(old, OLD)
    _set_tree_mtime(young, YOUNG)
    _set_tree_mtime(bigyoung, YOUNG)
    p = _plan(temp=[root])
    assert set(_paths(p)) == {str(old)}
    assert _paths(p)[str(old)].tier == "B"
    monkeypatch.setattr(ts, "_ONE_GIB", 40)
    p2 = _plan(temp=[root])
    assert set(_paths(p2)) == {str(old), str(young), str(bigyoung)}


def test_top_level_only_in_temp_root(tmp_path: Path) -> None:
    root = _root(tmp_path)
    wrapper = root / "wrapper"
    wrapper.mkdir()
    (wrapper / "tags").mkdir()
    nested = _mk_build(wrapper, "nested-build")
    _set_tree_mtime(wrapper, OLD)
    paths = set(_paths(_plan(temp=[root], scratch_idle_s=10)))
    assert str(nested) not in paths
    assert str(root) not in paths


# ---- lsof snapshot ----------------------------------------------------------------------

def _fake_run(
    monkeypatch: pytest.MonkeyPatch, *, stdout: str = "", returncode: int = 0, exc: Exception | None = None
) -> list[tuple[Any, dict[str, Any]]]:
    calls: list[tuple[Any, dict[str, Any]]] = []

    def fake(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, kwargs))
        if exc is not None:
            raise exc
        return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr="")

    monkeypatch.setattr(ts.subprocess, "run", fake)
    return calls


_LSOF_OUT = "\n".join(
    [
        "p123", "fcwd", "n/work/cache/a", "f3", "n/work/cache/b/c.txt", "f4", "n/work/other/x",
        "n/work/cachemore/y", "f5", "n*:8080", "n->0xabc", "n/usr/lib/z", "",
    ]
)


def test_lsof_parser_keeps_only_prefixed_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _fake_run(monkeypatch, stdout=_LSOF_OUT)
    snap = ts.snapshot_open_files(["/work/cache"], timeout_s=5.0)
    assert snap is not None
    assert snap.held_paths == frozenset({"/work/cache/a", "/work/cache/b/c.txt"})
    cmd, kwargs = calls[0]
    assert cmd == [ts.exe("lsof"), "-n", "-u", str(os.getuid()), "-Fn"]
    assert kwargs["timeout"] == 5.0
    assert kwargs["capture_output"] is True
    assert not kwargs.get("shell")


def test_lsof_prefix_matches_resolved_form(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    link.symlink_to(real)
    _fake_run(monkeypatch, stdout=f"p1\nn{real}/f\nn/other/g\n")
    snap = ts.snapshot_open_files([str(link)])
    assert snap is not None
    assert snap.held_paths == frozenset({f"{real}/f"})


def test_lsof_exit_one_partial_output_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    # ps exit 1 is still a failure (it always lists itself); only lsof gets the exit-1 allowance.
    _fake_probes(monkeypatch, lsof_out=_LSOF_OUT, lsof_rc=1, ps_out="sh\n")
    snap = ts.snapshot_open_files(["/work/cache"])
    assert snap is not None
    assert "/work/cache/a" in snap.held_paths


def test_lsof_failure_modes_return_none(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_run(monkeypatch, exc=subprocess.TimeoutExpired("lsof", 1))
    assert ts.snapshot_open_files(["/work"]) is None
    _fake_run(monkeypatch, exc=FileNotFoundError("lsof"))
    assert ts.snapshot_open_files(["/work"]) is None
    _fake_run(monkeypatch, stdout=_LSOF_OUT, returncode=2)
    assert ts.snapshot_open_files(["/work"]) is None
    # empty output would read as "nothing is held": unknown, never empty
    _fake_run(monkeypatch, stdout="", returncode=1)
    assert ts.snapshot_open_files(["/work"]) is None
    _fake_run(monkeypatch, stdout="", returncode=0)
    assert ts.snapshot_open_files(["/work"]) is None


def test_is_held_requires_path_boundary() -> None:
    snap = ts.OpenSnapshot(frozenset({"/a/b2/file"}))
    assert not ts.is_held("/a/b", snap)
    assert ts.is_held("/a/b2", snap)
    assert ts.is_held("/a/b2/file", snap)


# ---- ps argv / environment probe ----------------------------------------------------------

def _fake_probes(
    monkeypatch: pytest.MonkeyPatch,
    *,
    lsof_out: str = "p1\nn/elsewhere/f\n",
    lsof_rc: int = 0,
    ps_out: str = "",
    ps_rc: int = 0,
    ps_exc: Exception | None = None,
) -> list[Any]:
    """Fake lsof AND ps: unlike `_fake_run`, each probe gets its own answer."""
    calls: list[Any] = []

    def fake(cmd: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        if Path(cmd[0]).name == "ps":
            if ps_exc is not None:
                raise ps_exc
            return subprocess.CompletedProcess(cmd, ps_rc, stdout=ps_out, stderr="")
        return subprocess.CompletedProcess(cmd, lsof_rc, stdout=lsof_out, stderr="")

    monkeypatch.setattr(ts.subprocess, "run", fake)
    return calls


def test_dir_named_only_in_argv_is_held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    target = _mk_build(root, "x-target")
    assert str(target) in _paths(_plan(temp=[root]))  # positive control: free with no ps line
    calls = _fake_probes(monkeypatch, ps_out=f"/usr/bin/true\ncargo build --target-dir {target}\n")
    snap = ts.snapshot_open_files([str(root)])
    assert snap is not None
    assert snap.held_paths == frozenset()  # lsof saw nothing: only argv names the dir
    assert ts.is_held(str(target), snap)
    assert _skipped(_plan(temp=[root], snapshot=snap))[str(target)] == "held by a running process"
    assert calls[1] == [ts.exe("ps"), "-ww", "-E", "-u", str(os.getuid()), "-o", "command="]


def test_dir_named_only_in_environment_is_held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    target = _mk_build(root, "x-target")
    listed = _mk_build(root, "in-a-path-list")
    free = _mk_build(root, "free")
    _fake_probes(monkeypatch, ps_out=f"cargo build CARGO_TARGET_DIR={target} PATH=/usr/bin:{listed}:/bin\n")
    snap = ts.snapshot_open_files([str(root)])
    assert snap is not None
    assert ts.is_held(str(target), snap)
    assert ts.is_held(str(listed), snap)  # ended by ":" in a colon list
    assert not ts.is_held(str(free), snap)  # positive control
    skipped = _skipped(_plan(temp=[root], snapshot=snap))
    assert skipped[str(target)] == "held by a running process"
    assert str(free) in _paths(_plan(temp=[root], snapshot=snap))


def test_similar_prefix_sibling_is_not_held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    short = _mk_build(root, "x-target")
    longer = _mk_build(root, "x-target-2")
    _fake_probes(monkeypatch, ps_out=f"cargo build --target-dir {short}\n")
    snap = ts.snapshot_open_files([str(root)])
    assert snap is not None
    assert ts.is_held(str(short), snap)
    assert not ts.is_held(str(longer), snap)
    assert str(longer) in _paths(_plan(temp=[root], snapshot=snap))
    _fake_probes(monkeypatch, ps_out=f"cargo build --target-dir {longer}\n")
    snap = ts.snapshot_open_files([str(root)])
    assert snap is not None
    assert ts.is_held(str(longer), snap)
    assert not ts.is_held(str(short), snap)


def test_dir_with_space_named_in_argv_is_held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # ps lines are cut at whitespace, so the token is "<root>/my": it must still hold "my target".
    root = _root(tmp_path)
    target = _mk_build(root, "my target")
    _fake_probes(monkeypatch, ps_out=f"cargo build --target-dir {target}/release\n")
    snap = ts.snapshot_open_files([str(root)])
    assert snap is not None
    assert ts.is_held(str(target), snap)


def test_mixed_case_spelling_in_argv_is_held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The default macOS volume is case-insensitive: an upper-cased spelling names the same dir.
    root = _root(tmp_path)
    target = _mk_build(root, "x-target")
    sibling = _mk_build(root, "x-target-2")
    _fake_probes(monkeypatch, ps_out=f"cargo build --target-dir {str(target).upper()}\n")
    snap = ts.snapshot_open_files([str(root)])
    assert snap is not None
    assert ts.is_held(str(target), snap)
    assert not ts.is_held(str(sibling), snap)  # boundary still applies


# raises=AssertionError: a broken setup calls pytest.fail (not an AssertionError), so it reports
# as a real failure instead of passing as the expected one.
@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="known gap: relative path in argv/env with cwd = the root is not held"
)
def test_relative_target_dir_with_root_cwd_is_held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # `cd <root> && cargo build --target-dir x-target`: ps shows no absolute token, lsof shows only
    # the cwd <root>, a PARENT of the candidate, so is_held reads it free. Documents the gap.
    root = _root(tmp_path)
    target = _mk_build(root, "x-target")
    _fake_probes(monkeypatch, lsof_out=f"p1\nfcwd\nn{root}\n", ps_out="cargo build --target-dir x-target\n")
    snap = ts.snapshot_open_files([str(root)])
    if snap is None or snap.held_paths != frozenset({str(root)}) or snap.held_in_commands:
        pytest.fail(f"setup broken, not the documented gap: {snap!r}")
    assert ts.is_held(str(target), snap)

def test_ps_failure_modes_return_none(monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_probes(monkeypatch, lsof_out=_LSOF_OUT, ps_exc=subprocess.TimeoutExpired("ps", 1))
    assert ts.snapshot_open_files(["/work/cache"]) is None
    _fake_probes(monkeypatch, lsof_out=_LSOF_OUT, ps_exc=FileNotFoundError("ps"))
    assert ts.snapshot_open_files(["/work/cache"]) is None
    _fake_probes(monkeypatch, lsof_out=_LSOF_OUT, ps_out="cargo /work/cache/a\n", ps_rc=1)
    assert ts.snapshot_open_files(["/work/cache"]) is None
    _fake_probes(monkeypatch, lsof_out=_LSOF_OUT, ps_out="")
    assert ts.snapshot_open_files(["/work/cache"]) is None
    _fake_probes(monkeypatch, lsof_out=_LSOF_OUT, ps_out=" \n")
    assert ts.snapshot_open_files(["/work/cache"]) is None
    _fake_probes(monkeypatch, lsof_out=_LSOF_OUT, ps_out="sh\n")  # positive control
    assert ts.snapshot_open_files(["/work/cache"]) is not None


def test_ps_environment_text_is_never_kept(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    marker = "SECRETMARK123"
    root = _root(tmp_path)
    target = _mk_build(root, "x-target")
    line = f"cargo build API_TOKEN={marker} CARGO_TARGET_DIR={target} PASSWORD={marker}x\n"
    _fake_probes(monkeypatch, ps_out=line)
    snap = ts.snapshot_open_files([str(root)])
    assert snap is not None and ts.is_held(str(target), snap)
    assert snap.held_in_commands == frozenset({str(target)})
    assert marker not in repr(snap)
    assert marker not in repr(_plan(temp=[root], snapshot=snap))
    removed, failed, _ = _apply([target], root, ts.snapshot_open_files)
    assert removed == [] and failed and marker not in " ".join(failed)
    # a failing ps must not leak the env either: no exception escapes, no text is kept
    _fake_probes(monkeypatch, ps_exc=subprocess.TimeoutExpired(["ps"], 1, output=line))
    assert ts.snapshot_open_files([str(root)]) is None
    removed, failed, _ = _apply([target], root, ts.snapshot_open_files)
    assert removed == [] and failed and marker not in " ".join(failed)
    out = capsys.readouterr()
    assert marker not in out.out + out.err
    assert marker not in caplog.text
    assert target.exists()


# ---- apply ------------------------------------------------------------------------------

def _apply(
    paths: Sequence[Path | str],
    temp: Path,
    snap: Any,
    approved_b: Sequence[Path | str] = (),
) -> tuple[list[str], list[str], int]:
    return ts.apply(
        [str(p) for p in paths],
        temp_roots=[str(temp)],
        dev_roots=[],
        now=NOW,
        build_idle_s=BUILD_IDLE,
        scratch_idle_s=SCRATCH_IDLE,
        approved_b=[str(p) for p in approved_b],
        snapshot_fn=snap,
    )


def test_apply_rechecks_and_refuses_when_now_held(tmp_path: Path) -> None:
    root = _root(tmp_path)
    target = _mk_build(root, "t")
    assert str(target) in _paths(_plan(temp=[root]))  # it WAS a candidate at planning time
    holding = ts.OpenSnapshot(frozenset({str(target / "deps" / "a.o")}))  # a build started since
    removed, failed, freed = _apply([target], root, lambda _r: holding)
    assert removed == []
    assert len(failed) == 1 and "not a candidate" in failed[0]
    assert freed == 0
    assert target.exists()


def test_apply_refuses_path_not_in_fresh_plan(tmp_path: Path) -> None:
    root = _root(tmp_path)
    young = _mk_build(root, "young", stamp=YOUNG)
    outside = _mk_build(tmp_path, "outside")
    link = root / "link"
    link.symlink_to(outside)
    removed, failed, _ = _apply([young, outside, link, root], root, lambda _r: EMPTY)
    assert removed == []
    assert len(failed) == 4
    assert young.exists() and outside.exists() and link.is_symlink() and root.exists()


def test_apply_deletes_old_target_and_reports_freed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    old = _mk_build(root, "old")
    keep = _mk_build(root, "young", stamp=YOUNG)
    readings = iter([1_000, 6_000])
    monkeypatch.setattr(ts, "free_bytes", lambda _p: next(readings))
    seen: list[Sequence[str]] = []

    def snap(roots: Sequence[str]) -> ts.OpenSnapshot:
        seen.append(roots)
        return EMPTY

    removed, failed, freed = _apply([old], root, snap)
    assert (removed, failed, freed) == ([str(old)], [], 5_000)
    assert not old.exists()
    assert keep.exists()
    assert seen == [[str(root)]]


def test_apply_snapshot_failure_deletes_nothing(tmp_path: Path) -> None:
    root = _root(tmp_path)
    a = _mk_build(root, "a")
    b = _mk_build(root, "b")
    removed, failed, freed = _apply([a, b], root, lambda _r: None)
    assert removed == []
    assert len(failed) == 2
    assert all("no open-file snapshot" in f for f in failed)
    assert freed == 0
    assert a.exists() and b.exists()


def test_apply_uses_a_fresh_snapshot_per_path(tmp_path: Path) -> None:
    root = _root(tmp_path)
    a = _mk_build(root, "a")
    b = _mk_build(root, "b")
    answers = iter([EMPTY, ts.OpenSnapshot(frozenset({str(b)}))])  # b becomes busy after a is deleted
    removed, failed, _ = _apply([a, b], root, lambda _r: next(answers))
    assert removed == [str(a)]
    assert len(failed) == 1
    assert b.exists() and not a.exists()


def test_plan_only_lists_the_named_path(tmp_path: Path) -> None:
    root = _root(tmp_path)
    a = _mk_build(root, "a")
    b = _mk_build(root, "b", stamp=YOUNG)  # not idle: an unfiltered plan would skip it as "not idle"
    idle = tmp_path / "idle"
    idle.mkdir()
    ia = _mk_build(idle, "a")
    ib = _mk_build(idle, "b")
    assert set(_paths(_plan(temp=[idle]))) == {str(ia), str(ib)}  # positive control: both idle
    p = ts.plan(
        temp_roots=[str(root)],
        dev_roots=[],
        now=NOW,
        build_idle_s=BUILD_IDLE,
        scratch_idle_s=SCRATCH_IDLE,
        snapshot=EMPTY,
        only=[str(a)],
    )
    assert list(_paths(p)) == [str(a)]
    assert (str(b), "not idle") not in p.skipped


def test_apply_deletes_only_the_named_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path)
    a = _mk_build(root, "a")
    b = _mk_build(root, "b")
    walked: list[str] = []
    real_walk = ts._walk

    def spy(path: str) -> Any:
        walked.append(path)
        return real_walk(path)

    monkeypatch.setattr(ts, "_walk", spy)
    removed, failed, _ = _apply([a], root, lambda _r: EMPTY)
    assert removed == [str(a)]
    assert failed == []
    assert not a.exists() and b.exists()
    assert walked == [str(a)]  # b is never walked: its plan is never built


def _mk_scratch(root: Path, name: str) -> Path:
    d = root / name
    d.mkdir()
    (d / "f").write_text("x" * 50)
    _set_tree_mtime(d, OLD)
    return d


def test_apply_refuses_tier_b_not_approved(tmp_path: Path) -> None:
    root = _root(tmp_path)
    scratch = _mk_scratch(root, "old-scratch")
    assert _paths(_plan(temp=[root]))[str(scratch)].tier == "B"  # it is a tier B candidate
    other = _mk_scratch(root, "other-scratch")
    removed, failed, _ = _apply([scratch], root, lambda _r: EMPTY, approved_b=[other])
    assert removed == []
    assert failed == [f"{scratch}: not approved"]
    assert scratch.exists()
    removed, failed, _ = _apply([scratch], root, lambda _r: EMPTY)  # nothing approved at all
    assert removed == [] and failed == [f"{scratch}: not approved"]
    assert scratch.exists()


def test_apply_deletes_tier_b_when_approved_and_guards_pass(tmp_path: Path) -> None:
    root = _root(tmp_path)
    scratch = _mk_scratch(root, "old-scratch")
    unapproved = _mk_scratch(root, "unapproved-scratch")
    removed, failed, _ = _apply([scratch, unapproved], root, lambda _r: EMPTY, approved_b=[scratch])
    assert removed == [str(scratch)]
    assert failed == [f"{unapproved}: not approved"]
    assert not scratch.exists()
    assert unapproved.exists()


def test_apply_approved_b_still_refused_when_held(tmp_path: Path) -> None:
    root = _root(tmp_path)
    scratch = _mk_scratch(root, "old-scratch")
    young = root / "young-scratch"  # approved but not a candidate any more: not idle, not large
    young.mkdir()
    (young / "f").write_text("x")
    _set_tree_mtime(young, YOUNG)
    holding = ts.OpenSnapshot(frozenset({str(scratch / "f")}))
    removed, failed, _ = _apply([scratch, young], root, lambda _r: holding, approved_b=[scratch, young])
    assert removed == []
    assert len(failed) == 2 and all("not a candidate" in f for f in failed)
    assert scratch.exists() and young.exists()
    removed, _failed, _ = _apply([scratch], root, lambda _r: EMPTY, approved_b=[scratch])
    assert removed == [str(scratch)]  # control: the same approval deletes once nothing holds it



def test_apply_rechecks_symlink_right_before_rmtree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # plan() already skips symlinks; this pins the delete-time re-check by forcing a stale plan
    # (a candidate path swapped to a symlink after planning).
    root = _root(tmp_path)
    outside = _mk_build(tmp_path, "outside")
    link = root / "swapped"
    link.symlink_to(outside)
    stale = ts.Plan((ts.Candidate(str(link), "cargo-target", "A", 1, 99999, "stale"),), ())
    monkeypatch.setattr(ts, "plan", lambda **_kw: stale)
    removed, failed, _ = _apply([link], root, lambda _r: EMPTY)
    assert removed == []
    assert failed == [f"{link}: became a symlink"]
    assert link.is_symlink() and outside.exists()


def test_apply_snapshot_failure_refuses_approved_tier_b(tmp_path: Path) -> None:
    # plan(snapshot=None) still lists tier B and skips the held check, so the snapshot-None
    # refusal in apply() is the ONLY barrier between an approved scratch dir and rmtree.
    root = _root(tmp_path)
    scratch = _mk_scratch(root, "old-scratch")
    assert _paths(_plan(temp=[root], snapshot=None))[str(scratch)].tier == "B"  # still listed
    removed, failed, freed = _apply([scratch], root, lambda _r: None, approved_b=[scratch])
    assert removed == []
    assert failed == [f"{scratch}: no open-file snapshot, nothing deleted"]
    assert freed == 0
    assert scratch.exists()
