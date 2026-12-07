#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""Worktree janitor - NON-DESTRUCTIVE inventory of this project's linked worktrees (TRDD-3Q2S97DT, phase A).

It reads cheap facts for every linked worktree of the project's own repo (in use now, last
activity, uncommitted count, commits ahead and patch-equivalence against the default branch,
locked, prunable), writes them to `<main checkout>/.janitor/state/worktree-inventory.json`, and
prints at most ONE line when some worktree is idle. It never removes, prunes, locks or modifies a
worktree or a branch, and it no longer prints any `git worktree remove --force` suggestion: the
old "merged into origin/main, run remove --force" advice deleted every ignored file of the
worktree (reports_dev, local cards) which git cannot restore.

Owner rulings the design follows (TRDD-3Q2S97DT approval log): "its not a question of time" (age
only decides whether to look, never that a worktree is finished), and when the evidence is
insufficient the project's own main agent is asked - a later phase; this phase only records.

Each project acts only on its own worktrees: the main checkout is resolved with
`trdd_common._main_checkout_root` and the lock, the seen-file and the inventory live in THAT
checkout's `.janitor/state`, so a session running inside a linked worktree and one in the main
checkout share one lock and one inventory instead of racing.

A repo with hundreds of worktrees cannot be scanned inside one run: a resume cursor
(`worktree-inventory-cursor`, the PATH of the next worktree to scan) lets each run continue where
the last stopped, and worktrees not refreshed keep a STALE copy of their previous inventory entry
(`candidate` False, `in_use` None, `stale` True), so successive runs cover the whole list.

The inventory is a lead, never authority: a later phase must re-check every fact at the moment of
action and never trust `candidate` or `in_use` read from the file.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import dedupe  # noqa: E402
import findings_ledger  # noqa: E402
import state  # noqa: E402
import worktree_inventory as wi  # noqa: E402

try:
    import fcntl
except ImportError:  # Windows: no flock; `main` then scans without the single-scan lock
    fcntl = None  # type: ignore[assignment]

_NAME = "worktree-janitor"
_DEFAULT_MIN_IDLE_HOURS = 6.0
# Overall budget for building the facts of the worktrees: the heartbeat must never be held by a
# repo with many slow worktrees. The detector timeout is 120 s and the clock starts BEFORE
# `wi.main_checkout` (so it covers that too), so 60 s leaves room for the fixed work (worktree
# list, default branch, process snapshot) and for the one git call in flight when the deadline
# passes (each call is bounded to 5 s). Hitting it marks the inventory partial; the resume cursor
# continues from the next worktree on the following run.
_BUDGET_S = 60.0
# One knob for 'minimum seconds between worktree scans': the dispatcher applies it per session,
# this stamp per repository across sessions.
_DEFAULT_MIN_SCAN_S = 900.0
_STAMP_NAME = "worktree-inventory.last-run"


def _min_idle_s() -> float:
    raw = os.environ.get("CLAUDE_PLUGIN_OPTION_WORKTREE_STEWARD_MIN_IDLE_HOURS", "")
    try:
        hours = float(raw) if raw.strip() else _DEFAULT_MIN_IDLE_HOURS
    except ValueError:
        return _DEFAULT_MIN_IDLE_HOURS * 3600
    # WHY: nan/inf/negative would turn the idle gate into "always" or "never"; a bad value is 6.
    if not (0 <= hours < 1e6):
        hours = _DEFAULT_MIN_IDLE_HOURS
    return hours * 3600


