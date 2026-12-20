#!/usr/bin/env python3
"""Unified publish pipeline: bypass-guard -> lint -> validate (remote CPV) -> test -> bump -> badge -> changelog -> commit -> push -> release.

Modes:
  --gate                  Pre-push gate: orchestrator check + lint (ruff/jscpd/
                          actionlint/mypy) + validate + tests only (no bump/push).
                          Called by git-hooks/pre-push automatically.
  --install-hook          Install git-hooks/pre-push into .git/hooks/ and set core.hooksPath.
  --install-branch-rules  Apply the cpv-branch-rules GitHub ruleset to the origin
                          (server-side CI enforcement — run once after first push).
  (no flag)               Full release pipeline (11 stages, fail-fast). The bump type
                          is AUTO-DETECTED via `git-cliff --bumped-version` from the
                          conventional commits on HEAD.
  --patch/--minor/--major Force a specific bump type (overrides auto-detection).

Pipeline stages (all fail-fast — any non-zero exit aborts):
   0. Bypass guard — reject PLUGIN_SKIP_*, CPV_SKIP_*, SKIP_*, NO_VERIFY env vars
      (only PLUGIN_SKIP_GITHUB_INTEGRITY and CPV_SKIP_GH_AUTH_CHECK are exempt;
      the legacy CPV_SKIP_GITHUB_INTEGRITY is now refused)
   1. Check working tree is clean
   2. Lint files (ruff scripts/ tests/ + mypy scripts/ + pyright — ruff and
      pyright are parity with ci.yml Lint job; mypy is gate-only, catching a
      class of scripts/lib sibling-call errors pyright misses, TRDD-BMDZK4RA)
  2b. Run the secret-shield and liveness mod tests (scripts/run_secret_shield_tests.py --mod <mod>: `claude plugin test`
      on a temp assembly of hooks/<mod>; FAILS CLOSED when `claude` is missing, the
      run fails or times out, or the passing count drops below the script's floor). Runs BEFORE
      pytest: the suite is load-sensitive, so it gets the quiet host (TRDD-3GP0D06D)
   3. Validate plugin (uvx cpv-remote-validate plugin . --strict — fetches
      the canonical CPV validator from GitHub so this plugin never vendors
      a local copy and never drifts from upstream rules)
   4. Run tests (pytest)
  4b. CI-parity preflight (uvx cpv-remote-validate ci-preflight . — the
      jscpd / actionlint / mypy / uv-sync-dev / Mega-Linter / static-CIP gates
      that CI's Lint job runs but `validate_plugin --strict` does NOT). Runs
      BEFORE the bump/commit/tag/push, so a pipeline defect can never leave a
      half-published state. A MISSING local tool degrades to a WARNING and never
      blocks the publish.
   5. Marketplace-registration check (Layout A: notify workflow + PAT secret +
      remote marketplace.json registration + remote receiver workflow;
      Layout B: must run from marketplace root + nested plugin must be listed)
   6. Check version consistency across all sources
   7. Bump version in plugin.json, pyproject.toml, and __version__ vars
   8. Update README version badge
   9. Generate changelog (git-cliff)
  10. Commit, tag, push
  11. Create GitHub release (gh CLI)

Gate stages (--gate mode, called by pre-push hook):
   G0. Orchestrator check — direct `git push` is blocked; only publish.py
       may initiate a push (verified via process ancestry, NOT env vars).
   G1. Version bump check (local vs remote, auto-detects origin/HEAD)
   G2. Lint (ruff)
   G2b. Copy-paste check (jscpd) — GATE-ONLY. Long described as a CI mirror;
        verified 2026-09-04 that no workflow runs jscpd, nor the linter suite
        that once hosted it (it existed once and was removed).
        WARNs+skips if jscpd/npx unavailable so a push is never false-blocked.
   G2c. Workflow lint (actionlint) — GATE-ONLY. Long described as a CI mirror;
        verified 2026-09-04 that no workflow runs actionlint.
        WARNs+skips if actionlint unavailable so a push is never false-blocked.
   G2d. Type-check (mypy scripts/ --ignore-missing-imports) — gate-only, NOT
        parity with ci.yml Lint job (CI runs no mypy, only pyright); mypy
        catches a class of scripts/lib sibling-call errors pyright misses
        (TRDD-BMDZK4RA). WARNs+skips if mypy unavailable so a push is never
        false-blocked
   G2e. Compiled-component build gates (cargo clippy+test / go vet+build+test /
        dotnet build / swift build / zig build), each self-detecting; WARNs+skips
        if the toolchain is unavailable so a push is never false-blocked. C/C++ is
        detected + noted (built in CI; no false-block-safe local command) (issue #175)
   G2f. Shell lint (shellcheck) — the CI counterpart is ci.yml's plain
        "Lint shell scripts" step, which covers only two named files; the
        linter-suite job this line used to cite was removed (verified
        2026-09-04), so most shell is checked HERE or nowhere.
        WARNs+skips if shellcheck unavailable so a push is never false-blocked
        — the same fail-open shape rejected for pyright in G2; deferred on
        cost, not on principle (TRDD-MYQGMAQZ).
   G3. Validate (uvx cpv-remote-validate plugin . --strict)
   G3b. Secret-shield and liveness mod tests — the same step as 2b; fail-closed, no WARN-skip, before the pytest
        run so the load-sensitive timing assert is not exposed to its load (TRDD-3GP0D06D)
   G4. Tests (pytest)

Host requirement: a publish AND the pre-push gate (G3b / 2b) now require `claude` (Claude Code)
on the host PATH, since `claude plugin test` is the only runner of the secret-shield and liveness tests. A missing
`claude` blocks, it never skips. The installed, unpinned Claude Code version is what gates the release:
a change in its test output or engine can block a publish (TRDD-3GP0D06D).

Usage:
    uv run python scripts/publish.py                      # auto-bump from git-cliff
    uv run python scripts/publish.py --gate
    uv run python scripts/publish.py --install-hook
    uv run python scripts/publish.py --install-branch-rules
    uv run python scripts/publish.py --patch              # force patch
    uv run python scripts/publish.py --minor              # force minor
    uv run python scripts/publish.py --major              # force major
    uv run python scripts/publish.py --dry-run            # preview (auto-bump)

Cornerstone rule: a plugin CANNOT be pushed unless validation passes with
0 issues (WARNING allowed). There are no exceptions and no bypass flags.
Every push is blocked unless scripts/publish.py orchestrates it end-to-end
AND stage_validate / stage_tests / stage_lint all succeed.
"""

import argparse
import contextlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal, assert_never

# Load gh / git retry wrappers from the sibling module so every push +
# `gh release create` survives transient github.com hiccups (the retry
# pattern from ~/.claude/rules/github-timeouts.md). Shipped verbatim
# from the canonical CPV install via gen_cpv_network_resilience_py().
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    # `pyright: ignore[reportAssignmentType]` (on the import line itself):
    # the typed real import and the ImportError fallback shims below are
    # conditional variants of the same names; Pyright flags the typed import as
    # not assignable to the fallback's loose declared type (its mypy counterpart
    # is the [no-redef, misc] on the shims). Suppress exactly that — the
    # standard import-fallback idiom. issue #151.
    from cpv_network_resilience import gh_with_retry, git_with_retry  # pyright: ignore[reportAssignmentType]
except ImportError:
    # Fallback: scripts/cpv_network_resilience.py was not shipped with this
    # plugin (older scaffold). Define no-op shims so publish.py still works,
    # but warn so the user knows to refresh via `cpv standardize --force-templates`.
    print(
        "[publish.py] WARNING: scripts/cpv_network_resilience.py missing — "
        "network calls will not auto-retry on transient errors. "
        "Run `cpv standardize --force-templates` to refresh.",
        file=sys.stderr,
    )
    # `misc` is needed alongside `no-redef`: under `mypy --strict` the typed
    # real import (cpv_network_resilience) and these minimal fallback shims are
    # conditional variants of the same name with NON-IDENTICAL signatures, which
    # `--strict` reports as [misc] ("All conditional function variants must have
    # identical signatures"); the combined code suppresses exactly that, the
    # standard import-fallback idiom (cf. the tomli fallback at
    # cpv_lint_engine.py with [no-redef,import-not-found]).
    def gh_with_retry(cmd, **kwargs):  # type: ignore[no-redef, misc]
        kwargs.pop("max_attempts", None)
        kwargs.pop("backoff", None)
        kwargs.setdefault("check", True)
        kwargs.setdefault("capture_output", False)
        return subprocess.run(cmd, **kwargs)
    def git_with_retry(cmd, **kwargs):  # type: ignore[no-redef, misc]
        kwargs.pop("max_attempts", None)
        kwargs.pop("backoff", None)
        kwargs.setdefault("check", True)
        kwargs.setdefault("capture_output", False)
        return subprocess.run(cmd, **kwargs)


# WHY (TRDD-SWQXCIOS): exe() keeps a bare tool name out of every subprocess argv (bandit B607) while
# resolving PATH the way subprocess would; it is called at each site, never frozen in a constant.
sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from exe_path import exe  # noqa: E402

# -- ANSI colors ---------------------------------------------------------------


def _colors_ok() -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


_C = _colors_ok()
RED    = "\033[0;31m" if _C else ""
GREEN  = "\033[0;32m" if _C else ""
YELLOW = "\033[1;33m" if _C else ""
BLUE   = "\033[0;34m" if _C else ""
BOLD   = "\033[1m" if _C else ""
DIM    = "\033[2m" if _C else ""
NC     = "\033[0m" if _C else ""


# -- Helpers -------------------------------------------------------------------


def cprint(msg: str) -> None:
    print(msg, flush=True)

# Wall-clock bound for the FULL test suite. The generic 300 s below is sized for
# a lint/scan invocation and cannot fit a real suite: this plugin ships 13,618
# tests, which reached only 47% in 300 s (~16 tests/s ⇒ ~850 s for a clean run).
# A cap the suite cannot finish inside does not make the gate stricter — it makes
# it UNSATISFIABLE, and a timeout is indistinguishable from a hang, so it asserts
# nothing about the code. The gate itself is unchanged: every test must still
# pass. 3600 s: the 1800 s (~2x clean-run) bound died at 84% PROGRESS on
# 2026-08-08 under host loadavg 195 (dozens of concurrent agent sessions + a
# remote-desktop proxy at 230% CPU) — dots advancing to the kill, i.e. slow,
# not wedged, the exact coin-flip-not-a-check defect the _CPV_TIMEOUT_SEC note
# below records for the identical reason. ~7x clean-run still bounds a truly
# wedged suite an order of magnitude below anything a human would wait out.
_TEST_SUITE_TIMEOUT_SEC = 3600


def _pytest_workers() -> str:
    """xdist worker count for the gate: env `JANITOR_PUBLISH_PYTEST_WORKERS`, default "auto".

    WHY: on a host shared with other sessions the 16-way "auto" default made time-budgeted
    tests (worktree inventory, lane scheduling, shield timing) fail INSIDE the release gate
    while they pass alone. The default stays "auto"; the override only lets the operator
    lower parallelism. Only "auto" or an integer 1..64 is honoured: a bad value must never
    break the gate or silently disable xdist, so anything else falls back to "auto".
    """
    raw = os.environ.get("JANITOR_PUBLISH_PYTEST_WORKERS", "auto")
    if raw == "auto":
        return raw
    if len(raw) <= 2 and raw.isascii() and raw.isdigit() and 1 <= int(raw) <= 64:
        return raw
    return "auto"


# The ONE definition of how this plugin's suite is run. There are TWO call sites (the G4
# gate and the step-3 runner, which differ only in their subprocess helper and their
# browser-orphan cleanup), and on 2026-08-14 adding `-n auto` to one of them left the other
# serial — the publish still took its full 21 minutes and the flag looked broken. A literal
# duplicated across two sites is a single fact with two owners; the next edit updates one.
#
# `-n auto` shards across cores: MEASURED 1280.6s serial -> 164.8s sharded (7.8x) on 14
# cores, 15,415 passed both ways. Safe because TRDD-TSTISOL1 removed the cross-test
# pollution and conftest's write-guard fails LOUDLY on any escape into the real janitor
# state dirs, so a shared-state hazard is a red test rather than a flake.
#
# `-x` is exitfirst; under xdist it stops the WORKERS, so a failing run can interleave
# output from shards that were mid-flight. Exit status — all either call site branches
# on — is unchanged.
# --dist loadgroup: identical to the default `load` for ungrouped tests, but honours
# `xdist_group` markers — tests/test_state_cache_isolation.py's a/b pair is order- and
# process-dependent and broke a publish when plain `load` split it across workers.
# `--timeout=300 --timeout-method=thread` is here for the DIRECTION of the gap
# it closes (TRDD-MYQGMAQZ): without it a test that HANGS makes CI fail on the
# timeout while the gate merely runs long and passes — the gate-green/CI-red
# shape that shipped a broken 3.4.14.
#
# It is NOT a mirror of ci.yml, and calling it one would be false: CI applies
# the timeout to `-m "not integration"` only and runs the integration tests
# SERIALLY with no timeout, whereas this is one pass over everything. So the
# integration tests are bounded here and unbounded there, and a >300s one would
# block the gate while CI passed. MEASURED 2026-09-04 before accepting that:
# the whole integration set is 16 tests in 61s serial, slowest 13.46s
# (`test_daemon_marks_last_run_after_task`) — 22x headroom under the ceiling
# ON THIS HOST, UNLOADED. That qualifier is the point: a CI runner is slower,
# and the margin is an observation about one machine on one day, not a property
# of the suite. Revisit if it closes; do not assume it still holds.
#
# `--extra dev` is load-bearing, not tidiness: pytest, pytest-xdist AND
# pytest-timeout all live in pyproject's `dev` extra and nothing else provides
# them, so without it `--timeout` can meet a pytest that has no such flag and
# exit 4 — turning the gate into a hard publish failure on any host whose venv
# was not synced with the extra. CI passes `--extra dev` for the same reason.
#
# The `-n` value is `_pytest_workers()`: "auto" unless env JANITOR_PUBLISH_PYTEST_WORKERS
# lowers it (see that function for why).
_PYTEST_CMD = ["uv", "run", "--extra", "dev", "pytest", "tests/", "-x", "-q", "--tb=short",
               "-n", _pytest_workers(), "--dist", "loadgroup", "--timeout=300", "--timeout-method=thread",
               # A crashed xdist worker must fail the run, not be replaced: with the default
               # restart the 2026-10-07 13:43 run hung for 120 s+ (reproduced, TRDD-9KKPFYTP).
               "--max-worker-restart=0"]

# Wall-clock bound for every remote-CPV invocation, for the same reason as above.
# MEASURED: `cpv-remote-validate plugin . --strict` on this plugin takes ~237 s on
# a quiet machine (437 files, a 15-language repo lint) — against the generic 300 s
# default that `stage_validate` was silently inheriting. That is under 27% headroom
# on a host that also runs an ai-maestro server and several Claude sessions, so the
# gate failed on load and passed when idle: a coin flip, not a check. It blocked
# two real publishes, each misread as a transient upstream fault.
#
# The drift is the actual defect: `run_gate` already used 600 s for the IDENTICAL
# command while the publish path took the default, so one behaviour had two numbers
# and the tighter one was never stated anywhere. Both now read this constant.
# 900 s was ~3.8x that quiet-machine run — and it was still too tight, because the
# quiet-machine number was the wrong baseline. RE-MEASURED 2026-08-11 under the load
# this host actually publishes under (loadavg 155, ~20 concurrent Claude sessions and
# an ai-maestro server): the SAME command took 1772 s and PASSED with 0 blocking
# issues. Nearly 2x the bound that was killing it. `skillaudit_native` alone took
# 282 s — more than the entire quiet-machine total — and the parallel validate group
# spanned 1175 s.
#
# That is the whole lesson: a gate calibrated on an idle machine measures a condition
# the release never runs in. Publish 15 died here and was misread as a hung or flaky
# upstream, which is the expensive failure — a timeout that fires on load is
# indistinguishable from a real fault, so it costs a human investigation every time.
# 3600 s is ~2x the measured LOADED run, matching _TEST_SUITE_TIMEOUT_SEC's reasoning
# and still bounding a genuinely wedged validate an order of magnitude below anything
# a human would sit through.
_CPV_TIMEOUT_SEC = 3600

# WHY (release attempt 3 blocked by "pyright timed out after 110.0s — skipping type check"
# at a load average of ~180): CPV gives each linter a 110 s budget by default, set by
# PLUGIN_REPO_LINT_TIMEOUT (cpv_lint_engine.py), and its per-file hook linters scale by
# CPV_LINT_TIMEOUT_SCALE. A load-skipped linter blocks the publish (TRDD-2PYQ8VVA), so the
# budget must fit the load this host publishes under. 900 s stays strictly below
# _CPV_TIMEOUT_SEC (3600 s): CPV requires its inner budget to be below the outer bound.
_CPV_LINT_ENV = {"PLUGIN_REPO_LINT_TIMEOUT": "900", "CPV_LINT_TIMEOUT_SCALE": "4"}


def _cpv_env() -> dict[str, str]:
    """Environment for a CPV run: os.environ plus _CPV_LINT_ENV keys the caller did not set."""
    env = dict(os.environ)
    for key, value in _CPV_LINT_ENV.items():
        env.setdefault(key, value)
    return env

# The hooks/ mods whose tests the release gate runs, one `run_secret_shield_tests.py --mod <mod>` each
# (TRDD-3GP0D06D secret-shield, TRDD-KADV0ZO6 liveness, TRDD-3092LQ5N janitor-agent, TRDD-GOLIQHY3 nudge). A mod added
# here also needs a floor in that script.
_MOD_TESTS = ("secret-shield", "liveness", "janitor-agent", "nudge")

# Wall-clock bound PER MOD for the hooks/ mod tests (scripts/run_secret_shield_tests.py).
# The secret-shield suite takes ~5 s (841 tests, measured 2026-11-14), liveness ~0.3 s (15 tests); the
# script kills its own `claude` process group at its default 300 s, and this outer bound is that plus
# a minute so the script's own one-line failure message wins the race against this one. A hung run
# asserts nothing, so a timeout is a block, never a pass.
_MOD_TESTS_TIMEOUT_SEC = 360

# The release push's wall clock CONTAINS the branch-aware pre-push gate (`publish.py
# --gate`: lint, jscpd, actionlint, mypy, the compiled-component build + tests, remote
# CPV, the full pytest suite), so its bound must be at least the sum of the gate's own
# bounds — it cannot inherit cpv_network_resilience's 600 s DEFAULT_TIMEOUT_SEC, which
# is sized for a bare network transfer. Under that default the gate was killed mid-run
# on EVERY attempt, the kill was classified transient, and the 60-attempt git budget
# re-ran the ~15-min gate again and again while each killed attempt's hook subtree
# survived as an orphan (subprocess.run's timeout kills only `git`, not the hook it
# spawned) still grinding CPV + pytest. Measured 2026-09-02 on the 3.4.8 publish:
# 4 attempts in 46 min, 2 orphaned gates running concurrently, zero pushes, remote
# untouched. 3 attempts still absorb a real transfer hiccup after a green gate; 60 was
# sized for a 4 s bare push, and 60 × a 15-min gate is a 10-hour futile loop.
# + len(_MOD_TESTS) * _MOD_TESTS_TIMEOUT_SEC: the gate also runs every hooks/ mod's tests (G3b), so its bound grows by theirs.
_PUSH_TIMEOUT_SEC = _CPV_TIMEOUT_SEC + _TEST_SUITE_TIMEOUT_SEC + len(_MOD_TESTS) * _MOD_TESTS_TIMEOUT_SEC + 1800
_PUSH_MAX_ATTEMPTS = 3

# The CPV validator pin — ONE literal, in `.cpv-version` at the repo root.
#
# It was previously written out eight times: five here and three across ci.yml and
# release.yml. Nothing tied them together, so a bump was eight independent edits and
# missing one produced the worst possible shape — the local gate validating against a
# different CPV than CI does. That divergence is invisible until a release goes red on
# a rule the local run never applied, and then it reads as a CPV bug rather than a
# stale pin.
#
# A plain text file is the only form all three consumers can share: a Python constant
# is unreadable from a workflow's `run:` block, and a workflow `env:` is unreadable
# from this script. Both workflows now read the same file.
#
# FAIL-FAST, deliberately, against this file's usual fail-open habit: every other
# degradation here loses a convenience, whereas silently falling back to a default pin
# would run the release's mandatory security-and-structure gate against an unintended
# validator version while reporting success. A publish that cannot state which
# validator it used has not been validated.
_CPV_VERSION_FILE = Path(__file__).resolve().parent.parent / ".cpv-version"


def _read_cpv_pin(path: Path | None = None) -> str:
    """The pinned CPV tag from `.cpv-version`. Raises rather than guess a default.

    `path` is injectable so the failure modes (absent file, malformed tag) can be
    tested directly instead of only through a real publish, where they would surface
    as a red release rather than a red test.
    """
    src = _CPV_VERSION_FILE if path is None else path
    try:
        pin = src.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise SystemExit(f"FATAL: cannot read the CPV pin at {src}: {exc}") from exc
    # Shape-check it: this string is interpolated into a `git+https://…@<pin>` spec, so
    # a stray newline or a shell metacharacter would either build a broken URL or, in
    # the workflows, be re-split by the shell. Tags here are always `vMAJOR.MINOR.PATCH`.
    if not re.fullmatch(r"v\d+\.\d+\.\d+", pin):
        raise SystemExit(
            f"FATAL: malformed CPV pin {pin!r} in {src} (expected a tag like v4.2.0)"
        )
    return pin


# WHY (2026-10-07, TRDD-2PYQ8VVA): the validator exits 0 although it printed
# `[WARNING] markdownlint timed out — skipping markdown lint` (and the same for pyright),
# so publish step 4 passed a run that had skipped a check, and the push gate later refused.
# This matches the validator's wording at pin v5.23.1; a reword upstream needs this updated.
_CPV_SKIPPED_CHECK_RE = re.compile(r"timed out\b.*\bskipping", re.IGNORECASE)
_CPV_SKIPPED_BLOCKED_MSG = (
    "BLOCKED: the validator skipped a check (a linter timed out), so this run proves "
    "nothing for that check. Run again when the host is less loaded."
)


# WHY: a function, not a module-level `_CPV_SPEC = f"...{_read_cpv_pin()}"` constant. ubs 5.5.26
# stops its python header_injection detector on this file at 250000 evaluation steps
# (exit 2, which blocks the pre-commit hook) when a module-level call feeds the f-string
# that flows into every subprocess argv below. The pin still comes ONLY from
# `.cpv-version` (see _read_cpv_pin); only the evaluation moved from import to call time.
def _cpv_spec() -> str:
    return f"git+https://github.com/Emasoft/claude-plugins-validation@{_read_cpv_pin()}"


