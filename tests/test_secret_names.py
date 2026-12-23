"""Tests for scripts/lib/secret_names.py (janitor issue #354): one name test shared by the Bash guard,
the live-value matcher and the environment helper, kept in step with the secret shield and the guards of the mod."""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts" / "lib"))

import secret_names  # noqa: E402
import security_helpers  # noqa: E402

_PATTERNS_TS = _ROOT / "hooks" / "secret-shield" / "patterns.ts"
_ENV_DUMP_TS = _ROOT / "hooks" / "guards" / "env-dump.ts"
_SANITIZER_TS = _ROOT / "hooks" / "guards" / "mcp-sanitizer.ts"


def _constant_source(file: Path, constant: str) -> str:
    """The text between the slashes of `const <constant> = /.../` in a TypeScript file."""
    match = re.search(rf"^const {constant} = /(.*)/$", file.read_text(encoding="utf-8"), re.MULTILINE)
    assert match is not None, f"{constant} not found in {file}"
    return match.group(1)


@pytest.mark.parametrize("constant", ["SECRET_NAME", "NOT_SECRET_NAME", "STRONG_NAME"])
def test_the_three_expressions_are_the_shields_own(constant: str) -> None:
    """The Python copy and hooks/secret-shield/patterns.ts hold the same expression: they cannot drift apart."""
    assert getattr(secret_names, constant).pattern == _constant_source(_PATTERNS_TS, constant)


@pytest.mark.parametrize("constant", ["SECRET_NAME", "NOT_SECRET_NAME", "STRONG_NAME", "ENV_EXTRA_NAME"])
def test_the_guards_of_the_mod_hold_the_same_expressions(constant: str) -> None:
    """hooks/guards may not import from another mod, so it has a copy: it is the Python one, letter by letter."""
    assert getattr(secret_names, constant).pattern == _constant_source(_ENV_DUMP_TS, constant)


def test_the_mod_strips_the_invisible_characters_of_the_python_code() -> None:
    """The character class of hooks/guards/mcp-sanitizer.ts names exactly the set of security_helpers.py."""
    match = re.search(r"^const INVISIBLE = /\[(.*)\]/g$", _SANITIZER_TS.read_text(encoding="utf-8"), re.MULTILINE)
    assert match is not None, f"INVISIBLE not found in {_SANITIZER_TS}"
    parts = re.findall(r"\\u([0-9a-f]{4})(?:-\\u([0-9a-f]{4}))?", match.group(1))
    assert "".join(f"\\u{first}" + (f"-\\u{last}" if last else "") for first, last in parts) == match.group(1), "a form this test does not read"
    characters = {chr(code) for first, last in parts for code in range(int(first, 16), int(last or first, 16) + 1)}
    assert characters == set(security_helpers._INVISIBLE_UNICODE)

def test_names_that_say_secret_are_secret() -> None:
    """The shield's words and the extension (pat, cookie, oauth, bearer, key) all mark a name as secret."""
    for name in ("GITHUB_TOKEN", "MY_API_KEY", "DB_PASSWORD", "AWS_SECRET_ACCESS_KEY", "GH_PAT", "SESSION_COOKIE",
                 "CLAUDE_CODE_OAUTH_TOKEN", "BEARER_VALUE", "STRIPE_KEY", "AZURE_STORAGE_KEY", "apiKey", "x-api-key"):
        assert secret_names.is_secret_env_name(name), name


def test_names_about_a_secret_or_unrelated_are_not_secret() -> None:
    """A variable that names a file, id, url or count of a secret, or has nothing to do with one, is not secret."""
    for name in ("PATH", "HOME", "SESSION_ID", "TOKEN_FILE", "API_KEY_PATH", "GH_PAT_FILE", "OAUTH_URL", "TOKENIZERS_PARALLELISM",
                 "MAX_TOKENS", "KEYBOARD_LAYOUT", "SHELL"):
        assert not secret_names.is_secret_env_name(name), name
