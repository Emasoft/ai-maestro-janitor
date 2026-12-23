"""The memory-dispatch claim (janitor#242) — the consumed flag the system never had.

The measured failure was not "the agent read a stale file"; it was that the file it was
told to trust could CHANGE while it worked, with nothing recording that anyone had taken
the assignment. These pin the properties that make that impossible.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "lib"))

import memory_dispatch_claim as mdc  # noqa: E402
from exe_path import exe  # noqa: E402


def _dispatch(sd: Path, epoch: int, intervention: str, scope: str = "LOCAL") -> Path:
    p = sd / f"{mdc.PENDING_PREFIX}{epoch}-abcd1234.json"
    p.write_text(json.dumps({
        "marker": f"[janitor-memory-{intervention}]", "intervention": intervention,
        "scope": scope, "root": str(sd / f"{scope.lower()}-memory"), "stamped_at": epoch,
        "dispatch_id": f"{epoch}-abcd1234",
    }), encoding="utf-8")
    return p


def _claimed(sd: Path, epoch: int, intervention: str, scope: str = "LOCAL") -> Path:
    """A CLAIMED (not pending) per-dispatch record, for `expire_stale_claims` tests."""
    p = sd / f"{mdc.CLAIMED_PREFIX}{epoch}-abcd1234.json"
    p.write_text(json.dumps({
        "marker": f"[janitor-memory-{intervention}]", "intervention": intervention,
        "scope": scope, "root": str(sd / f"{scope.lower()}-memory"), "stamped_at": epoch,
        "dispatch_id": f"{epoch}-abcd1234",
    }), encoding="utf-8")
    return p


def test_claim_returns_the_oldest_dispatch_first(tmp_path):
    """Newest-first would starve the dispatch that has already waited longest."""
    _dispatch(tmp_path, 2000, "repair")
    _dispatch(tmp_path, 1000, "repair")
    got = mdc.claim_one(tmp_path, "repair")
    assert got is not None and got["dispatch_id"] == "1000-abcd1234"


def test_a_claimed_dispatch_is_never_handed_out_twice(tmp_path):
    """One assignment, one agent. The second caller must get the OTHER dispatch, not a
    second copy of the first."""
    _dispatch(tmp_path, 1000, "repair")
    _dispatch(tmp_path, 2000, "repair")
    first, second, third = (mdc.claim_one(tmp_path, "repair") for _ in range(3))
    assert first is not None and first["dispatch_id"] == "1000-abcd1234"
    assert second is not None and second["dispatch_id"] == "2000-abcd1234"
    assert third is None


def test_concurrent_claimers_never_collide(tmp_path):
    """THE measured bug, inverted: two agents live at once. `os.rename` is the atomic
    primitive that makes exactly one of them the winner for each dispatch."""
    for i in range(8):
        _dispatch(tmp_path, 1000 + i, f"chore{i}")
    with ThreadPoolExecutor(max_workers=8) as pool:
        got = [f.result() for f in [
            pool.submit(mdc.claim_one, tmp_path, f"chore{i}") for i in range(8)
        ]]
    ids = [g["dispatch_id"] for g in got if g]
    assert len(ids) == 8, "every dispatch must be claimed"
    assert len(set(ids)) == 8, f"a dispatch was handed to two claimers: {ids}"


def test_an_in_flight_claim_cannot_be_repointed_by_a_later_dispatch(tmp_path):
    """The exact janitor#242 scenario: a repair is claimed, then a consolidate is dispatched
    to the same root 367s later. The repair's own record must be byte-identical afterwards."""
    _dispatch(tmp_path, 1000, "repair")
    claimed = mdc.claim_one(tmp_path, "repair")
    assert claimed is not None
    before = Path(claimed["claimed_path"]).read_bytes()
    _dispatch(tmp_path, 1367, "consolidate")
    (tmp_path / mdc.LEGACY_NAME).write_text(json.dumps({"intervention": "consolidate"}),
                                            encoding="utf-8")
    assert Path(claimed["claimed_path"]).read_bytes() == before
    assert json.loads(before)["intervention"] == "repair"


def test_no_dispatch_means_None_and_never_a_guess(tmp_path):
    """janitor#150: an agent that guesses runs a pass nobody scheduled on a scope nobody
    chose. Absence must stay absence."""
    assert mdc.claim_one(tmp_path, "repair") is None


def test_the_legacy_single_slot_is_not_a_fallback(tmp_path):
    """Consuming it would reintroduce the clobbering bug on the one path where it matters —
    when two dispatches overlap."""
    (tmp_path / mdc.LEGACY_NAME).write_text(
        json.dumps({"intervention": "consolidate", "scope": "LOCAL", "root": str(tmp_path / "x")}),
        encoding="utf-8")
    assert mdc.claim_one(tmp_path, "consolidate") is None


def test_an_unreadable_record_is_skipped_not_consumed(tmp_path):
    """Renaming a corrupt file away would hide it from the orphan detector, turning a
    reportable fault into a silent one."""
    bad = tmp_path / f"{mdc.PENDING_PREFIX}1000-deadbeef.json"
    bad.write_text("{not json", encoding="utf-8")
    _dispatch(tmp_path, 2000, "repair")
    got = mdc.claim_one(tmp_path, "repair")
    assert got is not None and got["intervention"] == "repair"
    assert bad.is_file(), "the corrupt record must stay put for the orphan detector"


def test_claimed_records_are_pruned_too(tmp_path, monkeypatch):
    """A claim RENAMES the record out of the pending glob. Pruning only that glob would
    leak every claimed file forever into a directory nothing else sweeps — the kind of
    growth nobody notices until a state dir has ten thousand files in it."""
    sys.path.insert(0, str(_ROOT / "scripts" / "detectors"))
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "mm", _ROOT / "scripts" / "detectors" / "memory-maintenance.py")
    assert spec is not None and spec.loader is not None
    mm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mm)
    monkeypatch.setattr(mm.state, "state_dir", lambda: tmp_path)
    for i in range(mm._PENDING_KEEP + 5):
        (tmp_path / f"{mm._CLAIMED_PREFIX}{1000 + i}-abcd1234.json").write_text("{}", encoding="utf-8")
    mm._prune_old_pending()
    left = list(tmp_path.glob(f"{mm._CLAIMED_PREFIX}*.json"))
    assert len(left) == mm._PENDING_KEEP, f"claimed records not capped: {len(left)}"


# --- the legacy single-slot mirror (janitor#264 part b) ---------------------------------


def _mirror(sd: Path, p: Path) -> None:
    """Mirror a per-dispatch record into the legacy single slot, byte-for-byte — exactly what
    the scheduler does (`memory-maintenance.py::_write_pending` writes the same `text` twice)."""
    (sd / mdc.LEGACY_NAME).write_text(p.read_text(encoding="utf-8"), encoding="utf-8")


def test_claiming_retires_the_legacy_mirror_of_that_dispatch(tmp_path):
    """janitor#264(b): the mirror outlived every dispatch it described — reported still naming
    `intervention: atomize` AFTER that pass completed (3 pages atomized, report written, lint
    75 -> 35) — so a finished chore was indistinguishable from a pending one for anything
    reading the legacy path, which the installed heartbeat-protocol rule still names."""
    p = _dispatch(tmp_path, 1700000000, "atomize")
    _mirror(tmp_path, p)

    got = mdc.claim_one(tmp_path, "atomize")

    assert got is not None and got["intervention"] == "atomize"
    assert not (tmp_path / mdc.LEGACY_NAME).exists(), (
        "the mirror describes a dispatch that has now been claimed — leaving it makes a "
        "completed chore look pending forever"
    )


def test_claiming_an_older_dispatch_leaves_a_newer_mirror_alone(tmp_path):
    """The mirror always holds the NEWEST dispatch while claims run OLDEST-first, so clearing
    it blindly would strand the newer assignment for every reader that only knows the legacy
    path. Matching on dispatch_id is what makes that impossible."""
    old = _dispatch(tmp_path, 1700000000, "atomize")
    new = _dispatch(tmp_path, 1700009999, "split")
    _mirror(tmp_path, new)  # the scheduler's mirror always describes the newest
    assert old.exists()

    got = mdc.claim_one(tmp_path, "atomize")

    assert got is not None and got["intervention"] == "atomize", "oldest-first is unchanged"
    mirrored = json.loads((tmp_path / mdc.LEGACY_NAME).read_text(encoding="utf-8"))
    assert mirrored["intervention"] == "split", (
        "the mirror of a STILL-PENDING newer dispatch must survive an older claim"
    )


def test_retiring_the_mirror_did_not_make_it_claimable(tmp_path):
    """Retiring must not quietly turn the legacy slot into a fallback SOURCE. Its single-slot
    clobbering is the very bug per-dispatch records exist to fix (janitor#242), so a lone
    mirror is still handed to nobody — and still not deleted, since it names work that no
    per-dispatch record covers."""
    (tmp_path / mdc.LEGACY_NAME).write_text(
        json.dumps({"intervention": "repair", "scope": "LOCAL", "dispatch_id": "x"}),
        encoding="utf-8")

    assert mdc.claim_one(tmp_path, "repair") is None
    assert (tmp_path / mdc.LEGACY_NAME).exists()


# ---------------------------------------------------------------------------
# janitor#275 — the chore FILTER (root cause of #280 and #273)
#
# The claim was FIFO-by-age and chore-BLIND while every caller is chore-SPECIFIC:
# the heartbeat emits ONE marker and the agent it spawns loads that chore's skill.
# With a different chore at the queue head, that agent renamed an assignment it
# cannot perform out of the pool — orphaning the dispatch that WAS runnable and
# doing nothing useful itself. Measured live as a permanently wedged atomize
# dispatch (janitor#273).
# ---------------------------------------------------------------------------


def test_a_chore_filtered_claim_skips_another_chores_dispatch(tmp_path):
    """THE BUG: the queue HEAD belongs to another chore. It must be left alone, and the
    matching (younger) dispatch claimed instead — the opposite of FIFO."""
    _dispatch(tmp_path, 100, "atomize")
    _dispatch(tmp_path, 200, "consolidate")
    got = mdc.claim_one(tmp_path, "consolidate")
    assert got is not None, "a matching dispatch existed and must be claimed"
    assert got["intervention"] == "consolidate"


