"""janitor#373: memorize-nudge must not count vendored files (vendor/ dirs, linguist-vendored).

Real git repos and real functions; the detector is loaded as a module.
"""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

from exe_path import exe

_DETECTOR = (
    Path(__file__).resolve().parent.parent
    / "scripts" / "detectors" / "memorize-nudge.py"
)


def _import():
    spec = importlib.util.spec_from_file_location("memorize_nudge_373", _DETECTOR)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _git(repo: Path, *args: str) -> None:
    subprocess.run([exe("git"), *args], cwd=repo, check=True, capture_output=True, text=True)


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@example.com")
    return repo


def _commit(repo: Path, rels: list[str], msg: str) -> None:
    for rel in rels:
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", *rels)
    _git(repo, "commit", "-q", "-m", msg)


def test_vendor_dir_file_is_not_counted_but_sibling_is(tmp_path):
    mod = _import()
    repo = _repo(tmp_path)
    _commit(repo, ["vendor/lib/core/x.ts", "src/y.py"], "feat: both")
    assert mod._changed_modules(repo, 3600) == {"y.py": 1}


def test_commit_touching_only_vendored_files_is_not_substantive(tmp_path):
    mod = _import()
    repo = _repo(tmp_path)
    _commit(repo, ["vendor/secrets-shield-core/a.py", "node_modules/p/b.js"], "chore: resync")
    assert mod._substantive_commits_since(repo, 3600) == []
    assert mod._changed_modules(repo, 3600) == {}


def test_linguist_vendored_attribute_excludes_the_file(tmp_path):
    mod = _import()
    repo = _repo(tmp_path)
    _commit(repo, ["libs/z.py", "src/w.py"], "feat: more")
    # _commit rewrites file content, so write the attributes AFTER committing the sources.
    (repo / ".gitattributes").write_text("libs/** linguist-vendored\n", encoding="utf-8")
    assert mod._changed_modules(repo, 3600) == {"w.py": 1}


def test_file_named_vendor_at_the_root_is_still_counted(tmp_path):
    mod = _import()
    repo = _repo(tmp_path)
    _commit(repo, ["vendor.py"], "feat: own module")
    assert mod._changed_modules(repo, 3600) == {"vendor.py": 1}
    assert len(mod._substantive_commits_since(repo, 3600)) == 1


def test_check_attr_failure_falls_back_to_segment_rule(tmp_path):
    mod = _import()
    # Not a git repo: check-attr fails; the directory-segment rule must still apply, no crash.
    out = mod._vendored_paths(tmp_path, {"vendor/a.py", "src/b.py"})
    assert out == {"vendor/a.py"}
