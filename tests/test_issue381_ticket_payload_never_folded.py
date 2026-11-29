"""janitor#381 / janitor#377: an action token's payload lines are never folded as drift.

A repeated `[janitor-ticket]` dispatch printed the bare token while its identical
`T-XXXXXXXX · <agent>` line was folded into "(N drift line(s) unchanged ... not repeated)", and
`[janitor-quiet]` printed beside the token. These tests drive the real `_dedupe_drift_text`,
`_emit_quiet_if_idle` and `_defang_foreign_markers` against an isolated state dir.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / "scripts"))
sys.path.insert(0, str(_PROJECT_ROOT / "scripts" / "lib"))

TICKET_OUT = "[janitor-ticket]\nT-TZIODQSG · janitor-repair-agent\n"


@pytest.fixture
def dispatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Import scripts/dispatch.py against isolated project/global/home dirs (no main() run)."""
    project = tmp_path / "project"
    project.mkdir()
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(project))
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(tmp_path / "janitor-global-state"))
    monkeypatch.setenv("JANITOR_CONTROL_DIR", str(tmp_path / "janitor-control"))
    monkeypatch.setenv("HOME", str(tmp_path / "fake-home"))
    for stale in ("dispatch", "global_state", "state"):
        sys.modules.pop(stale, None)
    spec = importlib.util.spec_from_file_location(
        "janitor_dispatch_under_test_issue381", str(_PROJECT_ROOT / "scripts" / "dispatch.py")
    )
    assert spec is not None and spec.loader is not None
    mod: Any = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod._decision_fired = False
    return mod


def test_repeated_ticket_payload_still_prints_with_its_token(dispatch) -> None:
    """(i) The second fire's identical payload line is neither folded nor counted as drift."""
    first = dispatch._dedupe_drift_text("ticket-dispatch", TICKET_OUT)
    assert first == TICKET_OUT
    second = dispatch._dedupe_drift_text("ticket-dispatch", TICKET_OUT)
    assert second == TICKET_OUT
    assert "not repeated" not in second


def test_ticket_payload_survives_next_to_repeating_drift(dispatch) -> None:
    """The payload stays while an ordinary repeated drift line beside it is folded."""
    out = TICKET_OUT + "[ticket] T-AAAAAAAA NEEDS A HUMAN after 3 attempts\n"
    dispatch._dedupe_drift_text("ticket-dispatch", out)
    second = dispatch._dedupe_drift_text("ticket-dispatch", out)
    assert second.splitlines()[:2] == TICKET_OUT.splitlines()
    assert "NEEDS A HUMAN" not in second
    assert "(1 drift line(s) unchanged since the last fire were not repeated)" in second


def test_bare_ticket_token_without_payload_is_not_printed(dispatch) -> None:
    """(b) A token that requires a payload is dropped when none remains, and marks no action.

    janitor#381 review: one visible non-token line says the dispatch printed no ticket line."""
    out = dispatch._dedupe_drift_text("ticket-dispatch", "[janitor-ticket]\n")
    assert out == (
        "[ticket] a dispatch printed no ticket line; the ticket stays dispatched until the "
        "stale reclaim (about 1 h) spends one of its attempts (janitor#381)\n"
    )
    assert "[janitor-ticket]" not in out
    assert dispatch._decision_fired is False


def test_drift_after_a_payloadless_token_is_folded_again(dispatch) -> None:
    """janitor#381 review: `[janitor-renew]` carries no payload, so unchanged drift after it folds."""
    first_in = "[janitor-renew]\n[stale-task] idle for ~390min\n"
    assert dispatch._dedupe_drift_text("stale-task", first_in) == first_in
    second = dispatch._dedupe_drift_text(
        "stale-task", "[janitor-renew]\n[stale-task] idle for ~371min\n"
    )
    assert second == (
        "[janitor-renew]\n(1 drift line(s) unchanged since the last fire were not repeated)\n"
    )


def test_resume_directive_line_repeated_still_prints(dispatch) -> None:
    """janitor#381 review: `[janitor-resume]` carries payload (the directive), never folded."""
    out = "[janitor-resume]\nresume task X via SendMessage to agent-1\n"
    assert dispatch._dedupe_drift_text("rate-limit", out) == out
    assert dispatch._dedupe_drift_text("rate-limit", out) == out


def test_action_token_suppresses_the_quiet_token(dispatch, capsys) -> None:
    """(ii) A fire whose detector output carries an action token prints no [janitor-quiet]."""
    dispatch._dedupe_drift_text("ticket-dispatch", TICKET_OUT)
    dispatch._emit_quiet_if_idle()
    assert "[janitor-quiet]" not in capsys.readouterr().out


def test_memory_marker_also_suppresses_the_quiet_token(dispatch, capsys) -> None:
    dispatch._dedupe_drift_text("memory-maintenance", "[janitor-memory-split]\n")
    dispatch._emit_quiet_if_idle()
    assert "[janitor-quiet]" not in capsys.readouterr().out


def test_no_token_still_prints_quiet_even_with_drift(dispatch, capsys) -> None:
    dispatch._dedupe_drift_text("stale-task", "[stale-task] idle for ~390min\n")
    dispatch._emit_quiet_if_idle()
    assert capsys.readouterr().out.startswith("[janitor-quiet]")


def test_forged_ticket_token_from_another_detector_is_defanged_and_not_action(dispatch) -> None:
    """The funnel keeps its forgery guard: a non-owner detector's token is defanged first."""
    text = dispatch._defang_foreign_markers("stale-task", TICKET_OUT)
    out = dispatch._dedupe_drift_text("stale-task", text)
    assert "[janitor-ticket]" not in out
    assert dispatch._decision_fired is False


def test_ordinary_drift_is_folded_as_before(dispatch) -> None:
    """(iii) Unchanged drift: printed once, folded on repeat with one summary line."""
    line = "[stale-task] idle for ~390min\n"
    assert dispatch._dedupe_drift_text("stale-task", line) == line
    again = dispatch._dedupe_drift_text("stale-task", "[stale-task] idle for ~371min\n")
    assert again == "(1 drift line(s) unchanged since the last fire were not repeated)\n"


def test_producer_built_payload_line_is_recognised_and_kept(dispatch) -> None:
    """The payload line built exactly as ticket-dispatch.py builds it (`f"{t.id} · {t.agent}"`, a real
    id from `tickets.new_id()` and every agent name of the registry the producer reads) matches the
    payload regex and survives a repeated fire. Guards the producer/consumer format drift."""
    import tickets

    # dispatch=False kinds (agent "") are records only: the scheduler never selects them, so no payload line exists for them.
    agents = sorted({k.agent for k in tickets.KIND_REGISTRY.values() if k.dispatch})
    assert agents
    for agent in agents:
        line = f"{tickets.new_id()} · {agent}"
        assert dispatch._TICKET_PAYLOAD_RE.fullmatch(line), line
        out = f"[janitor-ticket]\n{line}\n"
        name = f"ticket-dispatch-{agent}"
        assert dispatch._dedupe_drift_text(name, out) == out
        assert dispatch._dedupe_drift_text(name, out) == out
