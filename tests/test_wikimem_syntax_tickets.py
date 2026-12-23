"""TRDD-FVYV6RSG: memgrep lint findings become bounded tickets.

The wikimem-syntax detector's ticket path must (a) file a MEMCORP-001 ticket per
new finding with page path + rule code + line only, never page text; (b) name the
chore that owns the remedy; (c) skip pages under the owner-held AgentlensPro/ghbook
corpora; (d) rely on raise_issue's own dedupe so an unchanged corpus re-files nothing.
"""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_DETECTOR = _ROOT / "scripts" / "detectors" / "wikimem-syntax.py"

sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "lib"))

import wikimem_syntax_lint as lint  # noqa: E402

_spec = importlib.util.spec_from_file_location("wikimem_syntax_detector_tickets", _DETECTOR)
assert _spec is not None and _spec.loader is not None
wsyntax = importlib.util.module_from_spec(_spec)
sys.modules["wikimem_syntax_detector_tickets"] = wsyntax
_spec.loader.exec_module(wsyntax)

pytestmark = pytest.mark.skipif(shutil.which("memgrep") is None, reason="memgrep binary not on PATH")


def test_verb_for_known_codes_names_the_owning_chore():
    assert "atomize" in wsyntax._verb_for("atom-oversized")
    assert "update" in wsyntax._verb_for("link-one-sided")
    assert "no chore" in wsyntax._verb_for("link-downward-cross-scope")


def test_verb_for_unknown_code_falls_back_to_update():
    assert wsyntax._verb_for("some-future-rule") == "/janitor-memory-update"


def test_held_pages_are_skipped():
    assert wsyntax._held("/x/agentlenspro/memory/foo.md")
    assert wsyntax._held("/x/GHBook/memory/foo.md")
    assert not wsyntax._held("/Users/someone/proj/.claude/project/memory/foo.md")


def test_file_tickets_carries_path_code_line_only(monkeypatch):
    filed: list[dict] = []

    class _Raised:
        ok = True

    def fake_raise(code, **kw):
        filed.append({"code": code, **kw})
        return _Raised()

    import issue_catalog

    monkeypatch.setattr(issue_catalog, "raise_issue", fake_raise)
    findings = [
        lint.Finding("ERROR", "/mem/alpha.md", 15, "msg text with page body words", "atom-oversized"),
        lint.Finding("ERROR", "/mem/agentlenspro/beta.md", 3, "msg", "link-one-sided"),
        lint.Finding("ERROR", "/mem/gamma.md", 7, "msg", ""),
    ]
    n = wsyntax._file_tickets(findings)
    assert n == 1
    call = filed[0]
    assert call["code"] == "MEMCORP-001"
    assert call["where"] == "/mem/alpha.md:15"
    joined = str(call)
    assert "atom-oversized" in joined and "atomize" in joined
    assert "msg text with page body words" not in joined


def test_long_keys_that_differ_past_the_cap_stay_two_tickets(tmp_path, monkeypatch):
    """janitor#397: keys were cut at 200 chars, so two findings with one 200-char prefix shared a ticket."""
    import state
    import tickets

    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    cached = (state.project_root, state.janitor_root, state.state_dir, state.log_dir)
    for fn in cached:
        fn.cache_clear()
    try:
        prefix = "MEMCORP-001:LOCAL:" + "a" * 200
        keys = [prefix + ":one", prefix + ":two"]
        ids = []
        for key in keys:
            t, _ = tickets.open_ticket(
                kind="memory-corpus", title="a page needs repair", dedupe_key=key, origin="wikimem-syntax", now=1_784_000_000
            )
            assert t is not None
            ids.append(t.id)
        assert ids[0] != ids[1]
        live = {tickets.normalize_dedupe_key(k) for k in keys}
        assert wsyntax._close_stale_tickets(live_keys=live, now=1_784_000_100) == 0

        cut = tickets.normalize_dedupe_key(keys[0])
        assert len(cut) == 200 and tickets.normalize_dedupe_key(cut) == cut
        assert tickets.normalize_dedupe_key("short:key") == "short:key"
        marker = tickets.KEY_MARKER_RE.fullmatch(tickets.key_marker(keys[0]))
        assert marker is not None and marker.group(1) == cut  # dispatch matches the marker against stored keys
    finally:
        for fn in cached:
            fn.cache_clear()
