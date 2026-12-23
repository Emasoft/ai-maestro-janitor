"""herdr_recovery (TRDD-F6LC853D): a key is pressed only when every condition holds. `hc` is a fake script."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_ROOT / "scripts" / "lib"))

import global_state  # noqa: E402
import herdr_recovery as hr  # noqa: E402

_WAIT = "✻ Weekly limit reached · retrying in 9s (5pm) · attempt 1/100"
_SPINNER = "✽ Moonwalking… (21m 9s · ↓ 28.4k tokens)"
_PANEL = "      │● an older turn"
_READ_ONLY = ("server", "ls", "get", "read")


def screen(status: str = _WAIT, *, transcript: str = "⏺ Running 1 shell command…", field: str = "❯ ") -> str:
    """The layout read on real terminals: a side panel, mod widgets under the status row, a titled border."""
    widgets = ["● repo · main" + _PANEL, "╭──────╮", "│ ▣ mods │" + _PANEL, "╰──────╯", " ⬆ 21 mod updates", "                " + _PANEL, "◎ /goal active (7h)"]
    return "\n".join(
        [transcript + _PANEL, "", status + _PANEL, *widgets, "─" * 90 + " repo ─", field, "─" * 100, "  ⏵⏵ auto mode on · esc to interrupt", ""]
    )


# The fake answers from scenario.json and appends every call to calls.log. After `interrupt` it answers with the
# `after_*` values. `gets`/`reads` are consumed one per call, the last one repeating.
_FAKE_HC = """
import json, os, sys
root = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
if "HC_TERMINAL_ID" in os.environ:
    sys.exit(9)
sc = json.load(open(os.path.join(root, "scenario.json")))
with open(os.path.join(root, "calls.log"), "a") as fh:
    fh.write(json.dumps(args) + "\\n")
calls = [json.loads(line) for line in open(os.path.join(root, "calls.log"))]
stopped = any(c[0] == "interrupt" for c in calls[:-1])
def nth(name):
    n = sum(1 for c in calls if c[0] == name) - 1
    seq = sc[name + "s"]
    return seq[min(n, len(seq) - 1)]
verb = args[0]
if verb == "server":
    print(json.dumps({"pid": 1} if sc["core"] else {"core": None}))
elif verb == "ls":
    print(json.dumps({"terminals": sc["ls"]}))
elif verb == "get":
    info = dict(sc["info"])
    info.update(nth("get"))
    if stopped:
        info["status"] = {"state": sc["after_status"]}
    print(json.dumps(info))
elif verb == "read":
    print(sc["after_screen"] if stopped else nth("read"))
elif verb == "interrupt":
    print(json.dumps({"outcome": sc["outcome"], "key": "esc"}))
elif verb == "send":
    sys.exit(sc["send_rc"])
