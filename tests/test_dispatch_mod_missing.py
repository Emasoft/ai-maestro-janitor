"""The heartbeat says once a day that its session runs without the janitor mod, and so without guards (TRDD-WUIN2IGF)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from test_dispatch_phases import _capture_stdout, _import_dispatch, env_isolation  # noqa: F401  # type: ignore[import-not-found]

_ROOT = Path(__file__).resolve().parent.parent
_SESSION = "5e55-0001"


def _fire(monkeypatch: pytest.MonkeyPatch, session: str | None = _SESSION, cwd: Path | None = None, times: int = 1) -> str:
    if session is None:
        monkeypatch.delenv("CLAUDE_CODE_SESSION_ID", raising=False)
    else:
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", session)
    if cwd is not None:
        monkeypatch.chdir(cwd)
    dispatch = _import_dispatch()
    return _capture_stdout(lambda: [dispatch._phase_mod_missing() for _ in range(times)])


def _stamp(root: Path, session: str = _SESSION) -> None:
    folder = root / ".janitor" / "state" / "mod-alive"
    folder.mkdir(parents=True)
    (folder / session).write_text("1", encoding="utf-8")


def test_no_stamp_is_one_line_with_the_version_and_the_causes(env_isolation: dict, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """A second fire of the same day stays silent; another session is told on its own."""
    out = _fire(monkeypatch, cwd=env_isolation["project"], times=2)
    assert out.count("\n") == 1
    for text in ("[mod-missing]", "guards are off", "2.1.353", "mods switched off", "organisation", "/reload-plugins"):
        assert text in out
    assert not out.startswith("[janitor-"), "that form is an order to the session"
    assert "[mod-missing]" in _fire(monkeypatch, session="another")


def test_the_stamp_of_another_session_does_not_count(env_isolation: dict, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    _stamp(env_isolation["project"], "another")
    assert "[mod-missing]" in _fire(monkeypatch, cwd=env_isolation["project"])


def test_the_stamp_of_this_session_keeps_it_silent(env_isolation: dict, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    _stamp(env_isolation["project"])
    assert _fire(monkeypatch, cwd=env_isolation["project"]) == ""


def test_a_stamp_above_the_working_directory_counts(env_isolation: dict, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:  # noqa: F811
    """The mod writes below the folder Claude Code was started in, which this program does not always take for the project."""
    started_in = tmp_path / "elsewhere"
    deeper = started_in / "a" / "b"
    deeper.mkdir(parents=True)
    _stamp(started_in)
    assert _fire(monkeypatch, cwd=deeper) == ""


@pytest.mark.parametrize("session", [None, "", "../../up", "a/b"])
def test_without_a_usable_session_id_nothing_is_said(env_isolation: dict, monkeypatch: pytest.MonkeyPatch, session: str | None) -> None:  # noqa: F811
    assert _fire(monkeypatch, session=session, cwd=env_isolation["project"]) == ""


def test_a_failure_never_reaches_the_heartbeat(env_isolation: dict, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", _SESSION)
    monkeypatch.chdir(env_isolation["project"])
    dispatch = _import_dispatch()

    def broken(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(dispatch.dedupe, "emit_once", broken)
    monkeypatch.setattr(dispatch.state, "log_line", broken)
    assert _capture_stdout(dispatch._phase_mod_missing) == ""


def test_the_heartbeat_runs_the_check() -> None:
    source = (_ROOT / "scripts" / "dispatch.py").read_text(encoding="utf-8")
    main = source[source.index("\ndef main() -> int:") :]
    assert re.search(r"^    _phase_mod_missing\(\)$", main, re.MULTILINE)


def test_the_mod_writes_where_the_heartbeat_looks() -> None:
    """The folder name and the ids stand in two languages; the README names the same minimum version."""
    mod = (_ROOT / "hooks" / "sessions" / "register.ts").read_text(encoding="utf-8")
    assert 'const ALIVE = "mod-alive"' in mod
    assert "/^[\\w-]{1,80}$/.test(sessionId)" in mod
    assert "2.1.353" in (_ROOT / "README.md").read_text(encoding="utf-8")
