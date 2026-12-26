"""Tests for scripts/github_config_fix.py — the remote-workflow context staging
(TRDD-157OH2D7 follow-up).

The gap this covers: `_project_root_for` used to hand every FOREIGN repo a nonexistent
path, so `detect_required_status_checks` returned [] and a fleet repo's
NO_REQUIRED_CHECKS finding could never be fixed remotely — only ever from that repo's own
checkout. The fix stages the remote workflow files (fetched via gh) into a temp
`.github/workflows/` and feeds the SAME parser. These tests monkeypatch the fetcher — the
network layer stays out; what is proven is the staging + the parser reading it.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / "scripts"))
sys.path.insert(0, str(_PROJECT_ROOT / "scripts" / "lib"))

import branch_protection_lib as bpl  # noqa: E402
import github_config_fix as gcf  # noqa: E402
import pytest  # noqa: E402

_PR_WORKFLOW = """\
name: CI
on:
  push:
  pull_request:
jobs:
  lint:
    name: Lint
    runs-on: ubuntu-latest
    steps: [{run: "true"}]
  tests:
    runs-on: ubuntu-latest
    steps: [{run: "true"}]
"""

_PUSH_ONLY_WORKFLOW = """\
name: Release
on:
  push:
    tags: ["v*"]
jobs:
  release:
    runs-on: ubuntu-latest
    steps: [{run: "true"}]
"""


def test_local_repo_still_uses_cwd(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The current checkout keeps the original behavior — no fetch, cwd as root."""
    monkeypatch.chdir(tmp_path)
    called = []
    monkeypatch.setattr(gcf, "_fetch_remote_workflows", lambda slug: called.append(slug))
    assert gcf._project_root_for("o/r", "o/r") == tmp_path
    assert called == [], "a local repo must never trigger a remote fetch"


def test_foreign_repo_stages_workflows_and_parser_finds_contexts(monkeypatch: pytest.MonkeyPatch) -> None:
    """A foreign slug's fetched workflows land under <tmp>/.github/workflows and the ONE
    shared parser discovers the PR-triggered jobs' contexts from them — push-only
    workflows stay excluded exactly as for a local repo (janitor#14 parity)."""
    monkeypatch.setattr(
        gcf, "_fetch_remote_workflows",
        lambda slug: {"ci.yml": _PR_WORKFLOW, "release.yml": _PUSH_ONLY_WORKFLOW},
    )
    root = gcf._project_root_for("Emasoft/some-fleet-repo", "o/other")
    assert (root / ".github" / "workflows" / "ci.yml").is_file()
    contexts = [c["context"] for c in bpl.detect_required_status_checks(root)]
    assert contexts == ["Lint", "tests"]
    assert "release" not in contexts, "push-only jobs must not become required checks"


def test_foreign_repo_empty_fetch_degrades_to_no_contexts(monkeypatch: pytest.MonkeyPatch) -> None:
    """No workflows / no net / no auth → the pre-fetch behavior: a root with no
    workflows dir, i.e. zero contexts and the checks rule omitted (never a 422-ing
    empty contexts array)."""
    monkeypatch.setattr(gcf, "_fetch_remote_workflows", lambda slug: {})
    root = gcf._project_root_for("Emasoft/some-fleet-repo", None)
    assert not (root / ".github" / "workflows").is_dir()
    assert bpl.detect_required_status_checks(root) == []


_MATRIX_WORKFLOW = """\
name: Matrix CI
on:
  pull_request:
jobs:
  tests:
    name: Tests
    runs-on: ubuntu-latest
    strategy:
      matrix:
        python: ["3.11", "3.12"]
    steps: [{run: "true"}]
"""

_PATHS_FILTERED_WORKFLOW = """\
name: Docs CI
on:
  pull_request:
    paths: ["docs/**"]
jobs:
  docs:
    name: Docs
    runs-on: ubuntu-latest
    steps: [{run: "true"}]
"""


