"""janitor#399: the repair agent refuses a dispatch without a valid ticket before it writes anything."""

from __future__ import annotations

from pathlib import Path

AGENT = Path(__file__).resolve().parent.parent / "agents" / "janitor-repair-agent.md"


def test_the_refusal_stands_before_the_procedure_and_the_repairs() -> None:
    text = AGENT.read_text(encoding="utf-8")
    refusal = text.index("**No ticket, no write.**")
    assert refusal < text.index("**Load the `janitor-support-work-ticket` skill") < text.index("**Fix:**")
    rule = text[refusal : text.index("**Load the")]
    assert "REFUSED: no valid ticket" in rule
    assert "`start` command refuses" in rule
    assert "change nothing" in rule
