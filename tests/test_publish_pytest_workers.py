"""JANITOR_PUBLISH_PYTEST_WORKERS lowers the release gate xdist parallelism, never breaks it.

WHY: on a shared host the 16-way "-n auto" default made time-budgeted tests fail inside the
gate while they pass alone. The default stays "auto"; a bad override value must fall back to
"auto" (never crash the gate, never disable xdist).
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
_ENV = "JANITOR_PUBLISH_PYTEST_WORKERS"


def _publish(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import publish
    return publish


def _fresh_publish(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Execute publish.py as a throwaway module so _PYTEST_CMD is rebuilt under the CURRENT env."""
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    name = "_publish_workers_probe"
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "publish.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, mod)
    spec.loader.exec_module(mod)
    return mod


def test_env_unset_gives_auto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(_ENV, raising=False)
    assert _publish(monkeypatch)._pytest_workers() == "auto"


@pytest.mark.parametrize("value", ["1", "6", "16", "64", "auto"])
def test_valid_value_is_honoured(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(_ENV, value)
    assert _publish(monkeypatch)._pytest_workers() == value


@pytest.mark.parametrize(
    "value",
    ["0", "65", "-1", "abc", "", "auto ", " 6", "6 ", "6.0", "\u0663", pytest.param("9" * 5000, id="huge-digit-string")],
)
def test_bad_value_falls_back_to_auto(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(_ENV, value)
    assert _publish(monkeypatch)._pytest_workers() == "auto"


def _pair_after(cmd: list[str], flag: str) -> str:
    return cmd[cmd.index(flag) + 1]


def test_pytest_cmd_uses_override_and_keeps_other_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(_ENV, "6")
    cmd = _fresh_publish(monkeypatch)._PYTEST_CMD
    assert _pair_after(cmd, "-n") == "6"
    assert "-x" in cmd
    assert _pair_after(cmd, "--dist") == "loadgroup"
    assert "--max-worker-restart=0" in cmd


def test_pytest_cmd_default_is_auto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(_ENV, raising=False)
    cmd = _fresh_publish(monkeypatch)._PYTEST_CMD
    assert _pair_after(cmd, "-n") == "auto"
    assert "-x" in cmd
    assert _pair_after(cmd, "--dist") == "loadgroup"
    assert "--max-worker-restart=0" in cmd


def test_pytest_cmd_bad_override_keeps_xdist_on_auto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(_ENV, "0")
    cmd = _fresh_publish(monkeypatch)._PYTEST_CMD
    assert _pair_after(cmd, "-n") == "auto"