def run(
    cmd: list[str], cwd: Path | None = None, *, check: bool = True, capture: bool = False,
    timeout: int = 300, env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a command, stream output, fail-fast on error.

    `env=None` (the default) inherits the parent process's environment
    unchanged, exactly as before this parameter existed. Callers issuing a
    READ-ONLY git invocation pass `env=_readonly_git_env()` (see below); a
    WRITE invocation (add/commit/tag/push) omits it and takes the lock it
    legitimately needs.
    """
    cprint(f"  {BLUE}$ {' '.join(cmd)}{NC}")
    # A subprocess exceeding `timeout` raises TimeoutExpired; without this it
    # would die with a raw traceback instead of the styled fail-fast message
    # every other failure path uses. Catch it and exit 1.
    try:
        result = subprocess.run(cmd, cwd=str(cwd) if cwd else None, text=True,
                                capture_output=capture, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        cprint(f"  {RED}Command timed out after {timeout}s: {' '.join(cmd)}{NC}")
        sys.exit(1)
    if check and result.returncode != 0:
        cprint(f"  {RED}Command failed (exit {result.returncode}){NC}")
        sys.exit(result.returncode)
    return result


def run_pytest_in_own_session(cmd: list[str], cwd: Path, timeout: int) -> int:
    """Run the pytest suite in its own session; on timeout kill the whole process group.

    WHY (2026-10-07 13:43 hang, TRDD-9KKPFYTP): `subprocess.run(timeout=)` kills only
    its direct child, `uv`, and orphans the pytest controller and its xdist workers
    (a crashed worker had left them all blocked reading each other, at 0% CPU). A
    session of its own makes the group id equal the child pid, so `killpg` reaches
    every descendant. Scoped to the pytest calls: the shared run() helper serves every
    publish command and must not change. Raises TimeoutExpired after the kill.
    """
    def _raise_interrupt(signum: int, frame: object) -> None:
        # WHY: a child in its own session gets neither the terminal's hangup nor a group
        # signal, so SIGTERM/SIGHUP must become KeyboardInterrupt to reach the killpg below.
        raise KeyboardInterrupt

    proc = subprocess.Popen(cmd, cwd=str(cwd), start_new_session=True)
    old_term = signal.signal(signal.SIGTERM, _raise_interrupt)
    old_hup = signal.signal(signal.SIGHUP, _raise_interrupt)
    try:
        return proc.wait(timeout=timeout)
    except BaseException:
        # BaseException: a Ctrl-C no longer reaches a child in another session, so it
        # must reap the group too, not just a timeout.
        # WHY suppress: the group may already be gone (child exited just before the signal).
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        # WHY bounded: an unkillable (D-state) child must not hang the publisher forever.
        proc.wait(timeout=30)
        raise
    finally:
        signal.signal(signal.SIGTERM, old_term)
        signal.signal(signal.SIGHUP, old_hup)


def run_mod_tests(root: Path) -> int:
    """Run the hooks/ mod tests (secret-shield, TRDD-3GP0D06D; liveness, TRDD-KADV0ZO6); return 0 on a pass, else a non-zero code.

    WHY a separate script, not inline: scripts/run_secret_shield_tests.py is runnable on its own
    (`python scripts/run_secret_shield_tests.py --mod <mod>`), so the step can be exercised, and a
    deliberately failing test shown to fail it, without a publish. It fails closed on its own (no
    `claude`, failed run, timeout, count below its floor) and exits 1 with one explanatory line;
    this wrapper adds only the outer wall-clock kill and the BLOCKED line. Every mod runs even after
    an earlier one failed, so one gate run reports every red mod; the first non-zero code is returned.
    """
    script = root / "scripts" / "run_secret_shield_tests.py"
    first_failure = 0
    for mod in _MOD_TESTS:
        try:
            # Reuses the pytest runner for a non-pytest command (it is a generic own-session runner); it raises TimeoutExpired after killing the group.
            code = run_pytest_in_own_session([sys.executable, str(script), "--mod", mod], root, _MOD_TESTS_TIMEOUT_SEC)
        except subprocess.TimeoutExpired:
            cprint(f"  {RED}BLOCKED: {mod} tests timed out after {_MOD_TESTS_TIMEOUT_SEC}s.{NC}")
            code = 1
        else:
            if code != 0:
                cprint(f"  {RED}BLOCKED: {mod} tests failed (exit {code}).{NC}")
            else:
                cprint(f"  {GREEN}{mod} tests passed.{NC}")
        first_failure = first_failure or code
    return first_failure


def run_cpv_strict(cmd: list[str], cwd: Path, *, timeout: int) -> tuple[int, list[str]]:
    """Run the strict remote validator; return (exit code, lines that report a skipped check).

    WHY (2026-10-07, TRDD-2PYQ8VVA): the validator exits 0 when a linter inside it times
    out and is skipped, so the exit code alone cannot prove every check ran. Its output is
    streamed live and each line matching _CPV_SKIPPED_CHECK_RE is collected for the caller.
    Raises TimeoutExpired after killing the whole process group.
    """
    def _raise_interrupt(signum: int, frame: object) -> None:
        # WHY: same as run_pytest_in_own_session — a child in its own session needs
        # SIGTERM/SIGHUP turned into KeyboardInterrupt to reach the killpg below.
        raise KeyboardInterrupt

    skipped: list[str] = []

    def _pump() -> None:
        # why: explicit raise, not assert: the check must survive python -O
        if proc.stdout is None:
            raise AssertionError("proc was started with stdout=PIPE, so proc.stdout must not be None")
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            if _CPV_SKIPPED_CHECK_RE.search(line):
                skipped.append(line.strip())

    # WHY stderr=STDOUT: one pipe, so no second pipe can fill and deadlock the child
    # while we read the first. WHY own session: killpg reaches every descendant (uvx,
    # the linters it spawned) on timeout, as in run_pytest_in_own_session.
    proc = subprocess.Popen(
        cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, errors="replace", start_new_session=True, env=_cpv_env(),
    )
    reader = threading.Thread(target=_pump, daemon=True)
    reader.start()
    old_term = signal.signal(signal.SIGTERM, _raise_interrupt)
    old_hup = signal.signal(signal.SIGHUP, _raise_interrupt)
    try:
        code = proc.wait(timeout=timeout)
    except BaseException:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=30)
        raise
    finally:
        signal.signal(signal.SIGTERM, old_term)
        signal.signal(signal.SIGHUP, old_hup)
    # WHY bounded: a detached descendant may still hold the pipe open; the publisher
    # must not hang on it.
    reader.join(timeout=10)
    # WHY fail closed: if the reader is still alive, the output is incomplete and a skip
    # line may not have been read yet; an incomplete read must block, not pass. The list
    # is copied so the still-running thread cannot mutate what the caller reads.
    result = list(skipped)
    if reader.is_alive():
        result.append(
            "validator output was still open 10 s after it exited"
            " — cannot prove no check was skipped"
        )
    return code, result


def _git_write_or_recover_lock(cmd: list[str], root: Path) -> None:
    """Run a git WRITE command; on an `index.lock` collision, recover ONCE and retry.

    The pre-flight `clear_stale_index_lock(root)` at the call site cannot cover this
    case, and that is by design: its 30-minute age floor exists because an OBSERVER
    cannot tell a fresh orphan from a live writer mid-write. THIS caller can — git has
    just refused with exit 128 and the lock is still on disk, which is positive
    evidence that nothing is going to release it. So the retry drops the age heuristic
    and ONLY the age heuristic: the lsof holder probe and the live-git process scan
    still run inside `clear_stale_index_lock` and still fail closed, so a lock a real
    git process holds is never removed.

    Measured 2026-08-20 00:32 (TRDD-BEIG83VR): a 0-byte orphan with no holder was
    "too-young" for the pre-flight, rc=128'd the v3.3.18 release at stage 10, and cost
    a human `rm` plus restoring five half-written bump files before a full re-run.
    """
    result = run(cmd, cwd=root, check=False)
    if result.returncode == 0:
        return
    lock = root / ".git" / "index.lock"
    if result.returncode == 128 and lock.is_file():
        sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
        import git_utils  # noqa: PLC0415 -- local import; only exe_path is imported at module top
        # min_age_s=0.0 disables ONLY the age guard (see above); every other guard holds.
        verdict = git_utils.clear_stale_index_lock(root, min_age_s=0.0)
        if verdict == "removed":
            cprint(f"  {YELLOW}Removed an orphaned .git/index.lock that blocked "
                   f"{' '.join(cmd)} (no holder, no live git) — retrying once.{NC}")
            run(cmd, cwd=root)
            return
        # 2026-09-17 3.5.7 gate (TRDD-L64C5DQ1/PH8SAQKS): under the 16-way xdist
        # run test_orphaned_index_lock_is_removed_and_the_write_retried failed
        # with a bare "Command failed (exit 128)" and no clue which fail-closed
        # guard in clear_stale_index_lock refused — see the memory page
        # git-index-lock-orphan-recovery: a fail-closed refusal under load is
        # invisible unless it is named. Name it.
        try:
            st = lock.stat()
            age_s = time.time() - st.st_mtime
            detail = f"{st.st_size} bytes, age {age_s:.1f}s"
        except OSError as exc:
            detail = f"stat failed: {exc}"
        cprint(f"  {RED}index.lock recovery refused: verdict={verdict} "
               f"(lock {detail}) — see git_utils.clear_stale_index_lock{NC}")
    cprint(f"  {RED}Command failed (exit {result.returncode}){NC}")
    sys.exit(result.returncode)


def _readonly_git_env() -> dict[str, str]:
    """Env for a READ-ONLY git subprocess (status/diff/show/log/config --get/...).

    `git status`/`git diff` WRITE `.git/index.lock` for an OPTIONAL stat-cache
    write-back even though they only READ — and this pipeline is exactly the
    WRITER that collision hurts: `stage_check_clean` reads `git status`
    minutes before `stage_commit_and_push` commits, and a heartbeat detector's
    concurrent `git status` can steal the lock in between and fail this
    pipeline's own `git commit`/`git push` with "Unable to create
    .git/index.lock" (janitor#245; scripts/lib/git_utils.py carries the full
    measurement). GIT_OPTIONAL_LOCKS=0 is git's own documented escape hatch
    for that write-back and is a no-op for the WRITE invocations
    (add/commit/tag/push) elsewhere in this file, which is why only the
    READ-ONLY call sites pass this. publish.py keeps its own copy of this env (only exe_path is
    imported from scripts/lib at module top, for B607), so this mirrors `git_utils.run_git_readonly`
    inline rather than importing git_utils at module scope.
    """
    env = dict(os.environ)
    env["GIT_OPTIONAL_LOCKS"] = "0"
    return env


def get_repo_root() -> Path:
    r = subprocess.run([exe("git"), "rev-parse", "--show-toplevel"],
                       capture_output=True, text=True, check=True, env=_readonly_git_env())
    return Path(r.stdout.strip())


# -- gh-auth precheck (TRDD-bbff5bc5) ---------------------------------------


def _parse_owner_repo_from_remote(remote_url: str) -> tuple[str, str] | None:
    """Extract (owner, repo) from `git@host:owner/repo.git` or
    `https://host/owner/repo[.git]`. Returns None on unparseable input.
    """
    if not remote_url:
        return None
    url = remote_url.strip().rstrip("/")
    if url.endswith(".git"):
        url = url[:-4]
    match = re.search(r"[:/]([^:/\s]+)/([^/\s]+)$", url)
    if not match:
        return None
    return match.group(1), match.group(2)


def _resolve_owner_repo(plugin_root: Path) -> tuple[str, str]:
    """Read remote.origin.url, parse (owner, repo). Exit 1 on failure."""
    result = subprocess.run(
        [exe("git"), "config", "--get", "remote.origin.url"],
        cwd=str(plugin_root), capture_output=True, text=True, timeout=10, check=False,
        env=_readonly_git_env(),
    )
    if result.returncode != 0 or not result.stdout.strip():
        cprint(f"  {RED}Could not read remote.origin.url. Run: git remote add origin <url>{NC}")
        sys.exit(1)
    parsed = _parse_owner_repo_from_remote(result.stdout.strip())
    if parsed is None:
        cprint(f"  {RED}Could not parse owner/repo from remote URL: {result.stdout.strip()!r}{NC}")
        sys.exit(1)
    return parsed


def _ensure_gh_auth(owner: str, repo: str) -> None:
    """Verify gh CLI installed + authenticated + push perm on owner/repo.

    Called BEFORE every push gate. Exits 1 on any of: gh missing, not
    authed, no push permission. Per TRDD-bbff5bc5 §4.1: never invokes
    `gh auth token`; uses only `gh auth status` and `gh api` so PAT-shaped
    strings cannot leak to stdout/stderr.
    """
    if os.environ.get("CPV_SKIP_GH_AUTH_CHECK") == "1":
        return
    gh_bin = shutil.which("gh")
    if gh_bin is None:
        cprint(f"  {RED}gh CLI not installed. Install: brew install gh{NC}")
        sys.exit(1)
    # 60s timeout (was 15s) — slow-link tolerance; downstream push gates
    # still enforce real auth on failure.
    try:
        status = subprocess.run(
            [gh_bin, "auth", "status"],
            capture_output=True, text=True, timeout=60, check=False,
        )
    except subprocess.TimeoutExpired:
        cprint(f"  {RED}gh auth status timed out after 60 s — flaky network. Retry, or set CPV_SKIP_GH_AUTH_CHECK=1.{NC}")
        sys.exit(1)
    if status.returncode != 0:
        cprint(f"  {RED}gh CLI not authenticated.{NC}")
        cprint(f"  {YELLOW}Run: gh auth login --hostname github.com --git-protocol https{NC}")
        sys.exit(1)
    try:
        perms = subprocess.run(
            [gh_bin, "api", f"repos/{owner}/{repo}", "--jq", ".permissions.push"],
            capture_output=True, text=True, timeout=60, check=False,
        )
    except subprocess.TimeoutExpired:
        cprint(f"  {RED}gh permission check timed out after 60 s — set CPV_SKIP_GH_AUTH_CHECK=1 to bypass this gate.{NC}")
        sys.exit(1)
    if perms.returncode != 0 or perms.stdout.strip() != "true":
        active_login = ""
        for line in (status.stdout + status.stderr).splitlines():
            line = line.strip()
            if "account " in line and ("Logged in" in line or "Active" in line):
                m = re.search(r"account\s+(\S+)", line)
                if m:
                    active_login = m.group(1)
                    break
        login_str = f" '{active_login}'" if active_login else ""
        cprint(f"  {RED}gh user{login_str} has no push permission on {owner}/{repo}.{NC}")
        cprint(f"  {YELLOW}Diagnose:{NC}")
        cprint(f"  {YELLOW}  1. Ask the repo owner to add you as a collaborator with write access.{NC}")
        cprint(f"  {YELLOW}  2. If you have multiple gh accounts: gh auth status; gh auth switch{NC}")
        cprint(f"  {YELLOW}  3. If using a fine-grained token: ensure 'Contents: write' on this repo.{NC}")
        sys.exit(1)


# -- Semver --------------------------------------------------------------------

def parse_semver(version: str) -> tuple[int, int, int] | None:
    """Parse 'X.Y.Z' into (major, minor, patch)."""
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)$", version.strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3))

def bump_semver(current: str, bump_type: str) -> str | None:
    """Bump version by major/minor/patch. Returns new version string or None."""
    parsed = parse_semver(current)
    if not parsed:
        return None
    major, minor, patch = parsed
    if bump_type == "major":
        return f"{major + 1}.0.0"
    elif bump_type == "minor":
        return f"{major}.{minor + 1}.0"
    elif bump_type == "patch":
        return f"{major}.{minor}.{patch + 1}"
    return None


# -- Version readers/writers ---------------------------------------------------

def get_current_version(plugin_root: Path) -> str | None:
    """Read version from .claude-plugin/plugin.json."""
    pj = plugin_root / ".claude-plugin" / "plugin.json"
    if not pj.is_file():
        return None
    try:
        data = json.loads(pj.read_text(encoding="utf-8"))
        ver = data.get("version")
        return str(ver) if ver is not None else None
    except (json.JSONDecodeError, OSError):
        return None

def update_plugin_json(root: Path, new_ver: str) -> tuple[bool, str]:
    """Write version to .claude-plugin/plugin.json."""
    pj = root / ".claude-plugin" / "plugin.json"
    if not pj.is_file():
        return False, "plugin.json not found"
    try:
        data = json.loads(pj.read_text(encoding="utf-8"))
        data["version"] = new_ver
        pj.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return True, f"plugin.json -> {new_ver}"
    except (json.JSONDecodeError, OSError) as e:
        return False, f"plugin.json update failed: {e}"

def update_self_marketplace_json(root: Path, new_ver: str) -> tuple[bool, str]:
    """Write version to .claude-plugin/marketplace.json (Layout C — both metadata and self-entry)."""
    mp = root / ".claude-plugin" / "marketplace.json"
    if not mp.is_file():
        return False, "no marketplace.json (not Layout C)"
    try:
        data = json.loads(mp.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        return False, f"marketplace.json read failed: {e}"
    # Bump metadata.version if present
    metadata = data.get("metadata")
    if isinstance(metadata, dict):
        metadata["version"] = new_ver
    # Bump the self-entry's version (the entry whose name matches plugin.json's name AND source is "./")
    plugin_json_path = root / ".claude-plugin" / "plugin.json"
    plugin_name: str | None = None
    if plugin_json_path.is_file():
        try:
            pdata = json.loads(plugin_json_path.read_text(encoding="utf-8"))
            plugin_name = pdata.get("name")
        except (json.JSONDecodeError, OSError):
            plugin_name = None
    plugins = data.get("plugins")
    bumped_entry = False
    if isinstance(plugins, list):
        for entry in plugins:
            if not isinstance(entry, dict):
                continue
            entry_name = entry.get("name")
            entry_source = entry.get("source")
            is_self = (
                (entry_name == plugin_name or plugin_name is None)
                and entry_source in ("./", {"source": "directory", "path": "./"})
            )
            if is_self:
                entry["version"] = new_ver
                bumped_entry = True
                break
    try:
        mp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        return False, f"marketplace.json write failed: {e}"
    if bumped_entry:
        return True, f"marketplace.json (metadata + self-entry) -> {new_ver}"
    return True, f"marketplace.json (metadata only — no self-entry matched) -> {new_ver}"

def _project_block(content: str) -> tuple[int, int] | None:
    """Char span of the [project] table body, or None if absent.

    The project version lives in the [project] table. A whole-file first-match
    for `version = "..."` writes the WRONG version when a [tool.X] table with
    its own top-level `version` (e.g. [tool.commitizen]) precedes [project].
    When there is no [project] table (poetry keeps it under [tool.poetry]),
    return None so the caller falls back to the legacy whole-file first-match.
    """
    m = re.search(r'^\[project\]\s*$', content, re.MULTILINE)
    if not m:
        return None
    start = m.end()
    nxt = re.search(r'^\[', content[start:], re.MULTILINE)
    return start, (start + nxt.start() if nxt else len(content))

def update_pyproject_toml(root: Path, new_ver: str) -> tuple[bool, str]:
    """Write version to pyproject.toml."""
    pp = root / "pyproject.toml"
    if not pp.is_file():
        return False, "pyproject.toml not found"
    try:
        content = pp.read_text(encoding="utf-8")
        block = _project_block(content)
        if block is not None:
            lo, hi = block
            replaced = re.sub(
                r'^(version\s*=\s*")[^"]*(")',
                rf'\g<1>{new_ver}\2',
                content[lo:hi],
                count=1,
                flags=re.MULTILINE,
            )
            updated = content[:lo] + replaced + content[hi:]
        else:
            updated = re.sub(
                r'^(version\s*=\s*")[^"]*(")',
                rf'\g<1>{new_ver}\2',
                content,
                count=1,
                flags=re.MULTILINE,
            )
        if updated == content:
            return False, "pyproject.toml: version field not found"
        pp.write_text(updated, encoding="utf-8")
        return True, f"pyproject.toml -> {new_ver}"
    except OSError as e:
        return False, f"pyproject.toml update failed: {e}"

def update_python_versions(root: Path, new_ver: str) -> list[tuple[bool, str]]:
    """Update __version__ = '...' in all .py files under scripts/."""
    results: list[tuple[bool, str]] = []
    scripts_dir = root / "scripts"
    if not scripts_dir.is_dir():
        return results
    pattern = re.compile(r'^(__version__\s*=\s*["\'])([^"\']*)(["\']\s*)$', re.MULTILINE)
    for py_file in scripts_dir.rglob("*.py"):
        try:
            content = py_file.read_text(encoding="utf-8")
        except OSError:
            continue
        if not pattern.search(content):
            continue
        updated = pattern.sub(rf"\g<1>{new_ver}\3", content)
        if updated != content:
            py_file.write_text(updated, encoding="utf-8")
            results.append((True, f"{py_file.relative_to(root)} -> {new_ver}"))
    return results

def check_version_consistency(root: Path) -> tuple[bool, str]:
    """Verify all version sources match. Includes marketplace.json metadata
    and self-entry (Layout C) when present."""
    versions: dict[str, str | None] = {}

    # plugin.json
    pj = root / ".claude-plugin" / "plugin.json"
    if pj.is_file():
        try:
            versions["plugin.json"] = json.loads(pj.read_text(encoding="utf-8")).get("version")
        except (json.JSONDecodeError, OSError):
            versions["plugin.json"] = None

    # marketplace.json (Layout C) — both metadata.version and the self-entry's version
    mp = root / ".claude-plugin" / "marketplace.json"
    if mp.is_file():
        try:
            mp_data = json.loads(mp.read_text(encoding="utf-8"))
            md = mp_data.get("metadata")
            if isinstance(md, dict):
                versions["marketplace.json:metadata"] = md.get("version")
            plugins_arr = mp_data.get("plugins")
            if isinstance(plugins_arr, list):
                for entry in plugins_arr:
                    if not isinstance(entry, dict):
                        continue
                    src = entry.get("source")
                    if src == "./" or (
                        isinstance(src, dict) and src.get("source") == "directory" and src.get("path") == "./"
                    ):
                        versions["marketplace.json:self-entry"] = entry.get("version")
                        break
        except (json.JSONDecodeError, OSError):
            versions["marketplace.json"] = None

    # pyproject.toml — read from the [project] table body when present, else
    # fall back to the whole-file first-match (poetry-style layouts).
    pp = root / "pyproject.toml"
    if pp.is_file():
        pp_text = pp.read_text(encoding="utf-8")
        blk = _project_block(pp_text)
        hay = pp_text[blk[0]:blk[1]] if blk is not None else pp_text
        m = re.search(r'^version\s*=\s*"([^"]*)"', hay, re.MULTILINE)
        versions["pyproject.toml"] = m.group(1) if m else None

    found = {k: v for k, v in versions.items() if v is not None}
    if not found:
        return False, "No version sources found"
    unique = set(found.values())
    if len(unique) == 1:
        return True, f"All versions match: {unique.pop()}"
    details = ", ".join(f"{k}={v}" for k, v in found.items())
    return False, f"Version mismatch: {details}"

def _sync_uv_lock(root: Path) -> None:
    """Re-resolve ``uv.lock`` against the freshly-bumped ``pyproject.toml``.

    Without this, every release leaves ``uv.lock`` stale by one version
    (``pyproject.toml`` says e.g. ``2.66.2`` but ``uv.lock`` still pins the
    root package at ``2.66.1``). The NEXT publish then runs an outer
    ``uv run``/``uv lock``/``uv sync`` which re-syncs that single root-version
    line in place, DIRTYING the working tree — and Gate 1 (clean-tree check)
    aborts that publish before it does anything (issue #149). Co-locating the
    sync in do_bump (the only place pyproject.toml is written) guarantees the
    lock can never be stale after a successful bump. Idempotent; silently
    skipped when neither ``uv`` nor ``uv.lock`` is present (plugins authored
    without uv, or a host where uv isn't installed). ``check=False`` so a uv
    hiccup degrades to a no-op instead of aborting the bump.
    """
    if not (root / "uv.lock").is_file():
        return
    if shutil.which("uv") is None:
        return
    run(["uv", "lock"], root, check=False)

def do_bump(root: Path, new_ver: str, dry_run: bool = False) -> bool:
    """Orchestrate all version updates. Detects Layout C (marketplace.json at repo root)
    and bumps both manifests atomically when present."""
    cprint(f"\n{BOLD}Bumping to {new_ver}{' (dry-run)' if dry_run else ''}{NC}")

    is_layout_c = (root / ".claude-plugin" / "marketplace.json").is_file()

    if dry_run:
        cprint(f"  Would update plugin.json -> {new_ver}")
        if is_layout_c:
            cprint(f"  Would update marketplace.json (metadata + self-entry, Layout C) -> {new_ver}")
        cprint(f"  Would update pyproject.toml -> {new_ver}")
        cprint(f"  Would update __version__ vars -> {new_ver}")
        return True

    ok1, msg1 = update_plugin_json(root, new_ver)
    cprint(f"  {'OK' if ok1 else 'FAIL'}: {msg1}")

    ok_mp = True
    if is_layout_c:
        ok_mp, msg_mp = update_self_marketplace_json(root, new_ver)
        cprint(f"  {'OK' if ok_mp else 'FAIL'}: {msg_mp}")

    ok2, msg2 = update_pyproject_toml(root, new_ver)
    cprint(f"  {'OK' if ok2 else 'FAIL'}: {msg2}")

    py_results = update_python_versions(root, new_ver)
    for ok, msg in py_results:
        cprint(f"  {'OK' if ok else 'FAIL'}: {msg}")

    ok = ok1 and ok2 and ok_mp
    if ok:
        # Bump succeeded — bring uv.lock's root version along so the
        # post-publish tree is clean and the NEXT publish's outer `uv run`
        # doesn't re-sync uv.lock and trip Gate 1 (issue #149).
        _sync_uv_lock(root)
    return ok


# -- Hook installer ------------------------------------------------------------

def install_hook(root: Path) -> int:
    """Copy the git-hooks/ hooks (pre-push, pre-commit, commit-msg, prepare-commit-msg) into .git/hooks/ and set core.hooksPath."""
    cprint(f"\n{BOLD}Installing git hooks...{NC}")
    git_dir = root / ".git"
    if not git_dir.is_dir():
        cprint(f"  {RED}.git/ not found — is this a git repository?{NC}")
        return 1
    hooks_dir = git_dir / "hooks"
    hooks_dir.mkdir(parents=True, exist_ok=True)
    for hook_name in ("pre-push", "pre-commit", "commit-msg", "prepare-commit-msg"):
        source = root / "git-hooks" / hook_name
        if not source.is_file():
            cprint(f"  {RED}git-hooks/{hook_name} not found{NC}")
            return 1
        dest = hooks_dir / hook_name
        shutil.copy2(source, dest)
        dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        cprint(f"  {GREEN}Installed: git-hooks/{hook_name} -> .git/hooks/{hook_name}{NC}")
    # Also set core.hooksPath so git finds hooks in git-hooks/ directly
    subprocess.run([exe("git"), "config", "core.hooksPath", "git-hooks"],
                   cwd=str(root), check=False)
    cprint(f"  {GREEN}Set git config core.hooksPath = git-hooks{NC}")
    return 0


def _get_origin_slug(root: Path) -> str | None:
    """Return OWNER/REPO parsed from the current repo's origin remote, or None."""
    try:
        r = subprocess.run(
            [exe("git"), "config", "--get", "remote.origin.url"],
            capture_output=True, text=True, cwd=str(root), check=False,
            env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0 or not r.stdout.strip():
        return None
    url = r.stdout.strip()
    # Handle git@github.com:OWNER/REPO.git and https://github.com/OWNER/REPO.git
    if url.startswith("git@"):
        _, _, path = url.partition(":")
    elif "//" in url:
        _, _, path = url.partition("//")
        # path is now "github.com/OWNER/REPO.git"
        path = path.split("/", 1)[1] if "/" in path else ""
    else:
        return None
    if path.endswith(".git"):
        path = path[:-4]
    parts = path.strip("/").split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        return None
    return f"{parts[0]}/{parts[1]}"


def install_branch_rules(root: Path) -> int:
    """Apply the cpv-branch-rules ruleset to the repo's GitHub origin.

    Auto-detects the OWNER/REPO slug from `git config remote.origin.url` and
    shells out to `uvx cpv-setup-branch-rules` so downstream plugins do not
    need to vendor setup_branch_rules.py locally. This is the server-side
    gate that enforces CI as a required status check — the local pre-push
    hook alone is bypassable with `git push --no-verify`, but a ruleset is
    enforced by GitHub itself.
    """
    cprint(f"\\n{BOLD}Installing branch-protection ruleset...{NC}")
    slug = _get_origin_slug(root)
    if slug is None:
        cprint(f"  {RED}Could not read origin remote URL — skipping.{NC}")
        cprint(f"  {YELLOW}Set `git remote add origin <url>` first, then retry.{NC}")
        return 1
    cprint(f"  Target repo: {slug}")
    try:
        r = subprocess.run(
            [
                exe("uvx"),
                "--from",
                _cpv_spec(),
                "--with",
                "pyyaml",
                "cpv-setup-branch-rules",
                slug,
            ],
            cwd=str(root),
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        cprint(f"  {RED}uvx call failed: {exc}{NC}")
        return 1
    if r.returncode != 0:
        cprint(f"  {RED}cpv-setup-branch-rules exited with code {r.returncode}{NC}")
        return r.returncode
    cprint(f"  {GREEN}Branch rules applied to {slug}.{NC}")
    return 0


# -- Gate mode (pre-push quality checks) --------------------------------------

def _get_process_ancestry(max_depth: int = 30) -> list[tuple[int, str]]:
    """Walk parent processes via ps(1). Returns [(pid, cmdline), ...] closest-first.

    Used by the orchestrator check to verify that scripts/publish.py is an
    ancestor of the current pre-push gate invocation. Process ancestry is
    non-spoofable (unlike env vars, which a user could set with
    `CPV_PIPELINE=1 git push`).
    """
    ancestry: list[tuple[int, str]] = []
    pid = os.getpid()
    seen: set[int] = set()
    for _ in range(max_depth):
        if pid in seen or pid <= 0:
            break
        seen.add(pid)
        try:
            r = subprocess.run(
                [exe("ps"), "-p", str(pid), "-o", "ppid=,args="],
                capture_output=True, text=True, timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            return []
        if r.returncode != 0:
            break
        line = r.stdout.strip()
        if not line:
            break
        parts = line.split(None, 1)
        if not parts:
            break
        try:
            ppid = int(parts[0])
        except ValueError:
            break
        cmdline = parts[1] if len(parts) > 1 else ""
        ancestry.append((pid, cmdline))
        if ppid <= 1:
            break
        pid = ppid
    return ancestry


def _called_by_publish_orchestrator(root: Path) -> bool:
    """Verify that scripts/publish.py (in publish mode, NOT --gate) is an ancestor.

    Expected chain for an orchestrated push:
        publish.py --patch|--minor|--major   (orchestrator)
          └─ git push
              └─ git (runs pre-push hook)
                  └─ sh (hook script)
                      └─ publish.py --gate   (this process)

    Walk the parent chain. At least one ancestor must be scripts/publish.py
    WITHOUT the --gate flag (that is, a publish orchestrator — not our own
    gate-mode re-entry).
    """
    expected_abs = str((root / "scripts" / "publish.py").resolve())
    expected_rel = "scripts/publish.py"
    for _, cmdline in _get_process_ancestry():
        if "publish.py" not in cmdline:
            continue
        if "--gate" in cmdline:
            continue
        if expected_abs in cmdline or expected_rel in cmdline:
            return True
    return False


# TRDD-QW7K3M2V: this repo is public and 3 personal e-mail addresses already sit in
# 12 files in history (owner ruling: don't scrub the past, just stop it recurring).
# So the lint only ever looks at lines ADDED since the remote default branch, and
# the allow-list below must never contain an actual address.
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_EMAIL_ALLOWED_DOMAIN_SUFFIXES = (
    "users.noreply.github.com", ".local", ".test", ".example", ".invalid", ".localhost",
)
_EMAIL_ALLOWED_DOMAINS_EXACT = {"example.com", "example.org", "example.net"}
_EMAIL_ALLOWED_LOCAL_PARTS = {"noreply", "no-reply"}


def _added_lines_since(root: Path, base_ref: str) -> list[tuple[str, int, str]]:
    """Every line HEAD adds relative to `base_ref`, as (path, new_line_no, text).

    Hand-parses `git diff --unified=0` (three-dot merge-base range) instead of
    pulling in a diff-parsing dependency — the unified-diff hunk-header format
    (`@@ -a,b +c,d @@`) is small and stable. Binary files and file deletions are
    skipped (no `text` to lint).
    """
    try:
        r = subprocess.run(
            [exe("git"), "diff", "--unified=0", "--no-color", f"{base_ref}...HEAD"],
            capture_output=True, text=True, cwd=str(root), timeout=60,
            env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if r.returncode != 0 or not r.stdout:
        return []
    out: list[tuple[str, int, str]] = []
    current_path: str | None = None
    next_line_no = 0
    for line in r.stdout.splitlines():
        if line.startswith("+++ "):
            fpath = line[len("+++ "):]
            current_path = None if fpath == "/dev/null" else fpath.removeprefix("b/")
            continue
        if line.startswith("Binary files"):
            current_path = None
            continue
        if line.startswith("@@"):
            m = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
            if m:
                next_line_no = int(m.group(1))
            continue
        if current_path is None or line.startswith("---"):
            continue
        if line.startswith("+"):
            out.append((current_path, next_line_no, line[1:]))
            next_line_no += 1
    return out


def _base_ref_email_addresses(root: Path, base_ref: str, path: str) -> set[str]:
    """Every e-mail address already present in `path` AS OF `base_ref`.

    PER FILE, deliberately (review-fork finding, 2026-09-02): a repo-wide set would
    let an address that lives only in a frozen terminal card be pasted into any NEW
    file unchallenged — the exact "no new file introduces a raw address" case the
    owner's ruling exists to stop. Per file, a modified line that merely carries an
    address forward unchanged is still not a new disclosure, while the same address
    landing in a file that never held it is. `git show` reads the ref's blob directly
    — no checkout. A path absent from the ref (new file) has no known addresses; a
    git hiccup degrades to an empty set, which errs toward FLAGGING, never toward
    waving a disclosure through.
    """
    try:
        r = subprocess.run(
            [exe("git"), "show", f"{base_ref}:{path}"],
            capture_output=True, text=True, cwd=str(root), timeout=30,
            env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    if r.returncode != 0:
        return set()
    return {m.group(0) for m in _EMAIL_RE.finditer(r.stdout)}


def _personal_email_hits(
    lines: list[tuple[str, int, str]],
    known_for: Callable[[str], frozenset[str]] = lambda _: frozenset(),
) -> list[tuple[str, int, str]]:
    """Flag added e-mail addresses whose domain isn't an allow-listed placeholder.

    `known_for(path)` returns the addresses `path` already held pre-change (see
    `_base_ref_email_addresses`) — a modified line that keeps one of THOSE isn't a
    NEW disclosure, so it's skipped even though it sits on an added line. Any other
    file, including a brand-new one, starts with nothing known.

    Returns MASKED addresses only (`f***@domain`) — the gate's own BLOCKED output
    must never echo a full address, since it can land in a log.
    """
    hits: list[tuple[str, int, str]] = []
    for path, lineno, text in lines:
        for m in _EMAIL_RE.finditer(text):
            addr = m.group(0)
            if addr in known_for(path):
                continue
            local, _, domain = addr.rpartition("@")
            domain_l = domain.lower()
            if local.lower() in _EMAIL_ALLOWED_LOCAL_PARTS:
                continue
            if domain_l in _EMAIL_ALLOWED_DOMAINS_EXACT:
                continue
            if any(domain_l.endswith(suf) for suf in _EMAIL_ALLOWED_DOMAIN_SUFFIXES):
                continue
            hits.append((path, lineno, f"{addr[0]}***@{domain}"))
    return hits


def _gate_validate(root: Path) -> int:
    """Push gate G3: run the strict remote CPV validator; return 1 when blocked, 0 when passed."""
    # Gate 3: Validate via REMOTE CPV validator. MANDATORY — no skip, no exceptions.
    # CORNERSTONE: a plugin cannot be pushed unless validation passes with 0
    # blocking issues (WARNING allowed). The validator is ALWAYS fetched from
    # GitHub so a tampered local copy cannot weaken the rules.
    cprint(f"\n{BLUE}[G3] Validating plugin (remote CPV)...{NC}")
    if not shutil.which("uvx"):
        cprint(f"  {RED}BLOCKED: uvx not found on PATH.{NC}")
        return 1
    ve, skipped = run_cpv_strict(
        ["uvx", "--from",
         _cpv_spec(),
         "--with", "pyyaml",
         "cpv-remote-validate", "plugin", ".", "--strict"],
        root, timeout=_CPV_TIMEOUT_SEC)
    # WHY any non-zero blocks (TRDD-QQZP2L16): the validator exits 0 when it finds only
    # warnings, and 1-4 for CRITICAL, MAJOR, MINOR, NIT. Any other code means it gave no
    # verdict (124 is its own 30-minute abort, negative is a signal), so nothing was proven.
    # This used to let 5 and above through as "warnings".
    if ve != 0:
        labels = {1: "CRITICAL", 2: "MAJOR", 3: "MINOR", 4: "NIT"}
        reason = f"{labels[ve]} issues found" if ve in labels else f"the validator gave no verdict (exit {ve})"
        cprint(f"  {RED}BLOCKED: {reason}{NC}")
        return 1
    if skipped:
        cprint(f"  {RED}{_CPV_SKIPPED_BLOCKED_MSG}{NC}")
        for line in skipped:
            cprint(f"  {RED}{line}{NC}")
        return 1
    cprint(f"  {GREEN}Validation passed (0 blocking issues).{NC}")
    return 0
def run_gate(root: Path) -> int:
    """Pre-push gate: blocks on any quality issue. Returns 0 if clean."""
    cprint(f"\n{BOLD}Pre-push gate checks{NC}\n")

    # Gate 0: Orchestrator check — only publish.py may trigger a push.
    # Prevents a user from running `git push` directly and bypassing the
    # version-bump / changelog / tag / release pipeline. Uses process
    # ancestry (non-spoofable), NOT env vars.
    cprint(f"{BLUE}[G0] Checking push orchestrator...{NC}")
    if not _called_by_publish_orchestrator(root):
        cprint("")
        cprint(f"  {RED}========================================{NC}")
        cprint(f"  {RED}  BLOCKED: Direct push not allowed{NC}")
        cprint(f"  {RED}  This pre-push hook only accepts pushes{NC}")
        cprint(f"  {RED}  initiated by scripts/publish.py.{NC}")
        cprint(f"  {RED}  Run one of:{NC}")
        cprint(f"  {RED}    uv run python scripts/publish.py --patch{NC}")
        cprint(f"  {RED}    uv run python scripts/publish.py --minor{NC}")
        cprint(f"  {RED}    uv run python scripts/publish.py --major{NC}")
        cprint(f"  {RED}========================================{NC}")
        return 1
    cprint(f"  {GREEN}Orchestrated by publish.py.{NC}")

    # Gate 1: Version bump check — local vs remote
    # Resolves origin/HEAD dynamically so the gate works on both `main` and
    # `master` default branches (and any other name). If none of the
    # candidates return a remote plugin.json, it's a first push and we allow.
    cprint(f"\n{BLUE}[G1] Checking version bump...{NC}")
    local_ver = get_current_version(root)
    # Hoisted out of the `if local_ver:` block: [G1b] below reads `matched_ref`
    # on every path, so it must be bound even when there is no local version.
    remote_ver: str | None = None
    matched_ref: str | None = None
    if local_ver:
        # Try origin/HEAD first (most reliable), then explicit main/master
        candidates: list[str] = []
        try:
            sym = subprocess.run(
                [exe("git"), "symbolic-ref", "refs/remotes/origin/HEAD"],
                capture_output=True, text=True, cwd=str(root), timeout=10,
                env=_readonly_git_env(),
            )
            if sym.returncode == 0 and sym.stdout.strip():
                # Output looks like "refs/remotes/origin/main"
                branch = sym.stdout.strip().split("/")[-1]
                candidates.append(f"origin/{branch}")
        except (OSError, subprocess.SubprocessError):
            pass
        for fallback in ("origin/main", "origin/master"):
            if fallback not in candidates:
                candidates.append(fallback)
        for ref in candidates:
            try:
                r = subprocess.run(
                    [exe("git"), "show", f"{ref}:.claude-plugin/plugin.json"],
                    capture_output=True, text=True, cwd=str(root), timeout=10,
                    env=_readonly_git_env(),
                )
            except (OSError, subprocess.SubprocessError):
                continue
            if r.returncode == 0 and r.stdout:
                try:
                    data = json.loads(r.stdout)
                    rv = data.get("version")
                    if isinstance(rv, str):
                        remote_ver = rv
                        matched_ref = ref
                        break
                except json.JSONDecodeError:
                    continue
        if remote_ver is None:
            cprint(f"  {YELLOW}No remote plugin.json found (first push?) — skipping version-bump check.{NC}")
        elif local_ver == remote_ver:
            cprint(f"  {RED}BLOCKED: Version not bumped — local {local_ver} == {matched_ref} {remote_ver}{NC}")
            return 1
        else:
            cprint(f"  {GREEN}Version bump OK: {remote_ver} → {local_ver} (via {matched_ref}){NC}")

    # Gate 1b: Personal-address lint — TRDD-QW7K3M2V. The repo is public and
    # already carries 3 personal addresses in history (owner ruled: don't scrub
    # the past, just block it recurring), so this only checks lines ADDED since
    # the remote default branch, never the whole tree.
    cprint(f"\n{BLUE}[G1b] Personal-address lint...{NC}")
    base_ref: str | None = matched_ref if local_ver and matched_ref else None
    if base_ref is None:
        for fallback in ("origin/main", "origin/master"):
            try:
                rv = subprocess.run(
                    [exe("git"), "rev-parse", "--verify", fallback],
                    capture_output=True, text=True, cwd=str(root), timeout=10,
                    env=_readonly_git_env(),
                )
            except (OSError, subprocess.SubprocessError):
                continue
            if rv.returncode == 0:
                base_ref = fallback
                break
    if base_ref is None:
        cprint(f"  {YELLOW}No remote ref found (first push?) — skipping personal-address lint.{NC}")
    else:
        known_cache: dict[str, frozenset[str]] = {}
        known_ref: str = base_ref  # a plain str for the default below; mypy 1.19 keeps the Optional type of a narrowed name in a default

        def _known_for(path: str, _ref: str = known_ref) -> frozenset[str]:
            if path not in known_cache:
                known_cache[path] = frozenset(_base_ref_email_addresses(root, _ref, path))
            return known_cache[path]

        email_hits = _personal_email_hits(_added_lines_since(root, base_ref), _known_for)
        if email_hits:
            for hit_path, hit_line, masked in email_hits:
                cprint(f"  {RED}BLOCKED: personal e-mail address introduced — {hit_path}:{hit_line} {masked}{NC}")
            cprint(
                f"  {RED}Redact it the way the repo already does, e.g. `fmu***`; "
                f"addresses already in history are out of scope for this gate.{NC}"
            )
            return 1
        cprint(f"  {GREEN}No personal address introduced since {base_ref}.{NC}")

    # Gate 2: Lint with ruff. MANDATORY — missing scripts/ dir is a BLOCK.
    cprint(f"\n{BLUE}[G2] Linting...{NC}")
    scripts_dir = root / "scripts"
    if not scripts_dir.is_dir():
        cprint(f"  {RED}BLOCKED: scripts/ directory missing — cannot lint.{NC}")
        return 1
    lint_result = subprocess.run(
        [exe("uv"), "run", "ruff", "check", "scripts/"],
        cwd=str(root), timeout=120)
    if lint_result.returncode != 0:
        cprint(f"  {RED}BLOCKED: Lint issues found{NC}")
        return 1
    cprint(f"  {GREEN}Lint passed.{NC}")

    # Gate 2b: Copy-paste detection (jscpd) — GATE-ONLY; no workflow runs it.
    # CI's Lint job fails on jscpd duplication over the .jscpd.json threshold; surface it locally
    # BEFORE the bump/tag/push. jscpd needs Node/npx; if it cannot be obtained, DEGRADE to a
    # non-blocking WARNING — and NOTHING else enforces it (no workflow runs jscpd),
    # for the copy-paste dimension (issue #143). NEVER false-block a push on a tool-install failure.
    cprint(f"\n{BLUE}[G2b] Copy-paste check (jscpd, gate-only)...{NC}")
    jscpd_bin = shutil.which("jscpd")
    # Resolve npx ONCE into a variable so mypy narrows it (a second
    # shutil.which("npx") call INSIDE the list keeps the element typed
    # `str | None`, making base_cmd `list[str | None]` → subprocess.run
    # [arg-type] under --strict). issue #151.
    npx_bin = shutil.which("npx")
    base_cmd = [jscpd_bin] if jscpd_bin else ([npx_bin, "--yes", "jscpd"] if npx_bin else None)
    if base_cmd is None:
        cprint(f"  {YELLOW}WARNING: jscpd/npx not found — copy-paste check SKIPPED locally.{NC}")
        cprint(f"  {YELLOW}NOTHING ELSE ENFORCES IT: no workflow runs jscpd or Mega-Linter")
        cprint(f"  {YELLOW}(verified 2026-09-04). Skipping here means the .jscpd.json threshold")
        cprint(f"  {YELLOW}is unchecked anywhere. Install Node/npx to actually run it.{NC}")
    else:
        # Probe distinguishes 'jscpd unavailable/uninstallable' (WARN) from 'jscpd ran, found dupes' (BLOCK).
        probe = subprocess.run(base_cmd + ["--version"], cwd=str(root),
                               capture_output=True, text=True, timeout=180)
        if probe.returncode != 0:
            cprint(f"  {YELLOW}WARNING: jscpd could not run (npx fetch/install failed) — SKIPPED locally.{NC}")
            cprint(f"  {YELLOW}NOTHING ELSE ENFORCES IT — no workflow runs jscpd (issue #143).{NC}")
        else:
            cp = subprocess.run(base_cmd + ["."], cwd=str(root), timeout=300).returncode
            if cp != 0:
                cprint(f"  {RED}BLOCKED: jscpd found copy-paste duplication over the .jscpd.json threshold{NC}")
                cprint(f"  {RED}(gate-only; CI runs no jscpd). Reduce duplication or raise the threshold in .jscpd.json.{NC}")
                return 1
            cprint(f"  {GREEN}Copy-paste check passed.{NC}")

    # Gate 2c: Workflow-syntax lint (actionlint) — PARITY with ci.yml Lint job.
    # CI runs actionlint on .github/workflows/*; surface a workflow-syntax error
    # locally BEFORE the bump/tag/push. actionlint is a single static binary; if it
    # is not on PATH, DEGRADE to a non-blocking WARNING — and NOTHING else enforces it
    # green gate then does NOT guarantee green CI for the workflow-syntax dimension.
    # NEVER false-block a push on a missing-tool case (the issue #143 pattern).
    cprint(f"\n{BLUE}[G2c] Workflow lint (actionlint, gate-only)...{NC}")
    wf_dir = root / ".github" / "workflows"
    has_workflows = wf_dir.is_dir() and (any(wf_dir.glob("*.yml")) or any(wf_dir.glob("*.yaml")))
    actionlint_bin = shutil.which("actionlint")
    if not has_workflows:
        cprint(f"  {GREEN}No workflows to lint — skipped.{NC}")
    elif actionlint_bin is None:
        cprint(f"  {YELLOW}WARNING: actionlint not found — workflow lint SKIPPED locally.{NC}")
        cprint(f"  {YELLOW}CI's Lint job WILL enforce it. A green gate does NOT guarantee green CI")
        cprint(f"  {YELLOW}for the workflow-syntax dimension. Install actionlint for full parity.{NC}")
    else:
        al = subprocess.run([actionlint_bin], cwd=str(root), timeout=120).returncode
        if al != 0:
            cprint(f"  {RED}BLOCKED: actionlint found workflow-syntax errors (gate-only; CI runs no actionlint).{NC}")
            return 1
        cprint(f"  {GREEN}Workflow lint passed.{NC}")

    # Gate 2d: Static type-check (mypy) — PARITY with ci.yml Lint job
    # (`uv run mypy scripts/ --ignore-missing-imports`). Surface a type error
    # locally BEFORE the bump/tag/push. A `--version` probe distinguishes
    # 'mypy unavailable' (WARN + skip, never false-block) from 'mypy ran, found
    # errors' (BLOCK) — the issue #143 degrade-gracefully pattern.
    cprint(f"\n{BLUE}[G2d] Type-check (mypy, gate-only)...{NC}")
    mypy_bin = shutil.which("mypy")
    mypy_cmd = [mypy_bin] if mypy_bin else (["uv", "run", "mypy"] if shutil.which("uv") else None)
    if mypy_cmd is None:
        cprint(f"  {YELLOW}WARNING: mypy/uv not found — type-check SKIPPED locally.{NC}")
        cprint(f"  {YELLOW}CI's Lint job WILL enforce it; a green gate does NOT guarantee green CI for types.{NC}")
    else:
        probe = subprocess.run(mypy_cmd + ["--version"], cwd=str(root),
                               capture_output=True, text=True, timeout=120)
        if probe.returncode != 0:
            cprint(f"  {YELLOW}WARNING: mypy could not run — type-check SKIPPED locally.{NC}")
            cprint(f"  {YELLOW}CI's Lint job WILL enforce it; green gate != green CI for types.{NC}")
        else:
            mt = subprocess.run(mypy_cmd + ["scripts/", "--ignore-missing-imports"],
                                cwd=str(root), timeout=300).returncode
            if mt != 0:
                cprint(f"  {RED}BLOCKED: mypy found type errors in scripts/ (gate-only; CI runs pyright instead).{NC}")
                return 1
            cprint(f"  {GREEN}Type-check passed.{NC}")

    # Gate 2e: compiled-component build gates (Rust/Go/.NET/Swift/Zig) -- issue #175.
    # Self-detecting + table-driven: for each language, glob its manifest in the tree
    # (a checked-out build-source submodule, or an in-tree component). No manifest ->
    # clean skip. Manifest present but toolchain absent -> WARN+skip (CI / the build
    # pipeline backstops it); toolchain ran + a command failed -> BLOCK. Mirrors the
    # G2b/G2c/G2d degrade-if-absent idiom so a missing toolchain never false-blocks a
    # push. Only Rust + Go get a test command (cargo test / go test are no-ops on zero
    # tests); the others are build-only (their test runners error on "no tests", which
    # would be a false block) -- CI runs the full per-language test matrix.
    cprint(f"\n{BLUE}[G2e] Compiled-component build gates (issue #175)...{NC}")
    _compiled_skip = {"target", ".git", "node_modules", ".venv", "vendor",
                      "dist", "build", "obj", "zig-out", "zig-cache", ".zig-cache"}

    def _git_ignored(paths):
        """The subset of `paths` git IGNORES. Empty set when git can't answer (fail-open).

        WHY THIS GATE NEEDS IT (2026-08-29): discovery was a bare `rglob` filtered only by a
        directory-NAME skip list, so it reached into `downloads_dev/` — a gitignored scratch dir
        holding a THIRD-PARTY crate vendored for reading — and ran `clippy -D warnings` on it.
        Someone else's lint debt then blocked this repo's push, on code the plugin does not ship,
        cannot fix, and must not modify (see how-to-fix-issues-of-other-projects).

        `git check-ignore` is the right predicate rather than more skip-list names: this gate
        exists for components the plugin SHIPS, git is the authority on what ships, and a name
        list needs a new entry for every scratch dir anyone ever invents. It also keeps the
        build-source SUBMODULE case working, which a tracked-files test would break — a
        submodule's contents are not tracked by the parent repo, but they are not ignored either.
        """
        if not paths:
            return set()
        try:
            proc = subprocess.run(
                [exe("git"), "check-ignore", "--stdin"],
                cwd=str(root),
                input="\n".join(str(p) for p in paths),
                capture_output=True,
                text=True,
                timeout=60,
                # READ-ONLY git call → GIT_OPTIONAL_LOCKS=0 (janitor#245). Without it this
                # can take .git/index.lock for an optional stat-cache write-back and kill
                # this very pipeline's later commit/push. The repo's own guard test caught
                # the first draft of this call missing it.
                env=_readonly_git_env(),
            )
        except (OSError, subprocess.SubprocessError):
            return set()  # fail-open: never block a push because git was unavailable
        return {line.strip() for line in proc.stdout.splitlines() if line.strip()}

    def _find_manifests(pattern):
        candidates = [
            m for m in root.rglob(pattern)
            if not any(part in _compiled_skip for part in m.relative_to(root).parts)
        ]
        ignored = _git_ignored(candidates)
        found = [m for m in candidates if str(m) not in ignored and str(m.relative_to(root)) not in ignored]
        # Keep only top-level manifests: a workspace/module root covers its members, so
        # a nested manifest inside another matched manifest dir is not run standalone.
        return [m for m in found if not any(o is not m and o.parent in m.parents for o in found)]

    # (label, manifest glob, toolchain, builder(manifest) -> [(cmd, cwd), ...])
    _compiled_gates = [
        ("Rust", "Cargo.toml", "cargo", lambda m: [
            (["cargo", "clippy", "--manifest-path", str(m), "--all-targets", "--", "-D", "warnings"], str(root)),
            (["cargo", "test", "--manifest-path", str(m)], str(root)),
        ]),
        ("Go", "go.mod", "go", lambda m: [
            (["go", "vet", "./..."], str(m.parent)),
            (["go", "build", "./..."], str(m.parent)),
            (["go", "test", "./..."], str(m.parent)),
        ]),
        ("C#/.NET", "*.csproj", "dotnet", lambda m: [
            (["dotnet", "build", str(m)], str(root)),
        ]),
        ("Swift", "Package.swift", "swift", lambda m: [
            (["swift", "build"], str(m.parent)),
        ]),
        ("Zig", "build.zig", "zig", lambda m: [
            (["zig", "build"], str(m.parent)),
        ]),
    ]
    _saw_compiled = False
    for _label, _pattern, _tool, _builder in _compiled_gates:
        _manifests = _find_manifests(_pattern)
        if not _manifests:
            continue
        _saw_compiled = True
        if shutil.which(_tool) is None:
            cprint(f"  {YELLOW}WARNING: {_label} component(s) present but `{_tool}` not found -- {_label} build SKIPPED locally.{NC}")
            cprint(f"  {YELLOW}CI / the build pipeline WILL build it; a green gate does NOT guarantee green CI for {_label}.{NC}")
            continue
        for _manifest in _manifests:
            _rel = _manifest.relative_to(root)
            for _cmd, _cwd in _builder(_manifest):
                _shown = " ".join(_cmd)
                try:
                    _rc = subprocess.run(_cmd, cwd=_cwd, timeout=1200).returncode
                except subprocess.TimeoutExpired:
                    cprint(f"  {YELLOW}WARNING: `{_shown}` timed out (>1200s) for {_rel} -- SKIPPED locally; CI backstops.{NC}")
                    break
                if _rc != 0:
                    cprint(f"  {RED}BLOCKED: `{_shown}` failed for {_rel}.{NC}")
                    return 1
        cprint(f"  {GREEN}{_label} build passed ({len(_manifests)} component(s)).{NC}")

    # C/C++: build systems are non-uniform (CMake/Make/Meson/Autotools/Bazel...) with no
    # single false-block-safe local command, and a build depends on system libraries the
    # author machine may lack. So the local gate DETECTS + NOTES (never blocks) -- the
    # plugin build workflow (controlled toolchain) is the authoritative C/C++ builder, and
    # RC-SHIP-BINARY-ONLY (in the remote validator, G3) still enforces the ship-only-binary
    # canon for C/C++.
    def _tree_has(pattern):
        return any(
            not any(part in _compiled_skip for part in p.relative_to(root).parts)
            for p in root.rglob(pattern)
        )

    _cxx_src = any(_tree_has(x) for x in ("*.c", "*.cc", "*.cpp", "*.cxx"))
    _cxx_build = any(_tree_has(x) for x in ("CMakeLists.txt", "Makefile", "meson.build", "configure.ac"))
    if _cxx_src and _cxx_build:
        _saw_compiled = True
        cprint(f"  {YELLOW}NOTE: C/C++ component detected -- its build is authoritative in CI (controlled")
        cprint(f"  {YELLOW}toolchain); the local gate skips non-uniform C/C++ build systems to avoid a")
        cprint(f"  {YELLOW}false block on a missing system dependency. RC-SHIP-BINARY-ONLY still applies.{NC}")

    if not _saw_compiled:
        cprint(f"  {GREEN}No compiled component (Rust/Go/C/C++/.NET/Swift/Zig) -- skipped.{NC}")

    # Gate 2f: Shell lint (shellcheck) -- issue #175.
    # Self-detecting: runs ONLY when the plugin SHIPS shell scripts (*.sh / *.bash).
    # No shell -> skip. Shell present but `shellcheck` absent -> WARN+skip (CI's
    # nothing backstops it — ci.yml's own "Lint shell scripts" step runs shellcheck on
    # only two files); shellcheck ran + found issues -> BLOCK.
    #
    # Gitignored paths are excluded for the same reason as G2e (2026-08-29): this gate exists
    # for PARITY with CI, and CI only ever sees TRACKED files. Scanning `scripts_dev/` made the
    # local gate STRICTER than the CI it mirrors, so it blocked a real push on a dated backup
    # script — a false block by construction, since nothing there can ever fail CI.
    cprint(f"\n{BLUE}[G2f] Shell lint (shellcheck, issue #175)...{NC}")
    _shell_candidates = [
        s for s in list(root.rglob("*.sh")) + list(root.rglob("*.bash"))
        if not any(part in _compiled_skip for part in s.relative_to(root).parts)
    ]
    _shell_ignored = _git_ignored(_shell_candidates)
    _shell_scripts = [
        s for s in _shell_candidates
        if str(s) not in _shell_ignored and str(s.relative_to(root)) not in _shell_ignored
    ]
    if not _shell_scripts:
        cprint(f"  {GREEN}No shell scripts -- skipped.{NC}")
    elif shutil.which("shellcheck") is None:
        cprint(f"  {YELLOW}WARNING: shell scripts present but `shellcheck` not found -- shell lint SKIPPED locally.{NC}")
        cprint(f"  {YELLOW}CI only shellchecks two named files, so most shell goes UNCHECKED.{NC}")
    else:
        sc = subprocess.run(
            [exe("shellcheck"), *[str(s) for s in sorted(_shell_scripts)]],
            cwd=str(root), timeout=180).returncode
        if sc != 0:
            cprint(f"  {RED}BLOCKED: shellcheck found issues (CI runs a plain shellcheck step).{NC}")
            return 1
        cprint(f"  {GREEN}Shell lint passed ({len(_shell_scripts)} script(s)).{NC}")

    # Gate 3: Validate via REMOTE CPV validator. MANDATORY (see _gate_validate).
    if _gate_validate(root):
        return 1

    # Gate 3b: secret-shield + liveness mod tests (TRDD-3GP0D06D, TRDD-KADV0ZO6). MANDATORY, fail-closed, no WARN-skip.
    # WHY before G4 pytest: ~5 s, and patterns.test.ts:661/:664 (timing ratio) is load-sensitive,
    # so it runs on the quietest host the gate offers, not after the full pytest suite.
    cprint(f"\n{BLUE}[G3b] Running the secret-shield and liveness mod tests...{NC}")
    if run_mod_tests(root) != 0:
        return 1

    # Gate 4: Tests. MANDATORY — missing tests/ dir or zero tests is a BLOCK.
    cprint(f"\n{BLUE}[G4] Running tests...{NC}")
    test_dir = root / "tests"
    if not (test_dir.is_dir() and any(test_dir.glob("test_*.py"))):
        cprint(f"  {RED}BLOCKED: tests/ directory missing or empty.{NC}")
        cprint(f"  {RED}Every CPV plugin MUST ship tests.{NC}")
        return 1
    try:
        te = run_pytest_in_own_session(_PYTEST_CMD, root, _TEST_SUITE_TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        cprint(f"  {RED}BLOCKED: Tests timed out after {_TEST_SUITE_TIMEOUT_SEC}s.{NC}")
        return 1
    if te == 5:
        cprint(f"  {RED}BLOCKED: pytest collected 0 tests.{NC}")
        return 1
    if te != 0:
        cprint(f"  {RED}BLOCKED: Tests failed{NC}")
        return 1
    cprint(f"  {GREEN}Tests passed.{NC}")

    cprint(f"\n{GREEN}{BOLD}All gates passed.{NC}")
    return 0


# -- Pipeline stages -----------------------------------------------------------

def stage_bypass_guard() -> None:
    """Step 0: Reject any env var that could bypass a check. No exceptions.

    Issue #22 hardening (v2.86.0): broadened from a fixed allowlist to
    prefix-pattern matching. Any env var matching ``PLUGIN_SKIP_*``,
    ``CPV_SKIP_*``, ``SKIP_*``, or named ``NO_VERIFY`` aborts the publish.
    Closes the loophole where a fresh skip name (e.g. ``CPV_SKIP_GATE7``)
    that was not in the original explicit list would silently slip past.

    Two explicit infrastructure exemptions remain — both are read-only
    overrides used by CPV's own integrity / auth subsystems and never
    skip a gate:
        * ``PLUGIN_SKIP_GITHUB_INTEGRITY=1`` — used to bypass GitHub-anchored
          integrity check (see cpv_integrity.py). The integrity check is
          a defence against tampering, NOT a publish gate. The legacy name
          ``CPV_SKIP_GITHUB_INTEGRITY`` is now refused like any other skip var.
        * ``CPV_SKIP_GH_AUTH_CHECK=1`` — used by `_ensure_gh_auth` to bypass
          the `gh auth status` round-trip on flaky networks. Auth still
          has to work for the actual `git push` / `gh release create`;
          this only skips the precheck.

    Both are documented exemptions, listed below and excluded from the
    pattern match.
    """
    cprint(f"\n{BOLD}[0/11] Checking for bypass attempts...{NC}")
    # Explicit infrastructure exemptions — see docstring above.
    # WHY: CPV renamed CPV_SKIP_GITHUB_INTEGRITY to PLUGIN_SKIP_GITHUB_INTEGRITY
    # (CPV card TRDD-bbff5bc5); 5.16.2 honours the new name, so exempting only the
    # old one left the working name refused at step 0. The exemption exists only
    # because CPV's self-integrity check misreads a uvx install (TRDD-CWKM5218).
    exemptions = {"PLUGIN_SKIP_GITHUB_INTEGRITY", "CPV_SKIP_GH_AUTH_CHECK"}
    forbidden_prefixes = ("PLUGIN_SKIP_", "CPV_SKIP_", "SKIP_")
    forbidden_exact = {"NO_VERIFY"}
    attempted = [
        v
        for v in sorted(os.environ)
        if (v.startswith(forbidden_prefixes) or v in forbidden_exact) and v not in exemptions
        if os.environ.get(v)
    ]
    if attempted:
        cprint(f"  {RED}BLOCKED: forbidden env vars set: {', '.join(attempted)}{NC}")
        cprint(f"  {RED}The publish pipeline enforces every check. "
               f"Fix failures, do not skip them.{NC}")
        cprint(f"  {DIM}(infrastructure exemptions: {', '.join(sorted(exemptions))}){NC}")
        sys.exit(1)
    cprint(f"  {GREEN}No bypass vars set.{NC}")

def stage_check_clean(root: Path) -> None:
    """Step 1: Working tree must be clean."""
    cprint(f"\n{BOLD}[1/11] Checking working tree...{NC}")
    r = run(["git", "status", "--porcelain"], cwd=root, capture=True, env=_readonly_git_env())
    if r.stdout.strip():
        cprint(f"  {RED}Working tree is dirty. Commit or stash changes first.{NC}")
        cprint(r.stdout)
        sys.exit(1)
    cprint(f"  {GREEN}Clean.{NC}")

def stage_lint(root: Path) -> None:
    """Step 2: Lint + typecheck (ruff + mypy + pyright). MANDATORY — no skip,
    and pyright fails CLOSED: a pyright that cannot run BLOCKS the publish.

    Runs ruff for style/syntax and mypy for static types in the same stage.
    Both must succeed — the cornerstone rule forbids any push with lint or
    type errors. Type-checking runs BEFORE the test suite so the cheap fails
    come before the expensive ones.

    Pyright (TRDD-MYQGMAQZ). CI's Lint job runs `ruff check scripts/ tests/`
    then `uvx --with pyright pyright` (no path — pyrightconfig.json's
    `include` covers both scripts/ and tests/) and BLOCKS a merge on either.
    This stage previously ran neither `tests/` in ruff nor pyright at all,
    so release 3.4.14 was tagged, published, and installed with 7 pyright
    errors CI's Lint job rejected the same commit for — the gate was green
    and CI was red. mypy stays gate-only, not redundant with pyright: per
    pyproject.toml (TRDD-BMDZK4RA) mypy cannot see cross-file calls into
    scripts/lib the way pyright's `extraPaths` does, so the two check
    complementary error classes.
    """
    cprint(f"\n{BOLD}[2/11] Linting + type-checking...{NC}")
    scripts_dir = root / "scripts"
    if not scripts_dir.is_dir():
        cprint(f"  {RED}BLOCKED: scripts/ directory missing — cannot lint.{NC}")
        sys.exit(1)
    cprint(f"  {BLUE}ruff check scripts/ tests/{NC}")
    run(["uv", "run", "ruff", "check", "scripts/", "tests/"], cwd=root)
    cprint(f"  {BLUE}mypy scripts/ --ignore-missing-imports{NC}")
    run(["uv", "run", "mypy", "scripts/", "--ignore-missing-imports"], cwd=root)

    # Pyright, invoked EXACTLY as CI does (no path, no extra flags) — parity
    # with ci.yml Lint job.
    #
    # This FAILS CLOSED, unlike the jscpd/actionlint checks it sits beside, and
    # the difference is deliberate. Those degrade gracefully because a missed
    # copy-paste report is an inconvenience. Pyright is the check CI BLOCKS a
    # merge on, and its absence from this gate is the measured cause of 3.4.14
    # being tagged, released, installed and adopted by the daemon while CI was
    # rejecting the same commit for 7 pyright errors (TRDD-MYQGMAQZ). Copying
    # the degrade-gracefully pattern onto the load-bearing check would rebuild
    # that failure with extra steps: a cold-cache fetch hiccup — rare, silent,
    # correlated with nothing anyone would notice — would skip the check on the
    # very run that publishes.
    #
    # The two error costs are not close. A false BLOCK refuses the publish with
    # a message on screen: minutes, visible, recoverable. A false PASS ships a
    # public artifact that CI then rejects. "Could not verify" is not "verified",
    # so a release gate must fail closed on a check it cannot perform.
    #
    # One invocation, no availability probe: `uvx` exits non-zero both when it
    # cannot fetch the tool and when pyright reports type errors, so the two are
    # indistinguishable by exit code — a probe could tell them apart, but it only
    # ever existed to feed a skip branch that should not exist. The message names
    # both causes and pyright's own output is directly above it. No env-var
    # escape hatch: this file's contract is "no exceptions and no bypass flags".
    cprint(f"  {BLUE}uvx --with pyright pyright{NC}")
    try:
        # 900s, chosen for its ERROR COSTS, not from a measurement. This check
        # fails CLOSED on the only sanctioned push path, so a timeout on a
        # WORKING pyright blocks the release; the ceiling is here to stop a HUNG
        # process, never to bound a slow one. It binds only when something is
        # already wrong, so generous costs nothing while tight can kill a working
        # check — raising is safe in a way lowering is not.
        #
        # Do NOT tune this down toward the 13-14s a WARM run takes here: no
        # cold-cache measurement exists, and the attempt to get one cheaply
        # failed (see TRDD-MYQGMAQZ for what `--refresh` did not do, and why).
        pr = subprocess.run([exe("uvx"), "--with", "pyright", "pyright"],
                            cwd=str(root), timeout=900).returncode
    except (OSError, subprocess.SubprocessError) as exc:
        cprint(f"  {RED}BLOCKED: pyright could not be run ({exc}).{NC}")
        cprint(f"  {RED}         CI's Lint job enforces it and would reject this commit.{NC}")
        sys.exit(1)
    if pr != 0:
        cprint(f"  {RED}BLOCKED: pyright failed — type errors above, or the tool could not{NC}")
        cprint(f"  {RED}         be fetched. Either way CI's Lint job would reject this commit.{NC}")
        sys.exit(1)
    cprint(f"  {GREEN}Pyright check passed.{NC}")

    cprint(f"  {GREEN}Lint + typecheck passed.{NC}")

# Issue #31 (v2.98.0): browser-orphan cleanup signatures.
#
# A pytest run that spawns Playwright / dev-browser pages can leave
# behind dozens of `Chrome for Testing` / `chromium` / `headless_shell`
# processes if the test code (or fixtures) forget to close pages. Over
# a long debug session those orphans pile up, exhausting file
# descriptors or RAM and eventually crashing the browser or making
# the machine unresponsive. The baseline-diff cleanup below catches
# every leak regardless of test-code quality. NEVER skips tests — the
# iron rule (no plugin with issues pushed) is preserved.
_BROWSER_ORPHAN_SIGNATURES = (
    "Chrome for Testing",
    "chrome-for-testing",
    "headless_shell",
    "Chromium.app/Contents",
    "chromium-browser",
    "/playwright/",
    "playwright-core",
)


def _snapshot_browser_pids() -> set:
    """Snapshot-then-grep — never live-grep — for browser-signature PIDs."""
    try:
        snap = subprocess.run(
            [exe("ps"), "-eo", "pid,command"],
            capture_output=True, text=True, check=False, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    if snap.returncode != 0 or not snap.stdout:
        return set()
    pids = set()
    for raw_line in snap.stdout.strip().split("\n")[1:]:
        line = raw_line.strip()
        if not line:
            continue
        try:
            pid_str, cmd = line.split(None, 1)
            pid = int(pid_str)
        except (ValueError, IndexError):
            continue
        if any(sig in cmd for sig in _BROWSER_ORPHAN_SIGNATURES):
            pids.add(pid)
    return pids


def _cleanup_browser_orphans(baseline_pids: set) -> int:
    """Kill browser-signature PIDs that appeared since ``baseline_pids``.

    Baseline-diff: PIDs in baseline are pre-existing (maintainer's own
    daily browser) — NEVER killed. Only PIDs that came into existence
    during the pytest run are candidates.
    """
    import signal
    import time

    current = _snapshot_browser_pids()
    new_pids = current - baseline_pids
    if not new_pids:
        return 0
    killed = 0
    for pid in new_pids:
        try:
            os.kill(pid, signal.SIGTERM)
            killed += 1
        except (ProcessLookupError, PermissionError, OSError):
            pass
    if killed:
        time.sleep(1.5)
        for pid in new_pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
    return killed


def stage_tests(root: Path) -> None:
    """Step 3: Run pytest. MANDATORY — no skip, no exceptions.

    Cornerstone rule: failing tests block the push. Missing tests/ directory
    is a scaffolding bug and must be fixed, not bypassed.

    Order: tests run BEFORE the CPV validator so behavioral regressions fail
    fast on unit tests before the structural validator inspects the manifest.

    Issue #31 (v2.98.0): wrap the pytest invocation in a baseline-diff
    browser-orphan cleanup so dev-browser / Playwright leaks do not
    pile up Chrome-for-Testing processes. Tests still run
    unconditionally — the cleanup is a safety net, not a skip
    mechanism.
    """
    # Step 2b: secret-shield + liveness mod tests (TRDD-3GP0D06D, TRDD-KADV0ZO6). MANDATORY, fail-closed, BEFORE pytest.
    # WHY before: the shield suite takes ~5 s, and patterns.test.ts:661/:664 asserts a timing ratio
    # that is sensitive to host load (seen once failing at loadavg ~45 inside pytest). Run first,
    # on a quiet host, it is less exposed than after the heavy pytest run has loaded the machine.
    cprint(f"\n{BOLD}[2b/11] Running the secret-shield and liveness mod tests...{NC}")
    mod_code = run_mod_tests(root)
    if mod_code != 0:
        sys.exit(mod_code)

    cprint(f"\n{BOLD}[3/11] Running tests...{NC}")
    test_dir = root / "tests"
    if not test_dir.is_dir():
        cprint(f"  {RED}BLOCKED: tests/ directory missing.{NC}")
        cprint(f"  {RED}Every CPV plugin MUST ship a tests/ directory.{NC}")
        sys.exit(1)
    baseline_browser_pids = _snapshot_browser_pids()
    cprint(f"  {BLUE}$ {' '.join(_PYTEST_CMD)}{NC}")
    try:
        returncode = run_pytest_in_own_session(_PYTEST_CMD, root, _TEST_SUITE_TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        cprint(f"  {RED}Tests timed out after {_TEST_SUITE_TIMEOUT_SEC}s.{NC}")
        sys.exit(1)
    finally:
        killed = _cleanup_browser_orphans(baseline_browser_pids)
        if killed:
            cprint(f"  {YELLOW}Cleaned up {killed} orphaned browser process(es) spawned by pytest.{NC}")
    if returncode == 5:
        # pytest exit 5 = no tests collected. This is ALSO a block — no exceptions.
        cprint(f"  {RED}BLOCKED: pytest collected 0 tests.{NC}")
        cprint(f"  {RED}Every CPV plugin MUST ship at least one test.{NC}")
        sys.exit(1)
    if returncode != 0:
        cprint(f"  {RED}BLOCKED: tests failed (exit {returncode}).{NC}")
        sys.exit(returncode)
    cprint(f"  {GREEN}Tests passed.{NC}")


def stage_validate(root: Path) -> None:
    """Step 4: Validate plugin via REMOTE CPV validator. MANDATORY — no skip.

    Cornerstone rule: a plugin cannot be pushed unless validation passes
    with 0 issues (WARNING allowed). The validator is ALWAYS fetched from
    GitHub (claude-plugins-validation, pinned by `.cpv-version` at the repo root)
    via uvx so a local tampered copy cannot weaken the rules. No exceptions.

    Order: runs AFTER lint + tests so behavioral regressions fail fast
    before the structural validator even looks at the manifest.
    """
    cprint(f"\n{BOLD}[4/11] Validating plugin (remote CPV)...{NC}")
    if not shutil.which("uvx"):
        cprint(f"  {RED}BLOCKED: uvx not found on PATH.{NC}")
        cprint(f"  {RED}Install via: brew install uv  or  pip install uv{NC}")
        sys.exit(1)
    # Fetch CPV from GitHub and run validate_plugin remotely. --strict blocks
    # on CRITICAL(1), MAJOR(2), MINOR(3), NIT(4); ANY non-zero exit stops the publish,
    # here and at the push gate (_gate_validate).
    # run_cpv_strict, not run(): a validator that skipped a timed-out linter still
    # exits 0, so its output must be checked too (TRDD-2PYQ8VVA).
    shown = f"uvx --from {_cpv_spec()} --with pyyaml cpv-remote-validate plugin . --strict"
    cprint(f"  {BLUE}$ {shown}{NC}")
    try:
        code, skipped = run_cpv_strict([
            "uvx", "--from",
            _cpv_spec(),
            "--with", "pyyaml",
            "cpv-remote-validate", "plugin", ".", "--strict",
        ], root, timeout=_CPV_TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        cprint(f"  {RED}Command timed out after {_CPV_TIMEOUT_SEC}s: {shown}{NC}")
        sys.exit(1)
    if code != 0:
        cprint(f"  {RED}Command failed (exit {code}){NC}")
        sys.exit(code)
    if skipped:
        cprint(f"  {RED}{_CPV_SKIPPED_BLOCKED_MSG}{NC}")
        for line in skipped:
            cprint(f"  {RED}{line}{NC}")
        sys.exit(1)
    cprint(f"  {GREEN}Validation passed (0 blocking issues).{NC}")


def _export_head(root: Path, dest: Path) -> None:
    """Clone HEAD of `root` into `dest` the way a CI checkout would see it.

    WHY a clone: see stage_ci_preflight. `--depth 1` clones the current branch tip;
    the rev-parse comparison proves it is the same commit as the source HEAD, so a
    detached or odd HEAD can never silently preflight a different commit.
    WHY hooks are off: core.hooksPath=/dev/null and an empty --template keep a machine-wide
    post-checkout hook from running inside the throwaway clone on every publish, and
    `--no-local` with a plain path makes `--depth` apply without a file:// URL (which would
    percent-decode the path).
    """
    # WHY env=_readonly_git_env(): these calls only READ the source repo; without
    # GIT_OPTIONAL_LOCKS=0 they can take .git/index.lock and kill a concurrent write (janitor#245).
    subprocess.run(
        [exe("git"), "-c", "core.hooksPath=/dev/null", "clone", "--quiet", "--no-local",
         "--depth", "1", "--template=", str(root.resolve()), str(dest)],
        timeout=120, capture_output=True, text=True, check=True,
        cwd=str(dest.parent), env=_readonly_git_env(),
    )
    heads = [
        subprocess.run(
            [exe("git"), "-C", str(repo), "rev-parse", "HEAD"],
            timeout=120, capture_output=True, text=True, check=True,
            env=_readonly_git_env(),
        ).stdout.strip()
        for repo in (root, dest)
    ]
    if heads[0] != heads[1]:
        raise RuntimeError(
            f"clone HEAD {heads[1]} differs from source HEAD {heads[0]}")


def stage_ci_preflight(root: Path) -> None:
    """Step 4b: CI-parity preflight via REMOTE CPV. MANDATORY — no skip.

    WHY THIS STAGE EXISTS. `validate_plugin --strict` (stage 4) does NOT run the
    gates this plugin's own GitHub-CI Lint job runs: jscpd copy-paste, actionlint,
    mypy, the `uv sync --extra dev` resolve, the enabled Mega-Linter sub-linters,
    and CPV's static CI-parity defect detectors. Without this stage a publish
    passes every LOCAL gate, bumps the version, commits, TAGS, PUSHES, and cuts a
    GitHub release — and only THEN goes red on GitHub, with the broken pipeline
    already shipped to everyone who installs the plugin.

    PLACEMENT IS LOAD-BEARING: this runs BEFORE stage_bump / stage_commit_and_push
    / stage_gh_release, so a parity failure aborts with the working tree untouched
    instead of leaving a half-published release behind.

    A MISSING TOOL NEVER BLOCKS THE PUBLISH. `ci-preflight` exits non-zero ONLY
    when a gate actually FAILED; every tool-absent case (no npx, no actionlint,
    no checkov, ...) degrades to a non-blocking WARNING and still exits 0. So a
    lean machine publishes exactly as before — it just gets less LOCAL coverage.
    Do NOT read that as "CI still enforces it": verified 2026-09-04, of the tools
    this preflight names only ruff and pyright have a workflow counterpart, so a
    tool-absent WARNING here usually means the check happened NOWHERE
    (TRDD-MYQGMAQZ). Do not "harden" this into a hard tool requirement either —
    that trade is the open question on that card, not a silent change.
    """
    cprint(f"\n{BOLD}[4b/11] CI-parity preflight (remote CPV)...{NC}")
    if not shutil.which("uvx"):
        cprint(f"  {RED}BLOCKED: uvx not found on PATH.{NC}")
        cprint(f"  {RED}Install via: brew install uv  or  pip install uv{NC}")
        sys.exit(1)
    # Bounded like every other CPV call: this one carried NO timeout at all, so a
    # wedged preflight would hang the publish indefinitely with no diagnostic —
    # the opposite failure from stage_validate's too-tight cap, from the same
    # cause of nobody stating the number.
    # WHY a fresh `git clone` of HEAD and not the live tree: the preflight should see
    # what a GitHub CI checkout contains — the tracked files at HEAD plus a real
    # `.git`, with no gitignored folders and no export-ignore filtering. Run against
    # the working tree it also scanned GITIGNORED folders (downloads_dev/,
    # reports_dev/, ...) that CI never has, and checkov blocked a publish on a file
    # in downloads_dev/. `git archive` was rejected: it has no `.git` (git-dependent
    # checks could silently scan nothing) and it honors export-ignore/export-subst,
    # which a checkout does not. Uncommitted changes are excluded on purpose —
    # step 1 requires a clean tree, so HEAD is the publish state. This is NOT
    # "exactly" CI: a macOS host still differs from the Linux runner. A clone
    # failure blocks — no fallback to the working tree.
    with tempfile.TemporaryDirectory(prefix="ci-preflight-") as tmp:
        dest = Path(tmp) / "repo"
        try:
            _export_head(root, dest)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired,
                RuntimeError) as exc:
            detail = getattr(exc, "stderr", None) or str(exc)
            cprint(f"  {RED}BLOCKED: could not export HEAD for the CI-parity "
                   f"preflight: {detail}{NC}")
            sys.exit(1)
        try:
            rc = subprocess.run([
                exe("uvx"), "--from",
                _cpv_spec(),
                "--with", "pyyaml",
                "cpv-remote-validate", "ci-preflight", ".",
            ], cwd=str(dest), timeout=_CPV_TIMEOUT_SEC, env=_cpv_env()).returncode
        except subprocess.TimeoutExpired:
            cprint(f"  {RED}BLOCKED: CI-parity preflight timed out after "
                   f"{_CPV_TIMEOUT_SEC}s.{NC}")
            sys.exit(1)
    if rc != 0:
        cprint(f"  {RED}BLOCKED: CI-parity preflight FAILED.{NC}")
        cprint(f"  {RED}The gates listed above would fail GitHub CI — and without this{NC}")
        cprint(f"  {RED}stage they would only have failed AFTER the tag and release were{NC}")
        cprint(f"  {RED}pushed. Fix the causes, then re-run publish.py.{NC}")
        sys.exit(1)
    cprint(f"  {GREEN}CI-parity preflight passed.{NC}")


# ── Marketplace-registration helpers (mirror of CPV's own publish.py Gate 6) ─

def _find_parent_marketplace(plugin_root: Path) -> Path | None:
    """Walk up looking for a parent marketplace.json (Layout B signature)."""
    current = plugin_root.resolve().parent
    while current != current.parent:
        mp = current / ".claude-plugin" / "marketplace.json"
        if mp.is_file():
            try:
                rel = plugin_root.resolve().relative_to(current)
                parts = rel.parts
                if len(parts) >= 2 and parts[0] == "plugins":
                    return current
            except ValueError:
                pass
            return None
        current = current.parent
    return None


def _detect_layout(plugin_root: Path) -> tuple[str, dict]:
    """Detect Layout A (standalone+notify), Layout B (nested), or 'none'."""
    parent = _find_parent_marketplace(plugin_root)
    if parent is not None:
        return "B", {"marketplace_root": parent, "plugin_name": plugin_root.name}
    notify_wf = plugin_root / ".github" / "workflows" / "notify-marketplace.yml"
    if notify_wf.is_file():
        try:
            content = notify_wf.read_text(encoding="utf-8")
        except OSError:
            content = ""
        m_owner = re.search(r"^\s*MARKETPLACE_OWNER:\s*[\"']?([^\"'\s]+)[\"']?\s*$", content, re.MULTILINE)
        m_repo = re.search(r"^\s*MARKETPLACE_REPO:\s*[\"']?([^\"'\s]+)[\"']?\s*$", content, re.MULTILINE)
        return "A", {
            "notify_workflow": notify_wf,
            "mkt_owner": m_owner.group(1) if m_owner else None,
            "mkt_repo": m_repo.group(1) if m_repo else None,
        }
    return "none", {}


def _gh_secret_exists(plugin_root: Path, secret_name: str) -> bool:
    """Check whether a GitHub secret with the given name exists on this repo."""
    gh = shutil.which("gh")
    if gh is None:
        return False
    r = subprocess.run([gh, "secret", "list"], cwd=str(plugin_root),
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        return False
    for line in r.stdout.splitlines():
        if line.split("\t", 1)[0].strip() == secret_name:
            return True
    return False


def _current_repo_slug(plugin_root: Path) -> str | None:
    """Return owner/repo slug for current git origin, or None."""
    r = subprocess.run([exe("git"), "remote", "get-url", "origin"], cwd=str(plugin_root),
                       capture_output=True, text=True, timeout=30, env=_readonly_git_env())
    if r.returncode != 0:
        return None
    m = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?$", r.stdout.strip())
    return f"{m.group(1)}/{m.group(2)}" if m else None


def _read_plugin_name(plugin_root: Path) -> str:
    pj = plugin_root / ".claude-plugin" / "plugin.json"
    if pj.is_file():
        try:
            data = json.loads(pj.read_text(encoding="utf-8"))
            name = data.get("name")
            if isinstance(name, str) and name:
                return name
        except (OSError, json.JSONDecodeError):
            pass
    return plugin_root.name


def _fetch_remote_marketplace_json(owner: str, repo: str) -> dict | None:
    gh = shutil.which("gh")
    if gh is None:
        return None
    r = subprocess.run(
        [gh, "api", f"repos/{owner}/{repo}/contents/.claude-plugin/marketplace.json",
         "-H", "Accept: application/vnd.github.raw+json"],
        capture_output=True, text=True, timeout=60,
    )
    if r.returncode != 0:
        return None
    try:
        data = json.loads(r.stdout)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _remote_has_receiver_workflow(owner: str, repo: str) -> bool:
    gh = shutil.which("gh")
    if gh is None:
        return False
    r = subprocess.run(
        [gh, "api", f"repos/{owner}/{repo}/contents/.github/workflows"],
        capture_output=True, text=True, timeout=60,
    )
    if r.returncode != 0:
        return False
    try:
        entries = json.loads(r.stdout)
    except json.JSONDecodeError:
        return False
    if not isinstance(entries, list):
        return False
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name", "")
        if not isinstance(name, str) or not name.endswith((".yml", ".yaml")):
            continue
        f = subprocess.run(
            [gh, "api", f"repos/{owner}/{repo}/contents/.github/workflows/{name}",
             "-H", "Accept: application/vnd.github.raw+json"],
            capture_output=True, text=True, timeout=60,
        )
        if f.returncode == 0 and "repository_dispatch" in f.stdout:
            return True
    return False


def _plugin_in_remote_marketplace(mkt_json: dict, plugin_name: str, expected_repo: str | None) -> bool:
    """Accept github/url/git source forms; match URL slug for url|git (issue #25 Defect A)."""
    plugins = mkt_json.get("plugins")
    if not isinstance(plugins, list):
        return False
    for entry in plugins:
        if not isinstance(entry, dict):
            continue
        if entry.get("name") != plugin_name:
            continue
        source = entry.get("source")
        if not isinstance(source, dict):
            continue
        stype = source.get("source") or source.get("type")
        if stype == "github":
            if expected_repo is None or source.get("repo") == expected_repo:
                return True
        elif stype in ("url", "git"):
            url = source.get("url")
            if expected_repo is None:
                return True
            if isinstance(url, str):
                norm = url.removesuffix(".git").rstrip("/")
                if norm.endswith("/" + expected_repo) or norm.endswith(":" + expected_repo):
                    return True
    return False


def stage_marketplace_registration(root: Path) -> None:
    """Step 5: Verify the plugin is wired to its marketplace for auto-updates.

    Mirror of CPV's own publish.py Gate 6. Three modes:
      - Layout A (standalone + notify-marketplace.yml): verifies workflow,
        MARKETPLACE_PAT secret, remote marketplace.json registration,
        remote receiver workflow with repository_dispatch trigger
      - Layout B (nested under <marketplace>/plugins/<name>/): refuses to
        publish from the nested folder, requires running at marketplace root
      - 'none' (no marketplace wiring): emits a WARNING and proceeds — valid
        for first releases or experimental standalone plugins
    """
    cprint(f"\n{BOLD}[5/11] Marketplace-registration check...{NC}")
    layout, details = _detect_layout(root)

    if layout == "none":
        cprint(f"  {YELLOW}WARNING: no marketplace registration found for this plugin.{NC}")
        cprint(f"  {YELLOW}If you intend to publish to a marketplace, run the{NC}")
        cprint(f"  {YELLOW}cpv-setup-marketplace-auto-notification skill to wire up auto-updates.{NC}")
        cprint(f"  {YELLOW}Allowing release to proceed (standalone/experimental mode).{NC}")
        return

    if layout == "A":
        cprint("  Layout A detected (standalone plugin repo)")
        notify_wf = details.get("notify_workflow")
        mkt_owner = details.get("mkt_owner")
        mkt_repo = details.get("mkt_repo")
        if not notify_wf or not Path(notify_wf).is_file():
            cprint(f"  {RED}BLOCKED: .github/workflows/notify-marketplace.yml missing.{NC}")
            sys.exit(1)
        if not mkt_owner or not mkt_repo:
            cprint(f"  {RED}BLOCKED: notify-marketplace.yml has no MARKETPLACE_OWNER/MARKETPLACE_REPO.{NC}")
            sys.exit(1)
        cprint(f"  target marketplace: {mkt_owner}/{mkt_repo}")
        if shutil.which("gh") is None:
            cprint(f"  {RED}BLOCKED: gh CLI not installed — cannot verify secret/marketplace.{NC}")
            sys.exit(1)
        if not _gh_secret_exists(root, "MARKETPLACE_PAT"):
            cprint(f"  {RED}BLOCKED: MARKETPLACE_PAT secret not configured on this plugin repo.{NC}")
            cprint(f"  {RED}  Fix: uv run python scripts/set_marketplace_pat.py {_current_repo_slug(root) or 'OWNER/REPO'}{NC}")
            sys.exit(1)
        cprint(f"  {GREEN}MARKETPLACE_PAT secret configured{NC}")
        mkt_json = _fetch_remote_marketplace_json(mkt_owner, mkt_repo)
        if mkt_json is None:
            cprint(f"  {RED}BLOCKED: cannot fetch marketplace.json from {mkt_owner}/{mkt_repo}.{NC}")
            sys.exit(1)
        plugin_name = _read_plugin_name(root)
        slug = _current_repo_slug(root)
        if not _plugin_in_remote_marketplace(mkt_json, plugin_name, slug):
            cprint(f"  {RED}BLOCKED: plugin '{plugin_name}' not registered in {mkt_owner}/{mkt_repo} marketplace.json.{NC}")
            cprint(f"  {RED}  Add an entry: {{\"name\": \"{plugin_name}\", \"source\": {{\"source\": \"github\", \"repo\": \"{slug}\"}}}}{NC}")
            sys.exit(1)
        cprint(f"  {GREEN}Plugin registered in remote marketplace.json{NC}")
        if not _remote_has_receiver_workflow(mkt_owner, mkt_repo):
            cprint(f"  {RED}BLOCKED: remote marketplace {mkt_owner}/{mkt_repo} has no workflow with repository_dispatch trigger.{NC}")
            cprint(f"  {RED}  See cpv-setup-marketplace-auto-notification skill.{NC}")
            sys.exit(1)
        cprint(f"  {GREEN}Remote marketplace has receiver workflow{NC}")
        cprint(f"  {GREEN}Layout A marketplace registration verified.{NC}")
        return

    if layout == "B":
        cprint("  Layout B detected (nested plugin under marketplace repo)")
        marketplace_root_raw = details.get("marketplace_root")
        marketplace_root: Path | None = marketplace_root_raw if isinstance(marketplace_root_raw, Path) else None
        plugin_name_raw = details.get("plugin_name")
        # Note: no type annotation here — mypy's no-redef rule complains even
        # though the Layout A branch above returns before reaching this
        # point. Plain assignment avoids the false positive in the generated
        # template output (which downstream CI runs with mypy --strict).
        plugin_name = plugin_name_raw if isinstance(plugin_name_raw, str) else root.name
        if marketplace_root is None:
            cprint(f"  {RED}BLOCKED: Layout B detected but marketplace_root unresolved.{NC}")
            sys.exit(1)
        if root.resolve() != marketplace_root.resolve():
            cprint(f"  {RED}BLOCKED: This is a Layout B nested plugin.{NC}")
            cprint(f"  {RED}  publish.py must run at the MARKETPLACE root, not the nested folder.{NC}")
            cprint(f"  {RED}  Bumping a nested plugin alone breaks the atomic marketplace tag.{NC}")
            cprint(f"  {RED}  Fix: cd {marketplace_root} && uv run python scripts/publish.py --patch{NC}")
            sys.exit(1)
        mp_path = marketplace_root / ".claude-plugin" / "marketplace.json"
        try:
            mp_data = json.loads(mp_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            cprint(f"  {RED}BLOCKED: cannot read {mp_path}: {e}{NC}")
            sys.exit(1)
        entries = mp_data.get("plugins") if isinstance(mp_data, dict) else None
        if not isinstance(entries, list):
            cprint(f"  {RED}BLOCKED: marketplace.json has no 'plugins' array.{NC}")
            sys.exit(1)
        if not any(isinstance(e, dict) and e.get("name") == plugin_name for e in entries):
            cprint(f"  {RED}BLOCKED: plugin '{plugin_name}' not registered in {mp_path}.{NC}")
            cprint(f"  {RED}  Add: {{\"name\": \"{plugin_name}\", \"source\": \"./plugins/{plugin_name}\"}}{NC}")
            sys.exit(1)
        cprint(f"  {GREEN}Plugin '{plugin_name}' registered in parent marketplace.json{NC}")
        cprint(f"  {GREEN}Layout B marketplace registration verified.{NC}")


def stage_consistency(root: Path) -> None:
    """Step 6: Check version consistency."""
    cprint(f"\n{BOLD}[6/11] Checking version consistency...{NC}")
    ok, msg = check_version_consistency(root)
    cprint(f"  {msg}")
    if not ok:
        cprint(f"  {RED}Fix version mismatch before publishing.{NC}")
        sys.exit(1)
    cprint(f"  {GREEN}Consistent.{NC}")

def _read_remote_version(plugin_root: Path) -> str | None:
    """Read .claude-plugin/plugin.json's `version` from origin/master (or main).

    Idempotency baseline: the publish pipeline reads the REMOTE version, not
    the local one, so an interrupted publish that already bumped + committed
    locally cannot double-bump on re-run. Returns None when offline / no
    remote ref / file missing — caller must fall back to local baseline.
    """
    for ref in ("origin/master", "origin/main", "origin/HEAD"):
        try:
            r = subprocess.run(
                [exe("git"), "show", f"{ref}:.claude-plugin/plugin.json"],
                capture_output=True, text=True, cwd=str(plugin_root),
                check=False, timeout=15,
                env=_readonly_git_env(),
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode != 0:
            continue
        try:
            v = json.loads(r.stdout).get("version")
        except json.JSONDecodeError:
            continue
        if isinstance(v, str):
            return v
    return None

# A published release tag: `v` + strict X.Y.Z, nothing before or after (an annotated
# tag also lists its peeled `^{}` line). `ai-maestro-janitor--v3.12.0` and
# `v3.12.0-rc1` must NOT match: neither is a release of this pipeline.
_RELEASE_TAG_REF_RE = re.compile(r"^refs/tags/v(\d+)\.(\d+)\.(\d+)(?:\^\{\})?$")


def _highest_remote_release_tag(plugin_root: Path) -> str | None:
    """Highest `vX.Y.Z` release tag on origin, as "X.Y.Z"; None if none or origin unreachable.

    READ-ONLY (`git ls-remote`, never fetch/push). Why this exists: release 3.12.0
    was published from a branch, so tag v3.12.0 and its GitHub release exist while
    origin main still says 3.11.1. A baseline read only from origin plugin.json
    recomputed 3.12.0 and the publish died at the tag push ("tag exists"). Any
    failure returns None so the caller falls back to the old plugin.json baseline.
    """
    try:
        r = subprocess.run(
            [exe("git"), "ls-remote", "--tags", "origin"],
            capture_output=True, text=True, cwd=str(plugin_root),
            check=False, timeout=30, env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    best: tuple[int, int, int] | None = None
    for line in (r.stdout or "").splitlines():
        parts = line.split("\t")
        if len(parts) != 2:
            continue
        m = _RELEASE_TAG_REF_RE.match(parts[1].strip())
        if not m:
            continue
        ver = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if best is None or ver > best:
            best = ver
    if best is None:
        return None
    return f"{best[0]}.{best[1]}.{best[2]}"


def _version_baseline(plugin_root: Path) -> tuple[str | None, str]:
    """Bump baseline = the HIGHER of origin plugin.json and the highest release tag on origin.

    Returns (version, source label). When origin main is up to date the two agree
    and plugin.json wins the tie, so behaviour is unchanged; the tag only wins when
    a release was published without reaching main. A tag lookup failure or an
    unparseable plugin.json version keeps the old plugin.json-only baseline (fail open).
    Called separately by main(), detect_bump_type and stage_bump: up to three read-only
    `ls-remote` calls per publish (30 s timeout each), accepted to keep each caller unchanged.
    """
    remote = _read_remote_version(plugin_root)
    tag = _highest_remote_release_tag(plugin_root)
    if tag is None:
        return remote, "origin plugin.json"
    if remote is None:
        return tag, f"release tag v{tag} on origin (origin plugin.json unreadable)"
    remote_parsed = parse_semver(remote)
    tag_parsed = parse_semver(tag)
    if remote_parsed is None or tag_parsed is None or remote_parsed >= tag_parsed:
        return remote, "origin plugin.json"
    return tag, f"release tag v{tag} on origin (origin plugin.json is at {remote})"




def _git_porcelain_clean(root: Path) -> bool:
    """True iff `git status --porcelain` is empty (working tree clean)."""
    try:
        r = subprocess.run(
            [exe("git"), "status", "--porcelain"],
            capture_output=True, text=True, cwd=str(root),
            check=False, timeout=10, env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and not r.stdout.strip()


# Exactly the files a version bump may put in a release commit. Enumerated, never
# swept: step 1 proves the tree clean and step 10 runs ~10 minutes later, so anything
# that appeared in between — test scratch, a generated report, an edit made in another
# window while the suite ran — would otherwise ride into a commit titled "chore: bump
# version" that nobody reviews. (~/.claude/rules/never-git-add-all.md.)
_RELEASE_ARTIFACTS = frozenset({
    ".claude-plugin/plugin.json",
    ".claude-plugin/marketplace.json",   # Layout C
    "marketplace.json",                  # Layout C, at the repo root
    "pyproject.toml",
    "uv.lock",                           # `uv run` re-resolves against the bumped version
    "README.md",                         # the version badge
    "CHANGELOG.md",
    ".integrity/manifest-sha256.json",
})


def _is_version_only_change(root: Path, rel: str) -> bool:
    """True iff `rel` is a .py whose ONLY changed lines mention `__version__`.

    `update_python_versions` rewrites `__version__` across scripts/, so those files are
    legitimate release artifacts — but only for that one line. Checking the diff rather
    than allowlisting `scripts/**/*.py` keeps an unrelated edit to the same file out of
    the release commit.
    """
    if not rel.endswith(".py"):
        return False
    try:
        r = subprocess.run(
            [exe("git"), "diff", "--unified=0", "--", rel],
            capture_output=True, text=True, cwd=str(root), check=False, timeout=10,
            env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if r.returncode != 0:
        return False
    changed = [ln for ln in r.stdout.splitlines()
               if ln[:1] in "+-" and not ln.startswith(("+++", "---"))]
    return bool(changed) and all("__version__" in ln for ln in changed)


def _release_paths(root: Path) -> tuple[list[str], list[str]]:
    """Split the dirty tree into (release artifacts, everything else).

    The second list is what step 1 guaranteed was absent. It is RETURNED rather than
    ignored so the caller can refuse: silently dropping it publishes a bump whose tree
    still carries uncommitted work, and silently staging it is the `git add -A` this
    replaces. An unreadable status yields ([], []) so the caller refuses too — a
    staging list we could not compute must never become "stage everything".
    """
    try:
        r = subprocess.run(
            # `--untracked-files=all` is load-bearing: by default git COLLAPSES a wholly
            # untracked directory to a single "?? .integrity/" entry, so the manifest
            # written on a first release would be classified as a stray directory and
            # refuse the publish. Expanding to real paths also makes the refusal message
            # name the offending files rather than a folder.
            [exe("git"), "status", "--porcelain", "--untracked-files=all"],
            capture_output=True, text=True, cwd=str(root), check=False, timeout=10,
            env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return [], []
    if r.returncode != 0:
        return [], []
    artifacts: list[str] = []
    unexpected: list[str] = []
    for line in r.stdout.splitlines():
        if not line.strip():
            continue
        rel = line[3:].strip()
        if " -> " in rel:            # a rename is reported as "old -> new"
            rel = rel.split(" -> ", 1)[1]
        rel = rel.strip('"')
        if rel in _RELEASE_ARTIFACTS or _is_version_only_change(root, rel):
            artifacts.append(rel)
        else:
            unexpected.append(rel)
    return artifacts, unexpected


def _head_commit_message(root: Path) -> str:
    """Return the subject line of HEAD, or '' on failure."""
    try:
        r = subprocess.run(
            [exe("git"), "log", "-1", "--pretty=%s"],
            capture_output=True, text=True, cwd=str(root),
            check=False, timeout=10, env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def _local_tag_exists(root: Path, tag: str) -> bool:
    """True iff `tag` already exists in the local git repo."""
    try:
        r = subprocess.run(
            [exe("git"), "rev-parse", "--verify", f"refs/tags/{tag}"],
            capture_output=True, text=True, cwd=str(root),
            check=False, timeout=10, env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def _plugin_name(root: Path) -> str | None:
    """Read the plugin name from .claude-plugin/plugin.json."""
    pj = root / ".claude-plugin" / "plugin.json"
    if not pj.is_file():
        return None
    try:
        data = json.loads(pj.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    name = data.get("name")
    return str(name) if name else None


def _dependency_tag_name(root: Path, new_ver: str) -> str | None:
    """The `{plugin-name}--v{version}` tag Claude Code resolves dependencies against.

    Derived from the manifest, never hardcoded, so renaming the plugin cannot silently
    desync the tag from the plugin it names. Returns None when the name is unreadable,
    in which case the caller warns and skips rather than inventing a name.

    This is the exact name `claude plugin tag` produces.
    """
    name = _plugin_name(root)
    return f"{name}--v{new_ver}" if name else None


def stage_bump(root: Path, new_ver: str, dry_run: bool) -> None:
    """Step 7: Bump version. Idempotent — skips when local already matches target.

    Recovery semantics: when a previous publish was interrupted between the
    local commit+tag and the push (transient network failure during git push,
    pre-push hook reject, etc.), the local repo is at the bumped version while
    origin is one minor behind. Re-running publish.py would DOUBLE-BUMP
    (read-local-then-add-1 → next minor on top of the already-bumped local).
    The fix: read REMOTE plugin.json as baseline, infer bump type from
    local-vs-remote delta, and skip the bump entirely when local already
    matches the target.
    """
    cprint(f"\n{BOLD}[7/11] Bumping version...{NC}")
    current = get_current_version(root)
    # Same baseline as main() (it may be a release tag ahead of origin main). Local
    # matching EITHER origin plugin.json OR that baseline is a known state: refusing
    # local == origin main (3.11.1) when a tag (v3.12.0) won would block the release.
    remote, _remote_src = _version_baseline(root)
    remote_pj = _read_remote_version(root)
    if remote and current and current == new_ver:
        cprint(f"  {YELLOW}Local plugin.json is already at {new_ver} (remote at {remote}) — "
               f"skipping bump (interrupted-publish recovery).{NC}")
        return
    if remote and current and current not in (remote, remote_pj, new_ver):
        cprint(f"  {RED}REFUSED: local plugin.json is at {current} but remote is at "
               f"{remote} and target is {new_ver}. Refuse to guess what state this is.{NC}")
        cprint(f"  {RED}Manual intervention required: align local with remote, then re-run.{NC}")
        sys.exit(1)
    if not do_bump(root, new_ver, dry_run=dry_run):
        cprint(f"  {RED}Version bump failed.{NC}")
        sys.exit(1)
    cprint(f"  {GREEN}Version bumped to {new_ver}.{NC}")

def stage_update_badges(root: Path, old_ver: str, new_ver: str, dry_run: bool) -> None:
    """Step 8: Replace version badge in README.md.

    Strategy:
      1. Try exact-string substitution `version-<old>-blue` → `version-<new>-blue`
      2. If the exact old version is not present, fall back to a regex that
         matches ANY `version-X.Y.Z-blue` pattern (handles drift from a hand-edit
         or a missed release). Prevents the "stale forever" trap that bit CPV
         itself when its README badge fell 20 releases behind.
      3. Emit a WARNING (not silent skip) when no badge is found at all so the
         author notices the README has no shields.io version badge to update.
    """
    cprint(f"\n{BOLD}[8/11] Updating README badge...{NC}")
    readme = root / "README.md"
    if not readme.exists():
        cprint(f"  {YELLOW}WARNING: no README.md — skipping badge update.{NC}")
        return
    content = readme.read_text(encoding="utf-8")
    old_badge = f"version-{old_ver}-blue"
    new_badge = f"version-{new_ver}-blue"

    if old_badge in content:
        if dry_run:
            cprint(f"  Would update badge (exact match): {old_badge} -> {new_badge}")
            return
        readme.write_text(content.replace(old_badge, new_badge, 1), encoding="utf-8")
        cprint(f"  {GREEN}Updated README badge: {old_ver} -> {new_ver}{NC}")
        return

    # Fallback: regex match on any version-X.Y.Z-blue pattern
    badge_re = re.compile(r"version-\d+\.\d+\.\d+-blue")
    match = badge_re.search(content)
    if match is None:
        cprint(f"  {YELLOW}WARNING: no version-X.Y.Z-blue badge found in README.md.{NC}")
        cprint(f"  {YELLOW}Add a shields.io badge so future releases can update it automatically.{NC}")
        return
    found = match.group(0)
    if dry_run:
        cprint(f"  Would update badge (regex match): {found} -> {new_badge}")
        return
    readme.write_text(badge_re.sub(new_badge, content, count=1), encoding="utf-8")
    cprint(f"  {GREEN}Updated README badge (was {found}, now {new_badge}){NC}")

def detect_bump_type(root: Path) -> str:
    """Auto-detect the next bump type from conventional commits via git-cliff.

    Runs `git-cliff --bumped-version` and compares the predicted version to
    the REMOTE one (origin/master) to determine major/minor/patch. Falls back
    to 'patch' on any failure (git-cliff missing, repo empty, parse error) so
    the cornerstone rule — every push is a bump — is never violated.

    Idempotency: when the local repo already has a release commit (interrupted
    publish), reading local plugin.json would over-shoot the bump (current is
    already the bumped version, git-cliff would compute current+1). Reading
    remote/origin gives the true baseline.

    Conventional commit mapping (git-cliff defaults):
      feat:                 -> minor
      fix:/perf:/refactor:  -> patch
      BREAKING CHANGE / !   -> major
    """
    cliff_bin = shutil.which("git-cliff")
    if cliff_bin is None:
        cprint(f"{YELLOW}git-cliff not installed — auto-bump falls back to 'patch'.{NC}")
        return "patch"
    current = _version_baseline(root)[0] or get_current_version(root)
    if not current:
        cprint(f"{YELLOW}Cannot read current version for auto-bump — falling back to 'patch'.{NC}")
        return "patch"
    try:
        r = subprocess.run(
            [cliff_bin, "--bumped-version"],
            capture_output=True,
            text=True,
            cwd=str(root),
            check=False,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return "patch"
    if r.returncode != 0:
        return "patch"
    out = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
    bumped = out.lstrip("v").strip()
    if not bumped or bumped == current:
        return "patch"
    try:
        cur = [int(p) for p in current.split(".")[:3]]
        nxt = [int(p) for p in bumped.split(".")[:3]]
        while len(cur) < 3:
            cur.append(0)
        while len(nxt) < 3:
            nxt.append(0)
    except ValueError:
        return "patch"
    if nxt[0] > cur[0]:
        return "major"
    if nxt[1] > cur[1]:
        return "minor"
    return "patch"


def _run_secret_scan(root: Path, args: list[str], what: str) -> None:
    """Run scripts/lib/staged_secret_scan.py in `root`; exit 1 unless it exits 0 (clean or inert).

    TRDD-FNPDFZWU increment 2. OWNER ORDER 2026-11-18: no secret may reach the changelog, the GitHub release notes
    or package metadata, so the scan runs BEFORE git-cliff and again on the release text. A scanner that could not run
    (exit 2) blocks too: a scan that did not run is not a clean scan. It runs as a subprocess because the library
    freezes its git environment at import. It prints commit, file, line and kind, never a value.
    """
    scanner = Path(__file__).resolve().parent / "lib" / "staged_secret_scan.py"
    try:
        r = subprocess.run([sys.executable, str(scanner), *args], cwd=str(root), capture_output=True, text=True, check=False, timeout=900)
    except (OSError, subprocess.SubprocessError):
        cprint(f"{RED}Secret scan of {what} could not be started or timed out — the publish is blocked.{NC}")
        sys.exit(1)
    if r.stdout.strip():
        cprint(r.stdout.rstrip())
    # Always forward stderr: it carries the exemption disclosure ("N finding(s) exempted by .janitor-secret-allow", "M of them by
    # entries not present at the base"), which must be visible on a PASSING scan too, not only when the scan blocks.
    if r.stderr.strip():
        print(r.stderr.strip(), file=sys.stderr)
    if r.returncode != 0:
        cprint(f"{RED}Secret scan of {what} blocked the publish (exit {r.returncode}). Nothing was committed or pushed by this step.{NC}")
        sys.exit(1)


def _last_release_tag(root: Path, new_ver: str) -> str | None:
    """The nearest release tag reachable from HEAD, skipping the tag of the version being released, or None.

    git-cliff groups commits by `tag_pattern = "v[0-9].*"` (cliff.toml) and stage_changelog names no tag, so this
    mirrors that pattern. The tag of `new_ver` is skipped because an interrupted publish can leave it local
    (`_drop_unpublished_stale_tags` only runs inside stage_changelog). None on any failure: the caller then scans the
    whole of HEAD, which is a superset, so a failing lookup can only widen the scan, never narrow it.
    """
    try:
        r = subprocess.run(
            [exe("git"), "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", "--exclude", f"v{new_ver}", "HEAD"],
            capture_output=True, text=True, cwd=str(root), check=False, timeout=30, env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def _preview_release_notes(root: Path, new_ver: str) -> str | None:
    """The changelog section git-cliff would render for `v<new_ver>`, written to stdout (nothing on disk), or None when stage_changelog would skip.

    WHY: stage_changelog writes CHANGELOG.md, and stage_bump has already rewritten files by then. Rendering the same section
    to stdout lets the release-notes scan run before any file is touched. Exit 1 when git-cliff fails, like the scan itself:
    a text that could not be produced is a text that was not scanned.
    """
    if not shutil.which("git-cliff") or not (root / "cliff.toml").is_file():
        return None
    try:
        r = subprocess.run(
            [exe("git-cliff"), "--tag", f"v{new_ver}", "--unreleased", "--strip", "header"],
            capture_output=True, text=True, cwd=str(root), check=False, timeout=120, env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        r = None
    if r is None or r.returncode != 0:
        cprint(f"{RED}git-cliff could not render the release notes preview — the secret scan of the notes did not run, the publish is blocked.{NC}")
        sys.exit(1)
    return r.stdout


def stage_secret_scan(root: Path, new_ver: str) -> None:
    """Scan every commit git-cliff will read (the last release tag..HEAD, or all of HEAD with no tag), and the release notes it would render, for secrets.

    Called BEFORE stage_bump: both scans only read git (the preview is git-cliff writing to stdout), so a block leaves the
    working tree exactly as it was. Also runs on a dry run. The notes are scanned again from the real CHANGELOG.md after
    stage_changelog and from the text passed to `gh release create`; those later scans are a safety net only.
    """
    cprint(f"\n{BOLD}[secret scan] Scanning the commits git-cliff will read...{NC}")
    tag = _last_release_tag(root, new_ver)
    rev_range = f"{tag}..HEAD" if tag else "HEAD"
    _run_secret_scan(root, ["--range", rev_range], f"the commits {rev_range}")
    preview = _preview_release_notes(root, new_ver)
    if preview is not None:
        scan_release_text(root, "the release notes preview", preview)
    cprint(f"  {GREEN}No secret in {rev_range}.{NC}")


def scan_release_text(root: Path, label: str, text: str) -> None:
    """Exit 1 if `text` (the new CHANGELOG section or the GitHub release notes) holds a secret; any finding blocks, there is no baseline."""
    fd, tmp = tempfile.mkstemp(prefix="release-text-scan-", suffix=".md")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        _run_secret_scan(root, ["--message-file", tmp], label)
    finally:
        Path(tmp).unlink(missing_ok=True)


def stage_changelog(root: Path, new_ver: str, dry_run: bool) -> None:
    """Step 9: Generate CHANGELOG.md with git-cliff using the bumped tag.

        git cliff --bump --tag v<NEXT> -o CHANGELOG.md

    --bump          promote the unreleased section into a dated tag entry
    --tag v<NEXT>   label the new entry with the computed version (prefixed v)
    -o CHANGELOG.md write the regenerated changelog back to disk

    `--unreleased` MUST NOT appear here. `-o` OVERWRITES the file, so
    restricting the content to the unreleased window and then writing leaves a
    CHANGELOG containing only the release just generated — every prior entry is
    destroyed and the history is unrecoverable from the artifact. Rendering the
    full history from the commit log is also IDEMPOTENT: running this step
    twice for the same version produces the same file. `--prepend` is the WRONG
    fix — it accumulates, so a publish retried after a failed downstream gate
    silently duplicates a section.

    Consequence worth stating on purpose: CHANGELOG.md is fully DERIVED from
    conventional commits, so hand-written prose in it does not survive a
    publish. Put release prose in the commit messages.
    """
    cprint(f"\n{BOLD}[9/11] Generating changelog (git-cliff)...{NC}")
    if not shutil.which("git-cliff"):
        cprint(f"  {YELLOW}git-cliff not installed — skipping changelog.{NC}")
        return
    cliff_toml = root / "cliff.toml"
    if not cliff_toml.is_file():
        cprint(f"  {YELLOW}No cliff.toml — skipping changelog.{NC}")
        return
    tag = f"v{new_ver}"
    if dry_run:
        cprint(f"  Would run: git-cliff --bump --tag {tag} -o CHANGELOG.md")
        return
    _drop_unpublished_stale_tags(root, [t for t in (tag, _dependency_tag_name(root, new_ver)) if t])
    run(
        ["git-cliff", "--bump", "--tag", tag, "-o", "CHANGELOG.md"],
        cwd=root,
    )
    cprint(f"  {GREEN}CHANGELOG.md updated with {tag} (full history).{NC}")

def _refresh_integrity_manifest(root: Path) -> None:
    """Rewrite `.integrity/manifest-sha256.json` so a release ships its OWN baseline.

    The `janitor-self-integrity` detector attests the installed tree against this file,
    so a manifest that predates the release attests nothing: every legitimately changed
    skill/command/rule reads as tampering, and real tampering hides among them. It went
    unnoticed because nothing regenerated it — TRDD-fe45babc describes a "Step 10.5" that
    was never implemented, and by v0.63.3 the manifest was three releases stale (CLAUDE.md
    hashed 83a3e39c live vs fed37541 recorded).

    Placement is load-bearing: AFTER the bump, the README badge and the changelog have
    rewritten files the manifest covers, and BEFORE the commit that ships it.
    """
    gen = root / "scripts" / "generate_integrity_manifest.py"
    if not gen.is_file():
        cprint(f"  {YELLOW}WARNING: {gen.name} is missing — shipping the previous "
               f"integrity manifest. The self-integrity detector will be stale.{NC}")
        return
    run(["uv", "run", str(gen), "--root", str(root)], cwd=root)


def _rev_parse_commit(root: Path, rev: str) -> str | None:
    """The commit sha `rev` resolves to, or None if it does not resolve.

    `^{commit}` PEELS an annotated tag to its commit. Without it a tag compares
    unequal to the very commit it points at, because an annotated tag's own sha
    is the tag OBJECT's — which is how a stale-tag check can pass while
    silently comparing two different kinds of thing (TRDD-S7FIQTCO).
    """
    try:
        r = subprocess.run(
            [exe("git"), "rev-parse", "--verify", f"{rev}^{{commit}}"],
            capture_output=True, text=True, cwd=str(root),
            check=False, timeout=10, env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    out = r.stdout.strip()
    return out if r.returncode == 0 and out else None


def _default_branch_fast_forward_ref(root: Path, *, fetch: bool = True) -> str | None:
    """The refspec that also fast-forwards origin's DEFAULT branch, or None.

    WHY: the release push is `git push --atomic origin HEAD <tags>`, and `HEAD`
    updates only the same-named branch. Published from a non-default branch
    (release/janitor-next), origin main never moved, and the marketplace
    resolves the plugin from the default branch: installs kept seeing
    plugin.json 3.11.1 while 3.12.0 and 3.13.0 existed only as tags.

    Returned only for a PURE fast-forward (origin/<default> is an ancestor of
    HEAD), so the same atomic push advances the default branch or nothing
    lands. Never a force, never a merge. Every doubt (detached HEAD, already
    on the default branch, unresolvable default, failed fetch, diverged
    history, any exception) returns None with a printed reason: the publish
    then proceeds exactly as before, it never fails toward an unexpected push.
    """
    def _note(why: str) -> None:
        cprint(f"  {YELLOW}Not fast-forwarding the default branch: {why}{NC}")

    def _git(*args: str, timeout: int = 15) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [exe("git"), *args], capture_output=True, text=True, cwd=str(root),
            check=False, timeout=timeout, env=_readonly_git_env(),
        )

    try:
        head = _git("symbolic-ref", "--short", "-q", "HEAD")
        current = head.stdout.strip()
        if head.returncode != 0 or not current:
            _note("HEAD is detached.")
            return None
        default = ""
        sym = _git("symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD")
        sym_out = sym.stdout.strip()
        if sym.returncode == 0 and sym_out.startswith("origin/"):
            default = sym_out[len("origin/"):]
        if not default:
            # Fallback to `main` ONLY when origin really has it: a guessed name
            # would push a brand-new branch instead of advancing the default.
            probe = _git("ls-remote", "--exit-code", "origin", "refs/heads/main", timeout=60)
            if probe.returncode == 0:
                default = "main"
        if not default:
            _note("origin's default branch cannot be resolved (no origin/HEAD, no main on origin).")
            return None
        if current == default:
            _note(f"the current branch is the default branch '{default}'; pushing HEAD already updates it.")
            return None
        # Explicit refspec so the tracking ref is refreshed even without a
        # configured remote.origin.fetch; the ancestry check below must see
        # the CURRENT tip on origin, not a stale local copy. A dry run
        # (fetch=False) changes nothing locally and reads the tracking ref as is.
        if fetch:
            fetched = _git("fetch", "--quiet", "origin",
                           f"+refs/heads/{default}:refs/remotes/origin/{default}", timeout=120)
            if fetched.returncode != 0:
                _note(f"`git fetch origin {default}` failed (exit {fetched.returncode}).")
                return None
        anc = _git("merge-base", "--is-ancestor", f"refs/remotes/origin/{default}", "HEAD")
        if anc.returncode != 0:
            _note(f"origin/{default} is not an ancestor of HEAD (diverged, or the check "
                  f"failed: exit {anc.returncode}); it is never forced and never merged.")
            return None
    except Exception as exc:  # any surprise falls back to the old push, never a new one
        _note(f"the check raised {type(exc).__name__}: {exc}.")
        return None
    return f"HEAD:refs/heads/{default}"


def _default_branch_ff_summary(root: Path, ff_ref: str) -> str:
    """`'main' <old sha> -> <new sha>` for the fast-forward line printed before the push."""
    default = ff_ref.split("refs/heads/", 1)[1]
    old = _rev_parse_commit(root, f"refs/remotes/origin/{default}") or "?"
    new = _rev_parse_commit(root, "HEAD") or "?"
    return f"'{default}' {old[:12]} -> {new[:12]}"


def _remote_tag_commit(root: Path, tag: str) -> str | None:
    """The COMMIT `tag` names ON ORIGIN, or None if it cannot be determined.

    Why this exists rather than reusing `_rev_parse_commit` (review finding):
    the post-push check resolved the tag LOCALLY, so in the one scenario it was
    added for — ai-maestro#62 R3, "a push that executed and silently failed its
    ref-update" — the remote tag is stale while the LOCAL tag equals HEAD, and
    the check printed `Verified on remote`. It gave a green on precisely the
    case it exists to catch. Asking origin is the whole point.

    THE PEELING TRAP, same one `_rev_parse_commit` documents, on the other side:
    `ls-remote` prints the tag OBJECT's sha for `refs/tags/X` and the commit only
    on the extra `refs/tags/X^{}` line. Comparing the object sha against a
    `rev-parse ...^{commit}` sha would mismatch on EVERY annotated tag — a false
    alarm on every publish.

    SO THE TWO BRANCHES BELOW ARE BOTH LIVE, and neither is defensive noise:
    the `^{}` line is preferred and is what an ANNOTATED tag resolves through;
    the `plain` fallback is the LIGHTWEIGHT-tag path, where no `^{}` ref is
    advertised at all and the single sha already IS the commit. Deleting the
    fallback breaks lightweight tags; deleting the preference breaks annotated
    ones.

    THE SECOND REFSPEC IS LOAD-BEARING, not belt-and-braces. Measured 2026-09-04
    on git 2.55.0 against a local bare origin holding one annotated tag at HEAD
    946d207a:

        $ git ls-remote --tags origin 'refs/tags/v1.0.0' 'refs/tags/v1.0.0^{}'
        fc630189…  refs/tags/v1.0.0        <- the TAG OBJECT
        946d207a…  refs/tags/v1.0.0^{}     <- the commit, == HEAD

        $ git ls-remote --tags origin 'refs/tags/v1.0.0'
        fc630189…  refs/tags/v1.0.0        <- and NOTHING else

    So asking for the plain ref alone returns only the tag object and the peeled
    line never appears. Dropping the second refspec would silently turn every
    annotated-tag comparison into object-sha-vs-commit-sha.
    """
    try:
        r = subprocess.run(
            [exe("git"), "ls-remote", "--tags", "origin", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"],
            capture_output=True, text=True, cwd=str(root),
            check=False, timeout=30, env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    plain: str | None = None
    for line in (r.stdout or "").splitlines():
        parts = line.split("\t")
        if len(parts) != 2:
            continue
        sha, ref = parts[0].strip(), parts[1].strip()
        if ref == f"refs/tags/{tag}^{{}}":
            return sha  # the peeled commit — authoritative for an annotated tag
        if ref == f"refs/tags/{tag}":
            plain = sha
    return plain


def _remote_tag_state(root: Path, tag: str) -> bool | None:
    """True = origin has `tag`, False = it does not, None = COULD NOT ASK.

    The tri-state `_remote_tag_exists` collapses. That collapse is right for the
    post-push verification (an unreachable remote must not print a green
    "Verified"), and WRONG for any caller where the negative answer authorizes a
    mutation: there, False-on-network-error would license rewriting a published
    tag on a blip. Callers that act on "not published" must branch on None
    separately (TRDD-S7FIQTCO).
    """
    try:
        r = subprocess.run(
            [exe("git"), "ls-remote", "--tags", "origin", f"refs/tags/{tag}"],
            capture_output=True, text=True, cwd=str(root),
            check=False, timeout=30, env=_readonly_git_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return bool(r.stdout.strip())


def _remote_tag_exists(root: Path, tag: str) -> bool:
    """True iff `tag` exists on origin, per `git ls-remote`.

    Asks the REMOTE rather than trusting that the push stage ran: a push that
    executed and silently failed its ref-update is otherwise indistinguishable
    from one that worked, and the plugin then reports a green publish while
    being undependable (ai-maestro#62 R3).

    Any failure to answer (network down, timeout, git error) returns False, so
    the caller reports UNVERIFIED — never a false green. One source of truth
    with `_remote_tag_state`: this is that tri-state with None folded into
    False, which is safe HERE and unsafe for a caller that mutates on False.
    """
    return _remote_tag_state(root, tag) is True


def _remote_tag_verdict(tag: str, tagged: str | None, pushed_head: str | None) -> list[str]:
    """The post-push verdict for one tag already known to EXIST on origin.

    THREE branches, not two, and the third is the whole reason this is a
    separate function. CANNOT-CHECK IS NEVER A PASS — the rule
    `stage_install_smoke` states in its own docstring — so an unresolvable
    commit reports UNVERIFIED rather than falling into the happy branch.

    This was inlined and got it wrong twice in one session (TRDD-S7FIQTCO):
    first by resolving the tag LOCALLY, so the silent-ref-update-failure case
    it exists for printed "Verified"; then, once the resolution was made
    REMOTE, by folding the newly-reachable None into the `else`. Both were
    false greens produced by a two-way branch on three-way information.
    Extracted so the branch selection is directly testable instead of being
    reachable only through a real bump-commit-push.
    """
    if pushed_head is None or tagged is None:
        return [f"  {YELLOW}{tag} is on origin, but its commit could not be compared to the "
                f"pushed head — UNVERIFIED, not a pass.{NC}",
                f"  {YELLOW}  Check by hand: git ls-remote --tags origin "
                f"'refs/tags/{tag}^{{}}'{NC}"]
    if tagged != pushed_head:
        return [f"  {RED}WRONG COMMIT: {tag} is on origin but resolves to {tagged[:8]}, "
                f"not the pushed head {pushed_head[:8]}.{NC}",
                f"  {RED}  The release names a commit that is not what was just pushed — "
                f"treat this release as suspect.{NC}",
                f"  {RED}  Inspect: git log --oneline {tag}..HEAD{NC}"]
    return [f"  {GREEN}Verified on remote: {tag}{NC}"]


_TagVerdict = Literal["skip", "retag", "refuse"]


def _stale_tag_plan(root: Path, tag: str) -> tuple[_TagVerdict, list[str]]:
    """Decide what to do about an existing local `tag`, WITHOUT touching anything.

    THE BUG THIS EXISTS FOR (TRDD-S7FIQTCO, measured on release 3.4.14): when a
    previous publish created the local tag and died before pushing, the recovery
    path re-bumps to the SAME version — a second `chore: bump version to <N>`
    commit — but used to leave the tag on the FIRST bump commit. The push then
    carried a tag naming a commit BEHIND the head it pushed, and every
    downstream signal stayed green: `Verified on remote` only asked whether the
    tag EXISTS. On 3.4.14 the tag was 4 commits behind main. Impact that day was
    nil, but a functional commit landing in that window would have shipped a
    release silently missing it.

    NOT a blanket force-move. A tag ALREADY on origin is published history:
    other clones, the release, and anything that fetched it all name that
    commit. Silently redefining it is the destructive case, so that REFUSES and
    stops the publish — the operator deletes the remote tag deliberately.

    DECIDING is separated from ACTING so `stage_commit_and_push` can decide for
    EVERY tag before moving ANY of them. It creates two — the plain `v<N>` and
    the `<plugin>--v<N>` dependency tag — and per-tag decide-then-act meant a
    refusal on the second could land after the first was already force-moved,
    leaving a partially-applied mutation the operator was never told about and a
    re-run that took a different branch (review finding).

    Returns ('skip'|'retag'|'refuse', lines to print).
    """
    head = _rev_parse_commit(root, "HEAD")
    tagged = _rev_parse_commit(root, tag)
    if head is None or tagged is None:
        # Cannot answer ⇒ do not act. Leaving the tag put is the pre-existing
        # behaviour; force-moving on an unreadable comparison would be worse.
        return "skip", [f"  {YELLOW}Tag {tag} exists locally but could not be compared to HEAD "
                        f"(head={head}, tag={tagged}) — leaving it untouched.{NC}"]
    if tagged == head:
        return "skip", [f"  {YELLOW}Tag {tag} already exists locally and points at HEAD "
                        f"— skipping tag step.{NC}"]
    # FAIL CLOSED ON "CANNOT ASK", not just on "yes". `_remote_tag_exists` answers
    # False for BOTH "origin does not have it" and "the network was unreachable" —
    # correct for its own caller (never a false green) and exactly inverted here,
    # where False is what AUTHORIZES a force-move. A network blip would license
    # rewriting a published tag. Force-moving needs PROOF the tag is unpublished,
    # so an unknown answer refuses like a present one.
    # `is not False` is LOAD-BEARING — do NOT "simplify" it to `if published:`,
    # which restores the exact bug. `_remote_tag_state` is tri-state and answers
    # None for BOTH "the network was unreachable" and "no origin is configured".
    # Its bool-collapsing sibling `_remote_tag_exists` folds None to False so its
    # own caller never prints a false green; here False is what AUTHORIZES a
    # force-move, so the same fold would let a blip license rewriting a PUBLISHED
    # tag. Force-moving needs PROOF the tag is unpublished: unknown refuses like
    # present.
    published = _remote_tag_state(root, tag)
    if published is not False:
        _why = ("exists on origin already and points at" if published
                else "could not be queried on origin (unreachable, or no origin configured); it points at")
        lines = [f"  {RED}BLOCKED: {tag} {_why} {tagged[:8]}, "
                 f"not the head being published ({head[:8]}).{NC}"]
        if published:
            lines += [f"  {RED}  That tag is published history — moving it would redefine a release{NC}",
                      f"  {RED}  other clones have already fetched. Refusing.{NC}",
                      f"  {RED}  Resolve deliberately: delete the remote tag by hand{NC}",
                      f"  {RED}    git push origin :refs/tags/{tag}{NC}",
                      # NOT "publish the next version": while origin's plugin.json is
                      # behind this tag, the interrupted-publish baseline re-selects
                      # THIS version every run, so there is no next version to reach
                      # without deleting the tag first. Saying otherwise sends the
                      # operator in a circle (review finding).
                      f"  {RED}  then re-run. Note this leaves a bump commit for this version{NC}",
                      f"  {RED}  COMMITTED LOCALLY and unpushed.{NC}"]
        else:
            lines += [f"  {RED}  Refusing to move a tag that cannot be PROVEN unpublished.{NC}",
                      f"  {RED}  Re-run once origin is reachable and configured.{NC}"]
        return "refuse", lines
    return "retag", [f"  {YELLOW}Tag {tag} is stale (points at {tagged[:8]}, HEAD is {head[:8]}) — "
                     f"re-pointing it (interrupted-publish recovery).{NC}"]

def _drop_unpublished_stale_tags(root: Path, tags: list[str]) -> None:
    """Delete each LOCAL tag that origin PROVABLY does not have, before git-cliff runs.

    WHY (TRDD-TNNII9S8): an interrupted publish leaves `v<N>` locally. git-cliff
    treats a tag it can see as an already-released version, so `--bump --tag v<N>`
    rendered TWO `## [<N>]` sections. Step 10 (`stage_commit_and_push`) re-mints the
    tag at the bump commit afterwards, so dropping it here loses nothing.

    Only `_remote_tag_state(...) is False` authorizes the delete. A tag ON origin is
    published history and a tag whose remote state is unknown (None) is unproven:
    both are left for step 10's `_stale_tag_plan`, which refuses on them.
    """
    for tag in tags:
        if _local_tag_exists(root, tag) and _remote_tag_state(root, tag) is False:
            cprint(f"  {YELLOW}Dropping stale unpublished local tag {tag} so git-cliff "
                   f"does not count it as a release (step 10 re-creates it).{NC}")
            run(["git", "tag", "-d", tag], cwd=root)


def stage_commit_and_push(root: Path, new_ver: str, dry_run: bool) -> None:
    """Step 10: Commit, tag, push. Idempotent on commit + tag.

    Idempotency: if HEAD's subject is already `chore: bump version to <new_ver>`
    AND the working tree is clean, skip the commit step (interrupted-publish
    recovery). If the tag already exists locally, skip the tag step. The push
    always runs — that is what brings the remote into sync.

    TRDD-bbff5bc5 §5: gh-auth precheck runs BEFORE the first push so the
    user gets an actionable error if their gh CLI is unauthed/lacks push
    perm — instead of an opaque git push failure mid-pipeline.
    """
    cprint(f"\n{BOLD}[10/11] Committing and pushing...{NC}")
    # Before the tree is inspected: a regenerated manifest must count as dirty here, or
    # it would sit uncommitted and the next publish would refuse it as a stray file.
    if not dry_run:
        _refresh_integrity_manifest(root)
    tag = f"v{new_ver}"
    # The DEPENDENCY-RESOLUTION tag. Since Claude Code 2.1.110 a version-constrained
    # dependency ({"name": "<plugin>", "version": ">=1.2"}) is resolved by listing this
    # repo's tags, keeping only those starting with "<plugin>--v", and fetching the
    # highest one satisfying the range. The plain vX.Y.Z tag is IGNORED by that
    # resolver, so a plugin shipping only vX.Y.Z cannot be depended upon: every
    # dependent fails to install with `no-matching-tag` and is DISABLED.
    #
    # It stays invisible until someone installs clean (an already-installed dependent
    # keeps working), which is exactly how it went unnoticed in the wild. So both tags
    # are created and pushed in the SAME atomic push -- a release can never ship with
    # one and not the other. NOTE the separator is a DOUBLE hyphen (`--v`); a single
    # `-v` does not match the resolver's prefix filter.
    dep_tag = _dependency_tag_name(root, new_ver)
    expected_subject = f"chore: bump version to {new_ver}"
    head_subject = _head_commit_message(root)
    tree_clean = _git_porcelain_clean(root)
    tag_exists = _local_tag_exists(root, tag)
    dep_tag_exists = dep_tag is not None and _local_tag_exists(root, dep_tag)
    push_refs = ["HEAD", tag] + ([dep_tag] if dep_tag else [])

    if dry_run:
        if head_subject == expected_subject and tree_clean:
            cprint(f"  Would skip commit (HEAD already '{expected_subject}', tree clean)")
        else:
            would_stage, would_refuse = _release_paths(root)
            cprint(f"  Would commit: {expected_subject}")
            cprint(f"  Would stage: {', '.join(would_stage) or '(nothing)'}")
            if would_refuse:
                cprint(f"  {RED}Would REFUSE — not release artifacts: "
                       f"{', '.join(would_refuse)}{NC}")
        if tag_exists:
            # NOT "would skip" any more: the real run re-points a stale tag or
            # BLOCKS on a published one. A sha-accurate preview is impossible
            # here — in dry-run the bump has not happened, so HEAD is not the
            # commit the real run compares against — so say what the real run
            # DECIDES BETWEEN rather than predicting which branch it takes
            # (review finding: the old wording told the operator "would skip"
            # immediately before a real run would exit 1, in exactly the
            # interrupted-publish state where someone dry-runs first).
            cprint(f"  Would reconcile tag (exists locally): {tag} — the real run re-points it at "
                   f"the bump commit, or BLOCKS if it is already on origin")
        else:
            cprint(f"  Would tag: {tag}")
        if dep_tag is None:
            cprint(f"  {YELLOW}Would SKIP the dependency tag - plugin name unreadable.{NC}")
        elif dep_tag_exists:
            cprint(f"  Would reconcile dependency tag (exists locally): {dep_tag} — same "
                   f"re-point-or-BLOCK decision as above")
        else:
            cprint(f"  Would tag (dependency resolution): {dep_tag}")
        # The marketplace installs from the DEFAULT branch, so a release from a
        # side branch must advance it too, or installs never see the new version.
        # fetch=False: a dry run must not touch the local tracking ref.
        _ff_ref = _default_branch_fast_forward_ref(root, fetch=False)
        if _ff_ref is not None:
            push_refs.append(_ff_ref)
            cprint(f"  Would fast-forward origin's default branch "
                   f"{_default_branch_ff_summary(root, _ff_ref)} (HEAD before the bump commit)")
        cprint(f"  Would push (atomic): origin {' '.join(push_refs)}")
        return

    if head_subject == expected_subject and tree_clean:
        cprint(f"  {YELLOW}HEAD is already '{expected_subject}' and tree is clean — "
               f"skipping commit (interrupted-publish recovery).{NC}")
    else:
        to_stage, unexpected = _release_paths(root)
        if unexpected:
            cprint(f"  {RED}REFUSED: the tree carries files that are not release "
                   f"artifacts:{NC}")
            for rel in unexpected:
                cprint(f"    {RED}{rel}{NC}")
            cprint(f"  {RED}Step 1 proved the tree clean, so these appeared while the "
                   f"pipeline ran. Commit or remove them and re-run — they will not be "
                   f"folded into '{expected_subject}'.{NC}")
            sys.exit(1)
        if not to_stage:
            cprint(f"  {RED}REFUSED: nothing to stage, yet HEAD is not "
                   f"'{expected_subject}'. Refuse to guess what state this is.{NC}")
            sys.exit(1)
        # Pre-flight orphan-lock recovery (TRDD-TUWUB0SG): a git writer killed by an
        # earlier timeout (ours or any other tool's) leaves a .git/index.lock that
        # would fail this add+commit with a message a human then has to decode.
        # clear_stale_index_lock is the janitor#245 general recovery with ALL its
        # guards (lsof holder probe, age floor, process snapshot) — a live, fresh,
        # or ambiguous lock is left alone and the commit fails loudly as before.
        # Measured live on this repo 2026-08-18 23:32.
        sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
        import git_utils  # noqa: PLC0415 -- local import; only exe_path is imported at module top
        if git_utils.clear_stale_index_lock(root) == "removed":
            cprint(f"  {YELLOW}Recovered a stale orphaned .git/index.lock "
                   f"(janitor#245 guards all clear) before committing.{NC}")
        _git_write_or_recover_lock(["git", "add", "--", *to_stage], root)
        _git_write_or_recover_lock(["git", "commit", "-m", expected_subject], root)

    # DECIDE FOR BOTH TAGS BEFORE MOVING EITHER. Deciding-then-acting per tag
    # meant a refusal on the dependency tag could land AFTER the plain tag had
    # already been force-moved — a partially-applied mutation the operator was
    # never told about, and a re-run that then took a different branch
    # (TRDD-S7FIQTCO, review finding).
    # The verdict is a Literal, not a bare str — but the Literal alone closes
    # only HALF the hole, so do not read it as more than it is. MEASURED with a
    # probe on both checkers: a bad string RETURNED by `_stale_tag_plan` is a
    # type error in mypy and pyright; a bad string COMPARED here (`_v ==
    # "retagg"`) is flagged by neither, and a properly-added fourth verdict
    # would type-check while this loop ignored it — silently meaning "leave the
    # stale tag in place and push it", the original defect restored with no
    # error. `assert_never` below is what actually closes the consumer half.
    _plans: list[tuple[str, _TagVerdict, list[str]]] = []
    if tag_exists:
        _v, _lines = _stale_tag_plan(root, tag)
        _plans.append((tag, _v, _lines))
    if dep_tag is not None and dep_tag_exists:
        _v, _lines = _stale_tag_plan(root, dep_tag)
        _plans.append((dep_tag, _v, _lines))
    for _, _v, _lines in _plans:
        for _line in _lines:
            cprint(_line)
    _retag: set[str] = set()
    _refused = False
    for _t, _v, _ in _plans:
        # EXHAUSTIVE on purpose. A bare `if refuse / if retag` pair would let a
        # future fourth verdict fall through to "do nothing", which here means
        # pushing the stale tag — the exact defect this card exists for, and the
        # one the Literal does NOT catch on this side.
        if _v == "refuse":
            _refused = True
        elif _v == "retag":
            _retag.add(_t)
        elif _v == "skip":
            pass
        else:
            # `assert_never`, not `assert False` / `raise AssertionError`: the
            # `Never`-typed parameter is what makes a fourth verdict a TYPE
            # error, proved by adding "defer" to `_TagVerdict` — mypy AND
            # pyright both reject it, and the gate runs both. A plain raise
            # would catch it only at runtime, on a branch that by construction
            # never runs. (Its body IS a `raise`, so `-O` cannot strip it the
            # way it would an `assert` — but that is a footnote, not the
            # reason: nothing here runs under -O.)
            assert_never(_v)
    if _refused:
        sys.exit(1)

    if tag_exists:
        if tag in _retag:
            run(["git", "tag", "-f", "-a", tag, "-m", f"Release {tag}"], cwd=root)
    else:
        run(["git", "tag", "-a", tag, "-m", f"Release {tag}"], cwd=root)

    if dep_tag is None:
        # Warn loudly rather than silently omitting it: a silent skip is precisely how
        # this defect survived unnoticed across many releases.
        cprint(f"  {YELLOW}WARNING: cannot read the plugin name from "
               f".claude-plugin/plugin.json - SKIPPING the dependency tag. Dependent "
               f"plugins will fail to resolve this release with `no-matching-tag`.{NC}")
    elif dep_tag_exists:
        if dep_tag in _retag:
            run(["git", "tag", "-f", "-a", dep_tag, "-m", f"{_plugin_name(root)} {new_ver}"], cwd=root)
    else:
        run(["git", "tag", "-a", dep_tag, "-m", f"{_plugin_name(root)} {new_ver}"], cwd=root)

    # DEFAULT-BRANCH FAST-FORWARD. `HEAD` in push_refs updates only the
    # same-named branch, and the marketplace installs from the default branch:
    # 3.12.0 and 3.13.0 shipped from release/janitor-next as tags only while
    # installs kept seeing 3.11.1. A pure fast-forward of the default branch
    # rides the SAME atomic push (all refs land or none do); anything else
    # (diverged, unresolvable, fetch failed) leaves the push exactly as before.
    _ff_ref = _default_branch_fast_forward_ref(root)
    if _ff_ref is not None:
        push_refs.append(_ff_ref)
        cprint(f"  {BLUE}Fast-forwarding origin's default branch "
               f"{_default_branch_ff_summary(root, _ff_ref)} in the same atomic push.{NC}")

    # gh-auth precheck — fail fast with actionable error if gh missing/unauthed.
    owner, repo = _resolve_owner_repo(root)
    _ensure_gh_auth(owner, repo)
    # Atomic push: commit + tag land together or not at all. Eliminates the
    # half-published-state failure mode where `git push origin HEAD --tags`
    # could push the commit, fail on the tag (rejected/network), and leave
    # the remote with an unreleased commit + no tag. `--atomic` is a single
    # transaction in the wire protocol; the server rolls back if any ref
    # update fails. git_with_retry still wraps the call so transient
    # network hiccups (4xx-class permanent errors fall through immediately).
    # The explicit timeout/attempts are load-bearing: this push runs the whole
    # pre-push gate inside its wall clock — see _PUSH_TIMEOUT_SEC.
    cprint(f"  {BLUE}$ git push --atomic origin {' '.join(push_refs)}{NC}")
    git_with_retry(
        ["git", "push", "--atomic", "origin", *push_refs],
        cwd=str(root), capture_output=False,
        timeout=_PUSH_TIMEOUT_SEC, max_attempts=_PUSH_MAX_ATTEMPTS,
    )
    _pushed = tag if dep_tag is None else f"{tag} + {dep_tag}"
    cprint(f"  {GREEN}Pushed {_pushed} atomically.{NC}")
    # PROVE THE TAG, not the stage (ai-maestro#62 R3). A push stage that ran and
    # silently failed its ref-update looks exactly like one that worked, and the
    # plugin then reports a green publish while being undependable. ls-remote
    # asks the remote itself.
    #
    # Never a false green AND never a false block: the refs are already pushed by
    # this point, so failing the run could not un-push them — an unverifiable tag
    # is reported UNVERIFIED with the command to check it by hand.
    # EXISTENCE IS NOT ENOUGH (TRDD-S7FIQTCO). The check below used to ask only
    # whether the tag was on origin, so a tag pointing 4 commits behind the head
    # it shipped with reported "Verified on remote" and a green publish. Compare
    # what it RESOLVES TO. This runs post-push and cannot un-push anything, so a
    # mismatch is reported as loudly as possible rather than exiting — the
    # operator needs to see it, and a hard exit here would skip the remaining
    # verifications for the other tag.
    _pushed_head = _rev_parse_commit(root, "HEAD")
    for _verify_tag in (tag, *([dep_tag] if dep_tag else [])):
        if _remote_tag_exists(root, _verify_tag):
            # ORIGIN's copy, not the local ref — resolving locally would print
            # "Verified" in exactly the silent-ref-update-failure case this
            # check exists for. See _remote_tag_commit.
            for _line in _remote_tag_verdict(
                _verify_tag, _remote_tag_commit(root, _verify_tag), _pushed_head,
            ):
                cprint(_line)
        else:
            cprint(f"  {YELLOW}Could NOT verify {_verify_tag} on remote (ls-remote found "
                   f"nothing, or the network was unreachable).{NC}")
            cprint(f"  {YELLOW}  Check with: git ls-remote --tags origin '*{_verify_tag}'{NC}")

_RELEASE_NOTES_MAX_CHARS = 120_000
_RELEASE_NOTES_TRUNCATED_MARKER = (
    "\n\n...(truncated — see CHANGELOG.md in the repository for the complete record)\n"
)


def _release_notes_for(root: Path, new_ver: str) -> str:
    """Extract the newest version's section from CHANGELOG.md for the release body.

    WHY: CHANGELOG.md is now FULL-HISTORY (git-cliff's `--unreleased` flag was
    removed on purpose — it was destroying history — and, unnoticed, had also
    been keeping the release-notes file small). Passing the whole file to
    `gh release create --notes-file` hit GitHub's 125,000-char release-body
    limit on 2026-08-08 (run 12, HTTP 422 "body is too long") once the file
    grew past a handful of releases. The release body is the RELEASE's own
    notes; the full history lives in CHANGELOG.md in-repo — so only the
    newest section belongs in the release. The 120k cap below is the
    invariant that can never 422 again, regardless of how the extraction
    or the fallback behaves.
    """
    changelog_file = root / "CHANGELOG.md"
    text = ""
    if changelog_file.is_file():
        text = changelog_file.read_text(encoding="utf-8")
        # git-cliff emits "## [X.Y.Z] - ..." or "## X.Y.Z - ..." heading shapes.
        # Match the version string on a top-level "## " heading line, then take
        # everything up to (not including) the next "## " heading.
        pattern = re.compile(
            rf"^##\s.*{re.escape(new_ver)}.*$", re.MULTILINE,
        )
        match = pattern.search(text)
        if match:
            start = match.start()
            next_heading = re.search(r"^## ", text[match.end():], re.MULTILINE)
            end = match.end() + next_heading.start() if next_heading else len(text)
            section = text[start:end].rstrip() + "\n"
            if len(section) > _RELEASE_NOTES_MAX_CHARS:
                section = (
                    section[: _RELEASE_NOTES_MAX_CHARS - len(_RELEASE_NOTES_TRUNCATED_MARKER)]
                    + _RELEASE_NOTES_TRUNCATED_MARKER
                )
            return section
    # Fallback: the changelog section could not be resolved (no CHANGELOG.md,
    # or its heading for this version was not found). Use the raw commit log
    # since the previous tag instead of failing the whole release stage.
    preamble = (
        f"(changelog section for v{new_ver} could not be resolved; "
        "showing recent commits instead)\n\n"
    )
    prev_tags = run(
        ["git", "tag", "--sort=-creatordate"], cwd=root, check=False, capture=True,
    ).stdout.splitlines()
    prev_tag = next((t for t in prev_tags if t.strip() and t.strip() != f"v{new_ver}"), None)
    log_range = f"{prev_tag}..HEAD" if prev_tag else "HEAD"
    log_result = run(
        ["git", "log", "--oneline", "-n", "200", log_range], cwd=root, check=False, capture=True,
        env=_readonly_git_env(),
    )
    body = preamble + (log_result.stdout or "(no commits found)\n")
    if len(body) > _RELEASE_NOTES_MAX_CHARS:
        body = body[: _RELEASE_NOTES_MAX_CHARS - len(_RELEASE_NOTES_TRUNCATED_MARKER)] + _RELEASE_NOTES_TRUNCATED_MARKER
    return body


def stage_gh_release(root: Path, new_ver: str, dry_run: bool) -> None:
    """Step 11: Create GitHub release via gh CLI.

    TRDD-bbff5bc5 §5: re-runs the gh-auth precheck before `gh release
    create` so an auth state change between gates 10 and 11 (token
    revoked, account switched) surfaces as an actionable error.
    """
    cprint(f"\n{BOLD}[11/11] Creating GitHub release...{NC}")
    tag = f"v{new_ver}"
    if not shutil.which("gh"):
        cprint(f"  {YELLOW}gh CLI not installed — skipping release.{NC}")
        return
    if dry_run:
        cprint(f"  Would create release: {tag}")
        return
    owner, repo = _resolve_owner_repo(root)
    _ensure_gh_auth(owner, repo)
    changelog_file = root / "CHANGELOG.md"
    # Use --notes-file with ONLY this version's section (see
    # _release_notes_for's docstring — the full CHANGELOG.md 422s past
    # GitHub's 125,000-char release-body limit). Fall back to
    # --generate-notes only when no CHANGELOG is present. Passing both
    # flags simultaneously produces undefined behavior across gh versions
    # (some concatenate, some override) — never both.
    notes_tmp: str | None = None
    args = ["gh", "release", "create", tag, "--title", tag]
    if changelog_file.is_file():
        notes = _release_notes_for(root, new_ver)
        scan_release_text(root, "the release notes", notes)
        fd, notes_tmp = tempfile.mkstemp(prefix="gh-release-notes-", suffix=".md")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(notes)
        args.extend(["--notes-file", notes_tmp])
    else:
        args.append("--generate-notes")
    try:
        cprint(f"  {BLUE}$ {' '.join(args)}{NC}")
        result = gh_with_retry(args, cwd=str(root), check=False, capture_output=True)
    finally:
        if notes_tmp is not None:
            Path(notes_tmp).unlink(missing_ok=True)
    if result.stdout and result.stdout.strip():
        cprint(result.stdout.strip())
    if result.stderr and result.stderr.strip():
        print(result.stderr.strip(), file=sys.stderr)
    if result.returncode == 0:
        cprint(f"  {GREEN}Release created.{NC}")
        return
    # `gh release create` returns an "already_exists" / "already exists"
    # validation error when a release for this tag is already present. On a
    # re-run or interrupted-publish recovery that is the idempotent-success
    # outcome (the release IS there), so it must NOT abort — match either
    # spelling gh emits, case-insensitively.
    combined_err = f"{result.stdout or ''}\n{result.stderr or ''}"
    if re.search(r"already[ _]exists", combined_err, re.IGNORECASE):
        cprint(f"  {YELLOW}Release {tag} already exists — treating as success (idempotent re-run).{NC}")
        return
    # Any other non-zero exit is a genuine failure (auth revoked mid-pipeline,
    # malformed notes file, network exhausted all retries). The tag is already
    # pushed, but the documented final stage did NOT complete — abort so the
    # pipeline does not falsely report success (fail-fast invariant).
    cprint(f"  {RED}Failed to create release (exit code {result.returncode}).{NC}")
    cprint(f"  {RED}  The tag {tag} is pushed; create the release manually or re-run after fixing the cause.{NC}")
    sys.exit(1)


# -- Publish lock ----------------------------------------------------------------
#
# WHY: an agent editing the working tree WHILE publish.py is running trips publish's
# own real-state write guard ("[source-tree] CHANGED: ...") and fails the release —
# happened twice in one session, ~10 minutes of test time each. The lock below makes
# a mid-publish edit mechanically impossible instead of relying on discipline: a
# companion PreToolUse hook (pre-tool-publish-lock.py) reads this file and DENIES
# Edit/Write/MultiEdit/NotebookEdit while a live publish holds it.


def _publish_lock_path(root: Path) -> Path:
    return root / ".janitor" / "state" / "publish-in-progress.json"


def _acquire_publish_lock(root: Path) -> Path | None:
    """Write the publish-lock marker atomically. Returns the lock path on success,
    None on any failure — a lock failure must never break the publish itself."""
    try:
        lock_path = _publish_lock_path(root)
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"pid": os.getpid(), "started": int(time.time()), "repo": str(root)}
        tmp_path = lock_path.with_suffix(f"{lock_path.suffix}.tmp{os.getpid()}")
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp_path, lock_path)
        return lock_path
    except OSError as exc:
        cprint(f"{YELLOW}Warning: could not write publish lock ({exc}) — continuing anyway.{NC}")
        return None


def _lock_pid_is_alive(pid: object) -> bool:
    """True iff `pid` names a process that exists right now. Mirrors the companion
    hook's check (pre-tool-publish-lock.py::_lock_pid_is_live) so the two sides
    agree on what 'live owner' means; PermissionError = exists, owned by another user."""
    if not isinstance(pid, int):
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _reassert_publish_lock(root: Path, lock_path: Path | None) -> Path | None:
    """Re-arm the publish lock if the test gate destroyed it. Returns the live lock path.

    WHY: the lock lives under `.janitor/state/`, and the plugin's OWN test suite runs
    mid-publish with full write access to this repo. One of its tests wrote a lock at the
    REAL repo root and unlinked it in a `finally` — so every publish silently DISARMED its
    own guard at the test gate, then ran the remaining ~10 minutes (validate, bump, commit,
    push, release) unprotected. The test is fixed (`a52d5195`), but the class of bug
    belongs here: this guard must not depend on every future test being careful.

    Deliberately NOT solved by hashing `.janitor/state/` into the real-state write guard —
    that directory churns constantly during a run (detector stamps, and this very lock), so
    hashing it would fail every publish. The precise question is "is MY lock still mine?".

    WARNS, never fails: a vanished lock means the guard is disarmed, not that the release
    is bad. Failing here would turn a disarmed guard into a lost 10-minute run — the exact
    cost the lock exists to prevent.
    """
    if lock_path is None:
        return None
    try:
        live = json.loads(lock_path.read_text(encoding="utf-8"))
        if isinstance(live, dict) and live.get("pid") == os.getpid():
            return lock_path
        # A lock naming ANOTHER pid: only re-take it if that owner is DEAD (review
        # 2026-08-08). A LIVE foreign owner is a genuinely concurrent publish — the
        # guard is not disarmed, it is keyed to them, and the companion hook denies
        # edits for ANY live lock, so protection persists. Stealing it would disarm
        # THEIR remaining stages, the exact unprotected window this function closes.
        # Returning None also keeps our `finally` from deleting their lock at exit.
        if isinstance(live, dict) and _lock_pid_is_alive(live.get("pid")):
            cprint(
                f"{YELLOW}Warning: another live publish (pid {live.get('pid')}) now "
                f"holds the lock — leaving it theirs. Two publishes on one repo will "
                f"almost certainly fail each other's tree guards; investigate.{NC}"
            )
            return None
        detail = "overwritten by a now-dead process"
    except (OSError, json.JSONDecodeError, ValueError):
        detail = "deleted"
    cprint(
        f"{YELLOW}Warning: the publish lock was {detail} during the test gate — the "
        f"mid-publish edit guard ran DISARMED. Re-arming it for the rest of this run. "
        f"A test that touches {lock_path.name} is a bug in that test.{NC}"
    )
    return _acquire_publish_lock(root)


def _release_publish_lock(lock_path: Path | None) -> None:
    """Best-effort removal of the publish-lock marker. Never raises."""
    if lock_path is None:
        return
    try:
        lock_path.unlink(missing_ok=True)
    except OSError:
        pass


_SEMVER_RE = re.compile(r"\bv?(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?)\b")

# The CLI's own wording when a plugin cannot be resolved inside a marketplace.
_NOT_IN_MARKETPLACE_RE = re.compile(
    r"not found in marketplace|marketplace .*not found|marketplace update",
    re.IGNORECASE,
)


def _semvers_in(text: str) -> list[str]:
    """Every semver-shaped token in `text`, in order, without the leading v."""
    return _SEMVER_RE.findall(text)


def _resolve_marketplace_name(root: Path) -> str | None:
    """The marketplace NAME Claude Code installs by (`<plugin>@<name>`).

    Layout B reads the parent marketplace.json directly; Layout A resolves the
    remote marketplace repo from notify-marketplace.yml and reads its manifest.
    Anything unresolvable returns None, which makes the smoke test SKIP with a
    reason — NEVER guess a marketplace name, because installing from the wrong
    one would prove nothing at all.
    """
    layout, details = _detect_layout(root)
    if layout == "B":
        mp_root = details.get("marketplace_root")
        if isinstance(mp_root, Path):
            try:
                data = json.loads((mp_root / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
            name = data.get("name") if isinstance(data, dict) else None
            return name if isinstance(name, str) and name else None
        return None
    if layout == "A":
        owner, repo = details.get("mkt_owner"), details.get("mkt_repo")
        if not (isinstance(owner, str) and isinstance(repo, str)):
            return None
        data = _fetch_remote_marketplace_json(owner, repo)
        name = data.get("name") if isinstance(data, dict) else None
        return name if isinstance(name, str) and name else None
    return None


def _marketplace_is_registered(claude_bin: str, marketplace: str) -> bool:
    """True when `marketplace` appears in `claude plugin marketplace list`.

    READ-ONLY on purpose: running `marketplace add`/`update` to make the smoke
    test pass would mutate the user's global registry as a side effect of
    publishing.

    FAIL-SAFE towards the HARD FAILURE — any inability to answer returns True
    ("assume registered"), so a genuinely uninstallable release is never
    downgraded to SKIPPED by a probe that simply could not run.
    """
    try:
        listing = subprocess.run(
            [claude_bin, "plugin", "marketplace", "list"],
            capture_output=True, text=True, timeout=60, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return True
    if listing.returncode != 0:
        return True
    return marketplace in ((listing.stdout or "") + (listing.stderr or ""))


def stage_install_smoke(root: Path, new_ver: str, dry_run: bool) -> None:
    """Prove the just-published release actually INSTALLS (ai-maestro#62 R2).

    No static check catches an uninstallable release: the manifest validates,
    the tags exist, the marketplace entry is correct — and eleven plugins still
    shipped releases nobody could install. The only proof is installing it.

    Runs POST-RELEASE by necessity, so by DEFAULT it reports loudly rather than
    failing the run: a non-zero exit here could not un-ship anything. Set
    `PLUGIN_REQUIRE_INSTALL_SMOKE=1` for fail-the-release semantics.

    CANNOT-CHECK IS NEVER A PASS, and never a false FAILURE either: a missing
    `claude` CLI (normal on CI), an unresolvable marketplace, or a marketplace
    this host never registered are each reported SKIPPED with the reason.
    """
    cprint(f"\n{BOLD}[post-release] Proving the release installs...{NC}")
    if dry_run:
        cprint(f"  {YELLOW}(dry-run) skipped.{NC}")
        return
    # WHY no skip variable here: stage_bypass_guard refuses every PLUGIN_SKIP_*
    # variable at launch, so an opt-out read here could never take effect and
    # only advertised a bypass the owner's rules forbid (TRDD-LA4MGOJN).
    strict = os.environ.get("PLUGIN_REQUIRE_INSTALL_SMOKE") == "1"
    claude_bin = shutil.which("claude")
    if claude_bin is None:
        cprint(f"  {YELLOW}SKIPPED - the `claude` CLI is not on PATH (normal on a CI runner).{NC}")
        cprint(f"  {YELLOW}  This is NOT a pass: the release was not proven installable here.{NC}")
        return
    plugin_name = _read_plugin_name(root)
    marketplace = _resolve_marketplace_name(root)
    if not (plugin_name and marketplace):
        cprint(f"  {YELLOW}SKIPPED - could not resolve <plugin>@<marketplace> "
               f"(name={plugin_name!r}, marketplace={marketplace!r}).{NC}")
        cprint(f"  {YELLOW}  Not a pass - nothing was installed.{NC}")
        return
    target = f"{plugin_name}@{marketplace}"
    import tempfile  # noqa: PLC0415 - stdlib, imported only on this path
    with tempfile.TemporaryDirectory(prefix="plugin-install-smoke-") as tmp:
        cprint(f"  {BLUE}$ (cd {tmp} && claude plugin install {target} --scope local){NC}")
        try:
            result = subprocess.run(
                [claude_bin, "plugin", "install", target, "--scope", "local"],
                cwd=tmp, capture_output=True, text=True, timeout=300, check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            cprint(f"  {YELLOW}SKIPPED - the install could not be run ({exc}). Not a pass.{NC}")
            return
        # Put back what we took. `--scope local` scopes only the SETTINGS file
        # (in this temp dir, about to vanish) - the payload and its marketplace
        # registration land in shared ~/.claude state, so without this every
        # publish leaves another cached copy behind forever.
        #
        # `--scope local` + `--keep-data` are BOTH safety, not tidiness: the
        # author almost certainly has this plugin installed at USER scope, and a
        # wider uninstall - or one that dropped the persistent data dir - would
        # destroy their real installation to clean up after a smoke test.
        if result.returncode == 0:
            try:
                subprocess.run(
                    [claude_bin, "plugin", "uninstall", target,
                     "--scope", "local", "--keep-data", "-y"],
                    cwd=tmp, capture_output=True, text=True, timeout=120, check=False,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                cprint(f"  {YELLOW}Note: smoke-install cleanup did not run ({exc}).{NC}")
    if result.returncode == 0:
        cprint(f"  {GREEN}{target} installs cleanly (dependencies resolved).{NC}")
        # EVIDENCE REQUIRED for the async-lag note: install stdout is a progress
        # line naming the plugin, not the semver, so a bare
        # `new_ver not in stdout` test fires on EVERY successful run - a note
        # that always fires carries no information and trains you to ignore it.
        resolved = _semvers_in(result.stdout or "")
        if resolved and new_ver not in resolved:
            cprint(f"  {YELLOW}Note: the marketplace resolved v{resolved[0]}, not v{new_ver} "
                   f"(async notify lag) - installability is proven, the listing lags.{NC}")
        return
    combined = (result.stderr or "") + "\n" + (result.stdout or "")
    # Distinguish "this host never registered the marketplace" (an environment
    # gap) from "the marketplace IS registered and does not carry this plugin"
    # (a REAL uninstallable release). Both produce the same message, and
    # reporting the first as a hard failure inverts cannot-check-is-not-a-pass
    # into cannot-check-is-a-fail. FAIL-SAFE: only a marketplace PROVEN
    # unregistered downgrades to SKIPPED.
    if _NOT_IN_MARKETPLACE_RE.search(combined) and not _marketplace_is_registered(claude_bin, marketplace):
        cprint(f"  {YELLOW}SKIPPED - the marketplace {marketplace!r} is not registered on this{NC}")
        cprint(f"  {YELLOW}  host, so the install could not resolve {target}. Not a pass.{NC}")
        cprint(f"  {YELLOW}  Register it (`claude plugin marketplace add <source>`) and re-run.{NC}")
        return
    tail = combined.strip().splitlines()[-8:]
    cprint(f"  {RED}RELEASE IS NOT INSTALLABLE: {target}{NC}")
    cprint(f"  {RED}The release is already public - fix forward with a new release.{NC}")
    for ln in tail:
        cprint(f"  {RED}  {ln}{NC}")
    cprint(f"  {RED}Reproduce: cd $(mktemp -d) && claude plugin install {target} --scope local{NC}")
    if strict:
        cprint(f"  {RED}PLUGIN_REQUIRE_INSTALL_SMOKE=1 - failing the publish run.{NC}")
        sys.exit(1)


# Poll cadence and budget of stage_marketplace_delivery. Module-level so a test
# can set both to 0 and get exactly one fetch with no sleep.
MARKETPLACE_DELIVERY_POLL_S = 15
MARKETPLACE_DELIVERY_TIMEOUT_S = 180


def _marketplace_version_for(data: dict | None, plugin_name: str) -> str | None:
    """The `version` the marketplace manifest lists for `plugin_name`, else None.

    None covers every way of not knowing: no manifest, no `plugins` list, no
    entry by that name, or an entry without a string `version`.
    """
    if not isinstance(data, dict):
        return None
    plugins = data.get("plugins")
    if not isinstance(plugins, list):
        return None
    for entry in plugins:
        if isinstance(entry, dict) and entry.get("name") == plugin_name:
            version = entry.get("version")
            return version if isinstance(version, str) and version else None
    return None


def stage_marketplace_delivery(root: Path, new_ver: str, dry_run: bool) -> None:
    """Prove the online marketplace now LISTS the new version (Layout A).

    WHY: 3.12.0 and 3.13.0 were published while Emasoft/ai-maestro-plugins kept
    listing the janitor at 3.11.1, so `claude plugin update` found nothing to
    update and still reported success. stage_marketplace_registration only
    proves the plugin is REGISTERED there; nothing proved the notify workflow
    actually delivered the new version. This polls the remote manifest until
    the entry carries `new_ver`.

    Post-release like stage_install_smoke, so it reports loudly instead of
    failing the run: the release is already public and an exit here could not
    un-ship it. Cannot-check is reported SKIPPED with the reason, never a pass.
    """
    cprint(f"\n{BOLD}[post-release] Verifying the marketplace lists the new version...{NC}")
    layout, details = _detect_layout(root)
    if layout != "A":
        cprint(f"  {YELLOW}SKIPPED - layout {layout!r} is not a standalone repo notifying a remote "
               f"marketplace, so there is no remote listing to verify. Not a pass.{NC}")
        return
    owner, repo = details.get("mkt_owner"), details.get("mkt_repo")
    if not (isinstance(owner, str) and owner and isinstance(repo, str) and repo):
        cprint(f"  {YELLOW}SKIPPED - notify-marketplace.yml names no MARKETPLACE_OWNER/MARKETPLACE_REPO "
               f"(owner={owner!r}, repo={repo!r}). Not a pass.{NC}")
        return
    plugin_name = _read_plugin_name(root)
    if dry_run:
        cprint(f"  {YELLOW}(dry-run) Would verify {owner}/{repo} lists {plugin_name} at {new_ver}.{NC}")
        return
    if shutil.which("gh") is None:
        cprint(f"  {YELLOW}SKIPPED - the `gh` CLI is not on PATH, so {owner}/{repo} cannot be read. "
               f"Not a pass.{NC}")
        return
    deadline = time.monotonic() + MARKETPLACE_DELIVERY_TIMEOUT_S
    seen: str | None = None
    fetched = False
    # At least one fetch even with a 0 s budget; sleep never past the deadline.
    while True:
        # The helper catches neither a gh timeout nor an OSError; a post-release
        # stage must only warn, so a raise here counts as an unfetched result.
        try:
            data = _fetch_remote_marketplace_json(owner, repo)
        except (subprocess.SubprocessError, OSError):
            data = None
        if data is not None:
            fetched = True
            seen = _marketplace_version_for(data, plugin_name)
        if seen == new_ver:
            cprint(f"  {GREEN}{owner}/{repo} lists {plugin_name} at {new_ver}: "
                   f"`claude plugin update` will deliver it.{NC}")
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(MARKETPLACE_DELIVERY_POLL_S, remaining))
    listed = seen if seen is not None else (
        "an unknown version (the manifest could not be fetched)" if not fetched
        else "no version (no versioned entry for this plugin)")
    cprint(f"  {RED}MARKETPLACE NOT UPDATED: {owner}/{repo} still lists {plugin_name} at {listed}, "
           f"not {new_ver} (waited {MARKETPLACE_DELIVERY_TIMEOUT_S} s).{NC}")
    cprint(f"  {RED}`claude plugin update {plugin_name}@<marketplace>` will report success without "
           f"advancing to {new_ver}.{NC}")
    cprint(f"  {RED}One-time repair (fires the marketplace receiver workflow):{NC}")
    cprint(f"  {RED}  gh api repos/{owner}/{repo}/dispatches -f event_type=plugin-updated "
           f"-f 'client_payload[plugin]={plugin_name}' -f 'client_payload[version]={new_ver}'{NC}")
    cprint(f"  {RED}The release itself is public; this run is not failed for it.{NC}")


# ── Canon version reporting (--canon-version) ────────────────────────────────
#
# This pipeline is a COPY of the CPV publish canon, so "which canon am I on?"
# cannot be answered from the copy alone. CANON_VERSION records the canon this
# file was generated (or migrated) from; the latest is read from the canon
# repo's manifest. The generator rewrites the placeholder below at scaffold
# time — an un-rewritten value means this file was hand-copied rather than
# generated, and is reported as-is rather than guessed.
CANON_VERSION = "5.4.0"
CANON_LATEST_URL = "https://raw.githubusercontent.com/Emasoft/claude-plugins-validation/master/.claude-plugin/plugin.json"
CANON_FETCH_TIMEOUT_S = 6


def fetch_latest_canon_version():
    """Newest canon version per the canon repo's manifest, or None.

    EVERY failure (offline, DNS, timeout, HTTP error, malformed JSON) returns
    None rather than raising: --canon-version is an INFORMATION command, and an
    info command that fails without network is a bug. None renders as an
    explicit "unknown", never as "up to date".
    """
    import urllib.request

    # nosec B310 - fixed https literal, not caller-controlled. Worded this way
    # on purpose: the canon's original trailing comment here ended with a
    # certain two-word reassurance phrase whose second word, sharing a line
    # with this call, completes one of the validator's network needles - the
    # reassurance itself tripped a blocking finding (CPV v5.4.0, 2026-08-08;
    # upstream-issue candidate). Same meaning, inert wording, same nosec.
    req = urllib.request.Request(  # nosec B310
        CANON_LATEST_URL, headers={"User-Agent": "cpv-publish-canon-version"}
    )
    try:
        # nosec B310: CANON_LATEST_URL is a module-level https literal. B310 exists
        # to catch a scheme an attacker can choose (file:/, custom); there is no
        # input path to this URL at all, so the finding cannot apply here.
        with urllib.request.urlopen(req, timeout=CANON_FETCH_TIMEOUT_S) as resp:  # nosec B310
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None
    version = data.get("version") if isinstance(data, dict) else None
    return version if isinstance(version, str) and version else None


def print_canon_version() -> int:
    """Print the canon version report. Always returns 0 — info never fails."""
    latest = fetch_latest_canon_version()
    print("Emasoft CPV Plugin Publishing Pipeline Canon")
    print()
    print(f"* Installed Canon Version:  {CANON_VERSION}")
    print(f"* Latest Version Available: {latest or 'unknown (could not reach GitHub)'}")
    print()
    if latest and CANON_VERSION == latest:
        print("The canon is up to date.")
    else:
        print('Run "/cpv-agent update the canon" to update')
        print("the plugin to the latest canon.")
    return 0


# -- Main ----------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Unified publish pipeline for Claude Code plugins.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    # Mutually exclusive modes: side-modes (--gate / --install-hook /
    # --install-branch-rules) are distinct entry points; --patch/--minor/--major
    # are OPTIONAL overrides for the auto-bump default. Calling publish.py with
    # no flags runs the full publish pipeline with an auto-detected bump type.
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--gate", action="store_true",
                            help="Pre-push gate mode: lint + copy-paste (jscpd) + validate + tests only (no bump/push)")
    mode_group.add_argument("--install-hook", action="store_true",
                            help="Install pre-push hook into .git/hooks/ and set core.hooksPath")
    mode_group.add_argument("--install-branch-rules", action="store_true",
                            dest="install_branch_rules",
                            help="Apply the cpv-branch-rules ruleset to the GitHub origin "
                                 "(enforces CI as a required status check — the server-side gate)")
    mode_group.add_argument("--patch", action="store_const", dest="bump", const="patch",
                            help="Force a patch bump (override auto-detection)")
    mode_group.add_argument("--minor", action="store_const", dest="bump", const="minor",
                            help="Force a minor bump (override auto-detection)")
    mode_group.add_argument("--major", action="store_const", dest="bump", const="major",
                            help="Force a major bump (override auto-detection)")
    parser.add_argument("--dry-run", action="store_true", help="Preview only, no changes")
    parser.add_argument("--canon-version", action="store_true",
                        help="Report the installed vs latest CPV publish-canon version and exit")
    # NOTE: --skip-tests was intentionally removed. The cornerstone rule is that
    # every CPV plugin MUST pass validation with 0 issues (WARNING allowed) before
    # any push. Skipping tests would bypass that guarantee — there are no exceptions.
    args = parser.parse_args()

    # Fail fast: the pin used to be read at import, so a missing or malformed
    # `.cpv-version` stopped the run before any step. It is now read at each use, so
    # force one read here, before any gate, bump or push changes anything.
    _cpv_spec()

    # Answered BEFORE the repo lookup and every gate: it reads a manifest and
    # reports. Someone debugging a stale canon usually has a dirty tree, and
    # refusing to answer because of it would make the command useless exactly
    # when it is needed.
    if args.canon_version:
        return print_canon_version()

    root = get_repo_root()

    # Publish lock: held for the ENTIRE rest of main() so a companion PreToolUse
    # hook (pre-tool-publish-lock.py) can deny an agent's Edit/Write mid-run —
    # see "-- Publish lock --" above for why this exists. Released in `finally`
    # so a crash or an early `return` inside any branch below cannot strand it.
    lock_path = _acquire_publish_lock(root)
    try:
        # --install-hook mode: just set up the hook and exit
        if args.install_hook:
            return install_hook(root)

        # --install-branch-rules mode: apply the server-side GitHub ruleset
        if args.install_branch_rules:
            return install_branch_rules(root)

        # --gate mode: run quality checks only (called by pre-push hook)
        if args.gate:
            return run_gate(root)

        # Full publish pipeline — auto-detect bump type unless user forced one.
        # Idempotency: read REMOTE plugin.json (origin/master) as the bump
        # baseline. When local is ahead (interrupted publish: bumped + committed
        # but not pushed), bumping from local would double-bump. From remote,
        # bumping recomputes the SAME target as the original interrupted run,
        # and stage_bump's "already-at-target" guard then skips the bump.
        local = get_current_version(root)
        if not local:
            cprint(f"{RED}Cannot read version from .claude-plugin/plugin.json{NC}")
            return 1
        # Baseline = higher of origin plugin.json and the highest vX.Y.Z tag on origin.
        remote, remote_src = _version_baseline(root)
        baseline = remote or local

        if args.bump is None:
            bump_type = detect_bump_type(root)
            cprint(f"{BLUE}Bump type: {bump_type} (auto-detected from git-cliff){NC}")
        else:
            bump_type = args.bump
            cprint(f"{BLUE}Bump type: {bump_type} (forced via --{bump_type}){NC}")

        new_ver = bump_semver(baseline, bump_type)
        if not new_ver:
            cprint(f"{RED}Cannot parse baseline version: {baseline}{NC}")
            return 1

        if remote and (local != remote or remote_src != "origin plugin.json"):
            # Name the winning source: a tag-won baseline (release published without
            # reaching main) must be visible, not silently different from origin main.
            cprint(f"{YELLOW}Bump baseline {remote} comes from {remote_src}; local plugin.json is at "
                   f"{local} (interrupted-publish / off-main release recovery).{NC}")
        current = baseline

        cprint(f"\n{BOLD}Publish pipeline: {current} -> {new_ver}{NC}")
        if args.dry_run:
            cprint(f"{YELLOW}(dry-run mode — no changes will be made){NC}")

        # Gate 0: reject bypass attempts BEFORE running any other stage.
        # Pipeline order (per the cornerstone rule "every push is a bump"):
        #   lint+typecheck → tests → validate → ci-preflight → marketplace-reg →
        #   consistency → bump → badge → changelog → commit → push → github release
        # Lint runs before tests (cheap fails first). Tests run before validate
        # so behavioral regressions fail the test suite before the structural
        # validator inspects the manifest.
        #
        # EVERY check above runs BEFORE stage_bump. That ordering is the whole point
        # of stage_ci_preflight: a CI-parity defect aborts the publish with the tree
        # untouched, instead of being discovered on GitHub after the tag was pushed
        # and the release was cut.
        stage_bypass_guard()
        stage_check_clean(root)
        stage_lint(root)
        stage_tests(root)  # MANDATORY — no skip flag, no exceptions
        # The suite above runs arbitrary plugin test code with write access to this repo,
        # and one of its tests used to delete this very lock. Re-arm before the remaining
        # ~10 minutes of unprotected stages. See _reassert_publish_lock.
        lock_path = _reassert_publish_lock(root, lock_path)
        stage_validate(root)
        stage_ci_preflight(root)  # MANDATORY — the gates validate_plugin omits
        stage_marketplace_registration(root)  # Gate 6 parity with CPV's own publish.py
        stage_consistency(root)
        # TRDD-FNPDFZWU: no secret may reach the changelog or the release notes. The scan only READS git (the range, and the
        # notes git-cliff would render, to stdout), so it runs BEFORE stage_bump: a block leaves the tree untouched.
        stage_secret_scan(root, new_ver)
        stage_bump(root, new_ver, args.dry_run)
        stage_update_badges(root, current, new_ver, args.dry_run)
        stage_changelog(root, new_ver, args.dry_run)
        # Safety net on the real CHANGELOG.md section, before it is committed.
        if not args.dry_run:
            scan_release_text(root, "the new CHANGELOG.md section", _release_notes_for(root, new_ver))
        stage_commit_and_push(root, new_ver, args.dry_run)
        stage_gh_release(root, new_ver, args.dry_run)

        # Same post-release contract: no static check catches an uninstallable
        # release, so the only proof is installing it (ai-maestro#62 R2).
        stage_install_smoke(root, new_ver, args.dry_run)

        # The release can install and still never reach users: the notify
        # workflow may not deliver it, leaving the online marketplace on the old
        # version so `claude plugin update` finds nothing (3.12.0 and 3.13.0
        # both stayed listed at 3.11.1). Prove the listing advanced.
        stage_marketplace_delivery(root, new_ver, args.dry_run)

        cprint(f"\n{GREEN}{BOLD}Published {new_ver} successfully!{NC}")
        return 0
    finally:
        _release_publish_lock(lock_path)


if __name__ == "__main__":
    sys.exit(main())
