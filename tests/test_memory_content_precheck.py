"""Tests for memory_content_precheck — the cheap, zero-LLM filesystem prechecks
the memory-maintenance SCHEDULER uses to suppress a cadence-due-but-no-content
editorial chore before it spawns a ~240k no-op opus agent (TRDD-3XS3PDCF).

Real I/O, no mocks: each case builds a temp corpus dir with real .md files and
asserts the pure predicate. The load-bearing property under test is FAIL-OPEN —
a chore is suppressed ONLY when its idleness is cheaply proven (today: SPLIT's
size gate); everything else returns True (unchanged cadence-only behavior).
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "lib"))

import memory_content_precheck as mcp  # noqa: E402
import memory_refusals  # noqa: E402

_CAP = 36000


def _page(d: Path, name: str, size: int) -> Path:
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text("x" * size, encoding="utf-8")
    return p


def _curated(d: Path, name: str, *, tier: str | None, type_: str) -> Path:
    """Write a CURATED wikimem page with a `tier` + `metadata.type` frontmatter —
    the exact shape `is_legal_merge` reads. `tier=None` writes a RAW buffer note
    (harness-minimal frontmatter, no `tier`), which is structurally unmergeable."""
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    if tier is None:
        fm = f"---\nname: {name[:-3]}\ndescription: raw note\nmetadata:\n  type: {type_}\n---\n"
    else:
        fm = (
            f"---\nname: {name[:-3]}\ndescription: a page\nnode_type: memory\n"
            f"tier: {tier}\nmetadata:\n  type: {type_}\n---\n"
        )
    p.write_text(fm + "\nbody text.\n", encoding="utf-8")
    return p


def _curated_sized(d: Path, name: str, *, tier: str, type_: str, size: int) -> Path:
    """Like `_curated`, but the whole file is padded with filler body text to land at
    EXACTLY `size` bytes — for testing the byte-cap arithmetic in consolidate_has_work
    (janitor#210), which needs pages of a precise, controllable combined size."""
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    fm = (
        f"---\nname: {name[:-3]}\ndescription: a page\nnode_type: memory\n"
        f"tier: {tier}\nmetadata:\n  type: {type_}\n---\n\n"
    )
    assert size >= len(fm.encode("utf-8")), "size too small to hold the frontmatter"
    filler = "x" * (size - len(fm.encode("utf-8")))
    p.write_text(fm + filler, encoding="utf-8")
    assert p.stat().st_size == size
    return p


# --------------------------------------------------------------------------- #
# split_has_work — the one cheap, unambiguous size gate
# --------------------------------------------------------------------------- #

def test_split_has_work_true_when_a_page_exceeds_cap(tmp_path):
    """A page strictly larger than the cap -> there is split work."""
    _page(tmp_path, "big.md", _CAP + 1)
    assert mcp.split_has_work(tmp_path, max_bytes=_CAP) is True


def test_split_has_work_false_when_all_pages_within_cap(tmp_path):
    """Every page at or under the cap -> no split work (the observed no-op case)."""
    _page(tmp_path, "a.md", _CAP)          # exactly the cap is NOT over (strict >)
    _page(tmp_path, "b.md", _CAP - 5000)
    assert mcp.split_has_work(tmp_path, max_bytes=_CAP) is False


def test_split_has_work_false_on_empty_dir(tmp_path):
    """An empty corpus has no split work."""
    assert mcp.split_has_work(tmp_path, max_bytes=_CAP) is False


def test_split_has_work_false_on_missing_dir(tmp_path):
    """A non-existent root is not an error — it simply has no work."""
    assert mcp.split_has_work(tmp_path / "nope", max_bytes=_CAP) is False


def test_split_has_work_ignores_staging_dir(tmp_path):
    """An over-cap page inside the transaction staging dir is NOT a real candidate
    (the split skill excludes `.maint-staging/`), so it does not count as work."""
    _page(tmp_path / ".maint-staging", "staged-big.md", _CAP + 1000)
    assert mcp.split_has_work(tmp_path, max_bytes=_CAP) is False


def test_split_has_work_finds_oversized_page_in_a_subdir(tmp_path):
    """The scan is recursive (rglob) like the skill's `find` — an over-cap page in
    a nested non-staging subdir still counts."""
    _page(tmp_path / "sub", "deep-big.md", _CAP + 1)
    assert mcp.split_has_work(tmp_path, max_bytes=_CAP) is True


# --------------------------------------------------------------------------- #
# split_has_work — UNCHANGED-CORPUS gate (issue #140, generalized from
# CONSOLIDATE's TRDD-3XS3PDCF gate)
# --------------------------------------------------------------------------- #

def test_split_has_work_unchanged_corpus_is_suppressed(tmp_path):
    """An over-cap page already examined at the last dispatch (byte-identical) is
    not re-flagged — re-spawning cannot yield a different answer."""
    _page(tmp_path, "big.md", _CAP + 1)
    assert mcp.split_has_work(tmp_path, max_bytes=_CAP) is True, "no stamp -> fail-open"
    fp = mcp.page_stats(tmp_path)
    assert mcp.split_has_work(tmp_path, max_bytes=_CAP, last_stats=fp, stamp_age_s=60.0) is False


def test_split_has_work_changed_page_re_arms(tmp_path):
    """A newly-added over-cap page must dispatch on the very next cadence."""
    _page(tmp_path, "small.md", 10)
    stale = mcp.page_stats(tmp_path)
    _page(tmp_path, "big.md", _CAP + 1)
    assert mcp.split_has_work(
        tmp_path, max_bytes=_CAP, last_stats=stale, stamp_age_s=60.0
    ) is True


def test_split_has_work_no_stamp_fails_open(tmp_path):
    """A missing fingerprint or missing stamp age never suppresses."""
    _page(tmp_path, "big.md", _CAP + 1)
    assert mcp.split_has_work(tmp_path, max_bytes=_CAP, last_stats=None, stamp_age_s=60.0) is True
    assert mcp.split_has_work(
        tmp_path, max_bytes=_CAP, last_stats=mcp.page_stats(tmp_path), stamp_age_s=None
    ) is True


def test_split_has_work_stale_stamp_re_arms(tmp_path):
    """Past the recheck window an unchanged corpus dispatches anyway (bounds a crashed
    agent or LLM non-determinism, mirroring consolidate's own escape hatch)."""
    _page(tmp_path, "big.md", _CAP + 1)
    fp = mcp.page_stats(tmp_path)
    fresh = mcp.split_has_work(tmp_path, max_bytes=_CAP, last_stats=fp, stamp_age_s=60.0)
    expired = mcp.split_has_work(
        tmp_path, max_bytes=_CAP, last_stats=fp, stamp_age_s=mcp._DEFAULT_RECHECK_S + 1.0
    )
    assert fresh is False and expired is True


# --------------------------------------------------------------------------- #
# multi_topic_atom_candidates — structural triage for "split an atom that
# carries two topics" (TRDD-3AKSYZRV, duty 13)
# --------------------------------------------------------------------------- #

def _atom_page(d: Path, name: str, text: str) -> Path:
    """Write a page whose body is exactly `text` (no frontmatter needed — the
    predicate only reads atom marker lines, never metadata)."""
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    p.write_text(text, encoding="utf-8")
    return p


def test_multi_topic_candidates_single_paragraph_multi_line_is_not_a_candidate(tmp_path):
    """A multi-line body with no blank line (one paragraph) is not flagged."""
    _atom_page(tmp_path, "a.md", "^a1 [desc:x]\nline one\nline two\nline three\n")
    assert mcp.multi_topic_atom_candidates(tmp_path) == []


def test_multi_topic_candidates_two_paragraphs_is_a_candidate(tmp_path):
    """A body with an internal blank line (two paragraphs) is flagged."""
    _atom_page(tmp_path, "a.md", "^a1 [desc:x]\nfirst paragraph\n\nsecond paragraph\n")
    assert mcp.multi_topic_atom_candidates(tmp_path) == [("a.md", "a1")]


def test_multi_topic_candidates_one_body_line_is_not_a_candidate(tmp_path):
    """An atom with a single body line cannot be split at all, so it's excluded
    even though `split_atom_build`'s floor is the reason, not this predicate."""
    _atom_page(tmp_path, "a.md", "^a1 [desc:x]\nonly one line\n")
    assert mcp.multi_topic_atom_candidates(tmp_path) == []


def test_multi_topic_candidates_heading_ends_body_without_swallowing_it(tmp_path):
    """A `#` heading terminates the atom body — the heading line and everything
    after it must not be treated as more of this atom's body."""
    text = (
        "^a1 [desc:x]\n"
        "first paragraph\n"
        "\n"
        "second paragraph\n"
        "## Notes and lessons learned\n"
        "\n"
        "unrelated trailing content\n"
        "\n"
        "more unrelated content\n"
    )
    _atom_page(tmp_path, "a.md", text)
    assert mcp.multi_topic_atom_candidates(tmp_path) == [("a.md", "a1")]


def test_multi_topic_candidates_sorted_across_two_pages(tmp_path):
    """Results are sorted by (path, atom id) and correctly attributed across pages."""
    _atom_page(tmp_path, "z.md", "^z1 [desc:x]\npara one\n\npara two\n")
    _atom_page(
        tmp_path,
        "a.md",
        "^b1 [desc:x]\npara one\n\npara two\n^a1 [desc:x]\npara one\n\npara two\n",
    )
    assert mcp.multi_topic_atom_candidates(tmp_path) == [
        ("a.md", "a1"),
        ("a.md", "b1"),
        ("z.md", "z1"),
    ]


# --------------------------------------------------------------------------- #
# content_has_work — the dispatcher + the FAIL-OPEN safety rule
# --------------------------------------------------------------------------- #

def test_content_has_work_split_delegates_to_size_gate(tmp_path):
    """split routes through split_has_work with the given cap."""
    assert mcp.content_has_work("split", tmp_path, split_max_bytes=_CAP) is False
    _page(tmp_path, "big.md", _CAP + 1)
    assert mcp.content_has_work("split", tmp_path, split_max_bytes=_CAP) is True


def test_content_has_work_split_fail_open_on_nonpositive_cap(tmp_path):
    """A non-positive cap (unreadable/disabled) -> fail-open: never suppress split,
    even on an empty corpus where the size gate would otherwise say 'no work'."""
    assert mcp.content_has_work("split", tmp_path, split_max_bytes=0) is True
    assert mcp.content_has_work("split", tmp_path, split_max_bytes=-1) is True


def test_content_has_work_unprechecked_chores_fail_open(tmp_path):
    """A chore whose precheck cannot determine its inputs returns True (fail-open)
    so the scheduler keeps its cadence-only behavior. Since 2026-07-08 EVERY chore
    has a gate (harvest + conflict were the last), so the residual fail-open cases
    are: harvest WITHOUT its scope kwarg (the watermark ledger is scope-keyed) and
    any unknown chore name (the test below)."""
    _page(tmp_path, "raw-shaped.md", 100)  # a note that is provably idle for neither
    assert mcp.content_has_work("harvest", tmp_path, split_max_bytes=_CAP) is True
    assert mcp.content_has_work("harvest", tmp_path, split_max_bytes=_CAP, scope=None) is True


def test_content_has_work_unknown_intervention_fails_open(tmp_path):
    """An unrecognised intervention name is never suppressed (fail-open default)."""
    assert mcp.content_has_work("totally-new-chore", tmp_path, split_max_bytes=_CAP) is True


# --------------------------------------------------------------------------- #
# consolidate_has_work — the cheap STRUCTURAL precheck (TRDD-8UD3Q7K5, issue #64)
#
# A merge is structurally possible iff >=2 candidate pages share the same
# (tier, type) with tier in {aspect, component} (the is_legal_merge necessary
# condition). Subject-sameness stays semantic/agent-discovered, so a structural
# pair present => fail-open (still dispatch; the agent decides subject).
# --------------------------------------------------------------------------- #

def test_consolidate_has_work_true_for_same_tier_type_pair(tmp_path):
    """>=2 pages sharing (component, project) -> a legal-merge pair could exist."""
    _curated(tmp_path, "a.md", tier="component", type_="project")
    _curated(tmp_path, "b.md", tier="component", type_="project")
    assert mcp.consolidate_has_work(tmp_path) is True


def test_consolidate_has_work_true_for_aspect_reference_pair(tmp_path):
    """The pairing works for any mergeable tier — aspect/reference here."""
    _curated(tmp_path, "a.md", tier="aspect", type_="reference")
    _curated(tmp_path, "b.md", tier="aspect", type_="reference")
    assert mcp.consolidate_has_work(tmp_path) is True


def test_consolidate_has_work_false_when_every_pair_is_refused(tmp_path):
    """Review 2026-08-08: the scheduler's structural gate ignored the refusal ledger,
    so it dispatched an agent whose candidate CLI (which honours refusals) printed
    nothing — an abstain with nothing to record, the #227 loop. The gate now shares
    `group_has_unjudged_pair`: every pair judged-and-declined => no work."""
    import memory_refusals

    a = _curated(tmp_path, "a.md", tier="component", type_="project")
    b = _curated(tmp_path, "b.md", tier="component", type_="project")
    assert mcp.consolidate_has_work(tmp_path, scope="LOCAL") is True

    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b], reason="distinct subjects")

    assert mcp.consolidate_has_work(tmp_path, scope="LOCAL") is False
    # No scope => no ledger => never a suppression (fail-open, gate 3's own contract).
    assert mcp.consolidate_has_work(tmp_path) is True


def test_group_has_unjudged_pair_is_pair_granular(tmp_path):
    """A pair-keyed refusal (what the merge-protocol actually records) narrows a
    3-group but does not clear it; clearing needs EVERY pair judged. An exact-group
    refusal covers all its pairs at once."""
    import memory_refusals

    a = _curated(tmp_path, "a.md", tier="component", type_="project")
    b = _curated(tmp_path, "b.md", tier="component", type_="project")
    c = _curated(tmp_path, "c.md", tier="component", type_="project")
    pages = [a, b, c]

    assert mcp.group_has_unjudged_pair(tmp_path, "LOCAL", pages) is True

    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b], reason="no")
    assert mcp.group_has_unjudged_pair(tmp_path, "LOCAL", pages) is True  # (a,c),(b,c) remain

    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b, c], reason="whole group no")
    assert mcp.group_has_unjudged_pair(tmp_path, "LOCAL", pages) is False

def _group(tmp_path, names):
    """Create one curated (component, project) page per name; return the paths."""
    return [_curated(tmp_path, f"{n}.md", tier="component", type_="project") for n in names]


def _unjudged_pairs(tmp_path, pages, now=None):
    """The set of page-name pairs group_has_unjudged_pair still reports unjudged."""
    out = set()
    for i in range(len(pages)):
        for j in range(i + 1, len(pages)):
            if mcp.group_has_unjudged_pair(tmp_path, "LOCAL", [pages[i], pages[j]], now=now):
                out.add((pages[i].stem, pages[j].stem))
    return out


def test_editing_one_member_revives_only_that_members_pairs(tmp_path, monkeypatch):
    """TRDD-MHG11027: after one N-page refusal, editing d leaves a-b, a-c, b-c judged."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b, c, d = _group(tmp_path, "abcd")
    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b, c, d], reason="no")
    d.write_text(d.read_text(encoding="utf-8") + "\nnew fact\n", encoding="utf-8")
    assert _unjudged_pairs(tmp_path, [a, b, c, d]) == {("a", "d"), ("b", "d"), ("c", "d")}


def test_editing_only_the_lmd_line_revives_nothing(tmp_path, monkeypatch):
    """TRDD-MHG11027: maintenance bumps lmd: and must not re-arm any judged pair."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b, c, d = _group(tmp_path, "abcd")
    d.write_text(d.read_text(encoding="utf-8").replace("---\n\nbody", "lmd: 2026-01-01\n---\n\nbody"), encoding="utf-8")
    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b, c, d], reason="no")
    d.write_text(d.read_text(encoding="utf-8").replace("lmd: 2026-01-01", "lmd: 2026-10-17"), encoding="utf-8")
    assert _unjudged_pairs(tmp_path, [a, b, c, d]) == set()


