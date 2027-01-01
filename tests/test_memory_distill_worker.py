"""Tests for scripts/memory_distill_worker.py, the machine-wide spool drain of the memory mod (TRDD-UDQLNMWP).

Real files, the real memgrep binary on a temp corpus, the real redaction bridge on bun, and real git. The one
stub is llm-ext (a script in tmp_path/bin): the coordinator holds every local-model run until the janitor
release lands, and the pipeline around the model is what these tests check.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import memory_distill_turn as mdt
import pytest

_WORKER = Path(__file__).resolve().parent.parent / "scripts" / "memory_distill_worker.py"
_spec = importlib.util.spec_from_file_location("memory_distill_worker", _WORKER)
assert _spec is not None and _spec.loader is not None
mdw = importlib.util.module_from_spec(_spec)
sys.modules["memory_distill_worker"] = mdw
_spec.loader.exec_module(mdw)

DETAIL = "Profile: locals-mlx\nMode: local\nBackend: locals-local (openai_api)\nURL: http://127.0.0.1:9090\nModel: m-one\nSecond model: m-two\nTimeout: 1800s\n"
CALIBRATED = (
    "locals-mlx locals 'm-one': calibrated 2026-11-14T23:51:09.938Z; fill_tokens fact 0, aggregate 0, bug 0; unfit for fact: quality-limited\n"
    "locals-mlx locals 'm-two': calibrated 2026-11-28T19:47:24.926Z; fill_tokens fact 6553, aggregate 0, bug 0\n"
)
EVIDENCE = "the daemon test starts its child without start_new_session, so killpg never reaches the grandchild"


def _job(tmp_path: Path, **over: object) -> dict:
    base = {"v": 1, "sessionId": "s1", "agentId": None, "turnId": "t1", "transcriptPath": str(tmp_path / "s1.jsonl"), "startSize": 0, "endSize": 0, "root": str(tmp_path / "proj"), "profile": "locals-mlx", "endedAt": int(time.time() * 1000)}
    base.update(over)
    return base


def _turn_rows(opener: str, answer: str) -> list[dict]:
    return [
        {"type": "user", "promptId": "p1", "origin": {"kind": "human"}, "message": {"role": "user", "content": opener}},
        {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": answer}]}},
    ]


def _write_transcript(path: Path, rows: list[dict]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path.stat().st_size


def _ready_ctx(tmp_path: Path) -> Any:
    ctx = mdw.Context(mdw.paths_for(tmp_path), names=("jdoe",))
    ctx.preflights["locals-mlx"] = mdw.Preflight(True, "ready", 12_000, time.time())
    return ctx


def test_parse_job_accepts_the_mod_record_and_refuses_a_bad_one(tmp_path: Path) -> None:
    """Every field is checked: an id that is not one path segment or a relative path is refused."""
    assert mdw.parse_job(_job(tmp_path)) is not None
    assert mdw.parse_job(_job(tmp_path, agentId="../x")) is None
    assert mdw.parse_job(_job(tmp_path, transcriptPath="rel.jsonl")) is None
    assert mdw.parse_job(_job(tmp_path, v=2)) is None


def test_ready_jobs_waits_for_a_settled_file_and_drops_broken_and_excess_ones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A fresh file waits, an old unparsable one is dropped, and the oldest beyond the cap go first."""
    spool = tmp_path / "spool"
    spool.mkdir()
    monkeypatch.setattr(mdw, "SPOOL_CAP", 2)
    now = time.time()
    for name in ("1-a.json", "2-b.json", "3-c.json"):
        (spool / name).write_text(json.dumps(_job(tmp_path, turnId=name[2])), encoding="utf-8")
        os.utime(spool / name, (now - 30, now - 30))
    (spool / "4-d.json").write_text("{not json", encoding="utf-8")
    os.utime(spool / "4-d.json", (now - 900, now - 900))
    jobs, dropped = mdw.ready_jobs(spool, now)
    assert dropped == {"over-cap": 2, "broken-spool-file": 1}
    assert [p.name for p, _ in jobs] == ["3-c.json"]
    young = spool / "5-e.json"
    young.write_text(json.dumps(_job(tmp_path)), encoding="utf-8")
    assert all(p != young for p, _ in mdw.ready_jobs(spool, time.time())[0])


