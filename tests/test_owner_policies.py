"""TRDD-3Q2S97DT phase B: owner policy records — provenance only, no admission change.

Two pins, neither of which grants anything: the policy hash names the owner quote in the card
(a provenance record, never consulted by admission), and `open_ticket` still refuses
`worktree-review` — an inert record opens no ticket.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import owner_policies
import tickets

REPO_ROOT = Path(__file__).resolve().parents[1]
CARD_GLOB = "TRDD-????????_??????[+-]????-3Q2S97DT-*.md"
CARD_DATE_SHAPE = re.compile(r"^TRDD-\d{8}_\d{6}[+-]\d{4}-3Q2S97DT-")
CARD_DIRS = (REPO_ROOT / "design" / "tasks", REPO_ROOT / "design" / "archived")
RULING_PREFIX = "- 2026-11-29T20:51:06+0100"
QUOTE_MARKER = "(chat, verbatim): \""
EXPECTED_SHA256 = "c9dbff6fc0433898938e2ce8cb37feef513630df0d73126699ee5ca704a3ba6e"


def _the_card() -> Path:
    """The ONE card file for TRDD-3Q2S97DT across the live and archived zones.

    Exactly one match is required: a twin in `design/archived/` would mean two texts claim
    to record the same owner ruling, and hashing either one would pin an arbitrary copy."""
    globbed = [p for dir_ in CARD_DIRS if dir_.is_dir() for p in sorted(dir_.glob(CARD_GLOB))]
    matches = [p for p in globbed if CARD_DATE_SHAPE.match(p.name)]
    assert len(matches) == 1, (
        f"expected exactly one 3Q2S97DT card with the TRDD-<8d>_<6d><offset> date shape; "
        f"globbed {globbed}, kept {matches}"
    )
    return matches[0]


def _owner_quote() -> str:
    card = _the_card().read_text(encoding="utf-8")
    rulings = [line for line in card.splitlines() if line.startswith(RULING_PREFIX)]
    assert len(rulings) == 1, f"expected exactly one {RULING_PREFIX} ruling, found {rulings}"
    quote = rulings[0].split(QUOTE_MARKER, 1)[1]
    assert quote.endswith("\""), quote
    return quote[:-1]


def test_exactly_one_policy_exists() -> None:
    assert len(owner_policies.POLICIES) == 1


def test_only_worktree_review_has_a_policy() -> None:
    for kind in tickets.KIND_REGISTRY:
        assert owner_policies.policy_for(kind) is None, f"`{kind}` must not have an owner policy"


def test_unknown_kind_has_no_policy() -> None:
    assert owner_policies.policy_for("code-defect") is None
    assert owner_policies.policy_for("") is None


def test_policy_hash_records_the_card_quote_as_provenance_only() -> None:
    """The hash is provenance — it ties the record to the owner's words in the card — and
    nothing reads it to admit a ticket; the refusal test below proves that."""
    pol = owner_policies.policy_for("worktree-review")
    assert pol is not None
    assert pol.card == "3Q2S97DT"
    assert pol.scope == "project"
    assert pol.owner_quote_sha256 == EXPECTED_SHA256
    assert pol.owner_quote_sha256 == hashlib.sha256(_owner_quote().encode("utf-8")).hexdigest()


def test_open_ticket_refuses_worktree_review_even_with_the_mode_on(
    tmp_path: Path, monkeypatch
) -> None:
    """The policy record is inert: it must not admit a ticket. Mode on plus the exact card
    the policy names is the strongest case a caller can make, and it still refuses.

    Both spellings are exercised — an explicit `state_dir` and NO `state_dir` — with the
    default redirected to a SEPARATE disposable directory, so a refusal that wrote through
    `tickets.tickets_dir()`'s fallback could not hide. Both stores must stay empty."""
    monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WORKTREE_STEWARD", "on")
    default_state = tmp_path / "default-state"
    default_state.mkdir()
    explicit_state = tmp_path / "explicit-state"
    explicit_state.mkdir()
    monkeypatch.setattr(tickets.state, "state_dir", lambda: default_state)
    for kwargs in ({"state_dir": explicit_state}, {}):
        ticket, why = tickets.open_ticket(
            kind="worktree-review",
            title="t",
            evidence=["e"],
            trdd="3Q2S97DT",
            **kwargs,
        )
        assert ticket is None
        assert "unknown ticket kind" in why, why
        assert list(explicit_state.iterdir()) == [], "a refused ticket must write nothing"
        assert list(default_state.iterdir()) == [], "a refused ticket must not fall back to the default state dir"