def test_deleting_one_member_revives_only_that_members_pairs(tmp_path, monkeypatch):
    """TRDD-MHG11027: a deleted page is not live; pairs among survivors stay judged."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b, c, d = _group(tmp_path, "abcd")
    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b, c, d], reason="no")
    d.unlink()
    assert _unjudged_pairs(tmp_path, [a, b, c]) == set()
    d.write_text("---\nname: d\n---\n", encoding="utf-8")
    assert _unjudged_pairs(tmp_path, [a, b, c, d]) == {("a", "d"), ("b", "d"), ("c", "d")}


def test_refusal_covered_pages_after_editing_one_member(tmp_path, monkeypatch):
    """TRDD-MHG11027: the edited member leaves the covered set; its siblings stay in it."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b, c, d = _group(tmp_path, "abcd")
    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b, c, d], reason="no")
    d.write_text(d.read_text(encoding="utf-8") + "\nnew fact\n", encoding="utf-8")
    assert mcp.refusal_covered_pages(tmp_path, "LOCAL") == {"a.md", "b.md", "c.md"}


def test_adding_a_page_leaves_only_its_pairs_unjudged(tmp_path, monkeypatch):
    """Guard: a new page e joins an already-judged group; only the (x, e) pairs are unjudged."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b, c = _group(tmp_path, "abc")
    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b, c], reason="no")
    (e,) = _group(tmp_path, "e")
    assert _unjudged_pairs(tmp_path, [a, b, c, e]) == {("a", "e"), ("b", "e"), ("c", "e")}



def test_entry_without_pages_covers_nothing(tmp_path, monkeypatch):
    """Guard: an old-format entry (no `pages`) deliberately covers no pair (TRDD-MHG11027)."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _group(tmp_path, "ab")
    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b], reason="no")
    ledger = memory_refusals.read("consolidate", "LOCAL", tmp_path)
    for entry in ledger.values():
        entry.pop("pages")
    memory_refusals._write("consolidate", "LOCAL", tmp_path, ledger)
    assert _unjudged_pairs(tmp_path, [a, b]) == {("a", "b")}
    assert mcp.refusal_covered_pages(tmp_path, "LOCAL") == set()


def test_expired_entry_covers_nothing(tmp_path, monkeypatch):
    """Guard: past its TTL an entry with `pages` covers nothing."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _group(tmp_path, "ab")
    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b], reason="no", now=1_000)
    assert _unjudged_pairs(tmp_path, [a, b], now=1_000 + 8 * 86400) == {("a", "b")}
    assert mcp.refusal_covered_pages(tmp_path, "LOCAL", now=1_000 + 8 * 86400) == set()
    assert _unjudged_pairs(tmp_path, [a, b], now=1_000 + 86400) == set()


def test_consolidate_has_work_false_on_cross_type_pair(tmp_path):
    """Issue #64 case 1: feedback x reference (same aspect tier, DIFFERENT type) is
    a hard is_legal_merge cross-type refusal -> no structural pair -> no work."""
    _curated(tmp_path, "fb.md", tier="aspect", type_="feedback")
    _curated(tmp_path, "ref.md", tier="aspect", type_="reference")
    assert mcp.consolidate_has_work(tmp_path) is False


def test_consolidate_has_work_false_when_every_pair_is_distinct(tmp_path):
    """Every page a distinct (tier, type) -> no two could merge -> no work."""
    _curated(tmp_path, "a.md", tier="component", type_="project")
    _curated(tmp_path, "b.md", tier="aspect", type_="reference")
    _curated(tmp_path, "c.md", tier="component", type_="reference")
    assert mcp.consolidate_has_work(tmp_path) is False


def test_consolidate_has_work_false_for_hub_pair(tmp_path):
    """Two hubs share (hub, project) but hub is NOT a mergeable tier (a hub is an
    overview, not a leaf) -> is_legal_merge refuses -> no structural pair."""
    _curated(tmp_path, "a.md", tier="hub", type_="project")
    _curated(tmp_path, "b.md", tier="hub", type_="project")
    assert mcp.consolidate_has_work(tmp_path) is False


def test_consolidate_has_work_false_for_raw_buffer_notes(tmp_path):
    """Issue #64 case 2 shape: pages share a generic subject keyword but carry NO
    tier (raw harness buffer notes) -> tier=None not in {aspect,component} ->
    unmergeable -> no work (mere keyword overlap is not a merge pair)."""
    _curated(tmp_path, "cpv-a.md", tier=None, type_="reference")
    _curated(tmp_path, "cpv-b.md", tier=None, type_="reference")
    assert mcp.consolidate_has_work(tmp_path) is False


def test_consolidate_has_work_false_on_empty_dir(tmp_path):
    """An empty corpus has no merge pair."""
    assert mcp.consolidate_has_work(tmp_path) is False


def test_consolidate_has_work_false_on_missing_dir(tmp_path):
    """A non-existent root is not an error — simply no work."""
    assert mcp.consolidate_has_work(tmp_path / "nope") is False


def test_consolidate_has_work_false_for_lone_mergeable_page(tmp_path):
    """A single (component, project) page has nothing to merge WITH -> no work
    (the count must reach 2 for the SAME key)."""
    _curated(tmp_path, "lonely.md", tier="component", type_="project")
    assert mcp.consolidate_has_work(tmp_path) is False


def test_consolidate_has_work_ignores_staging_and_user_mem(tmp_path):
    """A mergeable pair placed ONLY in excluded subdirs (.maint-staging/, user-mem/)
    is not a real candidate (the SSOT iter_note_files filters them) -> no work."""
    _curated(tmp_path / ".maint-staging", "a.md", tier="component", type_="project")
    _curated(tmp_path / "user-mem", "b.md", tier="component", type_="project")
    assert mcp.consolidate_has_work(tmp_path) is False


def test_consolidate_has_work_finds_pair_across_subdirs(tmp_path):
    """The scan is recursive (iter_note_files rglob) — a pair split across the root
    and the curated wiki/ subdir still counts (both are real notes)."""
    _curated(tmp_path, "a.md", tier="component", type_="project")
    _curated(tmp_path / "wikimem", "b.md", tier="component", type_="project")
    assert mcp.consolidate_has_work(tmp_path) is True


def test_content_has_work_consolidate_delegates_to_structural_gate(tmp_path):
    """consolidate routes through consolidate_has_work (False then True round-trip)."""
    assert mcp.content_has_work("consolidate", tmp_path, split_max_bytes=_CAP) is False
    _curated(tmp_path, "a.md", tier="component", type_="project")
    _curated(tmp_path, "b.md", tier="component", type_="project")
    assert mcp.content_has_work("consolidate", tmp_path, split_max_bytes=_CAP) is True


# --------------------------------------------------------------------------- #
# consolidate_has_work — the UNMERGEABLE-BY-SIZE gate (janitor#210)
#
# A structural pair (same mergeable tier + type) is not necessarily a LEGAL one:
# if their combined byte size already exceeds the page cap, the merge would be
# over-cap on its first byte — provable from stat() alone, no agent needed.
# --------------------------------------------------------------------------- #

def test_consolidate_has_work_false_when_the_only_pair_exceeds_the_cap(tmp_path):
    """janitor#210's exact reported shape: two pages whose sizes sum past the cap.
    Structurally a legal-merge pair (same tier+type), but the merge is impossible on
    arithmetic alone, so the precheck must not send an agent to re-derive that."""
    _curated_sized(tmp_path, "small.md", tier="component", type_="project", size=8152)
    _curated_sized(tmp_path, "big.md", tier="component", type_="project", size=35871)
    assert 8152 + 35871 > _CAP, "fixture must reproduce the over-cap arithmetic"
    assert mcp.consolidate_has_work(tmp_path, max_bytes=_CAP) is False


def test_consolidate_has_work_true_when_a_pair_fits_under_the_cap(tmp_path):
    """The companion positive case: a same-tier/type pair whose combined size is
    within the cap is still a real candidate — the size filter must not over-fire."""
    _curated_sized(tmp_path, "a.md", tier="component", type_="project", size=1000)
    _curated_sized(tmp_path, "b.md", tier="component", type_="project", size=2000)
    assert mcp.consolidate_has_work(tmp_path, max_bytes=_CAP) is True


def test_consolidate_has_work_uses_the_smallest_pair_in_a_larger_group(tmp_path):
    """A group of >2 same-key pages: one oversized pair must not mask a smaller,
    genuinely mergeable pair within the SAME (tier, type) group."""
    _curated_sized(tmp_path, "huge.md", tier="component", type_="project", size=34000)
    _curated_sized(tmp_path, "tiny1.md", tier="component", type_="project", size=200)
    _curated_sized(tmp_path, "tiny2.md", tier="component", type_="project", size=300)
    # huge+tiny1 and huge+tiny2 both exceed the cap, but tiny1+tiny2 easily fits.
    assert mcp.consolidate_has_work(tmp_path, max_bytes=_CAP) is True


def test_consolidate_has_work_size_filter_is_fail_open_on_unknown_cap(tmp_path):
    """max_bytes<=0 (cap unreadable/disabled) must fall back to the OLD plain
    count>=2 behavior — the size filter is strictly additive, never a new way to
    silently suppress a real candidate when the cap itself cannot be trusted."""
    _curated_sized(tmp_path, "small.md", tier="component", type_="project", size=8152)
    _curated_sized(tmp_path, "big.md", tier="component", type_="project", size=35871)
    assert mcp.consolidate_has_work(tmp_path, max_bytes=0) is True
    assert mcp.consolidate_has_work(tmp_path, max_bytes=-1) is True


def test_content_has_work_consolidate_forwards_the_size_cap(tmp_path):
    """content_has_work must pass split_max_bytes through as consolidate's max_bytes,
    so an unmergeable-by-size pair is suppressed via the SAME entry point the
    scheduler actually calls (not just the lower-level function directly)."""
    _curated_sized(tmp_path, "small.md", tier="component", type_="project", size=8152)
    _curated_sized(tmp_path, "big.md", tier="component", type_="project", size=35871)
    assert mcp.content_has_work("consolidate", tmp_path, split_max_bytes=_CAP) is False


# --------------------------------------------------------------------------- #
# consolidate_group_defect — the SINGLE-SOURCE reason-bearing predicate for a
# (tier, type) GROUP (janitor#227 follow-up — the consolidate equivalent of
# repair_defect/atomize_defect, but keyed on a group of pages, not one page)
# --------------------------------------------------------------------------- #

def test_consolidate_group_defect_empty_below_two_members(tmp_path):
    """A lone page is never a candidate -> ""."""
    a = _curated(tmp_path, "a.md", tier="component", type_="reference")
    assert mcp.consolidate_group_defect([a]) == ""
    assert mcp.consolidate_group_defect([]) == ""


def test_consolidate_group_defect_same_tier_type_slug(tmp_path):
    """A qualifying pair returns the stable 'same-tier-type' slug the CLI prints
    verbatim, both with the cap unknown and with a cap the pair fits under."""
    a = _curated_sized(tmp_path, "a.md", tier="component", type_="project", size=1000)
    b = _curated_sized(tmp_path, "b.md", tier="component", type_="project", size=2000)
    assert mcp.consolidate_group_defect([a, b]) == "same-tier-type"
    assert mcp.consolidate_group_defect([a, b], max_bytes=_CAP) == "same-tier-type"


def test_consolidate_group_defect_empty_when_over_cap(tmp_path):
    """janitor#210: even the two smallest members exceeding the cap combined ->
    "" — not a real candidate, mirrors consolidate_has_work's gate 4 exactly."""
    small = _curated_sized(tmp_path, "small.md", tier="component", type_="project", size=8152)
    big = _curated_sized(tmp_path, "big.md", tier="component", type_="project", size=35871)
    assert 8152 + 35871 > _CAP, "fixture must reproduce the over-cap arithmetic"
    assert mcp.consolidate_group_defect([small, big], max_bytes=_CAP) == ""


def test_consolidate_group_defect_uses_the_smallest_pair(tmp_path):
    """A group of 3: the size check must use the two SMALLEST members, exactly
    like consolidate_has_work's own group-arithmetic gate."""
    huge = _curated_sized(tmp_path, "huge.md", tier="component", type_="project", size=34000)
    tiny1 = _curated_sized(tmp_path, "tiny1.md", tier="component", type_="project", size=200)
    tiny2 = _curated_sized(tmp_path, "tiny2.md", tier="component", type_="project", size=300)
    assert mcp.consolidate_group_defect([huge, tiny1, tiny2], max_bytes=_CAP) == "same-tier-type"


def test_consolidate_has_work_matches_consolidate_group_defect_exactly(tmp_path):
    """`consolidate_has_work`'s gate-1/gate-4 grouping must flag EXACTLY the
    (tier, type) groups `consolidate_group_defect` flags — proves the janitor#227
    refactor into `_group_candidates_by_tier_type` + `consolidate_group_defect`
    changed no outcome, only made the reason nameable."""
    cases: list[tuple[list[Path], int, bool]] = []

    d1 = tmp_path / "c1"
    pair = [_curated(d1, "a.md", tier="component", type_="reference"),
            _curated(d1, "b.md", tier="component", type_="reference")]
    cases.append((pair, 0, True))

    d2 = tmp_path / "c2"
    cross = [_curated(d2, "a.md", tier="component", type_="reference"),
              _curated(d2, "b.md", tier="component", type_="project")]
    cases.append((cross, 0, False))

    d3 = tmp_path / "c3"
    over_cap = [_curated_sized(d3, "small.md", tier="component", type_="project", size=8152),
                _curated_sized(d3, "big.md", tier="component", type_="project", size=35871)]
    cases.append((over_cap, _CAP, False))

    for pages, max_bytes, expect_flagged in cases:
        by_key = mcp._group_candidates_by_tier_type(pages[0].parent)
        assert by_key is not None
        flagged = any(
            mcp.consolidate_group_defect(grp, max_bytes=max_bytes) for grp in by_key.values()
        )
        assert flagged is expect_flagged
        assert mcp.consolidate_has_work(pages[0].parent, max_bytes=max_bytes) is expect_flagged


def _shaped(
    d: Path,
    name: str,
    *,
    tier: str = "component",
    notes: bool = True,
    dates_top_level: bool = True,
    body: str = "A durable fact line about the subject.",
    marker: bool = False,
    drop: tuple[str, ...] = (),
) -> Path:
    """Write a fully-SHAPED curated wikimem page (every verify_repair required key,
    top-level ocd/lmd, the standing Notes section, no tier inversion) and let each
    test break exactly ONE aspect of the shape via the knobs."""
    d.mkdir(parents=True, exist_ok=True)
    p = d / name
    top: list[str] = ["---", f"name: {name[:-3]}"]
    if "description" not in drop:
        top.append("description: what breaks when X happens — symptom words")
    if dates_top_level:
        top.append("ocd: 2026-07-01")
        top.append("lmd: 2026-07-08")
    top.append("metadata:")
    top.append("  node_type: memory")
    top.append("  type: project")
    if "tier" not in drop:
        top.append(f"  tier: {tier}")
    if not dates_top_level:
        # the historical NESTED placement repair normalizes (issue #56)
        top.append("  ocd: 2026-07-01")
        top.append("  lmd: 2026-07-08")
    top.append("---")
    parts = ["\n".join(top), ""]
    if marker:
        parts.append("^fact-1 [desc: the_fact, keywords: symptom words]")
    parts.append(body)
    if notes:
        parts += ["", "## Notes and lessons learned", ""]
    p.write_text("\n".join(parts) + "\n", encoding="utf-8")
    return p


