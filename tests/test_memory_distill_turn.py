"""Tests for memory_distill_turn: reading one turn out of a transcript and rendering it (TRDD-UDQLNMWP).

Synthetic transcripts in the measured record shapes (build 2.1.332), written to real files; no mocks.
"""

from __future__ import annotations

import json
from pathlib import Path

import memory_distill_turn as mdt
import pytest


def _user(pid: str, content: object, **extra: object) -> dict:
    return {"type": "user", "promptId": pid, "message": {"role": "user", "content": content}, **extra}


def _assistant(*blocks: dict) -> dict:
    return {"type": "assistant", "message": {"role": "assistant", "content": list(blocks)}}


def _text(t: str) -> dict:
    return {"type": "text", "text": t}


def _write(path: Path, rows: list[dict]) -> list[int]:
    """Write `rows` as JSONL; return the byte offset each row starts at."""
    offsets, pos, out = [], 0, []
    for row in rows:
        line = json.dumps(row) + "\n"
        offsets.append(pos)
        pos += len(line.encode("utf-8"))
        out.append(line)
    path.write_text("".join(out), encoding="utf-8")
    return offsets


def test_subagent_transcript_finds_the_direct_and_the_workflow_file(tmp_path: Path) -> None:
    """The direct subagents/agent-<id>.jsonl wins; a workflow subagent one level down is found too."""
    main = tmp_path / "s1.jsonl"
    direct = tmp_path / "s1" / "subagents" / "agent-a1.jsonl"
    nested = tmp_path / "s1" / "subagents" / "workflows" / "wf_9" / "agent-a2.jsonl"
    for p in (direct, nested):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("", encoding="utf-8")
    assert mdt.subagent_transcript(main, "s1", "a1") == direct
    assert mdt.subagent_transcript(main, "s1", "a2") == nested
    assert mdt.subagent_transcript(main, "s1", "a3") is None


def test_subagent_transcript_refuses_an_id_that_is_not_one_path_segment(tmp_path: Path) -> None:
    """An id with a slash or dots could leave the subagents folder, so it is refused, not joined.

    The escape target exists here, so a missing id check would return it instead of None.
    """
    (tmp_path / "s1" / "subagents" / "agent-x").mkdir(parents=True)
    escape = tmp_path / "s1" / "evil.jsonl"
    escape.write_text("", encoding="utf-8")
    assert (tmp_path / "s1" / "subagents" / "agent-x/../../evil.jsonl").is_file()
    assert mdt.subagent_transcript(tmp_path / "s1.jsonl", "s1", "x/../../evil") is None
    assert mdt.subagent_transcript(tmp_path / "s1.jsonl", "../s1", "a1") is None


def test_agent_type_reads_the_meta_file_beside_the_transcript(tmp_path: Path) -> None:
    """agentType comes from agent-<id>.meta.json; a missing meta file gives an empty string."""
    t = tmp_path / "agent-a1.jsonl"
    (tmp_path / "agent-a1.meta.json").write_text(json.dumps({"agentType": "ai-maestro-janitor:janitor-memory-subconscious-agent"}), encoding="utf-8")
    assert mdt.agent_type(t) == "ai-maestro-janitor:janitor-memory-subconscious-agent"
    assert mdt.agent_type(tmp_path / "agent-a2.jsonl") == ""


def test_read_window_keeps_whole_lines_only(tmp_path: Path) -> None:
    """A last line with no newline yet is dropped, even when it already parses, and every kept record
    carries the offset its line starts at. WHY even a parsable one: Claude Code ends every record with a
    newline, so a line without it is still being written or was cut by the window end."""
    p = tmp_path / "t.jsonl"
    offsets = _write(p, [_user("p1", "one"), _assistant(_text("two"))])
    with p.open("ab") as fh:
        fh.write(json.dumps(_assistant(_text("three"))).encode("utf-8"))
    records, from_zero = mdt.read_window(p, 0, p.stat().st_size)
    assert from_zero is True
    assert [r.offset for r in records] == offsets
    assert records[1].entry["type"] == "assistant"


def test_read_window_drops_the_line_the_window_start_cuts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """When the look-back starts inside a record, that partial record is not parsed."""
    p = tmp_path / "t.jsonl"
    offsets = _write(p, [_user("p0", "x" * 500), _user("p1", "kept"), _assistant(_text("a"))])
    monkeypatch.setattr(mdt, "LOOKBACK_BYTES", 0)
    records, from_zero = mdt.read_window(p, offsets[0] + 10, p.stat().st_size)
    assert from_zero is False
    assert [r.offset for r in records] == offsets[1:]


def test_select_turn_takes_the_last_turn_that_opens_before_the_end(tmp_path: Path) -> None:
    """The turn runs from its opening record to the next opening; a later turn is not included."""
    p = tmp_path / "t.jsonl"
    rows = [_user("p1", "first"), _assistant(_text("a1")), _user("p2", "second"), _assistant(_text("a2")), _user("p2", [{"type": "tool_result", "tool_use_id": "t", "content": "out"}]), _assistant(_text("a2b")), _user("p3", "third")]
    offsets = _write(p, rows)
    records, from_zero = mdt.read_window(p, 0, offsets[6])
    turn, head_read = mdt.select_turn(records, offsets[6], from_zero=from_zero)
    assert head_read is True
    assert [r.offset for r in turn] == offsets[2:6]


