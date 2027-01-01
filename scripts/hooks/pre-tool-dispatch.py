#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""The one PreToolUse hook: runs every janitor guard of a tool call in this single process (TRDD-HZUV1NCX, janitor#419).

WHY: hooks.json used to start each guard on its own, through hook-run.sh, uv and a new Python. Measured 2026-12-23,
one Bash call cost about 0.9 s of CPU in 7 such starts, and nearly all of it was starting programs, not checking. With
twenty sessions open that was a visible share of the machine.

The guards stay separate files with their own main(), tests and switches. This file only feeds each one the same
payload, collects its answer and gives Claude Code one answer, by the rule Claude Code applies to several hooks:
deny wins over ask, ask over no opinion, and every additionalContext is kept.

- A deny ends the run at once: nothing a later guard says could change it.
- A guard that raises or cannot be loaded is reported and skipped; the others still run. One broken guard must not
  switch off the rest, which is what sharing a process would otherwise mean.
- Two cases refuse the call instead, because nothing was judged: a guard that raises InterruptedError (the disk did
  not answer), and a deadline that leaves a disk-reading gate of an edit unfinished (_DISK_GATES).
- release-age is the only guard that uses the network, so it runs last, and DEADLINE_S ends it before the hook
  timeout of hooks.json does: a killed hook loses the answers the other guards already gave.
- This file declares NO package. uv resolves the packages before the first line runs, so one that cannot be fetched
  (offline, empty cache) would switch off every guard at once. A guard that needs a package runs alone, see ask().
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import traceback
from collections.abc import Callable
from pathlib import Path
from types import FrameType, ModuleType
from typing import Any

_HERE = Path(__file__).resolve().parent
_LIB = _HERE.parent / "lib"
_HOOK_RUN = _HERE.parents[1] / "hooks" / "hook-run.sh"

_EDITS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})
# (guard, the tools it judges; None = every tool), in running order.
GUARDS: tuple[tuple[str, frozenset[str] | None], ...] = (
    ("pre-bash-safety", frozenset({"Bash"})),
    ("pre-tool-wikimem-write-path", _EDITS | {"Bash"}),
    ("pre-tool-agent-generator-guard", frozenset({"Bash"})),
    ("pre-tool-publish-lock", _EDITS),
    ("pre-tool-pkg-guard", frozenset({"Bash", "Edit", "Write"})),
    ("pre-tool-token-budget", None),
    ("pre-tool-release-age-guard", frozenset({"Bash"})),
)
# Under the 60 s of hooks.json by enough to write the answer on a loaded machine.
DEADLINE_S = 45.0
# WHY shorter: hook-run.sh retried from / because the disk did not answer, and the failed launch already spent part of the 60 s.
FROM_ROOT_DEADLINE_S = 25.0
# The guards that judge an edit by reading the disk: an edit they did not check is refused, not allowed.
_DISK_GATES = frozenset({"pre-tool-publish-lock", "pre-tool-pkg-guard"})
# WHY the wording avoids uv's error text: hook-run.sh retries an exit 2 that quotes it, and ask_alone runs through that wrapper.
NOT_CHECKED = (
    "janitor: a guard could not finish reading the disk. Nothing was decided about your call. "
    "Wait a few minutes and retry the same call, do not work around it."
)
_RANK = {"allow": 1, "ask": 2, "deny": 3}


def deadline_s() -> float:
    """Seconds the guards get before the run is cut."""
    return FROM_ROOT_DEADLINE_S if os.environ.get("JANITOR_HOOK_FROM_ROOT") else DEADLINE_S


class OutOfTime(BaseException):
    """The deadline passed. A BaseException, so no `except Exception` inside a guard can swallow it."""