def test_judge_profile_accepts_a_local_calibrated_profile_and_sizes_the_turn() -> None:
    """Local, on loopback, every model calibrated: ready, with a budget from the smallest fact fill."""
    ready = mdw.judge_profile(DETAIL, CALIBRATED, "locals-mlx")
    assert ready.ok is True
    assert ready.budget_chars == 6553 * 3 - len(mdw.mda.INSTRUCTIONS) - 1500


def test_judge_profile_refuses_a_remote_mode_a_remote_url_or_a_model_still_calibrating() -> None:
    """Each of the three would send the turn away or hold the worker lock for hours."""
    assert mdw.judge_profile(DETAIL.replace("Mode: local", "Mode: remote-ensemble"), CALIBRATED, "locals-mlx").ok is False
    assert mdw.judge_profile(DETAIL.replace("127.0.0.1", "api.example.com"), CALIBRATED, "locals-mlx").ok is False
    calibrating = CALIBRATED.replace("'m-two': calibrated 2026-11-28T19:47:24.926Z; fill_tokens fact 6553", "'m-two': not calibrated (A passed")
    assert mdw.judge_profile(DETAIL, calibrating, "locals-mlx").reason == "1 model(s) of the profile not calibrated yet"


def test_worker_lock_admits_one_worker_at_a_time(tmp_path: Path) -> None:
    """The second holder is told the lock is taken, so a kick never starts a second drain."""
    paths = mdw.paths_for(tmp_path)
    with mdw.worker_lock(paths) as first:
        assert first is True
        with mdw.worker_lock(paths) as second:
            assert second is False


@pytest.mark.real_subprocess("git")
def test_project_root_refuses_a_linked_worktree_and_a_live_publish(tmp_path: Path) -> None:
    """PROJECT writes need the main checkout, its memory folder, and no publish holding the lock."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git = shutil.which("git") or "git"
    subprocess.run([git, "init", "-q", str(repo)], check=True)
    subprocess.run([git, "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "x"], check=True)
    assert mdw.project_root(repo, time.time()) == (None, "no PROJECT memory folder")
    (repo / ".claude" / "project" / "memory").mkdir(parents=True)
    assert mdw.project_root(repo, time.time())[0] == repo / ".claude" / "project" / "memory"
    lock = repo / ".janitor" / "state" / "publish-in-progress.json"
    lock.parent.mkdir(parents=True)
    lock.write_text(json.dumps({"pid": os.getpid(), "started": int(time.time())}), encoding="utf-8")
    assert mdw.project_root(repo, time.time()) == (None, "a publish is running")
    lock.unlink()
    wt = tmp_path / "wt"
    subprocess.run([git, "-C", str(repo), "worktree", "add", "-q", str(wt)], check=True)
    assert mdw.project_root(wt, time.time()) == (None, "linked worktree")


def test_process_job_drops_an_expired_turn_and_a_turn_already_seen(tmp_path: Path) -> None:
    """A turn older than JOB_MAX_AGE_S is not distilled any more; a turn id in seen.json is not distilled twice."""
    end = _write_transcript(tmp_path / "s1.jsonl", _turn_rows("why does pytest hang", "x" * 300))
    ctx = _ready_ctx(tmp_path)
    old = int((time.time() - mdw.JOB_MAX_AGE_S - 60) * 1000)
    assert mdw.process_job(mdw.parse_job(_job(tmp_path, endSize=end, endedAt=old)), ctx, time.time())["outcome"] == "expired"
    mdw.mark_seen(ctx.paths, "t1", time.time())
    assert mdw.process_job(mdw.parse_job(_job(tmp_path, endSize=end)), ctx, time.time())["outcome"] == "seen"


@pytest.mark.real_subprocess("memgrep")
def test_recall_rows_never_offer_a_page_of_the_private_user_mem_store(tmp_path: Path) -> None:
    """recall walks the LOCAL root recursively; a note under user-mem/ must never become a target page."""
    memgrep = shutil.which("memgrep")
    if memgrep is None:
        pytest.skip("needs memgrep")
    root = tmp_path / "memory"
    (root / "user-mem").mkdir(parents=True)
    note = "---\nname: zarvox\ndescription: \"zarvox flux compensator reset switch\"\nmetadata: {node_type: memory, type: feedback}\n---\npress it\n"
    (root / "user-mem" / "zarvox.md").write_text(note, encoding="utf-8")
    (root / "zarvox-public.md").write_text(note.replace("name: zarvox", "name: zarvox-public"), encoding="utf-8")
    rows = mdw.recall_rows(memgrep, "LOCAL", root, "zarvox flux compensator reset switch")
    assert rows and all("/user-mem/" not in page for _loc, page, _desc in rows)
    # The worker's own filter, for any memgrep that would return such a row.
    assert mdw.private_page(str(root / "user-mem" / "zarvox.md")) is True
    assert mdw.private_page(str(root / "zarvox-public.md")) is False


def test_process_job_skips_a_heartbeat_turn_before_any_model_work(tmp_path: Path) -> None:
    """A [janitor-heartbeat] turn is the janitor talking to itself."""
    end = _write_transcript(tmp_path / "s1.jsonl", _turn_rows("[janitor-heartbeat]\nstub", "janitor heartbeat " * 30))
    out = mdw.process_job(mdw.parse_job(_job(tmp_path, endSize=end)), _ready_ctx(tmp_path), time.time())
    assert out["outcome"] == "heartbeat-or-system"


def test_process_job_skips_a_janitor_curator_subagent(tmp_path: Path) -> None:
    """The janitor's memory agents write memory themselves; their turns are not distilled again."""
    sub = tmp_path / "s1" / "subagents" / "agent-a1.jsonl"
    end = _write_transcript(sub, _turn_rows("Consolidate the pages.", "done " * 100))
    (sub.parent / "agent-a1.meta.json").write_text(json.dumps({"agentType": "ai-maestro-janitor:janitor-memory-subconscious-agent"}), encoding="utf-8")
    out = mdw.process_job(mdw.parse_job(_job(tmp_path, agentId="a1", endSize=end)), _ready_ctx(tmp_path), time.time())
    assert out["outcome"] == "janitor-agent"