def _summary_line(entries: list[dict[str, Any]]) -> Optional[str]:
    # Only FRESH candidates (seen this run) are counted: an entry carried over from an earlier run is
    # stale, never a candidate, and must not make the line say "N idle" about worktrees that may be
    # in use now.
    cand = [e for e in entries if e.get("candidate") is True and not e.get("stale")]
    if not cand:
        return None

    def n(cls: str) -> int:
        return sum(1 for e in cand if e.get("class") == cls)

    # WHY the ignored summary and the pointer instead of a removal command (TRDD-93VV5M1K change 3):
    # a plain `git worktree remove` deletes the ignored files (reports_dev, local cards) for good, so
    # no command is printed; the owner policy for what may be done lives in TRDD-3Q2S97DT.
    holders, total, truncated = _ignored_totals(cand)
    ignored_txt = (
        f"{holders} hold ignored files ({'>=' if truncated else ''}{_fmt_size(total)}) a removal would delete"
        if holders
        else "none hold ignored files"
    )
    return (
        f"[worktree-janitor] {len(cand)} idle worktree(s) in this project: "
        f"{n('finished_by_evidence')} finished by evidence, {n('merged')} merged, "
        f"{n('zero_ahead')} with no commits ahead, "
        f"{n('unmerged')} unmerged, {n('dirty')} dirty, {n('detached')} detached, "
        f"{n('prunable')} prunable, {n('unknown')} unknown; {ignored_txt}; "
        f"no removal is suggested, see {_POLICY_TRDD} (inventory in the janitor state folder)"
    )


# The owner policy for what may be done with a finished worktree lives in this card; every report
# points at it instead of suggesting a command (TRDD-93VV5M1K change 3).
_POLICY_TRDD = "TRDD-3Q2S97DT"
# ACTIONABLE = the owner may decide about it now: nothing left to lose in git (finished_by_evidence,
# merged), never started (zero_ahead), or a dead registration (prunable). unmerged, dirty and
# detached worktrees hold work or need a judgement: they are RECORDED (ledger, inventory) but never
# the reason a line reaches the heartbeat (TRDD-93VV5M1K change 5).
_ACTIONABLE = ("finished_by_evidence", "merged", "zero_ahead", "prunable")
# Classes recorded in the findings ledger besides every long-idle candidate: work in flight that the
# owner may have forgotten.
_LEDGER_ALWAYS = ("unmerged", "dirty")
# Classes left out of the report key: they flap with what a session is doing right now, so keying on
# them would re-report on every heartbeat.
_KEY_SKIP = ("in_use", "locked", "unknown")
_LEDGER_CODE = "WORKTREE-IDLE"
_SEEN_NAME = "worktree-janitor-seen.txt"
_LEDGER_SEEN_NAME = "worktree-janitor-ledger-seen.txt"


def _fmt_size(n: int) -> str:
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


def _ignored_totals(entries: list[dict[str, Any]]) -> tuple[int, int, bool]:
    """`(worktrees holding ignored files, bytes seen, any size truncated)` over `entries`."""
    holders = 0
    total = 0
    truncated = False
    for e in entries:
        summary = e.get("ignored")
        if not isinstance(summary, dict):
            continue
        holders += 1
        raw = summary.get("bytes")
        total += raw if isinstance(raw, int) and not isinstance(raw, bool) else 0
        truncated = truncated or bool(summary.get("truncated"))
    return holders, total, truncated


def _report_key(entries: list[dict[str, Any]], day: str) -> str:
    """Dedupe key of the heartbeat line: every worktree's CLASS plus the local day.

    WHY (TRDD-93VV5M1K change 4): the old key was the class multiset of the fresh candidates, so two
    worktrees swapping classes left it unchanged (a change never reported) and a partial scan, which
    refreshes a different subset each run, changed it every run (a report per heartbeat). Keyed on
    path=class over ALL entries (a stale entry keeps its last class), a class change re-reports at
    once, a partial scan does not, and the day makes an unchanged picture repeat at most once a day
    instead of never again.
    """
    pairs = sorted(
        f"{e.get('path')}={e.get('class')}" for e in entries if e.get("class") not in _KEY_SKIP
    )
    digest = hashlib.sha256("\n".join(pairs).encode("utf-8", "replace")).hexdigest()[:16]
    return f"inv@{digest}@{day}"


