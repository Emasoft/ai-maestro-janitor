"""Tests for memory_distill_atoms and transcript_redact.redact_texts_all (TRDD-UDQLNMWP)."""

from __future__ import annotations

import json
import shutil

import memory_distill_atoms as mda
import pytest
import transcript_redact

TURN = "OWNER: why does pytest hang, the daemon test starts its child without start_new_session, so killpg never reaches the grandchild\nASSISTANT: The daemon test starts its child without start_new_session, so killpg never reaches the grandchild."
EVIDENCE = "starts its child without start_new_session, so killpg never reaches the grandchild"
KEYWORDS = ["pytest hangs", "killpg", "start_new_session", "grandchild survives", "subprocess cleanup", "process group", "test timeout", "daemon test", "orphan process", "popen"]


def _candidate(**over: object) -> dict:
    base = {
        "topic": "pytest-subprocess-cleanup",
        "description": "pytest hangs when a test starts a subprocess without its own session",
        "body": "A test child started in the test session is missed by killpg.\nreason: killpg signals only the process group of the session that started it.",
        "keywords": KEYWORDS,
        "scope": "project",
        "evidence": EVIDENCE,
    }
    base.update(over)
    return base


def test_parse_answer_takes_the_array_out_of_a_fenced_report() -> None:
    """The llm-ext report may wrap the answer; the array between the first [ and the last ] is read."""
    assert mda.parse_answer("## Answer\n```json\n[{\"a\": 1}]\n```\n") == [{"a": 1}]


def test_parse_answer_is_none_for_prose_or_a_non_array() -> None:
    """No array, or text that does not parse, is None: the job records it, nothing is guessed."""
    assert mda.parse_answer("nothing to remember") is None
    assert mda.parse_answer("[not json]") is None


def test_validate_accepts_a_complete_candidate_with_verbatim_evidence() -> None:
    """A candidate with every field, 10 keywords and a quote from the turn becomes an atom."""
    atoms, dropped = mda.validate([_candidate()], TURN)
    assert dropped == {}
    assert atoms[0].topic == "pytest-subprocess-cleanup" and len(atoms[0].keywords) == 10


def test_validate_drops_a_candidate_whose_evidence_is_not_in_the_turn() -> None:
    """An invented quote is the main sign of an invented memory."""
    atoms, dropped = mda.validate([_candidate(evidence="the build server ran out of disk space today")], TURN)
    assert atoms == [] and dropped == {"evidence-not-in-turn": 1}


def test_validate_drops_too_few_keywords_and_a_long_description() -> None:
    """memgrep refuses fewer than 10 keywords and a description over 200 chars, so neither is written."""
    atoms, dropped = mda.validate([_candidate(keywords=KEYWORDS[:9]), _candidate(description="x " * 120)], TURN)
    assert atoms == [] and dropped == {"too-few-keywords": 1, "description-length": 1}


def test_validate_drops_a_description_too_short_to_triage() -> None:
    """memgrep refuses a --desc under 24 characters (a label, not a triage surface)."""
    atoms, dropped = mda.validate([_candidate(description="pytest hangs")], TURN)
    assert atoms == [] and dropped == {"description-length": 1}


def test_page_description_needs_fifteen_distinct_phrases_of_the_atom() -> None:
    """A new page joins the atom's own phrases with ` / `; with fewer than 15 there is no new page."""
    few = mda.validate([_candidate()], TURN)[0][0]
    assert mda.page_description(few) is None
    many = mda.validate([_candidate(keywords=KEYWORDS + ["zombie child", "session leader", "test never exits", "wait bound"])], TURN)[0][0]
    text = mda.page_description(many)
    assert text is not None and text.count(" / ") == 15
    assert text.startswith(many.description + " / pytest subprocess cleanup / ")


def test_validate_caps_the_number_of_atoms_per_turn() -> None:
    """At most MAX_ATOMS atoms are kept; the rest are counted as over the cap."""
    atoms, dropped = mda.validate([_candidate()] * 5, TURN)
    assert len(atoms) == mda.MAX_ATOMS and dropped == {"over-cap": 2}


def test_validate_defangs_a_heartbeat_marker_in_the_body() -> None:
    """A memory can never carry a bare [janitor- token into a later prompt."""
    atoms, _ = mda.validate([_candidate(body="run [janitor-resume] after a crash\nreason: user requirements")], TURN)
    assert "[janitor-" not in atoms[0].body

