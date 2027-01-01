#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""ledger-to-card — a finding that keeps recurring in the findings ledger becomes a ticket or a proposal TRDD.

TRDD-IP23RNLY R2 (PRRD G34.1, owner order 2026-11-19: "every issue must become either a janitor ticket
or a TRDD; the janitor must ensure that, enforce that, nudge that"). The quiet heartbeat records every
advisory in the ledger and prints none of it, so a condition can recur for days with nobody owning it.
This detector reads the ledger (read-only: `findings_ledger.entries` never touches the owner cursor),
groups it by (code, src), and for every group that REPEATS and has no card, raises ONE card through
`issue_catalog.raise_issue`, which alone decides domain, agent and template:

    LEDGER-001  the janitor own machinery   → HARNESS ticket, auto-dispatched (janitor-repair-agent)
    LEDGER-002  the user repo or board      → PROJECT proposal TRDD, the printed command approves it
    LEDGER-003  usually a human action      → HARNESS ticket too: one agent looks and closes it with a verdict
                                              (TRDD-JM1U649N: no ticket waits for a human)

The ownership group comes from the CODE-OWNED table `_GROUP_BY_SRC` below, keyed on the ledger `src`
(the emitting detector name) and never derived from ledger text, which is attacker-influenceable. An
unknown src is a PROJECT finding: that group needs a human approval, the restrictive side.

Identity is `LEDGER:<code>:<src>` with NO date: a day-stamped key would open a new card each day while
yesterday one is still unapproved (ADVISORY-STALE-STASH alone has 125 entries in 3 days). Evidence is
`[code, src]` only, so it is stable and a human refusal of the card sticks (propose() suppresses a
re-proposal while evidence is unchanged). NOT an advisory detector: its lines must reach the agent.
"""

from __future__ import annotations

import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import findings_ledger  # noqa: E402
import issue_catalog  # noqa: E402
import state  # noqa: E402
import ticket_proposal  # noqa: E402
import tickets  # noqa: E402
import trdd_common  # noqa: E402

NAME = "ledger-to-card"

# Ownership groups → the catalog code that files them. Domain and agent come from the code, never from here.
JANITOR, PROJECT, HUMAN = "janitor", "project", "human"
_CODE_BY_GROUP = {JANITOR: "LEDGER-001", PROJECT: "LEDGER-002", HUMAN: "LEDGER-003"}
ERROR_CODE = "LEDGER-004"
# The codes this detector itself writes into the ledger (raise_issue logs ref=T-/TRDD- at birth and an
# error row is recorded on failure). Counting them would make the detector card its own cards.
OWN_CODES = frozenset({*_CODE_BY_GROUP.values(), ERROR_CODE})

# src values MEASURED in the real ledger 2026-11-19. Code-owned: a finding cannot pick its own group.
# orphaned-resume-flag and trashcan-purge added 2026-11-27 (TRDD-JM1U649N): both are janitor machinery but were
# missing, so they fell to the PROJECT default; orphaned-resume-flag had already filed proposal QW88BOOG that way.
_GROUP_BY_SRC = {
    **dict.fromkeys(
        ("memory-librarian", "reports-purge", "subagent-report", "wikimem-syntax", "daemon", "hook-timeout-scan",
         "janitor:autorecall", "jev-compaction", "orphaned-memory-maint",
         "orphaned-resume-flag", "trashcan-purge", "bloodwork-disk", "second-autocommit"),
        JANITOR,
    ),
    **dict.fromkeys(
        ("dirty-tree", "gh-reply-watch", "github-issues-watch", "memorize-nudge", "project-map-drift", "repo-state",
         "report-to-trdd-drift", "stale-stash", "trdd-drift", "trdd-reminder", "trdd-cross-card-blindspot",
         "trdd-state-reconciliation"),
        PROJECT,
    ),
    # bloodwork-disk (janitor#463) is JANITOR above: its report lines never enter the ledger (it is not advisory), so
    # its only rows are the dispatcher DETECTOR-FAIL and DETECTOR-RECOVERED, which are a repair matter.
    **dict.fromkeys(("iterm-automation-alarm", "background-worker-progress"), HUMAN),
}

# A group REPEATS at this many counted entries, or at two entries this far apart (one fire is often a
# transient; the same finding an hour later is a condition).
REPEAT_COUNT = 3
REPEAT_SPAN_S = 3600
# New PROJECT-domain proposals are card files; since janitor#376 they are filed in the gitignored LOCAL design root
# (`.claude/local/design/proposals/`), never the tracked design/proposals/, so a first run over a full ledger must
# not author a dozen of them. Over-cap groups are reported, never dropped silently.
MAX_PROPOSALS_PER_DAY = 3
LAST_MSGS = 5

# WHY (janitor#379): the repeat rule counted EVERY ledger row above the floor, so two rows 24 days old (and a
# condition long gone: RESUME-ORPHANED) still met REPEAT_COUNT and opened a LEDGER-001 repair ticket. Only rows
# this recent count toward a repeat; a group with no row inside the window is not carded.
REPEAT_WINDOW_SECS = 7 * 86400

# WHY (janitor#379): legacy FLEET-DECLINE-STALL rows were written before the ledger `actor` field existed, so the
# per-row actor test in `_candidates` missed them and they were carded LEDGER-001 (a repair agent: 37 tool calls,
# ~177k tokens, closed `failed`) for a remedy that is a human action at a stalled pane. These are the codes whose
# writers always set actor="human" (measured 2026-11-29 under scripts/): FLEET-DECLINE-STALL (daemon.py `_decline`),
# ITERM-AUTOMATION-TCC (dispatch.py `_phase_iterm_automation_alarm`), REPO-OUTSIDE-PUBLISH and REPO-RELEASE-GAP
# (detectors/repo-state.py). Code-owned, never derived from ledger text.
# WHY (janitor#404): FLEET-AWAITING-DISMISS (daemon.py, the unattended ESC at a pending human prompt) is added: its
# remedy is "review what was asked", only the owner can act, yet it was carded LEDGER-001 (a repair agent). Its writer
# now also sets actor="human"; the code entry covers rows already in the ledger without an actor.
_HUMAN_ONLY_CODES = frozenset({"FLEET-DECLINE-STALL", "FLEET-AWAITING-DISMISS", "ITERM-AUTOMATION-TCC", "REPO-OUTSIDE-PUBLISH", "REPO-RELEASE-GAP"})

# WHY (janitor#423): an open issue or a new comment on the project tracker is the main agent work, so no card or
# ticket may send a repair agent at it; github-issues-watch prints its own numbers-only line instead. Code to src,
# because the retraction below needs both to rebuild a card key. Codes as the ledger stores them (cut to 24).
# Keyed on the code, not the src, so a DETECTOR-FAIL row of the watch is still carded.
# WHY gh-reply-watch is NOT here: the quiet filter drops all it prints, so its card is the only thing that tells
# anybody about a reply. Add it only together with a line of its own that quiet mode keeps.
_MAIN_AGENT_CODES = {"ADVISORY-GITHUB-ISSUES-W": "github-issues-watch"}

# WHY (janitor#415): each row of these codes is about one dropped dispatch: an expired claim, or an orphaned record,
# deduped by its id (the legacy one-record slot is re-armed only once a later record is healthy). Two such rows far apart
# are two separate items, not one lasting condition, so the two-fires-an-hour-apart rule does not apply to them: only
# REPEAT_COUNT distinct fires make a recurrence.
# Each row of a STORM-002/3/4 code is about one culprit: two rows far apart are two storms, not one lasting condition.
_ONE_ROW_PER_ITEM_CODES = frozenset({"MEMPASS-STALE-CLAIM", "MEMPASS-ORPHANED", "STORM-002", "STORM-003", "STORM-004"})

# WHY: the watch saw this storm in two samples in a row and writes one row per version in 7 days: one row opens the card.
_FIRST_ROW_CODES = frozenset({"STORM-001"})

_SEV_TO_TICKET = {
    "CRITICAL": "critical",
    "HIGH": "high", "ERROR": "high", "MAJOR": "high",
    "MEDIUM": "medium", "MED": "medium", "WARN": "medium", "WARNING": "medium",
    "LOW": "low", "MINOR": "low",
}
_TRDD_REF_RE = re.compile(r"TRDD-([A-Z0-9]{8})")


@dataclass
class Candidate:
    code: str  # the LEDGER-00N catalog code that files it
    group: str
    ledger_code: str
    src: str
    key: str
    severity: str
    count: int
    first: int
    last: int
    msgs: list[str]
    open_ticket: bool  # an open ticket already carries the key → only bump its seen count


def _iso(ts: int) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(ts))


def _group_of(src: str) -> str:
    return _GROUP_BY_SRC.get(src, PROJECT)


def _known_card_uids() -> set[str]:
    uids: set[str] = set()
    for folder in ("proposals", "tasks", "archived"):
        for _scope, path in trdd_common.trdd_files(folder):
            uid = trdd_common.extract_uid(path.name)
            if uid:
                uids.add(uid.upper())
    return uids


def _written_by_raise_issue(entry: dict, known_uids: set[str]) -> bool:
    """True for a ledger row `raise_issue` itself wrote at a card birth (ref names that card).

    Only CATALOGUED codes: other codes put a subject TRDD or a git tag in `ref` (TRDD-CLOSEABLE names the
    closeable card, REPO-OUTSIDE-PUBLISH a tag), and treating those as a link would mark an untracked
    finding as tracked. The card must still EXIST: a ref to a card that is gone links nothing."""
    if str(entry.get("code", "")) not in issue_catalog.ISSUE_CATALOG:
        return False
    ref = str(entry.get("ref", ""))
    if ref.startswith("T-"):
        return tickets.is_ticket_id(ref) and tickets.load(ref) is not None
    m = _TRDD_REF_RE.fullmatch(ref)
    return m is not None and m.group(1) in known_uids


def _in_window(entry: dict, now: int) -> bool:
    """True when the row has a numeric `ts` no older than REPEAT_WINDOW_SECS (janitor#379). A row with no numeric
    ts is outside the window: it cannot prove a recent recurrence."""
    ts = entry.get("ts")
    if isinstance(ts, bool) or not isinstance(ts, (int, float)):
        return False
    return now - int(ts) <= REPEAT_WINDOW_SECS


def _candidates() -> list[Candidate]:
    now = int(time.time())
    known_uids = _known_card_uids()
    groups: dict[tuple[str, str], list[dict]] = {}
    for e in findings_ledger.entries():
        code, src = str(e.get("code", "")), str(e.get("src", ""))
        sev = str(e.get("sev", "")).strip().upper()
        if not code or not src or sev == "INFO":
            continue
        if code in OWN_CODES or code.startswith("TICKETED-") or code in findings_ledger.NEVER_SURFACE_CODES:
            continue
        if code in tickets.UNFIXABLE_LEDGER_CODES:
            continue  # no agent can fix it, so a ticket would only cost a launch; it stays in the ledger (TRDD-JM1U649N)
        if code in _MAIN_AGENT_CODES:
            continue  # the main agent work, not a repair agent (janitor#423)
        if _written_by_raise_issue(e, known_uids):
            continue
        groups.setdefault((code, src), []).append(e)

    live = {t.dedupe_key: t for t in tickets.load_all() if t.status not in tickets.ARCHIVED}
    archived = tickets.load_archived()
    out: list[Candidate] = []
    for (code, src), rows in groups.items():
        key = f"LEDGER:{code}:{src}"
        canon = tickets._clean(key, 200)
        floor = max((t.updated_at for t in archived if t.dedupe_key == canon), default=0)
        is_open = canon in live
        if not is_open:
            cards = ticket_proposal.cards_for_key(key)
            if any(c.column != "refused" for c in cards):
                continue  # an open proposal: ticket-dispatch already reminds about it hourly
            if any(c.column == "refused" and not c.withdrawn for c in cards):
                continue  # a HUMAN refusal is a settled verdict — never re-filed on new messages
            # A janitor-withdrawn card promised re-proposal; its `updated:` is the closing time.
            floor = max([floor, *(c.updated for c in cards)])
        # WHY (janitor#379): only rows inside REPEAT_WINDOW_SECS count; an old burst is history, not a recurrence.
        counted = sorted((e for e in rows if _in_window(e, now) and int(e["ts"]) > floor), key=lambda e: int(e["ts"]))
        if not counted:
            continue
        first, last = int(counted[0]["ts"]), int(counted[-1]["ts"])
        # WHY (janitor#415): one sweep of a detector (orphaned-memory-maint over a claim backlog) writes one row per
        # item in the SAME second; 12 same-`ts` MEMPASS-STALE-CLAIM rows carded LEDGER-001 as a "recurrence". Rows
        # sharing a `ts` are ONE observation, so the repeat test counts distinct `ts` values. `Candidate.count` stays
        # the row count (card text only). Actionable repeats still card: they have distinct ts (janitor#370).
        distinct_fires = len({int(e["ts"]) for e in counted})
        lasting = code not in _ONE_ROW_PER_ITEM_CODES and distinct_fires >= 2 and last - first >= REPEAT_SPAN_S
        if not is_open and not (code in _FIRST_ROW_CODES or distinct_fires >= REPEAT_COUNT or lasting):
            continue
        # WHY: the src table is coarse (one src, e.g. "daemon", covers findings with different remedies), so the
        # emitting detector can mark one entry human-only (actor="human", janitor#234). Such a group is the owner's
        # to clear, whatever its src maps to, so it gets LEDGER-003's text, which tells the agent to look once and close.
        # janitor#379: a code in _HUMAN_ONLY_CODES is human-only even when its (legacy) rows carry no `actor`.
        human_only = code in _HUMAN_ONLY_CODES or any(e.get("actor") == findings_ledger.HUMAN_ONLY_ACTOR for e in counted)
        group = HUMAN if human_only else _group_of(src)
        top = max((_SEV_TO_TICKET.get(str(e.get("sev", "")).strip().upper(), "medium") for e in counted), key=lambda s: tickets.SEVERITY_RANK[s])
        out.append(Candidate(
            code=_CODE_BY_GROUP[group], group=group, ledger_code=code, src=src, key=key, severity=top,
            count=len(counted), first=first, last=last, msgs=[str(e.get("msg", "")) for e in counted[-LAST_MSGS:]],
            open_ticket=is_open,
        ))
    # Most severe, then most frequent, first: a cap must drop the least important, not the alphabetical tail.
    out.sort(key=lambda c: (-tickets.SEVERITY_RANK[c.severity], -c.count, c.ledger_code, c.src))
    return out


def _proposals_today_file() -> Path:
    return state.state_dir() / f"ledger-to-card-proposals-{time.strftime('%Y-%m-%d')}.txt"


def _prune_old_day_files(today: Path) -> None:
    for p in state.state_dir().glob("ledger-to-card-proposals-*.txt"):
        if p != today:
            p.unlink(missing_ok=True)


def _record_error(c: Candidate, why: str) -> str:
    msg = f"{c.ledger_code} from {c.src} could not be filed: {why}"
    findings_ledger.record(sev="HIGH", code=ERROR_CODE, src=NAME, msg=msg)
    return f"[ledger-to-card] {msg}"


def _raise(c: Candidate, now: int) -> issue_catalog.Raised:
    """File (or dedupe into) the card for `c`. `found` is the only template slot that reaches the card body."""
    found = f"{c.count} ledger entries, first {_iso(c.first)}, last {_iso(c.last)}. Latest: " + " | ".join(c.msgs)
    return issue_catalog.raise_issue(
        c.code,
        where=f"{c.ledger_code} from {c.src}",
        evidence=[c.ledger_code, c.src],
        severity=c.severity,
        dedupe_key=c.key,
        found=found,
        now=now,
        # WHY (janitor#376): every card this detector files is evidence from the machine-local findings ledger, so it
        # goes to the gitignored LOCAL design root. In the tracked design/proposals/ it cites what no other checkout has
        # and, untracked, blocks publish.py clean-tree stage. Only LEDGER-002 (PROJECT domain) writes a proposal card;
        # LEDGER-001 and -003 are HARNESS tickets in the ticket store (no card file), so the argument is inert there.
        design_scope="local",
    )


def _retire_exempt_cards(now: int) -> None:
    """Close what was filed for a code before it stopped filing anything.

    WHY a pass of its own: `_candidates` drops these rows first, so nothing in its loop would ever see the card
    that is already open, and it would stay on the queue (or be approved by the daemon) for good."""
    exempt = tickets.UNFIXABLE_LEDGER_CODES | frozenset(_MAIN_AGENT_CODES)
    prefixes = tuple(f"LEDGER:{code}:" for code in exempt)
    for t in tickets.load_all():
        # OPEN only: closing a ticket an agent is working would pull it from under that agent. If that attempt
        # fails the ticket reopens and a later fire parks it.
        if t.status == tickets.OPEN and t.dedupe_key.startswith(prefixes):
            t.status, t.updated_at = tickets.PARKED, now
            t.resolution = "parked: this ledger code files no ticket any more"
            tickets.save(t)
    for code, src in _MAIN_AGENT_CODES.items():
        # retract takes one card per call. The reason is passed because without one the card would say the
        # finding is gone, which is not known here.
        # Stops on a repeated id: retract returns the id even when a malformed card left it nothing to rewrite, and
        # that card would then be found again for ever.
        done: set[str] = set()
        while (uid := ticket_proposal.retract(f"LEDGER:{code}:{src}", now=now, reason="project issues are the main agent work, no repair agent takes them (janitor#423)")) and uid not in done:
            done.add(uid)


def main() -> int:
    if not tickets.config("TICKETS_ENABLED"):
        return 0
    state.init_state()
    now = int(time.time())
    try:
        _retire_exempt_cards(now)
    except OSError as exc:  # a card or ticket that cannot be rewritten must not stop the carding below
        state.log_line(NAME, f"could not retire exempt cards: {exc}")
    cands = _candidates()
    if not cands:
        return 0

    today_file = _proposals_today_file()
    _prune_old_day_files(today_file)
    proposals_today = state.read_int_state(today_file, 0)

    lines: list[str] = []
    dropped: list[str] = []
    calls = 0
    for c in cands:
        if c.open_ticket:
            # Already carded: raise_issue dedupes into the open ticket and bumps its seen count, no new card.
            _raise(c, now)
            continue
        is_project = c.group == PROJECT
        if calls >= issue_catalog.MAX_RAISES_PER_FIRE or (is_project and proposals_today >= MAX_PROPOSALS_PER_DAY):
            dropped.append(f"{c.ledger_code}:{c.src}")
            continue
        calls += 1
        r = _raise(c, now)
        if not r.ok:
            if r.why.startswith("refused"):
                continue  # a prior agent PROVED this finding is not a defect; the verdict stands until its evidence changes
            lines.append(_record_error(c, r.why))
            continue
        if is_project and r.first_seen:
            proposals_today += 1
            state.atomic_write(today_file, str(proposals_today))
        if r.line:
            lines.append(r.line)
    if dropped:
        shown = ", ".join(dropped[:5]) + (" …" if len(dropped) > 5 else "")
        lines.append(f"[ledger-to-card] {len(dropped)} recurring finding(s) not carded this fire (per-fire or per-day cap), next fire retries: {shown}")
    if lines:
        print("\n".join(lines), flush=True)
    state.rotate_log_if_big(NAME)
    return 0


if __name__ == "__main__":
    sys.exit(trdd_common.exit_on_git_root_error(main, NAME))