def test_process_job_reads_a_first_subagent_turn_whose_start_size_is_unknown(tmp_path: Path) -> None:
    """startSize -1 is what the mod sends when the transcript did not exist at turn.start, which is the case
    for a subagent's first turn (its file appears with its first record). The worker reads the turn anyway."""
    sub = tmp_path / "s1" / "subagents" / "agent-a1.jsonl"
    end = _write_transcript(sub, _turn_rows("Count the Python files under scripts.", "There are 42 files. " * 20))
    ctx = mdw.Context(mdw.paths_for(tmp_path))
    ctx.preflights["locals-mlx"] = mdw.Preflight(False, "stop before the model", 0, time.time())
    job = mdw.parse_job(_job(tmp_path, agentId="a1", startSize=-1, endSize=end))
    assert job is not None
    # profile-not-ready is reached only after the turn was found, rendered and judged non-trivial.
    assert mdw.process_job(job, ctx, time.time())["outcome"] == "profile-not-ready"


def test_process_job_skips_a_trivial_turn_and_a_review_fork(tmp_path: Path) -> None:
    """A short answer has nothing to keep; a review fork judges other work and is not memory."""
    end = _write_transcript(tmp_path / "s1.jsonl", _turn_rows("say ok please now", "ok"))
    assert mdw.process_job(mdw.parse_job(_job(tmp_path, endSize=end)), _ready_ctx(tmp_path), time.time())["outcome"] == "trivial"
    end = _write_transcript(tmp_path / "s1.jsonl", _turn_rows("ROLE: REVIEW the proposal", "finding " * 60))
    assert mdw.process_job(mdw.parse_job(_job(tmp_path, endSize=end, turnId="t2")), _ready_ctx(tmp_path), time.time())["outcome"] == "review-fork"


def test_process_job_stops_when_the_profile_is_not_ready(tmp_path: Path) -> None:
    """No calibrated local profile, no model call and no redaction: the job is counted and dropped."""
    end = _write_transcript(tmp_path / "s1.jsonl", _turn_rows("why does pytest hang", EVIDENCE + " " + "x" * 200))
    ctx = mdw.Context(mdw.paths_for(tmp_path))
    ctx.preflights["locals-mlx"] = mdw.Preflight(False, "1 model(s) of the profile not calibrated yet", 0, time.time())
    out = mdw.process_job(mdw.parse_job(_job(tmp_path, endSize=end)), ctx, time.time())
    assert out == out | {"outcome": "profile-not-ready", "reason": "1 model(s) of the profile not calibrated yet"}