def test_the_skipped_dispatch_stays_claimable_by_ITS_own_chore(tmp_path):
    """The orphaning half: after the mismatched agent ran, the older dispatch must still be
    there for the agent that can actually perform it. Before the filter it had been renamed
    out of the pool and was unreachable forever."""
    _dispatch(tmp_path, 100, "atomize")
    _dispatch(tmp_path, 200, "consolidate")
    mdc.claim_one(tmp_path, "consolidate")
    still = mdc.claim_one(tmp_path, "atomize")
    assert still is not None, "the other chore's dispatch was consumed — this is janitor#273"
    assert still["intervention"] == "atomize"


def test_no_matching_chore_claims_NOTHING_rather_than_the_wrong_thing(tmp_path):
    """An agent with no work must abstain. Returning someone else's dispatch is strictly
    worse than returning None: the skill's exit-2 path reports honestly, while a wrong
    payload sends it to edit a scope nobody asked it to touch."""
    _dispatch(tmp_path, 100, "atomize")
    assert mdc.claim_one(tmp_path, "consolidate") is None
    assert mdc.claim_one(tmp_path, "atomize") is not None, "the atomize dispatch must survive"


def test_an_empty_chore_matches_nothing_now(tmp_path):
    """The chore-blind FIFO fallback is gone: a `[janitor-memory-split]` fire once
    claimed a queued `consolidate` record this way and burned 236k tokens (2026-09-15
    fleet audit). An empty chore must claim NOTHING, never fall back to FIFO."""
    _dispatch(tmp_path, 100, "atomize")
    got = mdc.claim_one(tmp_path, "")
    assert got is None
    assert mdc.claim_one(tmp_path, "atomize") is not None, "the record must still be there"


def test_is_claimable_true_for_a_freshly_written_matching_dispatch(tmp_path):
    """TRDD-LDSCQ0NU: the scheduler's write-then-verify gate must see its own write
    as claimable — this is the non-empty-pool path the acceptance criteria require
    to stay unaffected."""
    p = _dispatch(tmp_path, 100, "split")
    dispatch_id = p.name[len(mdc.PENDING_PREFIX):-len(".json")]
    assert mdc.is_claimable(tmp_path, dispatch_id, "split") is True


def test_is_claimable_false_for_a_missing_dispatch_id(tmp_path):
    """The empty-claim-pool case (janitor#300): no record on disk at all — the
    scheduler must be able to detect this and suppress its own marker."""
    assert mdc.is_claimable(tmp_path, "999-doesnotexist", "split") is False


def test_is_claimable_false_on_chore_mismatch(tmp_path):
    """A record exists but for a different chore — not claimable BY this chore's
    agent, so the marker naming this chore must not be printed either."""
    p = _dispatch(tmp_path, 100, "consolidate")
    dispatch_id = p.name[len(mdc.PENDING_PREFIX):-len(".json")]
    assert mdc.is_claimable(tmp_path, dispatch_id, "split") is False


def test_is_claimable_never_renames_the_record(tmp_path):
    """Read-only, by contract: a verification check must never itself consume the
    dispatch it is only supposed to be looking at."""
    p = _dispatch(tmp_path, 100, "atomize")
    dispatch_id = p.name[len(mdc.PENDING_PREFIX):-len(".json")]
    mdc.is_claimable(tmp_path, dispatch_id, "atomize")
    assert p.exists(), "is_claimable must not rename the pending record"
    got = mdc.claim_one(tmp_path, "atomize")
    assert got is not None, "the record must still be claimable by a real claim afterwards"


# ---------------------------------------------------------------------------
# TRDD-Q7X4M2KP — the scheduler's supersede-rename can win the race against a
# peer's `claim_one`: it reads the payload fine, then loses ITS OWN rename
# because the scheduler already renamed the file out from under it. The
# `except OSError: continue` guarding that rename must swallow the loss and
# move on to the next candidate rather than raise.
# ---------------------------------------------------------------------------


def test_claim_one_skips_a_record_superseded_under_it(tmp_path, monkeypatch):
    """A stale record is renamed away (simulating the scheduler's supersede)
    exactly when `claim_one` tries to claim it — `claim_one` must not raise, and
    must fall through to the next (still-pending) candidate instead."""
    stale = _dispatch(tmp_path, 100, "split")
    _dispatch(tmp_path, 200, "split")

    real_rename = os.rename

    def _flaky_rename(src, dst):
        if Path(src) == stale:
            raise OSError("simulated: superseded out from under the claim")
        return real_rename(src, dst)

    monkeypatch.setattr(os, "rename", _flaky_rename)

    got = mdc.claim_one(tmp_path, "split")

    assert got is not None, "claim_one must not raise on the lost race"
    assert got["dispatch_id"] == "200-abcd1234", "must fall through to the next candidate"
    assert stale.is_file(), "the superseded-away record was never actually renamed by claim_one"


# ---------------------------------------------------------------------------
# TRDD-N1CPV1QV — the claim script must be told the scheduler's actual state
# dir, not resolve one of its own from cwd. Parts (c)/(d)/(e).
# ---------------------------------------------------------------------------

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "memory_dispatch_claim.py"


def _run_cli(args: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        capture_output=True, text=True, env=full_env,
    )


def test_rejects_empty_state_dir_argument():
    """An EXPLICITLY empty --state-dir must be a distinct error, never a silent
    fallback to cwd resolution (part (c))."""
    proc = _run_cli(["--chore", "repair", "--state-dir", ""])
    assert proc.returncode == 4, proc.stderr
    assert "empty" in proc.stderr


def test_refuses_when_state_dir_unresolved_and_no_pool(tmp_path):
    """No --state-dir given AND the cwd-resolved directory holds zero
    `memory-maint-*` files of either kind gets its OWN exit code, distinct from
    the ordinary 'nothing claimable' exit 2 (part (d))."""
    proc = _run_cli(["--chore", "repair"], env={"CLAUDE_PROJECT_DIR": str(tmp_path)})
    assert proc.returncode == 3, proc.stderr
    assert "no memory-maintenance state at all" in proc.stderr


def test_explicit_state_dir_with_no_pool_also_exits_3(tmp_path):
    """The same empty directory, reached via an EXPLICIT --state-dir, must ALSO
    exit 3 (part (e)) — a scheduler always writes its record before emitting the
    marker, so a state dir with zero memory-maint-* files is wrong however it was
    obtained. Previously this silently returned the ordinary 'nothing claimable'
    exit 2, which is exactly the code a verbatim-placeholder --state-dir produced
    (TRDD-N1CPV1QV part (e)) — a wrong path must never look like a correct abstain."""
    proc = _run_cli(["--chore", "repair", "--state-dir", str(tmp_path)])
    assert proc.returncode == 3, proc.stderr
    assert "--state-dir given" in proc.stderr


def test_explicit_placeholder_like_state_dir_exits_3_not_2():
    """A skill that pasted its literal spawn-prompt placeholder verbatim as
    --state-dir must exit 3, not the 'nothing claimable' exit 2 every skill
    treats as a correct abstain."""
    placeholder = "<the absolute path from the STATE_DIR=<path> line of your spawn prompt>"
    proc = _run_cli(["--chore", "repair", "--state-dir", placeholder])
    assert proc.returncode == 3, proc.stderr
    assert "--state-dir given" in proc.stderr


def test_claim_with_empty_chore_exits_2():
    """An empty --chore must be refused (argparse `choices=CHORES`) before any
    state-dir work runs — no chore-blind fallback from the CLI either."""
    proc = _run_cli(["--chore", ""])
    assert proc.returncode == 2, proc.stderr


def test_claim_with_a_chore_that_has_no_pending_record_hands_out_nothing(tmp_path):
    """A chore with no matching record must abstain even while another chore's
    dispatch sits right there in the same pool — never the wrong thing."""
    _dispatch(tmp_path, 100, "atomize")
    proc = _run_cli(["--chore", "consolidate", "--state-dir", str(tmp_path)])
    assert proc.returncode == 2, proc.stderr
    assert "no claimable memory-maintenance dispatch" in proc.stderr


def test_claim_one_refuses_a_foreign_state_dir(tmp_path):
    """A dispatch record whose payload `state_dir` names a DIFFERENT directory than
    the one the claim step was actually invoked on must be refused — distinct
    exception, record left untouched and still pending (part (e))."""
    foreign = _dispatch(tmp_path, 100, "split")
    payload = json.loads(foreign.read_text(encoding="utf-8"))
    payload["state_dir"] = "/some/other/project/.janitor/state"
    foreign.write_text(json.dumps(payload), encoding="utf-8")

    expected = tmp_path.resolve()
    try:
        mdc.claim_one(tmp_path, "split", expected_state_dir=expected)
        raised = False
    except mdc.StateDirMismatch:
        raised = True
    assert raised, "a foreign state_dir must raise StateDirMismatch, not silently skip"
    assert foreign.is_file(), "the mismatched record must be left untouched, still pending"


def test_claim_one_accepts_state_dir_through_a_symlink(tmp_path):
    """The comparison is normalised via `Path.resolve()` on both sides, so a claim
    invoked through a SYMLINKED pool directory still succeeds."""
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    _dispatch(real_dir, 100, "split")
    for p in real_dir.glob(f"{mdc.PENDING_PREFIX}*.json"):
        payload = json.loads(p.read_text(encoding="utf-8"))
        payload["state_dir"] = str(real_dir.resolve())
        p.write_text(json.dumps(payload), encoding="utf-8")

    link_dir = tmp_path / "link"
    link_dir.symlink_to(real_dir)

    got = mdc.claim_one(link_dir, "split", expected_state_dir=link_dir.resolve())
    assert got is not None, "a symlinked pool directory must still claim successfully"


def test_claim_one_accepts_a_record_with_no_state_dir_field(tmp_path):
    """An older-version payload with no `state_dir` field at all is a version gap,
    not evidence of a wrong directory — accepted, never refused."""
    _dispatch(tmp_path, 100, "split")  # helper never sets state_dir
    got = mdc.claim_one(tmp_path, "split", expected_state_dir=tmp_path.resolve())
    assert got is not None, "a missing state_dir field must never refuse the claim"


