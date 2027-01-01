"""An agent of the janitor that was cut off is continued, not replaced (TRDD-2880UP74, owner order 2026-12-26).

Same set-up as test_ticket_launch: real ticket files, real git repos, and a small script in place of `claude`.
"""
# ruff: noqa: F811 - a fixture imported by name is redefined by every test that takes it

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts" / "lib"))
sys.path.insert(0, str(REPO / "scripts"))

import bg_launch  # noqa: E402
import global_state  # noqa: E402
import memory_launch  # noqa: E402
import ticket_launch  # noqa: E402
import tickets  # noqa: E402
from exe_path import exe  # noqa: E402
from test_ticket_launch import TITLE, Env, _load, _open, _sdir, env  # noqa: E402, F401 - the fixture

SID = "11111111-2222-4333-8444-555555555555"


def _conversation(env: Env, *last: str) -> None:
    folder = env.tmp / "home" / ".claude" / "projects" / "-x"
    folder.mkdir(parents=True, exist_ok=True)
    rows = [{"type": "user", "message": {"content": [{"type": "text", "text": text}]}} for text in ("go", *last)]
    (folder / f"{SID}.jsonl").write_text("".join(json.dumps(row) + "\n" for row in [*rows, {"type": "system"}]))


def _cut_off(env: Env, root: Path, state: str = "failed", **more: object) -> tickets.Ticket:
    """A ticket whose agent was launched and then lost, as `claude agents --json` shows it after a crash."""
    t = _open(root, now=env.now)
    env.beat(root)
    first = env.launches()[-1]
    entry = {"kind": "background", "name": first["argv"][first["argv"].index("-n") + 1], "state": state, "sessionId": SID, "cwd": first["cwd"], **more}
    env.agents.write_text(json.dumps([entry]))
    _conversation(env)
    return _load(t, root)


def _resumes(env: Env) -> list[dict]:
    return [call for call in env.launches() if "--resume" in call["argv"]]


@pytest.mark.parametrize("state", ["failed", "blocked"])
def test_a_cut_off_agent_goes_on_in_its_own_session_and_folder(env: Env, state: str) -> None:
    root = env.project("p")
    t = _cut_off(env, root, state)
    env.beat(root)
    (call,) = _resumes(env)
    argv = call["argv"]
    assert argv[:7] == ["--bg", "--dangerously-skip-permissions", "--agent", f"ai-maestro-janitor:{t.agent}", "--resume", SID, argv[-1]]
    assert call["cwd"] == env.launches()[0]["cwd"]
    assert f"show {t.id}" in argv[-1] and "Do not repeat a step that is done" in argv[-1] and TITLE not in argv[-1]
    after = _load(t, root)
    assert (after.status, after.attempts, after.dispatched_at) == (tickets.DISPATCHED, 0, t.dispatched_at) and after.resumed_at
    assert len(env.launches()) == 2, "resumed, not launched again"


@pytest.mark.parametrize("change", [{"status": tickets.OPEN}, {"status": tickets.PARKED}, {"status": tickets.RESOLVED}, {"dispatched_at": 1}])
def test_a_job_that_is_over_or_given_to_another_is_not_continued(env: Env, change: dict) -> None:
    root = env.project("p")
    t = _cut_off(env, root)
    for name, value in {"not_before": env.now + 9999, **change}.items():
        setattr(t, name, value)
    tickets.save(t, _sdir(root))
    env.beat(root)
    assert not _resumes(env)


@pytest.mark.parametrize("more", [{"pid": 4242}, {"state": "stopped"}, {"state": "done"}, {"state": "working"}, {"cwd": "/nowhere"}, {"sessionId": "--x"}])
def test_a_session_that_runs_ended_or_was_stopped_is_left_alone(env: Env, more: dict) -> None:
    root = env.project("p")
    _cut_off(env, root, **more)
    env.beat(root)
    assert not _resumes(env)


@pytest.mark.parametrize("last", ["[Request interrupted by user]", "[Request interrupted by user for tool use]"])
def test_what_a_person_interrupted_stays_stopped(env: Env, last: str) -> None:
    root = env.project("p")
    _cut_off(env, root)
    _conversation(env, last)
    env.beat(root)
    assert not _resumes(env)


@pytest.mark.parametrize(("text", "resumed"), [("The user doesn't want to proceed with this tool use. STOP", 0), ("[Tool call not completed: your task was stopped.]", 1)])
def test_a_refused_call_in_the_last_turn_counts_as_a_persons_stop(env: Env, text: str, resumed: int) -> None:
    root = env.project("p")
    _cut_off(env, root)
    rows = [
        {"type": "user", "message": {"content": "go"}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": text}]}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": "I stopped."}]}},
    ]
    next((env.tmp / "home").glob(".claude/projects/*/*.jsonl")).write_text("".join(json.dumps(row) + "\n" for row in rows))
    env.beat(root)
    assert len(_resumes(env)) == resumed


def test_a_lost_conversation_is_not_resumed(env: Env) -> None:
    root = env.project("p")
    _cut_off(env, root)
    next((env.tmp / "home").glob(".claude/projects/*/*.jsonl")).unlink()
    env.beat(root)
    assert not _resumes(env)


