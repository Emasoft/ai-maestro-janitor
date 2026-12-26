"""spawn-watch (TRDD-JA7BSWQK): who caused a process start, what counts as a storm, and who is told."""

from __future__ import annotations

import collections
import hashlib
import itertools
import json
import os
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts" / "lib"))

import spawn_watch as sw  # noqa: E402

CACHE = "/home/user/.claude/plugins/cache"
CLAUDE = ["claude", "--resume"]
SNAPSHOT = "source /home/user/.claude/shell-snapshots/snapshot-zsh-1.sh && eval 'uv run pytest'"
SECRET = "".join(("Open", "Sesame", "42"))  # made up, and built from parts
NOW = 1_800_000_000.0


def chain(*argvs: list[str], top_ppid: int = 1) -> list[sw.Proc]:
    """The started process first, its oldest known ancestor last."""
    last = len(argvs) - 1
    return [sw.Proc(100 + i, top_ppid if i == last else 101 + i, "x", argv) for i, argv in enumerate(argvs)]


def who(*argvs: list[str], **kw: Any) -> str:
    found = sw.attribute(chain(*argvs), cwd=lambda _pid: "/home/user/proj", **kw)
    return found.key if found else ""


# ---------- attribution


def test_a_plugin_script_is_named_with_its_version() -> None:
    hook = ["/bin/sh", f"{CACHE}/mkt.test/plug/1.0.5/hooks/x.sh"]
    found = sw.attribute(chain(["git", "log"], hook, CLAUDE))
    assert found is not None
    assert (found.key, found.version) == ("plugin:plug@mkt.test", "1.0.5")


def test_a_plugin_path_that_is_only_an_argument_accuses_nobody() -> None:
    assert not who(["cat"], ["grep", "x", f"{CACHE}/mkt.test/plug/1.0/a.js"], CLAUDE).startswith("plugin:")


def test_a_herdr_mod_is_named_through_the_shell_that_runs_it() -> None:
    line = ["sh", "-c", "sh /home/user/.config/herdr-app/mods/over9k/status.sh"]
    assert who(["date"], line, CLAUDE) == "mod:over9k"


def test_the_outermost_script_is_the_culprit() -> None:
    inner = ["bash", f"{CACHE}/mkt.test/plug/1.0/a.sh"]
    assert who(["date"], inner, ["bash", "/opt/tools/loop.sh"]) == "script:/opt/tools/loop.sh"


def test_a_session_test_run_belongs_to_its_project() -> None:
    run = [["git", "status"], ["python3", "/x/pytest.py"], ["/bin/zsh", "-c", "-l", SNAPSHOT], CLAUDE]
    assert who(*run) == "session:/home/user/proj"


def test_the_builtin_grep_of_claude_is_not_a_session() -> None:
    assert not sw.is_claude(["ugrep", "-G"])
    assert not sw.is_claude(["claude", "plugin", "update"])
    assert sw.is_claude(CLAUDE)


def test_the_janitor_itself() -> None:
    staged = ["Python", "/home/user/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/scripts/daemon.py"]
    assert who(["git"], staged) == "plugin:ai-maestro-janitor"
    assert who(["git"], ["bash", f"{CACHE}/ai-maestro-plugins/ai-maestro-janitor/3.1.0/h.sh"], CLAUDE) == "plugin:ai-maestro-janitor"
    assert who(["git"], ["python3", "-m", "pytest"], own_pid=101) == "plugin:ai-maestro-janitor"


def test_a_broken_chain_or_a_lone_orphan_is_not_attributed() -> None:
    assert sw.attribute(chain(["git"], ["bash", "/opt/a.sh"], top_ppid=77)) is None
    assert who(["git", "log"]) == ""


def test_an_inline_command_is_found_in_the_one_plugin_that_holds_it(tmp_path: Path) -> None:
    text = 'for r in $(git for-each-ref --format="%(refname)"); do git show-ref --verify "$r"; done'
    one, two = (tmp_path / "plugins/cache/mkt.test" / n / "1.0" for n in ("one", "two"))
    for root in (one, two):
        root.mkdir(parents=True)
        (root / "a.js").write_text("nothing here")
    (one / "a.js").write_text(f"run(`{text}`)")
    found = sw.find_inline_owner((text,), [one, two])
    assert found is not None and found.key == "plugin:one@mkt.test"
    assert sw.find_inline_owner((text,), [one, two], max_files=1) is None, "a cut search proves nothing"
    assert sw.find_inline_owner((text,), [one, two], max_bytes=5) is None, "a cut search proves nothing"
    (two / "a.js").write_text(f"run(`{text}`)")
    assert sw.find_inline_owner((text,), [one, two]) is None, "two holders: no accusation"


