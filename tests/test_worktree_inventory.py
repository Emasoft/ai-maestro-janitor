"""TRDD-3Q2S97DT phase A: the non-destructive worktree inventory (lib + detector).

Real git repos and real `git worktree add` worktrees under tmp_path; only the process snapshot is
faked (a live `lsof`/`ps` of the test machine would make "in use" depend on the host).
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import types
from pathlib import Path
from typing import Any, Optional

import findings_ledger
import pytest
import state
import worktree_inventory as wi
from exe_path import exe

_ROOT = Path(__file__).resolve().parent.parent
_DETECTOR = _ROOT / "scripts" / "detectors" / "worktree-janitor.py"
_MIN_IDLE = 3600.0
_REAL_TIME = time.time  # captured before any test patches `time.time`


def _g(*args: str, cwd: Path) -> str:
    proc = subprocess.run(
        # core.hooksPath=/dev/null: fixture commits must never run the global pre-commit hooks (janitor#395).
        [exe("git"), "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
        cwd=str(cwd), capture_output=True, text=True, check=False, timeout=60,
    )
    assert proc.returncode == 0, f"git {args} failed: {proc.stderr}"
    return proc.stdout.strip()


def _commit(repo: Path, name: str) -> str:
    (repo / name).write_text(name)
    _g("add", name, cwd=repo)
    _g("commit", "-m", f"add {name}", cwd=repo)
    return _g("rev-parse", "HEAD", cwd=repo)


def _fake_snapshot(extra_cwds: Optional[list[str]] = None, extra_ps: Optional[list[str]] = None) -> wi.Snapshot:
    cwds = [f"/nowhere/{i}" for i in range(6)] + (extra_cwds or [])
    ps = [f"/usr/bin/fake-proc-{i} --flag" for i in range(25)] + (extra_ps or [])
    return wi.Snapshot(cwds, ps)


@pytest.fixture(autouse=True)
def _git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    for var, val in (
        ("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@example.invalid"),
        ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@example.invalid"),
    ):
        monkeypatch.setenv(var, val)


@pytest.fixture(autouse=True)
def _pin_state_to_this_files_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    # WHY: other test files do `del sys.modules["state"]` and reimport (conftest._live_state_modules
    # documents it), so this file's module-level `state` can be a STALE copy. The detector loaded by
    # `_load_detector()` runs its own `import state` against sys.modules; if that differs from the copy
    # this file patches, `state.project_root` is never patched, the detector resolves the conftest
    # scratch project (not a git repo), `main_checkout` is None and `main()` returns 0 silently.
    # That was the suite-only failure of publish run 7 and 8. Pinning sys.modules fixes the order dependence.
    monkeypatch.setitem(sys.modules, "state", state)


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A repo on `main` with one linked worktree per class; HOME/Code is a symlink to the real Code."""
    real_code = tmp_path / "real" / "Code"
    home = tmp_path / "home"
    real_code.mkdir(parents=True)
    home.mkdir()
    (home / "Code").symlink_to(real_code)
    monkeypatch.setenv("HOME", str(home))

    main = real_code / "proj"
    main.mkdir()
    _g("init", "-b", "main", cwd=main)
    _commit(main, "base.txt")
    wts = real_code / "wts"
    wts.mkdir()

    def add(name: str) -> Path:
        _g("worktree", "add", "-b", name, str(wts / name), cwd=main)
        return wts / name

    fin = add("fin")
    fin_sha = _commit(fin, "fin.txt")
    # main moves on first: otherwise the cherry-pick reuses parent, tree and timestamp and yields the
    # SAME commit id (a plain ancestor), which is not the squash/rebase case this test needs.
    _commit(main, "other.txt")
    _g("cherry-pick", fin_sha, cwd=main)  # same patch lands in main under a NEW commit id
    add("zero")
    unm = add("unm")
    _commit(unm, "unm.txt")
    dirty = add("dirty")
    (dirty / "scratch.txt").write_text("uncommitted")
    _g("worktree", "add", "--detach", str(wts / "det"), cwd=main)
    prn = add("prn")
    shutil.rmtree(prn)
    add("lck")
    _g("worktree", "lock", str(wts / "lck"), cwd=main)
    return {"main": main, "wts": wts, "home": home, "real_code": real_code}


def _inventory(
    main: Path, snap: Optional[wi.Snapshot], now: float, min_idle: float = _MIN_IDLE
) -> dict[str, dict[str, Any]]:
    found = wi.default_branch_ref(main)
    default = found[0] if found else None
    default_ref = found[1] if found else None
    deadline = time.monotonic() + 600
    blocks = wi.list_worktrees(main)
    assert blocks is not None
    out: dict[str, dict[str, Any]] = {}
    for block in blocks:
        f = wi.facts(main, block, default, default_ref, snap, now, deadline)
        if f is None:
            continue
        f["class"] = wi.classify(f)
        f["candidate"] = wi.is_candidate(f, min_idle, now)
        out[Path(f["path"]).name] = f
    return out


def test_classes_and_candidates_and_main_never_listed(world: dict[str, Any]) -> None:
    now = time.time() + 2 * 86400
    inv = _inventory(world["main"], _fake_snapshot(), now)
    assert {k: v["class"] for k, v in inv.items()} == {
        "fin": "finished_by_evidence",
        "zero": "zero_ahead",
        "unm": "unmerged",
        "dirty": "dirty",
        "det": "detached",
        "prn": "prunable",
        "lck": "locked",
    }
    assert {k for k, v in inv.items() if v["candidate"]} == {"fin", "zero", "unm", "dirty", "det", "prn"}
    assert "proj" not in inv
    blocks = wi.list_worktrees(world["main"]) or []
    main_block = next(b for b in blocks if Path(b["path"]).name == "proj")
    assert wi.facts(world["main"], main_block, "main", "refs/heads/main", None, now, time.monotonic() + 600) is None
    assert inv["fin"]["ahead"] == 1 and inv["fin"]["all_patch_equivalent"] is True
    assert inv["unm"]["ahead"] == 1 and inv["unm"]["all_patch_equivalent"] is False
    assert inv["zero"]["ahead"] == 0
    assert inv["dirty"]["dirty"] == 1