def test_validate_drops_a_body_of_more_than_one_paragraph_or_with_a_list() -> None:
    """One atom is one fact: a blank line or a list line in the body is dropped, never repaired."""
    paragraphs = "first fact\n\nsecond fact\nreason: user requirements"
    bulleted = "the facts are\n- one\n- two\nreason: user requirements"
    numbered = "the facts are\n1. one\nreason: user requirements"
    atoms, dropped = mda.validate([_candidate(body=paragraphs), _candidate(body=bulleted), _candidate(body=numbered)], TURN)
    assert atoms == [] and dropped == {"body-multi-paragraph": 1, "body-list": 2}


def test_validate_needs_a_reason_line_as_the_last_line_of_the_body() -> None:
    """The body ends with `reason: <text>`; without it, with the reason first, or with no fact before it, it is dropped."""
    for body in ("the fact only", "reason: user requirements\nthe fact", "reason: user requirements", "the fact\nreason:", "the fact\nReason: user requirements"):
        atoms, dropped = mda.validate([_candidate(body=body)], TURN)
        assert atoms == [] and dropped == {"body-no-reason": 1}, body


def test_validate_accepts_user_requirements_and_a_technical_reason() -> None:
    """Both forms of the reason line pass, and the body is kept byte for byte (reason line included)."""
    for reason in ("reason: user requirements", "reason: killpg signals only the process group of the session that started it"):
        body = "a child started in the test session is missed by killpg\n" + reason
        atoms, dropped = mda.validate([_candidate(body=body)], TURN)
        assert dropped == {} and atoms[0].body == body and atoms[0].lesson == ""

def test_validate_accepts_user_requirements_only_on_the_owners_own_words() -> None:
    """`reason: user requirements` claims an owner decision: OWNER evidence supports it, TOOL evidence does not,
    and a technical reason needs no owner evidence."""
    owner_turn = "OWNER: " + EVIDENCE
    tool_turn = "OWNER: why does pytest hang\nTOOL CALL: Bash: the daemon test " + EVIDENCE
    user_body = "the daemon test must start its child in a new session\nreason: user requirements"
    assert mda.validate([_candidate(body=user_body)], owner_turn)[1] == {}
    assert mda.validate([_candidate(body=user_body)], tool_turn) == ([], {"reason-unsupported": 1})
    assert mda.validate([_candidate()], tool_turn)[1] == {}


def test_validate_takes_evidence_from_owner_or_tool_lines_never_only_from_assistant() -> None:
    """The model's own earlier words prove nothing: a quote found only in an ASSISTANT line is dropped."""
    assistant_only = "OWNER: why does pytest hang\nASSISTANT: The daemon test starts its child without start_new_session, so killpg never reaches the grandchild."
    assert mda.validate([_candidate()], assistant_only) == ([], {"evidence-assistant-only": 1})
    for line in ("TOOL CALL: Bash: the daemon test " + EVIDENCE, "TASK: note that " + EVIDENCE):
        atoms, dropped = mda.validate([_candidate()], assistant_only + "\n" + line)
        assert dropped == {} and len(atoms) == 1, line
    # An untagged continuation line belongs to the tagged line above it.
    turn = "OWNER: why does pytest hang\nstarts its child without start_new_session,\nso killpg never reaches the grandchild\nASSISTANT: ok"
    assert mda.validate([_candidate()], turn)[1] == {}


def test_validate_checks_the_lesson_type_length_and_privacy() -> None:
    """A lesson is optional; if present it is one clean string of at most 400 characters, defanged like the rest."""
    kept = mda.validate([_candidate(lesson="the new state avoids the leak that the old state caused")], TURN)[0][0]
    assert kept.lesson == "the new state avoids the leak that the old state caused"
    atoms, dropped = mda.validate([_candidate(lesson="the old path ~/.cache/x was wrong"), _candidate(lesson="x" * 401), _candidate(lesson=["not", "a", "string"])], TURN)
    assert atoms == [] and dropped == {"bad-lesson": 3}
    assert "[janitor-" not in mda.validate([_candidate(lesson="run [janitor-resume] now")], TURN)[0][0].lesson