# --------------------------------------------------------------------------- #
# repair_has_work — the STRUCTURAL page-shape gate (TRDD-3XS3PDCF follow-up)
# --------------------------------------------------------------------------- #

def test_repair_has_work_false_on_well_formed_corpus(tmp_path):
    """Every page fully shaped (all required keys, valid tier, top-level dates,
    Notes section, no tier inversion) -> repair is provably idle."""
    _shaped(tmp_path, "a.md")
    _shaped(tmp_path / "wikimem", "b.md", tier="aspect")
    assert mcp.repair_has_work(tmp_path) is False


def test_repair_has_work_true_on_missing_notes_section(tmp_path):
    """A page without the standing '## Notes and lessons learned' section is
    repair work (verify_repair requires the section on the result)."""
    _shaped(tmp_path, "a.md", notes=False)
    assert mcp.repair_has_work(tmp_path) is True


def test_repair_has_work_true_on_missing_required_key(tmp_path):
    """A page lacking any verify_repair required key (tier here) is repair work —
    this also covers RAW harness buffer notes (partial schema by construction),
    which the repair skill explicitly upgrades."""
    _shaped(tmp_path, "a.md", drop=("tier",))
    assert mcp.repair_has_work(tmp_path) is True


def test_repair_has_work_true_on_nested_dates(tmp_path):
    """ocd/lmd nested under metadata: (the historical shape, issue #56) is
    placement-normalization work even though the FLATTENED keys are present."""
    _shaped(tmp_path, "a.md", dates_top_level=False)
    assert mcp.repair_has_work(tmp_path) is True


def test_repair_has_work_true_on_invalid_tier(tmp_path):
    """A tier outside {hub, aspect, component} must be re-tagged -> work."""
    _shaped(tmp_path, "a.md", tier="banana")
    assert mcp.repair_has_work(tmp_path) is True


def test_repair_has_work_true_on_inverted_aspect_shape(tmp_path):
    """An aspect that only RECEIVES (## Governed by, no ## Applies to) is built
    backwards — the skill re-shapes or re-tags it."""
    _shaped(tmp_path, "a.md", tier="aspect", body="A rule.\n\n## Governed by\n- [[x]]")
    assert mcp.repair_has_work(tmp_path) is True


def test_repair_has_work_true_on_component_with_applies_to(tmp_path):
    """A component that RADIATES (## Applies to) is the mirror inversion."""
    _shaped(tmp_path, "a.md", body="A fact.\n\n## Applies to\n- [[x]]")
    assert mcp.repair_has_work(tmp_path) is True


def test_repair_has_work_true_on_frontmatterless_page(tmp_path):
    """No leading --- fence at all -> invisible to ranked recall -> repair work."""
    (tmp_path / "bare.md").write_text("just prose, no frontmatter\n", encoding="utf-8")
    assert mcp.repair_has_work(tmp_path) is True


def test_repair_has_work_false_on_empty_and_missing_dir(tmp_path):
    """An empty or non-existent corpus has no repair work (not an error)."""
    assert mcp.repair_has_work(tmp_path) is False
    assert mcp.repair_has_work(tmp_path / "nope") is False


def test_content_has_work_repair_delegates(tmp_path):
    """repair routes through repair_has_work (False then True round-trip)."""
    assert mcp.content_has_work("repair", tmp_path, split_max_bytes=_CAP) is False
    _shaped(tmp_path, "a.md", notes=False)
    assert mcp.content_has_work("repair", tmp_path, split_max_bytes=_CAP) is True


# --------------------------------------------------------------------------- #
# repair_has_work — UNCHANGED-CORPUS gate (issue #140)
# --------------------------------------------------------------------------- #

def test_repair_has_work_unchanged_corpus_is_suppressed(tmp_path):
    """A defect already seen at the last dispatch (byte-identical corpus) is not
    re-flagged before its recheck window elapses."""
    _shaped(tmp_path, "a.md", notes=False)
    assert mcp.repair_has_work(tmp_path) is True, "no stamp -> fail-open"
    fp = mcp.page_stats(tmp_path)
    assert mcp.repair_has_work(tmp_path, last_stats=fp, stamp_age_s=60.0) is False


def test_repair_has_work_changed_page_re_arms(tmp_path):
    """Editing the defective page must dispatch on the very next cadence."""
    p = _shaped(tmp_path, "a.md", notes=False)
    stale = mcp.page_stats(tmp_path)
    p.write_text(p.read_text(encoding="utf-8") + "\nnew fact.\n", encoding="utf-8")
    assert mcp.repair_has_work(tmp_path, last_stats=stale, stamp_age_s=60.0) is True


def test_repair_has_work_no_stamp_fails_open(tmp_path):
    """A missing fingerprint or missing stamp age never suppresses."""
    _shaped(tmp_path, "a.md", notes=False)
    assert mcp.repair_has_work(tmp_path, last_stats=None, stamp_age_s=60.0) is True
    assert mcp.repair_has_work(
        tmp_path, last_stats=mcp.page_stats(tmp_path), stamp_age_s=None
    ) is True


def test_repair_has_work_stale_stamp_re_arms(tmp_path):
    """Past the recheck window an unchanged corpus dispatches anyway."""
    _shaped(tmp_path, "a.md", notes=False)
    fp = mcp.page_stats(tmp_path)
    fresh = mcp.repair_has_work(tmp_path, last_stats=fp, stamp_age_s=60.0)
    expired = mcp.repair_has_work(
        tmp_path, last_stats=fp, stamp_age_s=mcp._DEFAULT_RECHECK_S + 1.0
    )
    assert fresh is False and expired is True


# --------------------------------------------------------------------------- #
# atomize_has_work — free-prose curated pages without atom markers
# --------------------------------------------------------------------------- #

def test_atomize_has_work_true_for_unmarked_curated_page(tmp_path):
    """A curated page with a substantive body and ZERO atom markers is the
    atomize skill's exact candidate -> work."""
    _shaped(tmp_path, "a.md")
    assert mcp.atomize_has_work(tmp_path) is True


def test_atomize_has_work_false_when_every_curated_page_carries_a_marker(tmp_path):
    """The atomize skill skips any page with >=1 marker ('already atomized'), so
    an all-marked corpus is provably idle."""
    _shaped(tmp_path, "a.md", marker=True)
    _shaped(tmp_path / "wikimem", "b.md", marker=True)
    assert mcp.atomize_has_work(tmp_path) is False


def test_atomize_has_work_false_for_raw_buffer_notes_only(tmp_path):
    """RAW harness buffer notes are not curated wiki pages -> never atomize
    candidates (is_curated_wiki_page is the coexistence discriminator)."""
    _curated(tmp_path, "raw.md", tier=None, type_="reference")
    assert mcp.atomize_has_work(tmp_path) is False


def test_atomize_has_work_false_for_page_without_substantive_body(tmp_path):
    """Headings + the empty Notes pool only -> nothing an atom could mark -> the
    skill's 'free-prose-leaf-no-distinct-facts' abstain case -> no work."""
    _shaped(tmp_path, "a.md", body="## Some heading")
    assert mcp.atomize_has_work(tmp_path) is False


def test_atomize_has_work_false_on_empty_and_missing_dir(tmp_path):
    """An empty or non-existent corpus has no atomize work (not an error)."""
    assert mcp.atomize_has_work(tmp_path) is False
    assert mcp.atomize_has_work(tmp_path / "nope") is False


def test_content_has_work_atomize_delegates(tmp_path):
    """atomize routes through atomize_has_work (False then True round-trip)."""
    assert mcp.content_has_work("atomize", tmp_path, split_max_bytes=_CAP) is False
    _shaped(tmp_path, "a.md")
    assert mcp.content_has_work("atomize", tmp_path, split_max_bytes=_CAP) is True


# --------------------------------------------------------------------------- #
# atomize_has_work — UNCHANGED-CORPUS gate (issue #140)
# --------------------------------------------------------------------------- #

def test_atomize_has_work_unchanged_corpus_is_suppressed(tmp_path):
    """A free-prose candidate already seen at the last dispatch (byte-identical
    corpus) is not re-flagged before its recheck window elapses."""
    _shaped(tmp_path, "a.md")
    assert mcp.atomize_has_work(tmp_path) is True, "no stamp -> fail-open"
    fp = mcp.page_stats(tmp_path)
    assert mcp.atomize_has_work(tmp_path, last_stats=fp, stamp_age_s=60.0) is False


def test_atomize_has_work_changed_page_re_arms(tmp_path):
    """Editing the candidate page must dispatch on the very next cadence."""
    p = _shaped(tmp_path, "a.md")
    stale = mcp.page_stats(tmp_path)
    p.write_text(p.read_text(encoding="utf-8") + "\nnew fact.\n", encoding="utf-8")
    assert mcp.atomize_has_work(tmp_path, last_stats=stale, stamp_age_s=60.0) is True


def test_atomize_has_work_no_stamp_fails_open(tmp_path):
    """A missing fingerprint or missing stamp age never suppresses."""
    _shaped(tmp_path, "a.md")
    assert mcp.atomize_has_work(tmp_path, last_stats=None, stamp_age_s=60.0) is True
    assert mcp.atomize_has_work(
        tmp_path, last_stats=mcp.page_stats(tmp_path), stamp_age_s=None
    ) is True


def test_atomize_has_work_stale_stamp_re_arms(tmp_path):
    """Past the recheck window an unchanged corpus dispatches anyway."""
    _shaped(tmp_path, "a.md")
    fp = mcp.page_stats(tmp_path)
    fresh = mcp.atomize_has_work(tmp_path, last_stats=fp, stamp_age_s=60.0)
    expired = mcp.atomize_has_work(
        tmp_path, last_stats=fp, stamp_age_s=mcp._DEFAULT_RECHECK_S + 1.0
    )
    assert fresh is False and expired is True


# --------------------------------------------------------------------------- #
# atomize_has_work — the janitor#212 refusal filter (mirrors repair's #124 gate)
#
# A page can look markable to the STRUCTURAL check (substantive, unmarked prose)
# and still be genuinely un-atomizable in the skill's own semantic judgment — the
# reported case is a boilerplate bootstrap stub. Without a refusal read-back such a
# page re-qualifies forever because its bytes never change.
# --------------------------------------------------------------------------- #

def test_a_page_judged_unatomizable_stops_being_a_candidate(tmp_path, monkeypatch):
    """janitor#212: once the agent records that a page has nothing distinct to mark,
    it stops re-firing the marker until its own bytes change."""
    _isolate_gstate(monkeypatch, tmp_path)
    p = _shaped(tmp_path, "a.md")
    assert mcp.atomize_has_work(tmp_path, scope="LOCAL") is True

    memory_refusals.record("atomize", "LOCAL", tmp_path, [p], reason="boilerplate stub, no distinct facts")

    assert mcp.atomize_has_work(tmp_path, scope="LOCAL") is False


def test_an_edited_page_re_arms_the_atomize_question(tmp_path, monkeypatch):
    """The re-ask condition is the page's OWN bytes, exactly like repair's #124 gate —
    real new prose on a previously-refused page must re-open the question."""
    _isolate_gstate(monkeypatch, tmp_path)
    p = _shaped(tmp_path, "a.md")
    memory_refusals.record("atomize", "LOCAL", tmp_path, [p], reason="boilerplate stub")
    assert mcp.atomize_has_work(tmp_path, scope="LOCAL") is False

    p.write_text(p.read_text(encoding="utf-8") + "\nA genuinely new fact appeared here.\n", encoding="utf-8")

    assert mcp.atomize_has_work(tmp_path, scope="LOCAL") is True


def test_one_unrefused_markable_page_keeps_atomize_due(tmp_path, monkeypatch):
    """Suppression needs EVERY markable page ruled on — one open one is still work."""
    _isolate_gstate(monkeypatch, tmp_path)
    a = _shaped(tmp_path, "a.md")
    _shaped(tmp_path, "b.md")
    memory_refusals.record("atomize", "LOCAL", tmp_path, [a], reason="boilerplate stub")

    assert mcp.atomize_has_work(tmp_path, scope="LOCAL") is True


def test_atomize_without_a_scope_never_suppresses(tmp_path, monkeypatch):
    """No scope ⇒ the ledger cannot be read ⇒ the gate keeps its old (pre-#212) behavior —
    every existing caller that never passes scope sees NO change from this fix."""
    _isolate_gstate(monkeypatch, tmp_path)
    p = _shaped(tmp_path, "a.md")
    memory_refusals.record("atomize", "LOCAL", tmp_path, [p], reason="boilerplate stub")
    assert mcp.atomize_has_work(tmp_path) is True


# --------------------------------------------------------------------------- #
# atomize_defect — the SINGLE-SOURCE reason-bearing predicate (janitor#227)
# --------------------------------------------------------------------------- #

def test_atomize_defect_empty_on_unmarkable_or_marked_pages(tmp_path):
    """Every non-candidate shape returns "" — RAW buffer note, already-marked
    page, and a page with no substantive body to mark."""
    raw = _curated(tmp_path, "raw.md", tier=None, type_="reference")
    marked = _shaped(tmp_path, "marked.md", marker=True)
    no_body = _shaped(tmp_path, "stub.md", body="## Some heading")
    for p in (raw, marked, no_body):
        assert mcp.atomize_defect(p.read_text(encoding="utf-8")) == ""


def test_atomize_defect_free_prose_slug(tmp_path):
    """A curated page with substantive body and zero markers -> the stable
    'free-prose' slug the CLI prints verbatim."""
    p = _shaped(tmp_path, "a.md")
    assert mcp.atomize_defect(p.read_text(encoding="utf-8")) == "free-prose"


def test_atomize_has_work_matches_atomize_defect_exactly(tmp_path):
    """`atomize_has_work`'s per-page loop must flag EXACTLY the pages
    `atomize_defect` flags — proves the refactor (janitor#227) changed no
    outcome, only added a reason."""
    good_marked = _shaped(tmp_path / "g1", "a.md", marker=True)
    good_no_body = _shaped(tmp_path / "g2", "a.md", body="## Some heading")
    good_raw = _curated(tmp_path / "g3", "raw.md", tier=None, type_="reference")
    bad_free_prose = _shaped(tmp_path / "b1", "a.md")

    for i, (p, expect_flagged) in enumerate((
        (good_marked, False),
        (good_no_body, False),
        (good_raw, False),
        (bad_free_prose, True),
    )):
        text = p.read_text(encoding="utf-8")
        assert bool(mcp.atomize_defect(text)) is expect_flagged
        # And a corpus containing ONLY this page agrees with the scheduler gate.
        only = tmp_path / f"solo-{i}"
        only.mkdir()
        solo = only / p.name
        solo.write_text(text, encoding="utf-8")
        assert mcp.atomize_has_work(only) is expect_flagged


# --------------------------------------------------------------------------- #
# retro_lesson_has_work (TRDD-J3ZH3RSI) — superseded atoms lacking the lesson link
# --------------------------------------------------------------------------- #

_RETRO_CANDIDATE = '^old-fact [desc: "the old claim", status:superseded, keywords: old symptom]\nThe old body.'
_RETRO_CONVERTED = (
    '^old-fact [desc: "the old claim", status: superseded, superseded-by:ATOM-L1, '
    'keywords: old symptom]\nThe old body. [^1]'
)


def test_repair_has_work_true_on_superseded_atom_without_delimiter(tmp_path):
    """TRDD-QKWU26ZG: superseded atoms but NO `## Superseded` section — the
    lint WARN `superseded-atom-no-delimiter-heading` shape — is repair work."""
    _shaped(tmp_path, "a.md", body=_RETRO_CONVERTED)
    assert mcp.repair_has_work(tmp_path) is True


