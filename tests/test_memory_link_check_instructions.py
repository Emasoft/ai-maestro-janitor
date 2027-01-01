"""janitor#398: every place that tells an agent how to check a memory edit for links says so right.

`validate` checks no link, one page or one root alone misses a downward link, and a plain `lint`
writes to pages.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_CHECK = "memgrep lint <LOCAL root> <PROJECT root> <USER root> --no-fix --select link-downward-cross-scope"
_VALIDATE_AS_CHECK = re.compile(r"validate(`| <page>)* ?(\+|&&|/) ?`?(memgrep )?lint|lint`/`validate")


@pytest.mark.parametrize("name", [
    "skills/janitor-memory-write/SKILL.md",
    "skills/janitor-memory-update/SKILL.md",
    "skills/janitor-memory-retro-lesson/SKILL.md",
    "skills/janitor-project-cld-md-optimizer/SKILL.md",
    "scripts/hooks/pre-tool-wikimem-write-path.py",
    "rules/markdown-memory-recall.md",
    "rules/references/markdown-memory-recall-full.md",
])
def test_link_check_is_the_read_only_three_root_lint(name):
    text = " ".join((_ROOT / name).read_text(encoding="utf-8").split())

    assert _CHECK in text
    assert not _VALIDATE_AS_CHECK.search(text)


def test_the_link_script_command_sits_where_the_plugin_root_is_substituted():
    """janitor#362: a reference file is read from disk, so the plugin root variable stays literal there."""
    skill = _ROOT / "skills/janitor-memory-repair"
    reference = (skill / "references/pre-transaction-verb-fixes.md").read_text(encoding="utf-8")

    assert '"${CLAUDE_PLUGIN_ROOT}/scripts/memory_link_fix_cli.py"' in (skill / "SKILL.md").read_text(encoding="utf-8")
    assert "${CLAUDE_PLUGIN_ROOT}/scripts" not in reference


def test_the_harvest_skill_names_no_unset_root_variable():
    """janitor#403: nothing sets JANITOR_ROOT there, so the to-do listing could not import."""
    text = (_ROOT / "skills/janitor-memory-harvest/SKILL.md").read_text(encoding="utf-8")

    assert "$JANITOR_ROOT" not in text
