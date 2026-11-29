"""gitignore-coverage — TRDD-6WM4BFKF.

The classifier is pure: `is_ignored` is injected, so every case here is exercised without a
repo and without git's own behaviour being mocked away at the point that matters.
"""
from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest

_REPO = Path(__file__).resolve().parent.parent
_DETECTOR = _REPO / "scripts" / "detectors" / "gitignore-coverage.py"
_TRACKED_IGNORED_DETECTOR = _REPO / "scripts" / "detectors" / "tracked-ignored.py"
sys.path.insert(0, str(_REPO / "scripts" / "lib"))
sys.path.insert(0, str(_REPO / "scripts"))

import findings_ledger  # noqa: E402
import gitignore_coverage as gc  # noqa: E402
from exe_path import exe  # noqa: E402


def test_a_fully_covered_repo_reports_nothing() -> None:
    """Everything ignored ⇒ no finding. The quiet case must be reachable, or the detector
    would cry wolf on a correct repo and get muted."""
    assert gc.uncovered_classes(lambda _: True) == []


def test_an_uncovered_class_is_reported_with_its_canonical_pattern() -> None:
    """The finding must carry the FIX, not just the complaint."""
    only_env_missing = lambda p: p != ".env"  # noqa: E731
    found = gc.uncovered_classes(only_env_missing)
    assert [c.name for c in found] == ["dotenv"]
    assert found[0].pattern == ".env"


def test_every_class_carries_a_pattern_and_a_why() -> None:
    """A finding a reader cannot act on is noise; a table entry without both is unfinished."""
    for c in gc.PRIVATE_CLASSES:
        assert c.probe and c.pattern and c.why, c.name


def test_PROJECT_scope_is_never_reported_as_an_offender() -> None:
    """THE dangerous false positive, and the reason `is_protected` exists.

    `design/**` and `.claude/project/memory/**` are tracked ON PURPOSE — they are the shared
    kanban and the shared wiki, protected by negation lines. If this detector proposed
    untracking them, acting on the advice would delete the board and the memory corpus for
    every contributor. That is a far larger harm than the leak this module prevents, so the
    protection is asserted rather than assumed.
    """
    tracked = [
        "design/tasks/TRDD-x.md",
        ".claude/project/memory/page.md",
        ".env",
    ]
    assert gc.tracked_offenders(tracked) == [".env"]


def test_protected_prefixes_are_recognised_with_or_without_a_leading_dot_slash() -> None:
    """`git ls-files` and a hand-written path disagree on `./`; the guard must not care."""
    assert gc.is_protected("design/tasks/x.md")
    assert gc.is_protected("./design/tasks/x.md")
    assert gc.is_protected(".claude/project/memory/p.md")
    assert not gc.is_protected("designs/x.md")  # near-miss must NOT be protected


def test_a_rule_that_exists_does_not_clear_an_already_tracked_file() -> None:
    """The two faults are independent — that is the whole design.

    A `.gitignore` rule does NOT untrack an existing index entry (git keeps them by design), so
    a repo can be fully COVERED and still be shipping the secret. Reporting only coverage would
    miss exactly the case that has already leaked. `.env` is in a private class by its own
    pattern, so it stays an offender with no `is_ignored` involved at all.
    """
    assert gc.uncovered_classes(lambda _: True) == []  # coverage: perfect
    assert gc.tracked_offenders([".env"]) == [".env"]  # yet still tracked


def test_a_tracked_file_in_an_uncovered_class_is_an_offender_even_with_no_rule() -> None:
    """Criterion 2 as WRITTEN: a `.env` already tracked, no rule anywhere — still contamination.

    The class table's own canonical pattern classifies the tracked paths regardless of any
    `.gitignore` rule. Protected PROJECT paths stay excluded even when they match.
    """
    private = [
        ".env", "conf/.env.local", "keys/id_rsa.pub", "certs/server.pem", "signing.key",
        ".claude/settings.local.json", "reports_dev/x.md", "scripts_dev/x.py", ".venv/pyvenv.cfg",
        "node_modules/x.js", "assets/.DS_Store", "logs/debug.log", ".trashcan/x",
    ]
    plain = ["src/app.py", "README.md", "environment.md"]
    protected = ["design/tasks/notes.log", ".claude/project/memory/debug.log"]
    offenders = gc.tracked_offenders(private + plain + protected)
    assert offenders == sorted(private)


