"""No time limit of a hook program can cost a session its start text or its guards any more."""

import pytest
from mod_wiring import handlers, hook_programs  # type: ignore[import-not-found]


@pytest.mark.parametrize(("event", "handler"), [("SessionStart", "sessionsSessionStart($"), ("PreToolUse", "guardsPreToolUse($")])
def test_the_mod_handles_it_and_no_program_with_a_time_limit_does(event: str, handler: str) -> None:
    """On 2026-10-05 a loaded host made every SessionStart hook take 5.5-6.7 s, and Claude Code killed them at their 5 s
    limit: the clear stamp was lost (TRDD-KVUVV9D2), the STATE blocks were not injected and the watch paths not set
    (TRDD-9438CGJZ). The limits went to 30 s, and to 60 s for the guards (TRDD-U32EVMI9). The mod has no such limit: its
    10 s count the time of its own code only, not the time its file calls wait for a busy host (TRDD-WUIN2IGF)."""
    assert event not in hook_programs()
    [registered] = handlers(f"classic.{event}")
    assert handler in registered