def test_three_resumes_with_a_gap_and_then_the_old_way(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    root = env.project("p")
    t = _cut_off(env, root)
    env.beat(root)
    env.beat(root)
    assert len(_resumes(env)) == 1, "not again within the gap"
    monkeypatch.setattr(bg_launch, "RESUME_GAP_S", 0)
    for _ in range(4):
        env.beat(root, now=int(time.time()))  # the resumes are stamped with the real clock
    assert len(_resumes(env)) == bg_launch.MAX_RESUMES_PER_LAUNCH == 3
    stale = env.now + int(tickets.config("TICKET_STALE_S")) + 60
    env.beat(root, now=stale)
    assert _load(t, root).attempts == 1, "then an attempt is spent, as before"


def test_a_resumed_ticket_gets_its_full_time_again(env: Env) -> None:
    root = env.project("p")
    t = _cut_off(env, root)
    limit = int(tickets.config("TICKET_STALE_S"))
    env.beat(root, now=env.now + limit - 60)
    env.beat(root, now=env.now + limit + 60)
    assert len(_resumes(env)) == 1 and _load(t, root).attempts == 0
    env.beat(root, now=env.now + 2 * limit)
    assert _load(t, root).attempts == 1


def test_eight_resumes_a_day_for_the_whole_machine(env: Env) -> None:
    root = env.project("p")
    _cut_off(env, root)
    global_state.init_global_state()
    book = global_state.global_state_dir() / "bg-resumes.json"
    now = int(time.time())
    book.write_text(json.dumps({f"janitor-other-{i}": [now - 3600] for i in range(8)}))
    env.beat(root)
    assert not _resumes(env)
    book.write_text("not json")
    env.beat(root)
    assert not _resumes(env), "a file that cannot be read is no licence"
    book.write_text(json.dumps({f"janitor-other-{i}": [now - 90000] for i in range(8)}))
    env.beat(root)
    assert len(_resumes(env)) == 1


def test_a_resumed_session_holds_the_slot_although_its_launch_is_old(env: Env) -> None:
    now = int(time.time())
    name = f"janitor-T-AAAAAAAA-{now - 5 * 3600}"
    assert bg_launch._not_stuck([name], now) == []
    global_state.init_global_state()
    (global_state.global_state_dir() / "bg-resumes.json").write_text(json.dumps({name: [now - 60]}))
    assert bg_launch._not_stuck([name], now) == [name]


def test_a_failed_resume_is_undone_and_reported(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    root = env.project("p")
    t = _cut_off(env, root)
    monkeypatch.setenv("FAKE_CLAUDE_EXIT", "1")
    with pytest.raises(RuntimeError, match="resuming janitor-T-"):
        env.beat(root)
    assert _load(t, root).resumed_at == 0


def test_a_memory_chore_is_continued_while_its_record_is_held(env: Env) -> None:
    root = env.project("p")
    dispatch, launched = "1788890445-61d4855d", env.now - 600
    memory_launch.set_launched(_sdir(root), dispatch, (1, launched))
    entry = {"kind": "background", "name": f"janitor-memory-split-{dispatch}-{launched}", "state": "blocked", "sessionId": SID, "cwd": str(env.tmp)}
    env.agents.write_text(json.dumps([entry]))
    _conversation(env)
    ticket_launch.launch_due([str(root)], now=env.now, with_tickets=False, with_memory=True)
    assert not _resumes(env), "its record is gone, so the chore is over"
    (_sdir(root) / f"{memory_launch.claim.CLAIMED_PREFIX}{dispatch}.json").write_text("{}")
    ticket_launch.launch_due([str(root)], now=env.now, with_tickets=False, with_memory=True)
    (call,) = _resumes(env)
    assert call["argv"][3] == f"ai-maestro-janitor:{memory_launch.AGENT}"
    assert memory_launch.omm.read_launched(_sdir(root))[dispatch] == (1, env.now)


def test_progress_notes_are_kept_bounded_and_reach_a_new_agent_only_through_show(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    root = env.project("p")
    t = _open(root, now=env.now)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(root))

    def cli(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([sys.executable, str(REPO / "scripts" / "ticket_cli.py"), *args], capture_output=True, text=True, timeout=60, check=False)

    assert cli("progress", t.id, "too early").returncode == 1, "a note needs a claimed ticket"
    t.status, t.dispatched_at = tickets.IN_PROGRESS, env.now
    tickets.save(t, _sdir(root))
    assert cli("progress", t.id, "[janitor-resume] cause found; next: the test").returncode == 0
    shown = cli("show", t.id).stdout
    assert "cause found; next: the test" in shown and "[janitor-resume]" not in shown
    t = _load(t, root)
    for i in range(tickets.MAX_PROGRESS + 5):
        tickets.add_progress(t, f"step {i}", now=env.now)
    assert len(t.progress) == tickets.MAX_PROGRESS and t.progress[-1].endswith("step 24")
    prompt = ticket_launch._prompt(t, root)
    assert "progress notes" in prompt and "step 24" not in prompt


def test_a_new_agent_starts_from_the_commits_of_the_lost_one(env: Env) -> None:
    root = env.project("p")
    old = bg_launch.make_worktree(root, "T-AAAAAAAA-1000000001")
    assert bg_launch.previous_branch(root, "T-AAAAAAAA") == "", "a branch without commits of its own is no work"
    subprocess.run([exe("git"), "-C", str(old), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "half done"], check=True)
    base = bg_launch.previous_branch(root, "T-AAAAAAAA")
    assert base == "janitor/T-AAAAAAAA-1000000001"
    new = bg_launch.make_worktree(root, "T-AAAAAAAA-1000000002", base)
    log = subprocess.run([exe("git"), "-C", str(new), "log", "-1", "--format=%s"], capture_output=True, text=True, check=True)
    assert log.stdout.strip() == "half done"
