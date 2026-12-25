#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""run_secret_shield_tests — run a hooks/ mod's tests (secret-shield by default, or liveness with
`--mod liveness`) through `claude plugin test` (TRDD-3GP0D06D, TRDD-KADV0ZO6).

WHY THIS EXISTS. hooks/<mod>/tests are run by the mods test kit (`claude-code/testing`),
which only the `claude` binary provides. Nothing in publish.py or CI ran them, so a release could
ship a mod that fails its own tests. The script keeps its secret-shield name: it was written for that
mod, and publish.py and the tests name it.

HOW. `claude plugin test <dir>` refuses a bare mod directory ("no hooks module to load; there is no
hooks/hooks.json naming one in "modules""), and a minimal plugin.json fails two userConfig tests. So
the mod is assembled in a fresh temp dir: the repo's full .claude-plugin/plugin.json, a
hooks/hooks.json holding ONLY {"modules": ["./<mod>/register.ts"]}, and a copy of the mod.
The repo's own hooks/hooks.json, which loads hooks/janitor-mods.ts, is never read or written here
(`--mod janitor-mods` assembles that entry). The run is pointed at the temp
dir, never at the repo root: _corpus_dev/ holds untrusted *.test.ts that a root discovery would run.

Exit 0: the run passed, reported at least the mod's floor of passing tests, and every test file of the copy appeared in its output. Exit 1: anything else, with
one `run_secret_shield_tests: FAIL:` line on stderr (the run's own output follows when it ran).

One exception (TRDD-Z41A13XV): when every failure of a run is a timing test, the failed tests are run once more under
plain bun, which can count CPU time, with the same limits, and the run passes only if every one of them passes there.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
_PLUGIN_JSON = _REPO / ".claude-plugin" / "plugin.json"
_DEFAULT_MOD = "secret-shield"
_DEFAULT_TIMEOUT_SEC = 300

# Floor of passing tests per mod, measured 2026-11-14: secret-shield 841 passing across 4 files (suite
# wall time ~5 s), liveness 15 passing in 1 file (~0.3 s). WHY a floor at all:
# `claude plugin test` exits 1 when it finds NO test file (measured), so an empty assembly is already
# caught, and the per-file check catches a file of the assembly that the run did not execute. What
# neither sees is a test file REMOVED from the repo (the assembly is built from what is left) or tests
# silently not collected inside a file: both still exit 0 with fewer passes. secret-shield 800 catches a
# large loss (~40+ tests); a single small file removed from the repo can still pass. liveness 15 is its
# exact count (one file, so any removed or uncollected test is caught); a removed liveness test must
# lower it in the same commit. janitor-agent 42 is its exact count too (one file,
# TRDD-3092LQ5N). Lower a floor in the same commit that removes tests, never to make a red run
# green.
# nudge 51 is its exact count (one file, hooks/nudge/tests/nudge.test.ts, measured 2026-12-25 on
# Claude Code 2.1.354, TRDD-GOLIQHY3); a removed nudge test must lower it in the same commit.
# harness-command 29 is its exact count (one file, hooks/harness-command/tests/harness-command.test.ts,
# measured 2026-12-22 on Claude Code 2.1.354, TRDD-O6ZCSAK6); a removed test must lower it in the same commit.
# janitor-mods 71, guards 83, turns 297, sessions 88 and worktrees 27 are exact counts too (hooks/tests, hooks/sessions/tests
# and hooks/worktrees/tests, measured 2026-12-25 on Claude Code 2.1.354, TRDD-WUIN2IGF, TRDD-WC4CCTLO); a removed test must lower its count in the same commit.
_MIN_PASSED = {
    "secret-shield": 800, "liveness": 15, "janitor-agent": 42, "nudge": 51, "harness-command": 29,
    "guards": 83, "turns": 297, "sessions": 88, "worktrees": 27, "janitor-mods": 71,
}

# hooks/janitor-mods.ts is one file that loads six groups, not a hooks/<mod> folder (TRDD-O6ZCSAK6, TRDD-WUIN2IGF, TRDD-WC4CCTLO).
# Its run assembles that file, the six groups it may import and its own test of hooks/tests, and nothing else of
# hooks/: an import that reaches another mod then fails to load here too.
# WHY the tests of the groups are left out of it: those of nudge and harness-command simulate minutes of clock second by
# second, and in the one run with both ticking, 7 of the 33 nudge tests hit the 5 s per-test limit of the kit
# (2026-12-22). The cause was not measured: a loaded host is likely, a real slowdown from two mods is not ruled out.
# Those of guards, turns and sessions check every file and program of one group, and in the entry another group writes
# beside it. All run against their own register.ts, under their own names above.
_ENTRY_MOD = "janitor-mods"
_ENTRY_MODS = ("nudge", "harness-command", "guards", "turns", "sessions", "worktrees")
# The groups --with-mod-tests runs once more through the entry.
_RERUN_IN_ENTRY = ("nudge", "harness-command")
# The groups that a plain `--mod janitor-mods` tests first, each against its own register.ts.
# WHY here and not three more names in publish.py's _MOD_TESTS: the commit gate refuses every edit of publish.py, because
# UBS cannot finish its header_injection check on that file and a partial scan blocks. So the release asks for the entry
# and gets the groups that only the entry loads.
_TESTED_WITH_ENTRY = ("guards", "turns", "sessions", "worktrees")
# Groups whose tests are hooks/tests/<group>*, not hooks/<group>/tests.
_TESTS_IN_SHARED_FOLDER = ("guards", "turns")
# Groups compared with what their Python hooks answered: tests/fixtures/mod-parity/<group>.
_RECORDED_MODS = ("guards", "turns", "sessions")

_PASS_RE = re.compile(r"^\s*(\d+) pass\s*$", re.MULTILINE)
_FAIL_RE = re.compile(r"^\s*(\d+) fail\s*$", re.MULTILINE)
# A load or module error is reported beside the counts, not as a failed test.
_ERROR_RE = re.compile(r"^\s*\d+ errors?\s*$", re.MULTILINE)
_HEADER_RE = re.compile(r"^(\S+\.test\.tsx?):\s*$")
_RESULT_RE = re.compile(r"^\((pass|fail)\) (.*?)(?: \[[\d.]+ms\])?\s*$")

# The names of the tests that assert a duration or a growth ratio (TRDD-Z41A13XV).
# WHY they get a second chance and no other test does: the test runtime has no CPU clock, so they measure wall time. On
# 2026-12-22 three releases were blocked by 2 to 4 of them, with every other test passing, and in that runtime the cost
# per KB of the linear card scan read 23 times higher at 2 MB than at 64 KB. WHY this does not weaken them: the second
# run keeps the same tests, sizes and limits and only counts CPU time, so a scan that is really quadratic fails it too.
_TIMING_NAME_RE = re.compile(
    r"takes under \d+|less than \d+ times as long|the time at most triples|under \d+ (?:ms|s|second)\b|under a second"
    r"|well under the (?:10 s )?hook limit|growth is linear|the time is linear|the same growth followed by"
)
# The second run must end this long after the first one started: publish.py kills this script at _MOD_TESTS_TIMEOUT_SEC (360 s),
# and this script's own failure line must win that race. No time left means no second run, so the run stays failed.
_TIMING_DEADLINE_SEC = 345
# Lets plain bun run a pure test file of the mod: the kit takes test(name, { timeoutMs }, fn), bun takes test(name, fn, timeoutMs).
_BUN_KIT_PACKAGE = '{"name": "claude-code", "type": "module", "exports": {"./testing": "./testing.ts"}}\n'
_BUN_KIT = """import { describe, expect, test as bunTest } from "bun:test"
type Body = () => void
export const test = (name: string, a: { timeoutMs?: number } | Body, b?: Body): void =>
  typeof a === "function" ? bunTest(name, a) : bunTest(name, b as Body, a.timeoutMs)
export { describe, expect }
"""


def _fail(message: str, output: str = "") -> int:
    print(f"run_secret_shield_tests: FAIL: {message}", file=sys.stderr)
    if output:
        print(output, file=sys.stderr)
    return 1


def _unreported_test_files(expected: list[str], output: str) -> list[str]:
    """Return the expected test files (paths relative to the assembly root) with no `<path>:` header line in `output`."""
    return [rel for rel in expected if re.search(rf"^{re.escape(rel)}:\s*$", output, re.MULTILINE) is None]


def _output_summary(output: str, tail_lines: int = 20) -> str:
    """Byte length, line count and last `tail_lines` lines of `output`, for a run whose output cannot be parsed."""
    # WHY (TRDD-LAUPB305): on 2026-11-14 a run exited 0 with output cut mid-line and no count lines. `_fail` prints
    # the whole output, ~500 lines, so where it stopped is buried; the length, line count and tail printed first
    # show at once whether the output was cut and where. Bytes are of the decoded text re-encoded as UTF-8, because
    # the run is read with errors="replace".
    lines = output.splitlines()
    tail = "\n".join(lines[-tail_lines:])  # splitlines: no phantom empty last line when the output ends with a newline
    return f"output: {len(output.encode('utf-8'))} bytes, {output.count(chr(10))} newlines, ends with a newline: {output.endswith(chr(10))}; last {min(tail_lines, len(lines))} lines:\n{tail}\n--- full output follows ---"

_GROUP_POLL_SEC = 0.05


@dataclass(frozen=True)
class CapturedRun:
    """Outcome of run_captured_in_own_session. `returncode` is the direct child's exit code: negative if the child itself was killed, but when the timeout or abort fires after the child already exited (the group-wait phase) it is the child's real exit code, often 0. Callers must check `timed_out`/`aborted` first."""

    returncode: int
    output: str
    timed_out: bool
    aborted: bool


def _group_alive(pgid: int) -> bool:
    # PermissionError counts as gone, like ProcessLookupError: killpg(pgid, 0) raises EPERM when it may signal no member of the group:
    # either only zombies remain (inferred for macOS, not measured here) or only members owned by another user remain. Both are
    # treated as gone; for the second case that would end the wait while an other-uid descendant could still write, accepted
    # because `claude plugin test` starts no setuid descendants.
    try:
        os.killpg(pgid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def run_captured_in_own_session(cmd: list[str], cwd: Path, timeout: float, should_abort: Callable[[], bool] | None = None, poll_s: float = 0.5) -> CapturedRun:
    """Run `cmd` in a session of its own with stdout+stderr captured in a REGULAR FILE; kill the whole group on timeout, abort or interrupt."""
    # WHY a regular file and never a pipe (TRDD-LAUPB305, measured 2026-11-14): `claude plugin test` is bun-based and writes a
    # regular file synchronously but a pipe asynchronously, and it exits with its pipe writes still pending, so everything past
    # the pipe capacity (~64 KiB) is lost with exit code 0. That is an upstream defect of claude, not a reader bug: 5 of 320
    # pipe-captured runs were cut, every one 65500 bytes into the 116 KB patterns.test.ts block (offset 77931 = 12431 + 65500),
    # ending mid-line; 0 of 180 file-captured runs were cut. A node/bun script doing one 200 KB write then process.exit(0) loses
    # its tail through a pipe in 50 of 50 runs and never through a regular file. A regular file is the capture such a producer
    # writes completely, so there is no pipe fallback.
    # WHY the output is read only once no process is left in the child's group: a child of claude (a per-test-file runner)
    # may still write to the inherited fd after claude itself has exited, so the child's exit is not the end of the output.
    # The group id equals the child pid (start_new_session). A descendant that moves to another process group would escape this
    # wait (unlikely for `claude plugin test`). The only bound is `timeout`; reaching it is the timeout failure path. A descendant
    # that stays in the group after letting go of the output fd (e.g. a leaked background process) now makes the run end as a
    # timeout, where the old pipe reader would have returned (a descendant that keeps the fd blocked both readers alike). After
    # proc.wait reaps the child its pid is free: if the group empties and an unrelated session leader reuses that pid within one
    # poll, the wait and the timeout kill would target that unrelated group; accepted as a narrow race (pid reuse inside 50 ms),
    # not guarded.
    # WHY a session of its own: killing only the direct child on timeout would orphan its descendants (same pattern as publish.run_pytest_in_own_session).
    deadline = time.monotonic() + timeout
    timed_out = aborted = False

    def interrupted() -> bool:
        nonlocal timed_out, aborted
        aborted = should_abort is not None and should_abort()
        timed_out = not aborted and time.monotonic() > deadline
        return aborted or timed_out

    def kill_group(pgid: int) -> None:
        # WHY suppress both: the group may already be gone (child exited just before the signal), or killpg may raise EPERM: the group
        # holds only zombies (macOS, inferred) or only members of another uid, which then survive the kill unreported. An unsuppressed
        # EPERM in the except-BaseException path would replace the original exception and skip proc.wait.
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pgid, signal.SIGKILL)

    with tempfile.TemporaryFile() as capture:
        proc = subprocess.Popen(cmd, cwd=str(cwd), stdout=capture, stderr=subprocess.STDOUT, start_new_session=True)
        pgid = proc.pid
        try:
            while True:
                try:
                    proc.wait(timeout=poll_s)
                    break
                except subprocess.TimeoutExpired:
                    if interrupted():
                        break
            while not (aborted or timed_out) and _group_alive(pgid):
                if interrupted():
                    break
                time.sleep(_GROUP_POLL_SEC)
            if aborted or timed_out:
                kill_group(pgid)
        except BaseException:
            # BaseException: a Ctrl-C no longer reaches a child in another session.
            kill_group(pgid)
            # WHY bounded: an unkillable (D-state) child must not hang the caller forever.
            proc.wait(timeout=30)
            raise
        # WHY bounded: an unkillable (D-state) child must not hang the caller forever.
        proc.wait(timeout=30)
        capture.seek(0)
        # Text mode with errors="replace" and universal newlines, what `text=True, errors="replace"` gave the pipe readers.
        reader = io.TextIOWrapper(capture, encoding="utf-8", errors="replace", newline=None)
        output = reader.read()
        reader.detach()
    return CapturedRun(proc.returncode, output, timed_out, aborted)


def _run_in_own_session(cmd: list[str], cwd: Path, timeout: int) -> tuple[int, str]:
    """Run `cmd`; on timeout or interrupt kill its whole process group. Returns (exit code, output)."""
    result = run_captured_in_own_session(cmd, cwd, timeout)
    if result.timed_out:
        raise subprocess.TimeoutExpired(cmd, timeout)
    return result.returncode, result.output


def assemble_plugin_dir(tmp: Path, mod: str, mod_dir: Path, with_mod_tests: bool = False) -> list[str]:
    """Assemble the temp plugin dir for `claude plugin test` in `tmp`; return the expected test files (paths relative to `tmp`)."""
    # WHY a function: the load harness planned in TRDD-OD5Z90YL (D8) reuses it, so the harness and the
    # release gate assemble the plugin identically.
    (tmp / ".claude-plugin").mkdir()
    shutil.copy2(_PLUGIN_JSON, tmp / ".claude-plugin" / "plugin.json")
    hooks = tmp / "hooks"
    hooks.mkdir()
    ignore_junk = shutil.ignore_patterns(".DS_Store")
    if mod == _ENTRY_MOD:
        entry = f"./{mod}.ts"
        shutil.copy2(mod_dir / f"{mod}.ts", hooks / f"{mod}.ts")
        for folder in _ENTRY_MODS:
            with_tests = with_mod_tests and folder in _RERUN_IN_ENTRY
            shutil.copytree(mod_dir / folder, hooks / folder, ignore=ignore_junk if with_tests else shutil.ignore_patterns(".DS_Store", "tests"))
        shared_tests = mod_dir / "tests"
    else:
        entry = f"./{mod}/register.ts"
        shutil.copytree(mod_dir, hooks / mod, ignore=ignore_junk)
        shared_tests = _REPO / "hooks" / "tests"
    if mod == _ENTRY_MOD or mod in _TESTS_IN_SHARED_FOLDER:
        (hooks / "tests").mkdir()
        for file in sorted(shared_tests.iterdir()):
            # The worlds are helpers without tests: the test of the entry runs on the one of the turns group.
            if file.name.startswith(mod) or file.name.endswith("-world.ts"):
                shutil.copy2(file, hooks / "tests" / file.name)
    if mod in _RECORDED_MODS:
        # The tests import the recording by its path from the repo root.
        recorded = Path("tests") / "fixtures" / "mod-parity" / mod
        shutil.copytree(_REPO / recorded, tmp / recorded, ignore=ignore_junk)
    (hooks / "hooks.json").write_text(f'{{"modules": ["{entry}"]}}\n', encoding="utf-8")
    # WHY computed from the copy, never a hardcoded list: a renamed or added test file is checked
    # automatically, and a stale list would fail on the first rename.
    # WHY hooks/<mod>/tests/load/*.load.ts are deliberately uncollected: `claude plugin test` runs only *.test.ts and *.test.tsx, so the ReDoS load probe stays out of the gate's count; the load harness (tests/harness/redos_load_harness.py, TRDD-OD5Z90YL) copies probe.load.ts to probe.test.ts in its own assembly.
    return sorted(f.relative_to(tmp).as_posix() for pattern in ("*.test.ts", "*.test.tsx") for f in hooks.rglob(pattern))


def _results_by_file(output: str) -> dict[str, tuple[int, list[str]]]:
    """Map each test file named in `output` to (number of results under its header, names of its failed tests)."""
    results: dict[str, tuple[int, list[str]]] = {}
    current = ""
    for line in output.splitlines():
        if header := _HEADER_RE.match(line):
            current = header.group(1)
            results.setdefault(current, (0, []))
        elif current and (result := _RESULT_RE.match(line)):
            count, failed = results[current]
            results[current] = (count + 1, [*failed, result.group(2)] if result.group(1) == "fail" else failed)
    return results


def timing_only_failures(output: str, expected: list[str], min_passed: int) -> dict[str, list[str]]:
    """Map each file to its failed timing tests; empty when `output` holds any failure that is not a timing test."""
    passed, failed = _PASS_RE.findall(output), _FAIL_RE.findall(output)
    if not passed or not failed or _ERROR_RE.search(output) or _unreported_test_files(expected, output):
        return {}
    results = _results_by_file(output)
    names = [name for _, failures in results.values() for name in failures]
    # WHY the totals must agree: a failure this parser did not see must block, never be skipped.
    if not names or len(names) != int(failed[-1]) or int(passed[-1]) + len(names) < min_passed:
        return {}
    if not all(_TIMING_NAME_RE.search(name) for name in names):
        return {}
    return {rel: failures for rel, (_, failures) in results.items() if failures}


def _pass_under_bun(mod: str, mod_dir: Path, rel: str, names: list[str], deadline: float) -> bool:
    """Run the failed tests `names` of the file `rel` once under plain bun; True when exactly those tests run and pass."""
    # WHY bun: tests/load/timing.ts measures CPU time when the runtime has process.cpuUsage. bun has it, the test runtime
    # of `claude plugin test` does not, so there a long scan is charged for every pause of a busy host (TRDD-Z41A13XV).
    bun = shutil.which("bun")
    remaining = int(deadline - time.monotonic())
    if bun is None or remaining <= 0:
        print(f"run_secret_shield_tests: {rel}: no second run: {'bun is not on PATH' if bun is None else 'no time left'}", file=sys.stderr)
        return False
    with tempfile.TemporaryDirectory(prefix=f"{mod}-timing-") as tmp_name:
        tmp = Path(tmp_name)
        assemble_plugin_dir(tmp, mod, mod_dir)
        kit = tmp / "node_modules" / "claude-code"
        kit.mkdir(parents=True)
        (kit / "package.json").write_text(_BUN_KIT_PACKAGE, encoding="utf-8")
        (kit / "testing.ts").write_text(_BUN_KIT, encoding="utf-8")
        # bun matches the pattern against "<describe> <test>", while its report joins the two with " > ".
        pattern = "^(?:" + "|".join(re.escape(name.replace(" > ", " ")) for name in names) + ")$"
        try:
            code, output = _run_in_own_session([bun, "test", rel, "-t", pattern], tmp, remaining)
        except subprocess.TimeoutExpired:
            print(f"run_secret_shield_tests: {rel}: the run under bun timed out", file=sys.stderr)
            return False
    # WHY the summary lines and not the result lines: bun prints no line for a passing test when an agent runs it.
    passed, failed = _PASS_RE.findall(output), _FAIL_RE.findall(output)
    ran = int(passed[-1]) + int(failed[-1]) if passed and failed else 0
    failures = _results_by_file(output).get(rel, (0, []))[1]
    # The count must match: a pattern that selects fewer tests than failed proves nothing about the rest.
    if code == 0 and ran == len(names) and int(failed[-1]) == 0:
        print(f"run_secret_shield_tests: {rel}: {ran} timing test(s) pass on CPU time under bun")
        return True
    print(f"run_secret_shield_tests: {rel}: under bun: exit {code}, {ran} of {len(names)} tests ran, failed: {failures}", file=sys.stderr)
    return False


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Run a hooks/ mod's tests via `claude plugin test` in a temp assembly.")
    parser.add_argument("--mod", choices=sorted(_MIN_PASSED), default=_DEFAULT_MOD, help=f"which hooks/<mod> to test (default {_DEFAULT_MOD})")
    parser.add_argument("--mod-dir", type=Path, default=None, help=f"directory assembled as hooks/<mod> (default: the repo's hooks/<mod>); for {_ENTRY_MOD}, a hooks folder that holds {_ENTRY_MOD}.ts")
    parser.add_argument("--timeout", type=int, default=_DEFAULT_TIMEOUT_SEC, help="seconds before the run's process group is killed (default 300)")
    parser.add_argument("--with-mod-tests", action="store_true", help=f"with --mod {_ENTRY_MOD}: also run the tests of the mods it loads, through that entry (slow; not part of the release gate)")
    parser.add_argument("--only", action="store_true", help=f"with --mod {_ENTRY_MOD}: only the tests of the entry, not those of {', '.join(_TESTED_WITH_ENTRY)}")
    args = parser.parse_args(argv)
    mod: str = args.mod
    started_all = time.monotonic()
    if mod == _ENTRY_MOD and args.mod_dir is None and not args.with_mod_tests and not args.only:
        # Every group runs even after one failed, so one gate run names every red group.
        codes = [
            main(["--mod", name, "--only", "--timeout", str(max(1, int(args.timeout - (time.monotonic() - started_all))))])
            for name in (*_TESTED_WITH_ENTRY, _ENTRY_MOD)
        ]
        return max(codes)
    default_dir = _REPO / "hooks" if mod == _ENTRY_MOD else _REPO / "hooks" / mod
    mod_dir: Path = args.mod_dir if args.mod_dir is not None else default_dir
    if args.with_mod_tests and mod != _ENTRY_MOD:
        parser.error(f"--with-mod-tests needs --mod {_ENTRY_MOD}")
    # Every suite of that run counts, or a mod suite that was not collected would stay above the floor of the entry.
    min_passed = _MIN_PASSED[mod] + (sum(_MIN_PASSED[name] for name in _RERUN_IN_ENTRY) if args.with_mod_tests else 0)

    # WHY fail closed on a missing binary: the tests cannot run without it, and "skipped" would let a
    # release ship an untested mod — exactly the gap this script closes.
    claude = shutil.which("claude")
    if claude is None:
        return _fail(f"`claude` is not on PATH; the {mod} tests need its mods test kit")
    if not mod_dir.is_dir():
        return _fail(f"mod dir not found: {mod_dir}")
    if not _PLUGIN_JSON.is_file():
        return _fail(f"manifest not found: {_PLUGIN_JSON}")

    with tempfile.TemporaryDirectory(prefix=f"{mod}-tests-") as tmp_name:
        tmp = Path(tmp_name)
        expected = assemble_plugin_dir(tmp, mod, mod_dir, with_mod_tests=args.with_mod_tests)
        started = time.monotonic()
        try:
            code, output = _run_in_own_session([claude, "plugin", "test", str(tmp)], tmp, args.timeout)
        except subprocess.TimeoutExpired:
            # WHY: a hung run asserts nothing; reporting it as a pass or a skip would hide a wedged mod.
            return _fail(f"`claude plugin test` timed out after {args.timeout}s; its process group was killed")

    if code != 0:
        # WHY: the runner's own verdict (a failed test, or no hooks module / no test file) is final, except for a run
        # whose only failures are timing tests: those tests get a second run under bun (see _TIMING_NAME_RE).
        reruns = timing_only_failures(output, expected, min_passed) if mod == _DEFAULT_MOD else {}
        deadline = started + _TIMING_DEADLINE_SEC
        if not reruns or not all(_pass_under_bun(mod, mod_dir, rel, names, deadline) for rel, names in reruns.items()):
            return _fail(f"`claude plugin test` exited {code}", output)
        print(f"run_secret_shield_tests: OK: {mod}: only timing tests failed, and they pass on CPU time: {', '.join(reruns)}")
        return 0
    passed = _PASS_RE.findall(output)
    failed = _FAIL_RE.findall(output)
    if not passed or not failed:
        # WHY: an exit 0 with no count line means the output format changed or the run did not
        # report; the floor below could not be checked, so the run proves nothing.
        # WHY the summary (TRDD-LAUPB305): the full output alone buried where a cut-off run stopped; never loosen this check to make a cut-off run pass.
        return _fail(f"could not parse the pass/fail counts from the run's output\n{_output_summary(output)}", output)
    n_pass, n_fail = int(passed[-1]), int(failed[-1])
    if n_fail != 0:
        # WHY: the exit code and the counts must agree; a disagreement is not a pass.
        return _fail(f"exit 0 but the run reports {n_fail} failing test(s)", output)
    # WHY per file: `claude plugin test` prints a `<path>:` header line for every test file it ran
    # (measured, claude 2026-11-14). A file present in the assembly but absent from the output was not
    # run, which the total count alone can hide while it stays above the floor.
    unreported = _unreported_test_files(expected, output)
    if unreported:
        return _fail(f"test file(s) in the assembly are missing from the run's output: {', '.join(unreported)}", output)
    if n_pass < min_passed:
        return _fail(f"only {n_pass} tests passed, below the floor of {min_passed}: part of the suite was not collected", output)
    print(f"run_secret_shield_tests: OK: {mod}: {n_pass} pass, {n_fail} fail (floor {min_passed})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