def _stub_llm_ext(bin_dir: Path, answer: list[dict], seen_file: Path) -> None:
    """A stand-in llm-ext that records the prompt file it was given and writes `answer` as its report."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    stub = bin_dir / "llm-ext"
    stub.write_text(
        "#!" + sys.executable + "\n"
        "import json, pathlib, sys\n"
        "a = sys.argv[1:]\n"
        "out = pathlib.Path(a[a.index('--output_dir') + 1])\n"
        f"pathlib.Path({str(seen_file)!r}).write_text(pathlib.Path(a[2]).read_text())\n"
        "report = out / 'report.md'\n"
        f"report.write_text('## Answer\\n' + {json.dumps(json.dumps(answer))})\n"
        "print(report)\n",
        encoding="utf-8",
    )
    stub.chmod(0o755)


@pytest.mark.real_subprocess("bun", "memgrep", "git")
def test_process_job_writes_a_redacted_atom_to_the_local_scope(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """End to end around the model: the prompt is redacted, the atom passes the gates, routes LOCAL outside a
    repository, lands on a new page through memgrep, and a second identical turn is skipped as a duplicate."""
    if shutil.which("bun") is None or shutil.which("memgrep") is None:
        pytest.skip("needs bun and memgrep")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    token = "ghp_" + "aBcDeFgHiJkLmNoPqRsTuVwXyZ0123456789"
    opener = f"why does pytest hang, my token is {token}. {EVIDENCE}"
    end = _write_transcript(tmp_path / "s1.jsonl", _turn_rows(opener, "Found it: " + EVIDENCE + ". " + "More detail follows. " * 12))
    keywords = ["pytest hangs", "killpg", "start_new_session", "grandchild survives", "subprocess cleanup", "process group", "test timeout", "daemon test", "orphan process", "popen", "zombie child", "session leader", "test never exits", "wait bound"]
    answer = [{"topic": "pytest-subprocess-cleanup", "description": "pytest hangs when a test starts a subprocess without its own session", "body": "A test child started in the test session is missed by killpg.\nreason: killpg signals only the process group of the session that started it.", "keywords": keywords, "scope": "project", "evidence": EVIDENCE}]
    seen_prompt = tmp_path / "prompt-seen.txt"
    _stub_llm_ext(tmp_path / "bin", answer, seen_prompt)
    monkeypatch.setenv("PATH", str(tmp_path / "bin") + os.pathsep + os.environ.get("PATH", ""))
    (tmp_path / "proj").mkdir()
    out = mdw.process_job(mdw.parse_job(_job(tmp_path, endSize=end)), _ready_ctx(tmp_path), time.time())
    assert out["outcome"] == "distilled" and out["atoms"] == {"LOCAL:written": 1}
    assert token not in seen_prompt.read_text(encoding="utf-8")
    local = tmp_path / "home" / ".claude" / "projects" / mdw.memory_scopes.project_slug(str(tmp_path / "proj")) / "memory"
    page = local / "pytest-subprocess-cleanup.md"
    written = page.read_text(encoding="utf-8")
    assert "pytest hangs when a test starts a subprocess without its own session" in written
    assert "reason: killpg signals only the process group of the session that started it." in written
    assert "Origin:" not in written and "Evidence quoted" not in written
    again = mdw.process_job(mdw.parse_job(_job(tmp_path, endSize=end, turnId="t2")), _ready_ctx(tmp_path), time.time())
    assert again["atoms"] == {"LOCAL:duplicate": 1}


def test_run_drains_the_spool_and_exits_when_idle_unless_another_worker_holds_the_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """run() works each ready job once (removed from the spool, logged, counted, marked seen) and returns after
    IDLE_EXIT_S with an empty spool; with the lock held by another worker it returns at once and works nothing."""
    monkeypatch.setattr(mdw, "IDLE_EXIT_S", 0.3)
    monkeypatch.setattr(mdw, "POLL_S", 0.05)
    monkeypatch.setattr(mdw, "SETTLE_S", 0.0)
    paths = mdw.paths_for(tmp_path)
    paths.spool.mkdir(parents=True)
    old = int((time.time() - mdw.JOB_MAX_AGE_S - 60) * 1000)
    job_file = paths.spool / "000000000000001-t1.json"
    job_file.write_text(json.dumps(_job(tmp_path, endedAt=old)), encoding="utf-8")
    with mdw.worker_lock(paths) as held:
        assert held is True
        assert mdw.run(paths) == 0
        assert job_file.is_file()
    assert mdw.run(paths) == 0
    assert not job_file.exists()
    entries = [json.loads(line) for line in paths.log.read_text(encoding="utf-8").splitlines()]
    assert [e["outcome"] for e in entries] == ["expired"]
    assert json.loads(paths.status.read_text(encoding="utf-8"))["counts"] == {"expired": 1}
    assert mdw.was_seen(paths, "t1") and paths.alive.is_file()


def _stub(path: Path, body: str) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!" + sys.executable + "\n" + body, encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def test_ask_model_reads_only_a_report_inside_its_own_output_dir(tmp_path: Path) -> None:
    """A report path printed by llm-ext outside the private output dir is never read."""
    outside = tmp_path / "elsewhere.md"
    outside.write_text("[{\"topic\": \"x\"}]", encoding="utf-8")
    liar = _stub(tmp_path / "bin1" / "llm-ext", f"print({str(outside)!r})\n")
    assert mdw.ask_model(liar, "locals-mlx", "turn text") == (None, "llm-ext wrote no report")
    honest = _stub(tmp_path / "bin2" / "llm-ext", "import pathlib, sys\na = sys.argv[1:]\nr = pathlib.Path(a[a.index('--output_dir') + 1]) / 'r.md'\nr.write_text('[]')\nprint(r)\n")
    assert mdw.ask_model(honest, "locals-mlx", "turn text") == ("[]", "answered")


def _fake_memgrep(tmp_path: Path, refusals: list[str]) -> tuple[str, Path]:
    """A memgrep stand-in: recall finds nothing, validate and lint pass, and each new-mem-atom call answers with
    the next text of `refusals` on stderr and exit 1, then succeeds. Before a refusal it changes the page, as the
    other writer would. It logs the --base-sha256 of each new-mem-atom call, one per line."""
    calls = tmp_path / "atom-calls.txt"
    script = (
        "import json, pathlib, sys\n"
        f"calls = pathlib.Path({str(calls)!r})\n"
        f"refusals = {json.dumps(refusals)}\n"
        "a = sys.argv[1:]\n"
        "if a[0] == 'new-mem-atom':\n"
        "    seen = calls.read_text().split() if calls.exists() else []\n"
        "    calls.write_text('\\n'.join(seen + [a[a.index('--base-sha256') + 1]]))\n"
        "    sys.stdin.read()\n"
        "    if len(seen) < len(refusals):\n"
        "        page = pathlib.Path(a[a.index('--page') + 1])\n"
        "        page.write_text(page.read_text() + ' changed')\n"
        "        sys.stderr.write(refusals[len(seen)]); sys.exit(1)\n"
        "    print('ATOM-AAAA-BBBB\\tpage')\n"
    )
    return _stub(tmp_path / "bin" / "memgrep", script), calls


def test_write_atom_retries_once_on_the_compare_and_swap_refusal_and_only_on_it(tmp_path: Path) -> None:
    """Another writer changed the page: one retry, with the hash of the page as it is now. Any other refusal,
    or a second compare-and-swap refusal, ends as refused; no third attempt."""
    cas = "The content of the wikimem file changed since your command was enqueued. Please reread the file first."
    atom = mdw.mda.validate([{"topic": "pytest-subprocess-cleanup", "description": "pytest hangs when a test starts a subprocess without its own session", "body": "A test child in the test session is missed by killpg.\nreason: user requirements", "keywords": ["k" + str(i) for i in range(10)], "scope": "local", "evidence": EVIDENCE}], "OWNER: " + EVIDENCE)[0][0]
    for refusals, outcome, attempts in (([cas], "written", 2), (["description too short"], "refused", 1), ([cas, cas], "refused", 2)):
        case = tmp_path / f"case-{len(refusals)}-{outcome}"
        root = case / "memory"
        root.mkdir(parents=True)
        page = root / "pytest-subprocess-cleanup.md"
        page.write_text("page", encoding="utf-8")
        memgrep, calls = _fake_memgrep(case, refusals)
        assert mdw.write_atom(memgrep, atom, "LOCAL", root, None, case / "queue.jsonl", time.time()) == outcome
        hashes = calls.read_text(encoding="utf-8").split()
        assert len(hashes) == attempts
        if outcome == "written":
            assert hashes[0] != hashes[1] and hashes[1] == hashlib.sha256(page.read_bytes()).hexdigest()

def _dup_memgrep(tmp_path: Path) -> tuple[str, Path]:
    """A memgrep stand-in whose recall always returns one existing atom with the candidate's own description.
    It logs the first argument of every call, one per line, so a test can tell that nothing was written."""
    calls = tmp_path / "dup-calls.txt"
    page = tmp_path / "memory" / "existing.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text("page", encoding="utf-8")
    script = (
        "import pathlib, sys\n"
        f"calls = pathlib.Path({str(calls)!r})\n"
        "a = sys.argv[1:]\n"
        "calls.write_text((calls.read_text() if calls.exists() else '') + a[0] + '\\n')\n"
        "if a[0] == 'recall':\n"
        "    print('0\\tATOM-AAAA-BBBB\\t\"pytest hangs when a test starts a subprocess without its own session\"')\n"
        "elif a[0] == 'atom-page':\n"
        f"    print({str(page)!r})\n"
        "elif a[0] == 'new-mem-atom':\n"
        "    sys.exit(1)\n"
    )
    return _stub(tmp_path / "bin" / "memgrep", script), calls


def _atom_with(lesson: str) -> Any:
    candidate = {"topic": "pytest-subprocess-cleanup", "description": "pytest hangs when a test starts a subprocess without its own session", "body": "A test child in the test session is missed by killpg.\nreason: user requirements", "keywords": ["k" + str(i) for i in range(10)], "scope": "local", "evidence": EVIDENCE, "lesson": lesson}
    return mdw.mda.validate([candidate], "OWNER: " + EVIDENCE)[0][0]


def test_write_atom_queues_a_duplicate_that_carries_a_lesson_and_writes_nothing(tmp_path: Path) -> None:
    """A candidate that restates an existing atom and states a lesson is a possible supersession: it goes to the
    queue file in the worker folder, with the existing atom's locator, and memgrep is asked to write nothing."""
    memgrep, calls = _dup_memgrep(tmp_path)
    root = tmp_path / "memory"
    queue = tmp_path / "state" / mdw.SUPERSEDE_QUEUE_NAME
    atom = _atom_with("the new state keeps the child in its own process group, which killpg can reach")
    assert mdw.write_atom(memgrep, atom, "LOCAL", root, None, queue, 1_700_000_000.0) == "supersede-queued"
    rows = [json.loads(line) for line in queue.read_text(encoding="utf-8").splitlines()]
    assert rows == [{
        "ts": 1_700_000_000, "scope": "LOCAL", "existing": "ATOM-AAAA-BBBB", "topic": atom.topic, "description": atom.description,
        "body": atom.body, "keywords": list(atom.keywords), "lesson": atom.lesson,
    }]
    asked = calls.read_text(encoding="utf-8").split()
    assert "new-mem-atom" not in asked and "new-mem-topic" not in asked
    assert not list(root.glob("*.jsonl")) and queue.parent != root


