"""The MEMORY.md redirect CLI (janitor#182): the sanctioned command for the pointer repair."""

from __future__ import annotations

import importlib.util
import stat
import subprocess
import sys
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "memory_md_redirect.py"

MEMORY_MD = (
    "# MEMORY\n"
    "- [#67 closed - not auto-cleared](issue-67-closed.md) — the hook text\n"
    "- [survivor](issue-70b-scanning.md) — hook\n"
)


def _run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(_SCRIPT), *args], capture_output=True, text=True)


def test_redirect_repoints_the_link_and_keeps_the_title_and_hook(tmp_path):
    md = tmp_path / "MEMORY.md"
    md.write_text(MEMORY_MD, encoding="utf-8")
    (tmp_path / "issue-70b-scanning.md").write_text("page\n", encoding="utf-8")
    proc = _run([str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning"])
    assert proc.returncode == 0, proc.stderr
    assert md.read_text(encoding="utf-8") == MEMORY_MD.replace(
        "(issue-67-closed.md)", "(issue-70b-scanning.md)"
    )


def test_dry_run_reports_and_writes_nothing(tmp_path):
    md = tmp_path / "MEMORY.md"
    md.write_text(MEMORY_MD, encoding="utf-8")
    (tmp_path / "issue-70b-scanning.md").write_text("page\n", encoding="utf-8")
    proc = _run(
        [str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning", "--dry-run"]
    )
    assert proc.returncode == 0, proc.stderr
    assert "dry-run" in proc.stdout
    assert md.read_text(encoding="utf-8") == MEMORY_MD


def test_real_redirect_reports_no_dangling_references(tmp_path):
    md = tmp_path / "MEMORY.md"
    md.write_text(MEMORY_MD, encoding="utf-8")
    (tmp_path / "issue-70b-scanning.md").write_text("page\n", encoding="utf-8")
    proc = _run([str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning"])
    assert proc.returncode == 0, proc.stderr
    assert "no dangling MEMORY.md references" in proc.stdout


def test_unedited_placeholder_slug_is_refused(tmp_path):
    md = tmp_path / "MEMORY.md"
    md.write_text(MEMORY_MD, encoding="utf-8")
    (tmp_path / "issue-70b-scanning.md").write_text("page\n", encoding="utf-8")
    for retired, survivor in (
        ("REPLACE-WITH-RETIRED-SLUG", "issue-70b-scanning"),
        ("issue-67-closed", "REPLACE-WITH-SURVIVOR-SLUG"),
    ):
        proc = _run([str(md), "--retired", retired, "--survivor", survivor, "--dry-run"])
        assert proc.returncode == 2, proc.stdout
        assert "REPLACE-WITH-" in proc.stderr
    assert md.read_text(encoding="utf-8") == MEMORY_MD


def test_missing_survivor_page_is_refused(tmp_path):
    md = tmp_path / "MEMORY.md"
    md.write_text(MEMORY_MD, encoding="utf-8")
    proc = _run([str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning"])
    assert proc.returncode == 2, proc.stdout
    assert "issue-70b-scanning.md" in proc.stderr
    assert md.read_text(encoding="utf-8") == MEMORY_MD

def test_dry_run_with_missing_survivor_warns_and_reports_the_count(tmp_path):
    md = tmp_path / "MEMORY.md"
    md.write_text(MEMORY_MD, encoding="utf-8")
    proc = _run(
        [str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning", "--dry-run"]
    )
    assert proc.returncode == 0, proc.stderr
    assert "survivor page issue-70b-scanning.md not present yet" in proc.stderr
    assert "would redirect 1 link(s)" in proc.stdout
    assert md.read_text(encoding="utf-8") == MEMORY_MD


def test_redirect_keeps_the_file_mode(tmp_path):
    md = tmp_path / "MEMORY.md"
    md.write_text(MEMORY_MD, encoding="utf-8")
    md.chmod(0o600)
    (tmp_path / "issue-70b-scanning.md").write_text("page\n", encoding="utf-8")
    proc = _run([str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning"])
    assert proc.returncode == 0, proc.stderr
    assert stat.S_IMODE(md.stat().st_mode) == 0o600
    assert list(tmp_path.glob(".MEMORY.md.*")) == []


def test_two_links_to_the_retired_page_are_both_counted_and_rewritten(tmp_path):
    text = MEMORY_MD + "- [again](issue-67-closed.md) — second hook\n"
    md = tmp_path / "MEMORY.md"
    md.write_text(text, encoding="utf-8")
    (tmp_path / "issue-70b-scanning.md").write_text("page\n", encoding="utf-8")
    proc = _run([str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning"])
    assert proc.returncode == 0, proc.stderr
    assert "redirected 2 link(s)" in proc.stdout
    assert "(issue-67-closed.md)" not in md.read_text(encoding="utf-8")


def test_concurrent_change_aborts_without_overwriting(tmp_path, monkeypatch, capsys):
    md = tmp_path / "MEMORY.md"
    md.write_text(MEMORY_MD, encoding="utf-8")
    (tmp_path / "issue-70b-scanning.md").write_text("page\n", encoding="utf-8")
    spec = importlib.util.spec_from_file_location("memory_md_redirect_under_test", _SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "_reread", lambda _path: b"someone else wrote this\n")
    monkeypatch.setattr(
        sys,
        "argv",
        ["memory_md_redirect.py", str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning"],
    )
    assert mod.main() == 2
    assert "MEMORY.md changed during the redirect; rerun" in capsys.readouterr().err
    assert md.read_text(encoding="utf-8") == MEMORY_MD
    assert list(tmp_path.glob(".MEMORY.md.*")) == []


def _page_dir(tmp_path):
    md = tmp_path / "MEMORY.md"
    (tmp_path / "issue-70b-scanning.md").write_text("page\n", encoding="utf-8")
    return md


def test_fragment_and_query_links_are_left_unchanged_with_one_warning_each(tmp_path):
    text = "- [a](issue-67-closed.md#intro) — hook\n- [b](issue-67-closed.md?x=1) — hook\n"
    md = _page_dir(tmp_path)
    md.write_text(text, encoding="utf-8")
    proc = _run([str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning"])
    assert proc.returncode == 0, proc.stderr
    warning = "link to issue-67-closed.md with a fragment/sub-path left unchanged; fix it by hand"
    assert proc.stderr.count(warning) == 2
    assert md.read_text(encoding="utf-8") == text


def test_plain_link_is_rewritten_while_a_fragment_link_is_warned_about(tmp_path):
    text = MEMORY_MD + "- [again](issue-67-closed.md#intro) — second hook\n"
    md = _page_dir(tmp_path)
    md.write_text(text, encoding="utf-8")
    proc = _run([str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning"])
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr.count("fragment/sub-path left unchanged") == 1
    assert "redirected 1 link(s)" in proc.stdout
    assert md.read_text(encoding="utf-8") == text.replace("(issue-67-closed.md)", "(issue-70b-scanning.md)")


def test_sub_path_link_is_rewritten_when_the_survivor_sits_in_that_sub_folder(tmp_path):
    text = "- [a](sub/issue-67-closed.md) — hook\n"
    md = _page_dir(tmp_path)
    md.write_text(text, encoding="utf-8")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "issue-70b-scanning.md").write_text("page\n", encoding="utf-8")
    proc = _run([str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning"])
    assert proc.returncode == 0, proc.stderr
    assert md.read_text(encoding="utf-8") == "- [a](sub/issue-70b-scanning.md) — hook\n"
    assert "no dangling MEMORY.md references" in proc.stdout


def test_sub_path_link_without_a_survivor_in_that_sub_folder_is_refused(tmp_path):
    text = "- [a](sub/issue-67-closed.md) — hook\n"
    md = _page_dir(tmp_path)
    md.write_text(text, encoding="utf-8")
    proc = _run([str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning"])
    assert proc.returncode == 2, proc.stdout
    assert "sub/issue-70b-scanning.md" in proc.stderr
    assert md.read_text(encoding="utf-8") == text


def test_dry_run_with_a_missing_sub_path_survivor_only_warns(tmp_path):
    text = "- [a](sub/issue-67-closed.md) — hook\n"
    md = _page_dir(tmp_path)
    md.write_text(text, encoding="utf-8")
    proc = _run([str(md), "--retired", "issue-67-closed", "--survivor", "issue-70b-scanning", "--dry-run"])
    assert proc.returncode == 0, proc.stderr
    assert "sub/issue-70b-scanning.md not present yet" in proc.stderr
    assert "would redirect 1 link(s)" in proc.stdout
    assert md.read_text(encoding="utf-8") == text


def test_count_memory_md_links_equals_the_number_of_rewritten_links():
    sys.path.insert(0, str(_SCRIPT.parent / "lib"))
    import memory_edit_verify as mev

    text = (
        "- [a](issue-67-closed.md) — x\n- [b](sub/issue-67-closed.md) — y\n"
        "- [c](issue-67-closed.md#z) — z\n- [d](other.md) — w\n- [e](issue-67-closed.md) — v\n"
    )
    rewritten = mev.redirect_memory_md_links(text, ["issue-67-closed"], "issue-70b-scanning")
    changed = sum(1 for a, b in zip(text.splitlines(), rewritten.splitlines(), strict=True) if a != b)
    assert mev.count_memory_md_links(text, "issue-67-closed") == changed == 3
    assert mev.count_memory_md_links(text, "") == 0
