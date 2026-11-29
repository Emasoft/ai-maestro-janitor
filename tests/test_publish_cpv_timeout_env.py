"""Tests for publish._cpv_env: CPV gets a per-linter budget that fits a loaded host.

WHY (release attempt 3, 2026-11-29): CPV's default 110 s linter budget skipped pyright at a
load average of ~180, and a skipped linter blocks the publish (TRDD-2PYQ8VVA).
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import publish  # noqa: E402

_KEYS = ("PLUGIN_REPO_LINT_TIMEOUT", "CPV_LINT_TIMEOUT_SCALE")


def test_both_keys_set_when_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in _KEYS:
        monkeypatch.delenv(key, raising=False)
    env = publish._cpv_env()
    assert env["PLUGIN_REPO_LINT_TIMEOUT"] == "900"
    assert env["CPV_LINT_TIMEOUT_SCALE"] == "4"


def test_caller_value_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PLUGIN_REPO_LINT_TIMEOUT", "55")
    monkeypatch.delenv("CPV_LINT_TIMEOUT_SCALE", raising=False)
    env = publish._cpv_env()
    assert env["PLUGIN_REPO_LINT_TIMEOUT"] == "55"
    assert env["CPV_LINT_TIMEOUT_SCALE"] == "4"


def test_does_not_mutate_os_environ(monkeypatch: pytest.MonkeyPatch) -> None:
    import os

    monkeypatch.delenv("PLUGIN_REPO_LINT_TIMEOUT", raising=False)
    publish._cpv_env()
    assert "PLUGIN_REPO_LINT_TIMEOUT" not in os.environ


def test_linter_budget_is_below_outer_bound() -> None:
    assert int(publish._CPV_LINT_ENV["PLUGIN_REPO_LINT_TIMEOUT"]) < publish._CPV_TIMEOUT_SEC