def test_repair_has_work_true_on_superseded_atom_above_delimiter(tmp_path):
    """TRDD-QKWU26ZG: a superseded atom ABOVE the `## Superseded` heading — the
    lint WARN `superseded-atom-above-delimiter` shape — is repair work."""
    _shaped(tmp_path, "a.md", body=_RETRO_CONVERTED + "\n\n## Superseded")
    assert mcp.repair_has_work(tmp_path) is True


def test_repair_has_work_false_on_superseded_atom_below_delimiter(tmp_path):
    """TRDD-QKWU26ZG: the fixed shape — superseded atoms below `## Superseded` —
    is NOT repair work (and a live atom above stays irrelevant to the check)."""
    _shaped(tmp_path, "a.md", body="A live fact line.\n\n## Superseded\n\n" + _RETRO_CONVERTED)
    assert mcp.repair_has_work(tmp_path) is False


def test_repair_defect_atom_after_footer_when_atom_lands_in_link_section(tmp_path):
    """janitor#250: an atom marker spliced AFTER `## Governed by` (a `component`
    tier's own link section, the old `add-atom` bug's exact shape) is flagged
    `atom-after-footer` — the same fence-aware footer boundary `memgrep`'s
    `footer_section_line` now anchors on."""
    p = _shaped(
        tmp_path,
        "a.md",
        body=(
            "A live fact line.\n\n"
            "## Governed by\n- [[y]]\n\n"
            "^stray-fact [desc: stray, keywords: stray fact]\nStray body."
        ),
    )
    assert mcp.repair_defect(p.read_text(encoding="utf-8")) == "atom-after-footer"
    assert mcp.repair_has_work(tmp_path) is True


def test_repair_defect_clean_when_atom_precedes_all_footer_sections(tmp_path):
    """The correctly-shaped page — atom(s) ABOVE every footer section — is not flagged
    `atom-after-footer` (a marker-shaped bullet inside the link section is not itself
    an atom marker, so it must not false-positive either)."""
    p = _shaped(
        tmp_path,
        "a.md",
        marker=True,
        body="A live fact line.\n\n## Governed by\n- [[y]]",
    )
    assert mcp.repair_defect(p.read_text(encoding="utf-8")) == ""


def test_repair_defect_atom_after_footer_when_atom_lands_after_see_also(tmp_path):
    """janitor#250 third reproduction: `## See also` is a footer member too — a
    USER-scope page whose only footer was `## See also` had its atom spliced
    BELOW it. An atom after `## See also` is flagged `atom-after-footer`."""
    p = _shaped(
        tmp_path,
        "a.md",
        body=(
            "A live fact line.\n\n"
            "## See also\n- [[y]]\n\n"
            "^stray-fact [desc: stray, keywords: stray fact]\nStray body."
        ),
    )
    assert mcp.repair_defect(p.read_text(encoding="utf-8")) == "atom-after-footer"
    assert mcp.repair_has_work(tmp_path) is True


def test_a_mid_page_footer_heading_does_not_swallow_the_rest_of_the_page(tmp_path):
    """janitor#260: the footer is the page's TRAILING footer run, not the FIRST footer-ish
    heading found scanning forward.

    `_footer_heading_line` returned the earliest match, which silently assumed footer headings
    only ever appear at the end. `.claude/project/memory/janitor-architecture.md` carries
    `## See also` at line 279 of 524, with ordinary content sections and five atoms after it —
    so every one of those atoms read as "inside the footer" and the page was flagged
    `atom-after-footer` permanently.

    The cost was not cosmetic: `repair_has_work` gates the `[janitor-memory-repair]` dispatch,
    so 13 PROJECT pages looked permanently repairable, the dispatched agent measured them with
    `memgrep lint`, found nothing, and declined — at ~250-300k tokens per no-op. This is the
    SECOND occurrence of the janitor#227 shape (precheck and memgrep disagreeing ⇒ the chore
    re-dispatches forever); the first fix aligned WHICH headings are footers, this one aligns
    WHERE the footer is.
    """
    # NOTE: `_shaped` appends the mandatory `## Notes and lessons learned` itself, so the body
    # must NOT carry one — that trailing Notes IS the page's real footer here.
    p = _shaped(
        tmp_path,
        "a.md",
        body=(
            "Opening fact.\n\n"
            "## See also\n- [[y]]\n\n"          # a MID-PAGE link section...
            "## How it works\n"                  # ...followed by a real content section
            "Body prose.\n\n"
            "^real-atom [desc: legit, keywords: legit atom]\nAtom body."
        ),
    )
    assert mcp.repair_defect(p.read_text(encoding="utf-8")) == "", (
        "an atom in a normal content section must not be read as 'inside the footer' just "
        "because a link section appeared earlier on the page"
    )
    assert mcp.repair_has_work(tmp_path) is False


def test_a_page_not_ending_in_a_footer_has_no_footer_region(tmp_path):
    """If the page does not END in a footer section there is no trailing footer, so an earlier
    footer-ish heading is an ordinary mid-page section and flags nothing.

    `notes=False` because `_shaped`'s appended Notes section would itself become a trailing
    footer and defeat the case under test.
    """
    p = _shaped(
        tmp_path,
        "a.md",
        notes=False,
        body=(
            "## Governed by\n- [[y]]\n\n"
            "## Afterword\n"                     # a non-footer section is LAST
            "^tail-atom [desc: tail, keywords: tail atom]\nTail body."
        ),
    )
    assert mcp._footer_heading_line(p.read_text(encoding="utf-8")) is None


def test_inline_code_span_at_line_start_does_not_open_a_phantom_fence(tmp_path):
    """An inline ```span``` at line start must not swallow every heading below it.

    TRDD-K3PN7QW2 / janitor#277 + #279. CommonMark: a BACKTICK fence's info string may not
    contain a backtick, so ```` ```fence``` ```` at line start opens NOTHING — it is an inline
    code span. This walker's `stripped.startswith("```")` reads it as an opener, flips
    `in_fence`, and never sees a closer, so every heading after it is skipped and the page
    appears to have no footer at all.

    This is the SAME rule the Rust crate's walkers use, and that is exactly why it matters
    here: janitor#227 and #260 were both this precheck and `memgrep lint` disagreeing about
    page structure, which left the repair chore re-dispatching forever at ~250-300k tokens per
    no-op run. The two implementations must move together or the next disagreement is the same
    bug with a new number.
    """
    p = _shaped(
        tmp_path,
        "a.md",
        body=(
            "```fence``` or `inline code` is inert by CommonMark.\n\n"
            "^real-atom [desc: legit, keywords: legit atom]\nAtom body."
        ),
    )
    assert mcp._footer_heading_line(p.read_text(encoding="utf-8")) is not None, (
        "the trailing Notes footer became invisible because an inline code span at line "
        "start was mistaken for a fence opener"
    )


def test_repair_defect_clean_when_atom_precedes_see_also(tmp_path):
    """The correctly-shaped page — atom(s) ABOVE `## See also` — is not flagged
    `atom-after-footer`."""
    p = _shaped(
        tmp_path,
        "a.md",
        marker=True,
        body="A live fact line.\n\n## See also\n- [[y]]",
    )
    assert mcp.repair_defect(p.read_text(encoding="utf-8")) == ""


def test_retro_lesson_has_work_true_for_pointerless_superseded_atom(tmp_path):
    """A curated page with a status:superseded atom marker and NO superseded-by:
    pointer is the retro skill's exact candidate -> work."""
    _shaped(tmp_path, "a.md", body=_RETRO_CANDIDATE)
    assert mcp.retro_lesson_has_work(tmp_path) is True


def test_retro_lesson_has_work_false_once_converted(tmp_path):
    """The superseded-by: pointer is what the conversion stamps — with it present
    the atom no longer matches, so the precheck CONVERGES after the pass."""
    _shaped(tmp_path, "a.md", body=_RETRO_CONVERTED)
    assert mcp.retro_lesson_has_work(tmp_path) is False


def test_retro_lesson_has_work_false_for_valid_atoms(tmp_path):
    """Live (status-valid, or status-less) atoms are never retro candidates."""
    _shaped(tmp_path, "a.md", marker=True)
    assert mcp.retro_lesson_has_work(tmp_path) is False


def test_retro_lesson_has_work_accepts_the_superseeded_misspelling(tmp_path):
    """memgrep's parser tolerates the `superseeded` misspelling on the status value;
    the precheck must match it too or a misspelled retirement is invisible."""
    _shaped(tmp_path, "a.md", body='^old [desc: "d", status:superseeded, keywords: k]\nBody.')
    assert mcp.retro_lesson_has_work(tmp_path) is True


def test_retro_lesson_has_work_ignores_status_text_inside_a_quoted_desc(tmp_path):
    """An atom whose `desc:` PROSE quotes `status:superseded` is not itself superseded.

    Measured false positive 2026-09-03: `wikimem-retrieval-engine.md#ATOM-B9G7-XSR8`
    documents memgrep's superseded-filtering, so its desc legitimately contains the
    phrase. Matching it dispatched a retro-lesson agent that found nothing to do — a
    precheck exists to make that dispatch cheap, so a false fire costs a whole agent run.
    """
    _shaped(
        tmp_path,
        "a.md",
        body='^live [desc: "memgrep excludes status:superseded atoms from search", keywords: k]\nBody.',
    )
    assert mcp.retro_lesson_has_work(tmp_path) is False


def test_retro_lesson_has_work_ignores_pointer_text_inside_a_quoted_desc(tmp_path):
    """The mirror case, which fails the OTHER way: desc prose naming `superseded-by:`
    must not read as a real forward pointer, or a genuinely pointer-less superseded atom
    is reported converted and its real work is HIDDEN rather than invented."""
    _shaped(
        tmp_path,
        "a.md",
        body='^old [status:superseded, desc: "set superseded-by: to the lesson id", keywords: k]\nBody.',
    )
    assert mcp.retro_lesson_has_work(tmp_path) is True


def test_repair_defect_ignores_status_text_inside_a_quoted_desc(tmp_path):
    """`repair_defect` shares the regex and had the same flaw — a desc quoting the status
    reported `superseded-misplaced` and dispatched a repair chore with nothing to repair."""
    page = _shaped(
        tmp_path,
        "a.md",
        body='^live [desc: "memgrep excludes status:superseded atoms from search", keywords: k]\nBody.',
    )
    assert mcp.repair_defect(page.read_text(encoding="utf-8")) != "superseded-misplaced"


def test_retro_lesson_has_work_false_on_empty_and_missing_dir(tmp_path):
    """An empty or non-existent corpus has no retro work (not an error)."""
    assert mcp.retro_lesson_has_work(tmp_path) is False
    assert mcp.retro_lesson_has_work(tmp_path / "nope") is False


def test_content_has_work_retro_lesson_delegates(tmp_path):
    """retro-lesson routes through retro_lesson_has_work (False then True round-trip)."""
    assert mcp.content_has_work("retro-lesson", tmp_path, split_max_bytes=_CAP) is False
    _shaped(tmp_path, "a.md", body=_RETRO_CANDIDATE)
    assert mcp.content_has_work("retro-lesson", tmp_path, split_max_bytes=_CAP) is True


# --------------------------------------------------------------------------- #
# retro_lesson_has_work — UNCHANGED-CORPUS gate (issue #140). This chore has no
# per-page refusal ledger of its own, so this gate is its ONLY protection.
# --------------------------------------------------------------------------- #

def test_retro_lesson_has_work_unchanged_corpus_is_suppressed(tmp_path):
    """A pointer-less superseded atom already seen at the last dispatch (byte-identical
    corpus) is not re-flagged before its recheck window elapses."""
    _shaped(tmp_path, "a.md", body=_RETRO_CANDIDATE)
    assert mcp.retro_lesson_has_work(tmp_path) is True, "no stamp -> fail-open"
    fp = mcp.page_stats(tmp_path)
    assert mcp.retro_lesson_has_work(tmp_path, last_stats=fp, stamp_age_s=60.0) is False


def test_retro_lesson_has_work_changed_page_re_arms(tmp_path):
    """Editing the candidate page must dispatch on the very next cadence."""
    p = _shaped(tmp_path, "a.md", body=_RETRO_CANDIDATE)
    stale = mcp.page_stats(tmp_path)
    p.write_text(p.read_text(encoding="utf-8") + "\nnew fact.\n", encoding="utf-8")
    assert mcp.retro_lesson_has_work(tmp_path, last_stats=stale, stamp_age_s=60.0) is True


def test_retro_lesson_has_work_no_stamp_fails_open(tmp_path):
    """A missing fingerprint or missing stamp age never suppresses."""
    _shaped(tmp_path, "a.md", body=_RETRO_CANDIDATE)
    assert mcp.retro_lesson_has_work(tmp_path, last_stats=None, stamp_age_s=60.0) is True
    assert mcp.retro_lesson_has_work(
        tmp_path, last_stats=mcp.page_stats(tmp_path), stamp_age_s=None
    ) is True


def test_retro_lesson_has_work_stale_stamp_re_arms(tmp_path):
    """Past the recheck window an unchanged corpus dispatches anyway."""
    _shaped(tmp_path, "a.md", body=_RETRO_CANDIDATE)
    fp = mcp.page_stats(tmp_path)
    fresh = mcp.retro_lesson_has_work(tmp_path, last_stats=fp, stamp_age_s=60.0)
    expired = mcp.retro_lesson_has_work(
        tmp_path, last_stats=fp, stamp_age_s=mcp._DEFAULT_RECHECK_S + 1.0
    )
    assert fresh is False and expired is True


# --------------------------------------------------------------------------- #
# FAIL-OPEN on unreadable pages (libs audit L-11)
# --------------------------------------------------------------------------- #

def test_unreadable_page_fails_open_for_read_based_prechecks(tmp_path):
    """A page the precheck cannot READ is NOT provably idle -> True (fail-open),
    never skip-and-suppress (libs audit L-11). The corpus is arranged so every
    readable page has NO work — the flip to True comes solely from the locked one."""
    if os.geteuid() == 0:
        pytest.skip("permission bits do not bind root")
    _shaped(tmp_path, "good.md", marker=True)  # readable: no repair/atomize/merge work
    locked = _shaped(tmp_path, "locked.md", marker=True)
    locked.chmod(0)
    try:
        assert mcp.consolidate_has_work(tmp_path) is True
        assert mcp.repair_has_work(tmp_path) is True
        assert mcp.atomize_has_work(tmp_path) is True
    finally:
        locked.chmod(0o644)  # let pytest's tmp_path cleanup delete it


# --------------------------------------------------------------------------- #
# harvest_has_work — un-mirrored raw buffer notes (the skill's step-1 scan;
# TRDD-3XS3PDCF follow-up, unblocked 2026-07-08)
# --------------------------------------------------------------------------- #

def _isolate_gstate(monkeypatch, tmp_path: Path) -> None:
    """Point the harvest watermark ledger (global_state_dir) at a scratch dir so
    a test never reads/writes the machine's real watermark files."""
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(tmp_path / "gs"))


def test_harvest_has_work_true_for_unmirrored_raw_note(tmp_path, monkeypatch):
    """One raw buffer note, no watermark -> real harvest work."""
    _isolate_gstate(monkeypatch, tmp_path)
    _curated(tmp_path, "raw.md", tier=None, type_="reference")
    assert mcp.harvest_has_work("LOCAL", tmp_path) is True


def test_harvest_has_work_skips_a_note_that_is_not_utf8(tmp_path, monkeypatch):
    """janitor#403: such a note used to raise; as work it would call the agent for ever, since nothing can mirror it."""
    _isolate_gstate(monkeypatch, tmp_path)
    (tmp_path / "a_binary.md").write_bytes(b"\xff\xfe not utf-8")
    assert mcp.harvest_has_work("LOCAL", tmp_path) is False
    _curated(tmp_path, "raw.md", tier=None, type_="reference")
    assert mcp.harvest_has_work("LOCAL", tmp_path) is True, "the notes after it still count"