def test_only_an_inline_command_over_the_limit_is_searched(monkeypatch: pytest.MonkeyPatch) -> None:
    searched: list[tuple[str, ...]] = []
    monkeypatch.setattr(sw, "installed_roots", list)

    def search(text: tuple[str, ...], _roots: object, **_kw: object) -> tuple[sw.Culprit, bool]:
        searched.append(text)
        return sw.Culprit("plugin", "p@m", "plugin p", version="2"), True

    monkeypatch.setattr(sw, "_search_inline_owner", search)
    loud, quiet = (sw.Culprit("inline", n, "x", text=(n,)) for n in ("loud", "quiet"))
    known = sw.Culprit("plugin", "p@m", "plugin p", version="2")
    out = sw.name_inline({"a": sw.Tally(loud, 200), "b": sw.Tally(quiet, 10), known.key: sw.Tally(known, 30)}, 20.0)
    assert searched == [("loud",)]
    assert {k: t.count for k, t in out.items()} == {"plugin:p@m": 230, "b": 10}


# ---------- the search budget and its memory


def test_a_search_past_its_deadline_names_nobody_and_is_not_remembered(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    text = "git for-each-ref --format=refname refs/heads"
    root = tmp_path / "plugins/cache/mkt.test/one/1.0"
    root.mkdir(parents=True)
    (root / "a.js").write_text(f"run(`{text}`)")
    assert sw.find_inline_owner((text,), [root], deadline=time.monotonic() - 1) is None
    assert sw.find_inline_owner((text,), [root], deadline=time.monotonic() + 60) is not None
    monkeypatch.setattr(sw, "installed_roots", lambda: [root])
    culprit = sw.Culprit("inline", "d1", "x", text=(text,))
    cache: dict[str, Any] = {}
    monkeypatch.setattr(sw, "SEARCH_BUDGET_S", -1.0)
    assert list(sw.name_inline({"a": sw.Tally(culprit, 200)}, 20.0, cache)) == ["a"]
    assert cache["owners"] == {}
    monkeypatch.setattr(sw, "SEARCH_BUDGET_S", 60.0)
    assert list(sw.name_inline({"a": sw.Tally(culprit, 200)}, 20.0, cache)) == ["plugin:one@mkt.test"]


class Searches:
    """A stand-in search: the command `found` belongs to plugin p, any other to nobody.

    A command named in `costs` takes that many seconds of the fake clock and is cut.
    """

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *names: str) -> None:
        self.texts: list[str] = []
        self.deadlines: set[object] = set()
        self.roots = [Path("/plugins/a")]
        self.names = names
        self.costs: dict[str, float] = {}
        self.clock = 0.0
        self.cache: dict[str, Any] = {}
        monkeypatch.setattr(sw, "installed_roots", lambda: self.roots)
        monkeypatch.setattr(sw, "_search_inline_owner", self.search)

    def search(self, text: tuple[str, ...], _roots: object, **kw: object) -> tuple[sw.Culprit | None, bool]:
        self.texts.append(text[0])
        self.deadlines.add(kw["deadline"])
        self.clock += self.costs.get(text[0], 0.0)
        owner = sw.Culprit("plugin", "p@m", "plugin p", version="2", text=text[:1]) if text[0] == "found" else None
        return owner, text[0] not in self.costs

    def beat(self) -> dict[str, tuple[int, str]]:
        tallies = {f"inline:{n}": sw.Tally(sw.Culprit("inline", n, "x", text=(n,)), 200) for n in self.names}
        out = sw.name_inline(tallies, 20.0, self.cache)
        return {k: (t.count, t.culprit.version) for k, t in out.items()}