# ---------------------------------------------------------------------------
# `expire_stale_claims` (janitor#242, 2026-09-15 fleet audit + adversarial review):
# a claim has no "consumed" flag once its agent dies, so age alone must never be
# proof of death — a real pass can legitimately hold a claim past its own cadence.
# ---------------------------------------------------------------------------


def _fixed_cadence(monkeypatch, seconds: float = 100.0) -> None:
    """Pin every chore's cadence to a small fixed value so the 6h floor is what
    actually governs — deterministic regardless of this host's real memory-settings
    (a fresh checkout defaults `repair_per_day` to 1/day = 86400s, which would make
    these tests pass or fail depending on whatever settings the running machine has)."""
    monkeypatch.setattr(mdc.memory_settings, "interval_s_for", lambda chore: seconds)


def test_expire_stale_claims_leaves_a_young_claim_alone(tmp_path, monkeypatch):
    """Younger than the 6h floor (`_STALE_CLAIM_FLOOR_S`) must never be touched,
    however short its own chore's cadence."""
    _fixed_cadence(monkeypatch)
    p = _claimed(tmp_path, 1_000_000, "repair")
    acted = mdc.expire_stale_claims(tmp_path, now=1_000_000 + 500, max_age_s=0)
    assert acted == []
    assert p.is_file()


def test_expire_stale_claims_expires_a_dead_claim_with_no_report(tmp_path, monkeypatch):
    """Past the floor with no finishing report on disk: the owning agent is presumed
    dead — renamed to memory-maint-expired-<id>.json so the next scheduler pass can
    re-dispatch it."""
    _fixed_cadence(monkeypatch)
    epoch = 1_000_000
    p = _claimed(tmp_path, epoch, "repair")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]

    acted = mdc.expire_stale_claims(tmp_path, now=epoch + 30_000, max_age_s=0)

    assert len(acted) == 1
    assert acted[0]["status"] == "expired" and acted[0]["dispatch_id"] == dispatch_id
    assert not p.exists()
    assert (tmp_path / f"{mdc.EXPIRED_PREFIX}{dispatch_id}.json").is_file()


def test_expire_stale_claims_never_looks_at_reports_anymore(tmp_path, monkeypatch):
    """janitor#242 adversarial review: a finishing report used to be read as proof of
    completion, but the correlation was by filename coincidence, not a primary key — a
    split report's `<ts>-split-<scope>-<page-slug>.md` shape never matches it, a manual
    run writes the identical shape as a scheduled one, and the scope's case can differ.
    A report on disk (however plausible) must no longer mark a claim DONE — only an
    explicit `complete_claim` by dispatch_id does that now."""
    _fixed_cadence(monkeypatch)
    project = tmp_path / "project"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    epoch = 1_000_000
    p = _claimed(state_dir, epoch, "repair")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]
    reports_dir = project / "reports_dev" / "janitor-memory-subconscious-agent"
    reports_dir.mkdir(parents=True)
    ts = datetime.fromtimestamp(epoch + 100, tz=timezone.utc).strftime("%Y%m%d_%H%M%S+0000")
    (reports_dir / f"{ts}-repair-local.md").write_text("done", encoding="utf-8")

    acted = mdc.expire_stale_claims(state_dir, now=epoch + 30_000, max_age_s=0)

    assert len(acted) == 1
    assert acted[0]["status"] == "expired" and acted[0]["dispatch_id"] == dispatch_id
    assert (state_dir / f"{mdc.EXPIRED_PREFIX}{dispatch_id}.json").is_file()


def test_expire_stale_claims_local_cadence_faster_than_floor_still_waits_for_floor(tmp_path, monkeypatch):
    """LOCAL cadence 4h, factor 1 (`cadence_threshold` = 4h) → the record must still
    survive to the 6h `_STALE_CLAIM_FLOOR_S`, not expire at 4h — the floor is a HARD
    MINIMUM regardless of how fast the record's own chore cadence is."""
    monkeypatch.setattr(mdc.memory_settings, "interval_s_for", lambda chore: 4 * 3600)
    epoch = 1_000_000
    p = _claimed(tmp_path, epoch, "repair", scope="LOCAL")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]

    just_past_cadence = mdc.expire_stale_claims(tmp_path, now=epoch + 5 * 3600, max_age_s=0)
    assert just_past_cadence == [], "must not expire at 5h — before the 6h floor"
    assert p.is_file()

    past_floor = mdc.expire_stale_claims(tmp_path, now=epoch + 6 * 3600 + 1, max_age_s=0)
    assert len(past_floor) == 1 and past_floor[0]["dispatch_id"] == dispatch_id
    assert not p.exists()

def test_expire_stale_claims_closes_from_a_finished_but_unchecked_report(tmp_path, monkeypatch):
    """A curator that finished its pass and wrote the outcome marker, but never ran
    `complete`, must be closed instead of expired (TRDD-I8AAJ3PG, EHT of janitor#238)."""
    _fixed_cadence(monkeypatch)
    project = tmp_path / "project"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    epoch = 1_000_000
    p = _claimed(state_dir, epoch, "repair")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]
    reports_dir = project / "reports_dev" / "janitor-memory-subconscious-agent"
    reports_dir.mkdir(parents=True)
    report = reports_dir / "20260916_120000+0000-repair-local.md"
    report.write_text(
        f"<!-- generated -->\nClaim: dispatch_id={dispatch_id}, scope=LOCAL,\nroot=/tmp\n"
        "\nbody\n<!-- janitor-outcome: mutation -->\n",
        encoding="utf-8",
    )
    future = epoch + 30_000
    os.utime(report, (future, future))

    acted = mdc.expire_stale_claims(state_dir, now=future, max_age_s=0)

    assert len(acted) == 1
    assert acted[0]["status"] == "closed" and acted[0]["dispatch_id"] == dispatch_id
    assert not (state_dir / f"{mdc.EXPIRED_PREFIX}{dispatch_id}.json").exists()
    done = state_dir / f"{mdc.DONE_PREFIX}{dispatch_id}.json"
    assert done.is_file()
    payload = json.loads(done.read_text(encoding="utf-8"))
    assert payload["report"] == str(report)


def test_expire_stale_claims_ignores_a_report_naming_a_different_dispatch(tmp_path, monkeypatch):
    """A report's header matching a DIFFERENT dispatch_id must never close this claim —
    proves the match is by id, not by mtime or filename alone."""
    _fixed_cadence(monkeypatch)
    project = tmp_path / "project"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    epoch = 1_000_000
    p = _claimed(state_dir, epoch, "repair")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]
    reports_dir = project / "reports_dev" / "janitor-memory-subconscious-agent"
    reports_dir.mkdir(parents=True)
    report = reports_dir / "20260916_120000+0000-repair-local.md"
    report.write_text(
        "Claim: dispatch_id=999999-zzzz9999, scope=LOCAL,\nroot=/tmp\n\n"
        "<!-- janitor-outcome: mutation -->\n",
        encoding="utf-8",
    )
    future = epoch + 30_000
    os.utime(report, (future, future))

    acted = mdc.expire_stale_claims(state_dir, now=future, max_age_s=0)

    assert len(acted) == 1
    assert acted[0]["status"] == "expired" and acted[0]["dispatch_id"] == dispatch_id
    assert (state_dir / f"{mdc.EXPIRED_PREFIX}{dispatch_id}.json").is_file()


def test_expire_stale_claims_in_flight_report_does_not_close_early(tmp_path, monkeypatch):
    """A report whose header names this dispatch but carries no outcome marker yet is a
    pass still IN FLIGHT — it must not be treated as a completion signal either way, so
    the ordinary cadence-based expiry decides (janitor#242 correction)."""
    _fixed_cadence(monkeypatch)
    project = tmp_path / "project"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    epoch = 1_000_000
    p = _claimed(state_dir, epoch, "repair")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]
    reports_dir = project / "reports_dev" / "janitor-memory-subconscious-agent"
    reports_dir.mkdir(parents=True)
    report = reports_dir / "20260916_120000+0000-repair-local.md"
    report.write_text(
        f"Claim: dispatch_id={dispatch_id}, scope=LOCAL,\nroot=/tmp\n\nstill working\n",
        encoding="utf-8",
    )
    future = epoch + 30_000
    os.utime(report, (future, future))

    acted = mdc.expire_stale_claims(state_dir, now=future, max_age_s=0)

    assert len(acted) == 1
    assert acted[0]["status"] == "expired" and acted[0]["dispatch_id"] == dispatch_id
    assert (state_dir / f"{mdc.EXPIRED_PREFIX}{dispatch_id}.json").is_file()


def test_complete_claim_renames_claimed_to_done_with_report(tmp_path):
    """The primary-key check-in: a claimed record becomes a done one, carrying the
    report path and a completion timestamp — the only way a claim is now marked finished."""
    p = _claimed(tmp_path, 1_000_000, "repair")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]

    assert mdc.complete_claim(tmp_path, dispatch_id, str(tmp_path / "report.md"), now=1_000_500) is True

    assert not p.exists()
    done = tmp_path / f"{mdc.DONE_PREFIX}{dispatch_id}.json"
    assert done.is_file()
    payload = json.loads(done.read_text(encoding="utf-8"))
    assert payload["report"] == str(tmp_path / "report.md")
    assert payload["completed_at"] == 1_000_500
    assert "outcome" not in payload


def test_complete_claim_normalizes_relative_report_against_cwd(tmp_path, monkeypatch):
    """A relative report path is stored resolved against the cwd at complete time —
    MEMPASS-REPORT-MISSING checks this path from any project's cwd, so a relative
    path recorded by a curator with a different cwd would resolve against the wrong
    project (review 2026-09-15)."""
    p = _claimed(tmp_path, 1_000_000, "repair")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]
    other_cwd = tmp_path / "cwd"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)

    assert mdc.complete_claim(tmp_path, dispatch_id, "reports/x.md") is True

    done = tmp_path / f"{mdc.DONE_PREFIX}{dispatch_id}.json"
    payload = json.loads(done.read_text(encoding="utf-8"))
    assert payload["report"] == str(other_cwd / "reports" / "x.md")