"""


class Rig:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.bin = root / "bin"
        self.bin.mkdir()
        hc = self.bin / "hc"
        hc.write_text(f"#!{sys.executable}\n{_FAKE_HC}", encoding="utf-8")
        hc.chmod(0o755)
        self.config = root / "cfg" / ".claude.json"
        self.config.parent.mkdir()
        self.state = root / "state.json"
        self.logs: list[str] = []
        self.agents: list[dict[str, Any]] = []
        self.account("old")
        self.scenario: dict[str, Any] = {
            "core": True,
            "ls": [{"address": "t1", "agent": "claude-code"}],
            "info": {"state": "live", "status": {"state": "working"}, "turn": 5, "foreground": {"pid": 42}, "cwd": "/x/repo"},
            "gets": [{}],
            "reads": [screen()],
            "after_status": "idle",
            "after_screen": screen("✻ Cogitated for 3s"),
            "outcome": "stopped",
            "send_rc": 0,
        }

    def account(self, name: str) -> None:
        self.config.write_text(json.dumps({"oauthAccount": {"accountUuid": name, "organizationUuid": "o-" + name}}), encoding="utf-8")

    def transcript(self, *records: tuple[int, str]) -> None:
        """The session of the terminal's process (pid 42), with these (epoch, type) records appended."""
        self.agents = [{"pid": 42, "sessionId": "abc-1", "cwd": "/x/repo"}]
        folder = self.config.parent / "projects" / "-x-repo"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "abc-1.jsonl").open("a", encoding="utf-8") as fh:
            for epoch, kind in records:
                stamp = datetime.fromtimestamp(epoch, timezone.utc).isoformat().replace("+00:00", "Z")
                fh.write(json.dumps({"type": kind, "timestamp": stamp}, separators=(",", ":")) + "\n")

    def run(self, now: int, **changes: Any) -> hr.Outcome:
        self.scenario.update(changes)
        (self.bin / "scenario.json").write_text(json.dumps(self.scenario), encoding="utf-8")
        return hr.run_once(log=self.logs.append, state_path=self.state, now=now, settle_s=0)

    def freeze_then_switch(self, **changes: Any) -> hr.Outcome:
        """First pass sees the wait, then the account changes, then a second pass runs."""
        self.run(1000, **changes)
        self.account("new")
        return self.run(1060)

    def calls(self) -> list[list[str]]:
        log = self.bin / "calls.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def forget_calls(self) -> None:
        (self.bin / "calls.log").write_text("")

    def keys(self) -> list[str]:
        """Every call that is not read-only."""
        return [c[0] for c in self.calls() if c[0] not in _READ_ONLY]


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Rig:
    made = Rig(tmp_path)
    monkeypatch.setattr(hr.cli_agent_roster, "fetch_agents", lambda **_: (made.agents, ""))  # never the real claude
    monkeypatch.setenv("PATH", str(made.bin))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(made.config.parent))
    monkeypatch.setenv("JANITOR_GLOBAL_STATE_DIR", str(tmp_path / "gs"))
    monkeypatch.setenv("HC_TERMINAL_ID", "t9")  # the fake fails if it is passed on
    monkeypatch.setenv(hr.MODE_OPTION, "on")
    return made


def test_acts_when_every_condition_holds(rig: Rig) -> None:
    out = rig.freeze_then_switch()
    assert rig.keys() == ["interrupt", "send"]
    assert ["send", "t1", "continue", "--if", "idle", "--json"] in rig.calls()
    assert not any("--force" in c for c in rig.calls())
    assert (out.interrupted, out.sent) == (1, 1)


def test_a_rotation_stamp_counts_as_an_account_change(rig: Rig) -> None:
    rig.run(1000)
    global_state.record_rotation_success(1030)
    rig.run(1060)
    assert rig.keys() == ["interrupt", "send"]