def test_select_turn_reports_a_missing_opening_when_the_window_starts_mid_turn(tmp_path: Path) -> None:
    """A window whose first promptId record is a tool_result began inside the turn."""
    rec = mdt.Record(100, _user("p1", [{"type": "tool_result", "tool_use_id": "t", "content": "x"}]))
    turn, head_read = mdt.select_turn([rec, mdt.Record(200, _assistant(_text("a")))], 300, from_zero=False)
    assert len(turn) == 2
    assert head_read is False


def test_render_shows_the_owner_prompt_and_never_tool_output() -> None:
    """Owner text, assistant text, tool call descriptions and a failure line are kept; tool output is not."""
    records = [
        mdt.Record(0, _user("p1", "why does the build fail", origin={"kind": "human"})),
        mdt.Record(1, _assistant({"type": "thinking", "thinking": "SECRET-THOUGHT"}, _text("Checking the log."), {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "make", "description": "Run the build"}})),
        mdt.Record(2, _user("p1", [{"type": "tool_result", "tool_use_id": "t1", "content": "TOOL-OUTPUT-TEXT", "is_error": True}])),
        mdt.Record(3, _assistant(_text("The linker flag was wrong."))),
    ]
    turn = mdt.render_turn(records, is_subagent=False, head_read=True)
    assert turn.opener == "owner"
    assert turn.text.splitlines() == ["OWNER: why does the build fail", "ASSISTANT: Checking the log.", "TOOL CALL: Bash: Run the build", "TOOL FAILED: Bash", "ASSISTANT: The linker flag was wrong."]
    assert "TOOL-OUTPUT-TEXT" not in turn.text and "SECRET-THOUGHT" not in turn.text
    assert turn.tool_calls == 1


def test_render_names_a_notification_opener_without_its_text() -> None:
    """A task notification opens the turn, but its text (another agent's report) is not rendered."""
    records = [mdt.Record(0, _user("p1", "<task-notification>\n<result>INJECTED</result></task-notification>")), mdt.Record(1, _assistant(_text("ok")))]
    turn = mdt.render_turn(records, is_subagent=False, head_read=True)
    assert turn.opener == "notification"
    assert "INJECTED" not in turn.text


def test_render_of_a_subagent_shows_its_spawn_prompt_as_the_task() -> None:
    """A subagent turn opens with the prompt the parent agent wrote."""
    records = [mdt.Record(0, _user("p1", "Count the files.", isSidechain=True)), mdt.Record(1, _assistant(_text("12 files.")))]
    turn = mdt.render_turn(records, is_subagent=True, head_read=True)
    assert turn.opener == "agent-task"
    assert turn.text.splitlines()[0] == "TASK: Count the files."


def test_render_defangs_a_heartbeat_marker() -> None:
    """No rendered line can carry a bare [janitor- token."""
    records = [mdt.Record(0, _user("p1", "x", origin={"kind": "human"})), mdt.Record(1, _assistant(_text("[janitor-resume] now")))]
    assert "[janitor-" not in mdt.render_turn(records, is_subagent=False, head_read=True).text


def test_filter_folds_lines_that_differ_only_in_numbers_and_ids() -> None:
    """Pattern lines become the first line marked with their count, as qs renders them."""
    text = "\n".join([f"retry {i} failed for id deadbeef{i:04d}" for i in range(5)] + ["done"])
    out = mdt.filter_text(text, 10_000)
    assert out.text.splitlines() == ["retry 0 failed for id deadbeef0000 [×5 similar lines]", "done"]
    assert out.collapsed_lines == 4


def test_filter_drops_binary_looking_lines() -> None:
    """A line with a control character is dropped and counted."""
    out = mdt.filter_text("good\nbad\x00line\n", 10_000)
    assert out.text == "good"
    assert out.binary_lines == 1


def test_filter_fits_the_budget_keeping_head_and_tail_and_says_so() -> None:
    """An over-budget turn keeps its first and last lines and names how many were dropped."""
    # Letters only: digits would make every line one pattern and the fold would leave nothing to fit.
    lines = ["line " + "".join(chr(97 + (i // 26**k) % 26) for k in range(3)) + " filler" * 20 for i in range(200)]
    out = mdt.filter_text("\n".join(lines), 2_000)
    kept = out.text.splitlines()
    assert kept[0] == lines[0] and kept[-1] == lines[-1]
    assert any(k.startswith("[… ") and "lines dropped to fit the model budget]" in k for k in kept)
    assert len(out.text) <= 2_000
    assert out.dropped_for_budget > 0


def test_filter_refuses_a_budget_too_small_to_hold_anything() -> None:
    """A budget under 200 characters is a caller bug, not a quiet empty prompt."""
    with pytest.raises(ValueError):
        mdt.filter_text("x", 100)
