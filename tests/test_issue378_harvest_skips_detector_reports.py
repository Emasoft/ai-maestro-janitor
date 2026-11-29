"""janitor#378: the harvest precheck skips every detector report (`*-proposed.md`) and
generated index file via the shared `memory_scopes.is_note_file` rule, so a report such as
`memory-scope-leak-proposed.md` is never a harvest candidate. Real I/O on a temp root."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "lib"))

import memory_content_precheck as mcp  # noqa: E402


def _isolate_gstate(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(tmp_path / "gs"))


def _report(root: Path) -> None:
    # A detector report: plain markdown, NO frontmatter (so is_curated_wiki_page is False).
    (root / "memory-scope-leak-proposed.md").write_text("# scope leak report\n- finding\n", encoding="utf-8")


def test_only_detector_report_is_no_harvest_work(tmp_path, monkeypatch):
    _isolate_gstate(monkeypatch, tmp_path)
    root = tmp_path / "mem"
    root.mkdir()
    _report(root)
    assert mcp.harvest_has_work("PROJECT", root) is False


def test_detector_report_plus_raw_note_is_harvest_work(tmp_path, monkeypatch):
    _isolate_gstate(monkeypatch, tmp_path)
    root = tmp_path / "mem"
    root.mkdir()
    _report(root)
    (root / "raw.md").write_text(
        "---\nname: raw\ndescription: raw note\nmetadata:\n  type: reference\n---\n\nbody.\n",
        encoding="utf-8",
    )
    assert mcp.harvest_has_work("PROJECT", root) is True


def test_memory_md_and_index_alone_are_no_harvest_work(tmp_path, monkeypatch):
    _isolate_gstate(monkeypatch, tmp_path)
    root = tmp_path / "mem"
    root.mkdir()
    (root / "MEMORY.md").write_text("# MEMORY\n", encoding="utf-8")
    (root / "memory-index.md").write_text("index\n", encoding="utf-8")
    assert mcp.harvest_has_work("PROJECT", root) is False


def test_reorg_report_still_excluded(tmp_path, monkeypatch):
    _isolate_gstate(monkeypatch, tmp_path)
    root = tmp_path / "mem"
    root.mkdir()
    (root / "memory-reorg-proposed.md").write_text("proposals\n", encoding="utf-8")
    assert mcp.harvest_has_work("PROJECT", root) is False