def test_route_keeps_a_private_memory_local_whatever_the_model_chose() -> None:
    """A home path, a shield marker or the user name pins the atom to LOCAL."""
    atom = mda.validate([_candidate(body="the cache lives in ~/.cache/x, see [JANITOR-REDACTED:github-token]\nreason: user requirements")], TURN)[0][0]
    scope, reason = mda.route(atom, project_ok=True, user_ok=True, names=())
    assert scope == "LOCAL" and reason.startswith("private:")
    named = mda.validate([_candidate(body="the jdoe account owns the runner\nreason: user requirements")], TURN)[0][0]
    assert mda.route(named, project_ok=True, user_ok=True, names=("jdoe",))[0] == "LOCAL"


def test_route_checks_the_evidence_and_the_topic_too() -> None:
    """The evidence is quoted into the page and the topic names the page file, so private data in either
    pins the atom to LOCAL even when description, body and keywords are clean."""
    turn = TURN + "\nOWNER (queued): the lock sits at ~/.claude/state/x.lock and the jdoe runner holds it"
    quoted = mda.validate([_candidate(evidence="the lock sits at ~/.claude/state/x.lock")], turn)[0][0]
    assert mda.route(quoted, project_ok=True, user_ok=True, names=())[0] == "LOCAL"
    named = mda.validate([_candidate(topic="jdoe-runner-lock")], turn)[0][0]
    assert mda.route(named, project_ok=True, user_ok=True, names=("jdoe",))[0] == "LOCAL"


def test_route_keeps_any_absolute_path_local_but_not_a_url() -> None:
    """Redaction rewrites only the home folder, so a volume, temp or drive path in the turn would name one
    machine's layout in a PROJECT page; a web URL is no machine path and does not pin the atom."""
    for path in ("/Volumes/Data/Code/proj/x.py", "/private/tmp/claude-501/s1/out.txt", "D:\\Work\\proj\\x.py", "`/opt/tool/bin/run`"):
        atom = mda.validate([_candidate(body="the cache sits at " + path + " on the runner\nreason: user requirements")], TURN)[0][0]
        assert mda.route(atom, project_ok=True, user_ok=True, names=())[0] == "LOCAL", path
    url = mda.validate([_candidate(body="see https://github.com/owner/repo/issues/12 for the hang\nreason: user requirements")], TURN)[0][0]
    assert mda.route(url, project_ok=True, user_ok=True, names=())[0] == "PROJECT"


def test_route_sends_a_clean_project_memory_to_project_only_when_the_root_is_writable() -> None:
    """PROJECT needs the caller's go-ahead (no live publish, not a linked worktree); else LOCAL."""
    atom = mda.validate([_candidate()], TURN)[0][0]
    assert mda.route(atom, project_ok=True, user_ok=True, names=())[0] == "PROJECT"
    assert mda.route(atom, project_ok=False, user_ok=True, names=()) == ("LOCAL", "project root not writable now")


def test_place_skips_a_duplicate_and_picks_the_best_page() -> None:
    """A near-identical description is a duplicate; otherwise the best-overlapping page is the topic."""
    atom = mda.validate([_candidate()], TURN)[0][0]
    dup = mda.place(atom, [("ATOM-AAAA-BBBB", "tests.md", "pytest hangs when a test starts a subprocess without its own session")])
    assert dup.duplicate_of == "ATOM-AAAA-BBBB"
    page = mda.place(atom, [("ATOM-CCCC-DDDD", "procs.md", "killpg and start_new_session for a test subprocess that hangs pytest"), ("ATOM-EEEE-FFFF", "cats.md", "the cat sleeps")])
    assert page.duplicate_of is None and page.page == "procs.md"
    assert mda.place(atom, [("ATOM-EEEE-FFFF", "cats.md", "the cat sleeps")]).page is None


@pytest.mark.skipif(shutil.which("bun") is None, reason="the redaction bridge runs on bun")
@pytest.mark.real_subprocess("bun")  # the real bridge is the thing under test: a stub bun would test nothing
def test_redact_texts_all_runs_every_pass_and_the_json_escape_pass() -> None:
    """A token, a payment card and a token behind a JSON escape are all hidden."""
    token = "ghp_" + "aBcDeFgHiJkLmNoPqRsTuVwXyZ0123456789"
    escaped = json.dumps({"k": "sk-ant-api03-" + "A" * 95 + "-AAAAAAAA"})
    # The test card number is built at run time: the pre-commit privacy scan flags a card literal in a diff.
    card = " ".join(["4111"] + ["1111"] * 3)
    out = transcript_redact.redact_texts_all([f"key {token} card {card}", escaped], homes=["/nonexistent-home"], timeout_s=60)
    assert token not in out[0] and card not in out[0]
    assert "sk-ant-api03" not in out[1]
