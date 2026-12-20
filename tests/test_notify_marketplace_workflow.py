"""The Notify Marketplace workflow must fire on a release tag, not only on main.

scripts/publish.py pushes the release branch and the release tags, never main. With a
branches-only trigger the workflow never ran on a release, so the marketplace repo
(Emasoft/ai-maestro-plugins) kept serving janitor 3.11.1 and `claude plugin update`
found nothing newer. These tests pin the tag trigger and the pattern that selects the
plain `v<version>` tag but not the second `ai-maestro-janitor--v<version>` tag.
"""

from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import yaml

_ROOT = Path(__file__).resolve().parent.parent
_WORKFLOW = _ROOT / ".github" / "workflows" / "notify-marketplace.yml"


def _push_trigger() -> dict[str, Any]:
    """Return the `on.push` mapping of the workflow.

    PyYAML (YAML 1.1) parses the bare key `on` as the boolean True, so look up both.
    """
    workflow = yaml.safe_load(_WORKFLOW.read_text(encoding="utf-8"))
    triggers = workflow.get("on", workflow.get(True))
    assert isinstance(triggers, dict), "workflow has no on: mapping"
    push = triggers.get("push")
    assert isinstance(push, dict), "workflow has no on.push mapping"
    return push


def test_push_tags_include_release_pattern() -> None:
    tags = _push_trigger().get("tags")
    assert isinstance(tags, list)
    assert "v[0-9]*" in tags


def test_push_branches_and_paths_unchanged() -> None:
    push = _push_trigger()
    assert push.get("branches") == ["main"]
    paths = push.get("paths")
    assert isinstance(paths, list)
    assert ".claude-plugin/plugin.json" in paths


def test_tag_patterns_select_only_the_plain_release_tag() -> None:
    tags = _push_trigger()["tags"]
    # fnmatch approximates the GitHub filter syntax for these simple patterns.
    assert any(fnmatchcase("v3.13.0", pattern) for pattern in tags)
    assert not any(fnmatchcase("ai-maestro-janitor--v3.13.0", pattern) for pattern in tags)
