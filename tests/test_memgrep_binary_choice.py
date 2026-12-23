"""The tests must run the memgrep of this tree, not one built before the last source change."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from conftest import memgrep_is_current


@pytest.mark.parametrize("changed", ["src/main.rs", "src/deep/part.rs", "Cargo.toml", "Cargo.lock"])
def test_a_binary_older_than_a_source_is_not_used(tmp_path: Path, changed: str) -> None:
    binary = tmp_path / "target" / "release" / "memgrep"
    files = [tmp_path / name for name in ("src/main.rs", "src/deep/part.rs", "Cargo.toml", "Cargo.lock")]
    for file in [binary, *files]:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("", encoding="utf-8")
        os.utime(file, (1000, 1000))
    assert memgrep_is_current(binary, tmp_path)

    os.utime(tmp_path / changed, (1001, 1001))
    assert not memgrep_is_current(binary, tmp_path)
