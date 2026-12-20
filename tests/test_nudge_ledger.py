"""scripts/lib/nudge_ledger.py: the Python read side of the hooks/nudge mod ledger (TRDD-GOLIQHY3).

The mod writes one JSON line per nudge, {"sha256", "epoch", "session_id"}, right before it types
the nudge as the user. These tests pin the reader: the match window, clock skew, torn lines and
the hash format the mod writes (sha256 of the UTF-8 text, lowercase hex).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts" / "lib"))

import nudge_ledger  # noqa: E402

NOW = 1_800_000_000
NUDGE = "Continue with the board: work TRDD-ABCD1234 (todo) \"x\" and finish it, then take the next card. Remaining: 3 agent-actionable cards and 2 open GitHub issues."


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write(state_dir: Path, *lines: str) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    nudge_ledger.ledger_path(state_dir).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")


def _entry(text: str, epoch: int) -> str:
    return json.dumps({"sha256": _sha(text), "epoch": epoch, "session_id": "s1"})


def test_the_ledger_path_is_the_one_the_mod_writes(tmp_path: Path) -> None:
    """The mod writes <root>/.janitor/state/nudge-submitted.jsonl (logic.ts LEDGER_RELATIVE_PATH)."""
    assert nudge_ledger.ledger_path(tmp_path / ".janitor" / "state") == tmp_path / ".janitor" / "state" / "nudge-submitted.jsonl"


def test_the_python_readers_resolve_the_path_the_mod_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """dispatch.py and on-prompt-submit.py pass state.state_dir(); the mod writes
    <$.session.root()>/<LEDGER_RELATIVE_PATH of logic.ts>. Both must name the same file."""
    import re  # noqa: PLC0415

    import state  # noqa: PLC0415

    logic = (_ROOT / "hooks" / "nudge" / "logic.ts").read_text(encoding="utf-8")
    found = re.search(r"export const LEDGER_RELATIVE_PATH = \"([^\"]+)\"", logic)
    assert found is not None, "logic.ts no longer declares LEDGER_RELATIVE_PATH"
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    for cached in (state.project_root, state.janitor_root, state.state_dir):
        cached.cache_clear()
    try:
        assert nudge_ledger.ledger_path(state.state_dir()) == tmp_path / found.group(1)
    finally:
        for cached in (state.project_root, state.janitor_root, state.state_dir):
            cached.cache_clear()


def test_the_digest_format_is_lowercase_sha256_hex() -> None:
    """FIPS 180-4 vector for "abc": the format the mod sha256Hex writes."""
    assert _sha("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert _sha("abc") in nudge_ledger.prompt_digests("abc")


def test_no_ledger_means_no_entry(tmp_path: Path) -> None:
    assert nudge_ledger.read_entries(tmp_path) == []
    assert not nudge_ledger.submitted_within(tmp_path, NOW, 120)
    assert not nudge_ledger.is_nudge_prompt(NUDGE, tmp_path, NOW)


def test_a_fresh_entry_marks_the_exact_prompt(tmp_path: Path) -> None:
    _write(tmp_path, _entry(NUDGE, NOW - 2))
    assert nudge_ledger.is_nudge_prompt(NUDGE, tmp_path, NOW)


def test_another_prompt_is_not_marked(tmp_path: Path) -> None:
    """Only the hashed text matches: the owner typing anything else still counts as the owner."""
    _write(tmp_path, _entry(NUDGE, NOW - 2))
    assert not nudge_ledger.is_nudge_prompt("please fix the flaky test", tmp_path, NOW)
    assert not nudge_ledger.is_nudge_prompt(NUDGE + " and more", tmp_path, NOW)


@pytest.mark.parametrize("prompt", [f"  {NUDGE}\n", f"context another hook added\n{NUDGE}"], ids=["whitespace", "prepended-line"])
def test_whitespace_and_a_prepended_line_still_match(tmp_path: Path, prompt: str) -> None:
    _write(tmp_path, _entry(NUDGE, NOW - 2))
    assert nudge_ledger.is_nudge_prompt(prompt, tmp_path, NOW)


@pytest.mark.parametrize(("age", "matches"), [(0, True), (299, True), (300, False), (3600, False), (-60, True), (-61, False)])
def test_the_match_window_and_clock_skew(tmp_path: Path, age: int, matches: bool) -> None:
    """Fresh means -60 s <= age < 300 s: an old entry, or one stamped far in the future, matches nothing."""
    _write(tmp_path, _entry(NUDGE, NOW - age))
    assert nudge_ledger.is_nudge_prompt(NUDGE, tmp_path, NOW) is matches


@pytest.mark.parametrize(("age", "within"), [(0, True), (119, True), (120, False), (-60, True), (-61, False)])
def test_submitted_within_the_deferral_window(tmp_path: Path, age: int, within: bool) -> None:
    _write(tmp_path, _entry(NUDGE, NOW - age))
    assert nudge_ledger.submitted_within(tmp_path, NOW, 120) is within


def test_torn_and_malformed_lines_are_skipped(tmp_path: Path) -> None:
    """Only well-formed lines count; a torn or foreign line never raises and never matches."""
    good = _entry(NUDGE, NOW - 5)
    _write(
        tmp_path,
        "{\"sha256\": \"ab",
        "[1, 2]",
        json.dumps({"sha256": _sha(NUDGE).upper(), "epoch": NOW}),
        json.dumps({"sha256": _sha(NUDGE)[:10], "epoch": NOW}),
        json.dumps({"sha256": _sha(NUDGE), "epoch": True}),
        json.dumps({"sha256": _sha(NUDGE), "epoch": str(NOW)}),
        good,
    )
    assert nudge_ledger.read_entries(tmp_path) == [(_sha(NUDGE), NOW - 5)]


def test_only_malformed_lines_match_nothing(tmp_path: Path) -> None:
    _write(tmp_path, json.dumps({"sha256": _sha(NUDGE).upper(), "epoch": NOW}), "not json")
    assert not nudge_ledger.is_nudge_prompt(NUDGE, tmp_path, NOW)
    assert not nudge_ledger.submitted_within(tmp_path, NOW, 120)


def test_an_oversized_ledger_is_not_read(tmp_path: Path) -> None:
    """The mod keeps a few lines; a file over MAX_LEDGER_BYTES is not its file and is ignored."""
    filler = "x" * (nudge_ledger.MAX_LEDGER_BYTES + 1)
    _write(tmp_path, _entry(NUDGE, NOW - 1), filler)
    assert nudge_ledger.read_entries(tmp_path) == []