def test_branch_without_upstream_is_still_classified(world: dict[str, Any]) -> None:
    # The old detector skipped every branch with no upstream; none of these has one.
    proc = subprocess.run(
        [exe("git"), "rev-parse", "--abbrev-ref", "@{u}"],
        cwd=str(world["wts"] / "fin"), capture_output=True, text=True, check=False, timeout=60,
    )
    assert proc.returncode != 0
    inv = _inventory(world["main"], _fake_snapshot(), time.time() + 2 * 86400)
    assert inv["fin"]["class"] == "finished_by_evidence"
    assert inv["unm"]["class"] == "unmerged"


def test_age_is_only_a_trigger_not_evidence(world: dict[str, Any]) -> None:
    inv = _inventory(world["main"], _fake_snapshot(), time.time())  # nothing is 1 h idle yet
    assert not any(v["candidate"] for v in inv.values())
    assert inv["fin"]["class"] == "finished_by_evidence"
    old = _inventory(world["main"], _fake_snapshot(), time.time() + 2 * 86400)
    assert old["unm"]["class"] == "unmerged"  # idle for days, still not finished


def test_in_use_matches_both_spellings(world: dict[str, Any]) -> None:
    alias_path = world["home"] / "Code" / "wts" / "zero"
    real_path = world["real_code"] / "wts" / "zero"
    assert wi.in_use(alias_path, _fake_snapshot(extra_cwds=[str(real_path) + "/sub"]))
    assert wi.in_use(real_path, _fake_snapshot(extra_cwds=[str(alias_path)]))
    assert wi.in_use(real_path, _fake_snapshot(extra_ps=[f"node {alias_path}/server.js"]))
    assert wi.in_use(real_path, _fake_snapshot(extra_ps=[f"tool --dir {alias_path} --x"]))
    assert wi.in_use(real_path, _fake_snapshot(extra_ps=[f"tool --dir {alias_path}"]))
    # a sibling that merely shares the prefix is NOT in use
    assert not wi.in_use(real_path, _fake_snapshot(extra_cwds=[str(real_path) + "-2"], extra_ps=[f"x {real_path}-2/y"]))
    # and the verdict feeds the class and the candidate flag
    snap = _fake_snapshot(extra_cwds=[str(alias_path) + "/deep"])
    inv = _inventory(world["main"], snap, time.time() + 2 * 86400)
    assert inv["zero"]["in_use"] is True
    assert inv["zero"]["class"] == "in_use"
    assert inv["zero"]["candidate"] is False