def test_harvest_has_work_false_when_all_pages_curated(tmp_path, monkeypatch):
    """Every top-level page already curated -> nothing to mirror (the exact
    corpus shape of the two live 2026-07-08 no-op passes this gate kills)."""
    _isolate_gstate(monkeypatch, tmp_path)
    _curated(tmp_path, "a.md", tier="component", type_="reference")
    _curated(tmp_path, "b.md", tier="aspect", type_="project")
    assert mcp.harvest_has_work("LOCAL", tmp_path) is False


def test_harvest_has_work_false_when_raw_note_already_mirrored(tmp_path, monkeypatch):
    """A raw note whose exact content is watermarked as mirrored is done work."""
    _isolate_gstate(monkeypatch, tmp_path)
    import memory_settings
    p = _curated(tmp_path, "raw.md", tier=None, type_="reference")
    memory_settings.harvest_mark_mirrored("LOCAL", str(tmp_path), p.name, p.read_text(encoding="utf-8"))
    assert mcp.harvest_has_work("LOCAL", tmp_path) is False


def test_harvest_has_work_true_when_mirrored_note_edited(tmp_path, monkeypatch):
    """Editing a mirrored buffer note invalidates its watermark hash -> re-mirror."""
    _isolate_gstate(monkeypatch, tmp_path)
    import memory_settings
    p = _curated(tmp_path, "raw.md", tier=None, type_="reference")
    memory_settings.harvest_mark_mirrored("LOCAL", str(tmp_path), p.name, p.read_text(encoding="utf-8"))
    p.write_text(p.read_text(encoding="utf-8") + "\nnew fact.\n", encoding="utf-8")
    assert mcp.harvest_has_work("LOCAL", tmp_path) is True


def test_harvest_has_work_ignores_generated_names_and_subdirs(tmp_path, monkeypatch):
    """MEMORY.md / the generated index files are never mirrored, and the scan is
    TOP-LEVEL ONLY (skill parity: `root.glob('*.md')`) — a raw-shaped note inside a
    subdir must not claim work the skill's own scan would never see."""
    _isolate_gstate(monkeypatch, tmp_path)
    (tmp_path / "MEMORY.md").write_text("# MEMORY — stub\n", encoding="utf-8")
    (tmp_path / "memory-index.md").write_text("index\n", encoding="utf-8")
    (tmp_path / "memory-reorg-proposed.md").write_text("proposals\n", encoding="utf-8")
    _curated(tmp_path / "wikimem", "nested-raw.md", tier=None, type_="reference")
    assert mcp.harvest_has_work("LOCAL", tmp_path) is False


def test_harvest_has_work_false_for_a_tier_less_merge_tombstone(tmp_path, monkeypatch):
    """janitor#450: a consolidate tombstone without `node_type`/`tier` reads like a raw note,
    but it holds only a pointer, so there is nothing to mirror."""
    _isolate_gstate(monkeypatch, tmp_path)
    (tmp_path / "retired.md").write_text(
        "---\nname: retired\n---\n\nMerged into [[survivor]] on 2026-12-17.\n\n## Notes and lessons learned\n",
        encoding="utf-8",
    )
    assert mcp.harvest_has_work("LOCAL", tmp_path) is False


def test_harvest_has_work_false_on_empty_and_missing_dir(tmp_path, monkeypatch):
    """No candidates at all -> provably idle (empty dir and missing dir alike)."""
    _isolate_gstate(monkeypatch, tmp_path)
    assert mcp.harvest_has_work("LOCAL", tmp_path) is False
    assert mcp.harvest_has_work("LOCAL", tmp_path / "absent") is False


def test_harvest_unreadable_note_fails_open(tmp_path, monkeypatch):
    """An unreadable top-level note is NOT provably idle -> True (libs audit L-11)."""
    if os.geteuid() == 0:
        pytest.skip("permission bits do not bind root")
    _isolate_gstate(monkeypatch, tmp_path)
    _curated(tmp_path, "ok.md", tier="component", type_="reference")
    locked = _curated(tmp_path, "locked.md", tier="component", type_="reference")
    locked.chmod(0)
    try:
        assert mcp.harvest_has_work("LOCAL", tmp_path) is True
    finally:
        locked.chmod(0o644)


def test_content_has_work_harvest_fail_open_without_scope(tmp_path, monkeypatch):
    """Without the scope the watermark ledger is unkeyable -> never suppress."""
    _isolate_gstate(monkeypatch, tmp_path)
    _curated(tmp_path, "a.md", tier="component", type_="reference")  # provably idle corpus
    assert mcp.content_has_work("harvest", tmp_path, split_max_bytes=_CAP) is True


def test_content_has_work_harvest_delegates_with_scope(tmp_path, monkeypatch):
    """harvest routes through harvest_has_work (False then True round-trip)."""
    _isolate_gstate(monkeypatch, tmp_path)
    _curated(tmp_path, "a.md", tier="component", type_="reference")
    assert mcp.content_has_work("harvest", tmp_path, split_max_bytes=_CAP, scope="LOCAL") is False
    _curated(tmp_path, "raw.md", tier=None, type_="reference")
    assert mcp.content_has_work("harvest", tmp_path, split_max_bytes=_CAP, scope="LOCAL") is True


# --------------------------------------------------------------------------- #
# harvest_has_work — UNCHANGED-CORPUS gate (issue #140)
# --------------------------------------------------------------------------- #

def test_harvest_has_work_unchanged_corpus_is_suppressed(tmp_path, monkeypatch):
    """An un-mirrored raw note already seen at the last dispatch (byte-identical
    corpus) is not re-flagged before its recheck window elapses."""
    _isolate_gstate(monkeypatch, tmp_path)
    _curated(tmp_path, "raw.md", tier=None, type_="reference")
    assert mcp.harvest_has_work("LOCAL", tmp_path) is True, "no stamp -> fail-open"
    fp = mcp.page_stats(tmp_path)
    assert mcp.harvest_has_work("LOCAL", tmp_path, last_stats=fp, stamp_age_s=60.0) is False


def test_harvest_has_work_changed_page_re_arms(tmp_path, monkeypatch):
    """Editing the raw note must dispatch on the very next cadence."""
    _isolate_gstate(monkeypatch, tmp_path)
    p = _curated(tmp_path, "raw.md", tier=None, type_="reference")
    stale = mcp.page_stats(tmp_path)
    p.write_text(p.read_text(encoding="utf-8") + "\nnew fact.\n", encoding="utf-8")
    assert mcp.harvest_has_work("LOCAL", tmp_path, last_stats=stale, stamp_age_s=60.0) is True


def test_harvest_has_work_no_stamp_fails_open(tmp_path, monkeypatch):
    """A missing fingerprint or missing stamp age never suppresses."""
    _isolate_gstate(monkeypatch, tmp_path)
    _curated(tmp_path, "raw.md", tier=None, type_="reference")
    assert mcp.harvest_has_work("LOCAL", tmp_path, last_stats=None, stamp_age_s=60.0) is True
    assert mcp.harvest_has_work(
        "LOCAL", tmp_path, last_stats=mcp.page_stats(tmp_path), stamp_age_s=None
    ) is True


def test_harvest_has_work_stale_stamp_re_arms(tmp_path, monkeypatch):
    """Past the recheck window an unchanged corpus dispatches anyway."""
    _isolate_gstate(monkeypatch, tmp_path)
    _curated(tmp_path, "raw.md", tier=None, type_="reference")
    fp = mcp.page_stats(tmp_path)
    fresh = mcp.harvest_has_work("LOCAL", tmp_path, last_stats=fp, stamp_age_s=60.0)
    expired = mcp.harvest_has_work(
        "LOCAL", tmp_path, last_stats=fp, stamp_age_s=mcp._DEFAULT_RECHECK_S + 1.0
    )
    assert fresh is False and expired is True


# --------------------------------------------------------------------------- #
# conflict_has_work — the librarian's surfaced candidates ("Empty/absent → stop"
# is the skill's own precondition; TRDD-3XS3PDCF follow-up)
# --------------------------------------------------------------------------- #

def _proposal(d: Path, conflict_lines: list[str]) -> Path:
    """Write a librarian-shaped memory-reorg-proposed.md whose Conflict-candidates
    section holds exactly `conflict_lines` (the librarian's own render shape)."""
    d.mkdir(parents=True, exist_ok=True)
    p = d / "memory-reorg-proposed.md"
    body = [
        "## LOCAL scope", "",
        "### Aggregation candidates", "",
        "- topic `x` (2 notes): a.md, b.md",  # a bullet OUTSIDE the conflict section
        "", "### Conflict candidates", "",
        *conflict_lines,
        "", "### Page shape", "", "- (none)", "",
    ]
    p.write_text("\n".join(body) + "\n", encoding="utf-8")
    return p


def test_conflict_has_work_true_for_real_candidate(tmp_path):
    """A surfaced `- topic ...: a vs b` pair -> the pass has work."""
    _proposal(tmp_path, ["- topic `timeout`: widget-timeout-old vs widget-timeout-new"])
    assert mcp.conflict_has_work(tmp_path) is True


def test_conflict_has_work_false_for_none_sentinel(tmp_path):
    """The librarian's `- (none)` empty marker is NOT a candidate (the exact
    corpus shape of the live 260,931-token no-op of 2026-07-08)."""
    _proposal(tmp_path, ["- (none)"])
    assert mcp.conflict_has_work(tmp_path) is False


def test_conflict_has_work_false_when_proposal_absent(tmp_path):
    """No memory-reorg-proposed.md -> the skill's own 'absent → stop' idle case."""
    assert mcp.conflict_has_work(tmp_path) is False


def test_conflict_has_work_ignores_bullets_outside_the_section(tmp_path):
    """An aggregation/page-shape bullet must never count as a conflict candidate —
    only bullets INSIDE a Conflict-candidates section (any heading ends it)."""
    _proposal(tmp_path, ["- (none)"])  # helper already writes a non-conflict bullet
    assert mcp.conflict_has_work(tmp_path) is False


def test_conflict_has_work_unreadable_proposal_fails_open(tmp_path):
    """A PRESENT but unreadable proposal is not provably idle -> True (L-11)."""
    if os.geteuid() == 0:
        pytest.skip("permission bits do not bind root")
    p = _proposal(tmp_path, ["- (none)"])
    p.chmod(0)
    try:
        assert mcp.conflict_has_work(tmp_path) is True
    finally:
        p.chmod(0o644)


def test_content_has_work_conflict_delegates(tmp_path):
    """conflict routes through conflict_has_work (False then True round-trip)."""
    assert mcp.content_has_work("conflict", tmp_path, split_max_bytes=_CAP) is False
    _proposal(tmp_path, ["- topic `t`: a vs b"])
    assert mcp.content_has_work("conflict", tmp_path, split_max_bytes=_CAP) is True


# --------------------------------------------------------------------------- #
# conflict_has_work — UNCHANGED-CORPUS gate (issue #140). The fingerprint tracks
# the NOTE corpus (conflict candidates are derived from note content), not the
# librarian's `memory-reorg-proposed.md` output — so each test carries at least
# one real note page for the fingerprint to be non-empty.
# --------------------------------------------------------------------------- #

def test_conflict_has_work_unchanged_corpus_is_suppressed(tmp_path):
    """A surfaced pair already seen at the last dispatch (byte-identical note corpus)
    is not re-flagged before its recheck window elapses."""
    _curated(tmp_path, "a.md", tier="component", type_="reference")
    _proposal(tmp_path, ["- topic `t`: a vs b"])
    assert mcp.conflict_has_work(tmp_path) is True, "no stamp -> fail-open"
    fp = mcp.page_stats(tmp_path)
    assert mcp.conflict_has_work(tmp_path, last_stats=fp, stamp_age_s=60.0) is False


def test_conflict_has_work_changed_page_re_arms(tmp_path):
    """Editing/adding a note must dispatch on the very next cadence — a genuinely
    new conflict can only appear when a note is added or edited."""
    p = _curated(tmp_path, "a.md", tier="component", type_="reference")
    _proposal(tmp_path, ["- topic `t`: a vs b"])
    stale = mcp.page_stats(tmp_path)
    p.write_text(p.read_text(encoding="utf-8") + "\nnew fact.\n", encoding="utf-8")
    assert mcp.conflict_has_work(tmp_path, last_stats=stale, stamp_age_s=60.0) is True


def test_conflict_has_work_no_stamp_fails_open(tmp_path):
    """A missing fingerprint or missing stamp age never suppresses."""
    _curated(tmp_path, "a.md", tier="component", type_="reference")
    _proposal(tmp_path, ["- topic `t`: a vs b"])
    assert mcp.conflict_has_work(tmp_path, last_stats=None, stamp_age_s=60.0) is True
    assert mcp.conflict_has_work(
        tmp_path, last_stats=mcp.page_stats(tmp_path), stamp_age_s=None
    ) is True


def test_conflict_has_work_stale_stamp_re_arms(tmp_path):
    """Past the recheck window an unchanged corpus dispatches anyway."""
    _curated(tmp_path, "a.md", tier="component", type_="reference")
    _proposal(tmp_path, ["- topic `t`: a vs b"])
    fp = mcp.page_stats(tmp_path)
    fresh = mcp.conflict_has_work(tmp_path, last_stats=fp, stamp_age_s=60.0)
    expired = mcp.conflict_has_work(
        tmp_path, last_stats=fp, stamp_age_s=mcp._DEFAULT_RECHECK_S + 1.0
    )
    assert fresh is False and expired is True


# ---------------------------------------------------------------------------
# CONSOLIDATE gate 2 — the UNCHANGED-CORPUS proof (TRDD-3XS3PDCF, 2026-07-11).
#
# The structural (tier,type) gate is necessary but NOT sufficient: both live scopes hold
# many `component/reference` pages, so it passes, a ~260k-token agent spawns, and then
# abstains on SUBJECT — which the structural gate never examined. Subject-sameness is a
# semantic judgment we must not guess (the skill's own contract: same subject, "not merely
# sharing keywords"). What we CAN prove is that nothing changed since the agent last looked.
# ---------------------------------------------------------------------------


def _mergeable_pair(root: Path) -> None:
    """Two pages that PASS the structural gate (same tier+type) — so any suppression in
    these tests comes from the fingerprint gate, never from gate 1."""
    _curated(root, "a.md", tier="component", type_="reference")
    _curated(root, "b.md", tier="component", type_="reference")


def test_fingerprint_is_stable_and_stat_only(tmp_path: Path) -> None:
    _mergeable_pair(tmp_path)
    fp1 = mcp.corpus_fingerprint(tmp_path)
    assert fp1 is not None
    assert mcp.corpus_fingerprint(tmp_path) == fp1, "same corpus → same fingerprint"


def test_fingerprint_moves_when_a_page_changes(tmp_path: Path) -> None:
    _mergeable_pair(tmp_path)
    fp1 = mcp.corpus_fingerprint(tmp_path)
    _curated(tmp_path, "c.md", tier="component", type_="reference")   # a NEW page
    assert mcp.corpus_fingerprint(tmp_path) != fp1


def test_unchanged_corpus_is_suppressed(tmp_path: Path) -> None:
    """The whole point: the agent already read exactly this content and reached a verdict.
    Re-spawning it on byte-identical pages cannot produce a different answer."""
    _mergeable_pair(tmp_path)
    assert mcp.consolidate_has_work(tmp_path) is True, "no stamp → fail-open"
    fp = mcp.page_stats(tmp_path)
    assert mcp.consolidate_has_work(tmp_path, last_stats=fp, stamp_age_s=60.0) is False


def test_a_changed_corpus_re_arms_immediately(tmp_path: Path) -> None:
    """Any edit/add/delete must dispatch again on the very next cadence — a new page could
    be the other half of a real merge."""
    _mergeable_pair(tmp_path)
    stale = mcp.page_stats(tmp_path)
    _curated(tmp_path, "c.md", tier="component", type_="reference")
    assert mcp.consolidate_has_work(tmp_path, last_stats=stale, stamp_age_s=60.0) is True