def _record_ledger(main_dir: Path, state_path: Path, entries: list[dict[str, Any]], day: str) -> None:
    """One INFO ledger entry per recorded class: unmerged, dirty and every long-idle candidate.

    WHY (TRDD-93VV5M1K change 5): the heartbeat line only carries actionable classes, so an unmerged,
    dirty or long-idle worktree used to leave no trace at all. One entry per class (not per
    worktree) keeps a repo with hundreds of worktrees from flooding the ledger, and the per-class
    key (the paths in the class plus the day) re-records when its members change and otherwise once
    a day. `record()` return value is ignored: the heartbeat line is the only stdout surface here.
    """
    by_class: dict[str, list[dict[str, Any]]] = {}
    for e in entries:
        if e.get("stale"):
            continue  # a carried-over copy is a lead about an earlier moment, never a fresh finding
        cls = str(e.get("class"))
        if cls in _KEY_SKIP:
            continue
        if e.get("candidate") is True or cls in _LEDGER_ALWAYS:
            by_class.setdefault(cls, []).append(e)
    for cls in sorted(by_class):
        members = by_class[cls]
        digest = hashlib.sha256(
            "\n".join(sorted(str(m.get("path")) for m in members)).encode("utf-8", "replace"),
        ).hexdigest()[:16]
        holders, total, truncated = _ignored_totals(members)
        ignored_txt = (
            f", {holders} hold ignored files ({'>=' if truncated else ''}{_fmt_size(total)})" if holders else ""
        )
        msg = f"{len(members)} {cls} worktree(s){ignored_txt}; no removal advised, see {_POLICY_TRDD}"
        if dedupe.emit_once(state_path / _LEDGER_SEEN_NAME, f"{cls}@{digest}@{day}", msg) is not None:
            findings_ledger.record(
                # WHY INFO and not LOW: this row re-records every day while a class stays idle, and
                # ledger-to-card turns a recurring non-INFO row into a ticket (it skips INFO).
                sev="INFO", code=_LEDGER_CODE, src=_NAME, msg=msg, ref=_POLICY_TRDD,
                project_dir=str(main_dir),
            )


def _report(main_dir: Path, state_path: Path, entries: list[dict[str, Any]], now: float) -> None:
    """Ledger records for every worktree needing a look; one heartbeat line only when one is actionable."""
    day = datetime.fromtimestamp(now).astimezone().strftime("%Y%m%d")
    _record_ledger(main_dir, state_path, entries, day)
    msg = _summary_line(entries)
    actionable = any(
        e.get("candidate") is True and not e.get("stale") and e.get("class") in _ACTIONABLE for e in entries
    )
    if msg is None or not actionable:
        return
    line = dedupe.emit_once(state_path / _SEEN_NAME, _report_key(entries, day), msg)
    if line is not None:
        print(line)


def _min_scan_s() -> float:
    raw = os.environ.get("CLAUDE_PLUGIN_OPTION_WORKTREE_JANITOR_INTERVAL", "")
    try:
        seconds = float(raw) if raw.strip() else _DEFAULT_MIN_SCAN_S
    except ValueError:
        return _DEFAULT_MIN_SCAN_S
    # WHY: nan/inf/negative or a huge value would turn the interval gate into "always" or "never";
    # a bad value is 900.
    if not (0 <= seconds < 1e9):
        seconds = _DEFAULT_MIN_SCAN_S
    return seconds


def _scanned_recently(state_path: Path) -> bool:
    """True when a scan finished less than the minimum interval ago (stamp file, epoch seconds).

    WHY (TRDD-3Q2S97DT): every session of one repo runs this detector on its own heartbeat; the
    flock only stops two scans from OVERLAPPING, not from running back to back. A missing,
    garbled or future-dated stamp (clock change) counts as "not recent" so a bad stamp can only
    cause an extra scan, never freeze the inventory.
    """
    try:
        last = float((state_path / _STAMP_NAME).read_text().strip())
    except (OSError, ValueError):  # ValueError covers UnicodeDecodeError and a non-number
        return False
    age = time.time() - last
    # WHY interval - 90 s: the stamp is written when a scan ENDS, up to _BUDGET_S (60 s) plus the
    # main-checkout probes after the dispatcher started it, so a session's own next run finds the
    # stamp younger than the interval by that much. Subtracting a fixed 90 s (not a ratio) keeps one
    # session's own cadence intact at any interval, while another session still cannot re-scan
    # right after. An interval of 90 s or less disables the cross-session gate.
    return 0 <= age < max(0.0, _min_scan_s() - 90.0)


