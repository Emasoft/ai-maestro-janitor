#!/usr/bin/env python3
"""Probe skillaudit's scan_content() against candidate strings, reporting
which rule ids fire. Reads JSON {"<label>": {"content": "...", "file": "x.py"}}.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

CPV = Path("~/.cache/uv/archive-v0/1PGea-8cZuPCbMXC/scripts")
sys.path.insert(0, str(CPV))
# Import under the module's REAL name so @dataclass can resolve cls.__module__
# in sys.modules (a synthetic name breaks dataclass type resolution).
import cpv_skillaudit_native as sa  # noqa: E402


def main() -> int:
    spec = json.loads(Path(sys.argv[1]).read_text())
    for label, entry in spec.items():
        content = entry["content"]
        fp = entry.get("file", "scripts/probe.py")
        findings = sa.scan_content(content, fp)
        rule_ids = sorted({f.get("rule_id") or f.get("rule") or str(f)[:30] for f in findings})
        print(f"=== {label} ({fp}) ===")
        print(f"    rules: {rule_ids if rule_ids else '(clean)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