def test_complete_claim_expands_home_in_report_path(tmp_path, monkeypatch):
    """A `~`-prefixed report path is expanded to an absolute home-relative path."""
    p = _claimed(tmp_path, 1_000_000, "repair")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]
    monkeypatch.setenv("HOME", str(tmp_path))

    assert mdc.complete_claim(tmp_path, dispatch_id, "~/x/report.md") is True

    done = tmp_path / f"{mdc.DONE_PREFIX}{dispatch_id}.json"
    payload = json.loads(done.read_text(encoding="utf-8"))
    assert payload["report"] == str(tmp_path / "x" / "report.md")


def test_complete_claim_empty_report_stays_empty(tmp_path):
    """An empty report string is stored as-is, unchanged — the orphan detector's own
    missing-report check is what should flag it, not a resolved cwd path."""
    p = _claimed(tmp_path, 1_000_000, "repair")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]

    assert mdc.complete_claim(tmp_path, dispatch_id, "") is True

    done = tmp_path / f"{mdc.DONE_PREFIX}{dispatch_id}.json"
    payload = json.loads(done.read_text(encoding="utf-8"))
    assert payload["report"] == ""


def test_complete_claim_unknown_id_returns_false(tmp_path):
    """A dispatch_id naming neither a claimed nor a done record is unknown — the CLI
    must exit non-zero rather than silently succeed."""
    assert mdc.complete_claim(tmp_path, "999-doesnotexist", str(tmp_path / "report.md")) is False


def test_complete_claim_is_idempotent(tmp_path):
    """Completing an already-done id twice must succeed both times — a retry after a
    lost reply, or a duplicate `complete` call, is not an error."""
    p = _claimed(tmp_path, 1_000_000, "repair")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]
    assert mdc.complete_claim(tmp_path, dispatch_id, str(tmp_path / "report.md")) is True
    assert mdc.complete_claim(tmp_path, dispatch_id, str(tmp_path / "report.md")) is True


def test_complete_cli_prints_claim_id_last_and_completes(tmp_path):
    """End-to-end: a real claim prints a `CLAIM_ID=<id>` line a positional `grep
    '^CLAIM_ID='` can find regardless of the close-command hint printed after it
    (janitor#242 follow-up), and the `complete` subcommand (given that id + the
    report path) renames the record DONE. Nested under a per-test project dir
    (2026-09-16) — a bare `tmp_path` as `--state-dir` puts the claim step's own
    report-skeleton write at `tmp_path.parent.parent`, OUTSIDE this test's sandbox
    and shared with every other test in the same pytest run."""
    state_dir = tmp_path / "proj" / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _dispatch(state_dir, 1_000_000, "repair")
    proc = _run_cli(["--chore", "repair", "--state-dir", str(state_dir)])
    assert proc.returncode == 0, proc.stderr
    claim_id_lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("CLAIM_ID=")]
    assert len(claim_id_lines) == 1, proc.stdout
    dispatch_id = claim_id_lines[0].split("=", 1)[1]
    assert dispatch_id == "1000000-abcd1234"

    report = tmp_path / "report.md"
    report.write_text("pass notes\n<!-- janitor-outcome: noop reason=no-work -->\n", encoding="utf-8")
    proc2 = _run_cli(["complete", dispatch_id, "--state-dir", str(state_dir), "--report", str(report)])
    assert proc2.returncode == 0, proc2.stderr
    done = state_dir / f"{mdc.DONE_PREFIX}{dispatch_id}.json"
    assert done.is_file()
    payload = json.loads(done.read_text(encoding="utf-8"))
    assert payload["report"] == str(report)
    assert "outcome" not in payload


def test_claim_cli_prints_the_close_commands_but_peek_does_not(tmp_path):
    """A curator that claims and never runs `complete` leaves the claim orphaned
    (janitor#242 follow-up) — the claim step must print the exact close commands in
    its own stdout so the agent never has to remember them from a separate doc;
    `--peek` claims nothing, so it must not print them. Nested under a per-test
    project dir (2026-09-16) — see test_complete_cli_prints_claim_id_last_and_completes
    for why a bare `tmp_path` as `--state-dir` is unsafe now that a successful claim
    also writes a report skeleton at `state_dir.parent.parent`."""
    state_dir = tmp_path / "proj" / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _dispatch(state_dir, 1_000_000, "repair")
    proc = _run_cli(["--chore", "repair", "--state-dir", str(state_dir)])
    assert proc.returncode == 0, proc.stderr
    assert "CLOSE YOUR CLAIM WHEN DONE" in proc.stdout
    resolved = str(state_dir.resolve())
    assert f'complete 1000000-abcd1234 --state-dir "{resolved}"' in proc.stdout, proc.stdout
    assert f'set-report --state-dir "{resolved}" --claim-id 1000000-abcd1234' in proc.stdout, proc.stdout

    _dispatch(state_dir, 2_000_000, "repair")
    proc2 = _run_cli(["--chore", "repair", "--state-dir", str(state_dir), "--peek"])
    assert proc2.returncode == 0, proc2.stderr
    assert "CLOSE YOUR CLAIM" not in proc2.stdout



def test_claim_cli_prints_a_report_header_with_the_real_values(tmp_path):
    """The curator template used to ask the agent to retype <DISPATCH_ID>/<SCOPE>/<ROOT>
    placeholders into its own printf — a skipped step there writes the literal
    placeholder text, which matches nothing (janitor#242 follow-up). The claim step
    must print the finished header line so no transcription is needed. Nested under a
    per-test project dir (2026-09-16) — see
    test_complete_cli_prints_claim_id_last_and_completes for why."""
    state_dir = tmp_path / "proj" / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _dispatch(state_dir, 1_000_000, "repair", scope="LOCAL")
    proc = _run_cli(["--chore", "repair", "--state-dir", str(state_dir)])
    assert proc.returncode == 0, proc.stderr
    assert "REPORT FILE created with the header already written" in proc.stdout
    assert "# repair pass — LOCAL scope" in proc.stdout
    assert (
        "Claim: dispatch_id=1000000-abcd1234, scope=LOCAL, root=" + str(state_dir / "local-memory")
        in proc.stdout
    ), proc.stdout


def test_peek_does_not_print_a_report_header(tmp_path):
    """`--peek` never claims, so it must never print a header for a claim that was
    never made."""
    _dispatch(tmp_path, 1_000_000, "repair")
    proc = _run_cli(["--chore", "repair", "--state-dir", str(tmp_path), "--peek"])
    assert proc.returncode == 0, proc.stderr
    assert "REPORT HEADER" not in proc.stdout


def test_find_completion_report_matches_an_indented_claim_header(tmp_path):
    """A curator that pastes the printed header verbatim keeps its 2-space indent
    (`  Claim: dispatch_id=...`) — the matcher looks for `dispatch_id=<id>` anywhere
    in the header lines, not a line-anchored `^Claim:`, so the indent must not matter."""
    project_root = tmp_path
    state_dir = project_root / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    reports_dir = project_root / "reports_dev" / "janitor-memory-subconscious-agent"
    reports_dir.mkdir(parents=True)
    report = reports_dir / "repair-pass.md"
    report.write_text(
        "# repair pass — LOCAL scope\n"
        "  Claim: dispatch_id=1000000-abcd1234, scope=LOCAL, root=/tmp/local/memory\n"
        "<!-- janitor-outcome: noop reason=no-work -->\n",
        encoding="utf-8",
    )
    found = mdc._find_completion_report(state_dir, "1000000-abcd1234", 0)
    assert found is not None
    assert found[0] == str(report)
    assert found[1] is True


def test_complete_cli_unreadable_report_still_closes_the_claim(tmp_path):
    """A typo'd/missing `--report` path is evidence about the report, not about whether
    the pass ran — refusing to close the claim would leave it open until the 6h expiry
    and re-dispatch a pass that already finished. The claim closes; only the stderr
    line marks the report as unreadable."""
    p = _claimed(tmp_path, 1_000_000, "repair")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]
    missing_report = tmp_path / "does-not-exist.md"

    proc = _run_cli(["complete", dispatch_id, "--state-dir", str(tmp_path),
                      "--report", str(missing_report)])

    assert proc.returncode == 0, proc.stderr
    assert f"report unreadable ({missing_report})" in proc.stderr
    assert "closed as unknown" in proc.stderr
    done = tmp_path / f"{mdc.DONE_PREFIX}{dispatch_id}.json"
    assert done.is_file()
    payload = json.loads(done.read_text(encoding="utf-8"))
    assert payload["report"] == str(missing_report)
    assert not p.exists()


def test_complete_cli_unknown_id_exits_nonzero(tmp_path):
    """The CLI surface of the unknown-id case must also fail loudly, not silently."""
    report = tmp_path / "report.md"
    report.write_text("<!-- janitor-outcome: noop reason=no-work -->\n", encoding="utf-8")
    proc = _run_cli(["complete", "999-doesnotexist", "--state-dir", str(tmp_path), "--report", str(report)])
    assert proc.returncode == 2, proc.stderr


def test_every_memory_skill_passes_its_own_chore(tmp_path):
    """Pinned over the SHIPPED skills: the filter only helps if the callers use it, and a
    skill that forgets the flag silently reverts to the chore-blind bug for its chore."""
    root = Path(__file__).resolve().parents[1] / "skills"
    missing = []
    for chore in ("consolidate", "split", "repair", "atomize",
                  "retro-lesson", "conflict", "harvest"):
        text = (root / f"janitor-memory-{chore}" / "SKILL.md").read_text(encoding="utf-8")
        if "memory_dispatch_claim.py" in text and f"--chore {chore}" not in text:
            missing.append(chore)
    assert not missing, f"these skills claim without naming their chore: {missing}"