def main() -> int:
    # WHY first: the budget clock covers `wi.main_checkout` too (up to three 5 s git probes inside
    # `trdd_common._main_checkout_root`, which sets timeout=5 on each, plus one of ours).
    started = time.monotonic()
    # WHY (TRDD-3Q2S97DT): `wi.main_checkout` reaches git through `trdd_common._main_checkout_root`,
    # not `wi._run`, so an inherited GIT_DIR would still point it at another repo. Dropping the repo
    # selectors from this process's own environment covers every git call the detector makes.
    for var in wi.GIT_REPO_SELECTORS:
        os.environ.pop(var, None)
    project_root = state.project_root()
    main_dir = wi.main_checkout(project_root)
    if main_dir is None:
        return 0

    state_path = main_dir / ".janitor" / "state"
    try:
        state_path.mkdir(parents=True, exist_ok=True)
        lock_fh = open(state_path / "worktree-janitor.lock", "a+", encoding="utf-8")
    except OSError:
        return 0
    try:
        if fcntl is None:
            # WHY: no fcntl (Windows) means no flock; skipping the lock risks two overlapping scans
            # that write the same inventory atomically (last writer wins), which is better than a
            # detector that cannot run at all. The stamp below still limits how often it scans.
            state.log_line(_NAME, "fcntl unavailable - scanning without the single-scan lock")
        else:
            try:
                fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                # WHY: another heartbeat (a session in another worktree of this repo) is scanning;
                # two scans would only repeat the work and race on the inventory file.
                return 0
        # Checked UNDER the lock, so a run that starts right after another scan finished sees
        # that scan's stamp and exits; LOCK_NB already turned away any run that overlapped it.
        if _scanned_recently(state_path):
            return 0
        return _scan(main_dir, state_path, started)
    finally:
        lock_fh.close()  # closing the descriptor releases the flock


def _read_cursor(path: Path) -> Optional[str]:
    """Path of the next linked worktree to scan; None when the file is missing, empty or garbled."""
    try:
        raw = path.read_text().rstrip("\n")
    except (OSError, ValueError):  # ValueError covers UnicodeDecodeError
        return None
    return raw or None


def _valid_entry(entry: Any) -> bool:
    """A previous entry the merge can trust the SHAPE of: dict with str path, str class, bool candidate."""
    return (
        isinstance(entry, dict)
        and isinstance(entry.get("path"), str)
        and bool(entry["path"])
        and isinstance(entry.get("class"), str)
        and isinstance(entry.get("candidate"), bool)
    )


def _read_previous(path: Path) -> dict[str, dict[str, Any]]:
    """Well-formed entries of the last inventory keyed by worktree path; {} when absent or unreadable."""
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    items = doc.get("worktrees") if isinstance(doc, dict) else None
    if not isinstance(items, list):
        return {}
    return {str(e["path"]): e for e in items if _valid_entry(e)}


def _carry_over(prev: Optional[dict[str, Any]], block: dict[str, Any]) -> Optional[dict[str, Any]]:
    """A previous entry as a STALE lead for a worktree not refreshed this run, or None to drop it.

    WHY: a carried-over `candidate: true` / `in_use: false` is a claim about an earlier moment; the
    worktree may be in use now. The copy is demoted (`candidate` False, `in_use` None, `stale`
    True) so nothing that reads the file can mistake it for a fresh fact. An entry whose head or
    git-prunable state differs from what git lists now describes another worktree (a path re-created
    since) and is dropped.
    """
    if prev is None:
        return None
    if prev.get("head") != block.get("head") or bool(prev.get("git_prunable")) != bool(block.get("prunable")):
        return None
    return {**prev, "candidate": False, "in_use": None, "stale": True}