def test_suppression_expires_so_nothing_is_hidden_forever(tmp_path: Path) -> None:
    """Bounds the two cases an unchanged corpus could still hide work: an agent that
    CRASHED mid-pass, and LLM non-determinism. After the recheck window we dispatch anyway."""
    _mergeable_pair(tmp_path)
    fp = mcp.page_stats(tmp_path)
    fresh = mcp.consolidate_has_work(tmp_path, last_stats=fp, stamp_age_s=60.0)
    expired = mcp.consolidate_has_work(
        tmp_path, last_stats=fp, stamp_age_s=mcp._DEFAULT_CONSOLIDATE_RECHECK_S + 1.0
    )
    assert fresh is False and expired is True


def test_missing_stamp_fails_open(tmp_path: Path) -> None:
    """No fingerprint or no stamp age → dispatch. We never suppress on missing evidence."""
    _mergeable_pair(tmp_path)
    assert mcp.consolidate_has_work(tmp_path, last_stats=None, stamp_age_s=60.0) is True
    assert mcp.consolidate_has_work(
        tmp_path, last_stats=mcp.page_stats(tmp_path), stamp_age_s=None
    ) is True


def test_structural_gate_still_suppresses_regardless_of_fingerprint(tmp_path: Path) -> None:
    """Gate 1 is unchanged: a corpus with no legal-merge pair at all is still suppressed."""
    _curated(tmp_path, "a.md", tier="component", type_="reference")
    _curated(tmp_path, "b.md", tier="component", type_="project")   # different type
    assert mcp.consolidate_has_work(tmp_path) is False


def test_content_has_work_threads_the_stamp_through(tmp_path: Path) -> None:
    _mergeable_pair(tmp_path)
    fp = mcp.page_stats(tmp_path)
    assert mcp.content_has_work(
        "consolidate", tmp_path, split_max_bytes=_CAP, last_stats=fp, stamp_age_s=60.0
    ) is False
    assert mcp.content_has_work("consolidate", tmp_path, split_max_bytes=_CAP) is True


# --------------------------------------------------------------------------- #
# issue #114 — the dispatch that could only ever refuse
# --------------------------------------------------------------------------- #


def _tiered_page(root: Path, name: str, tier: str, size: int) -> Path:
    p = root / name
    p.write_text(
        f"---\nname: {name[:-3]}\ndescription: \"d\"\nocd: 2026-01-01\nlmd: 2026-01-02\n"
        f"metadata:\n  node_type: memory\n  tier: {tier}\n---\n" + ("x" * size) + "\n",
        encoding="utf-8",
    )
    return p


def test_an_oversized_COMPONENT_is_surfaced_not_dispatched(tmp_path: Path) -> None:
    """The split skill MUST refuse an over-cap `tier: component` — one element, one page — so
    dispatching the agent for it spends a full context (~260k tokens, twice in one session)
    reaching the same refusal, and nothing re-tiers the page, so it recurs forever. The finding is
    NOT dropped: it moves to `oversized_mistiered_pages`, which costs a stat + 2 KB."""
    _tiered_page(tmp_path, "big-component.md", "component", 5000)
    assert mcp.split_has_work(tmp_path, max_bytes=1000) is False, "must not dispatch a refusal"
    found = mcp.oversized_mistiered_pages(tmp_path, max_bytes=1000)
    assert [p.name for p, _t in found] == ["big-component.md"]
    assert found[0][1] == "component"


def test_an_oversized_HUB_still_dispatches(tmp_path: Path) -> None:
    """The narrowing must not suppress REAL work — a hub/aspect over the cap is splittable (the
    splitter synthesizes seams), and that is the case the chore exists for."""
    _tiered_page(tmp_path, "big-hub.md", "hub", 5000)
    assert mcp.split_has_work(tmp_path, max_bytes=1000) is True
    assert mcp.oversized_mistiered_pages(tmp_path, max_bytes=1000) == []


def test_an_oversized_page_with_NO_readable_tier_still_dispatches(tmp_path: Path) -> None:
    """Unknown is not refusable. A page whose tier cannot be read may well be splittable, so it
    falls through to the normal dispatch path — the fail-open direction."""
    (tmp_path / "untiered.md").write_text(
        "---\nname: untiered\ndescription: \"d\"\n---\n" + ("x" * 5000), encoding="utf-8"
    )
    assert mcp.split_has_work(tmp_path, max_bytes=1000) is True
    assert mcp.oversized_mistiered_pages(tmp_path, max_bytes=1000) == []


def test_a_component_UNDER_the_cap_is_not_a_mistier(tmp_path: Path) -> None:
    """Being a component is fine; being a component that outgrew one element is the finding."""
    _tiered_page(tmp_path, "small-component.md", "component", 10)
    assert mcp.oversized_mistiered_pages(tmp_path, max_bytes=1000) == []


# --------------------------------------------------------------------------- #
# the per-CANDIDATE refusal ledger (issue #131) — conflict_has_work's filter
# --------------------------------------------------------------------------- #

def _pair(d: Path) -> tuple[Path, Path]:
    """Two real pages a conflict bullet can name, so the ledger can hash them."""
    a, b = d / "alpha.md", d / "beta.md"
    a.write_text("alpha body\n", encoding="utf-8")
    b.write_text("beta body\n", encoding="utf-8")
    return a, b


def _bullet() -> str:
    return "- topic `keychain`: alpha.md vs beta.md"


def test_conflict_pairs_parses_the_librarian_render_shape(tmp_path):
    """The pair identity — not just the bullet count — is what a refusal is keyed on."""
    _proposal(tmp_path, [_bullet(), "- topic `x`: c.md vs d.md"])
    assert mcp.conflict_pairs(tmp_path) == [("alpha.md", "beta.md"), ("c.md", "d.md")]


# --------------------------------------------------------------------------- #
# issue #162 — conflict_pairs must not attribute another scope's candidates to
# the scope being gated. The librarian writes ONE combined proposal (one
# `## <SCOPE> scope` block per scope) into the LOCAL root, so an unscoped read of
# the LOCAL root previously collected USER/PROJECT bullets too.
# --------------------------------------------------------------------------- #

def _multi_scope_proposal(d: Path, sections: dict[str, list[str]]) -> Path:
    """Write a librarian-shaped proposal with ONE `## <SCOPE> scope` block per key of
    `sections` — the exact combined-proposal shape `_render_scope_section` produces
    when the librarian runs multiple scopes into one file."""
    d.mkdir(parents=True, exist_ok=True)
    p = d / "memory-reorg-proposed.md"
    lines: list[str] = []
    for scope, conflict_lines in sections.items():
        lines += [
            f"## {scope} scope", "",
            "### Aggregation candidates", "", "- (none)", "",
            "### Conflict candidates", "",
            *conflict_lines,
            "", "### Page shape", "", "- (none)", "",
        ]
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def test_conflict_pairs_is_scoped_to_its_own_heading(tmp_path):
    """A LOCAL-scoped read must not collect the bullets sitting under `## USER scope`."""
    _multi_scope_proposal(tmp_path, {
        "LOCAL": ["- (none)"],
        "USER": ["- topic `x`: acceptance-criteria-expire.md vs claude-code-billing-modes.md"],
    })
    assert mcp.conflict_pairs(tmp_path, scope="LOCAL") == []
    assert mcp.conflict_pairs(tmp_path, scope="USER") == [
        ("acceptance-criteria-expire.md", "claude-code-billing-modes.md")
    ]


def test_conflict_pairs_without_a_scope_scans_every_section(tmp_path):
    """No `scope` given -> the degraded legacy scan (every section) — unchanged behavior
    for callers that cannot name a scope."""
    _multi_scope_proposal(tmp_path, {
        "LOCAL": ["- topic `t`: a.md vs b.md"],
        "USER": ["- topic `x`: c.md vs d.md"],
    })
    assert mcp.conflict_pairs(tmp_path) == [("a.md", "b.md"), ("c.md", "d.md")]


def test_conflict_has_work_does_not_fire_on_another_scopes_candidates(tmp_path):
    """THE #162 defect, reproduced exactly: a LOCAL root holding an empty LOCAL section
    plus a non-empty USER section must NOT be stamped due for the LOCAL chore — those
    pairs (and the #131 ledger key built from them) do not exist under the LOCAL root."""
    _multi_scope_proposal(tmp_path, {
        "LOCAL": ["- (none)"],
        "USER": ["- topic `x`: a.md vs b.md"],
    })
    assert mcp.conflict_has_work(tmp_path, scope="LOCAL") is False
    assert mcp.conflict_has_work(tmp_path, scope="USER") is True


def test_a_refused_pair_does_not_redispatch(tmp_path, monkeypatch):
    """THE defect (#131/#106): the librarian re-lists a pair the agent already declined, and a
    non-empty list was read as unfinished work — a full ~170k-token dispatch to re-derive one `no`."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _pair(tmp_path)
    _proposal(tmp_path, [_bullet()])
    assert mcp.conflict_has_work(tmp_path, scope="LOCAL") is True  # nobody has ruled yet

    memory_refusals.record("conflict", "LOCAL", tmp_path, [a, b], reason="different subjects")

    assert mcp.conflict_has_work(tmp_path, scope="LOCAL") is False


def test_editing_a_judged_page_re_arms_the_chore(tmp_path, monkeypatch):
    """The precision the corpus fingerprint lacks: a refusal expires on ITS OWN candidates' content,
    so editing the very pages under judgement legitimately re-opens the question."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _pair(tmp_path)
    _proposal(tmp_path, [_bullet()])
    memory_refusals.record("conflict", "LOCAL", tmp_path, [a, b], reason="different subjects")
    assert mcp.conflict_has_work(tmp_path, scope="LOCAL") is False

    # SAME BYTE LENGTH, different content. A size-or-mtime fingerprint passes this test only by
    # accident of the edit being longer; caught by mutation-checking the hash down to `st_size`,
    # which survived until this line pinned the claim the module actually makes.
    assert len("alpha body\n") == len("ALPHA BODY\n")
    a.write_text("ALPHA BODY\n", encoding="utf-8")

    assert mcp.conflict_has_work(tmp_path, scope="LOCAL") is True


def test_a_touch_does_NOT_re_arm_a_refused_pair(tmp_path, monkeypatch):
    """The other half of hashing CONTENT: metadata churn is not a new question.

    The corpus fingerprint hashes size+mtime because it must stay free over a whole corpus. A
    refusal covers two or three named files, so it can afford the truth — and must, or any tool
    that rewrites a page byte-identically silently re-arms every refusal in the scope.
    """
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _pair(tmp_path)
    _proposal(tmp_path, [_bullet()])
    memory_refusals.record("conflict", "LOCAL", tmp_path, [a, b], reason="different subjects")

    os.utime(a, (2_000_000_000, 2_000_000_000))  # mtime moves, content does not
    a.write_text(a.read_text(encoding="utf-8"), encoding="utf-8")  # rewritten, byte-identical

    assert mcp.conflict_has_work(tmp_path, scope="LOCAL") is False


def test_an_unrelated_edit_does_NOT_re_arm_a_refused_pair(tmp_path, monkeypatch):
    """The whole reason this is keyed on the CANDIDATE: the fingerprint gate re-arms every refused
    pair at once on any edit anywhere in the scope."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _pair(tmp_path)
    _proposal(tmp_path, [_bullet()])
    memory_refusals.record("conflict", "LOCAL", tmp_path, [a, b], reason="different subjects")

    (tmp_path / "unrelated.md").write_text("a page nobody judged\n", encoding="utf-8")

    assert mcp.conflict_has_work(tmp_path, scope="LOCAL") is False


def test_one_unrefused_pair_keeps_the_chore_due(tmp_path, monkeypatch):
    """Idle means EVERY surfaced pair is refused — one open question is still work."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _pair(tmp_path)
    (tmp_path / "gamma.md").write_text("gamma\n", encoding="utf-8")
    (tmp_path / "delta.md").write_text("delta\n", encoding="utf-8")
    _proposal(tmp_path, [_bullet(), "- topic `x`: gamma.md vs delta.md"])
    memory_refusals.record("conflict", "LOCAL", tmp_path, [a, b], reason="different subjects")

    assert mcp.conflict_has_work(tmp_path, scope="LOCAL") is True


def test_a_refusal_expires_after_the_ttl(tmp_path, monkeypatch):
    """The backstop for a crashed agent and for LLM non-determinism — same 7 days the fingerprint
    gate already uses, because two expiries for the same doubt would be a coin flip."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _pair(tmp_path)
    memory_refusals.record("conflict", "LOCAL", tmp_path, [a, b], reason="x", now=1_000_000)
    assert memory_refusals.is_refused("conflict", "LOCAL", tmp_path, [a, b], now=1_000_000) is True
    later = 1_000_000 + memory_refusals.DEFAULT_TTL_S
    assert memory_refusals.is_refused("conflict", "LOCAL", tmp_path, [a, b], now=later) is False


def test_pair_order_does_not_matter(tmp_path, monkeypatch):
    """`(a, b)` and `(b, a)` are the SAME candidate; a re-ordered listing must not walk past it."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _pair(tmp_path)
    memory_refusals.record("conflict", "LOCAL", tmp_path, [a, b], reason="x")
    assert memory_refusals.is_refused("conflict", "LOCAL", tmp_path, [b, a]) is True


def test_an_unreadable_candidate_is_never_recorded_as_refused(tmp_path, monkeypatch):
    """An entry that cannot say what it was looking at can never be invalidated by an edit — that is
    a permanent silence, not a refusal."""
    _isolate_gstate(monkeypatch, tmp_path)
    missing = tmp_path / "gone.md"
    assert memory_refusals.record("conflict", "LOCAL", tmp_path, [missing], reason="x") is False
    assert memory_refusals.is_refused("conflict", "LOCAL", tmp_path, [missing]) is False


