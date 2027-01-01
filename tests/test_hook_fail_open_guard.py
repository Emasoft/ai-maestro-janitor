"""The hook wrapper must fail OPEN when the plugin tree is missing (janitor#281).

THE INCIDENT THIS EXISTS FOR (measured 2026-08-20). `uv run --script --quiet <MISSING>`
exits **2**, and for a PreToolUse hook exit 2 is not "the command failed" — it is the
BLOCKING code that DENIES the tool call. Any other non-zero exit is merely logged.

A plugin update / `/reload-plugins --force` empties the ACTIVE version directory in place
while refetching. In that window every command in hooks.json points at a path that no
longer exists, so all six PreToolUse hooks exit 2 together and every Bash/Edit call in
every live session is denied until the refetch lands (~15 min of a stalled session). The
non-atomic refetch is upstream's; converting a transient absence into a lockout was ours.

These tests run the REAL wrapper with a REAL shell — the whole behaviour under test is an
exit code produced by a shell script, so there is nothing meaningful to mock.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from exe_path import exe

pytestmark = pytest.mark.real_subprocess("sh", "bash", "uv", "python3", "git")

_ROOT = Path(__file__).resolve().parents[1]
_WRAPPER = _ROOT / "hooks" / "hook-run.sh"
_HOOKS_JSON = _ROOT / "hooks" / "hooks.json"

# Exit 2 is the ONLY blocking code. The tests below are all really about "is it 2 or not".
_BLOCKING = 2


def _run(*args: str) -> int:
    return subprocess.run([exe("bash"), str(_WRAPPER), *args], capture_output=True,
                          text=True, timeout=60).returncode


def test_a_missing_hook_script_does_not_block_the_tool_call() -> None:
    """The core guarantee: script absent -> exit 0, so the tool call proceeds."""
    assert _run("/nonexistent/definitely/not/here.py") == 0


def test_a_missing_hook_script_is_not_the_blocking_code() -> None:
    """Stated separately from the line above because THIS is the property that matters:
    whatever the wrapper answers for an absent script, it must never be 2."""
    assert _run("/nonexistent/definitely/not/here.py") != _BLOCKING


def test_an_empty_argument_does_not_block() -> None:
    """A malformed invocation must also fail open — never deny on our own bug."""
    assert _run("") == 0


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell semantics")
def test_only_if_starts_the_script_only_when_the_payload_holds_the_text(tmp_path: Path) -> None:
    """The filter saves a uv and a Python start per tool call; the script still gets the whole payload when it runs."""
    seen = tmp_path / "seen.txt"
    hook = tmp_path / "hook.py"
    hook.write_text(f"import sys\nopen({str(seen)!r}, 'w').write(sys.stdin.read())\nsys.exit(7)\n", encoding="utf-8")

    def run(payload: str, *args: str) -> int:
        return subprocess.run([exe("bash"), str(_WRAPPER), *args], input=payload, capture_output=True, text=True, timeout=60, check=False).returncode

    assert run('{"out": "nothing"}', "--only-if", "github.com", str(hook)) == 0
    assert not seen.exists()
    payload = '{"out": "https://github.com/o/r/issues/1"}'
    assert run(payload, "--only-if", "github.com", str(hook)) == 7
    assert seen.read_text(encoding="utf-8") == payload
    assert run("x", "--only-if") == 0, "a cut-short command line must not block"


def test_no_guard_is_filtered() -> None:
    """A guard judges every call; only a hook that acts after the fact may be skipped by its text."""
    hooks = json.loads(_HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]
    filtered = {event for event, groups in hooks.items() for g in groups for h in g["hooks"] if "--only-if" in h["command"]}
    assert filtered == {"PostToolUse"}


def test_a_present_hook_that_denies_still_denies(tmp_path: Path) -> None:
    """THE SAFETY HALF. A blanket `|| exit 0` would have fixed the lockout by breaking
    every guard; pre-bash-safety and the publish lock depend on exit 2 surviving `exec`."""
    denier = tmp_path / "denier.py"
    denier.write_text("import sys\nsys.exit(2)\n", encoding="utf-8")
    assert _run(str(denier)) == _BLOCKING


def test_a_present_hook_that_allows_returns_zero(tmp_path: Path) -> None:
    """The ordinary path is untouched by the guard."""
    ok = tmp_path / "ok.py"
    ok.write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
    assert _run(str(ok)) == 0


def test_a_missing_WRAPPER_is_also_non_blocking(tmp_path: Path) -> None:
    """The wrapper lives inside the directory that gets emptied, so it can vanish too — and
    the SHELL's answer for that is not portable.

    MEASURED 2026-08-20, and this test is why the hole was found: `sh <missing>` exits 127 on
    macOS but **2** on the Linux CI runner — the BLOCKING code. So the first version of this
    design fell into its own trap on Linux: during the very window it exists to protect, a
    vanished wrapper would have denied every tool call.

    The wrapper is therefore invoked as `bash <wrapper> <script>`. BASH is the same program
    on every platform, and answers 127 for a missing script file; `sh` is NOT one program —
    it is dash on Debian/Ubuntu and bash elsewhere, which is the whole reason the answers
    diverged. Naming the interpreter explicitly is also what the publish validator requires
    (29 MINOR findings blocked take 3 without it), so the two constraints agree here.

    A `test -f … && sh …` guard also worked, and was rejected for a different reason: it puts
    shell operators into all 29 hook commands, which the publish security gate reports as 29
    CRITICAL command-injection findings (measured — it blocked the v3.3.23 release). A single
    direct invocation has no operators.
    """
    missing = tmp_path / "gone.sh"
    rc = subprocess.run([exe("bash"), str(missing), "x"],
                        capture_output=True, text=True, timeout=60).returncode
    assert rc != _BLOCKING, "a vanished wrapper must never produce the blocking code"
    assert rc == 127, f"expected POSIX command-not-found, got {rc}"


def test_the_shipped_commands_carry_no_shell_operators() -> None:
    """No `&&`, `||` or `;` in a hook command.

    Two independent reasons, both measured: the publish security gate flags a shell compound
    as CRITICAL command injection (29 findings, one per command, blocking the release), and a
    compound is harder to reason about at exactly the moment — a half-present plugin dir —
    when the exit code has to be exactly right.
    """
    cmds = [h["command"]
            for entries in json.loads(_HOOKS_JSON.read_text(encoding="utf-8"))["hooks"].values()
            for e in entries for h in e.get("hooks", [])]
    bad = [c for c in cmds if any(op in c for op in ("&&", "||", ";"))]
    assert not bad, f"hook commands must be a single invocation, got operators in: {bad}"


def test_the_wrapper_ships_executable() -> None:
    """The direct-invocation form REQUIRES the exec bit — without it the shell reports
    'permission denied' (126), and while 126 is still non-blocking, every hook would silently
    stop running. Checked against git's recorded mode, not the working copy's, because that
    is what a cloner and the published package actually receive."""
    mode = subprocess.run([exe("git"), "ls-files", "-s", "hooks/hook-run.sh"],
                          cwd=str(_ROOT), capture_output=True, text=True, timeout=60).stdout
    assert mode.startswith("100755"), f"hooks/hook-run.sh is not tracked as executable: {mode!r}"


def test_every_hooks_json_command_goes_through_the_wrapper() -> None:
    """A hook wired straight to `uv run` is a hole in exactly the window this closes, so the
    invariant is checked over the shipped config rather than trusted to review."""
    cmds = [h["command"]
            for entries in json.loads(_HOOKS_JSON.read_text(encoding="utf-8"))["hooks"].values()
            for e in entries for h in e.get("hooks", [])]
    assert cmds, "hooks.json declares no commands — the config is not being read correctly"
    unguarded = [c for c in cmds if not c.startswith("bash ") or "hooks/hook-run.sh " not in c]
    assert not unguarded, f"these hook commands bypass the fail-open wrapper: {unguarded}"


def test_the_wrapper_is_shipped_and_executable() -> None:
    """A hooks.json pointing at a wrapper the package does not ship would break every hook."""
    assert _WRAPPER.is_file(), "hooks/hook-run.sh is not shipped"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell semantics")
def test_wrapper_preserves_an_arbitrary_nonzero_exit(tmp_path: Path) -> None:
    """Non-2 failures must pass through unchanged: they are informative and non-blocking,
    and swallowing them would hide real hook crashes."""
    boom = tmp_path / "boom.py"
    boom.write_text("import sys\nsys.exit(7)\n", encoding="utf-8")
    assert _run(str(boom)) == 7


def _run_with_fake_uv(
    tmp_path: Path, fail_times: int, event: str = "UserPromptSubmit",
    err: str = "error: Interrupted system call (os error 4)", key: str = "hook_event_name",
) -> tuple[subprocess.CompletedProcess[str], int, str]:
    """Run the wrapper with a FAKE uv (not the real one) that exits 2 with `err` on stderr
    `fail_times` times, then echoes its stdin to stdout. The hook payload names `event`.
    Returns the result, the number of uv launches and the payload sent."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    count = tmp_path / "count"
    fake = bindir / "uv"
    fake.write_text(
        "#!/bin/sh\n"
        f"n=$(cat {count} 2>/dev/null || echo 0); n=$((n + 1)); echo $n > {count}\n"
        f"if [ $n -le {fail_times} ]; then\n"
        f"  echo \"{err}\" >&2; exit 2\n"
        "fi\n"
        "cat\n",
        encoding="utf-8")
    fake.chmod(0o755)
    hook = tmp_path / "hook.py"
    hook.write_text("pass\n", encoding="utf-8")
    env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"}
    payload = json.dumps({key: event})
    res = subprocess.run([exe("bash"), str(_WRAPPER), str(hook)], input=payload, env=env,
                         capture_output=True, text=True, timeout=60)
    return res, int(count.read_text(encoding="utf-8").strip()), payload


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell semantics")
def test_uv_eintr_is_retried_and_the_payload_replayed(tmp_path: Path) -> None:
    """janitor#449: a transient uv `os error 4` (exit 2) must be retried with the SAME stdin,
    not turned into a denial that drops the prompt."""
    res, launches, payload = _run_with_fake_uv(tmp_path, fail_times=2)
    assert (res.returncode, res.stdout, launches) == (0, payload, 3)


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell semantics")
def test_a_persistent_uv_eintr_fails_open_for_user_prompt_submit(tmp_path: Path) -> None:
    """janitor#449: if uv keeps failing with EINTR on a UserPromptSubmit the wrapper answers 0
    after 3 launches, so the prompt is not dropped."""
    res, launches, _ = _run_with_fake_uv(tmp_path, fail_times=99)
    assert (res.returncode, launches) == (0, 3)
    assert "os error 4" in res.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell semantics")