def test_class_matcher_shapes_follow_the_canonical_pattern_not_a_loose_substring() -> None:
    """The four pattern shapes in the table, each next to its nearest non-match.

    The `/dir/` shape is the 2026-09-02 fleet-sweep fix: unanchored `reports/` matched a skill's
    tracked `templates/reports/*.md` in another repo and would have prescribed `git rm --cached`
    for it hourly. The rules place `reports/`, `*_dev/` and `.trashcan/` at the ROOT only.
    """
    m = gc.matches_private_class
    assert m("a/b/.env.local") and not m("a/b/env.local")      # bare glob: basename, any depth
    assert m("x/node_modules/y.js") and not m("x/node_modules")  # `dir/`: a dir component, any depth
    assert m("scripts_dev/r.md") and not m("scripts_dev")       # `/dir/`: the ROOT directory only …
    # TRDD-KSUIEPTQ: reports/ is tracked project content, not a private class.
    assert not m("reports/r.md")
    assert not m("skills/x/templates/scripts_dev/r.md")         # … never a nested one
    assert m("scripts_dev/x.py") and not m("pkg/scripts_dev/x.py")
    assert m(".claude/settings.local.json")                     # inner slash: anchored at the root
    assert not m("pkg/.claude/settings.local.json")
    assert not m("keychain.py") and not m("envelope.txt")     # no substring matching


def test_a_path_git_re_includes_with_a_negation_is_never_an_offender() -> None:
    """A `!` line is the user's explicit decision to track — the class matcher must yield to it.

    `.trashcan/.gitkeep` is inside the `.trashcan/` class by name, and `/.trashcan/*` +
    `!/.trashcan/.gitkeep` is how the safe-delete markers are MEANT to be tracked. Without this
    the matcher reported both markers on this very repo as contamination to `git rm --cached`.
    """
    negated = {".trashcan/.gitkeep", ".trashcan/README.txt"}
    tracked = [".trashcan/.gitkeep", ".trashcan/README.txt", ".trashcan/2026/junk.md", ".env"]
    got = gc.tracked_offenders(tracked, is_negated=lambda p: p in negated)
    assert got == [".env", ".trashcan/2026/junk.md"]


def _seed(repo: Path) -> Callable[..., None]:
    repo.mkdir()

    def git(*args: str) -> None:
        subprocess.run([exe("git"), "-C", str(repo), *args], check=True, capture_output=True, text=True)

    git("init", "-q")
    git("config", "user.email", "t@t.t")
    git("config", "user.name", "t")
    return git


