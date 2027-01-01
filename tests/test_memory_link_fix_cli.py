"""memory_link_fix_cli (janitor#362): the script that writes missing back links, on the real memgrep."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from conftest import MEMGREP_BIN_PATH

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / "scripts"))

import memory_link_fix_cli as cli  # noqa: E402

pytestmark = pytest.mark.skipif(MEMGREP_BIN_PATH is None, reason="no memgrep matching this tree")


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("JANITOR_MEMORY_SETTINGS_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(tmp_path / "gstate"))
    monkeypatch.setenv("MEMGREP_BIN", str(MEMGREP_BIN_PATH))


def _page(root: Path, name: str, body: str) -> Path:
    path = root / f"{name}.md"
    path.write_text(
        f"---\nname: {name}\ndescription: \"how does the {name} probe page behave\"\nocd: 2026-01-01\n"
        f"lmd: 2026-01-01\nmetadata:\n  node_type: memory\n  type: project\n  tier: component\n---\n\n"
        f"# {name}\n\n{body}\n\n## Notes and lessons learned\n",
        encoding="utf-8",
    )
    return path


def _raw(root: Path, name: str, body: str) -> Path:
    path = root / f"{name}.md"
    path.write_text(f"---\nname: {name}\nmetadata:\n  type: project\n---\n\n{body}\n", encoding="utf-8")
    return path


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "memory"
    root.mkdir()
    return root


def test_curated_pair_is_fixed_once_and_the_second_run_does_nothing(tmp_path):
    root = _root(tmp_path)
    _page(root, "alpha", "Alpha links [[beta]] here.")
    beta = _page(root, "beta", "Beta page body.")

    first = cli.fix_one_sided_links("LOCAL", root)

    assert len(first) == 1 and first[0].startswith("linked\t")
    assert "[[alpha]]" in beta.read_text(encoding="utf-8")
    assert cli.fix_one_sided_links("LOCAL", root) == []


def test_tombstone_and_harness_targets_are_not_written(tmp_path):
    root = _root(tmp_path)
    _page(root, "alpha", "Alpha links [[gone]] and [[note]] here.")
    gone = _page(root, "gone", "Merged into [[elsewhere]].").read_bytes()
    note = _raw(root, "note", "A raw harness note body.").read_bytes()

    report = cli.fix_one_sided_links("LOCAL", root)

    assert (root / "gone.md").read_bytes() == gone
    assert (root / "note.md").read_bytes() == note
    # The reason, not only the bytes: memgrep's own gate could refuse the write and hide a lost filter.
    assert sorted(line.rsplit("\t", 1)[1] for line in report) == ["harness-owned note", "merge tombstone"]


def test_no_back_link_is_written_to_a_tombstone_source(tmp_path):
    root = _root(tmp_path)
    _page(root, "old", "Merged into [[keeper]].")
    before = _page(root, "keeper", "Keeper page body.").read_bytes()

    report = cli.fix_one_sided_links("LOCAL", root)

    assert (root / "keeper.md").read_bytes() == before
    assert len(report) == 1 and report[0].endswith("the source is a merge tombstone")


def test_a_harness_source_that_memgrep_would_rewrite_is_left_alone(tmp_path):
    """A `[[page#part]]` link makes memgrep want to add a second link to the SOURCE."""
    root = _root(tmp_path)
    note = _raw(root, "note", "Raw note links [[beta#beta]] here.").read_bytes()
    _page(root, "beta", "Beta page body.")

    report = cli.fix_one_sided_links("LOCAL", root)

    assert (root / "note.md").read_bytes() == note
    assert len(report) == 1 and "would also write the source" in report[0]


def test_a_failed_dry_run_reports_memgrep_error(tmp_path, monkeypatch):
    """A refusal prints nothing on stdout; it must not read as "memgrep would add nothing"."""
    root = _root(tmp_path)
    _page(root, "alpha", "Alpha links [[beta]] here.")
    _page(root, "beta", "Beta page body.")
    real_run = cli._run

    def refuse_dry_run(argv):
        if "--dry-run" in argv:
            return cli.subprocess.CompletedProcess(argv, 1, "", "Error: probe refusal")
        return real_run(argv)

    monkeypatch.setattr(cli, "_run", refuse_dry_run)

    report = cli.fix_one_sided_links("LOCAL", root)

    assert len(report) == 1 and report[0].endswith("memgrep refused: Error: probe refusal")


def test_an_unreadable_source_is_skipped_and_the_report_still_comes(tmp_path):
    root = _root(tmp_path)
    alpha = _page(root, "alpha", "Alpha links [[beta]] here.")
    alpha.write_bytes(alpha.read_bytes() + b"\n\xff\xfe\n")
    beta = _page(root, "beta", "Beta page body.")
    before = beta.read_bytes()

    report = cli.fix_one_sided_links("LOCAL", root)

    assert [line.rsplit("\t", 1)[1] for line in report] == ["the source is unreadable"]
    assert beta.read_bytes() == before


def test_a_symlinked_target_is_not_written_through(tmp_path):
    """A page published into this scope lives elsewhere: writing it would bypass edit_project_scope."""
    root = _root(tmp_path)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    _page(root, "alpha", "Alpha links [[beta]] here.")
    real = _page(outside, "beta", "Beta page body.")
    (root / "beta.md").symlink_to(real)
    before = real.read_bytes()

    report = cli.fix_one_sided_links("LOCAL", root)

    assert (root / "beta.md").is_symlink() and real.read_bytes() == before
    assert len(report) == 1 and report[0].endswith("outside the claimed scope")


@pytest.mark.parametrize("scope", ["PROJECT", "LOCAL"])
def test_switched_off_settings_write_nothing(tmp_path, monkeypatch, scope):
    """PROJECT with edit_project_scope off, and any scope with the editor kill switch."""
    root = _root(tmp_path)
    _page(root, "alpha", "Alpha links [[beta]] here.")
    before = _page(root, "beta", "Beta page body.").read_bytes()
    if scope == "PROJECT":
        cli.memory_settings.set_value("edit_project_scope", "false")
    else:
        monkeypatch.setenv("CLAUDE_PLUGIN_OPTION_WIKIMEM_EDITOR_ENABLED", "off")

    report = cli.fix_one_sided_links(scope, root)

    assert (root / "beta.md").read_bytes() == before
    assert len(report) == 1 and report[0].startswith("refused\t")