def test_a_persistent_uv_eintr_keeps_blocking_for_pretooluse(tmp_path: Path) -> None:
    """A failing safety guard (PreToolUse) is never skipped: exit 2 after 3 launches."""
    res, launches, _ = _run_with_fake_uv(tmp_path, fail_times=99, event="PreToolUse")
    assert (res.returncode, launches) == (2, 3)
    assert "os error 4" in res.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell semantics")
def test_another_uv_exit_2_error_is_not_retried(tmp_path: Path) -> None:
    """Only EINTR is retried: exit 2 with `os error 48` passes through after one launch."""
    res, launches, _ = _run_with_fake_uv(
        tmp_path, fail_times=99, err="error: Address already in use (os error 48)")
    assert (res.returncode, launches) == (2, 1)


def _run_in_stuck_folder(
    tmp_path: Path, *, project_dir: bool, after: str = "cat\n",
) -> tuple[subprocess.CompletedProcess[str], int, str, str]:
    """Run the wrapper from a folder where a FAKE uv always fails with EINTR; anywhere else the fake runs `after`.
    Returns the result, the number of uv launches, the payload sent and JANITOR_HOOK_FROM_ROOT as the fake saw it."""
    stuck, bindir, count, seen = (tmp_path / n for n in ("stuck", "bin", "count", "seen"))
    stuck.mkdir()
    bindir.mkdir()
    fake = bindir / "uv"
    fake.write_text(
        "#!/bin/sh\n"
        f'echo x >>"{count}"\n'
        f'if [ "$(pwd -P)" = "{stuck.resolve()}" ]; then\n'
        '  echo "error: Interrupted system call (os error 4)" >&2; exit 2\n'
        "fi\n"
        f'printf %s "${{JANITOR_HOOK_FROM_ROOT:-}}" >"{seen}"\n'
        f"{after}",
        encoding="utf-8")
    fake.chmod(0o755)
    hook = tmp_path / "hook.py"
    hook.write_text("pass\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR", "JANITOR_HOOK_FROM_ROOT")}
    env["PATH"] = f"{bindir}{os.pathsep}{env['PATH']}"
    if project_dir:
        env["CLAUDE_PROJECT_DIR"] = str(stuck)
    payload = json.dumps({"hook_event_name": "PreToolUse"})
    res = subprocess.run([exe("bash"), str(_WRAPPER), str(hook)], input=payload, env=env, cwd=str(stuck),
                         capture_output=True, text=True, timeout=60, check=False)
    flag = seen.read_text(encoding="utf-8") if seen.exists() else ""
    return res, len(count.read_text(encoding="utf-8").split()), payload, flag


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell semantics")
def test_an_eintr_retry_leaves_the_folder_that_cannot_be_read(tmp_path: Path) -> None:
    """janitor#449: getcwd of the project folder is what fails, so the retry starts from / and tells the script."""
    res, launches, payload, flag = _run_in_stuck_folder(tmp_path, project_dir=True)
    assert (res.returncode, res.stdout, launches, flag) == (0, payload, 2, "1")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell semantics")