def _run_detector(repo: Path) -> list[str]:
    env = dict(os.environ)
    env["CLAUDE_PROJECT_DIR"] = str(repo)
    proc = subprocess.run(
        [sys.executable, str(_DETECTOR)], capture_output=True, text=True, env=env, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    return [ln for ln in proc.stdout.splitlines() if ln.startswith("⟦gitignore-coverage⟧")]


def test_on_a_seeded_repo_a_negated_marker_is_not_contamination_but_a_tracked_dotenv_is(
    tmp_path: Path,
) -> None:
    """The real-git twin of the negation test: `-v -n` is what lets the detector see the `!`."""
    repo = tmp_path / "seed"
    git = _seed(repo)
    (repo / ".gitignore").write_text("/.trashcan/*\n!/.trashcan/.gitkeep\n")
    (repo / ".trashcan").mkdir()
    (repo / ".trashcan" / ".gitkeep").write_text("")
    (repo / ".env").write_text("x=1\n")
    git("add", ".gitignore", ".trashcan/.gitkeep", ".env")
    git("commit", "-qm", "seed")
    lines = _run_detector(repo)
    # The tracked .env is a credential file: HIGH since TRDD-V4DQJ1NV, so the old advisory "still TRACKED" line is empty.
    contamination = [ln for ln in lines if "credential file(s) are TRACKED" in ln]
    assert len(contamination) == 1
    assert ".env" in contamination[0] and ".gitkeep" not in contamination[0]
    assert not [ln for ln in lines if "still TRACKED" in ln]


def test_criterion_2_on_a_seeded_repo_a_tracked_dotenv_with_no_rule_prints_contamination(
    tmp_path: Path,
) -> None:
    """TRDD-6WM4BFKF criterion 2, verbatim, on a REAL repo: tracked `.env`, no `.gitignore`.

    Asserts on the contamination marker and the remedy text, never on silence: the detector
    fails OPEN to silence (no repo, no git, unreadable index), so an empty run proves nothing —
    the review-fork finding that reopened the card's close on 2026-09-02.
    """
    repo = tmp_path / "seed"
    git = _seed(repo)
    (repo / ".env").write_text("x=1\n")
    git("add", ".env")
    git("commit", "-qm", "seed")

    lines = _run_detector(repo)
    # `.env` is a credential class: both findings are HIGH since TRDD-V4DQJ1NV (the coverage line names the guard command).
    coverage = [ln for ln in lines if "HIGH:" in ln and "NOT covered" in ln]
    contamination = [ln for ln in lines if "HIGH:" in ln and "credential file(s) are TRACKED" in ln]
    assert coverage and "dotenv (`.env`)" in coverage[0]
    assert contamination and ".env" in contamination[0] and "git rm --cached" in contamination[0]
    assert (repo / ".gitignore").exists() is False              # the detector only reads


def test_a_tracked_file_covered_by_an_ordinary_rule_is_not_this_detectors_finding(
    tmp_path: Path,
) -> None:
    """TRDD-IEAZQ9MK: a plain repo rule (`ccpm/**`), no private-class match — `tracked-ignored`
    owns this, not `gitignore-coverage`. Before the fix this fired here too, wrongly worded
    "in a private class" for a file in none of the twelve.
    """
    repo = tmp_path / "seed"
    git = _seed(repo)
    (repo / "ccpm").mkdir()
    (repo / "ccpm" / "state.json").write_text("{}\n")
    git("add", "ccpm/state.json")
    git("commit", "-qm", "seed")
    (repo / ".gitignore").write_text("ccpm/**\n")

    lines = _run_detector(repo)
    contamination = [ln for ln in lines if "still TRACKED" in ln]
    assert not contamination, contamination


def test_exactly_one_detector_reports_a_no_private_class_ignored_tracked_file(
    tmp_path: Path,
) -> None:
    """TRDD-IEAZQ9MK: on the SAME fixture, `tracked-ignored` reports and `gitignore-coverage`
    does not — the conjunction the two solo-detector tests above never assert together — and
    the reporting detector's wording never calls the file a private class.
    """
    repo = tmp_path / "seed"
    git = _seed(repo)
    (repo / "ccpm").mkdir()
    (repo / "ccpm" / "state.json").write_text("{}\n")
    git("add", "ccpm/state.json")
    git("commit", "-qm", "seed")
    (repo / ".gitignore").write_text("ccpm/**\n")

    coverage_lines = _run_detector(repo)
    coverage_hits = [ln for ln in coverage_lines if "still TRACKED" in ln]

    env = dict(os.environ)
    env["CLAUDE_PROJECT_DIR"] = str(repo)
    proc = subprocess.run(
        [sys.executable, str(_TRACKED_IGNORED_DETECTOR)],
        capture_output=True, text=True, env=env, timeout=30,
    )
    # Matches `_run_detector`'s own guard: without it, a detector that crashes AFTER printing a
    # matching line leaves all four assertions below satisfied, so the test would go green on a
    # broken detector — the one false-pass path in this half.
    assert proc.returncode == 0, proc.stderr
    tracked_ignored_hits = [ln for ln in proc.stdout.splitlines() if "[tracked-ignored]" in ln]

    assert len(coverage_hits) + len(tracked_ignored_hits) == 1
    assert not coverage_hits
    assert len(tracked_ignored_hits) == 1
    assert "private class" not in tracked_ignored_hits[0]


# ---- credential classes: HIGH on every fire, fixed by the guard (TRDD-V4DQJ1NV) -------------------

_GUARD = _REPO / "scripts" / "gitignore_guard.py"
_COVERING = ".env\n.env.*\nid_rsa*\n*.pem\n*.key\n"


def _hermetic_env(tmp: Path) -> dict[str, str]:
    """HOME, XDG_CONFIG_HOME (git default excludes file) and the git config in tmp, janitor dirs in tmp."""
    for sub in ("home", "xdg", "data", "global-state"):
        (tmp / sub).mkdir(exist_ok=True)
    (tmp / "gitconfig").write_text("")
    return {
        **os.environ,
        "HOME": str(tmp / "home"),
        "XDG_CONFIG_HOME": str(tmp / "xdg"),
        "GIT_CONFIG_GLOBAL": str(tmp / "gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "JANITOR_DATA_DIR": str(tmp / "data"),
        "JANITOR_GLOBAL_STATE_DIR": str(tmp / "global-state"),
        "CLAUDE_PLUGIN_DATA": str(tmp / "data"),
    }


class _Repo:
    def __init__(self, tmp: Path) -> None:
        self.env = _hermetic_env(tmp)
        self.path = tmp / "repo"
        self.path.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        hooks = Path(self.git("rev-parse", "--path-format=absolute", "--git-path", "hooks").strip())
        assert hooks.resolve().is_relative_to(tmp.resolve()), f"hooks folder {hooks} is outside {tmp}"

    def git(self, *args: str) -> str:
        done = subprocess.run([exe("git"), "-C", str(self.path), *args], capture_output=True, text=True,
                              timeout=60, check=True, env=self.env)
        return done.stdout

    def detector(self, extra_env: dict[str, str] | None = None) -> list[str]:
        env = {**self.env, "CLAUDE_PROJECT_DIR": str(self.path), **(extra_env or {})}
        proc = subprocess.run([sys.executable, str(_DETECTOR)], capture_output=True, text=True, env=env, timeout=120)
        assert proc.returncode == 0, proc.stderr
        return [ln for ln in proc.stdout.splitlines() if ln.startswith("⟦gitignore-coverage⟧")]

    def guard(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(_GUARD), "ensure", "--repo", str(self.path)],
                              capture_output=True, text=True, timeout=60, check=False, env=self.env)


def _high(lines: list[str]) -> list[str]:
    return [ln for ln in lines if "HIGH:" in ln]


def test_credential_offenders_skip_templates_negations_and_protected_paths() -> None:
    """HIGH only for a real credential file: not a template, not a `!` re-include, not PROJECT scope, not a non-credential class."""
    tracked = [".env", "app/.env.production", ".env.example", "cfg/.env.local.sample", "keys/server.pem",
               "tests/fixture.pem", "design/x.key", "scripts_dev/x.py", "debug.log"]
    got = gc.credential_offenders(tracked, is_negated=lambda p: p == "tests/fixture.pem")
    assert got == [".env", "app/.env.production", "keys/server.pem"]
    # the ordinary advisory list still holds the template and the non-credential classes
    assert ".env.example" in gc.tracked_offenders(tracked)


@pytest.mark.real_subprocess("git", "python3")
def test_an_uncovered_credential_class_is_a_high_line_and_a_ledger_row_and_others_stay_advisory(tmp_path: Path) -> None:
    """No .gitignore: the credential classes print as HIGH (with the guard command), the other classes as the old advisory line."""
    repo = _Repo(tmp_path)
    lines = repo.detector()
    high = _high(lines)
    assert len(high) == 1 and "5 credential class(es) NOT covered" in high[0]
    assert f"gitignore_guard.py ensure --repo {repo.path}" in high[0]
    advisory = [ln for ln in lines if "private class(es) NOT covered" in ln]
    assert len(advisory) == 1 and "HIGH" not in advisory[0] and "dotenv" not in advisory[0]
    rows = [e for e in findings_ledger.entries(project_dir=repo.path) if e["code"] == "GITIGNORE-CRED"]
    assert [(e["sev"], e["src"]) for e in rows] == [("HIGH", "gitignore-coverage")]


@pytest.mark.real_subprocess("git", "python3")
def test_the_high_line_repeats_on_every_run_until_the_guard_fixes_it(tmp_path: Path) -> None:
    """Two detector runs both print HIGH; after the guard runs, the credential HIGH line is gone."""
    repo = _Repo(tmp_path)
    assert _high(repo.detector()) and _high(repo.detector())
    assert repo.guard().returncode == 0
    assert _high(repo.detector()) == []


@pytest.mark.real_subprocess("git", "python3")
def test_a_covered_repo_prints_no_credential_line(tmp_path: Path) -> None:
    """Rules in place and nothing tracked: no HIGH line, no credential name anywhere."""
    repo = _Repo(tmp_path)
    (repo.path / ".gitignore").write_text(_COVERING)
    assert _high(repo.detector()) == []


@pytest.mark.real_subprocess("git", "python3")
def test_a_tracked_credential_file_is_high_with_the_human_remedy_and_is_never_touched(tmp_path: Path) -> None:
    """A tracked .env behind a covering rule: HIGH naming `git rm --cached`; the detector and the guard leave it tracked."""
    repo = _Repo(tmp_path)
    (repo.path / ".env").write_text("A=1\n")
    (repo.path / ".gitignore").write_text(_COVERING)
    repo.git("add", "-f", ".env", ".gitignore")
    repo.git("commit", "-qm", "seed")
    high = _high(repo.detector())
    assert len(high) == 1 and "1 credential file(s) are TRACKED" in high[0] and ".env" in high[0]
    assert "git rm --cached" in high[0] and "janitor never does" in high[0]
    assert repo.guard().returncode == 0
    assert repo.git("ls-files").split() == [".env", ".gitignore"] and (repo.path / ".env").is_file()
    assert any("1 credential file(s)" in ln for ln in _high(repo.detector()))  # still HIGH on the next fire


@pytest.mark.real_subprocess("git", "python3")
def test_a_tracked_env_example_is_only_the_old_advisory_line(tmp_path: Path) -> None:
    """The committed template is not a credential: no HIGH, but the advisory TRACKED line keeps naming it."""
    repo = _Repo(tmp_path)
    (repo.path / ".env.example").write_text("A=\n")
    (repo.path / ".gitignore").write_text(_COVERING)
    repo.git("add", "-f", ".env.example", ".gitignore")
    repo.git("commit", "-qm", "seed")
    lines = repo.detector()
    assert _high(lines) == []
    assert any("still TRACKED: .env.example" in ln for ln in lines)


@pytest.mark.real_subprocess("git", "python3")
def test_a_git_failure_never_becomes_a_high_finding(tmp_path: Path) -> None:
    """Git that cannot answer check-ignore reads as "everything uncovered"; that is no measurement, so it stays out of HIGH."""
    repo = _Repo(tmp_path)
    # A GIT_DIR that does not exist makes every git call fail while the project root still looks like a repo.
    lines = repo.detector({"GIT_DIR": str(tmp_path / "no-such-git-dir")})
    assert _high(lines) == []
    # ...and the credential classes still show, as the old advisory line (unknown is not silence).
    assert any("private class(es) NOT covered" in ln and "dotenv" in ln for ln in lines)


def _quiet_pipeline(detector: str, text: str) -> str:
    import dispatch  # noqa: PLC0415 -- scripts/ is put on sys.path below, only these tests need it

    return dispatch._dedupe_drift_text(detector, dispatch._quiet_filter(detector, text))


def test_the_dispatcher_keeps_the_high_line_on_every_fire_and_the_advisory_line_in_the_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Real dispatcher functions on a tmp project: HIGH survives the quiet filter AND the once-a-day dedupe, repeatedly;
    the advisory line from the same detector is dropped to the ledger; an identical advisory from another detector is deduped."""
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    monkeypatch.delenv("CLAUDE_PLUGIN_OPTION_HEARTBEAT_VERBOSE", raising=False)
    high = "⟦gitignore-coverage⟧ HIGH: 5 credential class(es) NOT covered by .gitignore: dotenv (`.env`)"
    advisory = "⟦gitignore-coverage⟧ 2 private class(es) NOT covered by .gitignore: logs (add `*.log`)"
    for _ in range(3):
        assert _quiet_pipeline("gitignore-coverage", high + "\n").strip() == high
    assert _quiet_pipeline("gitignore-coverage", advisory + "\n") == ""
    # the ledger caps a code at 24 characters, so the code reads ADVISORY-GITIGNORE-COVER
    rows = [e for e in findings_ledger.entries() if e["code"].startswith("ADVISORY-GITIGNORE") and "logs (add" in e["msg"]]
    assert len(rows) >= 1
    # control: a plain drift line from a detector NOT in the repeat set is shown once a day, then deduped
    line = "[some-other-detector] drift worth a look"  # not an advisory detector, so the quiet filter keeps it
    assert _quiet_pipeline("some-other-detector", line + "\n").strip() == line
    assert _quiet_pipeline("some-other-detector", line + "\n").strip() != line
