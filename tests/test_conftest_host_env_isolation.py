"""tests/conftest.py must scrub host CLAUDE_PLUGIN_OPTION_* vars before any test runs (TRDD-90LAMQ8B)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent


# Set only in the nested run below: it turns the probe on and names the host value to look for.
_PROBE_ENV = "JANITOR_TEST_HOST_ENV_PROBE"
_LEAKED_NAME = "CLAUDE_PLUGIN_OPTION_HEARTBEAT_SELF_BUDGET"


def test_probe_host_plugin_option_is_absent_inside_a_test() -> None:
    """The nested half of the check: inside a test body the host value must already be gone."""
    if os.environ.get(_PROBE_ENV) != "1":
        return  # a plain suite run: nothing to probe
    assert _LEAKED_NAME not in os.environ, "conftest let a host CLAUDE_PLUGIN_OPTION_* reach a test body"


def test_host_plugin_option_env_does_not_leak_into_a_test_run() -> None:
    """A host CLAUDE_PLUGIN_OPTION_* value must not reach a test body.

    TRDD-90LAMQ8B: the host Claude Code session carries CLAUDE_PLUGIN_OPTION_* from the `env` block
    of ~/.claude/settings.json, and `state.plugin_option` lets an env var win over the code default,
    so tests that assume a default failed on the owner's machine and passed on CI. This runs a real
    nested pytest with a host value present, against the probe above, which passes only while
    conftest drops the value before the test body runs. The nested run is a real child process,
    not a mock, because the leak lives in process-start environment handling.

    WHY a probe of its own (TRDD-5AFVXQKS): this used to target an idle-clear test that the
    compaction removal deleted, so the nested run collected nothing and exited 5; a probe in this
    file cannot be removed out from under the check.
    """
    env = dict(os.environ)
    env[_LEAKED_NAME] = "1000"
    env[_PROBE_ENV] = "1"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_conftest_host_env_isolation.py",
            "-k",
            "test_probe_host_plugin_option_is_absent_inside_a_test",
            "-p",
            "no:cacheprovider",
            "-q",
        ],
        cwd=_PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        # A hung child must fail this test, not hang the suite (host load reaches 40-130).
        timeout=600,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout, result.stdout


# Made-up names and values only. The probes compare booleans: pytest would print the whole environment
# from a failed `name not in os.environ`, which is the leak TRDD-ROG60LFB is about.
_MADE_UP_SECRET = "JANITOR_TEST_MADE_UP_API_KEY"
_KEPT_NAMES = ("JANITOR_TEST_GH_TOKEN", "GIT_CONFIG_KEY_0")


def test_probe_secret_variable_is_absent_inside_a_test_and_its_child() -> None:
    """The nested half: neither the test body nor a process it starts may see the secret."""
    if os.environ.get(_PROBE_ENV) != "1":
        return  # a plain suite run: nothing to probe
    present = _MADE_UP_SECRET in os.environ
    assert not present, "conftest let a secret variable reach a test body"
    child = subprocess.run(
        [sys.executable, "-c", f"import os; print({_MADE_UP_SECRET!r} in os.environ)"],
        capture_output=True,
        text=True,
        check=True,
        timeout=600,
    )
    assert child.stdout.strip() == "False", "conftest let a secret variable reach a child process"


def test_probe_kept_names_are_present_inside_a_test() -> None:
    """The nested half: the two names conftest keeps on purpose are still there."""
    if os.environ.get(_PROBE_ENV) != "1":
        return  # a plain suite run: nothing to probe
    missing = [name for name in _KEPT_NAMES if name not in os.environ]
    assert not missing, f"conftest dropped a name it must keep: {missing}"


def _run_probe(probe: str, host_names: tuple[str, ...]) -> None:
    """Run one probe in a nested pytest that starts with `host_names` set, as a real host would."""
    # A value the host already has wins: a made-up GIT_CONFIG_KEY_0 over a real one would break git in the run.
    env = {**dict.fromkeys(host_names, "made-up"), **os.environ}
    env[_PROBE_ENV] = "1"
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_conftest_host_env_isolation.py", "-k", probe, "-p", "no:cacheprovider", "-q"],
        cwd=_PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=600,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout, result.stdout


def test_host_secret_variable_does_not_reach_a_test_or_its_child() -> None:
    """TRDD-ROG60LFB: a secret set before pytest starts is gone in the test and in its child process."""
    _run_probe("test_probe_secret_variable_is_absent_inside_a_test_and_its_child", (_MADE_UP_SECRET,))


def test_names_the_scrub_must_keep_survive_it() -> None:
    """TRDD-ROG60LFB: CI's test token and git's GIT_CONFIG_KEY_<n> are secret-like names that stay."""
    _run_probe("test_probe_kept_names_are_present_inside_a_test", _KEPT_NAMES)