def test_without_a_scope_the_filter_never_suppresses(tmp_path, monkeypatch):
    """The ledger is keyed per (intervention, scope, root); no scope ⇒ no read ⇒ no suppression."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _pair(tmp_path)
    _proposal(tmp_path, [_bullet()])
    memory_refusals.record("conflict", "LOCAL", tmp_path, [a, b], reason="x")
    assert mcp.conflict_has_work(tmp_path) is True


def test_an_unparseable_bullet_is_not_a_refused_one(tmp_path, monkeypatch):
    """A rendering change must degrade to dispatch, never to silence."""
    _isolate_gstate(monkeypatch, tmp_path)
    _proposal(tmp_path, ["- some future bullet shape nobody parsed"])
    assert mcp.conflict_has_work(tmp_path, scope="LOCAL") is True


def test_the_refusal_ledger_is_bounded(tmp_path, monkeypatch):
    """Bounded store (repo invariant S3/S4) — newest kept, oldest evicted."""
    _isolate_gstate(monkeypatch, tmp_path)
    for i in range(memory_refusals.REFUSALS_MAX + 15):
        p = tmp_path / f"p{i}.md"
        p.write_text(f"page {i}\n", encoding="utf-8")
        memory_refusals.record("conflict", "LOCAL", tmp_path, [p], reason="x", now=1_000_000 + i)
    ledger = memory_refusals.read("conflict", "LOCAL", tmp_path)
    assert len(ledger) == memory_refusals.REFUSALS_MAX
    assert f"p{memory_refusals.REFUSALS_MAX + 14}.md" in ledger
    assert "p0.md" not in ledger


# --------------------------------------------------------------------------- #
# repair's per-PAGE refusal filter (issue #124, on the #131 ledger)
# --------------------------------------------------------------------------- #

def test_a_page_whose_defect_cannot_be_made_to_stick_stops_being_a_candidate(tmp_path, monkeypatch):
    """The second-order cost in #124: an unfixable defect does not merely waste a pass.

    The ranking is by defect count, so a page nothing can fix is picked AHEAD of pages that can
    be — the unfixable defect starves the fixable ones. A recorded refusal takes it out of the
    running until its own bytes change.
    """
    _isolate_gstate(monkeypatch, tmp_path)
    p = _shaped(tmp_path, "a.md", notes=False)
    assert mcp.repair_has_work(tmp_path, scope="LOCAL") is True

    memory_refusals.record("repair", "LOCAL", tmp_path, [p], reason="an external writer re-imposes it")

    assert mcp.repair_has_work(tmp_path, scope="LOCAL") is False


def test_an_external_rewrite_re_arms_the_repair_question(tmp_path, monkeypatch):
    """The re-ask condition is the page's OWN bytes — which is exactly when an external writer
    touching it should re-open the question, without the janitor having to detect that writer."""
    _isolate_gstate(monkeypatch, tmp_path)
    p = _shaped(tmp_path, "a.md", notes=False)
    memory_refusals.record("repair", "LOCAL", tmp_path, [p], reason="an external writer re-imposes it")
    assert mcp.repair_has_work(tmp_path, scope="LOCAL") is False

    p.write_text(p.read_text(encoding="utf-8") + "\nrewritten by something else\n", encoding="utf-8")

    assert mcp.repair_has_work(tmp_path, scope="LOCAL") is True


def test_one_unrefused_broken_page_keeps_repair_due(tmp_path, monkeypatch):
    """Suppression needs EVERY defective page ruled on — one open one is still work."""
    _isolate_gstate(monkeypatch, tmp_path)
    a = _shaped(tmp_path, "a.md", notes=False)
    _shaped(tmp_path, "b.md", notes=False)
    memory_refusals.record("repair", "LOCAL", tmp_path, [a], reason="unfixable")

    assert mcp.repair_has_work(tmp_path, scope="LOCAL") is True


def test_repair_without_a_scope_never_suppresses(tmp_path, monkeypatch):
    """No scope ⇒ the ledger cannot be read ⇒ the gate keeps its old behavior."""
    _isolate_gstate(monkeypatch, tmp_path)
    p = _shaped(tmp_path, "a.md", notes=False)
    memory_refusals.record("repair", "LOCAL", tmp_path, [p], reason="unfixable")
    assert mcp.repair_has_work(tmp_path) is True


def test_repair_has_work_true_on_desc_less_atom(tmp_path):
    """TRDD-3SOO1RWE: an atom marker without a desc (or with unquoted PROSE desc) is
    repair work — same SSOT check (atom_desc_violations) verify_repair enforces, so
    the precheck and the commit-time bar cannot drift. Extending the precheck is
    safe ONLY because the repair skill backfills descs (WN7M829Y's no-churn rule)."""
    _shaped(
        tmp_path, "a.md",
        body=(
            "^NODESC01 [keywords: some_fact, ocd: 2026-08-01, lmd: 2026-08-01]\n"
            "A durable fact line about the subject.\n"
        ),
    )
    assert mcp.repair_has_work(tmp_path) is True


def test_repair_has_work_false_on_quoted_and_legacy_slug_descs(tmp_path):
    """The complement pinning the bar EXACTLY at memgrep's: a quoted desc and an
    unquoted clean legacy slug are both fine — no churn dispatches for them."""
    _shaped(
        tmp_path, "a.md",
        body=(
            '^GOOD0001 [desc:"a fine summary", keywords: k_one, ocd: 2026-08-01, lmd: 2026-08-01]\n'
            "fact one.\n"
            "^SLUG0002 [desc: clean_legacy_slug, keywords: k_two, ocd: 2026-08-01, lmd: 2026-08-01]\n"
            "fact two.\n"
        ),
    )
    assert mcp.repair_has_work(tmp_path) is False


# ── consolidate's refusal filter (TRDD-9MQ25PNH) ──────────────────────────────────────
# The gate stamps a PER-PAGE stat map, not one digest, so it can ask WHICH pages moved and
# skip those already covered by a live refusal. `page_stats` keys on (size, mtime_ns) while a
# refusal keys on CONTENT — that asymmetry is the whole mechanism, and each test below pins
# one corner of it.
#
# FALSIFIED 2026-08-05, and the result is worth stating so nobody over-reads this block:
# deleting the filter fails EXACTLY ONE of these — `test_mtime_churn_inside_a_refused_group`.
# The other four pass with or without it, because they exercise paths the filter never
# reaches (two must dispatch either way; the recording-a-refusal case is suppressed by the
# EMPTY-DIFF branch, not by the filter). They are REGRESSION GUARDS on the surrounding
# contract — most importantly that a landed refusal must not itself re-arm the chore, which
# is what rules out the narrowed-digest design — not evidence that the filter works.
# A test that still passes with the feature removed is not testing the feature.


def _consolidate_pair(d: Path) -> tuple[Path, Path]:
    """Two pages that form a legal merge pair, so gate 1 always passes and the tests are
    exercising gate 2 + the refusal filter rather than the structural short-circuit."""
    return (_curated(d, "a.md", tier="component", type_="reference"),
            _curated(d, "b.md", tier="component", type_="reference"))


def test_mtime_churn_inside_a_refused_group_does_not_re_dispatch(tmp_path, monkeypatch):
    """THE WIN. A byte-identical rewrite moves mtime, so the stat map changes and the old
    whole-corpus gate re-opened a ~279k dispatch. The refusal still matches (it hashes
    CONTENT), so the moved page is covered and there is genuinely nothing new to look at.

    This matters because the corpus is rewritten constantly by things that change no
    meaning — the other memory chores, a memgrep reindex, a git checkout.
    """
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _consolidate_pair(tmp_path)
    stamp = mcp.page_stats(tmp_path)
    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b], reason="distinct subjects")

    a.write_text(a.read_text(encoding="utf-8"), encoding="utf-8")   # byte-identical
    os.utime(a, (2_000_000_000, 2_000_000_000))                     # mtime moves

    assert mcp.page_stats(tmp_path) != stamp, "precondition: the stat map really did move"
    assert mcp.consolidate_has_work(
        tmp_path, last_stats=stamp, stamp_age_s=60.0, scope="LOCAL"
    ) is False



def test_editing_a_refused_page_re_arms_because_its_refusal_stops_matching(tmp_path, monkeypatch):
    """The refusal is conditioned on per-page content, so a REAL edit voids that page's coverage —
    no expiry bookkeeping of our own. TRDD-MHG11027 changed the rule deliberately: the edited
    page re-arms the chore while its unedited siblings stay covered (it was whole-group before)."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _consolidate_pair(tmp_path)
    stamp = mcp.page_stats(tmp_path)
    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b], reason="distinct subjects")

    a.write_text(a.read_text(encoding="utf-8") + "\na genuinely new fact\n", encoding="utf-8")

    assert mcp.refusal_covered_pages(tmp_path, "LOCAL") == {"b.md"}
    assert mcp.consolidate_has_work(
        tmp_path, last_stats=stamp, stamp_age_s=60.0, scope="LOCAL"
    ) is True


def test_recording_a_refusal_touches_no_file_so_the_gate_stays_shut(tmp_path, monkeypatch):
    """The regression that forced per-page stats over a narrowed digest.

    The stamp is taken at DISPATCH time, BEFORE the agent records its refusals. A digest
    computed over "pages not currently refused" would therefore differ from its own stamp the
    moment a refusal lands, buying one spurious ~279k dispatch after every productive round.
    A refusal is written to the ledger, not to the corpus, so the stat map is untouched.
    """
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _consolidate_pair(tmp_path)
    stamp = mcp.page_stats(tmp_path)

    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b], reason="distinct subjects")

    assert mcp.page_stats(tmp_path) == stamp, "recording a refusal must not touch the corpus"
    assert mcp.consolidate_has_work(
        tmp_path, last_stats=stamp, stamp_age_s=60.0, scope="LOCAL"
    ) is False


def test_a_change_outside_every_refusal_still_re_arms(tmp_path, monkeypatch):
    """The filter must never swallow a genuinely new page — it could be half of a real merge,
    and the agent's own manual survey is a documented discovery path we must not disable."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _consolidate_pair(tmp_path)
    stamp = mcp.page_stats(tmp_path)
    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b], reason="distinct subjects")

    _curated(tmp_path, "c.md", tier="component", type_="reference")   # brand new page

    assert mcp.consolidate_has_work(
        tmp_path, last_stats=stamp, stamp_age_s=60.0, scope="LOCAL"
    ) is True


def test_without_a_scope_the_filter_is_skipped_never_inverted(tmp_path, monkeypatch):
    """No scope ⇒ the ledger cannot be read ⇒ we fall back to "any movement dispatches".
    Absent evidence must never become a suppression."""
    _isolate_gstate(monkeypatch, tmp_path)
    a, b = _consolidate_pair(tmp_path)
    stamp = mcp.page_stats(tmp_path)
    memory_refusals.record("consolidate", "LOCAL", tmp_path, [a, b], reason="distinct subjects")
    os.utime(a, (2_000_000_000, 2_000_000_000))

    assert mcp.consolidate_has_work(tmp_path, last_stats=stamp, stamp_age_s=60.0) is True


# --------------------------------------------------------------------------- #
# repair_defect — the SINGLE-SOURCE reason-bearing predicate (janitor#227)
# --------------------------------------------------------------------------- #

def test_repair_defect_empty_on_well_formed_page(tmp_path):
    """A fully-shaped page has no defect -> repair_defect returns ""."""
    p = _shaped(tmp_path, "a.md")
    assert mcp.repair_defect(p.read_text(encoding="utf-8")) == ""


def _bare(d: Path) -> Path:
    p = d / "bare.md"
    p.write_text("no frontmatter\n", encoding="utf-8")
    return p


def test_repair_defect_slugs_match_each_condition(tmp_path):
    """Every branch of repair_defect returns its own stable, documented slug —
    the CLI prints these verbatim, so they are a contract, not an implementation
    detail."""
    cases = [
        (lambda d: _bare(d), "no-frontmatter"),
        (lambda d: _shaped(d, "a.md", drop=("description",)), "missing-key:description"),
        (lambda d: _shaped(d, "a.md", drop=("tier",)), "illegal-tier"),
        (lambda d: _shaped(d, "a.md", tier="banana"), "illegal-tier"),
        (lambda d: _shaped(d, "a.md", notes=False), "no-notes-heading"),
        (lambda d: _shaped(d, "a.md", dates_top_level=False), "nested-only-dates"),
        (lambda d: _shaped(d, "a.md", tier="aspect", body="A rule.\n\n## Governed by\n- [[x]]"),
         "inverted-tier-shape"),
        (lambda d: _shaped(d, "a.md", body="A fact.\n\n## Applies to\n- [[x]]"),
         "inverted-tier-shape"),
    ]
    for i, (build, expect) in enumerate(cases):
        sub = tmp_path / f"case{i}"
        sub.mkdir()
        p = build(sub)
        got = mcp.repair_defect(p.read_text(encoding="utf-8"))
        assert got == expect, f"case {i}: expected {expect!r}, got {got!r}"


def test_repair_defect_superseded_slug(tmp_path):
    """The superseded-atom misplacement branch reports its own stable slug."""
    p = _shaped(
        tmp_path, "a.md",
        marker=True,
        body="^fact-1 [desc: x, keywords: y, status: superseded]\nsome body\n",
    )
    assert mcp.repair_defect(p.read_text(encoding="utf-8")) == "superseded-misplaced"


def test_page_needs_repair_matches_repair_defect_exactly(tmp_path):
    """`_page_needs_repair` must flag EXACTLY the same set repair_defect flags —
    it is now a thin `bool(repair_defect(text))` wrapper, and this proves the
    refactor changed no outcome (janitor#227: same conditions, same order, same
    behavior, only a reason was added)."""
    good = _shaped(tmp_path, "good.md")
    bad_missing_key = _shaped(tmp_path / "b1", "a.md", drop=("tier",))
    bad_tier = _shaped(tmp_path / "b2", "a.md", tier="banana")
    bad_notes = _shaped(tmp_path / "b3", "a.md", notes=False)
    bad_dates = _shaped(tmp_path / "b4", "a.md", dates_top_level=False)
    bare = tmp_path / "b5" / "bare.md"
    bare.parent.mkdir()
    bare.write_text("no frontmatter\n", encoding="utf-8")

    for p, expect_flagged in (
        (good, False),
        (bad_missing_key, True),
        (bad_tier, True),
        (bad_notes, True),
        (bad_dates, True),
        (bare, True),
    ):
        text = p.read_text(encoding="utf-8")
        assert mcp._page_needs_repair(text) is expect_flagged
        assert mcp._page_needs_repair(text) == bool(mcp.repair_defect(text))


# --------------------------------------------------------------------------- #
# tier-shape is a HEADING test, not a substring test (janitor#284)
# --------------------------------------------------------------------------- #

def test_prose_quoting_a_footer_heading_does_not_flag_a_component(tmp_path):
    """The self-announcing half of janitor#284.

    `has_applies` was `"## Applies to" in text`, so a component page whose lesson
    EXPLAINS the tier shape was flagged for it. The sentence below is the real one
    that tripped it, from a page on this host — the page was reported as mis-tiered
    because it correctly documented that it is not. It was also permanently
    unfixable: the only way to clear a substring match is to reword the lesson, and
    the never-delete-knowledge rule forbids that, so the repair chore could only
    ever refuse it.
    """
    p = _shaped(
        tmp_path, "a.md",
        body="This page has `## Governed by` and no `## Applies to` — it is a component.",
    )
    assert mcp.repair_defect(p.read_text(encoding="utf-8")) == ""


def test_prose_mention_cannot_SUPPRESS_a_real_inversion(tmp_path):
    """The dangerous half of janitor#284, and the reason this is a fix rather than a
    tweak: the aspect/hub branch reads `and not has_applies`, so a single prose
    mention flipped a genuinely inverted page to CLEAN.

    A false positive argues with you; this one just makes a real defect disappear,
    leaving "the scope is clean" indistinguishable from "the detector was blinded".
    The page below IS inverted — an aspect that only receives — and says the words in
    prose. It must still be caught.
    """
    p = _shaped(
        tmp_path, "a.md", tier="aspect",
        body=("A rule that radiates.\n\nUnlike a page with `## Applies to`, this one\n"
              "only receives.\n\n## Governed by\n- [[x]]"),
    )
    assert mcp.repair_defect(p.read_text(encoding="utf-8")) == "inverted-tier-shape"


def test_a_real_heading_is_still_detected_in_both_directions(tmp_path):
    """The anchor must not over-correct: an ACTUAL `^## Applies to` heading still
    decides the verdict, which is the behaviour the two pre-existing cases pin."""
    receiver = _shaped(tmp_path / "r", "a.md", tier="aspect",
                       body="A rule.\n\n## Governed by\n- [[x]]")
    radiator = _shaped(tmp_path / "d", "a.md",
                       body="A fact.\n\n## Applies to\n- [[x]]")
    assert mcp.repair_defect(receiver.read_text(encoding="utf-8")) == "inverted-tier-shape"
    assert mcp.repair_defect(radiator.read_text(encoding="utf-8")) == "inverted-tier-shape"


def test_an_indented_heading_is_not_a_heading(tmp_path):
    """`^## Applies to` is column-anchored on purpose. An indented line is markdown
    content (a list continuation or a code block), not a section this page radiates
    from — treating it as one is the same prose-vs-structure confusion, one level in.
    """
    p = _shaped(tmp_path, "a.md", body="A fact.\n\n    ## Applies to\n    - [[x]]")
    assert mcp.repair_defect(p.read_text(encoding="utf-8")) == ""


# ── relocate (TRDD-QDYQLM5V) — duty-14 gate + candidates ────────────────────────────