def test_report_is_the_default_and_presses_nothing(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(hr.MODE_OPTION)
    out = rig.freeze_then_switch()
    assert out.would == 1 and rig.keys() == []
    assert any("would press the stop key" in line for line in rig.logs)


def test_off_calls_nothing(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(hr.MODE_OPTION, "off")
    rig.run(1000)
    assert rig.calls() == []


def test_the_kill_switch_calls_nothing(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    # By name: another test may have re-imported global_state, and run_once() uses the copy that is loaded now.
    monkeypatch.setattr("global_state.kill_switch_present", lambda: True)
    rig.run(1000)
    assert rig.calls() == []


def test_refuses_a_terminal_that_is_not_claude_code(rig: Rig) -> None:
    rig.freeze_then_switch(ls=[{"address": "t1", "agent": "zsh"}])
    assert rig.keys() == []


def test_refuses_a_terminal_that_is_not_live(rig: Rig) -> None:
    rig.scenario["info"]["state"] = "finished"
    rig.freeze_then_switch()
    assert rig.keys() == []
    assert any("terminal is not live" in line for line in rig.logs)


@pytest.mark.parametrize("status", ["blocked", "idle", "done", "error"])
def test_refuses_a_session_that_is_not_working(rig: Rig, status: str) -> None:
    rig.scenario["info"]["status"] = {"state": status}
    rig.freeze_then_switch()
    assert rig.keys() == []
    assert any(f"status is {status}" in line for line in rig.logs)


def test_refuses_a_busy_session_without_the_wait_line(rig: Rig) -> None:
    rig.freeze_then_switch(reads=[screen(_SPINNER)])
    assert rig.keys() == []


@pytest.mark.parametrize(
    "quoted",
    [
        screen(_SPINNER, transcript="⏺ The screen read:\n  " + _WAIT),
        screen("  " + _WAIT),
        screen("❯ " + _WAIT),
        screen("⏺ " + _WAIT),
        screen("⏺ Bash(cat notes)\n" + "  ⎿  " + _WAIT),
        screen(_WAIT + "\n\n⏺ Done, that was the line."),
        screen(_WAIT + "\n\n" + _SPINNER),
    ],
)
def test_refuses_quoted_limit_text_in_the_conversation(rig: Rig, quoted: str) -> None:
    rig.freeze_then_switch(reads=[quoted])
    assert rig.keys() == []


def test_refuses_a_retry_that_is_not_a_usage_limit(rig: Rig) -> None:
    rig.freeze_then_switch(reads=[screen("✻ 429 Rate limited · Retrying in 5s · attempt 2/10")])
    assert rig.keys() == []


def test_a_queued_message_under_the_wait_line_does_not_hide_it(rig: Rig) -> None:
    rig.freeze_then_switch(reads=[screen(_WAIT + "\n❯ go on\n  ⎿  Queued", field="❯ Press up to edit queued messages")])
    assert rig.keys() == ["interrupt", "send"]


def test_refuses_when_no_input_box_is_shown(rig: Rig) -> None:
    rig.freeze_then_switch(reads=[_WAIT + "\n Do you want to proceed?\n ❯ 1. Yes\n   2. No"])
    assert rig.keys() == []


def test_refuses_a_permission_prompt_between_the_borders(rig: Rig) -> None:
    rig.freeze_then_switch(reads=[screen(field=" Do you want to proceed?\n ❯ 1. Yes")])
    assert rig.keys() == []


def test_refuses_an_input_box_in_another_mode(rig: Rig) -> None:
    rig.freeze_then_switch(reads=[screen(field="!")])
    assert rig.keys() == []


def test_refuses_over_a_draft(rig: Rig) -> None:
    rig.freeze_then_switch(reads=[screen(field="❯ half a sentence")])
    assert rig.keys() == []
    assert any("text in the input box" in line for line in rig.logs)


def test_refuses_without_an_account_change(rig: Rig) -> None:
    rig.run(1000)
    rig.run(1060)
    assert rig.keys() == []
    assert any("no account change" in line for line in rig.logs)


def test_refuses_an_account_change_from_before_the_wait(rig: Rig) -> None:
    global_state.record_rotation_success(900)
    rig.run(1000)
    rig.run(1060)
    assert rig.keys() == []


def test_refuses_a_rotation_stamp_from_the_future(rig: Rig) -> None:
    global_state.record_rotation_success(5000)
    rig.run(1000)
    rig.run(1060)
    assert rig.keys() == []


def test_refuses_when_the_account_cannot_be_read(rig: Rig) -> None:
    rig.run(1000)
    rig.config.write_text("{}", encoding="utf-8")
    rig.run(1060)
    assert rig.keys() == []


def test_refuses_when_the_process_is_unknown(rig: Rig) -> None:
    del rig.scenario["info"]["foreground"]
    rig.freeze_then_switch()
    assert rig.keys() == []


def test_refuses_when_the_wait_line_is_gone_on_the_re_read(rig: Rig) -> None:
    rig.freeze_then_switch(reads=[screen(), screen(), screen(_SPINNER)])
    assert rig.keys() == []
    assert any("changed on re-read" in line for line in rig.logs)


def test_refuses_when_the_turn_changes_on_the_re_read(rig: Rig) -> None:
    rig.freeze_then_switch(gets=[{}, {}, {"turn": 6}])
    assert rig.keys() == []


def test_refuses_the_second_attempt_for_the_same_wait(rig: Rig) -> None:
    rig.freeze_then_switch(outcome="still_working")
    assert rig.keys() == ["interrupt"]
    rig.account("newer")
    for now in range(1120, 1900, 120):  # past the cooldown, the same wait still on screen
        rig.forget_calls()
        rig.run(now)
        assert rig.keys() == []


def test_cooldown_holds_back_a_new_wait_on_the_same_terminal(rig: Rig) -> None:
    rig.freeze_then_switch(outcome="still_working")
    rig.forget_calls()
    rig.scenario["info"]["turn"] = 6
    rig.run(1120)
    rig.account("newer")
    rig.run(1180)
    assert rig.keys() == []
    assert any("cooling down" in line for line in rig.logs)


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"outcome": "still_working"}, "continue not sent"),
        ({"after_status": "done"}, "status done"),
        ({"after_status": "blocked"}, "status blocked"),
        ({"after_screen": screen()}, "wait shown True"),
        ({"after_screen": screen("✻ Cogitated for 3s", field="❯ restored draft")}, "text in box True"),
        ({"after_screen": " Do you want to proceed?"}, "input box False"),
        ({"after_status": "working", "after_screen": screen(_SPINNER)}, "working again"),
    ],
)
def test_sends_nothing_unless_the_session_is_clearly_idle_after_the_stop_key(rig: Rig, changes: dict[str, str], said: str) -> None:
    out = rig.freeze_then_switch(**changes)
    assert rig.keys() == ["interrupt"] and out.sent == 0
    assert any(said in line for line in rig.logs)