# ---------------------------------------------------------------------------
# CLAIMED-record report handoff (2026-09-15 review of 4a5d3434): the retired
# `current-claim`/`current-report` marker files duplicated state the
# `memory-maint-claimed-<id>.json` record already carries (chore, scope, id) — and
# unlinking them on an age heuristic could strand a slow-but-alive curator's only
# handle. `set-report`/`complete` now resolve straight off the CLAIMED records; no
# marker file is ever seeded or produced anywhere in this module.
# ---------------------------------------------------------------------------

def test_claim_one_writes_no_marker_file(tmp_path):
    """A successful claim leaves ONLY its own claimed record on disk — no separate
    marker file duplicating the chore/scope/id it already carries."""
    _dispatch(tmp_path, 1_000_000, "repair", scope="LOCAL")
    got = mdc.claim_one(tmp_path, "repair")
    assert got is not None
    names = [p.name for p in tmp_path.iterdir()]
    assert all("current-claim" not in n and "current-report" not in n for n in names)


def test_set_report_writes_the_report_field_onto_the_claimed_record(tmp_path, monkeypatch):
    """`set-report` naming a genuinely in-flight claim by id writes the resolved report
    path straight onto that record's `report` field."""
    p = _claimed(tmp_path, 1_000_000, "repair", scope="LOCAL")
    other_cwd = tmp_path / "cwd"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)

    rc = mdc._run_set_report(
        ["reports/x.md", "--state-dir", str(tmp_path), "--claim-id", "1000000-abcd1234"]
    )

    assert rc == 0
    stored = json.loads(p.read_text(encoding="utf-8"))
    assert stored["report"] == str(other_cwd / "reports" / "x.md")


def test_claim_then_set_report_then_complete_carries_the_report(tmp_path, monkeypatch):
    """(a) The real recipe shape (janitor#242 MEMPASS-REPORT-MISSING): claim, then
    `set-report`, then `complete`, both by id — the done record carries the absolute
    report path and the claimed record is gone."""
    monkeypatch.chdir(tmp_path)
    _dispatch(tmp_path, 1_000_000, "repair", scope="LOCAL")
    got = mdc.claim_one(tmp_path, "repair")
    assert got is not None
    report = tmp_path / "report.md"
    report.write_text("notes\n", encoding="utf-8")

    rc = mdc._run_set_report(["report.md", "--state-dir", str(tmp_path), "--claim-id", got["dispatch_id"]])
    assert rc == 0

    rc = mdc._run_complete([got["dispatch_id"], "--state-dir", str(tmp_path)])
    assert rc == 0
    done = tmp_path / f"{mdc.DONE_PREFIX}{got['dispatch_id']}.json"
    assert done.is_file()
    recorded = json.loads(done.read_text(encoding="utf-8"))
    assert recorded.get("report") == str(tmp_path / "report.md")
    assert not (tmp_path / f"{mdc.CLAIMED_PREFIX}{got['dispatch_id']}.json").exists()


def test_set_report_without_an_id_exits_2(tmp_path):
    """(b) `set-report` never guesses which claim the report belongs to."""
    _claimed(tmp_path, 1_000_000, "repair", scope="LOCAL")

    rc = mdc._run_set_report(["report.md", "--state-dir", str(tmp_path)])

    assert rc == 2


def test_set_report_rejects_empty_scope(tmp_path):
    """(c) An explicit but empty `--scope` is a fail-fast error, never a silent
    empty-string key — that silent key is exactly what caused MEMPASS-REPORT-MISSING."""
    rc = mdc._run_set_report(
        ["report.md", "--state-dir", str(tmp_path), "--chore", "repair", "--scope", ""]
    )
    assert rc == 2


def test_complete_rejects_empty_scope(tmp_path):
    """(c) `complete --scope ""` is a fail-fast error too, for the same reason."""
    rc = mdc._run_complete(["--state-dir", str(tmp_path), "--chore", "repair", "--scope", ""])
    assert rc == 2


def test_set_report_rejects_chore_without_scope(tmp_path):
    """Exactly one of --chore/--scope given is always an error — never a silent
    fall-through that resolves the other from the ambiguity path."""
    rc = mdc._run_set_report(["report.md", "--state-dir", str(tmp_path), "--chore", "repair"])
    assert rc == 2


def test_complete_rejects_scope_without_chore(tmp_path):
    """Same mismatch guard on `complete`, the other way round: --scope with no --chore."""
    rc = mdc._run_complete(["--state-dir", str(tmp_path), "--scope", "LOCAL"])
    assert rc == 2


def test_complete_without_id_refuses_even_with_one_claim_in_flight(tmp_path):
    """janitor#385: "the only claim in flight" may be another pass's claim."""
    p = _claimed(tmp_path, 1_000_000, "repair", scope="LOCAL")

    rc = mdc._run_complete(["--state-dir", str(tmp_path)])

    assert rc == 2
    assert p.is_file()


def test_complete_with_no_id_and_no_claim_in_flight_exits_2(tmp_path):
    """No dispatch_id given and no claimed record on disk -> a clear exit 2, not a
    silent no-op or a crash."""
    rc = mdc._run_complete(["--state-dir", str(tmp_path)])
    assert rc == 2


def test_complete_with_two_in_flight_claims_closes_only_the_named_one(tmp_path):
    """(b) TWO curators in flight on the same state_dir -> `complete <id>` closes that one
    and leaves the other; the id-less form refuses."""
    p1 = _claimed(tmp_path, 1_000_000, "repair", scope="LOCAL")
    id1 = p1.name[len(mdc.CLAIMED_PREFIX):-len(".json")]
    p2 = _claimed(tmp_path, 1_000_001, "atomize", scope="PROJECT")
    id2 = p2.name[len(mdc.CLAIMED_PREFIX):-len(".json")]

    proc = _run_cli(["complete", "--state-dir", str(tmp_path)])
    assert proc.returncode == 2
    assert "CLAIM_ID" in proc.stderr

    rc = mdc._run_complete([id2, "--state-dir", str(tmp_path)])
    assert rc == 0
    assert (tmp_path / f"{mdc.DONE_PREFIX}{id2}.json").is_file()
    assert not (tmp_path / f"{mdc.DONE_PREFIX}{id1}.json").is_file()


def test_complete_derives_report_from_the_claimed_record(tmp_path, monkeypatch):
    """No `--report` given -> the report `set-report` wrote onto the CLAIMED record is
    what gets closed with."""
    monkeypatch.chdir(tmp_path)
    p = _claimed(tmp_path, 1_000_000, "repair", scope="LOCAL")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]
    report = tmp_path / "report.md"
    report.write_text("notes\n", encoding="utf-8")
    rc = mdc._run_set_report(
        ["report.md", "--state-dir", str(tmp_path), "--claim-id", dispatch_id]
    )
    assert rc == 0

    rc = mdc._run_complete([dispatch_id, "--state-dir", str(tmp_path)])

    assert rc == 0
    done = tmp_path / f"{mdc.DONE_PREFIX}{dispatch_id}.json"
    payload = json.loads(done.read_text(encoding="utf-8"))
    assert payload["report"] == str(tmp_path / "report.md")


def test_complete_with_no_report_and_none_recorded_closes_as_empty(tmp_path):
    """No `--report` given and the record never had one written -> the claim still
    closes, with an empty report string (same as an explicit empty `--report`)."""
    p = _claimed(tmp_path, 1_000_000, "repair", scope="LOCAL")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]

    rc = mdc._run_complete([dispatch_id, "--state-dir", str(tmp_path)])

    assert rc == 0
    done = tmp_path / f"{mdc.DONE_PREFIX}{dispatch_id}.json"
    payload = json.loads(done.read_text(encoding="utf-8"))
    assert payload["report"] == ""


def test_complete_explicit_report_overrides_the_recorded_one(tmp_path):
    """(f) An explicit --report always wins over whatever `set-report` already wrote
    onto the record — and says so on stderr when the two disagree."""
    p = _claimed(tmp_path, 1_000_000, "repair", scope="LOCAL")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]
    rc = mdc._run_set_report(
        ["/wrong/report.md", "--state-dir", str(tmp_path), "--claim-id", dispatch_id]
    )
    assert rc == 0
    report = tmp_path / "report.md"
    report.write_text("notes\n", encoding="utf-8")

    proc = _run_cli(["complete", dispatch_id, "--state-dir", str(tmp_path), "--report", str(report)])

    assert proc.returncode == 0, proc.stderr
    assert "overrides the record's own report" in proc.stderr
    done = tmp_path / f"{mdc.DONE_PREFIX}{dispatch_id}.json"
    payload = json.loads(done.read_text(encoding="utf-8"))
    assert payload["report"] == str(report)


def test_complete_fast_path_survives_a_prior_completed_chore(tmp_path):
    """Regression: after ONE chore+scope has already been claimed and completed, a fresh
    claim of a DIFFERENT chore+scope still closes by its own id."""
    _dispatch(tmp_path, 1_000_000, "repair", scope="LOCAL")
    got1 = mdc.claim_one(tmp_path, "repair")
    assert got1 is not None
    report1 = tmp_path / "r1.md"
    report1.write_text("x\n", encoding="utf-8")
    assert mdc.complete_claim(tmp_path, got1["dispatch_id"], str(report1)) is True

    _dispatch(tmp_path, 1_000_001, "atomize", scope="PROJECT")
    got2 = mdc.claim_one(tmp_path, "atomize")
    assert got2 is not None
    report2 = tmp_path / "r2.md"
    report2.write_text("y\n", encoding="utf-8")

    rc = mdc._run_complete([got2["dispatch_id"], "--state-dir", str(tmp_path), "--report", str(report2)])

    assert rc == 0
    done = tmp_path / f"{mdc.DONE_PREFIX}{got2['dispatch_id']}.json"
    assert done.is_file()


# ---------------------------------------------------------------------------
# janitor#385: a claim's age counts from the CLAIM, and the close step names the claim
# id — never "the one claim in flight", which may be another pass's.
# ---------------------------------------------------------------------------