def test_an_eintr_retry_stays_put_without_a_project_dir(tmp_path: Path) -> None:
    """Without CLAUDE_PROJECT_DIR the hooks read the process folder, so it must not become /."""
    res, launches, _, _ = _run_in_stuck_folder(tmp_path, project_dir=False)
    assert (res.returncode, launches) == (2, 3)
    assert "Nothing was checked" in res.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell semantics")
def test_a_real_deny_after_the_retry_from_root_survives(tmp_path: Path) -> None:
    """The retry must hand on the guard's own refusal, not the launch error."""
    res, launches, _, _ = _run_in_stuck_folder(tmp_path, project_dir=True, after='echo "denied by the guard" >&2; exit 2\n')
    assert (res.returncode, launches) == (2, 2)
    assert res.stderr == "denied by the guard\n"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell semantics")
def test_a_blocked_pretooluse_says_that_nothing_was_checked(tmp_path: Path) -> None:
    """The bare uv error reads like a denial; the message says it is not one and what to do."""
    res, _, _ = _run_with_fake_uv(tmp_path, fail_times=99, event="PreToolUse")
    assert res.returncode == 2
    assert "os error 4" in res.stderr
    assert "not a decision about your call" in res.stderr
    assert "Wait a few minutes and retry the same call" in res.stderr
    assert ("macOS shows an open dialog" in res.stderr) == (sys.platform == "darwin"), "a cause a user can clear, on a Mac only"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell semantics")
@pytest.mark.parametrize("event", ["Stop", "SubagentStop", "ConfigChange"])
def test_a_persistent_uv_eintr_fails_open_outside_pretooluse(tmp_path: Path, event: str) -> None:
    """Exit 2 on these forces Claude to continue or blocks a config change, for as long as the fault lasts."""
    res, launches, _ = _run_with_fake_uv(tmp_path, fail_times=99, event=event)
    assert (res.returncode, launches) == (0, 3)
    assert "os error 4" in res.stderr


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell semantics")
def test_a_persistent_uv_eintr_blocks_a_payload_that_names_no_event(tmp_path: Path) -> None:
    """An unknown call may be a guarded one, so it stays blocked."""
    res, _, _ = _run_with_fake_uv(tmp_path, fail_times=99, event="PreToolUse", key="other")
    assert res.returncode == 2
