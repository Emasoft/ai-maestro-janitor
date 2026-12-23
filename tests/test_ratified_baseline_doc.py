"""ratified-baseline.md shows the rulesets that the code applies (janitor#393).

The document kept a review count of 1 for months after the code had moved to 0. An agent that applied the
baseline from the document would have made every repo of a single owner unmergeable.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import branch_protection_lib as lib  # noqa: E402

DOC = ROOT / "skills" / "janitor-branch-protection-setup" / "references" / "ratified-baseline.md"


def _documented() -> dict[str, dict]:
    blocks = [json.loads(m) for m in re.findall(r"^```json\n(.*?)^```", DOC.read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE)]
    return {b["name"]: b for b in blocks if "rules" in b}


def _checks(payload: dict) -> list[dict]:
    return [c for r in payload["rules"] if r["type"] == "required_status_checks" for c in r["parameters"]["required_status_checks"]]


def test_every_documented_ruleset_is_the_one_the_code_builds() -> None:
    documented = _documented()
    # The document names example checks; the code gets the same ones, so everything else must match by itself.
    built = lib.baseline_ruleset_payloads("main", _checks(documented[lib.PR_CHECKS_RULESET_NAME]))
    assert documented == {p["name"]: p for p in built}


def test_without_checks_the_rule_is_left_out_as_the_document_says() -> None:
    payload = {p["name"]: p for p in lib.baseline_ruleset_payloads("main", [])}[lib.PR_CHECKS_RULESET_NAME]
    assert [r["type"] for r in payload["rules"]] == ["pull_request"]
    assert re.search(r"`required_status_checks` rule is LEFT OUT", DOC.read_text(encoding="utf-8"))
