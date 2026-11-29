"""Tests for the report-path/set-report bash block in janitor-memory-subconscious-agent.md.

Extracts the exact fenced ```bash block (the one calling report-path) from the agent
markdown, patches in a real header + PASS=repair, and runs it against a stub
memory_dispatch_claim.py to prove the read-back/retry/fallback/FATAL-guard logic behaves
as documented, without needing the real claim machinery.
"""

import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest
from exe_path import exe

REPO_ROOT = Path(__file__).resolve().parent.parent
AGENT_MD = REPO_ROOT / "agents" / "janitor-memory-subconscious-agent.md"

sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "scripts" / "lib"))

import memory_dispatch_claim as mdc  # noqa: E402

# A dispatch id of the shape the scheduler mints and `_valid_dispatch_id` accepts: <epoch digits>-<8 hex>.
GOOD_ID = "1000000-abcd1234"
ID_PLACEHOLDER = "REPLACE-WITH-CLAIM_ID"

HEADER_LINES = (
    "# repair pass — LOCAL scope\n"
    f"Claim: dispatch_id={GOOD_ID}, scope=LOCAL, root=/x"
)

PLACEHOLDER = "<PASTE THE TWO HEADER LINES YOUR CLAIM STEP PRINTED, VERBATIM, IN PLACE OF THIS LINE>"

STUB = '''#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
import os
import sys


def main() -> int:
    args = sys.argv[1:]
    mode = os.environ.get("STUB_MODE", "ok")
    if not args:
        return 1
    cmd, rest = args[0], args[1:]
    with open(os.path.join(os.environ["STUB_LOG_DIR"], "stub.log"), "a") as fh:
        fh.write(" ".join(args) + "\\n")
    if cmd == "report-path":
        if mode == "none" or "--dispatch-id" not in rest:
            return 1
        idx = rest.index("--state-dir") + 1
        state_dir = rest[idx]
        print(os.path.join(state_dir, "report.md"))
        return 0
    if cmd == "set-report":
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
'''


def _extract_block() -> str:
    """Pull the exact fenced bash block (the one calling report-path) out of the agent md."""
    text = AGENT_MD.read_text()
    for match in re.finditer(r"```bash\n(.*?)\n```", text, re.DOTALL):
        if "report-path" in match.group(1):
            return match.group(1)
    raise AssertionError("report-path bash block not found in agent markdown")


