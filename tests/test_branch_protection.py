"""Tests for the branch-protection detector.

The detector lives at scripts/detectors/branch-protection.py. It shells out
to `gh` (read-only) to decide whether the default branch is protected. Tests
run it as a subprocess with a FAKE `gh` on PATH (a tiny Python stub) so no
network or real GitHub auth is involved; the stub returns canned
responses+exit-codes driven by GH_* env vars. `git` is the real binary
(only `gh` is stubbed), so the detector's own `git rev-parse --git-dir`
check passes against a `git init`-ed tmp repo.

The canned shapes mirror the real API (verified against a live repo):
  * rulesets  → JSON array of {target, enforcement, ...}; [] when none.
  * protection→ HTTP 404 body {"status":"404"} + non-zero exit when absent;
                exit 0 + a JSON object when classic protection exists.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from exe_path import exe

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DETECTOR = _PROJECT_ROOT / "scripts" / "detectors" / "branch-protection.py"

assert _DETECTOR.is_file(), f"detector not found at {_DETECTOR}"

# Fake gh: dispatches on argv, prints a canned body, exits a canned code.
# The `/rulesets/<id>` DETAIL endpoint (TRDD-157OH2D7 linear-history check) defaults to rc 99
# (unhandled) so tests that don't set GH_RULESET_DETAIL_* keep the pre-linear-history behavior:
# the detail fetch fails → indeterminate → no linear-history line.
_GH_STUB = '''#!/usr/bin/env python3
import os, re, sys
a = sys.argv[1:]
def out(body, rc):
    if body:
        sys.stdout.write(body)
    raise SystemExit(rc)
if a[:1] == ["auth"]:
    out("", int(os.environ.get("GH_AUTH_RC", "0")))
if a[:2] == ["repo", "view"]:
    out(os.environ.get("GH_REPO_VIEW_JSON", ""), int(os.environ.get("GH_REPO_VIEW_RC", "0")))
if a[:1] == ["api"]:
    t = a[-1]
    if t.endswith("/protection"):
        out(os.environ.get("GH_PROTECTION_BODY", ""), int(os.environ.get("GH_PROTECTION_RC", "0")))
    if re.search(r"/rulesets/\\d+$", t):
        out(os.environ.get("GH_RULESET_DETAIL_BODY", ""), int(os.environ.get("GH_RULESET_DETAIL_RC", "99")))
    if t.endswith("/rulesets"):
        out(os.environ.get("GH_RULESETS_BODY", ""), int(os.environ.get("GH_RULESETS_RC", "0")))
sys.stderr.write("gh-stub: unhandled %r\\n" % (a,))
raise SystemExit(99)
'''

# Default scenario: authed ADMIN, repo o/r default branch main, NO ruleset
# ([]), NO classic protection (genuine 404) → the detector must FIRE.
_DEFAULT_ENV = {
    "GH_AUTH_RC": "0",
    "GH_REPO_VIEW_JSON": json.dumps(
        {"nameWithOwner": "o/r", "defaultBranchRef": {"name": "main"}, "viewerPermission": "ADMIN"}
    ),
    "GH_REPO_VIEW_RC": "0",
    "GH_PROTECTION_BODY": json.dumps({"message": "Branch not protected", "status": "404"}),
    "GH_PROTECTION_RC": "1",
    "GH_RULESETS_BODY": "[]",
    "GH_RULESETS_RC": "0",
}


def _make_repo(tmp_path: Path) -> tuple[Path, Path]:
    """git-init a tmp repo and drop the fake gh into a bin dir; return both."""
    subprocess.run([exe("git"), "init", "-q"], cwd=tmp_path, check=True)
    binp = tmp_path / "_bin"
    binp.mkdir()
    gh = binp / "gh"
    gh.write_text(_GH_STUB, encoding="utf-8")
    gh.chmod(0o755)
    return tmp_path, binp


def _run(repo: tuple[Path, Path], overrides: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    project_dir, binp = repo
    env = os.environ.copy()
    env["CLAUDE_PROJECT_DIR"] = str(project_dir)
    env["PATH"] = f"{binp}{os.pathsep}{env['PATH']}"  # fake gh wins; real git/uv still resolve
    env.pop("CLAUDE_PLUGIN_OPTION_BRANCH_PROTECTION_ENABLED", None)
    env.pop("CLAUDE_PLUGIN_OPTION_GITHUB_REPO", None)
    env.update(_DEFAULT_ENV)
    if overrides:
        env.update(overrides)
    return subprocess.run([str(_DETECTOR)], env=env, capture_output=True, text=True, timeout=60)


def _open_proposals(project_dir: Path) -> list[str]:
    """The texts of the OPEN proposal TRDDs (a withdrawn card stays in proposals/ as `column: refused`)."""
    texts = [p.read_text(encoding="utf-8") for p in sorted((project_dir / "design" / "proposals").glob("TRDD-*.md"))]
    return [t for t in texts if "column: refused" not in t]


def test_fires_when_unprotected(tmp_path: Path) -> None:
    """No ruleset + 404 classic protection → ONE BRPROT-001 proposal TRDD and no printed line.

    Owner order 2026-12-17 (TRDD-PMCQ2765): this is the USER's repo, so the janitor only PROPOSES, but the janitor
    daemon approves and works the proposal itself, so nobody is told the approval command.
    """
    r = _run(_make_repo(tmp_path))
    assert r.returncode == 0, r.stderr
    assert r.stdout == "", f"no printed line any more (TRDD-PMCQ2765); got: {r.stdout!r}"
    (text,) = _open_proposals(tmp_path)
    assert "BRPROT-001" in text, r.stderr
    assert "o/r" in text


def test_silent_when_ruleset_protected(tmp_path: Path) -> None:
    """An active branch ruleset means protected → silent."""
    r = _run(
        _make_repo(tmp_path),
        {"GH_RULESETS_BODY": json.dumps([{"id": 1, "target": "branch", "enforcement": "active"}])},
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""


def test_silent_when_classic_protected(tmp_path: Path) -> None:
    """Classic branch protection (HTTP 200) means protected → silent."""
    r = _run(
        _make_repo(tmp_path),
        {"GH_PROTECTION_RC": "0", "GH_PROTECTION_BODY": json.dumps({"url": "x", "required_pull_request_reviews": {}})},
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""


def test_silent_when_unauthenticated(tmp_path: Path) -> None:
    """gh not authenticated → cannot verify → silent."""
    r = _run(_make_repo(tmp_path), {"GH_AUTH_RC": "1"})
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""


def test_silent_when_non_admin(tmp_path: Path) -> None:
    """A non-admin viewer cannot configure protection → silent (no noise)."""
    r = _run(
        _make_repo(tmp_path),
        {"GH_REPO_VIEW_JSON": json.dumps(
            {"nameWithOwner": "o/r", "defaultBranchRef": {"name": "main"}, "viewerPermission": "WRITE"}
        )},
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""


def test_silent_when_ruleset_probe_indeterminate(tmp_path: Path) -> None:
    """A 403 on the rulesets probe means we cannot confirm → silent (no false alarm)."""
    r = _run(
        _make_repo(tmp_path),
        {"GH_RULESETS_RC": "1", "GH_RULESETS_BODY": json.dumps({"message": "Forbidden", "status": "403"})},
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""


def test_silent_when_protection_error_not_404(tmp_path: Path) -> None:
    """A 500 (not a genuine 404) on protection is non-definitive → silent."""
    r = _run(
        _make_repo(tmp_path),
        {"GH_PROTECTION_RC": "1", "GH_PROTECTION_BODY": json.dumps({"message": "err", "status": "500"})},
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""


def test_inactive_ruleset_still_nags(tmp_path: Path) -> None:
    """An 'evaluate'/'disabled' ruleset does not enforce → still unprotected → fires."""
    r = _run(
        _make_repo(tmp_path),
        {"GH_RULESETS_BODY": json.dumps([{"id": 1, "target": "branch", "enforcement": "evaluate"}])},
    )
    assert r.returncode == 0, r.stderr
    assert any("BRPROT-001" in t for t in _open_proposals(tmp_path)), r.stderr


def test_empty_permission_surfaces(tmp_path: Path) -> None:
    """An unknown ('') viewer permission errs toward surfacing the gap."""
    r = _run(
        _make_repo(tmp_path),
        {"GH_REPO_VIEW_JSON": json.dumps(
            {"nameWithOwner": "o/r", "defaultBranchRef": {"name": "main"}, "viewerPermission": ""}
        )},
    )
    assert r.returncode == 0, r.stderr
    assert any("BRPROT-001" in t for t in _open_proposals(tmp_path)), r.stderr


def test_dedupe_then_rearm(tmp_path: Path) -> None:
    """Announced once, then quiet; and a REGRESSION re-announces.

    The dedupe is now the proposal itself: a standing finding is one TRDD on the board, and the
    standing reminder is the scheduler's job (announcing it again from here every 6h would just be a
    second voice saying the same thing). When the repo gets protected the proposal is WITHDRAWN — so
    if protection is later removed, the finding is genuinely new again and says so.
    """
    project_dir, _ = repo = _make_repo(tmp_path)
    proposals = project_dir / "design" / "proposals"
    protected = {"GH_RULESETS_BODY": json.dumps([{"id": 1, "target": "branch", "enforcement": "active"}])}

    # A FIRE assertion carries r.stderr: a soft-failed `gh` read turns the detector SILENT, and
    # without stderr in the message a loaded run fails as `'BRPROT-001' in ''` with the cause
    # (the `[run_subprocess]` / `⟦branch_protection_lib⟧` trace) captured but never shown
    # (TRDD-PJD6XV66 review, 2026-09-08 — 2 of the 7 failures in the 39-min gate were in this file).
    first = _run(repo)
    assert first.stdout == "", first.stderr                       # first: a proposal, no printed line (TRDD-PMCQ2765)
    assert len(list(proposals.glob("TRDD-*.md"))) == 1
    assert _run(repo).stdout == ""                              # second: already proposed → quiet
    assert len(list(proposals.glob("TRDD-*.md"))) == 1, "a recurring finding must not stack proposals"

    assert _run(repo, protected).stdout == ""                   # protected: silent…
    # Owner ruling 2026-09-24 (janitor#309/#329): the withdrawn card STAYS in proposals/ as
    # `column: refused` (no refused/ folder, original never deleted) — it just stops being open.
    kept = list(proposals.glob("TRDD-*.md"))
    assert len(kept) == 1 and "column: refused" in kept[0].read_text(encoding="utf-8"), (
        "…and the stale proposal must stop being OPEN (column: refused, file kept)"
    )
    assert not (project_dir / "design" / "refused").exists()

    again = _run(repo)
    assert again.stdout == "", again.stderr                          # regression: a new proposal, still no printed line
    assert len(list(proposals.glob("TRDD-*.md"))) == 2, "a NEW proposal beside the withdrawn card"


def test_disabled_env_silent(tmp_path: Path) -> None:
    """Setting BRANCH_PROTECTION_ENABLED=0 silences even an unprotected repo."""
    r = _run(_make_repo(tmp_path), {"CLAUDE_PLUGIN_OPTION_BRANCH_PROTECTION_ENABLED": "0"})
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""


# ---- TRDD-157OH2D7: fix-skill hint + linear-history detection --------------

def test_unprotected_finding_is_a_proposal_and_prints_nothing(tmp_path: Path) -> None:
    """Owner order 2026-12-17 (TRDD-PMCQ2765): the janitor daemon approves and works the proposal itself, so the
    heartbeat carries no line at all — neither the approval command nor the old plan-first pointer."""
    r = _run(_make_repo(tmp_path))
    assert r.stdout == "", f"no printed line any more; got: {r.stdout!r}"
    (text,) = _open_proposals(tmp_path)
    assert "BRPROT-001" in text, r.stderr


def test_linear_history_line_fires_on_protected_repo(tmp_path: Path) -> None:
    """A PROTECTED repo whose active branch ruleset carries required_linear_history → ONE BRPROT-002
    proposal (blocks merges) for the daemon, no printed line, and NO UNPROTECTED proposal."""
    r = _run(
        _make_repo(tmp_path),
        {
            "GH_RULESETS_BODY": json.dumps([{"id": 1, "target": "branch", "enforcement": "active"}]),
            "GH_RULESET_DETAIL_RC": "0",
            "GH_RULESET_DETAIL_BODY": json.dumps(
                {"id": 1, "name": "baseline-history-protect", "target": "branch",
                 "enforcement": "active",
                 "rules": [{"type": "deletion"}, {"type": "non_fast_forward"},
                           {"type": "required_linear_history"}]}
            ),
        },
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout == "", f"no printed line any more (TRDD-PMCQ2765); got: {r.stdout!r}"
    (text,) = _open_proposals(tmp_path)
    assert "BRPROT-002" in text, r.stderr
    assert "BRPROT-001" not in text  # it IS protected — only the linear-history problem


def test_linear_history_line_falsified_without_the_rule(tmp_path: Path) -> None:
    """FALSIFY: same protected repo but the detail has NO required_linear_history → no line."""
    r = _run(
        _make_repo(tmp_path),
        {
            "GH_RULESETS_BODY": json.dumps([{"id": 1, "target": "branch", "enforcement": "active"}]),
            "GH_RULESET_DETAIL_RC": "0",
            "GH_RULESET_DETAIL_BODY": json.dumps(
                {"id": 1, "name": "baseline-history-protect", "target": "branch",
                 "enforcement": "active",
                 "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}]}
            ),
        },
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""  # protected + no linear history → fully silent


def test_non_git_dir_silent(tmp_path: Path) -> None:
    """A non-git directory is skipped before any gh call."""
    binp = tmp_path / "_bin"
    binp.mkdir()
    gh = binp / "gh"
    gh.write_text(_GH_STUB, encoding="utf-8")
    gh.chmod(0o755)
    env = os.environ.copy()
    env["CLAUDE_PROJECT_DIR"] = str(tmp_path)  # NOT a git repo
    env["PATH"] = f"{binp}{os.pathsep}{env['PATH']}"
    env.pop("CLAUDE_PLUGIN_OPTION_BRANCH_PROTECTION_ENABLED", None)
    env.update(_DEFAULT_ENV)
    r = subprocess.run([str(_DETECTOR)], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout == ""