def slow(monkeypatch: pytest.MonkeyPatch, **costs: float) -> Searches:
    searches = Searches(monkeypatch, *costs)
    searches.costs = costs
    clock = types.SimpleNamespace(monotonic=lambda: searches.clock, time=lambda: searches.clock)
    monkeypatch.setattr(sw, "time", clock)
    return searches


def test_a_remembered_answer_is_not_searched_again(monkeypatch: pytest.MonkeyPatch) -> None:
    searches = Searches(monkeypatch, "found", "nobody")
    first = searches.beat()
    assert searches.beat() == first == {"plugin:p@m": (200, "2"), "inline:nobody": (200, "")}
    assert searches.texts == ["found", "nobody"]
    proof = [len("found"), hashlib.sha256(b"found").hexdigest()]
    nobody = f"nobody {hashlib.sha256(b'').hexdigest()}"  # too short a command to hold a searched piece
    assert searches.cache["owners"] == {"found": ["p@m", "plugin p", "2", "plugin", proof], nobody: None}


def test_a_remembered_owner_is_not_lent_to_another_command_with_the_same_identity(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Quoted text takes no part in a command's identity, so the proving piece has to be in it too (TRDD-JA7BSWQK)."""
    first, second = (f'run-it "{word}"' for word in ("collect-the-branch-refs-of-one", "collect-the-nightly-report-of-two"))
    root = tmp_path / "plugins/cache/mkt.test/one/1.0"
    root.mkdir(parents=True)
    (root / "a.js").write_text(f"run(`{first}`)")
    monkeypatch.setattr(sw, "installed_roots", lambda: [root])
    assert sw._inline(["sh", "-c", first], first).name == sw._inline(["sh", "-c", second], second).name
    cache: dict[str, Any] = {}

    def beat(text: str) -> list[str]:
        culprit = sw._inline(["sh", "-c", text], text)
        return list(sw.name_inline({culprit.key: sw.Tally(culprit, 200)}, 20.0, cache))

    assert beat(first) == ["plugin:one@mkt.test"]
    assert beat(first) == ["plugin:one@mkt.test"]
    assert [len(answer) for answer in cache["owners"].values()] == [5], "the proving piece is remembered with the owner"
    assert "collect-the" not in json.dumps(cache), "the state file holds the proving piece as a hash only"
    assert beat(second) == [sw._inline(["sh", "-c", second], second).key]
    assert beat(first) == ["plugin:one@mkt.test"], "a nobody answer for another command never replaces the owner"
    cache.clear()
    assert beat(second) == [sw._inline(["sh", "-c", second], second).key]
    assert beat(first) == ["plugin:one@mkt.test"], "a nobody answer counts only for its own command"


def test_all_commands_of_one_beat_share_one_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    searches = Searches(monkeypatch, "found", "nobody")
    searches.beat()
    assert len(searches.deadlines) == 1


def test_two_slow_commands_are_both_tried_within_two_beats(monkeypatch: pytest.MonkeyPatch) -> None:
    searches = slow(monkeypatch, first=15.0, second=15.0)
    for _ in range(3):
        searches.beat()
    assert searches.texts == ["first", "second", "first"]


def test_a_command_that_got_only_the_rest_of_the_budget_goes_first_next(monkeypatch: pytest.MonkeyPatch) -> None:
    searches = slow(monkeypatch, first=14.0, second=14.0)
    for _ in range(2):
        searches.beat()
    assert searches.texts == ["first", "second", "second", "first"]


def test_a_command_that_changes_at_every_beat_does_not_starve_another(monkeypatch: pytest.MonkeyPatch) -> None:
    """Its new numbers make a "nobody" answer useless, so it is searched at every beat, each time with the whole budget."""
    searches = slow(monkeypatch)

    def search(text: tuple[str, ...], _roots: object, **_kw: object) -> tuple[None, bool]:
        searches.texts.append(text[0].split()[0])
        searches.clock += 15.0
        return None, True

    monkeypatch.setattr(sw, "_search_inline_owner", search)
    for beat in range(2):
        texts = {"changing": f"changing report number {beat} of the nightly run", "second": "second"}
        sw.name_inline({n: sw.Tally(sw.Culprit("inline", n, "x", text=(t,)), 200) for n, t in texts.items()}, 20.0, searches.cache)
    assert searches.texts == ["changing", "second"]


def test_a_finished_search_is_no_longer_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    searches = slow(monkeypatch, first=15.0)
    searches.beat()
    assert list(searches.cache["tried"]) == ["first"]
    searches.costs = {}
    searches.beat()
    assert searches.cache["tried"] == {}


def test_a_changed_plugin_list_empties_the_memory(monkeypatch: pytest.MonkeyPatch) -> None:
    searches = Searches(monkeypatch, "nobody")
    searches.beat()
    searches.roots = [Path("/plugins/a"), Path("/plugins/b")]
    searches.beat()
    assert searches.texts == ["nobody", "nobody"]


def test_the_memory_keeps_at_most_200_owners(monkeypatch: pytest.MonkeyPatch) -> None:
    searches = Searches(monkeypatch, *(f"c{i}" for i in range(201)))
    searches.beat()
    assert len(searches.cache["owners"]) == 200
    kept = {key.split()[0] for key in searches.cache["owners"]}  # a "nobody" key also names the searched pieces
    assert "c0" not in kept and "c200" in kept


def test_the_memory_keeps_at_most_200_waiting_searches(monkeypatch: pytest.MonkeyPatch) -> None:
    searches = slow(monkeypatch, **{f"c{i}": 0.0 for i in range(201)})
    searches.beat()
    assert len(searches.cache["tried"]) == 200


def test_the_state_file_keeps_the_memory_and_no_command_text(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    command = f"API_KEY={SECRET} run the long nightly export"
    argv = ["sh", "-c", command]
    table = {7: sw.Proc(7, 1, "claude", CLAUDE), **{9 + i: sw.Proc(9 + i, 7, "x", argv) for i in range(200)}}
    sample = sw.Sample(table, [p for p in table.values() if p.pid > 8], 0, 20.0, 0.1, 1)
    searches = Searches(monkeypatch)
    monkeypatch.setattr(sw, "source", lambda: types.SimpleNamespace(cwd=lambda _pid: ""))
    monkeypatch.setattr(sw, "take_sample", lambda *_a: sample)
    monkeypatch.setattr(sw.gs, "global_state_dir", lambda: tmp_path)
    monkeypatch.setattr(sw.state, "log_line", lambda *_a: None)
    monkeypatch.setattr(sw, "tell", lambda *_a, **_k: "sent")
    monkeypatch.delenv(sw.ENABLED_OPTION, raising=False)
    sw.run_once()
    sw.run_once()
    written = (tmp_path / sw.STATE_NAME).read_text()
    saved = json.loads(written)
    assert list(saved["inline_owners"]["owners"].values()) == [None]
    assert len(searches.texts) == 1, "the second run reads the memory from the file"
    assert saved["notices"], "the storm history is still there"
    assert SECRET not in written and "nightly export" not in written


# ---------- storms


def samples(key: str, *rates: float, gap: float = 900) -> list[dict[str, Any]]:
    return [{"ts": NOW + i * gap, "rates": {key: r}} for i, r in enumerate(rates)]


@pytest.mark.parametrize(
    ("key", "rates", "storm"),
    [
        ("plugin:p@m", (8.0, 8.0), True),
        ("plugin:p@m", (8.0, 7.9), False),
        ("plugin:p@m", (7.9, 8.0), False),
        ("plugin:p@m", (90.0,), False),
        ("session:/p", (40.0, 40.0, 40.0), True),
        ("session:/p", (40.0, 40.0), False),
        ("session:/p", (40.0, 39.9, 40.0), False),
    ],
)
def test_limits_and_samples_in_a_row(key: str, rates: tuple[float, ...], storm: bool) -> None:
    assert sw.is_storm(samples(key, *rates), key) is storm


def test_samples_far_apart_are_not_in_a_row() -> None:
    assert not sw.is_storm(samples("plugin:p@m", 50.0, 50.0, gap=86400), "plugin:p@m")


# ---------- notices


class Beats:
    """Feeds one sample after another to `judge` and keeps what was sent."""

    def __init__(self) -> None:
        self.saved: dict[str, Any] = {}
        self.sent: list[tuple[str, str]] = []

    def beat(self, now: float, rate: float, version: str = "1.0") -> None:
        culprit = sw.Culprit("plugin", "p@m", "plugin p")
        entry = sw.Tally(culprit, int(rate * 20), collections.Counter([version]), collections.Counter(["git log"]))
        sample = sw.Sample({}, [], int(rate * 20), 20.0, 0.1, 1)

        def send(c: sw.Culprit, _message: str, *, again: str = "") -> str:
            self.sent.append((c.version, again[:6]))
            return "sent"

        state = sw.judge(self.saved, {culprit.key: entry}, sample, now, send, lambda _line: None)
        self.saved = json.loads(json.dumps(state))  # as it comes back from the state file


def test_one_notice_per_culprit_and_version_in_seven_days() -> None:
    b = Beats()
    for i in range(6 * 96):  # six days of the same storm
        b.beat(NOW + i * 900, 20)
    assert b.sent == [("1.0", "")]
    b.beat(NOW + 6 * 86400, 20, version="1.1")
    assert b.sent == [("1.0", ""), ("1.1", "")]
    for i in range(6 * 96 + 1, 8 * 96):
        b.beat(NOW + i * 900, 20)
    assert b.sent == [("1.0", ""), ("1.1", ""), ("1.0", "")]


def test_a_storm_back_after_a_day_is_new_and_sooner_is_not() -> None:
    b = Beats()
    for now, rate in ((0, 20), (900, 20), (1800, 1), (9000, 20), (9900, 20)):
        b.beat(NOW + now, rate)
    assert b.sent == [("1.0", "")]
    b.beat(NOW + 10_800, 1)
    b.beat(NOW + 10_800 + 86_400, 20)
    b.beat(NOW + 11_700 + 86_400, 20)
    assert b.sent == [("1.0", ""), ("1.0", "/again")]


# ---------- the text


@pytest.mark.parametrize(
    "argv",
    [
        ["curl", "-H", f"Authorization: {SECRET}", f"--token={SECRET}", f"-p{SECRET}"],
        ["mytool", SECRET],
        ["git", SECRET],
        ["sh", "-c", f"API_KEY={SECRET} run"],
        ["python3", "-c", f"login('{SECRET}')"],
        [f"/opt/{SECRET}/bin/tool", "--key", SECRET],
        ["node", f"/opt/{SECRET}/a.js", SECRET],
    ],
)
def test_no_argument_value_reaches_the_text_or_the_state(argv: list[str]) -> None:
    table = {7: sw.Proc(7, 1, "claude", CLAUDE), **{9 + i: sw.Proc(9 + i, 7, "x", argv) for i in range(200)}}
    sample = sw.Sample(table, [p for p in table.values() if p.pid > 8], 0, 20.0, 0.1, 1)
    tallies = sw.tally(sample, lambda _pid: "")
    lines: list[str] = []
    saved: dict[str, Any] = {}
    for i in range(2):
        saved = sw.judge(saved, tallies, sample, NOW + i * 900, lambda *_a, **_k: "sent", lines.append)
    assert len(lines) == 1, "the storm must be told, or this test proves nothing"
    if argv[0] != "node":  # a script's path is its identity: allowed in the local state file, not in the text
        assert SECRET not in json.dumps(saved)
    assert SECRET not in lines[0]


def test_the_text_says_who_how_many_what_and_when_within_the_ledger_line() -> None:
    culprit = sw.Culprit("plugin", "p@m", "plugin some-plugin", version="1.0.5")
    text = sw.notice_text(culprit, 52.4, 0.3, ["git log --format"], [NOW, NOW + 900])
    stamps = [time.strftime("%H:%M", time.localtime(t)) for t in (NOW, NOW + 900)]
    for part in ("some-plugin 1.0.5", "52 process starts/s", "30%", "git log --format", *stamps):
        assert part in text[:120]


# ---------- who is told


@pytest.fixture
def told(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[tuple[str, dict[str, Any]]]:
    """Every channel replaced; `gh` answers as the login `Emasoft` and is recorded, never run."""
    out: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setattr(sw.findings_ledger, "record", lambda **kw: out.append(("finding", kw)))

    def push(**kw: Any) -> str:
        out.append(("push", kw))
        return "pushed"

    def gh(cmd: list[str], **_kw: Any) -> subprocess.CompletedProcess[str]:
        if cmd[:3] == ["gh", "issue", "create"]:
            out.append(("issue", {"repo": cmd[cmd.index("--repo") + 1], "body": cmd[cmd.index("--body") + 1]}))
        return subprocess.CompletedProcess(cmd, 0, "[]", "")

    monkeypatch.setattr(sw.notify, "push", push)
    monkeypatch.setattr(sw.cross_project_issue, "gh_login", lambda: "Emasoft")
    monkeypatch.setattr(sw.cross_project_issue.state, "run_subprocess", gh)
    return out


def install(tmp_path: Path, repository: object) -> sw.Culprit:
    manifest = tmp_path / "cfg/plugins/cache/mkt.test/plug/1.0/.claude-plugin/plugin.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"name": "plug", "repository": repository}))
    return sw.Culprit("plugin", "plug@mkt.test", "plugin plug", version="1.0")


def test_an_own_plugin_gets_one_issue_and_nothing_else(told: list[Any], tmp_path: Path) -> None:
    sw.tell(install(tmp_path, {"url": "git+https://github.com/Emasoft/plug.git"}), "text")
    assert [(k, v["repo"]) for k, v in told] == [("issue", "Emasoft/plug")]


def test_a_foreign_plugin_never_gets_an_issue(told: list[Any], tmp_path: Path) -> None:
    sw.tell(install(tmp_path, "https://github.com/emasoft-labs/plug"), "text")
    assert [k for k, _ in told] == ["finding", "push"]
    assert told[0][1]["actor"] == "human"


def test_the_repository_comes_from_the_marketplace_when_the_manifest_names_none(tmp_path: Path, told: list[Any]) -> None:
    culprit = install(tmp_path, None)
    market = tmp_path / "market"
    (market / ".claude-plugin").mkdir(parents=True)
    known = {"mkt.test": {"installLocation": str(market), "source": {"source": "github", "repo": "some/market"}}}
    (tmp_path / "cfg/plugins/known_marketplaces.json").write_text(json.dumps(known))
    listing = market / ".claude-plugin/marketplace.json"
    for entry, slug in ((
        {"source": "url", "url": "https://github.com/a/b.git"}, "a/b"), ("./plugins/plug", "some/market")
    ):
        listing.write_text(json.dumps({"plugins": [{"name": "plug", "source": entry}]}))
        assert sw.repo_of(culprit) == slug


def test_the_janitor_gets_a_high_finding_in_its_own_project_only(told: list[Any], tmp_path: Path) -> None:
    """The daemon's own project is whichever one spawned it, so the finding has to name the janitor's (TRDD-JA7BSWQK)."""
    repo, linked = tmp_path / "repo", tmp_path / "linked"
    for root in (repo, linked):
        for sub in (".janitor", ".claude-plugin"):
            (root / sub).mkdir(parents=True)
        (root / ".claude-plugin/plugin.json").write_text(json.dumps({"name": sw.JANITOR}))
    (repo / ".git").mkdir()
    (linked / ".git").write_text("gitdir: elsewhere")  # a linked checkout, listed first: it must be passed over
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg/.claude.json").write_text(json.dumps({"projects": {str(linked): {}, str(repo): {}}}))
    sw.tell(sw.Culprit("plugin", sw.JANITOR, sw.JANITOR, version="3.1.0"), "text")
    assert [(k, v["sev"], v["src"], v["project_dir"]) for k, v in told] == [("finding", "HIGH", "daemon", str(repo))]


def test_the_janitor_finding_is_also_pushed_when_its_project_is_not_known(told: list[Any]) -> None:
    sw.tell(sw.Culprit("plugin", sw.JANITOR, sw.JANITOR, version="3.1.0"), "text")
    assert [k for k, _ in told] == ["finding", "push"]
    assert told[0][1]["project_dir"] is None


def test_a_session_gets_a_finding_in_its_own_project(told: list[Any], tmp_path: Path) -> None:
    (tmp_path / "proj/.janitor").mkdir(parents=True)
    (tmp_path / "proj/sub").mkdir()
    sw.tell(sw._session(str(tmp_path / "proj/sub")), "text")
    assert [(k, Path(v["project_dir"]).name) for k, v in told] == [("finding", "proj")]


def test_a_system_script_gives_one_finding_and_one_push(told: list[Any]) -> None:
    sw.tell(sw.Culprit("script", "/opt/a.sh", "script a.sh"), "text")
    assert [k for k, _ in told] == ["finding", "push"]


# ---------- a script inside a project


def script_tallies(*folders: str, script: str, runs: int = 1) -> tuple[sw.Sample, dict[str, sw.Tally]]:
    """One `bash <script>` per folder (one with no folder when none is given), each starting `runs` processes."""
    table: dict[int, sw.Proc] = {}
    where = {7 + i: folder for i, folder in enumerate(folders or ("",))}
    for shell in where:
        table[shell] = sw.Proc(shell, 1, "x", ["bash", script])
        table.update({1000 * shell + i: sw.Proc(1000 * shell + i, shell, "x", ["date"]) for i in range(runs)})
    sample = sw.Sample(table, [p for p in table.values() if p.pid >= 1000], 0, 20.0, 0.1, 1)
    return sample, sw.tally(sample, lambda pid: where.get(pid, ""))


def addressed(script: str, *folders: str) -> set[tuple[str, str]]:
    """(key, project folder) of every culprit."""
    return {(k, t.culprit.folder) for k, t in script_tallies(*folders, script=script)[1].items()}


def project(tmp_path: Path, *marks: str) -> Path:
    root = (tmp_path / "proj").resolve()
    for mark in marks:
        (root / mark).mkdir(parents=True)
    return root


def storm(script: str) -> None:
    """Two samples in a row at 8 starts/s, told through the real `tell`."""
    sample, tallies = script_tallies(script=script, runs=160)
    saved: dict[str, Any] = {}
    for i in range(2):
        saved = sw.judge(saved, tallies, sample, NOW + i * 900, sw.tell, lambda _line: None)


@pytest.mark.parametrize(("git_is_a_file", "beat_age", "told_how"), [
    (False, 60, ["finding"]),
    (True, 60, ["finding"]),
    (False, 2 * 3600, ["finding", "push"]),
    (False, None, ["finding", "push"]),
])
def test_a_storm_of_a_project_script_is_told_in_its_project_and_pushed_after_an_hour_without_heartbeat(
    told: list[Any], tmp_path: Path, git_is_a_file: bool, beat_age: int | None, told_how: list[str]
) -> None:
    root = project(tmp_path, ".janitor/logs", "tools")
    if git_is_a_file:
        (root / ".git").write_text("gitdir: x")
    else:
        (root / ".git").mkdir()
    if beat_age is not None:
        beats = root / ".janitor/logs/heartbeat-fires.log"
        beats.write_text("fire")
        then = time.time() - beat_age
        os.utime(beats, (then, then))
    storm(str(root / "tools/loop.sh"))
    assert [k for k, _ in told] == told_how
    finding = told[0][1]
    assert (finding["sev"], finding["code"], finding["src"], finding["project_dir"]) == (
        "HIGH", sw.CODE_OTHER, "spawn-watch", str(root)
    )


def test_a_janitor_folder_without_git_is_not_a_project(told: list[Any], tmp_path: Path) -> None:
    storm(str(project(tmp_path, ".janitor") / "loop.sh"))
    assert [k for k, _ in told] == ["finding", "push"]
    assert "project_dir" not in told[0][1], "the finding stays with the watcher, for the owner"


def test_a_relative_script_path_uses_the_folder_of_its_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = project(tmp_path, ".janitor", ".git")
    assert addressed("tools/loop.sh", str(root)) == {(f"script:{root}/tools/loop.sh", str(root))}
    monkeypatch.chdir(root)  # the watcher own folder must not stand in for an unknown one
    assert addressed("tools/loop.sh") == {("script:tools/loop.sh", "")}


def test_the_same_relative_path_in_two_projects_stays_two_culprits(tmp_path: Path) -> None:
    one, two = (project(tmp_path / name, ".janitor", ".git") for name in ("one", "two"))
    assert {folder for _, folder in addressed("tools/loop.sh", str(one), str(two))} == {str(one), str(two)}


def test_a_project_folder_is_looked_up_once_per_tally(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = project(tmp_path, ".janitor", ".git")
    asked: list[str] = []
    real = sw.fleet_scan.find_janitor_root
    def find(where: str) -> str | None:
        asked.append(where)
        return real(where)

    monkeypatch.setattr(sw.fleet_scan, "find_janitor_root", find)
    script_tallies(script=str(root / "loop.sh"), runs=5)
    assert asked == [str(root)]


# ---------- sampler and chore


@pytest.mark.skipif(sw.source() is None, reason="no process list on this platform")
def test_the_sampler_sees_real_short_lived_children(tmp_path: Path) -> None:
    script = tmp_path / "burst.sh"
    script.write_text("sleep 0.5\n")
    # macOS hides the environment of its own programs (/bin/sh), so the environment check needs another one.
    python = tmp_path / "burst.py"
    python.write_text("import time; time.sleep(0.5)\n")
    src = sw.source()
    assert src is not None
    children: list[subprocess.Popen[bytes]] = []

    polling = threading.Event()  # set by the first poll: a child started before it belongs to the opening snapshot

    def start() -> None:
        polling.wait(5)
        env = {"PATH": "/bin:/usr/bin", "KEY": SECRET}
        for _ in range(4):
            children.append(subprocess.Popen(["/bin/sh", str(script)], env=env))
        children.append(subprocess.Popen([sys.executable, str(python)], env=env))

    starter = threading.Thread(target=start)
    starter.start()

    def on_poll() -> bool:
        polling.set()
        return False

    sample = sw.take_sample(src, 5.0, on_poll)
    starter.join()
    for child in children:
        child.wait()
    assert sample is not None
    seen = {p.pid: p for p in sample.started}
    assert {c.pid for c in children} <= set(seen)
    for child, path in zip(children, [script] * 4 + [python], strict=True):
        proc = seen[child.pid]
        assert sw.script_or_text(proc.argv) == (str(path), "")
        assert not any(SECRET in a for a in proc.argv), "the environment is not part of the arguments"
        assert proc.ppid == sw.os.getpid()
    assert any(p.ppid in seen and sw._program(p.argv) == "sleep" for p in sample.started)


class Fleeting:
    """A process list in which pid 50 has already ended when it is read, and pid 60 shows its real arguments late."""

    def __init__(self) -> None:
        self.calls = self.looks = 0

    def pids(self) -> set[int]:
        self.calls += 1
        return {10} if self.calls <= 2 else {10, 50, 60}

    def read(self, pid: int) -> sw.Proc | None:
        return None if pid == 50 else sw.Proc(pid, 1 if pid == 10 else 10, "x", ["sh"])

    def argv(self, pid: int) -> list[str]:
        self.looks += 1  # still the parent's, then none during exec, then its own
        return (["sh"], [], ["bash", "/opt/a.sh"])[min(self.looks, 3) - 1]

    def cwd(self, pid: int) -> str:
        return ""


def test_an_unreadable_start_is_counted_and_late_arguments_are_read_again(monkeypatch: pytest.MonkeyPatch) -> None:
    ticks = itertools.count(0.0, 0.01)  # a clock of its own: on a busy host few polls fit in a real second
    clock = types.SimpleNamespace(monotonic=lambda: next(ticks), thread_time=lambda: 0.0, sleep=lambda _s: None)
    monkeypatch.setattr(sw, "time", clock)
    sample = sw.take_sample(Fleeting(), 0.2)  # type: ignore[arg-type]
    assert sample is not None
    assert (sample.unread, [p.pid for p in sample.started]) == (1, [60])
    assert sample.started[0].argv == ["bash", "/opt/a.sh"]


def test_a_stop_ends_the_sample_at_once() -> None:
    assert sw.take_sample(Fleeting(), 0.3, lambda: True) is None  # type: ignore[arg-type]


def test_the_chore_does_nothing_when_off_or_on_another_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_a: object, **_k: object) -> None:
        raise AssertionError("sampled")

    monkeypatch.setattr(sw, "take_sample", fail)
    monkeypatch.setattr(sw, "source", lambda: None)
    sw.run_once()
    monkeypatch.setattr(sw, "source", Fleeting)
    monkeypatch.setenv(sw.ENABLED_OPTION, "false")
    sw.run_once()
    monkeypatch.setenv(sw.ENABLED_OPTION, "true")
    with pytest.raises(AssertionError, match="sampled"):
        sw.run_once()