def _scan(main_dir: Path, state_path: Path, started: float) -> int:
    deadline = started + _BUDGET_S
    now = time.time()
    blocks = wi.list_worktrees(main_dir)
    if blocks is None:
        # Logs go to the SESSION project's `.janitor/logs` BY DESIGN of `state.log_line`, not to the
        # main checkout's state folder; that is intended and kept.
        state.log_line(_NAME, "git worktree list failed - skipping")
        return 0
    linked = wi.linked_blocks(main_dir, blocks)

    # WHY resolved once here: the default branch is the same for every worktree; resolving it inside
    # `facts` spent two git calls per worktree for nothing.
    found = wi.default_branch_ref(main_dir)
    default: Optional[str] = found[0] if found else None
    default_ref: Optional[str] = found[1] if found else None
    snap = wi.process_snapshot()
    min_idle = _min_idle_s()

    inv_path = state_path / "worktree-inventory.json"
    cursor_path = state_path / "worktree-inventory-cursor"
    previous = _read_previous(inv_path)
    total = len(linked)
    # WHY the cursor is a PATH and not an index: a worktree removed before the cursor would shift
    # every later index and skip one worktree for a cycle. A path that is gone falls back to 0.
    start = 0
    cursor = _read_cursor(cursor_path)
    if cursor is not None:
        for idx, blk in enumerate(linked):
            if str(blk["path"]) == cursor:
                start = idx
                break

    # WHY a resume cursor: a repo with hundreds of worktrees cannot be scanned inside one budget.
    # Each run starts where the last one stopped (wrapping around) and refreshes as many worktrees
    # as the budget allows; the rest keep a STALE copy of their previous entry (see `_carry_over`),
    # so successive runs cover the whole list.
    fresh: dict[str, dict[str, Any]] = {}
    visited = 0
    any_partial = False
    for step in range(total):
        # WHY `visited` is checked: at least one worktree is started per run, so the cursor always
        # moves and a spent budget can never freeze the scan on the same worktree.
        if visited and time.monotonic() >= deadline:
            break
        block = linked[(start + step) % total]
        visited += 1
        f = wi.facts(main_dir, block, default, default_ref, snap, now, deadline)
        if f is None:
            continue
        if f.get("partial"):
            any_partial = True
            if _carry_over(previous.get(f["path"]), block) is not None:
                continue  # an older COMPLETE entry (kept as a stale lead) beats a half-gathered one
            f["class"] = wi.classify(f)
            f["candidate"] = False  # half the facts are missing: never a candidate
        else:
            f["class"] = wi.classify(f)
            f["candidate"] = wi.is_candidate(f, min_idle, now)
        fresh[f["path"]] = f

    # Merge in git's listing order: refreshed entries, else a stale copy of the previous entry for a
    # worktree not reached this run; a worktree git no longer lists is dropped, one never
    # inventoried is absent.
    entries: list[dict[str, Any]] = []
    for block in linked:
        key = str(block["path"])
        entry = fresh.get(key)
        if entry is None:
            entry = _carry_over(previous.get(key), block)
        if entry is not None:
            entries.append(entry)

    partial = any_partial or visited < total
    doc = {
        "generated_at": datetime.fromtimestamp(now).astimezone().strftime("%Y-%m-%dT%H:%M:%S%z"),
        "generated_at_epoch": now,
        "partial": partial,
        "refreshed_this_run": len(fresh),
        "main_checkout": str(main_dir),
        "default_branch": default,
        "process_snapshot": snap is not None,
        "min_idle_seconds": min_idle,
        "worktrees": entries,
    }
    next_path = str(linked[(start + visited) % total]["path"]) if total else ""
    try:
        # tmp + os.replace inside state.atomic_write: a reader never sees a half-written file.
        state.atomic_write(inv_path, json.dumps(doc, indent=2) + "\n")
        state.atomic_write(cursor_path, next_path + "\n")
    except OSError as exc:
        state.log_line(_NAME, f"cannot write the inventory ({exc}) - skipping")
        return 0
    # WHY the stamp is written only after a COMPLETE scan: it tells the other sessions of this repo
    # "a scan just finished" (see `_scanned_recently`); a run cut off by the budget must let the
    # next run of any session continue from the cursor at once.
    if not partial:
        try:
            state.atomic_write(state_path / _STAMP_NAME, f"{int(time.time())}\n")
        except OSError as exc:
            state.log_line(_NAME, f"cannot write the scan stamp ({exc}) - the next run scans again")

    _report(main_dir, state_path, entries, now)

    state.rotate_log_if_big(_NAME)
    return 0


if __name__ == "__main__":
    sys.exit(main())
