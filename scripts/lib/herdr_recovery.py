"""herdr_recovery — free Claude Code sessions frozen on a usage-limit wait in Herdr terminals (TRDD-F6LC853D).

With CLAUDE_CODE_RETRY_WATCHDOG=1 a request that meets a usage limit sleeps until the reset, and a switch
to another account does not wake it. The stop key followed by a new prompt does. This pass does that through
the `hc` CLI, and only when every one of these is known to hold:

  a claude-code terminal, live, `hc get` status `working`; the limit-wait line is Claude Code's own status row
  above the input box; the input box is empty; the signed-in account changed AFTER the waiting request was sent
  (the last `api-request` record of the transcript, else the first time this pass saw the wait); no earlier
  attempt for that wait; no attempt on that terminal in the last COOLDOWN_S.

Mode off | report | on (CLAUDE_PLUGIN_OPTION_HERDR_RECOVERY_MODE), default report; the kill switch forces
off. No screen content is ever logged or stored.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import cli_agent_roster
from memory_scopes import project_slug
from session_liveness import is_retry_wedge

MODE_OPTION = "CLAUDE_PLUGIN_OPTION_HERDR_RECOVERY_MODE"
MODES = ("off", "report", "on")
DEFAULT_MODE = "report"

COOLDOWN_S = 600
# A wait stays the same wait while its line is missing for less than this (a re-check by Claude Code can
# replace the line with an ordinary spinner for a moment).
GRACE_S = 180
_HC_TIMEOUT_S = 15
_INTERRUPT_TIMEOUT_S = 30  # `hc interrupt` itself watches for up to 10 s
_SEND_TIMEOUT_S = 90  # `hc send` holds up to 60 s for a person's unfinished draft
_SETTLE_S = 2.0

# The input box borders start at column 0; the upper one may carry the session title.
_BORDER_RE = re.compile(r"^[─━]{20,}")
# Glyphs that open Claude Code's own status row (spinner frames; the limit line shares the row).
_STATUS_GLYPHS = "✻✽✶✢✳∗*·"
# Glyphs that open a transcript row. Reaching one first means no status row sits below it.
_TRANSCRIPT_GLYPHS = "⏺›※◯∷"
_LIMIT_RE = re.compile(r"\blimit reached\b", re.IGNORECASE)
_RETRY_TEXT_RE = re.compile(r"retrying\s+in\b", re.IGNORECASE)
_EMPTY_FIELDS = ("", "Press up to edit queued messages")
# Rows searched above the input box: widgets drawn by mods can put a dozen rows between it and the spinner.
_SCAN_ROWS = 30
# End of a transcript searched for the last request; attachments and queued messages can follow it.
_TRANSCRIPT_TAIL_BYTES = 4 * 1024 * 1024
_SESSION_RE = re.compile(r"[0-9a-fA-F-]+")


@dataclass(frozen=True)
class Screen:
    """What one `hc read` screen says. Positions only, never text."""

    has_input_box: bool
    draft: bool
    wait_rows_up: int | None  # rows from the limit-wait status row down to the input box; None = no wait
    retry_text: bool = False  # "retrying in" is somewhere on the screen, accepted as a wait or not


@dataclass
class Outcome:
    checked: int = 0
    waiting: int = 0
    would: int = 0
    interrupted: int = 0
    sent: int = 0
    freed: int = 0  # working again after the stop key: by our "continue", or by a message already queued
    rejected: int = 0  # screens that show the retry text but were not accepted as a wait
    lines: list[str] = field(default_factory=list)


# ---------- pure ----------------------------------------------------------------------------


def resolve_mode(raw: str | None, *, kill_switch: bool) -> str:
    """off | report | on. The kill switch forces off; an unknown spelling never arms a key press."""
    if kill_switch:
        return "off"
    value = (raw or "").strip().lower()
    if value in MODES:
        return value
    if value in ("false", "0", "no", "disabled"):
        return "off"
    return DEFAULT_MODE


def parse_screen(text: str) -> Screen:
    """Find the input box and, above it, Claude Code's OWN status row.

    Only a row at column 0 that starts with a status glyph counts. Conversation text is indented or starts
    with another glyph, so a quoted limit line is never taken for a live wait. A side panel to the right
    does not matter because every test is anchored at column 0.
    """
    retry = _RETRY_TEXT_RE.search(text) is not None
    rows = [line.rstrip() for line in text.splitlines()]
    borders = [i for i, row in enumerate(rows) if _BORDER_RE.match(row)]
    if len(borders) < 2:
        return Screen(False, False, None, retry)
    top, bottom = borders[-2], borders[-1]
    field_rows = rows[top + 1 : bottom]
    if not field_rows or not field_rows[0].startswith("❯"):
        return Screen(False, False, None, retry)
    draft = len(field_rows) != 1 or field_rows[0][1:].strip() not in _EMPTY_FIELDS
    for distance, row in enumerate(reversed(rows[max(0, top - _SCAN_ROWS) : top]), 1):
        glyph = row[:1]
        if glyph and glyph in _TRANSCRIPT_GLYPHS:
            break
        if glyph and glyph in _STATUS_GLYPHS:
            waiting = is_retry_wedge(row) and _LIMIT_RE.search(row) is not None
            return Screen(True, draft, distance if waiting else None, retry)
    return Screen(True, draft, None, retry)


def wait_key(address: str, info: dict[str, Any]) -> str | None:
    """Identifies one wait: terminal, foreground process and turn. None when either is unknown."""
    foreground = info.get("foreground")
    pid = foreground.get("pid") if isinstance(foreground, dict) else None
    turn = info.get("turn")
    if not isinstance(pid, int) or not isinstance(turn, int):
        return None
    return f"{address}|{pid}|{turn}"


def status_word(info: dict[str, Any]) -> str:
    status = info.get("status")
    word = status.get("state") if isinstance(status, dict) else None
    return word if isinstance(word, str) else "unknown"


def refusal(
    info: dict[str, Any],
    screen: Screen,
    *,
    started: int,
    account_changed_at: int | None,
    attempted: int | None,
    last_attempt_at: int | None,
    now: int,
) -> str | None:
    """Why this claude-code terminal must be left alone, or None when every condition holds.

    `started` is when the waiting request was sent, or else when this chore first saw the wait. A screen
    without an input box has no wait either (parse_screen), so a permission prompt or a question is refused
    by the wait test as well as by the status test.
    """
    if info.get("state") != "live":
        return "terminal is not live"
    if status_word(info) != "working":
        return f"status is {status_word(info)}, not working"
    if screen.wait_rows_up is None:
        return "no usage-limit wait in the status row"
    if screen.draft:
        return "text in the input box"
    if account_changed_at is None or account_changed_at <= started:
        return "no account change seen since the wait began"
    if attempted is not None:
        return "already attempted for this wait"
    if last_attempt_at is not None and now - last_attempt_at < COOLDOWN_S:
        return "cooling down after the last attempt"
    return None


def account_fingerprint(config_file: Path) -> str | None:
    """A hash of the signed-in account and organization ids, or None when they cannot be read."""
    try:
        account = json.loads(config_file.read_text(encoding="utf-8"))["oauthAccount"]
        uuid = account["accountUuid"]
        org = account.get("organizationUuid") or ""
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if not isinstance(uuid, str) or not uuid:
        return None
    return hashlib.sha256(f"{uuid}|{org}".encode()).hexdigest()


def last_request_at(agent: dict[str, Any]) -> int | None:
    """The time of the last `api-request` record in the transcript of this session, or None.

    Not the last record: a waiting session still logs the account-change notice and each message a person
    queues. Only the end of the file is read, and nothing but the time of that record leaves this function.
    """
    session, cwd = agent.get("sessionId"), agent.get("cwd")
    if not isinstance(session, str) or not _SESSION_RE.fullmatch(session) or not isinstance(cwd, str):
        return None
    projects = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"
    transcript = projects / project_slug(cwd) / f"{session}.jsonl"
    try:
        if not transcript.is_file():
            transcript = next(projects.glob(f"*/{session}.jsonl"))
        with transcript.open("rb") as fh:
            fh.seek(max(0, transcript.stat().st_size - _TRANSCRIPT_TAIL_BYTES))
            tail = fh.read().splitlines()
    except (OSError, StopIteration):
        return None
    for line in reversed(tail):
        if b"\"api-request\"" not in line:
            continue
        try:
            record = json.loads(line)
            if record.get("type") == "api-request":
                return int(datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00")).timestamp())
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return None


# ---------- hc and files ----------------------------------------------------------------------


def find_hc() -> str | None:
    found = shutil.which("hc")
    if found:
        return found
    local = Path.home() / ".local" / "bin" / "hc"
    return str(local) if os.access(local, os.X_OK) else None


def claude_config_file() -> Path:
    base = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(base) if base else Path.home()) / ".claude.json"


class HcError(Exception):
    """An hc call failed. The message names the verb and the failure, never its output."""


def _hc(hc: str, args: list[str], timeout: int = _HC_TIMEOUT_S) -> str:
    # Without HC_TERMINAL_ID: inherited from the session that started the daemon, it would tag what we send as
    # a report from that terminal instead of plain input.
    env = {name: value for name, value in os.environ.items() if name != "HC_TERMINAL_ID"}
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [hc, *args], capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL, env=env, timeout=timeout, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise HcError(f"hc {args[0]} timed out after {timeout}s") from exc
    except OSError as exc:
        raise HcError(f"hc {args[0]} could not run") from exc
    if proc.returncode != 0:
        raise HcError(f"hc {args[0]} exit {proc.returncode}")
    return proc.stdout


def _hc_json(hc: str, args: list[str], timeout: int = _HC_TIMEOUT_S) -> dict[str, Any]:
    try:
        data = json.loads(_hc(hc, [*args, "--json"], timeout))
    except ValueError as exc:
        raise HcError(f"hc {args[0]} gave no JSON") from exc
    if not isinstance(data, dict):
        raise HcError(f"hc {args[0]} gave an unexpected shape")
    return data


def _look(hc: str, address: str) -> tuple[dict[str, Any], Screen]:
    info = _hc_json(hc, ["get", address])
    return info, parse_screen(_hc(hc, ["read", address, "--lines", "0"]))


def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    for name in ("waits", "cooldown", "account"):
        if not isinstance(data.get(name), dict):
            data[name] = {}
    return data


# ---------- one pass ----------------------------------------------------------------------


class _Pass:
    def __init__(self, hc: str, data: dict[str, Any], save: Callable[[], None], emit: Callable[[str], None], now: int, settle_s: float) -> None:
        self.hc, self.data, self.save, self.emit, self.now, self.settle_s = hc, data, save, emit, now, settle_s
        self.out = Outcome()
        self.agents: list[dict[str, Any]] | None = None  # `claude agents --json`, read once, only when a wait is seen

    def request_started(self, info: dict[str, Any]) -> int | None:
        """When the request this session is waiting on was sent, or None when its transcript cannot be found."""
        if self.agents is None:
            self.agents = cli_agent_roster.fetch_agents()[0]
        foreground = info.get("foreground")
        pid = foreground.get("pid") if isinstance(foreground, dict) else None
        rows = [row for row in self.agents if isinstance(pid, int) and row.get("pid") == pid]
        return last_request_at(rows[0]) if len(rows) == 1 else None

    def say(self, message: str) -> None:
        self.out.lines.append(message)
        self.emit(message)

    def account_changed_at(self, rotation_at: int | None) -> int | None:
        """The latest account change: seen here in the Claude config file, or stamped by the rotator."""
        account = self.data["account"]
        current = account_fingerprint(claude_config_file())
        if current is not None and current != account.get("fp"):
            if account.get("fp"):
                account["changed_at"] = self.now
                self.say("signed-in account changed")
            account["fp"] = current
        known = [t for t in (account.get("changed_at"), rotation_at) if isinstance(t, int) and t <= self.now]
        return max(known, default=None)

    def terminal(self, entry: dict[str, Any], changed_at: int | None, mode: str) -> None:
        address = entry.get("address")
        if not isinstance(address, str) or entry.get("agent") != "claude-code":
            return
        self.out.checked += 1
        info, screen = _look(self.hc, address)
        if screen.wait_rows_up is None:
            self.out.rejected += int(screen.retry_text)
            return
        self.out.waiting += 1
        label = f"{address} ({Path(str(info.get('cwd') or '')).name})"
        key = wait_key(address, info)
        if key is None:
            self.say(f"{label}: usage-limit wait, but its process or turn is unknown; nothing done")
            return
        wait = self.data["waits"].setdefault(key, {"since": self.now, "attempted": None, "note": None})
        wait["seen"] = self.now
        why = self.refusal_for(info, screen, wait, address, changed_at)
        where = (
            f"status row {screen.wait_rows_up} rows above the input box, first seen {self.now - wait['since']}s ago, "
            f"request sent {self.now - wait['started']}s ago"
        )
        note = why or ("would press the stop key and send continue" if mode == "report" else "")
        if note:
            if wait.get("note") != note:
                wait["note"] = note
                self.say(f"{label}: usage-limit wait ({where}): {note}")
            self.out.would += int(why is None)
            return
        self.act(address, label, key, wait, changed_at)

    def refusal_for(self, info: dict[str, Any], screen: Screen, wait: dict[str, Any], address: str, changed_at: int | None) -> str | None:
        started = self.request_started(info)
        if started is not None:
            wait["started"] = started  # read on every check: a request re-sent since then moves it forward
        return refusal(
            info,
            screen,
            started=wait.setdefault("started", wait["since"]),
            account_changed_at=changed_at,
            attempted=wait.get("attempted"),
            last_attempt_at=self.data["cooldown"].get(address),
            now=self.now,
        )

    def act(self, address: str, label: str, key: str, wait: dict[str, Any], changed_at: int | None) -> None:
        info, screen = _look(self.hc, address)  # re-read right before the key press
        why = self.refusal_for(info, screen, wait, address, changed_at)
        if why is None and wait_key(address, info) != key:
            why = "process or turn changed"
        if why is not None:
            self.say(f"{label}: changed on re-read ({why}); nothing done")
            return
        wait["attempted"] = self.data["cooldown"][address] = self.now
        self.save()  # BEFORE the key press: an attempt that is not recorded could repeat forever
        outcome = _hc_json(self.hc, ["interrupt", address], _INTERRUPT_TIMEOUT_S).get("outcome")
        if outcome != "stopped":
            self.say(f"{label}: stop key outcome {outcome!s:.20}; continue not sent")
            return
        self.out.interrupted += 1
        time.sleep(self.settle_s)
        info, screen = _look(self.hc, address)
        word = status_word(info)
        if screen.wait_rows_up is None and word == "working":
            self.out.freed += 1
            self.say(f"{label}: pressed the stop key and it is working again; continue not sent")
            return
        if word != "idle" or screen.wait_rows_up is not None or not screen.has_input_box or screen.draft:
            self.say(
                f"{label}: pressed the stop key but it is not clear (status {word}, wait shown {screen.wait_rows_up is not None}, "
                f"input box {screen.has_input_box}, text in box {screen.draft}); continue not sent"
            )
            return
        try:
            _hc(self.hc, ["send", address, "continue", "--if", "idle", "--json"], _SEND_TIMEOUT_S)
        except HcError as exc:
            self.say(f"{label}: pressed the stop key but {exc}; continue not sent")
            return
        self.out.sent += 1
        self.out.freed += 1
        self.say(f"{label}: pressed the stop key and sent continue")


def run_once(
    *, log: Callable[[str], None] | None = None, state_path: Path | None = None, now: int | None = None, settle_s: float = _SETTLE_S
) -> Outcome:
    """One pass, for the daemon chore. Never raises: a fault is logged and the pass ends."""
    import global_state  # noqa: PLC0415 - siblings, only needed on the live path
    import state  # noqa: PLC0415

    emit = log or (lambda message: state.log_line("daemon", f"herdr-recovery: {message}"))
    try:
        mode = resolve_mode(state.plugin_option(MODE_OPTION), kill_switch=global_state.kill_switch_present())
        if mode == "off":
            return Outcome()
        path = state_path or global_state.global_state_dir() / "herdr-recovery.json"
        data = _load(path)

        def save() -> None:
            state.atomic_write(path, json.dumps(data))

        run = _Pass(find_hc() or "", data, save, emit, int(time.time()) if now is None else now, settle_s)
        changed_at = run.account_changed_at(global_state.rotation_success_epoch())
        problems: list[str] = []
        try:
            if not run.hc:
                raise HcError("hc not found")
            # A core that is not running is left alone: an ordinary hc command could start it.
            if not isinstance(_hc_json(run.hc, ["server", "status"]).get("pid"), int):
                raise HcError("herdr core is not running")
            terminals = _hc_json(run.hc, ["ls"]).get("terminals")
            if not isinstance(terminals, list):
                raise HcError("hc ls gave no terminal list")
            for entry in terminals:
                if not isinstance(entry, dict):
                    continue
                try:
                    run.terminal(entry, changed_at, mode)
                except HcError as exc:
                    problems.append(f"{entry.get('address')}: {exc}")
        except HcError as exc:
            problems.append(str(exc))
        problem = "; ".join(problems)
        if problem and problem != data.get("problem"):
            run.say(problem)
        data["problem"] = problem
        rejected = run.out.rejected
        if mode == "report" and rejected and rejected != data.get("rejected"):
            # A changed glyph or screen layout would otherwise make this chore do nothing without a trace.
            run.say(f"{rejected} screen(s) contain the retry text but were not accepted as a wait")
        data["rejected"] = rejected
        data["waits"] = {k: w for k, w in data["waits"].items() if run.now - w.get("seen", 0) < GRACE_S}
        data["cooldown"] = {a: t for a, t in data["cooldown"].items() if run.now - t < COOLDOWN_S}
        save()
        return run.out
    except Exception as exc:  # noqa: BLE001 - a daemon chore must never raise
        emit(f"pass failed: {type(exc).__name__}")
        return Outcome()
