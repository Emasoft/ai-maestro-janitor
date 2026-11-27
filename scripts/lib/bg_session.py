"""Recursion guard for janitor-launched background Claude sessions (TRDD-JM1U649N).

The janitor launches its own background Claude sessions (`claude --bg`) with the env var
JANITOR_BG_SESSION=1. The janitor SessionStart hook fires inside such a session and the launch
env reaches it (measured by a probe). Without a guard, a background session would re-arm the
heartbeat and dispatch more background sessions: a recursion. Callers gate every
heartbeat-shaped action on `is_janitor_bg_session()`.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

ENV_VAR = "JANITOR_BG_SESSION"


def is_janitor_bg_session(env: Mapping[str, str] | None = None) -> bool:
    """True iff ENV_VAR is exactly "1" in env (default os.environ); any other value is False."""
    return (env if env is not None else os.environ).get(ENV_VAR) == "1"