def test_an_old_dispatch_claimed_now_is_not_expired(tmp_path, monkeypatch):
    """A dispatch stamped 8 days ago and claimed now is minutes old, not dead."""
    _fixed_cadence(monkeypatch)
    _dispatch(tmp_path, 1_000_000, "consolidate")
    claimed_at = 1_000_000 + 706_571
    got = mdc.claim_one(tmp_path, "consolidate", now=claimed_at)
    assert got is not None

    assert mdc.expire_stale_claims(tmp_path, now=claimed_at + 500, max_age_s=0) == []
    record = json.loads((tmp_path / f"{mdc.CLAIMED_PREFIX}{got['dispatch_id']}.json").read_text(encoding="utf-8"))
    assert record["claimed_at"] == claimed_at
    assert record["stamped_at"] == 1_000_000  # provenance of the dispatch is untouched


def test_an_old_claim_still_expires_by_its_claim_age(tmp_path, monkeypatch):
    """The other direction: `claimed_at` must not make a claim immortal."""
    _fixed_cadence(monkeypatch)
    _dispatch(tmp_path, 1_000_000, "repair")
    got = mdc.claim_one(tmp_path, "repair", now=2_000_000)
    assert got is not None

    acted = mdc.expire_stale_claims(tmp_path, now=2_000_000 + 30_000, max_age_s=0)

    assert [(a["status"], a["age_s"]) for a in acted] == [("expired", 30_000)]


def test_complete_without_an_id_never_touches_any_record(tmp_path):
    """Another chore's claim in flight and an old expired record of the asked chore:
    neither the id-less form nor the chore/scope form may close either one."""
    other = _claimed(tmp_path, 1_000_000, "harvest", scope="PROJECT")
    expired = tmp_path / f"{mdc.EXPIRED_PREFIX}900000-abcd1234.json"
    expired.write_text(other.read_text(encoding="utf-8").replace("harvest", "consolidate"), encoding="utf-8")

    assert mdc._run_complete(["--state-dir", str(tmp_path)]) == 2
    assert mdc._run_complete(
        ["--state-dir", str(tmp_path), "--chore", "consolidate", "--scope", "PROJECT"]
    ) == 2
    assert mdc._run_set_report(["report.md", "--state-dir", str(tmp_path)]) == 2
    assert other.is_file() and expired.is_file()
    assert "report" not in json.loads(other.read_text(encoding="utf-8"))
    assert not list(tmp_path.glob(f"{mdc.DONE_PREFIX}*"))


def test_report_path_by_claim_id_never_returns_another_claims_report(tmp_path, capsys):
    """Own claim expired, a second claim of the SAME chore in flight: the id still reads
    back this pass's own report."""
    mine = _claimed(tmp_path, 1_000_000, "repair", scope="LOCAL")
    theirs = _claimed(tmp_path, 2_000_000, "repair", scope="PROJECT")
    for record, name in ((mine, "mine.md"), (theirs, "theirs.md")):
        data = json.loads(record.read_text(encoding="utf-8"))
        data["report"] = str(tmp_path / name)
        record.write_text(json.dumps(data), encoding="utf-8")
    mine.rename(tmp_path / f"{mdc.EXPIRED_PREFIX}1000000-abcd1234.json")

    rc = mdc._run_report_path(["--state-dir", str(tmp_path), "--chore", "repair", "--claim-id", "1000000-abcd1234"])

    assert rc == 0
    assert capsys.readouterr().out.strip() == str(tmp_path / "mine.md")


# ---------------------------------------------------------------------------
# A claim `expire_stale_claims` already reclaimed is still completable (2026-09-15
# review of 4a5d3434: a pass that reaches `complete` always closes cleanly, whichever
# pool — CLAIMED or EXPIRED — its record currently sits in).
# ---------------------------------------------------------------------------

def test_expired_claim_can_still_be_completed_by_its_id(tmp_path, monkeypatch):
    """(d) claim expires (age exceeds cadence) -> `set-report` still refuses (it only ever
    targets a live CLAIMED record) but `complete <id>` succeeds against the EXPIRED record:
    a pass that finished can always close its own record."""
    _fixed_cadence(monkeypatch)
    epoch = 1_000_000
    p = _claimed(tmp_path, epoch, "repair", scope="LOCAL")
    dead_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]

    acted = mdc.expire_stale_claims(tmp_path, now=epoch + 30_000, max_age_s=0)
    assert len(acted) == 1 and acted[0]["dispatch_id"] == dead_id
    assert not p.exists()
    expired_path = tmp_path / f"{mdc.EXPIRED_PREFIX}{dead_id}.json"
    assert expired_path.is_file()

    rc = mdc._run_set_report(["report.md", "--state-dir", str(tmp_path), "--claim-id", dead_id])
    assert rc == 2  # set-report only ever targets a live CLAIMED record

    report = tmp_path / "report.md"
    report.write_text("notes\n", encoding="utf-8")
    proc = _run_cli(["complete", dead_id, "--state-dir", str(tmp_path), "--report", str(report)])

    assert proc.returncode == 0, proc.stderr
    assert not expired_path.exists()
    done = tmp_path / f"{mdc.DONE_PREFIX}{dead_id}.json"
    assert done.is_file()


def test_expired_claim_argless_complete_still_exits_2(tmp_path, monkeypatch):
    """(d) An argument-less `complete` never reaches into the EXPIRED pool — the
    fallback is only for the explicit --chore/--scope form, so a claim that has
    already expired stays a clean exit 2 for the plain arg-less call."""
    _fixed_cadence(monkeypatch)
    epoch = 1_000_000
    p = _claimed(tmp_path, epoch, "repair", scope="LOCAL")
    mdc.expire_stale_claims(tmp_path, now=epoch + 30_000, max_age_s=0)
    assert not p.exists()

    rc = mdc._run_complete(["--state-dir", str(tmp_path)])

    assert rc == 2


def test_set_report_against_a_vanished_claim_exits_2(tmp_path):
    """(e) The named record is no longer claimed (e.g. a concurrent `complete` of the
    same id) -> `set-report` exits 2 rather than silently recreating the record."""
    p = _claimed(tmp_path, 1_000_000, "repair", scope="LOCAL")
    dispatch_id = p.name[len(mdc.CLAIMED_PREFIX):-len(".json")]
    p.unlink()

    rc = mdc._run_set_report(["report.md", "--state-dir", str(tmp_path), "--claim-id", dispatch_id])

    assert rc == 2
    assert not p.exists()


def test_no_marker_files_are_ever_seeded_or_produced(tmp_path):
    """(g) The retired `current-claim`/`current-report` marker shape must never
    reappear on disk across a full claim -> set-report -> complete cycle."""
    _dispatch(tmp_path, 1_000_000, "repair", scope="LOCAL")
    got = mdc.claim_one(tmp_path, "repair")
    assert got is not None
    mdc._run_set_report(["report.md", "--state-dir", str(tmp_path)])
    mdc._run_complete(["--state-dir", str(tmp_path)])
    names = [p.name for p in tmp_path.iterdir()]
    assert all("current-claim" not in n and "current-report" not in n for n in names)


def test_claim_cli_creates_report_skeleton_with_header(tmp_path):
    """(a) A successful claim creates the report file up front, at the documented path,
    with the three header lines the curator would otherwise have to type itself."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _dispatch(state_dir, 1_000_000, "repair", scope="LOCAL")

    proc = _run_cli(["--chore", "repair", "--state-dir", str(state_dir)])
    assert proc.returncode == 0, proc.stderr

    reports_dir = project / "reports_dev" / "janitor-memory-subconscious-agent"
    files = sorted(reports_dir.glob("*-repair-local.md"))
    assert len(files) == 1, files
    text = files[0].read_text(encoding="utf-8")
    lines = text.splitlines()
    assert lines[0].startswith("<!-- generated:")
    assert lines[1] == "# repair pass — LOCAL scope"
    assert lines[2] == "Claim: dispatch_id=1000000-abcd1234, scope=LOCAL, root=" + str(state_dir / "local-memory")


def test_claim_cli_records_skeleton_path_on_claimed_record(tmp_path):
    """(b) The skeleton path lands on the CLAIMED record's `report` field exactly the
    way `set-report` would record it (absolutized, via `_write_report_on_claimed`)."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _dispatch(state_dir, 1_000_000, "repair", scope="LOCAL")

    proc = _run_cli(["--chore", "repair", "--state-dir", str(state_dir)])
    assert proc.returncode == 0, proc.stderr

    claimed = json.loads(
        (state_dir / f"{mdc.CLAIMED_PREFIX}1000000-abcd1234.json").read_text(encoding="utf-8")
    )
    reports_dir = project / "reports_dev" / "janitor-memory-subconscious-agent"
    expected = next(reports_dir.glob("*-repair-local.md"))
    assert claimed["report"] == str(expected)


def test_claim_cli_prints_report_file_line(tmp_path):
    """(c) `REPORT_FILE=<path>` is printed on its own greppable line after CLAIM_ID."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _dispatch(state_dir, 1_000_000, "repair", scope="LOCAL")

    proc = _run_cli(["--chore", "repair", "--state-dir", str(state_dir)])
    assert proc.returncode == 0, proc.stderr

    report_lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("REPORT_FILE=")]
    assert len(report_lines) == 1, proc.stdout
    assert Path(report_lines[0].split("=", 1)[1]).is_file()
    assert "REPORT FILE created with the header already written" in proc.stdout


def test_claim_cli_peek_creates_no_report_file(tmp_path):
    """(d) `--peek` never claims, so it must never create a report skeleton either."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _dispatch(state_dir, 1_000_000, "repair", scope="LOCAL")

    proc = _run_cli(["--chore", "repair", "--state-dir", str(state_dir), "--peek"])
    assert proc.returncode == 0, proc.stderr
    assert not (project / "reports_dev").exists()


