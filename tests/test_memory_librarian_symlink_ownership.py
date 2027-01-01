"""A memgrep-emitted page that is a symlink into another scope belongs to that scope alone.

Janitor ticket T-WPSV73WR. memgrep walks a memory root and emits every markdown file it finds,
symlinks included. The librarian filtered those tokens with memory_scopes.is_note_file, which is
path-only and accepts a symlink whose target lives in another scope. So a PROJECT page published
into USER memory as a symlink was analysed in the USER root as well: its legal PROJECT-to-PROJECT
links were reported as downward USER-to-PROJECT links to remove, and its orphan and one-sided
findings were repeated under USER. A page is maintained in exactly one scope, its real home, which
memory_scopes.iter_note_files already enforces with escapes_root. The parsers must apply the same
rule at the source. The regular notes of the same root must still be reported.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts" / "lib"))


def _load():
    spec = importlib.util.spec_from_file_location(
        "memory_librarian", _ROOT / "scripts" / "detectors" / "memory-librarian.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["memory_librarian"] = mod  # dataclasses resolves via sys.modules
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def roots(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """A PROJECT root with one real page, and a USER root holding a symlink to it plus two regular notes."""
    lib = _load()
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path / "proj"))
    (tmp_path / "proj" / ".janitor" / "state").mkdir(parents=True)
    project, user = tmp_path / "project", tmp_path / "user"
    project.mkdir()
    user.mkdir()
    (project / "shared.md").write_text("---\nname: shared\n---\nA PROJECT page.\n", encoding="utf-8")
    (user / "local_note.md").write_text("---\nname: local_note\n---\nA USER page.\n", encoding="utf-8")
    (user / "other.md").write_text("---\nname: other\n---\nA USER page.\n", encoding="utf-8")
    (user / "linked.md").symlink_to(project / "shared.md")
    return lib, project, user


def test_a_symlink_into_another_scope_is_not_indexed_as_a_note_of_this_root(roots) -> None:
    lib, _project, user = roots
    stdout = (
        "## " + str(user / "linked.md") + " — shared\n"
        "## " + str(user / "local_note.md") + " — local note\n"
    )
    assert set(lib._parse_index(stdout, user)) == {"local_note.md"}


def test_a_link_out_of_an_escaping_symlink_is_not_a_link_of_this_root(roots) -> None:
    lib, project, user = roots
    stdout = (
        str(user / "linked.md") + ":3 -> shared [" + str(project / "shared.md") + "]\n"
        + str(user / "local_note.md") + ":5 -> other [" + str(user / "other.md") + "]\n"
    )
    assert lib._parse_links_directed(stdout, user) == {("local_note.md", "other.md")}


def test_a_broken_link_out_of_an_escaping_symlink_is_not_reported_as_downward(roots) -> None:
    lib, project, user = roots
    corpus = lib._index_corpus([("PROJECT", project), ("USER", user)])
    stdout = (
        str(user / "linked.md") + ":3 -> shared  [BROKEN]\n"
        + str(user / "local_note.md") + ":5 -> ghost  [BROKEN]\n"
    )
    findings = lib._parse_broken_links(stdout, user, "USER", corpus)
    assert len(findings) == 1 and findings[0].startswith("local_note.md: "), findings


def test_an_orphan_report_skips_an_escaping_symlink(roots) -> None:
    lib, project, user = roots
    corpus = lib._index_corpus([("PROJECT", project), ("USER", user)])
    stdout = str(user / "linked.md") + "\n" + str(user / "local_note.md") + "\n"
    assert lib._parse_orphans(stdout, user, "USER", corpus) == [
        "local_note.md: orphan page (no inbound [[links]]) (advisory)"
    ]


def test_a_reciprocated_link_to_an_escaping_symlink_is_not_reported_one_sided(roots) -> None:
    """janitor#424: the back-link out of the symlinked page is dropped (another scope owns it), so the forward
    link into it must be dropped too, or every link to such a page reads as one-sided."""
    lib, _project, user = roots
    stdout = (
        str(user / "local_note.md") + ":5 -> linked [" + str(user / "linked.md") + "]\n"
        + str(user / "linked.md") + ":3 -> local_note [" + str(user / "local_note.md") + "]\n"
        + str(user / "local_note.md") + ":6 -> other [" + str(user / "other.md") + "]\n"
    )
    assert lib._parse_links_directed(stdout, user) == {("local_note.md", "other.md")}
