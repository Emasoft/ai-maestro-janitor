"""What the plugin wires, read from the two files that wire it: hooks/hooks.json and hooks/janitor-mods.ts (TRDD-WUIN2IGF).

The handlers themselves are tested through the engine: scripts/run_secret_shield_tests.py --mod janitor-mods."""

from __future__ import annotations

import json
import re
from pathlib import Path

_HOOKS = Path(__file__).resolve().parent.parent / "hooks"


def hook_programs() -> dict[str, list[str]]:
    """The commands hooks.json starts, by event."""
    hooks = json.loads((_HOOKS / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    return {event: [hook["command"] for group in groups for hook in group["hooks"]] for event, groups in hooks.items()}


def handlers(event: str) -> list[str]:
    """The source of each `on("<event>", ...)` of the entry of the mod."""
    source = (_HOOKS / "janitor-mods.ts").read_text(encoding="utf-8")
    calls = re.split(r"^  (?=on\()", source, flags=re.MULTILINE)[1:]
    return [call for call in calls if call.startswith(f'on("{event}"')]