def test_find_completion_report_matches_claim_skeleton_only_after_outcome_marker(tmp_path):
    """(e) The claim-step's own skeleton is found by `_find_completion_report` right
    away (its header matches, like any claim-time header would), but with
    `has_outcome_marker=False` until the chore skill appends its outcome marker — the
    caller must not treat a header-only match as a close (janitor#242's own
    correction)."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _dispatch(state_dir, 1_000_000, "repair", scope="LOCAL")

    proc = _run_cli(["--chore", "repair", "--state-dir", str(state_dir)])
    assert proc.returncode == 0, proc.stderr
    reports_dir = project / "reports_dev" / "janitor-memory-subconscious-agent"
    skeleton = next(reports_dir.glob("*-repair-local.md"))

    before = mdc._find_completion_report(state_dir, "1000000-abcd1234", 0)
    assert before == (str(skeleton), False)

    skeleton.write_text(
        skeleton.read_text(encoding="utf-8") + "<!-- janitor-outcome: mutation -->\n",
        encoding="utf-8",
    )
    found = mdc._find_completion_report(state_dir, "1000000-abcd1234", 0)
    assert found == (str(skeleton), True)

def test_find_completion_report_prefers_the_marked_report_when_two_match(tmp_path):
    """(f) Two reports for one dispatch_id, both newer than stamped_at, only one carries
    the outcome marker -> the marked path with `True` (the marker disambiguates the
    claim-step skeleton from an old-template curator's duplicate header). The marked
    file is named to sort ALPHABETICALLY FIRST (glob() results are sorted) — a buggy
    tie-break keyed on list position rather than the marker itself would return the
    wrong file here, where a position-based bug matching the previous filenames
    ("a-skeleton.md"/"b-finished.md") would not have been caught."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    reports_dir = project / "reports_dev" / "janitor-memory-subconscious-agent"
    reports_dir.mkdir(parents=True)
    marked = reports_dir / "a-finished.md"
    marked.write_text(
        "Claim: dispatch_id=1000000-abcd1234, scope=LOCAL\n<!-- janitor-outcome: mutation -->\n",
        encoding="utf-8",
    )
    unmarked = reports_dir / "b-skeleton.md"
    unmarked.write_text("Claim: dispatch_id=1000000-abcd1234, scope=LOCAL\n", encoding="utf-8")

    found = mdc._find_completion_report(state_dir, "1000000-abcd1234", 0)
    assert found == (str(marked), True)


def test_find_completion_report_two_matches_neither_marked_is_ambiguous(tmp_path):
    """(g) Two reports for one dispatch_id, neither carrying the outcome marker, is
    ambiguous -> `None` (never guess which one is the real skeleton)."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    reports_dir = project / "reports_dev" / "janitor-memory-subconscious-agent"
    reports_dir.mkdir(parents=True)
    (reports_dir / "a.md").write_text(
        "Claim: dispatch_id=1000000-abcd1234, scope=LOCAL\n", encoding="utf-8"
    )
    (reports_dir / "b.md").write_text(
        "Claim: dispatch_id=1000000-abcd1234, scope=LOCAL\n", encoding="utf-8"
    )

    assert mdc._find_completion_report(state_dir, "1000000-abcd1234", 0) is None


def test_find_completion_report_two_matches_both_marked_is_ambiguous(tmp_path):
    """(h) Two reports for one dispatch_id, BOTH carrying the outcome marker, is still
    ambiguous -> `None` (the marker disambiguates only when exactly one carries it)."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    reports_dir = project / "reports_dev" / "janitor-memory-subconscious-agent"
    reports_dir.mkdir(parents=True)
    (reports_dir / "a.md").write_text(
        "Claim: dispatch_id=1000000-abcd1234, scope=LOCAL\n<!-- janitor-outcome: mutation -->\n",
        encoding="utf-8",
    )
    (reports_dir / "b.md").write_text(
        "Claim: dispatch_id=1000000-abcd1234, scope=LOCAL\n<!-- janitor-outcome: mutation -->\n",
        encoding="utf-8",
    )

    assert mdc._find_completion_report(state_dir, "1000000-abcd1234", 0) is None


def test_claim_cli_with_a_bare_state_dir_creates_no_report_skeleton(tmp_path):
    """(i) A `--state-dir` that is not `<project>/.janitor/state` (a bare tmp dir, no
    `.janitor` ancestor) must never write a report skeleton anywhere under or above it —
    the claim still succeeds via the pre-TRDD-I8AAJ3PG "REPORT HEADER" fallback. Asserts
    the guard's own stderr line (not just the absent side effect) so this fails if a
    DIFFERENT cause (e.g. an unrelated OSError) happened to also skip the skeleton."""
    state_dir = tmp_path / "bare"
    state_dir.mkdir(parents=True)
    _dispatch(state_dir, 1_000_000, "repair", scope="LOCAL")

    proc = _run_cli(["--chore", "repair", "--state-dir", str(state_dir)])
    assert proc.returncode == 0, proc.stderr
    assert "CLAIM_ID=" in proc.stdout
    assert "REPORT HEADER" in proc.stdout
    assert "REPORT_FILE=" not in proc.stdout
    assert "is not <project>/.janitor/state; no report skeleton created" in proc.stderr
    assert not any(tmp_path.rglob("reports_dev"))

def test_reports_dir_candidates_resolves_via_git_worktree_list(tmp_path):
    """(j) A plain git repo with no linked worktrees: `git worktree list` names the repo
    root itself as the sole worktree, so the candidate list collapses to ONE entry — the
    project's own reports dir (janitor#264)."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    subprocess.run([exe("git"), "-C", str(project), "init", "-q"], check=True)

    result = mdc._reports_dir_candidates(state_dir)
    assert result == [project / "reports_dev" / "janitor-memory-subconscious-agent"]


def test_reports_dir_candidates_falls_back_when_git_unavailable(tmp_path, monkeypatch):
    """(k) `git worktree list` raising (git missing from PATH, a timeout, a `.git` lock)
    must fall back to the project's own grandparent reports dir — never raise, never
    return an empty list."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)

    def _boom(*a, **k):
        raise OSError("git not found")

    monkeypatch.setattr(mdc.subprocess, "run", _boom)

    result = mdc._reports_dir_candidates(state_dir)
    assert result == [project / "reports_dev" / "janitor-memory-subconscious-agent"]


def test_skeleton_lands_at_main_checkout_when_state_dir_is_a_linked_worktree(tmp_path):
    """(k2) janitor#264, the ACTUAL divergent-root case (2026-09-16 adversarial review
    of this same TRDD: the OSError-monkeypatch test above only proves resilience in the
    common single-worktree case, where main root and grandparent already coincide — it
    is not a regression test for real worktree divergence). `CLAUDE_PROJECT_DIR`
    pointing at a LINKED worktree puts `state_dir` there too, but the report must land
    at the MAIN checkout's reports dir, because the worktree (and everything under it)
    is deleted when the branch is done while the main checkout persists."""
    main_repo = tmp_path / "main"
    subprocess.run([exe("git"), "-C", str(tmp_path), "init", "-q", "main"], check=True)
    subprocess.run([exe("git"), "-C", str(main_repo), "config", "user.email", "t@t.test"], check=True)
    subprocess.run([exe("git"), "-C", str(main_repo), "config", "user.name", "t"], check=True)
    (main_repo / "f.txt").write_text("x", encoding="utf-8")
    subprocess.run([exe("git"), "-C", str(main_repo), "add", "f.txt"], check=True)
    subprocess.run([exe("git"), "-C", str(main_repo), "commit", "-q", "-m", "init"], check=True)
    worktree = tmp_path / "wt"
    subprocess.run(
        [exe("git"), "-C", str(main_repo), "worktree", "add", "-q", str(worktree), "-b", "wtbranch"],
        check=True,
    )

    state_dir = worktree / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _dispatch(state_dir, 1_000_000, "repair", scope="LOCAL")

    proc = _run_cli(["--chore", "repair", "--state-dir", str(state_dir)])
    assert proc.returncode == 0, proc.stderr
    main_reports = main_repo / "reports_dev" / "janitor-memory-subconscious-agent"
    worktree_reports = worktree / "reports_dev" / "janitor-memory-subconscious-agent"
    assert next(main_reports.glob("*-repair-local.md"), None) is not None
    assert not worktree_reports.exists()

    found = mdc._find_completion_report(state_dir, "1000000-abcd1234", 0)
    assert found is not None
    assert found[0].startswith(str(main_reports))


def test_find_completion_report_survives_matcher_git_failure_same_root(tmp_path, monkeypatch):
    """(l) Writer resolves git normally (single-worktree repo, main root == grandparent
    here); the MATCHER's own later `git worktree list` call then fails (git missing,
    lock, timeout) — since both resolve to the same directory in this repo shape, the
    matcher must still find the report the writer correctly placed (coordinator
    amendment on the 28fcd137 review, 2026-09-16): a matcher-side git failure must never
    make an already-placed report invisible."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    subprocess.run([exe("git"), "-C", str(project), "init", "-q"], check=True)
    _dispatch(state_dir, 1_000_000, "repair", scope="LOCAL")

    proc = _run_cli(["--chore", "repair", "--state-dir", str(state_dir)])
    assert proc.returncode == 0, proc.stderr
    reports_dir = project / "reports_dev" / "janitor-memory-subconscious-agent"
    skeleton = next(reports_dir.glob("*-repair-local.md"))

    def _boom(*a, **k):
        raise OSError("git unavailable")

    monkeypatch.setattr(mdc.subprocess, "run", _boom)

    found = mdc._find_completion_report(state_dir, "1000000-abcd1234", 0)
    assert found == (str(skeleton), False)


def test_report_path_prints_the_recorded_report(tmp_path):
    """(m) `report-path` prints exactly the claim's recorded report path, so a curator
    can do `REPORT_FILE="$(... report-path ...)"` instead of retyping it (janitor#242
    follow-up, 2026-09-16)."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _dispatch(state_dir, 1_000_000, "repair", scope="LOCAL")

    claim = _run_cli(["--chore", "repair", "--state-dir", str(state_dir)])
    assert claim.returncode == 0, claim.stderr
    report_line = next(
        line for line in claim.stdout.splitlines() if line.startswith("REPORT_FILE=")
    )
    expected = report_line[len("REPORT_FILE="):]

    proc = _run_cli(["report-path", "--state-dir", str(state_dir)])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == expected + "\n"


def test_report_path_on_empty_state_dir_exits_1_with_empty_stdout(tmp_path):
    """(n) No claim in flight -> exit 1, empty stdout, one diagnostic line on stderr."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)

    proc = _run_cli(["report-path", "--state-dir", str(state_dir)])
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert proc.stderr.strip() != ""


def test_report_path_stdout_is_exactly_one_line_under_uv_run(tmp_path):
    """(o) coordinator amendment, 2026-09-16: a curator captures `REPORT_FILE` from an
    ACTUAL `uv run --script --quiet` invocation (the script's own shebang) — any stray
    uv banner/notice on stdout would corrupt the captured value just as surely as a
    resolver warning would. Assert stdout is the path and nothing else."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _dispatch(state_dir, 1_000_000, "repair", scope="LOCAL")

    claim = subprocess.run(
        [exe("uv"), "run", "--script", "--quiet", str(_SCRIPT),
         "--chore", "repair", "--state-dir", str(state_dir)],
        capture_output=True, text=True,
    )
    assert claim.returncode == 0, claim.stderr

    proc = subprocess.run(
        [exe("uv"), "run", "--script", "--quiet", str(_SCRIPT),
         "report-path", "--state-dir", str(state_dir)],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.count("\n") == 1
    assert proc.stdout.splitlines()[0] == proc.stdout.strip()


def test_report_path_with_chore_picks_that_claim_among_several(tmp_path):
    """(p) 2026-09-16 follow-up: two simultaneous curators (repair + consolidate) hold
    CLAIMED records on the SAME project at once. `report-path --chore repair` must
    print the repair claim's own report path, never the consolidate claim's — the
    exact ambiguity `_resolve_claim` would otherwise refuse with "multiple claims"."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _claimed(state_dir, 1_000_000, "repair", scope="LOCAL")
    _claimed(state_dir, 2_000_000, "consolidate", scope="LOCAL")
    (state_dir / f"{mdc.CLAIMED_PREFIX}1000000-abcd1234.json").write_text(
        json.dumps({
            "marker": "[janitor-memory-repair]", "intervention": "repair",
            "scope": "LOCAL", "root": str(project / "local-memory"), "stamped_at": 1_000_000,
            "dispatch_id": "1000000-abcd1234", "report": str(project / "repair-report.md"),
        }), encoding="utf-8",
    )
    (state_dir / f"{mdc.CLAIMED_PREFIX}2000000-abcd1234.json").write_text(
        json.dumps({
            "marker": "[janitor-memory-consolidate]", "intervention": "consolidate",
            "scope": "LOCAL", "root": str(project / "local-memory"), "stamped_at": 2_000_000,
            "dispatch_id": "2000000-abcd1234", "report": str(project / "consolidate-report.md"),
        }), encoding="utf-8",
    )

    proc = _run_cli(["report-path", "--state-dir", str(state_dir), "--chore", "repair"])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout == str(project / "repair-report.md") + "\n"


def test_report_path_with_chore_naming_no_claim_exits_1_empty_stdout(tmp_path):
    """(q) 2026-09-16 follow-up: `--chore` naming a chore with no in-flight claim at all
    must exit 1 with empty stdout — never fall back to some other chore's claim."""
    project = tmp_path / "proj"
    state_dir = project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    _claimed(state_dir, 1_000_000, "repair", scope="LOCAL")

    proc = _run_cli(["report-path", "--state-dir", str(state_dir), "--chore", "consolidate"])
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert proc.stderr.strip() != ""


def test_find_completion_report_dedupes_a_symlinked_project_root(tmp_path, monkeypatch):
    """(r) 2026-09-16 follow-up: `state_dir` lives under a SYMLINK to the real project
    root. `git worktree list` (mocked) reports the CANONICAL path, so `main_reports`
    (git-resolved) and `grandparent` (symlink-derived, from `state_dir.parent.parent`)
    are two different path STRINGS for the same physical directory. Before the fix this
    doubled every match; after it, a single skeleton report is found exactly once."""
    real_project = tmp_path / "real"
    real_project.mkdir()
    symlink_project = tmp_path / "via-symlink"
    symlink_project.symlink_to(real_project)

    state_dir = symlink_project / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    reports_dir = real_project / "reports_dev" / "janitor-memory-subconscious-agent"
    reports_dir.mkdir(parents=True)
    skeleton = reports_dir / "20260916_000000+0000-repair-local.md"
    skeleton.write_text("Claim: dispatch_id=1000000-abcd1234\n", encoding="utf-8")

    def _fake_run(*a, **k):
        return subprocess.CompletedProcess(
            a[0], 0, stdout=f"worktree {real_project}\n", stderr="",
        )

    monkeypatch.setattr(mdc.subprocess, "run", _fake_run)

    found = mdc._find_completion_report(state_dir, "1000000-abcd1234", 0)
    assert found is not None
    assert found == (str(skeleton), False)


def test_peek_with_chore_returns_the_matching_dispatch_not_the_oldest(tmp_path):
    """janitor#319: `--peek --chore B` with candidates [A, B] must name B's record."""
    _dispatch(tmp_path, 100, "conflict")
    want = _dispatch(tmp_path, 200, "consolidate")
    proc = _run_cli(["--chore", "consolidate", "--state-dir", str(tmp_path), "--peek"])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == str(want)


def test_peek_with_a_chore_that_has_no_record_reports_nothing(tmp_path):
    """janitor#319: peek of an absent chore exits 2 like a claim does, never naming another chore's record."""
    _dispatch(tmp_path, 100, "conflict")
    proc = _run_cli(["--chore", "split", "--state-dir", str(tmp_path), "--peek"])
    assert proc.returncode == 2, proc.stderr
    assert proc.stdout == ""
    assert "no claimable dispatch" in proc.stderr


def test_plain_peek_of_the_oldest_chore_is_unchanged(tmp_path):
    """Peeking the chore of the oldest record still names the oldest record."""
    first = _dispatch(tmp_path, 100, "conflict")
    _dispatch(tmp_path, 200, "conflict")
    proc = _run_cli(["--chore", "conflict", "--state-dir", str(tmp_path), "--peek"])
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == str(first)

def _dispatch_at(sd: Path, epoch: int, intervention: str, root: Path) -> Path:
    """A pending record whose `root` is a REAL directory, so the drain check can measure it."""
    p = sd / f"{mdc.PENDING_PREFIX}{epoch}-abcd1234.json"
    p.write_text(json.dumps({
        "marker": f"[janitor-memory-{intervention}]", "intervention": intervention,
        "scope": "LOCAL", "root": str(root), "stamped_at": epoch,
        "dispatch_id": f"{epoch}-abcd1234",
    }), encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# TRDD-K5F7US68 — the queue DRAINS: an aged-out record whose candidates a later pass
# already repaired must not be handed to an agent (each such spawn cost ~200k tokens to
# discover a zero). Duplicates already collapse at emit time (TRDD-Q7X4M2KP,
# tests/test_memory_maintenance.py), so only the drain lives here.
# ---------------------------------------------------------------------------


def test_an_aged_out_record_whose_candidates_were_repaired_is_dropped_not_claimed(tmp_path):
    """Stamped long ago, and the root now has nothing left to repair: claim returns None and
    the record moves to the expired pool instead of costing an agent spawn."""
    sd, root = tmp_path / "state", tmp_path / "mem"
    sd.mkdir()
    root.mkdir()
    pending = _dispatch_at(sd, 1000, "repair", root)
    assert mdc.claim_one(sd, "repair") is None
    assert not pending.exists(), "the drained record must leave the claim pool"
    assert (sd / f"{mdc.EXPIRED_PREFIX}1000-abcd1234.json").is_file(), "kept for audit, not deleted"


def test_an_aged_out_record_that_still_has_candidates_is_claimed(tmp_path):
    """Age alone never drops a record: the root still holds a page needing repair."""
    sd, root = tmp_path / "state", tmp_path / "mem"
    sd.mkdir()
    root.mkdir()
    (root / "broken.md").write_text("no frontmatter at all\n", encoding="utf-8")
    _dispatch_at(sd, 1000, "repair", root)
    got = mdc.claim_one(sd, "repair")
    assert got is not None and got["dispatch_id"] == "1000-abcd1234"


def test_a_fresh_record_with_no_candidates_is_still_claimed(tmp_path):
    """Only an AGED record is judged against today's candidates: a measurement taken now cannot
    falsify a decision taken minutes ago (the card's own retraction)."""
    sd, root = tmp_path / "state", tmp_path / "mem"
    sd.mkdir()
    root.mkdir()
    _dispatch_at(sd, int(datetime.now().timestamp()), "repair", root)
    assert mdc.claim_one(sd, "repair") is not None


def test_peek_does_not_offer_a_drained_record(tmp_path):
    """Peek and claim must agree, or a peek promises work the claim then refuses."""
    sd, root = tmp_path / "state", tmp_path / "mem"
    sd.mkdir()
    root.mkdir()
    _dispatch_at(sd, 1000, "repair", root)
    assert mdc.peek_one(sd, "repair") is None



def test_candidates_for_raising_keeps_an_aged_out_record_claimable(tmp_path, monkeypatch):
    """TRDD-K5F7US68: a failed measurement is UNKNOWN, never "drained" — the record must stay."""
    sd, root = tmp_path / "state", tmp_path / "mem"
    sd.mkdir()
    root.mkdir()
    _dispatch_at(sd, 1000, "repair", root)

    def boom(*_a, **_k):
        raise RuntimeError("size knob unresolvable")

    monkeypatch.setattr(mdc.memory_candidates_cli, "candidates_for", boom)
    assert mdc.peek_one(sd, "repair") is not None
    got = mdc.claim_one(sd, "repair")
    assert got is not None and got["dispatch_id"] == "1000-abcd1234"


def test_an_aged_out_enrich_record_is_never_drained(tmp_path):
    """`enrich` asks memgrep lint, which answers empty when memgrep is missing — an unknown
    answer, so an aged-out enrich record on an empty root stays claimable."""
    sd, root = tmp_path / "state", tmp_path / "mem"
    sd.mkdir()
    root.mkdir()
    _dispatch_at(sd, 1000, "enrich", root)
    assert mdc.peek_one(sd, "enrich") is not None
    got = mdc.claim_one(sd, "enrich")
    assert got is not None and got["dispatch_id"] == "1000-abcd1234"