def test_write_atom_skips_a_duplicate_without_a_lesson(tmp_path: Path) -> None:
    """No lesson, no supersession: the duplicate is skipped as before and no queue file appears."""
    memgrep, calls = _dup_memgrep(tmp_path)
    queue = tmp_path / "state" / mdw.SUPERSEDE_QUEUE_NAME
    assert mdw.write_atom(memgrep, _atom_with(""), "LOCAL", tmp_path / "memory", None, queue, time.time()) == "duplicate"
    assert not queue.exists()
    assert "new-mem-atom" not in calls.read_text(encoding="utf-8").split()


def test_atom_body_is_the_validated_body_with_no_origin_line() -> None:
    """The written text is the fact paragraph and its reason line, nothing about the turn it came from."""
    atom = _atom_with("")
    assert mdw.atom_body(atom) == atom.body
    assert "Origin" not in mdw.atom_body(atom) and EVIDENCE not in mdw.atom_body(atom)


def test_read_window_of_the_worker_job_uses_the_turn_bounds(tmp_path: Path) -> None:
    """The worker reads the turn between the recorded sizes, not the next turn written after it."""
    rows = _turn_rows("first question here", "a" * 300) + _turn_rows("second question here", "b" * 300)
    rows[2]["promptId"] = "p2"
    path = tmp_path / "s1.jsonl"
    _write_transcript(path, rows[:2])
    end = path.stat().st_size
    _write_transcript(path, rows)
    records, from_zero = mdt.read_window(path, 0, end)
    turn, _ = mdt.select_turn(records, end, from_zero=from_zero)
    assert [r.entry["message"]["content"] for r in turn][0] == "first question here"
    assert len(turn) == 2