def load(name: str) -> ModuleType:
    """Import a guard by its file name (the hyphens rule out a plain import)."""
    spec = importlib.util.spec_from_file_location(f"janitor_{name.replace(chr(45), chr(95))}", _HERE / f"{name}.py")
    if spec is None or spec.loader is None:
        raise ImportError(name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def ask_alone(name: str, raw: str) -> tuple[int, str, str]:
    """Run one guard as its own process, through hook-run.sh and uv, which installs the packages the guard declares."""
    from exe_path import exe  # noqa: PLC0415 - only for the rare guard that lacks a package

    done = subprocess.run([exe("bash"), str(_HOOK_RUN), str(_HERE / f"{name}.py")], input=raw, capture_output=True, encoding="utf-8", errors="replace", check=False)
    return done.returncode, done.stdout, done.stderr


def ask(name: str, raw: str) -> tuple[int, str, str]:
    """Run one guard on the payload: (exit code, stdout, stderr), as if it had been its own process.

    A guard that reaches for a package this process does not have (pkg-guard, only for a YAML package-manager file)
    is asked again in a process of its own.
    """
    out, err = io.StringIO(), io.StringIO()
    stdin = sys.stdin
    sys.stdin = io.StringIO(raw)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = load(name).main() or 0
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else int(exc.code is not None)
    except ModuleNotFoundError:
        return ask_alone(name, raw)
    finally:
        sys.stdin = stdin
    return code, out.getvalue(), err.getvalue()


def merge(answers: list[dict[str, Any]]) -> dict[str, Any] | None:
    """One answer out of the hookSpecificOutput of several guards; None when no guard had anything to say."""
    decision = max((a["permissionDecision"] for a in answers if a.get("permissionDecision") in _RANK), key=_RANK.__getitem__, default=None)
    notes = [a["additionalContext"] for a in answers if a.get("additionalContext")]
    if decision is None and not notes:
        return None
    merged: dict[str, Any] = {"hookEventName": "PreToolUse"}
    if decision is not None:
        merged["permissionDecision"] = decision
        merged["permissionDecisionReason"] = "\n".join(a.get("permissionDecisionReason", "") for a in answers if a.get("permissionDecision") == decision)
    if notes:
        merged["additionalContext"] = "\n".join(notes)
    return {"hookSpecificOutput": merged}


def run(raw: str, tool: str, runner: Callable[[str, str], tuple[int, str, str]] = ask) -> tuple[int, str, list[str]]:
    """(exit code, stdout, problems) for one payload. Exit 2 is the other way a hook denies; its stderr is the reason."""
    answers: list[dict[str, Any]] = []
    problems: list[str] = []
    for position, (name, tools) in enumerate(GUARDS):
        if tools is not None and tool not in tools:
            continue
        try:
            code, out, err = runner(name, raw)
            answer = json.loads(out)["hookSpecificOutput"] if out.strip() else {}
        except OutOfTime:
            problems.append(f"{name}: stopped after {deadline_s():.0f} s, its check did not finish")
            # WHY the rest of the list and not only `name`: a deadline spent on an earlier guard leaves the gates unrun.
            left = [n for n, t in GUARDS[position:] if t is None or tool in t]
            if tool in _EDITS and _DISK_GATES.intersection(left):
                return 2, "", [NOT_CHECKED]
            break
        except InterruptedError:  # the disk did not answer: nothing was judged, so this is not "no opinion"
            return 2, "", [NOT_CHECKED]
        except Exception:  # noqa: BLE001 - one broken guard must not take the others down
            problems.append(f"{name}: {traceback.format_exc()}")
            continue
        if code == 2:
            return 2, "", [err or f"{name} refused this call without a reason"]
        if code != 0:
            problems.append(f"{name}: exit {code}: {err.strip()}")
        answers.append(answer)
        if answer.get("permissionDecision") == "deny":
            break
    merged = merge(answers)
    return 0, "" if merged is None else json.dumps(merged), problems


def _log(problems: list[str]) -> None:
    """Best effort: the reason a guard did not run must not be visible only to whoever watches stderr."""
    with contextlib.suppress(Exception):  # logging must never decide a tool call
        import state  # noqa: PLC0415 - only on the failure path

        for problem in problems:
            state.log_line("pre-tool-dispatch", problem)


def _on_alarm(_signum: int, _frame: FrameType | None) -> None:
    raise OutOfTime


def main() -> int:
    sys.path.insert(0, str(_LIB))
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
        tool = payload.get("tool_name") or ""
    except (ValueError, AttributeError):
        return 0  # no guard can judge an unreadable payload; each of them allows it too
    if hasattr(signal, "setitimer"):
        signal.signal(signal.SIGALRM, _on_alarm)
        signal.setitimer(signal.ITIMER_REAL, deadline_s())
    try:
        code, out, problems = run(raw, tool)
    finally:
        if hasattr(signal, "setitimer"):
            signal.setitimer(signal.ITIMER_REAL, 0)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        if code != 2:
            _log(problems)
    print(out, end="")
    # JSON counts only with exit 0. With nothing to say, exit 1 keeps a broken guard visible without blocking the call.
    return code if code or out or not problems else 1


if __name__ == "__main__":
    sys.exit(main())