def test_a_refused_send_is_logged(rig: Rig) -> None:
    out = rig.freeze_then_switch(send_rc=10)
    assert out.sent == 0
    assert any("hc send exit 10; continue not sent" in line for line in rig.logs)


def test_a_stopped_core_is_left_alone(rig: Rig) -> None:
    rig.run(1000, core=False)
    assert [c[0] for c in rig.calls()] == ["server"]
    assert any("not running" in line for line in rig.logs)


def test_hc_missing_ends_quietly_and_logs_once(rig: Rig) -> None:
    (rig.bin / "hc").rename(rig.bin / "not-hc")
    assert rig.run(1000) == hr.Outcome(lines=["hc not found"])
    rig.run(1060)
    assert rig.logs == ["hc not found"]


def test_a_failing_hc_ends_quietly_with_the_reason(rig: Rig) -> None:
    (rig.bin / "hc").write_text("#!/bin/sh\nexit 3\n")
    rig.run(1000)
    assert rig.logs == ["hc server exit 3"]


def test_no_screen_text_reaches_the_log_or_the_state_file(rig: Rig) -> None:
    rig.freeze_then_switch()
    written = rig.state.read_text() + "".join(rig.logs)
    for text in ("Weekly limit", "Running 1 shell", "older turn", "mod updates"):
        assert text not in written


def frozen_screen(status: str = _WAIT) -> str:
    """A screen captured from a frozen session on 2026-12-22, row for row, with neutral text: a popup over the
    conversation, queued messages above the status row, twelve widget rows under it and a side panel."""

    def panel(left: str, right: str = " panel text") -> str:
        return left.ljust(111) + "│" + right

    popup = lambda left, inner: left.ljust(67)[:67] + "│ " + inner.ljust(41) + "│"  # noqa: E731
    conversation = [
        panel(" " * 67 + "╭" + "─" * 42 + "╮", "      ✕"),
        panel(popup("⏺ A background command did not finish", "mod-updates")),
        panel(popup("", "21 mod updates: one, two,")),
        panel(popup("❯ /model", "three, four,")),
        panel(popup("  ⎿  Set model and saved as your default", "five.  /mod-upda…")),
        panel(" " * 67 + "╰" + "─" * 42 + "╯"),
        panel("❯ /effort xhigh", ""),
        panel("  ⎿  Set effort level (saved as your default for new sessions)"),
        panel("     maximum (on supported models)"),
        panel("", "╌ Auto-compacted 16:37 ╌╌╌╌╌╌"),
        panel("❯ resume", ""),
        panel("  ⎿  17 skills available"),
        panel(""),
        panel("∷ Remote Control disconnected — signed-in claude.ai account or organization changed on this machine —"),
        panel("  run /remote-control to start a session for the current account, or /login to switch back, then"),
        panel("  /remote-control"),
        panel(""),
        panel("❯ /some-command", ""),
        panel(""),
        panel("❯ resume", ""),
    ]
    queued = panel("  ⎿  Queued · ctrl+enter to send now", "")
    widgets = [
        panel("● repo · main · GELB · 0000" + " " * 80 + "[-]", ""),
        panel("╭" + "─" * 104 + "╮", ""),
        panel("│ ▣ mods │ [ Manage ] [ Hub ] │ ◷ cache · no request yet │", ""),
        panel("│ ☆ pin commands in Manage to keep them here", ""),
        panel("╰" + "─" * 104 + "╯", ""),
        panel(" ⬆ 21 mod updates Review", ""),
        panel("╭" + "─" * 104 + "╮", ""),
        panel("│ Model │ effort ▰▰▰▰▱ xhigh · 더 깊게", ""),
        panel("╰" + "─" * 104 + "╯", ""),
        panel("Model  effort high  context ██████████░░░░░░░░░░ 483k / 1000k (48%)  RC off", "─" * 44),
        panel("[ some-mod: ON — open panel ]", "3 turns"),
        panel(" " * 90 + "◎ /goal active (6h)", ""),
    ]
    upper = [*conversation, queued, panel(""), panel(status, ""), *widgets]
    footer = [f"  ⚠ footer {n}" for n in range(1, 7)] + ["  Model · xhigh   week 16%", "  ⏵⏵ auto mode on · esc to interrupt"]
    note = "[hc] only its screen: it is working; read again once it stops for its history"
    return "\n".join([*upper, "─" * 156, "❯\xa0Press up to edit queued messages", "─" * 156, *footer, note])