def test_no_snapshot_means_no_candidates(world: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    inv = _inventory(world["main"], None, time.time() + 2 * 86400)
    assert all(v["in_use"] is None for v in inv.values())
    assert not any(v["candidate"] for v in inv.values())
    # a probe that returns too little is "failed", never "nothing is running"
    monkeypatch.setattr(wi, "_run", lambda argv, cwd=None: subprocess.CompletedProcess(argv, 0, "n/a\nn/b\n", "x\n"))
    assert wi.process_snapshot() is None


def test_unknown_default_branch_is_unknown_never_finished(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    main = tmp_path / "repo"
    main.mkdir()
    _g("init", "-b", "trunk", cwd=main)  # not main, not master, no origin
    _commit(main, "base.txt")
    _g("worktree", "add", "-b", "feat", str(tmp_path / "wt"), cwd=main)
    sha = _commit(tmp_path / "wt", "feat.txt")
    _commit(main, "other.txt")
    _g("cherry-pick", sha, cwd=main)
    assert wi.default_branch(main) is None
    inv = _inventory(main, _fake_snapshot(), time.time() + 2 * 86400)
    assert inv["wt"]["class"] == "unknown"
    assert inv["wt"]["ahead"] is None
    assert inv["wt"]["class"] != "finished_by_evidence"


def test_main_checkout_resolves_from_a_linked_worktree(world: dict[str, Any], tmp_path: Path) -> None:
    got = wi.main_checkout(world["wts"] / "zero")
    assert got is not None and os.path.realpath(got) == os.path.realpath(world["main"])
    plain = tmp_path / "not-a-repo"
    plain.mkdir()
    assert wi.main_checkout(plain) is None


# --- detector ---------------------------------------------------------------------------------


def _load_detector() -> Any:
    spec = importlib.util.spec_from_file_location("worktree_janitor_under_test", _DETECTOR)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def detector(world: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> Any:
    det = _load_detector()
    monkeypatch.setattr(state, "project_root", lambda *a, **k: world["main"])
    monkeypatch.setattr(state, "log_line", lambda *a, **k: None)
    monkeypatch.setattr(state, "rotate_log_if_big", lambda *a, **k: None)
    monkeypatch.setattr(wi, "process_snapshot", lambda: _fake_snapshot())
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_STEWARD_MIN_IDLE_HOURS", "0")
    # 0 = no minimum interval: most tests call `main()` repeatedly and expect a scan each time.
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_JANITOR_INTERVAL", "0")
    return det


def _state_dir(world: dict[str, Any]) -> Path:
    return world["main"] / ".janitor" / "state"


def test_detector_writes_inventory_atomically_and_prints_one_line(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    replaced: list[tuple[str, str]] = []
    real_replace = os.replace

    def spy(src: Any, dst: Any) -> None:
        replaced.append((str(src), str(dst)))
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", spy)
    assert detector.main() == 0
    out = capsys.readouterr().out
    lines = [ln for ln in out.splitlines() if ln.strip()]
    assert len(lines) == 1
    assert lines[0] == (
        "[worktree-janitor] 6 idle worktree(s) in this project: 1 finished by evidence, 0 merged, "
        "1 with no commits ahead, 1 unmerged, 1 dirty, 1 detached, 1 prunable, 0 unknown; "
        "none hold ignored files; no removal is suggested, see TRDD-3Q2S97DT "
        "(inventory in the janitor state folder)"
    )
    assert "--force" not in out and "worktree remove" not in out

    inv_path = _state_dir(world) / "worktree-inventory.json"
    assert any(dst == str(inv_path) and ".tmp." in src for src, dst in replaced)
    assert not list(_state_dir(world).glob("*.tmp.*"))
    doc = json.loads(inv_path.read_text())
    assert doc["partial"] is False
    assert doc["process_snapshot"] is True
    names = {Path(w["path"]).name: w for w in doc["worktrees"]}
    assert set(names) == {"fin", "zero", "unm", "dirty", "det", "prn", "lck"}
    assert names["fin"]["class"] == "finished_by_evidence" and names["fin"]["candidate"] is True
    assert names["lck"]["class"] == "locked" and names["lck"]["candidate"] is False

    # same picture again: deduped, nothing printed, file still valid
    assert detector.main() == 0
    assert capsys.readouterr().out == ""
    json.loads(inv_path.read_text())


# fcntl.flock is POSIX-only; the no-fcntl path is covered by test_detector_scans_without_fcntl_instead_of_crashing.
@pytest.mark.skipif(sys.platform == "win32", reason="fcntl.flock is POSIX-only")
def test_detector_silent_when_lock_is_held(
    world: dict[str, Any], detector: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    import fcntl

    _state_dir(world).mkdir(parents=True, exist_ok=True)
    with open(_state_dir(world) / "worktree-janitor.lock", "a+") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert detector.main() == 0
    assert capsys.readouterr().out == ""
    assert not (_state_dir(world) / "worktree-inventory.json").exists()


def test_detector_without_snapshot_prints_nothing_but_writes_inventory(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(wi, "process_snapshot", lambda: None)
    assert detector.main() == 0
    assert capsys.readouterr().out == ""
    doc = json.loads((_state_dir(world) / "worktree-inventory.json").read_text())
    assert doc["process_snapshot"] is False
    assert not any(w["candidate"] for w in doc["worktrees"])


def test_detector_outside_a_git_repo_does_nothing(
    tmp_path: Path, detector: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    monkeypatch.setattr(state, "project_root", lambda *a, **k: plain)
    assert detector.main() == 0
    assert capsys.readouterr().out == ""
    assert not (plain / ".janitor").exists()


def test_bad_min_idle_value_falls_back_to_six_hours(detector: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    for bad in ("abc", "-3", "nan", "inf"):
        monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_STEWARD_MIN_IDLE_HOURS", bad)
        assert detector._min_idle_s() == 6 * 3600
    monkeypatch.delenv("CLAUDE_PLUGIN_OPTION_WORKTREE_STEWARD_MIN_IDLE_HOURS")
    assert detector._min_idle_s() == 6 * 3600
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_STEWARD_MIN_IDLE_HOURS", "2")
    assert detector._min_idle_s() == 2 * 3600



def test_expired_deadline_gives_partial_facts_without_any_git_call(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    blocks = wi.linked_blocks(world["main"], wi.list_worktrees(world["main"]) or [])
    block = next(b for b in blocks if Path(b["path"]).name == "unm")

    def boom(*a: Any, **k: Any) -> None:
        raise AssertionError("a git call was made after the deadline")

    monkeypatch.setattr(wi, "_git", boom)
    f = wi.facts(world["main"], block, "main", "refs/heads/main", _fake_snapshot(), time.time(), time.monotonic() - 1)
    assert f is not None
    assert f["partial"] is True
    assert f["dirty"] is None and f["ahead"] is None
    assert wi.classify(f) == "unknown"


def test_budget_already_spent_marks_partial_and_advances_cursor(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(detector, "_BUDGET_S", -1.0)
    assert detector.main() == 0  # no crash
    doc = json.loads((_state_dir(world) / "worktree-inventory.json").read_text())
    assert doc["partial"] is True
    # at least one worktree is always started, so the cursor moves; its half-gathered entry is
    # stored (nothing older exists) and is never a candidate
    order = [Path(b["path"]).name for b in wi.linked_blocks(world["main"], wi.list_worktrees(world["main"]) or [])]
    assert Path((_state_dir(world) / "worktree-inventory-cursor").read_text().strip()).name == order[1]
    assert len(doc["worktrees"]) == 1
    assert doc["worktrees"][0]["partial"] is True
    assert doc["worktrees"][0]["candidate"] is False


def test_cursor_resumes_wraps_and_keeps_previous_entries(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # fake clock: every facts() call "takes" 1000 s, so the 60 s budget allows ONE worktree per run
    clock = {"t": 0.0}
    monkeypatch.setattr(detector, "time", types.SimpleNamespace(monotonic=lambda: clock["t"], time=time.time))
    real_facts = wi.facts
    seen: list[str] = []

    def one_per_run(main: Path, block: dict[str, Any], default: Any, default_ref: Any, snap: Any, now: float, deadline: Any) -> Any:
        seen.append(Path(block["path"]).name)
        out = real_facts(main, block, default, default_ref, snap, now, time.monotonic() + 600)
        clock["t"] += 1000.0
        return out

    monkeypatch.setattr(wi, "facts", one_per_run)
    inv_path = _state_dir(world) / "worktree-inventory.json"
    cursor_path = _state_dir(world) / "worktree-inventory-cursor"

    def run() -> dict[str, Any]:
        clock["t"] = 0.0
        assert detector.main() == 0
        return json.loads(inv_path.read_text())

    docs = [run() for _ in range(7)]
    assert sorted(seen) == ["det", "dirty", "fin", "lck", "prn", "unm", "zero"]  # each exactly once
    assert [len(d["worktrees"]) for d in docs] == [1, 2, 3, 4, 5, 6, 7]
    assert all(d["partial"] is True for d in docs)  # each run covered only part of the list
    assert Path(cursor_path.read_text().strip()).name == seen[0]  # 7 runs over 7 worktrees: wrapped to the first
    first = {Path(w["path"]).name: w["generated_at"] for w in docs[-1]["worktrees"]}
    # entries not refreshed keep their own older generated_at
    assert first[seen[0]] < first[seen[6]]

    again = run()  # wraps: the first worktree is refreshed, the other six keep their entries
    assert seen[7] == seen[0]
    after = {Path(w["path"]).name: w["generated_at"] for w in again["worktrees"]}
    assert after[seen[0]] > first[seen[0]]
    assert all(after[n] == first[n] for n in first if n != seen[0])

    # a worktree git no longer lists is dropped, and a garbled cursor falls back to 0
    _g("worktree", "remove", "--force", str(world["wts"] / "zero"), cwd=world["main"])
    cursor_path.write_text("garbage")
    names = {Path(w["path"]).name for w in run()["worktrees"]}
    assert "zero" not in names and len(names) == 6


def test_default_ref_is_resolved_once_per_run(world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    real_resolve = wi._resolve_ref  # pyright: ignore[reportPrivateUsage]

    def counting(repo: Path, name: str) -> Optional[str]:
        calls.append(name)
        return real_resolve(repo, name)

    monkeypatch.setattr(wi, "_resolve_ref", counting)
    assert detector.main() == 0
    doc = json.loads((_state_dir(world) / "worktree-inventory.json").read_text())
    assert len(doc["worktrees"]) == 7
    assert calls == ["main"]  # one resolution for the whole run, none per worktree



# --- round 2 review fixes -----------------------------------------------------------------------


def _write_inventory(world: dict[str, Any], mutate: Any) -> None:
    inv_path = _state_dir(world) / "worktree-inventory.json"
    doc = json.loads(inv_path.read_text())
    mutate(doc)
    inv_path.write_text(json.dumps(doc))


def test_unreached_entries_are_stale_never_candidates_and_not_counted(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert detector.main() == 0
    assert "6 idle worktree(s)" in capsys.readouterr().out
    monkeypatch.setattr(detector, "_BUDGET_S", -1.0)  # nothing is refreshed with complete facts
    assert detector.main() == 0
    assert capsys.readouterr().out == ""  # only FRESH candidates are counted: none this run
    doc = json.loads((_state_dir(world) / "worktree-inventory.json").read_text())
    assert len(doc["worktrees"]) == 7
    assert all(w["stale"] is True and w["candidate"] is False and w["in_use"] is None for w in doc["worktrees"])


def test_previous_entry_of_a_recreated_worktree_is_dropped(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert detector.main() == 0

    def other_head(doc: dict[str, Any]) -> None:
        for w in doc["worktrees"]:
            w["head"] = "0" * 40

    _write_inventory(world, other_head)
    monkeypatch.setattr(detector, "_BUDGET_S", -1.0)
    assert detector.main() == 0
    doc = json.loads((_state_dir(world) / "worktree-inventory.json").read_text())
    # no entry describes the current head, so only the one half-gathered fresh entry is kept
    assert len(doc["worktrees"]) == 1 and doc["worktrees"][0]["partial"] is True

    def other_prunable(d: dict[str, Any]) -> None:
        for w in d["worktrees"]:
            w["git_prunable"] = not w["git_prunable"]

    monkeypatch.setattr(detector, "_BUDGET_S", 60.0)
    assert detector.main() == 0  # a fresh full run: every entry is complete again
    assert len(json.loads((_state_dir(world) / "worktree-inventory.json").read_text())["worktrees"]) == 7
    _write_inventory(world, other_prunable)
    monkeypatch.setattr(detector, "_BUDGET_S", -1.0)
    assert detector.main() == 0
    doc = json.loads((_state_dir(world) / "worktree-inventory.json").read_text())
    assert len(doc["worktrees"]) == 1


def test_class_is_unknown_when_in_use_is_unknown(world: dict[str, Any]) -> None:
    inv = _inventory(world["main"], None, time.time() + 2 * 86400)
    assert {k: v["class"] for k, v in inv.items()} == {
        "fin": "unknown", "zero": "unknown", "unm": "unknown", "dirty": "unknown",
        "det": "unknown", "prn": "prunable", "lck": "unknown",
    }


def test_exists_uses_stat_and_cannot_tell_is_never_gone(
    world: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    exists = wi._exists  # pyright: ignore[reportPrivateUsage]
    plain = tmp_path / "afile"
    plain.write_text("x")
    assert exists(str(tmp_path)) is True
    assert exists(str(tmp_path / "missing")) is False
    assert exists(str(plain / "below")) is False  # NotADirectoryError
    with monkeypatch.context() as m:
        def denied(*a: Any, **k: Any) -> None:
            raise PermissionError("denied")

        m.setattr(os, "stat", denied)
        assert exists(str(tmp_path)) is None

    zero = str(world["real_code"] / "wts" / "zero")
    monkeypatch.setattr(wi, "_exists", lambda p: None if p == zero else exists(p))
    inv = _inventory(world["main"], _fake_snapshot(), time.time() + 2 * 86400)
    assert inv["zero"]["exists"] is None
    assert inv["zero"]["prunable"] is False  # prunable only from git's own flag
    assert inv["zero"]["candidate"] is False
    assert inv["zero"]["class"] == "unknown"  # no dirty count without a folder to ask


def test_a_failed_probe_makes_activity_incomplete_and_blocks_candidacy(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    path_mtime = wi._git_path_mtime  # pyright: ignore[reportPrivateUsage]
    # a file that simply does not exist is legitimate, not a failed probe
    assert path_mtime(str(world["wts"] / "zero"), "no-such-file-xyz") == (None, True)
    ok = _inventory(world["main"], _fake_snapshot(), time.time() + 2 * 86400)
    assert all(v["activity_complete"] is True for v in ok.values())

    real_git = wi._git  # pyright: ignore[reportPrivateUsage]

    def flaky(args: list[str], cwd: Any = None) -> Any:
        return None if args[0] == "log" else real_git(args, cwd=cwd)

    monkeypatch.setattr(wi, "_git", flaky)
    inv = _inventory(world["main"], _fake_snapshot(), time.time() + 2 * 86400)
    assert all(v["activity_complete"] is False for v in inv.values())
    assert not any(v["candidate"] for v in inv.values())

    monkeypatch.setattr(wi, "_git", lambda args, cwd=None: None)
    assert path_mtime(str(world["wts"] / "zero"), "index") == (None, False)


def test_ignored_files_are_a_recorded_fact(world: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    exclude = world["main"] / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    exclude.write_text("ignored.txt\n")
    (world["wts"] / "zero" / "ignored.txt").write_text("local work")
    inv = _inventory(world["main"], _fake_snapshot(), time.time() + 2 * 86400)
    assert inv["zero"]["ignored_present"] is True
    assert inv["zero"]["dirty"] == 0  # invisible to status: exactly why the fact exists
    assert inv["unm"]["ignored_present"] is False
    assert inv["prn"]["ignored_present"] is None  # no folder
    real_git = wi._git  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(wi, "_git", lambda args, cwd=None: None if args[0] == "ls-files" else real_git(args, cwd=cwd))
    assert _inventory(world["main"], _fake_snapshot(), time.time())["zero"]["ignored_present"] is None


def test_read_previous_keeps_only_well_formed_entries(world: dict[str, Any], detector: Any) -> None:
    inv_path = _state_dir(world) / "worktree-inventory.json"
    inv_path.parent.mkdir(parents=True, exist_ok=True)
    good = {"path": "/g", "class": "dirty", "candidate": False}
    inv_path.write_text(json.dumps({"worktrees": [
        {"path": "/x"}, "text", 3, {"path": 5, "class": "a", "candidate": True},
        {"path": "/y", "class": "a", "candidate": "yes"}, {"path": "/z", "class": 1, "candidate": True}, good,
    ]}))
    assert detector._read_previous(inv_path) == {"/g": good}
    inv_path.write_text("[1, 2]")
    assert detector._read_previous(inv_path) == {}
    inv_path.write_text("{not json")
    assert detector._read_previous(inv_path) == {}
    # and a whole run over a previous file full of junk entries does not crash
    inv_path.write_text(json.dumps({"worktrees": [{"path": str(world["wts"] / "zero")}]}))
    assert detector.main() == 0


def test_a_failed_inventory_write_is_logged_and_returns_zero(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    logged: list[str] = []
    monkeypatch.setattr(state, "log_line", lambda name, msg, *a, **k: logged.append(msg))

    def disk_full(*a: Any, **k: Any) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(state, "atomic_write", disk_full)
    assert detector.main() == 0
    assert capsys.readouterr().out == ""
    assert logged and "cannot write the inventory" in logged[0]


def test_ps_match_accepts_quotes_commas_and_equals_but_not_path_characters(world: dict[str, Any]) -> None:
    real_path = world["real_code"] / "wts" / "zero"
    for line in (
        f"bash -c \"cd '{real_path}' && make\"", f"tool --dirs={real_path},{real_path}-2",
        f"tool --dir={real_path}", f"tool \"{real_path}\" x", f"tool ({real_path})",
    ):
        assert wi.in_use(real_path, _fake_snapshot(extra_ps=[line])), line
    for line in (f"tool {real_path}-2 x", f"tool {real_path}.bak", f"tool {real_path}_x/y", f"tool {real_path}2"):
        assert not wi.in_use(real_path, _fake_snapshot(extra_ps=[line])), line


def test_cursor_is_a_path_and_a_vanished_path_restarts_at_zero(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    linked = wi.linked_blocks(world["main"], wi.list_worktrees(world["main"]) or [])
    names = [Path(b["path"]).name for b in linked]
    cursor_path = _state_dir(world) / "worktree-inventory-cursor"
    cursor_path.parent.mkdir(parents=True, exist_ok=True)
    seen: list[str] = []
    real_facts = wi.facts

    def spy(main: Path, block: dict[str, Any], *a: Any) -> Any:
        seen.append(Path(block["path"]).name)
        return real_facts(main, block, *a)

    monkeypatch.setattr(wi, "facts", spy)
    monkeypatch.setattr(detector, "_BUDGET_S", -1.0)  # exactly one worktree per run
    cursor_path.write_text(str(linked[3]["path"]) + "\n")
    assert detector.main() == 0
    assert seen == [names[3]]
    assert cursor_path.read_text().strip() == str(linked[4]["path"])
    # a cursor naming a worktree that no longer exists restarts at the first one
    seen.clear()
    cursor_path.write_text(str(world["wts"] / "vanished") + "\n")
    assert detector.main() == 0
    assert seen == [names[0]]


def test_budget_clock_starts_before_main_checkout(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = {"t": 0.0}
    monkeypatch.setattr(detector, "time", types.SimpleNamespace(monotonic=lambda: clock["t"], time=time.time))
    real_checkout = wi.main_checkout

    def slow_checkout(project_dir: Any) -> Any:
        clock["t"] += 1000.0  # the probes of main_checkout used up the whole budget
        return real_checkout(project_dir)

    monkeypatch.setattr(wi, "main_checkout", slow_checkout)
    seen: list[str] = []
    real_facts = wi.facts

    def spy(main: Path, block: dict[str, Any], default: Any, default_ref: Any, snap: Any, now: float, deadline: Any) -> Any:
        seen.append(Path(block["path"]).name)
        return real_facts(main, block, default, default_ref, snap, now, time.monotonic() + 600)

    monkeypatch.setattr(wi, "facts", spy)
    assert detector.main() == 0
    assert len(seen) == 1  # the spent budget still lets exactly one worktree through


def test_merged_branch_is_told_from_one_that_never_started(world: dict[str, Any]) -> None:
    main, wts = world["main"], world["wts"]
    _g("worktree", "add", "-b", "mrg", str(wts / "mrg"), cwd=main)
    _commit(wts / "mrg", "mrg.txt")
    _g("merge", "--no-ff", "-m", "merge mrg", "mrg", cwd=main)  # ancestry only: `git cherry` prints nothing
    inv = _inventory(main, _fake_snapshot(), time.time() + 2 * 86400)
    assert inv["mrg"]["ahead"] == 0 and inv["mrg"]["merged"] is True
    assert inv["mrg"]["class"] == "merged" and inv["mrg"]["candidate"] is True
    assert inv["zero"]["class"] == "zero_ahead" and inv["zero"]["merged"] is False  # one reflog entry
    assert inv["fin"]["class"] == "finished_by_evidence"
    # no reflog (branch reflog deleted): keeps zero_ahead
    reflog = main / ".git" / "logs" / "refs" / "heads" / "mrg"
    reflog.unlink()
    again = _inventory(main, _fake_snapshot(), time.time() + 2 * 86400)
    assert again["mrg"]["class"] == "zero_ahead"


def test_summary_line_counts_merged_and_only_fresh_candidates(detector: Any) -> None:
    entries = [
        {"candidate": True, "class": "merged", "stale": False},
        {"candidate": True, "class": "zero_ahead"},
        {"candidate": False, "class": "merged", "stale": True},
        {"candidate": True, "class": "merged", "stale": True},  # a corrupt stale candidate is still not counted
    ]
    line = detector._summary_line(entries)
    assert line is not None and "2 idle worktree(s)" in line and "1 merged" in line
    assert detector._summary_line(entries[2:]) is None



def test_fast_forwarded_branch_without_own_commit_is_zero_ahead_not_merged(world: dict[str, Any]) -> None:
    # TRDD-3Q2S97DT H1: the branch never committed; main moved on and the branch was fast-forwarded to
    # it. Its tip moved (reflog has several entries) but none is an own commit => zero_ahead.
    main, wts = world["main"], world["wts"]
    _g("worktree", "add", "-b", "ff", str(wts / "ff"), cwd=main)
    _commit(main, "later.txt")
    _g("merge", "--ff-only", "main", cwd=wts / "ff")
    inv = _inventory(main, _fake_snapshot(), time.time() + 2 * 86400)
    assert inv["ff"]["ahead"] == 0 and inv["ff"]["merged"] is False
    assert inv["ff"]["class"] == "zero_ahead"
    # a branch with an own commit that landed through a MERGE COMMIT on main is still `merged`
    _g("worktree", "add", "-b", "own", str(wts / "own"), cwd=main)
    _commit(wts / "own", "own.txt")
    _g("merge", "--no-ff", "-m", "merge own", "own", cwd=main)
    again = _inventory(main, _fake_snapshot(), time.time() + 2 * 86400)
    assert again["own"]["class"] == "merged" and again["own"]["merged"] is True
    assert again["ff"]["class"] == "zero_ahead"


def test_inherited_git_repo_selectors_do_not_redirect_the_probes(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # TRDD-3Q2S97DT H2: inside a git hook or a scratch-index session GIT_DIR/GIT_INDEX_FILE point
    # elsewhere; `_run` must drop them so the worktree named by cwd is the one read.
    expected = {k: v["class"] for k, v in _inventory(world["main"], _fake_snapshot(), time.time() + 2 * 86400).items()}
    monkeypatch.setenv("GIT_INDEX_FILE", str(tmp_path / "bogus-index"))
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "bogus-git-dir"))
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path / "bogus-work-tree"))
    got = {k: v["class"] for k, v in _inventory(world["main"], _fake_snapshot(), time.time() + 2 * 86400).items()}
    assert got == expected and got["fin"] == "finished_by_evidence"


def test_second_run_inside_the_interval_does_not_scan_and_one_after_it_does(
    world: dict[str, Any],
    detector: Any,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # TRDD-3Q2S97DT H4: the flock only stops overlap; the stamp stops back-to-back scans.
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_JANITOR_INTERVAL", "600")
    inv_path = _state_dir(world) / "worktree-inventory.json"
    stamp = _state_dir(world) / "worktree-inventory.last-run"
    assert detector.main() == 0
    capsys.readouterr()
    first = inv_path.read_text()
    assert stamp.exists()

    calls: list[int] = []
    with monkeypatch.context() as m:
        m.setattr(wi, "list_worktrees", lambda *a, **k: calls.append(1) or [])
        assert detector.main() == 0
    assert calls == [] and capsys.readouterr().out == "" and inv_path.read_text() == first

    stamp.write_text(f"{time.time() - 11 * 60:.0f}\n")
    assert detector.main() == 0
    assert time.time() - float(stamp.read_text()) < 60
    # the threshold is 600 - 90 = 510 s: a stamp 9 minutes (540 s) old still lets the run scan
    stamp.write_text(f"{time.time() - 9 * 60:.0f}\n")
    assert detector.main() == 0
    assert time.time() - float(stamp.read_text()) < 60

    # a garbled or future-dated stamp can only cause a scan, never freeze the inventory
    for bad in ("garbage\n", f"{time.time() + 3600:.0f}\n", ""):
        stamp.write_text(bad)
        assert detector._scanned_recently(_state_dir(world)) is False


def test_short_interval_keeps_the_session_cadence(world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    # TRDD-3Q2S97DT: 60 s is between the old and new thresholds (96 s and 30 s).
    # The next run must scan at 60 s and still throttle an immediate scan at 10 s.
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_JANITOR_INTERVAL", "120")
    stamp = _state_dir(world) / "worktree-inventory.last-run"
    stamp.parent.mkdir(parents=True, exist_ok=True)
    now = 1_800_000_000
    monkeypatch.setattr(detector.time, "time", lambda: now)
    stamp.write_text(str(now - 60))
    assert detector._scanned_recently(_state_dir(world)) is False
    stamp.write_text(str(now - 10))
    assert detector._scanned_recently(_state_dir(world)) is True


def test_bad_min_scan_value_falls_back_to_900_seconds(
    detector: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    for bad in ("abc", "-3", "nan", "inf", "1e12"):
        monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_JANITOR_INTERVAL", bad)
        assert detector._min_scan_s() == 900
    monkeypatch.delenv("CLAUDE_PLUGIN_OPTION_WORKTREE_JANITOR_INTERVAL")
    assert detector._min_scan_s() == 900
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_JANITOR_INTERVAL", "0")
    assert detector._min_scan_s() == 0


def test_detector_scans_without_fcntl_instead_of_crashing(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # TRDD-3Q2S97DT H3: Windows has no fcntl; the detector must skip the lock, not crash.
    monkeypatch.setattr(detector, "fcntl", None)
    assert detector.main() == 0
    assert (_state_dir(world) / "worktree-inventory.json").exists()


def test_cherry_picked_own_commit_that_landed_is_merged(world: dict[str, Any]) -> None:
    # TRDD-3Q2S97DT H1: a branch whose only own commit is a cherry-pick still did work; once that
    # work is on main the branch is `merged`, not `zero_ahead`.
    main, wts = world["main"], world["wts"]
    _g("worktree", "add", "-b", "src", str(wts / "src"), cwd=main)
    sha = _commit(wts / "src", "picked.txt")
    _g("worktree", "add", "-b", "cp", str(wts / "cp"), cwd=main)
    _g("cherry-pick", sha, cwd=wts / "cp")
    _g("merge", "--no-ff", "-m", "merge cp", "cp", cwd=main)
    inv = _inventory(main, _fake_snapshot(), time.time() + 2 * 86400)
    assert inv["cp"]["ahead"] == 0 and inv["cp"]["merged"] is True
    assert inv["cp"]["class"] == "merged"



def test_partial_scan_writes_no_stamp(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # TRDD-3Q2S97DT: a run cut off by the budget writes no stamp, so the next run continues at once.
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_JANITOR_INTERVAL", "600")
    monkeypatch.setattr(detector, "_BUDGET_S", 0.0)
    assert detector.main() == 0
    doc = json.loads((_state_dir(world) / "worktree-inventory.json").read_text())
    assert doc["partial"] is True
    assert not (_state_dir(world) / "worktree-inventory.last-run").exists()



def test_worktree_folder_without_git_entry_gets_no_probes(world: dict[str, Any]) -> None:
    # TRDD-3Q2S97DT: a folder whose .git entry is gone is not probed, because git would find the
    # main checkout above it and report that tree instead.
    main, wts = world["main"], world["wts"]
    _g("worktree", "add", "-b", "nogit", str(wts / "nogit"), cwd=main)
    (wts / "nogit" / ".git").unlink()
    inv = _inventory(main, _fake_snapshot(), time.time() + 2 * 86400)
    assert inv["nogit"]["dirty"] is None and inv["nogit"]["ignored_present"] is None
    assert inv["nogit"]["activity_complete"] is False



def test_detector_ignores_inherited_git_dir(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # TRDD-3Q2S97DT: an inherited GIT_DIR or GIT_INDEX_FILE (a git hook, a scratch index) must not
    # redirect the probes; the classes must match a run without them.
    assert detector.main() == 0
    inv_path = _state_dir(world) / "worktree-inventory.json"
    before = {e["path"]: e["class"] for e in json.loads(inv_path.read_text())["worktrees"]}
    (_state_dir(world) / "worktree-inventory.last-run").unlink(missing_ok=True)
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "no-such-dir"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(tmp_path / "no-such-index"))
    assert detector.main() == 0
    after = {e["path"]: e["class"] for e in json.loads(inv_path.read_text())["worktrees"]}
    assert after == before


# --- TRDD-93VV5M1K: report state, never a removal command ------------------------------------------


def _solo_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, default: str = "main") -> tuple[Path, Path]:
    """A repo on `default` with NO remote at all, plus an empty folder for linked worktrees."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    main = tmp_path / "proj"
    main.mkdir()
    _g("init", "-b", default, cwd=main)
    _commit(main, "base.txt")
    wts = tmp_path / "wts"
    wts.mkdir()
    return main, wts


def _land_by_cherry_pick(main: Path, wts: Path, name: str) -> Path:
    """A branch whose own commit reaches the default branch under a NEW id (squash/rebase shape)."""
    _g("worktree", "add", "-b", name, str(wts / name), cwd=main)
    sha = _commit(wts / name, f"{name}.txt")
    _commit(main, f"main-after-{name}.txt")  # main moves on, so the cherry-pick gets a new commit id
    _g("cherry-pick", sha, cwd=main)
    return wts / name


def _detector_for(main: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    det = _load_detector()
    monkeypatch.setattr(state, "project_root", lambda *a, **k: main)
    monkeypatch.setattr(state, "log_line", lambda *a, **k: None)
    monkeypatch.setattr(state, "rotate_log_if_big", lambda *a, **k: None)
    monkeypatch.setattr(wi, "process_snapshot", lambda: _fake_snapshot())
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_STEWARD_MIN_IDLE_HOURS", "0")
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_JANITOR_INTERVAL", "0")
    return det


def test_agent_branch_without_upstream_fully_in_main_is_reported_zero_ahead_is_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # Acceptance 1: no upstream anywhere; a worktree-agent-* branch whose patches are all in main is
    # reported as finished, a plain merge as merged, and a branch with no commit of its own is neither.
    main, wts = _solo_repo(tmp_path, monkeypatch)
    _land_by_cherry_pick(main, wts, "worktree-agent-fin")
    _g("worktree", "add", "-b", "worktree-agent-mrg", str(wts / "worktree-agent-mrg"), cwd=main)
    _commit(wts / "worktree-agent-mrg", "mrg.txt")
    _g("merge", "--no-ff", "-m", "merge mrg", "worktree-agent-mrg", cwd=main)
    _g("worktree", "add", "-b", "worktree-agent-zero", str(wts / "worktree-agent-zero"), cwd=main)
    upstream = subprocess.run(
        [exe("git"), "rev-parse", "--abbrev-ref", "worktree-agent-fin@{u}"],
        cwd=str(main), capture_output=True, text=True, check=False, timeout=60,
    )
    assert upstream.returncode != 0  # really no upstream
    inv = _inventory(main, _fake_snapshot(), time.time() + 2 * 86400)
    assert inv["worktree-agent-fin"]["class"] == "finished_by_evidence"
    assert inv["worktree-agent-mrg"]["class"] == "merged"
    assert inv["worktree-agent-zero"]["class"] == "zero_ahead"
    det = _detector_for(main, monkeypatch)
    assert det.main() == 0
    out = capsys.readouterr().out
    assert "3 idle worktree(s)" in out and "1 finished by evidence" in out and "1 merged" in out
    assert "1 with no commits ahead" in out


def test_repo_without_origin_and_with_master_default_is_checked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Acceptance 2: no origin, default branch `master`: checked against it, never skipped as unknown.
    main, wts = _solo_repo(tmp_path, monkeypatch, default="master")
    _land_by_cherry_pick(main, wts, "feat")
    assert wi.default_branch(main) == "master"
    inv = _inventory(main, _fake_snapshot(), time.time() + 2 * 86400)
    assert inv["feat"]["class"] == "finished_by_evidence"
    assert inv["feat"]["default_branch"] == "master"
    det = _detector_for(main, monkeypatch)
    assert det.main() == 0
    doc = json.loads((main / ".janitor" / "state" / "worktree-inventory.json").read_text())
    assert doc["default_branch"] == "master"
    assert doc["worktrees"][0]["class"] == "finished_by_evidence"


def _ignore(world: dict[str, Any], *patterns: str) -> None:
    exclude = world["main"] / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    exclude.write_text("\n".join(patterns) + "\n")


def test_no_removal_command_is_printed_and_ignored_content_and_pointer_are_shown(
    world: dict[str, Any], detector: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    # Acceptance 3: the old line advised `git worktree remove --force`, which deletes ignored files.
    _ignore(world, "scratch_dev/", "ignored.txt")
    zero = world["wts"] / "zero"
    (zero / "scratch_dev").mkdir()
    (zero / "scratch_dev" / "a.bin").write_bytes(b"x" * 1000)
    (zero / "scratch_dev" / "b.bin").write_bytes(b"y" * 500)
    (zero / "ignored.txt").write_bytes(b"z" * 24)
    assert detector.main() == 0
    out = capsys.readouterr().out
    for banned in ("worktree remove", "worktree prune", "--force", "branch -D", " rm "):
        assert banned not in out, banned
    assert "TRDD-3Q2S97DT" in out
    assert "1 hold ignored files (1.5 KB) a removal would delete" in out
    doc = json.loads((_state_dir(world) / "worktree-inventory.json").read_text())
    ignored = next(w for w in doc["worktrees"] if Path(w["path"]).name == "zero")["ignored"]
    assert ignored["count"] == 2 and ignored["files"] == 3 and ignored["bytes"] == 1524
    assert ignored["truncated"] is False
    assert [t["name"] for t in ignored["top"]] == ["scratch_dev", "ignored.txt"]
    assert next(w for w in doc["worktrees"] if Path(w["path"]).name == "unm")["ignored"] is None


def test_ignored_summary_is_a_capped_lower_bound(world: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    _ignore(world, "bulk_dev/")
    bulk = world["wts"] / "zero" / "bulk_dev"
    bulk.mkdir()
    for i in range(10):
        (bulk / f"f{i}").write_bytes(b"x" * 10)
    monkeypatch.setattr(wi, "_IGNORED_WALK_MAX_FILES", 3)
    ignored = _inventory(world["main"], _fake_snapshot(), time.time())["zero"]["ignored"]
    assert ignored["truncated"] is True
    assert ignored["files"] == 2 and ignored["bytes"] == 20  # a lower bound (the folder itself cost 1), never the 100 real bytes
    monkeypatch.setattr(wi, "_IGNORED_WALK_MAX_FILES", 2000)
    full = _inventory(world["main"], _fake_snapshot(), time.time())["zero"]["ignored"]
    assert full["truncated"] is False and full["files"] == 10 and full["bytes"] == 100


def test_class_change_re_reports_unchanged_picture_repeats_once_a_day_and_partial_scan_is_quiet(
    world: dict[str, Any], detector: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = {"t": time.time() + 2 * 86400}
    monkeypatch.setattr(time, "time", lambda: clock["t"])
    assert detector.main() == 0
    assert "idle worktree(s)" in capsys.readouterr().out  # first report
    assert detector.main() == 0
    assert capsys.readouterr().out == ""  # same classes, same day: quiet
    # a partial scan refreshes ONE worktree and keeps stale copies of the rest: still the same picture
    monkeypatch.setattr(detector, "_BUDGET_S", -1.0)
    for _ in range(3):
        assert detector.main() == 0
    assert capsys.readouterr().out == ""
    monkeypatch.setattr(detector, "_BUDGET_S", 60.0)
    # zero gets a commit of its own: its CLASS changes (zero_ahead -> unmerged), so it is reported again
    _commit(world["wts"] / "zero", "own.txt")
    clock["t"] += 60
    assert detector.main() == 0
    assert "idle worktree(s)" in capsys.readouterr().out
    assert detector.main() == 0
    assert capsys.readouterr().out == ""
    # nothing changed, but a day passed: reported once more
    clock["t"] += 25 * 3600
    assert detector.main() == 0
    assert "idle worktree(s)" in capsys.readouterr().out


def _ledger_codes(main: Path) -> list[dict[str, Any]]:
    path = findings_ledger.ledger_path(main)
    if not path.exists():
        return []
    return [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()]


# Both idle thresholds: see the comment on `min_idle_hours` below.
@pytest.mark.parametrize("min_idle_hours", ["0", "100000"])
def test_unmerged_only_worktree_reaches_the_ledger_but_not_the_heartbeat(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], min_idle_hours: str
) -> None:
    # Change 5: unmerged work is recorded, yet it is no reason to print a heartbeat line.
    main, wts = _solo_repo(tmp_path, monkeypatch)
    _g("worktree", "add", "-b", "wip", str(wts / "wip"), cwd=main)
    _commit(wts / "wip", "wip.txt")
    det = _detector_for(main, monkeypatch)
    # "0": the worktree IS an idle candidate yet unmerged is not actionable, so the line stays quiet (the
    # actionable gate); "100000": nothing is idle, so only the `unmerged` rule can record it.
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_STEWARD_MIN_IDLE_HOURS", min_idle_hours)
    monkeypatch.setattr(time, "time", lambda: _REAL_TIME() + 2 * 86400)
    assert det.main() == 0
    assert capsys.readouterr().out == ""
    entries = _ledger_codes(main)
    assert [e["code"] for e in entries] == ["WORKTREE-IDLE"]
    assert entries[0]["ref"] == "TRDD-3Q2S97DT" and "1 unmerged worktree(s)" in entries[0]["msg"]
    assert "worktree remove" not in entries[0]["msg"]
    assert det.main() == 0  # same picture, same day: not recorded twice
    assert len(_ledger_codes(main)) == 1


def test_ledger_records_every_idle_class_once_each(world: dict[str, Any], detector: Any) -> None:
    assert detector.main() == 0
    entries = _ledger_codes(world["main"])
    got = sorted(e["msg"].split(" ")[1] for e in entries)
    assert got == ["detached", "dirty", "finished_by_evidence", "prunable", "unmerged", "zero_ahead"]
    # INFO, never LOW: ledger-to-card turns a recurring non-INFO row into a ticket, and this row repeats daily.
    assert all(e["code"] == "WORKTREE-IDLE" and e["sev"] == "INFO" for e in entries)  # locked is never recorded


def test_each_ahead_guard_is_covered_on_its_own(world: dict[str, Any]) -> None:
    # `facts` must not call a zero-ahead branch patch-equivalent (all([]) is True), and `classify` must
    # not trust the flag when nothing is ahead: either alone is enough, so each is checked alone.
    zero = _inventory(world["main"], _fake_snapshot(), time.time() + 2 * 86400)["zero"]
    assert zero["ahead"] == 0 and zero["all_patch_equivalent"] is False  # facts-level guard
    forged = {**zero, "all_patch_equivalent": True}
    assert wi.classify(forged) == "zero_ahead"  # classify-level guard


def test_worktree_idle_rows_are_never_pushed_into_a_session(world: dict[str, Any], detector: Any) -> None:
    # The row repeats daily; SessionStart injection (`surface_block`) must skip it, and it stays on demand.
    assert detector.main() == 0
    assert _ledger_codes(world["main"])
    assert findings_ledger.surface_block(world["main"]) == ""
    assert "WORKTREE-IDLE" in findings_ledger.NEVER_SURFACE_CODES
