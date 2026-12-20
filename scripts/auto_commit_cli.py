#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# ///
"""Backing script of /janitor-auto-commit-on, -off and -status (TRDD-NK0MF1P1), and the detached
worker the Stop hook starts (`run`). Logic and rationale live in scripts/lib/auto_commit.py.

    on           [--root DIR] [--by WHO]
    off          --reason TEXT [--by WHO] [--ttl 2h | --until-session-end | --permanent]
                 [--session ID] [--root DIR] [--no-wait]
    status       [--root DIR] [--tail N]
    config       list | get KEY | set KEY [VALUE]   machine-wide settings; no VALUE = the default
    run          [--root DIR] [--session ID]        one checkpoint now, every control applies
    session-end  --session ID                       clears the until-session-end pauses of ID

The root defaults to $CLAUDE_PROJECT_DIR, else the current folder, resolved to its git top level.
An unsubstituted "${CLAUDE_SESSION_ID}" placeholder falls back to $CLAUDE_CODE_SESSION_ID.
Exit codes: 0 done, 1 the step failed (a run still waiting, a write error), 2 bad usage or input.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))

import auto_commit  # noqa: E402


def _session(value: str | None) -> str:
    raw = (value or "").strip()
    if not raw or raw.startswith("${"):
        raw = os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip()
    return raw


def _root(value: str | None) -> Path:
    start = (value or "").strip()
    if not start or start.startswith("${"):
        start = os.environ.get("CLAUDE_PROJECT_DIR", "").strip() or os.getcwd()
    top = auto_commit.repo_root_of(start)
    if top is None:
        raise ValueError(f"{start} is not inside a git repository")
    return top


def _cmd_on(args: argparse.Namespace) -> int:
    root = _root(args.root)
    cleared = auto_commit.resume(root)
    done = []
    if cleared["pause"]:
        done.append(f"cleared the pause by {cleared['pause'].get('by', '?')}")
    if cleared["opt_out"]:
        done.append(f"cleared the opt-out by {cleared['opt_out'].get('by', '?')}")
    auto_commit.log_event(root, f"switched on by {args.by}" + (f" ({'; '.join(done)})" if done else " (it was already on)"))
    print(f"Auto-commit: ON in {root}" + (f" ({'; '.join(done)})." if done else " (it was already on)."))
    store = auto_commit.read_store()
    if not auto_commit.settings_of(store)["enabled"]:
        print("Note: it is disabled machine-wide; turn that on with: config set enabled on")
    if (root / auto_commit.OPT_OUT_FILE).exists():
        print(f"Note: the {auto_commit.OPT_OUT_FILE} file at the repo root still opts this repo out; delete it to commit here.")
    return 0


def _cmd_off(args: argparse.Namespace) -> int:
    if args.permanent and (args.ttl or args.until_session_end):
        raise ValueError("--permanent takes no --ttl and no --until-session-end")
    root = _root(args.root)
    session = _session(args.session)
    if args.permanent:
        record = auto_commit.opt_out(root, by=args.by, reason=args.reason)
        auto_commit.log_event(root, f"opted out permanently by {record['by']}: {record['reason']}")
        print(f"Auto-commit: OPTED OUT permanently in {root} by {record['by']}: {record['reason']}. Turn it back on with /janitor-auto-commit-on.")
    else:
        ttl = auto_commit.parse_ttl(args.ttl) if args.ttl else None
        record = auto_commit.pause(root, by=args.by, reason=args.reason, ttl_s=ttl, session=session, until_session_end=args.until_session_end)
        text = auto_commit.describe_pause(record, time.time())
        auto_commit.log_event(root, text)
        print(f"Auto-commit: PAUSED in {root}: {text}. It turns itself back on then; /janitor-auto-commit-on does it now.")
    if args.no_wait:
        return 0
    # A run that already passed its last pause check commits only what it snapshotted BEFORE the
    # pause; waiting for it lets the caller start the uncommittable work knowing no run is mid-commit.
    if auto_commit.wait_for_idle(root, args.wait_s):
        return 0
    print(f"Warning: a checkpoint run that started before the pause is still running after {args.wait_s:.0f} s; it can only commit changes made before the pause.")
    return 1


def _cmd_status(args: argparse.Namespace) -> int:
    for line in auto_commit.status_lines(_root(args.root), tail=args.tail):
        print(line)
    return 0


def _cmd_config(args: argparse.Namespace) -> int:
    if args.action == "list":
        for key, value in auto_commit.settings_of(auto_commit.read_store()).items():
            print(f"{key} = {value}")
        return 0
    if not args.key:
        raise ValueError(f"config {args.action} needs a KEY")
    if args.action == "get":
        auto_commit.coerce_setting(args.key, None)  # rejects an unknown key with the known list
        print(f"{args.key} = {auto_commit.settings_of(auto_commit.read_store())[args.key]}")
        return 0
    raw = args.value if args.value is not None and args.value.strip() != "" else None
    value = auto_commit.set_setting(args.key, raw)
    print(f"set {args.key} = {value}" + (" (the default)" if raw is None else ""))
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    outcome = auto_commit.run_once(_root(args.root), session=_session(args.session))
    print(outcome.line())
    return 0


def _cmd_session_end(args: argparse.Namespace) -> int:
    cleared = auto_commit.end_session(_session(args.session))
    for key in cleared:
        auto_commit.log_event(Path(key), "pause cleared: its session ended")
    print(f"cleared {len(cleared)} until-session-end pause(s)")
    return 0


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="auto_commit_cli", description="Janitor turn-end auto-commit switch (TRDD-NK0MF1P1).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    on = sub.add_parser("on", help="clear the pause and the opt-out of this repo")
    on.add_argument("--root")
    on.add_argument("--by", default="unknown agent")
    off = sub.add_parser("off", help="pause (default 2 h) or opt this repo out")
    off.add_argument("--reason", required=True, help="what must not be committed, and why")
    off.add_argument("--by", default="unknown agent", help="who pauses: the agent or worker name")
    off.add_argument("--ttl", help="how long, e.g. 30m, 2h (default 2h, max 24h)")
    off.add_argument("--until-session-end", action="store_true", help="also end the pause when this session ends")
    off.add_argument("--permanent", action="store_true", help="per-project opt-out with no expiry")
    off.add_argument("--session")
    off.add_argument("--root")
    off.add_argument("--no-wait", action="store_true", help="do not wait for a run already in progress")
    off.add_argument("--wait-s", type=float, default=120.0, help=argparse.SUPPRESS)
    st = sub.add_parser("status", help="show the switch, the settings and the last runs")
    st.add_argument("--root")
    st.add_argument("--tail", type=int, default=5)
    cfg = sub.add_parser("config", help="machine-wide settings")
    cfg.add_argument("action", choices=("list", "get", "set"))
    cfg.add_argument("key", nargs="?")
    cfg.add_argument("value", nargs="?")
    run = sub.add_parser("run", help="one checkpoint now (the Stop hook worker)")
    run.add_argument("--root")
    run.add_argument("--session")
    end = sub.add_parser("session-end", help="clear the until-session-end pauses of a session")
    end.add_argument("--session")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    handler = {
        "on": _cmd_on, "off": _cmd_off, "status": _cmd_status, "config": _cmd_config,
        "run": _cmd_run, "session-end": _cmd_session_end,
    }[args.cmd]
    try:
        return handler(args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except auto_commit.StoreError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"error: {type(exc).__name__}: {exc.strerror or exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
