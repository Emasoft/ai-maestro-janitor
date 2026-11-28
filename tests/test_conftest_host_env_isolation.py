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
