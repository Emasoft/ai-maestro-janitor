"""Tests for `scripts/lib/owner_message.py`, the reader behind the keep-going nudge's owner quote.

TRDD-5AFVXQKS step B moved this reader out of `external_clear` (deleted with the compaction
machinery); these cases carry over the behaviour its tests pinned (TRDD-6IFL3OXG, TRDD-DZ1KOGAC,
TRDD-0UQSAFCW, af09571b). Real files on disk, no mocks.
"""

from __future__ import annotations

import json
from pathlib import Path

import owner_message as om


def _typed(ts: str, text: object) -> dict:
    return {"type": "user", "timestamp": ts, "origin": {"kind": "human"}, "message": {"role": "user", "content": text}}


def _write(path: Path, rows: list[dict], *, pad_bytes: int = 0) -> Path:
    """Write `rows` as JSONL; `pad_bytes` of assistant filler go AFTER them to push them back."""
    lines = [json.dumps(r) for r in rows]
    filler = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "x" * 4000}]}}
    while pad_bytes > 0:
        line = json.dumps(filler)
        lines.append(line)
        pad_bytes -= len(line) + 1
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_newest_typed_owner_message_is_returned_with_its_timestamp(tmp_path: Path) -> None:
    """The newest human row wins; text is whitespace-collapsed."""
    p = _write(tmp_path / "t.jsonl", [_typed("2026-11-01T10:00:00Z", "old goal"), _typed("2026-11-02T10:00:00Z", "new\n  goal")])
    assert om.newest_owner_message(p) == ("2026-11-02T10:00:00Z", "new goal")


def test_a_bare_control_word_is_skipped_for_the_older_message_with_content(tmp_path: Path) -> None:
    """A trailing "resume" or "continue" carries no goal, so the older real message is returned."""
    p = _write(tmp_path / "t.jsonl", [_typed("a", "fix the bug"), _typed("b", "resume"), _typed("c", "continue")])
    assert om.newest_owner_message(p) == ("a", "fix the bug")


def test_a_mid_turn_queued_human_attachment_counts_and_a_peer_attachment_does_not(tmp_path: Path) -> None:
    """A queued_command typed by the owner is an owner message; one with another origin is not."""
    human = {"type": "attachment", "timestamp": "h", "attachment": {
        "type": "queued_command", "prompt": "typed while you worked", "commandMode": "prompt", "origin": {"kind": "human"}}}
    peer = {"type": "attachment", "timestamp": "p", "attachment": {
        "type": "queued_command", "prompt": "peer text", "commandMode": "prompt", "origin": {"kind": "peer"}}}
    p = _write(tmp_path / "t.jsonl", [human, peer])
    assert om.newest_owner_message(p) == ("h", "typed while you worked")


def test_an_image_with_text_prompt_quotes_the_text_not_a_python_repr(tmp_path: Path) -> None:
    """af09571b: a block-list prompt joins its text blocks."""
    row = {"type": "attachment", "timestamp": "t", "attachment": {
        "type": "queued_command", "commandMode": "prompt", "origin": {"kind": "human"},
        "prompt": [{"type": "image", "source": {}}, {"type": "text", "text": "look at this"}]}}
    p = _write(tmp_path / "t.jsonl", [row])
    assert om.newest_owner_message(p) == ("t", "look at this")


def test_sidechain_heartbeat_and_meta_rows_are_not_the_owner(tmp_path: Path) -> None:
    """A subagent turn, a janitor heartbeat and a hidden system reminder are never quoted."""
    side = {**_typed("s", "subagent words"), "isSidechain": True}
    beat = {"type": "user", "timestamp": "b", "isMeta": True, "message": {"role": "user", "content": "[janitor-heartbeat] /x/stub.py"}}
    meta = {"type": "user", "timestamp": "m", "isMeta": True, "message": {"role": "user", "content": "<system-reminder>x</system-reminder>"}}
    p = _write(tmp_path / "t.jsonl", [_typed("o", "the real goal"), side, beat, meta])
    assert om.newest_owner_message(p) == ("o", "the real goal")


def test_an_owner_message_beyond_the_primary_window_is_found_by_widening(tmp_path: Path) -> None:
    """TRDD-0UQSAFCW: a message pushed back past the 512 KiB window is still found."""
    p = _write(tmp_path / "t.jsonl", [_typed("far", "the far goal")], pad_bytes=om._PRIMARY_TAIL_BYTES + 200_000)
    assert p.stat().st_size > om._PRIMARY_TAIL_BYTES
    assert om.newest_owner_message(p) == ("far", "the far goal")


def test_the_radii_double_from_the_primary_window_and_stop_at_the_file_size() -> None:
    """The schedule: 512 KiB, 1 MiB, 2 MiB, ... until it covers the file."""
    assert list(om._widening_radii(3 * 1024 * 1024)) == [524_288, 1_048_576, 2_097_152, 4_194_304]
    assert list(om._widening_radii(100)) == [524_288]


def test_missing_empty_and_garbage_files_return_none(tmp_path: Path) -> None:
    """Never raises: no file, an empty file and non-JSON lines all give None."""
    assert om.newest_owner_message(tmp_path / "absent.jsonl") is None
    (tmp_path / "empty.jsonl").write_text("", encoding="utf-8")
    assert om.newest_owner_message(tmp_path / "empty.jsonl") is None
    (tmp_path / "junk.jsonl").write_bytes(b"not json\n\xff\xfe\n[1,2]\n")
    assert om.newest_owner_message(tmp_path / "junk.jsonl") is None


def test_age_words_and_ts_epoch() -> None:
    """Ages read in whole units; an unusable timestamp reads "time unknown"."""
    base = om.ts_epoch("2026-11-01T00:00:00Z")
    assert base is not None
    assert om.age_words("2026-11-01T00:00:00Z", now=base + 30) == "less than a minute ago"
    assert om.age_words("2026-11-01T00:00:00Z", now=base + 60) == "1 minute ago"
    assert om.age_words("2026-11-01T00:00:00Z", now=base + 7200) == "2 hours ago"
    assert om.age_words("", now=base) == "time unknown"
    assert om.ts_epoch("not a date") is None


def test_quote_clips_and_defangs_a_heartbeat_marker() -> None:
    """Quoted text is untrusted: it is clipped and cannot form a bare [janitor-...] token."""
    assert om.quote("abcdef", 3) == "abc…"
    assert "[janitor-resume]" not in om.quote("[janitor-resume] do it", 160)