def _run(
    tmp_path: Path, *, stub_mode: str, precreate: bool, fill_placeholder: bool, dispatch_id: str | None = GOOD_ID
) -> subprocess.CompletedProcess:
    block = _extract_block()
    if fill_placeholder:
        block = block.replace(PLACEHOLDER, HEADER_LINES)
    if dispatch_id is not None:
        assert ID_PLACEHOLDER in block
        block = block.replace(ID_PLACEHOLDER, dispatch_id, 1)
    block = block.replace("PASS=consolidate", "PASS=repair", 1)

    state_dir = tmp_path / ".janitor" / "state"
    state_dir.mkdir(parents=True)
    reports_dir = tmp_path / "reports_dev" / "janitor-memory-subconscious-agent"
    reports_dir.mkdir(parents=True)

    plugin_root = tmp_path / "plugin"
    (plugin_root / "scripts").mkdir(parents=True)
    stub_path = plugin_root / "scripts" / "memory_dispatch_claim.py"
    stub_path.write_text(STUB)
    stub_path.chmod(stub_path.stat().st_mode | stat.S_IEXEC)

    if precreate:
        (state_dir / "report.md").write_text(HEADER_LINES)

    script_path = tmp_path / "block.sh"
    script_path.write_text(block)
    env = dict(os.environ)
    env["CLAUDE_PROJECT_DIR"] = str(tmp_path)
    env["STATE_DIR"] = str(state_dir)
    env["CLAUDE_PLUGIN_ROOT"] = str(plugin_root)
    env["STUB_MODE"] = stub_mode
    env["STUB_LOG_DIR"] = str(tmp_path)

    return subprocess.run(
        [exe("bash"), "-e", str(script_path)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_report_path_ok_reads_back_precreated_report(tmp_path):
    """report-path by id succeeds first try: one report file, exactly one report-path call, one set-report call."""
    result = _run(tmp_path, stub_mode="ok", precreate=True, fill_placeholder=True)
    assert result.returncode == 0, result.stderr
    report = tmp_path / ".janitor" / "state" / "report.md"
    assert report.is_file()
    log = (tmp_path / "stub.log").read_text()
    assert log.count("report-path ") == 1
    assert log.count("set-report") == 1
    assert str(report) in log


def test_report_path_and_set_report_are_called_by_id_without_chore(tmp_path):
    """The id is authoritative (TRDD-GX5169YH): report-path and set-report both carry --dispatch-id, report-path no --chore."""
    result = _run(tmp_path, stub_mode="ok", precreate=True, fill_placeholder=True)
    assert result.returncode == 0, result.stderr
    calls = (tmp_path / "stub.log").read_text().splitlines()
    report_path_calls = [c for c in calls if c.startswith("report-path ")]
    set_report_calls = [c for c in calls if c.startswith("set-report ")]
    assert len(report_path_calls) == 1 and len(set_report_calls) == 1
    assert f"--dispatch-id {GOOD_ID}" in report_path_calls[0]
    assert "--chore" not in report_path_calls[0]
    assert f"--dispatch-id {GOOD_ID}" in set_report_calls[0]


def test_none_falls_back_to_created_file(tmp_path):
    """The read-back fails: the fallback creates exactly one report with the pasted header."""
    result = _run(tmp_path, stub_mode="none", precreate=False, fill_placeholder=True)
    assert result.returncode == 0, result.stderr
    reports_dir = tmp_path / "reports_dev" / "janitor-memory-subconscious-agent"
    created = list(reports_dir.glob("*.md"))
    assert len(created) == 1
    content = created[0].read_text()
    assert "dispatch_id=1000000-abcd1234" in content
    log = (tmp_path / "stub.log").read_text()
    assert log.count("set-report") == 1
    assert str(created[0]) in log


def test_none_with_unfilled_placeholder_fails_fatal(tmp_path):
    """An unfilled placeholder trips the FATAL guard: non-zero exit, FATAL on stderr."""
    result = _run(tmp_path, stub_mode="none", precreate=False, fill_placeholder=False)
    assert result.returncode != 0
    assert "FATAL" in result.stderr


def test_an_unedited_replace_id_trips_the_guard_before_any_check_in(tmp_path):
    """DISPATCH_ID left at its REPLACE- placeholder: exit 1, FATAL line, the claim script is never called."""
    result = _run(tmp_path, stub_mode="ok", precreate=True, fill_placeholder=True, dispatch_id=None)
    assert result.returncode == 1
    assert "FATAL: set DISPATCH_ID" in result.stderr
    assert not (tmp_path / "stub.log").exists()


@pytest.mark.parametrize(
    "bad_id",
    [
        "", "typo", "1764374400-ABCD1234", "1764374400-abcd123", "1764374400-abcd12345", "../1764374400-abcd1234",
        "1764374400_abcd1234", "1x-abcdef01", "1abc-abcd1234", "1-x-abcd1234", "1/../x-abcd1234",
    ],
)
def test_a_malformed_id_trips_the_guard_before_any_check_in(tmp_path, bad_id):
    """An id that is not <epoch digits>-<8 hex>: exit 1, FATAL line, the claim script is never called."""
    assert not mdc._valid_dispatch_id(bad_id)
    result = _run(tmp_path, stub_mode="ok", precreate=True, fill_placeholder=True, dispatch_id=bad_id)
    assert result.returncode == 1, result.stderr
    assert "FATAL: set DISPATCH_ID" in result.stderr
    assert not (tmp_path / "stub.log").exists()


def test_the_well_formed_test_id_is_accepted_by_the_claim_script_itself():
    assert mdc._valid_dispatch_id(GOOD_ID)