def test_a_wait_line_is_found_in_the_captured_layout() -> None:
    assert len(frozen_screen().splitlines()) == 47
    assert hr.parse_screen(frozen_screen()) == hr.Screen(True, False, 13, True)


def test_a_queued_message_that_submits_itself_counts_as_freed_and_nothing_is_sent(rig: Rig) -> None:
    out = rig.freeze_then_switch(reads=[frozen_screen()], after_status="working", after_screen=frozen_screen(_SPINNER))
    assert rig.keys() == ["interrupt"]
    assert (out.interrupted, out.sent, out.freed) == (1, 0, 1)


def test_report_mode_counts_retry_text_it_did_not_accept(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(hr.MODE_OPTION, "report")
    out = rig.run(1000, reads=[screen("  " + _WAIT)])
    rig.run(1060)
    assert out.rejected == 1
    assert rig.logs.count("1 screen(s) contain the retry text but were not accepted as a wait") == 1
    assert not any("Weekly" in line for line in rig.logs)


_AFTER_REQUEST = ((905, "system"), (950, "queue-operation"))  # the account notice and a queued message


def test_a_switch_before_the_first_sighting_but_after_the_request_is_acted_on(rig: Rig) -> None:
    rig.transcript((800, "api-request"), *_AFTER_REQUEST)
    global_state.record_rotation_success(900)
    rig.run(1000)
    assert rig.keys() == ["interrupt", "send"]


def test_a_switch_and_a_first_sighting_in_the_same_pass_is_acted_on(rig: Rig) -> None:
    rig.transcript((800, "api-request"))
    rig.run(900, reads=[screen(_SPINNER)])  # records the account while nothing waits
    rig.account("new")
    rig.run(1000, reads=[screen()])
    assert rig.keys() == ["interrupt", "send"]


def test_refuses_a_request_sent_after_the_switch(rig: Rig) -> None:
    global_state.record_rotation_success(900)
    rig.transcript((950, "api-request"))
    rig.run(1000)
    assert rig.keys() == []


def test_without_a_transcript_the_first_sighting_dates_the_wait(rig: Rig) -> None:
    rig.agents = [{"pid": 42, "sessionId": "abc-2", "cwd": "/x/repo"}]
    global_state.record_rotation_success(900)
    rig.run(1000)
    assert rig.keys() == []
    global_state.record_rotation_success(1030)
    rig.run(1060)
    assert rig.keys() == ["interrupt", "send"]


def test_a_request_sent_between_two_passes_moves_the_start_forward(rig: Rig) -> None:
    rig.transcript((800, "api-request"))
    rig.run(1000)
    rig.transcript((1050, "api-request"))
    global_state.record_rotation_success(1030)
    rig.run(1060)
    assert rig.keys() == []
    assert [w["started"] for w in json.loads(rig.state.read_text())["waits"].values()] == [1050]


def test_a_wait_line_that_stays_after_the_stop_key_is_not_freed(rig: Rig) -> None:
    out = rig.freeze_then_switch(after_status="working", after_screen=screen())
    assert rig.keys() == ["interrupt"]
    assert (out.sent, out.freed) == (0, 0)
