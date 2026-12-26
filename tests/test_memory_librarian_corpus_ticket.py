"""The record-only ticket of the librarian link and page-shape findings (janitor#424, PRRD G34.1).

The advisory line of the librarian files no repair ticket any more, so the findings need their own record:
one MEMCORP-003 ticket per memory scope, opened while the findings exist and closed when a pass finds none.
The registry row is generated from the design specs; a catalog without it is tested too.

The detector runs in-process with its real memgrep runner; only the binary behind it is faked, at the
`subprocess` seam, so a failed memgrep call is a real non-zero exit.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "lib"))

import issue_catalog  # noqa: E402
import state  # noqa: E402
import tickets  # noqa: E402

_spec = importlib.util.spec_from_file_location("librarian_ticket_under_test", ROOT / "scripts" / "detectors" / "memory-librarian.py")
assert _spec is not None and _spec.loader is not None
lib = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = lib
_spec.loader.exec_module(lib)

_CODE = "MEMCORP-003"


@pytest.fixture
def corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """One LOCAL memory root with two clean pages; `links` and `fail` set what the fake memgrep answers."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path / "proj"))
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(tmp_path / "gs"))
    (tmp_path / "proj").mkdir()
    memdir = tmp_path / "memory"
    memdir.mkdir()
    for name in ("a", "b"):
        (memdir / f"{name}.md").write_text(
            f"---\nname: {name}\ndescription: \"page {name}\"\nocd: 2026-06-09\nlmd: 2026-06-09\n"
            "metadata:\n  node_type: memory\n---\nbody.\n\n## Notes and lessons learned\n",
            encoding="utf-8",
        )
    fake = SimpleNamespace(links="", fail=False)

    def run(cmd: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        args = cmd[1:-1]
        if args[0] == "links" and fake.fail:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom")
        return subprocess.CompletedProcess(cmd, 0, stdout=fake.links if args == ["links"] else "", stderr="")

    page_a, page_b = memdir / "a.md", memdir / "b.md"
    fake.one_sided = f"{page_a}:3 -> b [{page_b}]\n"
    monkeypatch.setattr(lib, "subprocess", SimpleNamespace(run=run, TimeoutExpired=subprocess.TimeoutExpired))
    monkeypatch.setattr(lib, "_resolve_scope_dirs", lambda: [("LOCAL", memdir)])
    monkeypatch.setattr(lib, "_find_memgrep", lambda: "memgrep")
    caches = (state.project_root, state.janitor_root, state.state_dir, state.log_dir)
    for cached in caches:
        cached.cache_clear()
    yield fake
    for cached in caches:
        cached.cache_clear()


def test_a_scope_with_only_a_possible_conflict_gets_a_ticket_too(corpus: SimpleNamespace) -> None:
    """The advisory row of the librarian is exempt as a whole, so each kind of finding in it needs the record."""
    assert lib.CORPUS_TICKET_CODE == _CODE
    lib._sync_corpus_tickets([lib.ScopeReport(scope="LOCAL", conflicts=[("a", "b", "same subject")])])
    (t,) = tickets.load_all()
    assert "1 possible conflict" in t.detail


def test_the_ticket_opens_once_survives_an_unchanged_pass_and_closes(corpus: SimpleNamespace) -> None:
    corpus.links = corpus.one_sided
    lib._run()
    lib._run()  # same fingerprint: the heartbeat line is deduped, the ticket must still be re-raised
    (t,) = tickets.load_all()
    assert (t.kind, t.origin, t.dedupe_key, t.seen_count) == ("memory-corpus", "memory-librarian", f"{_CODE}:LOCAL", 2)
    corpus.fail = True  # a failed `links` call reads as "no findings": it must not close anything
    lib._run()
    assert [x.id for x in tickets.load_all()] == [t.id]
    corpus.fail, corpus.links = False, ""
    lib._run()
    closed = tickets.load(t.id)
    assert closed is not None and closed.status == tickets.INVALID
    assert tickets.load_all() == []
    corpus.links = corpus.one_sided  # the findings come back: the close above must not refuse a new ticket
    lib._run()
    assert [(x.dedupe_key, x.status) for x in tickets.load_all()] == [(f"{_CODE}:LOCAL", tickets.OPEN)]


def test_an_unregistered_code_files_nothing_and_the_pass_still_runs(corpus: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.delitem(issue_catalog.ISSUE_CATALOG, _CODE, raising=False)
    corpus.links = corpus.one_sided
    assert lib._run() == 0
    assert tickets.load_all() == []
    assert "link/sync" in capsys.readouterr().out