def test_foreign_repo_never_stages_matrix_or_paths_filtered_workflows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """2026-08-02 review finding: the shared parser derives `name or job_id` per job,
    blind to strategy.matrix (real checks report as 'Tests (3.11)') and to paths:
    filters (the workflow never runs on non-matching PRs) — either shape, made a
    REQUIRED context on an unattended fleet repo, wedges every non-admin PR forever.
    Such remote files must not be staged; plain workflows in the same fetch still are."""
    monkeypatch.setattr(
        gcf, "_fetch_remote_workflows",
        lambda slug: {
            "ci.yml": _PR_WORKFLOW,
            "matrix.yml": _MATRIX_WORKFLOW,
            "docs.yml": _PATHS_FILTERED_WORKFLOW,
        },
    )
    root = gcf._project_root_for("Emasoft/some-fleet-repo", "o/other")
    wf_dir = root / ".github" / "workflows"
    assert (wf_dir / "ci.yml").is_file()
    assert not (wf_dir / "matrix.yml").exists()
    assert not (wf_dir / "docs.yml").exists()
    contexts = [c["context"] for c in bpl.detect_required_status_checks(root)]
    assert contexts == ["Lint", "tests"], "only reliably-reporting contexts may be derived"


def test_stages_conservatively_rejects_unparseable_yaml() -> None:
    """Unparseable ⇒ not staged (the parser would skip it anyway; unknown = unsafe)."""
    assert gcf._stages_conservatively(": not : valid : yaml : [") is False
    assert gcf._stages_conservatively(_PR_WORKFLOW) is True
    assert gcf._stages_conservatively(_PUSH_ONLY_WORKFLOW) is True


def test_fetch_survives_gh_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fetcher never raises: a gh binary that fails (simulated via a broken PATH)
    yields {} rather than an exception — the fix must degrade, not crash, on an offline
    or unauthenticated host."""
    monkeypatch.setenv("PATH", "/nonexistent-bin-dir")
    assert gcf._fetch_remote_workflows("o/r") == {}


def test_fix_path_does_not_select_no_pr_review_for_unresolved_facts() -> None:
    """janitor#327: the fix acts on classify_repo's findings; a hand-built RepoFacts (builder
    verdict never resolved) must not yield NO_PR_REVIEW, or the fix would re-impose a rule
    GitHub self-approval makes unreviewable on a solo-owned repo."""
    rs = {"target": "branch", "enforcement": "active",
          "rules": [{"type": "deletion"}, {"type": "required_status_checks"}]}
    facts = gcf.gca.RepoFacts(
        slug="o/r", admin=True, default_branch="main", rulesets=[rs],
        classic_protected=None, has_workflows=True,
    )
    assert "NO_PR_REVIEW" not in {f.code for f in gcf.gca.classify_repo(facts)}


def test_staging_removes_only_day_old_folders_of_dead_runs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """janitor#420: a killed run leaves its staged folder; the next staging removes it, and
    leaves folders of a live run, fresh ones and old pid-less names alone."""
    child = subprocess.Popen([sys.executable, "-c", ""])
    child.wait()  # reaped, so its pid belongs to no process
    two_days_ago = time.time() - 2 * 86400

    def folder(name: str, *, old: bool) -> Path:
        made = tmp_path / name
        (made / ".github").mkdir(parents=True)
        if old:
            os.utime(made, (two_days_ago, two_days_ago))
        return made

    dead = folder(f"janitor-ghcfg-wf-{child.pid}-dead", old=True)
    live = folder(f"janitor-ghcfg-wf-{os.getpid()}-live", old=True)
    fresh = folder(f"janitor-ghcfg-wf-{child.pid}-fresh", old=False)
    unnamed = folder("janitor-ghcfg-wf-abc12345", old=True)
    staged: list = []
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(gcf, "_STAGED_TMPDIRS", staged)
    monkeypatch.setattr(gcf, "_fetch_remote_workflows", lambda slug: {"ci.yml": _PR_WORKFLOW})

    root = gcf._project_root_for("Emasoft/some-fleet-repo", None)

    try:
        assert root.name.startswith(f"janitor-ghcfg-wf-{os.getpid()}-")
        assert not dead.exists()
        assert live.is_dir() and fresh.is_dir() and unnamed.is_dir()
    finally:
        for tmp in staged:
            tmp.cleanup()
