"""stage_marketplace_delivery must prove the online marketplace lists the new version.

3.12.0 and 3.13.0 were published while Emasoft/ai-maestro-plugins kept listing
the janitor at 3.11.1, so `claude plugin update` found nothing. publish.py only
checked that the plugin was REGISTERED in the remote marketplace.json, never
that the release reached it. The stage polls the remote manifest after the
release; the fetch is monkeypatched here, the Layout A wiring is real files.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import publish  # noqa: E402

NEW = "3.14.0"
OLD = "3.11.1"


def _manifest(version: str | None) -> dict:
    entry: dict = {"name": "demo", "source": {"source": "github", "repo": "o/demo"}}
    if version is not None:
        entry["version"] = version
    return {"name": "mkt", "plugins": [{"name": "other", "version": "9.9.9"}, entry]}


@pytest.fixture
def layout_a(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A Layout A plugin root, a 0 s poll budget, and a gh that is on PATH."""
    (tmp_path / ".claude-plugin").mkdir()
    (tmp_path / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": "demo", "version": NEW}), encoding="utf-8")
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "notify-marketplace.yml").write_text(
        "env:\n  MARKETPLACE_OWNER: o\n  MARKETPLACE_REPO: mkt\n", encoding="utf-8")
    monkeypatch.setattr(publish, "MARKETPLACE_DELIVERY_POLL_S", 0)
    monkeypatch.setattr(publish, "MARKETPLACE_DELIVERY_TIMEOUT_S", 0)
    monkeypatch.setattr(publish.shutil, "which", lambda name: f"/usr/bin/{name}")
    return tmp_path


def _fake_fetch(monkeypatch: pytest.MonkeyPatch, result: dict | None) -> list[tuple[str, str]]:
    calls: list[tuple[str, str]] = []

    def fetch(owner: str, repo: str) -> dict | None:
        calls.append((owner, repo))
        return result

    monkeypatch.setattr(publish, "_fetch_remote_marketplace_json", fetch)
    return calls


def test_version_for_found() -> None:
    assert publish._marketplace_version_for(_manifest(NEW), "demo") == NEW


def test_version_for_missing_plugin() -> None:
    assert publish._marketplace_version_for(_manifest(NEW), "absent") is None


def test_version_for_none_data() -> None:
    assert publish._marketplace_version_for(None, "demo") is None


def test_delivery_passes_on_new_version(layout_a: Path, monkeypatch: pytest.MonkeyPatch,
                                        capsys: pytest.CaptureFixture[str]) -> None:
    calls = _fake_fetch(monkeypatch, _manifest(NEW))
    publish.stage_marketplace_delivery(layout_a, NEW, dry_run=False)
    out = capsys.readouterr().out
    assert calls == [("o", "mkt")]
    assert f"lists demo at {NEW}" in out
    assert "MARKETPLACE NOT UPDATED" not in out


def test_delivery_reports_old_version(layout_a: Path, monkeypatch: pytest.MonkeyPatch,
                                      capsys: pytest.CaptureFixture[str]) -> None:
    _fake_fetch(monkeypatch, _manifest(OLD))
    publish.stage_marketplace_delivery(layout_a, NEW, dry_run=False)
    out = capsys.readouterr().out
    assert f"MARKETPLACE NOT UPDATED: o/mkt still lists demo at {OLD}" in out
    assert "gh api repos/o/mkt/dispatches -f event_type=plugin-updated" in out
    assert "client_payload[plugin]=demo" in out
    assert f"client_payload[version]={NEW}" in out


def test_delivery_reports_fetch_failure(layout_a: Path, monkeypatch: pytest.MonkeyPatch,
                                        capsys: pytest.CaptureFixture[str]) -> None:
    _fake_fetch(monkeypatch, None)
    publish.stage_marketplace_delivery(layout_a, NEW, dry_run=False)
    out = capsys.readouterr().out
    assert "MARKETPLACE NOT UPDATED" in out
    assert "could not be fetched" in out


def test_delivery_survives_gh_timeout(layout_a: Path, monkeypatch: pytest.MonkeyPatch,
                                       capsys: pytest.CaptureFixture[str]) -> None:
    def fetch(owner: str, repo: str) -> dict | None:
        raise subprocess.TimeoutExpired(cmd="gh", timeout=60)

    monkeypatch.setattr(publish, "_fetch_remote_marketplace_json", fetch)
    publish.stage_marketplace_delivery(layout_a, NEW, dry_run=False)
    assert "could not be fetched" in capsys.readouterr().out


def test_delivery_dry_run_does_not_fetch(layout_a: Path, monkeypatch: pytest.MonkeyPatch,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    calls = _fake_fetch(monkeypatch, _manifest(NEW))
    publish.stage_marketplace_delivery(layout_a, NEW, dry_run=True)
    out = capsys.readouterr().out
    assert calls == []
    assert f"Would verify o/mkt lists demo at {NEW}" in out


def test_delivery_skips_without_layout_a(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                         capsys: pytest.CaptureFixture[str]) -> None:
    calls = _fake_fetch(monkeypatch, _manifest(NEW))
    publish.stage_marketplace_delivery(tmp_path, NEW, dry_run=False)
    out = capsys.readouterr().out
    assert calls == []
    assert "SKIPPED" in out