_RELOCATE_PAGE_UNCITED = (
    "---\nname: r\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n"
    "a fact with no citation.\n\n## Notes and lessons learned\n"
    "[^1]: [id:ATOM-AAAA-0001, status:valid, keywords:\"k\", ocd:2026-01-01, lmd:2026-01-01] DO NOT x.\n"
)

_RELOCATE_PAGE_CITED = (
    "---\nname: r\nocd: 2026-01-01\nlmd: 2026-01-02\ndescription: \"d\"\n---\n"
    "a fact. [^1]\n\n## Notes and lessons learned\n"
    "[^1]: [id:ATOM-AAAA-0001, status:valid, keywords:\"k\", ocd:2026-01-01, lmd:2026-01-01] DO NOT x.\n"
)


@pytest.fixture
def _pin_memgrep(monkeypatch):
    """Point the gate's own find_memgrep() at the tree-built binary (the lint-gate
    module's pattern): without this, the test guards on one binary and exercises a
    code path that hunts for another."""
    from conftest import MEMGREP_BIN_PATH
    if MEMGREP_BIN_PATH:
        monkeypatch.setenv("MEMGREP_BIN", MEMGREP_BIN_PATH)


def test_relocate_zero_uncited_findings_is_proven_idle(tmp_path, _pin_memgrep):
    """A page whose lesson IS cited produces no lesson-uncited finding — the pass's
    only candidate channel is empty, so idleness is proven and the gate suppresses."""
    (tmp_path / "r.md").write_text(_RELOCATE_PAGE_CITED, encoding="utf-8")
    assert mcp.relocate_has_work(tmp_path) is False


def test_relocate_an_uncited_page_level_lesson_has_work(tmp_path, _pin_memgrep):
    """The duty-14 channel: an uncited page-level lesson is flagged lesson-uncited —
    nonzero candidates, so a semantic triple judgment remains and the gate runs."""
    (tmp_path / "r.md").write_text(_RELOCATE_PAGE_UNCITED, encoding="utf-8")
    assert mcp.relocate_has_work(tmp_path) is True


def test_relocate_findings_carry_the_triple_fields(tmp_path, _pin_memgrep):
    """The candidate query's evidence fields: page path and footnote id, which the
    agent uses to name (lesson, current-page, better-page)."""
    (tmp_path / "r.md").write_text(_RELOCATE_PAGE_UNCITED, encoding="utf-8")
    findings = mcp.relocate_lesson_findings(tmp_path)
    assert len(findings) == 1
    path, _line, footnote = findings[0]
    assert path.endswith("r.md")
    assert footnote == "1"


def test_relocate_refused_page_is_not_work(tmp_path, _pin_memgrep):
    """A page the ledger already covers (judged a legitimate LINK-and-leave) stops
    being work — otherwise the pass re-fires on the same refusal forever."""
    (tmp_path / "r.md").write_text(_RELOCATE_PAGE_UNCITED, encoding="utf-8")
    memory_refusals.record(
        "relocate", "PROJECT", tmp_path, [tmp_path / "r.md"],
        reason="test: judged page-level by design",
    )
    assert mcp.relocate_has_work(
        tmp_path, scope="PROJECT", now=int(time.time())
    ) is False
    memory_refusals.clear("relocate", "PROJECT", tmp_path, [tmp_path / "r.md"])


def test_content_has_work_relocate_branch(tmp_path, _pin_memgrep):
    """The dispatch branch: content_has_work('relocate', ...) delegates to the gate."""
    assert mcp.content_has_work(
        "relocate", tmp_path, split_max_bytes=_CAP
    ) is False  # empty corpus → zero findings → proven idle


def test_content_has_work_relocate_fail_open_without_memgrep(tmp_path, monkeypatch):
    """No memgrep → the gate cannot verify → fail CLOSED was enrich's choice for a
    LINT-OWNED defect, and relocate matches it: return False, never a blind True that
    would spawn an agent with no linter either."""
    monkeypatch.delenv("MEMGREP_BIN", raising=False)
    monkeypatch.setattr(mcp, "relocate_lesson_findings", lambda _root: [])
    (tmp_path / "r.md").write_text(_RELOCATE_PAGE_UNCITED, encoding="utf-8")
    assert mcp.content_has_work("relocate", tmp_path, split_max_bytes=_CAP) is False


def test_relocate_settings_key_resolves_and_is_registered():
    """interval_s_for('relocate') must not raise ValueError at the first heartbeat —
    the settings registry, DEFAULTS and _PER_DAY_KEYS all carry the new key."""
    import memory_settings

    assert "relocate" in memory_settings.INTERVENTIONS
    assert memory_settings.INTERVENTIONS["relocate"] == "relocate_per_day"
    assert "relocate_per_day" in memory_settings.DEFAULTS
    assert memory_settings.interval_s_for("relocate") < float("inf")


def test_relocate_offtopic_atom_scenario(tmp_path, monkeypatch):
    """Acceptance box 4 of TRDD-QDYQLM5V, scenario half: an atom off-topic for its
    page and on-topic for another is MOVED (real memgrep migrate-mem-atom), the
    source retains a [[link]], and neither body loses bytes. The crash half of the
    box is covered at verb level by
    migrate_crash_between_writes_leaves_a_recoverable_duplicate_never_a_loss."""
    from conftest import MEMGREP_BIN_PATH
    if MEMGREP_BIN_PATH is None:
        pytest.skip("memgrep binary unavailable")
    import os as _os
    import subprocess
    monkeypatch.setenv("MEMGREP_BIN", MEMGREP_BIN_PATH)

    src = tmp_path / "bulk-lane.md"
    dst = tmp_path / "test-isolation.md"
    atom = (
        "^ATOM-BLKL-TEST [desc: \"test isolation lesson parked off-topic\", "
        # Key-phrases are _-joined per the wikimem grammar (`keywords: a_phrase another_phrase`) —
        # the write gate (wave-2, TRDD-XI10BA5D) refuses space-separated multi-word phrases because
        # parse_block_props tokenises on whitespace and the dupe rule then counts shared words
        # like `state`/`test` as duplicates.
        "keywords: \"monkeypatched_CLAUDE_PROJECT_DIR test_wrote_real_state_dir "
        "test_isolation_janitor why_did_my_test_write_the_real_state "
        "shared_cache_between_tests isolated_state_dir test_polluted_machine_state "
        "lru_cached_project_root state_project_root_cache\", "
        "ocd: 2026-01-01, lmd: 2026-01-01]\n\n"
        "DO NOT assume a monkeypatched CLAUDE_PROJECT_DIR isolates janitor state in tests, "
        "BECAUSE state.project_root/janitor_root/state_dir/log_dir are lru-cached "
        "process-wide. DO point the caches at the tmp path instead.\n"
    )
    src.write_text(
        "---\nname: bulk-lane\nocd: 2026-01-01\nlmd: 2026-01-01\n"
        "description: \"the daemon bulk lane\"\ntier: component\n---\n"
        "Bulk-lane facts live here.\n\n## Notes and lessons learned\n" + atom,
        encoding="utf-8",
    )
    dst.write_text(
        "---\nname: test-isolation\nocd: 2026-01-01\nlmd: 2026-01-01\n"
        "description: \"a unit test wrote to the REAL state dir\"\ntier: component\n---\n"
        "Test-isolation facts live here.\n\n## Notes and lessons learned\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        [MEMGREP_BIN_PATH, "migrate-mem-atom", "ATOM-BLKL-TEST",
         "--from", str(src), "--to", str(dst), "--leave-link"],
        capture_output=True, text=True, timeout=60, check=False,
        env={**_os.environ, "MEMGREP_BIN": MEMGREP_BIN_PATH},
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout

    dst_after = dst.read_text(encoding="utf-8")
    src_after = src.read_text(encoding="utf-8")
    assert "ATOM-BLKL-TEST" in dst_after, "atom must land on the on-topic page"
    assert "ATOM-BLKL-TEST" not in src_after, "atom must LEAVE the source page, not be copied"
    # byte-for-byte payload conservation (box 4's letter): the full atom body the test
    # wrote must survive verbatim on the destination — a net-byte bound can pass while
    # content is lost under the link scaffolding's growth, so it is not evidence. The
    # one permitted delta is trailing-newline layout, which the verb's section re-layout
    # legitimately changes (an lmd bump changes frontmatter; the payload does not move).
    assert " ".join(atom.split()) in " ".join(dst_after.split()), (
        "the atom's body must survive byte-for-byte (whitespace-layout aside) on dst"
    )
    assert "bulk-lane" in dst_after, "source must retain a [[link]] to the move"


# ── duty-15 create-path (TRDD-VIFQ1LKI): survey-then-mint acceptance tests ──────────

_DESC_15_PHRASES = (
    "how does test isolation work / what is test isolation / why did a unit test write "
    "the real state dir / test isolation janitor / shared cache between tests / "
    "monkeypatch did not isolate state / state leaked between tests / test polluted "
    "machine state / isolated state dir for tests / lru cached project root in tests / "
    "why does my test write real state / per-test state isolation / the test was not "
    "isolated / cross-test state leak / clean state per test"
)


def _page15(d: Path, name: str, description: str = _DESC_15_PHRASES) -> Path:
    """A minimal VALID wikimem page (the shape `memgrep lint` accepts) for the
    duty-15 fixtures; the 15-phrase description clears the verb's own floor."""
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{name}.md"
    p.write_text(
        f"---\nname: {name}\ndescription: \"{description}\"\n"
        "ocd: 2026-01-01\nlmd: 2026-01-01\nmetadata:\n  node_type: memory\n"
        "  type: reference\n  tier: component\n---\n\n"
        f"# {name}\n\n## Notes and lessons learned\n",
        encoding="utf-8",
    )
    return p


def test_duty15_no_page_anywhere_mints_one(tmp_path, monkeypatch):
    """Acceptance box 4, first half (TRDD-VIFQ1LKI): an off-topic atom whose topic has
    NO page in ANY of the three scope roots → the survey is genuinely empty → the page
    is minted through `new-mem-topic` and the returned destination exists on disk."""
    from conftest import MEMGREP_BIN_PATH
    if MEMGREP_BIN_PATH is None:
        pytest.skip("memgrep binary unavailable")
    local_root, user_root = tmp_path / "local", tmp_path / "user"
    project_root = tmp_path / "project" / "memory"
    monkeypatch.setenv("WIKIMEM_LOCAL_SCOPE_PATH", str(tmp_path / "mint-local"))
    created, destination = mcp.relocate_survey_then_create(
        "test-isolation", "private-project", [local_root, user_root, project_root],
        _DESC_15_PHRASES, memgrep_bin=MEMGREP_BIN_PATH,
    )
    assert created is True, "an empty 3-root survey must mint the page"
    assert destination is not None and destination.is_file(), (
        "the minted page must exist on disk via the write verb"
    )
    text = destination.read_text(encoding="utf-8")
    assert 'name: test-isolation' in text
    assert "## Notes and lessons learned" in text, (
        "the verb's scaffold must carry the mandatory section (lint-clean by construction)"
    )
    # and nothing landed in the survey roots — the mint went to the SCOPE root
    # (private-project → WIKIMEM_PROJECT_SCOPE_PATH, never set here), not a survey root.
    # WIKIMEM_LOCAL_SCOPE_PATH is set only to prove the local root stays empty too.
    assert not local_root.exists() or not any(local_root.iterdir())
    assert not (tmp_path / "mint-local" / "test-isolation.md").exists()


def test_duty15_topic_owned_under_a_different_name_mints_nothing(tmp_path, monkeypatch):
    """Acceptance box 4, second half: the topic already has a page under a different
    name → the survey FINDS it → no page is created and the found page is returned as
    the destination the MOVE then targets."""
    from conftest import MEMGREP_BIN_PATH
    if MEMGREP_BIN_PATH is None:
        pytest.skip("memgrep binary unavailable")
    project_root = tmp_path / "project" / "memory"
    state_reaper = _page15(project_root, "state-reaper")
    before = sorted(p.name for p in project_root.iterdir())
    created, destination = mcp.relocate_survey_then_create(
        "test isolation", "private-project", [project_root],
        _DESC_15_PHRASES, memgrep_bin=MEMGREP_BIN_PATH,
    )
    assert created is False, "a same-subject page under a different name must NOT mint"
    assert destination == state_reaper, (
        "the found page IS the destination the move proceeds to"
    )
    assert sorted(p.name for p in project_root.iterdir()) == before, "corpus untouched"


def test_duty15_fail_closed_without_memgrep(tmp_path, monkeypatch):
    """No binary → the survey cannot run → nothing is minted, `(False, None)` — the
    enrich/relocate fail-CLOSED shape (no linter, no verified fix, no mint)."""
    import user_mem_lib
    monkeypatch.setattr(user_mem_lib, "find_memgrep", lambda: None)
    created, destination = mcp.relocate_survey_then_create(
        "test isolation", "private-project", [tmp_path],
        _DESC_15_PHRASES, memgrep_bin=None,
    )
    assert created is False and destination is None


def test_duty15_single_root_hit_still_suppresses_mint(tmp_path, monkeypatch):
    """The card's WHY for the 3-root rule, inverted: the survey is only as strong as
    its roots — a topic owned in ONE of several roots is still owned, and the helper
    must find it there rather than mint the near-synonym duty 10 undoes."""
    from conftest import MEMGREP_BIN_PATH
    if MEMGREP_BIN_PATH is None:
        pytest.skip("memgrep binary unavailable")
    user_root = tmp_path / "user"
    user_root.mkdir()
    existing = _page15(user_root, "state-reaper")
    created, destination = mcp.relocate_survey_then_create(
        "test isolation", "private-project",
        [tmp_path / "empty-local", user_root, tmp_path / "empty-project"],
        _DESC_15_PHRASES, memgrep_bin=MEMGREP_BIN_PATH,
    )
    assert created is False
    assert destination == existing


def test_duty15_page_created_between_survey_and_mint_is_returned(tmp_path, monkeypatch):
    """Race (TRDD-VIFQ1LKI): a page appearing after an empty survey makes the real
    `new-mem-topic` refuse; one re-survey returns that page as `(False, page)`. The
    shim only sequences the real binary: it creates the competing page right after the
    first real `recall` has answered (a hand-written valid page standing in for a
    peer's mint) and logs each verb it forwards."""
    from conftest import MEMGREP_BIN_PATH
    if MEMGREP_BIN_PATH is None:
        pytest.skip("memgrep binary unavailable")
    root = tmp_path / "local"
    root.mkdir()
    staged = _page15(tmp_path / "staged", "test-isolation")
    verb_log = tmp_path / "verbs.log"
    shim = tmp_path / "memgrep-shim.sh"
    shim.write_text(
        "#!/bin/sh\n"
        f'echo "$1" >> "{verb_log}"\n'
        f'if [ "$1" = recall ] && [ ! -e "{tmp_path}/raced" ]; then\n'
        f'  touch "{tmp_path}/raced"\n'
        f'  "{MEMGREP_BIN_PATH}" "$@"; rc=$?\n'
        f'  cp "{staged}" "{root}/test-isolation.md"\n'
        "  exit $rc\n"
        "fi\n"
        f'exec "{MEMGREP_BIN_PATH}" "$@"\n',
        encoding="utf-8",
    )
    shim.chmod(0o755)
    monkeypatch.setenv("WIKIMEM_LOCAL_SCOPE_PATH", str(root))
    created, destination = mcp.relocate_survey_then_create(
        "test-isolation", "local", [root], _DESC_15_PHRASES, memgrep_bin=str(shim),
    )
    assert created is False, "the refused mint must not report a creation"
    assert destination is not None and destination.is_file()
    assert destination == root / "test-isolation.md"
    assert sorted(p.name for p in root.glob("*.md")) == ["test-isolation.md"]
    assert verb_log.read_text(encoding="utf-8").split() == ["recall", "new-mem-topic", "recall"], (
        "expected: empty survey, refused mint, one re-survey"
    )
