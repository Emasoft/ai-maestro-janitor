"""The janitor's support-ticket system — incident management (TRDD-CGYMUKO6).

The janitor DETECTED incidents well and REPAIRED almost none: a finding became a drift line, a nag the
main Claude may or may not act on, and if it didn't, the finding recurred forever. A detector that can
only print is a monitoring system, not a maintenance system — and a nag that recurs forever trains its
reader to ignore it. This module is the queue that turns detection into maintenance: dedupe, severity
ordering, backoff, attempt limits, an explicit `parked` terminal, and a budget.

THE OWNERSHIP BOUNDARY (the load-bearing rule, enforced HERE in code — not in the ticket's text):

    HARNESS  — the janitor's OWN machinery (the memgrep index and its migrations, the daemon, its own
               state). The janitor is fixing ITSELF: nobody else owns that machinery and the blast
               radius is its own regeneratable state. It opens AND dispatches automatically.

    PROJECT  — the USER's code, repo, workflows, rulesets. The janitor is a GUEST. It may only
               PROPOSE: author a proposal TRDD under `design/proposals/` and recommend the exact
               command bearing that TRDD's id. Running the command IS the approval.

`KIND_REGISTRY` maps kind → domain, so the DOMAIN IS A PROPERTY OF THE KIND, never of the ticket's
free text. A ticket cannot talk its way from PROJECT into HARNESS, and `open_ticket` REFUSES a
PROJECT-domain ticket that carries no approved TRDD id.

THE INJECTION BOUNDARY. A HARNESS ticket dispatches an agent with NO human in the loop, and ticket
fields carry text derived from attacker-influenceable sources — filenames, dependency names, workflow
lines, GitHub issue titles. Pasting that into an agent prompt would be a prompt-injection vector THAT
THE JANITOR ITSELF DELIVERS. So free text is sanitized on ingest (`state.sanitize_for_drift_line`,
which defangs `[`/`]` so a payload cannot mimic a `[janitor-…]` marker) and capped; the agent's
INSTRUCTIONS never come from the ticket, only from the `kind → skill` registry in this file.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import state  # noqa: E402

# --------------------------------------------------------------------------- #
# the registry — kind decides EVERYTHING that matters (domain, agent, skill)
# --------------------------------------------------------------------------- #

HARNESS = "harness"
PROJECT = "project"


@dataclass(frozen=True)
class Kind:
    """What a kind of incident IS. Domain and agent come from HERE, never from a ticket's payload."""

    domain: str  # HARNESS (auto) | PROJECT (needs an approved TRDD)
    agent: str  # the agent the daemon launches for it (ticket_launch.py)
    severity: str  # default severity when the producer does not override
    summary: str  # human label for the console
    # False = the ticket is a RECORD only; the scheduler never names an agent for it. janitor#324:
    # memory-corpus tickets were routed to an agent that refuses ticket work (it only runs
    # claim-based chores), and the one that accepts tickets cannot run the transaction-gated repair.
    # The remedy for that kind is the memory-maintenance pipeline's own claimable dispatch.
    dispatch: bool = True


KIND_REGISTRY: dict[str, Kind] = {
    # ---- HARNESS: the janitor's own machinery. Auto-open, auto-dispatch. ----
    "index-corruption": Kind(HARNESS, "janitor-repair-agent", "high", "a memgrep index fails validation"),
    "migration-failure": Kind(HARNESS, "janitor-repair-agent", "critical", "a schema migration cannot produce a valid DB"),
    "daemon-crash-loop": Kind(HARNESS, "janitor-repair-agent", "critical", "the global daemon keeps dying"),
    "self-integrity": Kind(HARNESS, "janitor-repair-agent", "critical", "the janitor's own files failed attestation"),
    "state-corruption": Kind(HARNESS, "janitor-repair-agent", "high", "a janitor state file is unreadable"),
    "memory-corpus": Kind(HARNESS, "", "medium", "the wikimem corpus needs repair", dispatch=False),
    # TRDD-IP23RNLY R2: a recurring findings-ledger code from the janitor's OWN machinery is carded here, so
    # an advisory the janitor keeps printing becomes work the janitor does itself instead of a nag.
    "ledger-finding-harness": Kind(HARNESS, "janitor-repair-agent", "medium", "a recurring ledger finding in the janitor's own machinery"),
    # TRDD-JM1U649N: dispatched like any other kind. An agent looks once and closes it with a machine verdict;
    # as a record-only ticket it waited for a human forever. The codes no agent can fix are UNFIXABLE_LEDGER_CODES.
    "ledger-finding-human": Kind(HARNESS, "janitor-repair-agent", "medium", "a recurring ledger finding whose remedy is usually a human action"),
    # TRDD-JM1U649N: a main agent hands a fault in the janitor's OWN tooling to the janitor (owner order 2026-11-27: "any issue with the wikimem or the 3-pillars tools must be solved by the janitor").
    "agent-reported-tool-fault": Kind(HARNESS, "janitor-repair-agent", "medium", "a main agent hit a fault in the janitor's own tooling (wikimem, trddgrep/prrdgrep/specgrep, hooks, detectors, daemon)"),
    # ---- PROJECT: the USER's repo. PROPOSE ONLY — never dispatched without an approved TRDD. ----
    "security-workflow": Kind(PROJECT, "janitor-security-agent", "high", "a GitHub Actions workflow is vulnerable"),
    "branch-protection": Kind(PROJECT, "janitor-security-agent", "high", "the branch-protection baseline has drifted"),
    "dependency-advisory": Kind(PROJECT, "janitor-security-agent", "high", "a dependency carries a known advisory"),
    "leaked-credential": Kind(PROJECT, "janitor-security-agent", "critical", "a credential may be exposed"),
    "github-config": Kind(PROJECT, "janitor-security-agent", "medium", "the repo's GitHub config is off-baseline"),
    "code-defect": Kind(PROJECT, "janitor-repair-agent", "medium", "a defect in the project's code"),
    # TRDD-IP23RNLY R2: a recurring ledger finding about the USER's repo or board (dirty tree, stale stash,
    # TRDD drift...). PROJECT domain, so the janitor may only PROPOSE it; running the printed command approves it.
    "ledger-finding-project": Kind(PROJECT, "janitor-repair-agent", "medium", "a recurring ledger finding about the project's repo or board"),
}

# Ledger codes that file no ticket and stay in the findings ledger, so they cost nothing (TRDD-JM1U649N): no repair
# agent can fix them. ITERM-AUTOMATION-TCC is a macOS permission only the owner can grant.
# WHY the two ADVISORY codes: the librarian advisory only counts findings about wiki pages, whose repair
# belongs to the memory-maintenance pipeline, and a repair ticket for that summary could not be executed
# (janitor#424); wikimem-syntax already files one MEMCORP record per finding, so a LEDGER ticket on top was a
# second ticket for the same thing (janitor#422). findings_ledger cuts a code to 24 characters, hence
# MEMORY-LIBRARIA. Only the ADVISORY codes are exempt: a detector that keeps failing is still carded.
# WHY the CLAUDEMD-MIGRAT and PROJECT-MAP-DRI codes (janitor#374): their rows are about rewriting CLAUDE.md, and
# the proposal made from them would dispatch that rewrite. The queue detector is retired, but its old rows stay in
# the ledger for the 7-day window, and project-map-drift still nudges a person about a stale index or map.
UNFIXABLE_LEDGER_CODES = frozenset({
    "ITERM-AUTOMATION-TCC", "ADVISORY-MEMORY-LIBRARIA", "ADVISORY-WIKIMEM-SYNTAX",
    "ADVISORY-CLAUDEMD-MIGRAT", "ADVISORY-PROJECT-MAP-DRI",
})

SEVERITY_RANK = {"critical": 3, "high": 2, "medium": 1, "low": 0}

# Statuses. `resolved`, `cancelled`, `needs_human` and `invalid` are TERMINAL for the scheduler.
OPEN = "open"
DISPATCHED = "dispatched"
IN_PROGRESS = "in_progress"
RESOLVED = "resolved"
FAILED = "failed"
NEEDS_HUMAN = "needs_human"
CANCELLED = "cancelled"
# INVALID — the finding was PROVEN not to be a defect. Terminal and non-retrying, and distinct from
# every other close (issue #128): `resolved` would claim a fix that never happened and erase the fact
# that the detector was wrong, while `failed` is not a close at all — it is a RETRY, so an agent that
# correctly disproved a finding put it straight back in the dispatch pool at a full subagent dispatch
# per rung. An agent that proves a finding false must be able to say so ONCE and be believed.
INVALID = "invalid"
# TRDD-JM1U649N (owner order 2026-12-04: no janitor ticket may wait on a human; tickets end with a machine
# verdict). SUPERSEDED = a later ticket/fix already covers this finding. PARKED = a REAL finding with no
# software remedy reachable by the janitor; closed silently, never surfaced. Both are terminal for the
# scheduler and archived to closed/. `needs_human` is retired: nothing sets it, and the constant remains
# only so that files written before the retirement can still be read.
SUPERSEDED = "superseded"
PARKED = "parked"

DISPATCHABLE = {OPEN}
IN_FLIGHT = {DISPATCHED, IN_PROGRESS}
TERMINAL = {RESOLVED, CANCELLED, NEEDS_HUMAN, INVALID, SUPERSEDED, PARKED}
# TRDD-1AD5FF36: needs_human is terminal for the SCHEDULER (never dispatched) but must stay on the LIVE
# board: archiving it hid it from load_all(). Nothing sets it any more (TRDD-JM1U649N); staying live is what
# lets the launcher find an OLD one and triage it (`triage_needs_human`).
ARCHIVED = TERMINAL - {NEEDS_HUMAN}

TITLE_CAP = 160
DETAIL_CAP = 2000
EVIDENCE_CAP = 12

# Defaults (overridable via CLAUDE_PLUGIN_OPTION_* — see `config()`).
DEFAULTS = {
    "TICKETS_ENABLED": True,
    # Owner order 2026-12-17 (TRDD-PMCQ2765): the janitor approves bounded proposals itself. This is the GLOBAL kill
    # switch only; a project still opts in with `.janitor/state/auto-approve.on` and only AUTO_APPROVE_KINDS qualify.
    "TICKETS_AUTO_APPROVE": True,
    "TICKETS_PER_HEARTBEAT": 2,
    "TICKETS_PER_DAY": 20,
    "TICKET_MAX_ATTEMPTS": 3,
    "TICKET_BACKOFF_S": 1800,
    "TICKET_STALE_S": 3600,
}

LEDGER_MAX_LINES = 500  # bounded append site (repo invariant S3/S4)
REFUSALS_MAX = 200  # bounded: the refusal index is a fast path, the archive is the record
REFUSAL_EXHAUSTED_TTL_S = 7 * 86400  # a refusal with no agent verdict behind it (attempts ran out) lapses after a week
DAY_S = 86400


def config(name: str) -> int | bool:
    """Read one knob from the environment, falling back to its default."""
    default = DEFAULTS[name]
    env = f"CLAUDE_PLUGIN_OPTION_{name}"
    if isinstance(default, bool):
        return state.is_truthy_env(env, default)
    import os

    return state.coerce_int(os.environ.get(env), int(default), var_name=env)


# --------------------------------------------------------------------------- #
# the model
# --------------------------------------------------------------------------- #


def new_id() -> str:
    """`T-` + 8 uppercase base36. Regex-validated (`is_ticket_id`) before it can reach a prompt."""
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return "T-" + "".join(secrets.choice(alphabet) for _ in range(8))


def is_ticket_id(value: str) -> bool:
    """True iff `value` is a well-formed ticket id — the ONLY form allowed into an agent prompt."""
    if not isinstance(value, str) or len(value) != 10 or not value.startswith("T-"):
        return False
    return all(c in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ" for c in value[2:])


def _clean(text: str, cap: int) -> str:
    """Sanitize UNTRUSTED free text on ingest, then cap it.

    `sanitize_for_drift_line` defangs `[` and `]` and strips control characters, so a payload in a
    filename or a dependency name cannot mimic a `[janitor-…]` marker once it is echoed into the
    heartbeat's stdout — which the model READS AS INSTRUCTIONS. This is the single most important
    line in this module: it is what makes it safe for a detector to put a hostile string into a
    ticket at all.
    """
    cleaned = state.sanitize_for_drift_line(str(text or "")).strip()
    return cleaned[:cap]


def normalize_dedupe_key(value: str) -> str:
    """Return the canonical representation persisted for a ticket dedupe key."""
    # Live revalidation must use exactly the canonical persisted representation.
    full = state.sanitize_for_drift_line(str(value or "")).strip()
    if len(full) <= 200:
        return full
    # janitor#397: a plain cut made two findings with one 200-char prefix share a ticket. The hash of the whole key
    # keeps them apart, and the result is 200 chars, so normalizing it again changes nothing.
    return f"{full[:183]}:{hashlib.sha256(full.encode('utf-8', 'surrogatepass')).hexdigest()[:16]}"



@dataclass
class Ticket:
    id: str
    kind: str
    title: str
    detail: str = ""
    evidence: list[str] = field(default_factory=list)
    severity: str = "medium"
    dedupe_key: str = ""
    origin: str = ""
    status: str = OPEN
    attempts: int = 0
    max_attempts: int = 3
    not_before: int = 0
    opened_at: int = 0
    updated_at: int = 0
    dispatched_at: int = 0
    claimed_at: int = 0  # when an agent ran `ticket_cli start`
    resumed_at: int = 0  # when its interrupted agent was last continued (TRDD-2880UP74)
    progress: list[str] = field(default_factory=list)  # the agent's own notes, see add_progress
    launch_uncertain: bool = False  # the launch timed out: a stale `dispatched` then costs no attempt (TRDD-JM1U649N)
    trdd: str = ""  # the approving TRDD id (PROJECT domain only)
    reports: list[str] = field(default_factory=list)
    resolution: str = ""
    seen_count: int = 1

    @property
    def domain(self) -> str:
        """From the REGISTRY, never from the payload. An unknown kind is treated as PROJECT — the
        restrictive side — so a typo can never grant a ticket unattended dispatch."""
        k = KIND_REGISTRY.get(self.kind)
        return k.domain if k else PROJECT

    @property
    def agent(self) -> str:
        k = KIND_REGISTRY.get(self.kind)
        return k.agent if k else ""

    def to_json(self) -> dict:
        return asdict(self)


def from_json(data: dict) -> Ticket:
    known = {f for f in Ticket.__dataclass_fields__}
    return Ticket(**{k: v for k, v in data.items() if k in known})


# --------------------------------------------------------------------------- #
# PURE decisions — the testable heart (no I/O)
# --------------------------------------------------------------------------- #


def reclaim_stale(tickets: list[Ticket], *, now: int, stale_s: int) -> list[Ticket]:
    """Return the in-flight tickets that went stale, reset to `open` with attempts++ (or `parked` at the limit).

    Two stale states, each diagnosed by what was actually observed (TRDD-YRK51PGW):
      - `dispatched`: the scheduler sent it and no agent ever claimed it (`ticket_cli start` moves it to
        `in_progress`). Nobody died, so it must not be reported as a dead agent.
      - `in_progress`: an agent claimed it and then went silent. Whether it died is not observable either.

    Both still spend an attempt, and the counter bounds the retries: an unclaimed dispatch that counted for
    nothing would re-enter the queue every stale window with no limit, and each re-dispatch spends the rolling
    daily budget, starving every other ticket. ONE exception (TRDD-JM1U649N): a `dispatched` ticket whose launch
    timed out (`launch_uncertain`) may never have had an agent at all, so it reopens once at no cost.

    At the attempt limit the ticket is `parked` (TRDD-JM1U649N: no ticket waits for a human); the caller saves it
    and records the refusal (`exhausted=True`).

    Without this, an agent killed mid-work (the weekly rate cap did exactly that to a memory agent on
    2026-07-14) strands its ticket in `dispatched` forever, and the queue quietly stops working.
    """
    out: list[Ticket] = []
    for t in tickets:
        if t.status not in IN_FLIGHT:
            continue
        # Measured from the dispatch or the claim, NOT from updated_at: open_ticket bumps that on every re-raise, so a
        # detector that kept finding the defect kept a dead agent looking alive forever (TRDD-JM1U649N). A file written
        # before claimed_at existed falls back to its dispatch time, then to updated_at.
        if now - (max(t.dispatched_at, t.claimed_at, t.resumed_at) or t.updated_at) < stale_s:
            continue
        # WHY two wordings: the resolution is the only record of what happened, so it must name the observed
        # state. A never-claimed dispatch and a claimed-then-silent ticket need different fixes, and one shared
        # "died" wording sent a human to look for a dead agent that was never there.
        observed = (
            "dispatched but never claimed by an agent"
            if t.status == DISPATCHED
            else "claimed by an agent, then silent"
        )
        free = t.launch_uncertain and t.status == DISPATCHED
        t.launch_uncertain = False
        t.updated_at = now
        if free:
            t.status = OPEN
            t.not_before = now
            t.resolution = "the launch timed out and no agent claimed it; re-dispatching"
            out.append(t)
            continue
        t.attempts += 1
        if t.attempts >= t.max_attempts:
            t.status = PARKED
            t.resolution = f"{observed} after {t.attempts} attempts; parked"
        else:
            t.status = OPEN
            t.not_before = now  # a stale ticket is not a failed fix, so retry promptly
            t.resolution = f"{observed}; re-dispatching"
        out.append(t)
    return out


def supersede_needs_human(live: list[Ticket], archived: list[Ticket], *, now: int) -> list[Ticket]:
    """Close each `needs_human` ticket whose finding a later same-key ticket already RESOLVED (TRDD-YRK51PGW).

    WHY: `needs_human` stayed on the live board and was reminded on every fire until a human closed it. Before
    open_ticket bumped it, a recurrence of the finding opened a TWIN with the same dedupe key; the twin was
    fixed and resolved, and the original then nagged forever about a defect that was already fixed (issue 361:
    a 42-day-old reminder for a page whose lint check returned 0 findings).

    The resolved ticket must have been OPENED AFTER the stuck one: an older resolved ticket under the same key
    is a previous incident, and the stuck ticket is then a genuine recurrence that must keep nagging. The
    closing status is `cancelled` (archived, never retried) and the resolution names the resolving ticket, so
    the reader can re-check the proof. An empty dedupe key never matches: it identifies nothing.
    """
    out: list[Ticket] = []
    for t in live:
        if t.status != NEEDS_HUMAN or not t.dedupe_key:
            continue
        for r in archived:
            if r.status == RESOLVED and r.dedupe_key == t.dedupe_key and r.id != t.id and r.opened_at > t.opened_at:
                t.status = CANCELLED
                t.updated_at = now
                t.resolution = f"superseded by {r.id}, resolved with the same dedupe key"
                out.append(t)
                break
    return out


def select_due(tickets: list[Ticket], *, now: int, per_fire: int, budget_left: int, inflight: int) -> list[Ticket]:
    """Pick the tickets to dispatch on THIS fire. PURE.

    Ordered by severity (critical first) then oldest-first, so a flood of low-severity findings can
    never starve a critical one, and no ticket can be starved forever by newer arrivals.

    Every cap is applied: the per-fire cap, the rolling-24h budget, and the in-flight slots (a ticket
    already being worked is not re-dispatched). `budget_left <= 0` or `per_fire <= 0` ⇒ NOTHING.
    """
    slots = min(per_fire, budget_left, max(0, per_fire - inflight))
    if slots <= 0:
        return []
    ready = [
        t for t in tickets
        if t.status in DISPATCHABLE and t.not_before <= now and t.kind in KIND_REGISTRY
        and KIND_REGISTRY[t.kind].dispatch
    ]
    ready.sort(key=lambda t: (-SEVERITY_RANK.get(t.severity, 0), t.opened_at))
    return ready[:slots]


def mark_failed(t: Ticket, *, now: int, backoff_s: int, why: str = "") -> Ticket:
    """A failed attempt: back off and retry, or give up EXPLICITLY.

    At the attempt limit the ticket is `parked`, never `needs_human` (owner order 2026-12-04, TRDD-JM1U649N: no
    ticket waits for a human). The caller must then record the refusal (`exhausted=True`), or the detector
    re-opens the same finding on its next fire.
    """
    t.attempts += 1
    t.updated_at = now
    t.resolution = _clean(why, 200)
    if t.attempts >= t.max_attempts:
        t.status = PARKED
    else:
        t.status = OPEN
        t.not_before = now + backoff_s
    return t


def mark_invalid(t: Ticket, *, now: int, why: str) -> Ticket:
    """The finding was PROVEN not to be a defect: close it, terminally, with the disproof.

    Unlike `mark_failed` this does NOT increment attempts and does NOT re-queue — that is the whole
    point (issue #128). `why` carries the proof and is required by the caller: a refusal with no
    stated reason is indistinguishable from giving up, and the next reader has no way to re-check it.
    """
    t.status = INVALID
    t.updated_at = now
    t.resolution = _clean(why, 200)
    return t


def triage_needs_human(t: Ticket, *, now: int) -> Ticket:
    """Take an OLD `needs_human` ticket out of that retired state (TRDD-JM1U649N: no ticket waits for a human).

    A kind an agent can work goes back to `open` with ONE attempt left, so it gets one evaluation and is then
    parked. A kind no agent works, or a ledger code no agent can fix, is parked at once. The caller saves the
    ticket and records the refusal of a parked one.
    """
    spec = KIND_REGISTRY.get(t.kind)
    unfixable = any(t.dedupe_key.startswith(f"LEDGER:{code}:") for code in UNFIXABLE_LEDGER_CODES)
    t.updated_at = now
    if spec is not None and spec.dispatch and not unfixable:
        t.status = OPEN
        t.attempts = max(0, t.max_attempts - 1)
        t.not_before = 0
    else:
        t.status = PARKED
        t.resolution = "parked: no agent can work this kind of ticket"
    return t


def evidence_fingerprint(evidence: list[str] | None) -> str:
    """A stable digest of a finding's INPUTS — what a refusal is conditioned on.

    "This is not a defect" is a claim about the evidence that was examined, not about the dedupe key
    forever. So a refusal holds only while the inputs are unchanged; different evidence under the same
    key is a NEW finding and must re-open. Order-insensitive (a detector may emit the same facts in a
    different order) and computed over the CLEANED strings, so it matches what was stored.

    Empty evidence digests to a constant — the refusal then keys on the dedupe key alone, which is the
    honest reading: with no inputs recorded there is no way to notice they changed, and `retry` is the
    escape hatch.
    """
    import hashlib

    joined = "\n".join(sorted(_clean(e, 200) for e in (evidence or [])))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def budget_left(ledger: list[int], *, now: int, per_day: int) -> int:
    """Dispatches still allowed in the rolling 24h window."""
    recent = sum(1 for ts in ledger if now - ts < DAY_S)
    return max(0, per_day - recent)


# --------------------------------------------------------------------------- #
# the store
# --------------------------------------------------------------------------- #


def tickets_dir(state_dir: Path | None = None) -> Path:
    base = state_dir if state_dir is not None else state.state_dir()
    return Path(base) / "tickets"


def closed_dir(state_dir: Path | None = None) -> Path:
    return tickets_dir(state_dir) / "closed"


def ledger_path(state_dir: Path | None = None) -> Path:
    return tickets_dir(state_dir) / "dispatch-ledger.jsonl"


def load_all(state_dir: Path | None = None) -> list[Ticket]:
    """Every OPEN (non-archived) ticket. A corrupt file is skipped, never fatal."""
    d = tickets_dir(state_dir)
    out: list[Ticket] = []
    if not d.is_dir():
        return out
    for p in sorted(d.glob("T-*.json")):
        try:
            out.append(from_json(json.loads(p.read_text(encoding="utf-8"))))
        except (OSError, ValueError, TypeError):
            continue
    return out


def load_archived(state_dir: Path | None = None) -> list[Ticket]:
    """Every ARCHIVED ticket (`closed/`). A corrupt file is skipped, never fatal.

    WHY (TRDD-IP23RNLY R2): `load_all` deliberately hides archived tickets, but the ledger-to-card
    detector needs each one's closing time (`updated_at`, bumped by every status change) as the floor
    below which old ledger entries must not re-open a card that was already worked and closed."""
    d = closed_dir(state_dir)
    out: list[Ticket] = []
    if not d.is_dir():
        return out
    for p in sorted(d.glob("T-*.json")):
        try:
            out.append(from_json(json.loads(p.read_text(encoding="utf-8"))))
        except (OSError, ValueError, TypeError):
            continue
    return out


# janitor#326: a detector's own drift line carries no finding identity, so the quiet filter could
# not tell that an OPEN ticket already covers it and the line repeated on every fire. A detector
# ends such a block with this standalone marker line carrying the ticket's dedupe key; the filter
# (dispatch._quiet_filter) drops the block while an open ticket holds that key. No marker = no
# suppression, so an unkeyed finding can never be hidden.
KEY_MARKER_RE = re.compile(r"⟦ticket-key:(.+)⟧")

# The marker is plumbing between a detector and dispatch, but detector stdout is ALSO read raw by
# /janitor-audit, the weekly-audit workflow and direct runs, where a leaked marker lands in a report
# or issue body. So a detector emits it only when dispatch (the one consumer that strips it) sets
# this env var on the detector subprocess; every other reader gets marker-free output by construction.
EMIT_ENV = "JANITOR_EMIT_TICKET_KEYS"


def key_marker(dedupe_key: str) -> str:
    return f"⟦ticket-key:{normalize_dedupe_key(dedupe_key)}⟧"  # must equal the stored key, dispatch compares them


def strip_key_markers(text: str) -> str:
    """Remove every marker line (the shared helper for any consumer of raw detector stdout)."""
    return "".join(
        line for line in text.splitlines(keepends=True) if KEY_MARKER_RE.fullmatch(line.strip()) is None
    )


def open_dedupe_keys(state_dir: Path | None = None) -> set[str]:
    """Dedupe keys of every non-terminal ticket — same predicate as ticket_proposal.propose."""
    return {t.dedupe_key for t in load_all(state_dir) if t.status not in TERMINAL}


def load(ticket_id: str, state_dir: Path | None = None) -> Ticket | None:
    if not is_ticket_id(ticket_id):
        return None
    for p in (
        tickets_dir(state_dir) / f"{ticket_id}.json",
        closed_dir(state_dir) / f"{ticket_id}.json",
    ):
        try:
            return from_json(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            continue
    return None


def save(t: Ticket, state_dir: Path | None = None) -> None:
    """Persist a ticket. Archived statuses (see ARCHIVED) are moved to closed/, never deleted (RULE 0's
    spirit: the record of what the janitor did to this machine outlives the incident). `needs_human` is
    NOT archived: an old one stays live until the launcher triages it (TRDD-JM1U649N).

    A ticket lives in EXACTLY ONE of the two dirs, and the move between them runs BOTH ways: `retry`
    re-opens a closed ticket, and `migrate_needs_human` pulls one back. Unlinking only on the way in
    (the original shape) left the archived copy behind, so the same ticket sat on the live board and in
    the archive at once — an archive that says "closed" about work that is in flight is a record that
    lies, and `list --all` printed it twice. Hence: write the destination first, then unlink the other
    side, so the only crash window leaves a duplicate that `load()` resolves to the LIVE copy — never a
    vanished ticket.
    """
    archived = t.status in ARCHIVED
    dest = closed_dir(state_dir) if archived else tickets_dir(state_dir)
    other = tickets_dir(state_dir) if archived else closed_dir(state_dir)
    dest.mkdir(parents=True, exist_ok=True)
    state.atomic_write(dest / f"{t.id}.json", json.dumps(t.to_json(), indent=2))
    try:
        (other / f"{t.id}.json").unlink()
    except OSError:
        pass


MAX_PROGRESS = 20


def add_progress(t: Ticket, note: str, *, now: int) -> None:
    """Append one note of the working agent: what is done, what comes next (TRDD-2880UP74).

    It is what survives when the agent's conversation does not: a compacted context, or a new agent after a crash.
    Cleaned like every free text of a ticket, because the next agent reads it. Bounded: the newest are kept."""
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
    t.progress = [*t.progress, f"{stamp} {_clean(note, 400)}"][-MAX_PROGRESS:]
    t.updated_at = now


def migrate_needs_human(state_dir: Path | None = None) -> int:
    """Move every `needs_human` ticket stranded in closed/ back to the live board; return the count.

    TRDD-1AD5FF36: before ARCHIVED existed, save() archived needs_human tickets, so load_all() could
    not see them. save() now routes them to the live dir and unlinks the closed copy. Idempotent: a
    second run finds nothing. A corrupt file is skipped, never fatal (same contract as load_all).
    """
    d = closed_dir(state_dir)
    moved = 0
    if not d.is_dir():
        return moved
    for p in sorted(d.glob("T-*.json")):
        try:
            t = from_json(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            continue
        if t.status == NEEDS_HUMAN:
            save(t, state_dir)
            moved += 1
    return moved


# Refusal ledger (issue #128): proven false positives are remembered so they are not re-dispatched.
def refusals_path(state_dir: Path | None = None) -> Path:
    return tickets_dir(state_dir) / "refusals.json"


def read_refusals(state_dir: Path | None = None) -> dict[str, dict]:
    """The refusal index: `dedupe_key → {ticket, evidence, ts}`. Fail-open `{}`.

    A FAST PATH, not the record — the archived INVALID ticket is the record (it outlives the incident
    by design). Every hit is verified against that archive before it suppresses anything, so the two
    can never drift into the index silently vetoing work the archive says was re-opened.
    """
    try:
        data = json.loads(refusals_path(state_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_refusals(index: dict[str, dict], state_dir: Path | None = None) -> None:
    """Persist the refusal index, newest-first and capped (bounded — repo invariant S3/S4)."""
    items = sorted(index.items(), key=lambda kv: -int(kv[1].get("ts", 0)))[:REFUSALS_MAX]
    p = refusals_path(state_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    state.atomic_write(p, json.dumps(dict(items), indent=2))


def record_refusal(t: Ticket, *, now: int, state_dir: Path | None = None, exhausted: bool = False) -> None:
    """Remember that THIS finding, with THESE inputs, was proven not to be a defect (or was parked).

    `exhausted=True` means no agent gave a verdict: the attempts ran out, or no agent can work the kind. That
    proves nothing about the finding, so the refusal expires after REFUSAL_EXHAUSTED_TTL_S and a real defect
    can be filed again (TRDD-JM1U649N). An agent verdict has no expiry."""
    index = read_refusals(state_dir)
    entry: dict[str, object] = {
        "ticket": t.id,
        "evidence": evidence_fingerprint(t.evidence),
        "ts": int(now),
    }
    if exhausted:
        entry["expires"] = int(now) + REFUSAL_EXHAUSTED_TTL_S
    index[t.dedupe_key] = entry
    _write_refusals(index, state_dir)


def clear_refusal(dedupe_key: str, state_dir: Path | None = None) -> None:
    """Forget a refusal — the escape hatch `retry` uses so a disproof is never permanent."""
    index = read_refusals(state_dir)
    if index.pop(dedupe_key, None) is not None:
        _write_refusals(index, state_dir)


def refusal_for(dedupe_key: str, evidence: list[str] | None, state_dir: Path | None = None, *, now: int | None = None) -> str:
    """The id of the ticket that disproved this exact finding, or `""` if it is not refused.

    Two conditions, both required: the dedupe key matches AND the evidence fingerprint is unchanged.
    The archived ticket is then re-read and must STILL be `invalid` or `parked` — a `retry` that un-archived it
    makes the index entry stale, and a stale entry must never suppress live work. A stale one is
    dropped on the spot so it cannot mislead twice. A refusal recorded with an expiry (see `record_refusal`)
    holds only until then.
    """
    entry = read_refusals(state_dir).get(dedupe_key)
    if not isinstance(entry, dict):
        return ""
    if entry.get("evidence") != evidence_fingerprint(evidence):
        return ""  # the inputs changed ⇒ a NEW finding, not the refused one
    expires = entry.get("expires")
    if isinstance(expires, int) and (int(time.time()) if now is None else now) >= expires:
        clear_refusal(dedupe_key, state_dir)
        return ""
    tid = entry.get("ticket", "")
    archived = load(tid, state_dir) if isinstance(tid, str) else None
    # TRDD-JM1U649N: `parked` (real, no reachable remedy) suppresses re-opening exactly like `invalid`, or its detector re-opens it every fire.
    if archived is None or archived.status not in (INVALID, PARKED):
        clear_refusal(dedupe_key, state_dir)
        return ""
    return archived.id


def open_ticket(
    *,
    kind: str,
    title: str,
    detail: str = "",
    evidence: list[str] | None = None,
    severity: str = "",
    dedupe_key: str = "",
    origin: str = "",
    trdd: str = "",
    now: int | None = None,
    state_dir: Path | None = None,
) -> tuple[Ticket | None, str]:
    """Open a ticket, or bump an existing one with the same `dedupe_key`. Returns (ticket, why).

    THE OWNERSHIP GATE lives here: a PROJECT-domain kind REFUSES to open without an approving `trdd`
    id, because the janitor is a guest in the user's repo and `design/proposals/` already means
    "authored, not authorized". A HARNESS kind opens freely — the janitor is fixing itself.

    DEDUPE is what keeps a queue from becoming a flood: 50 findings of the same defect are ONE
    ticket with `seen_count` bumped, not 50 dispatches.
    """
    spec = KIND_REGISTRY.get(kind)
    if spec is None:
        return None, f"unknown ticket kind `{_clean(kind, 40)}`"
    if spec.domain == PROJECT and not trdd:
        return None, (f"`{kind}` is a PROJECT-domain incident: the janitor may only PROPOSE it. Author a proposal TRDD and approve it with /janitor-ticket-open --trdd <ID8>.")

    ts = int(time.time()) if now is None else int(now)
    key = normalize_dedupe_key(dedupe_key or f"{kind}:{title}")

    for existing in load_all(state_dir):
        # TRDD-YRK51PGW: needs_human is TERMINAL for the scheduler but still OPEN for a human (it stays on the
        # live board), so a recurrence bumps it instead of opening a twin. Relative to `not in TERMINAL` the only
        # state this adds is NEEDS_HUMAN (TERMINAL minus ARCHIVED); ARCHIVED is the predicate save() uses to pick
        # the directory.
        if existing.dedupe_key == key and existing.status not in ARCHIVED:
            existing.seen_count += 1
            existing.updated_at = ts
            save(existing, state_dir)
            return existing, f"already tracked as {existing.id} (seen {existing.seen_count}x)"

    # THE REFUSAL GATE (issue #128). An agent already examined this exact finding, with these exact
    # inputs, and PROVED it is not a defect. Re-opening it would re-spend a full subagent dispatch to
    # re-derive the same "no" — the cost that made a false positive worse than a real one. An explicit
    # human approval (`trdd`) overrides: a person deciding to work it anyway outranks a prior verdict.
    if not trdd:
        refused_by = refusal_for(key, evidence, state_dir, now=ts)
        if refused_by:
            return None, (
                f"refused: this finding was proven not to be a defect (or parked: no reachable remedy) in {refused_by}, and its "
                f"evidence is unchanged. `ticket_cli.py retry {refused_by}` to re-examine it."
            )

    t = Ticket(
        id=new_id(),
        kind=kind,
        title=_clean(title, TITLE_CAP),
        detail=_clean(detail, DETAIL_CAP),
        evidence=[_clean(e, 200) for e in (evidence or [])][:EVIDENCE_CAP],
        severity=severity if severity in SEVERITY_RANK else spec.severity,
        dedupe_key=key,
        origin=_clean(origin, 80),
        trdd=_clean(trdd, 12),
        max_attempts=int(config("TICKET_MAX_ATTEMPTS")),
        opened_at=ts,
        updated_at=ts,
    )
    save(t, state_dir)
    return t, f"opened {t.id}"


def record_dispatch(ticket_id: str, *, now: int, state_dir: Path | None = None) -> None:
    """Append to the rolling-24h ledger, TRIMMED on every append (no unbounded append sites)."""
    p = ledger_path(state_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        pass
    lines.append(json.dumps({"id": ticket_id, "ts": now}))
    state.atomic_write(p, "\n".join(lines[-LEDGER_MAX_LINES:]) + "\n")


def read_ledger(state_dir: Path | None = None) -> list[int]:
    out: list[int] = []
    try:
        for line in ledger_path(state_dir).read_text(encoding="utf-8").splitlines():
            try:
                out.append(int(json.loads(line)["ts"]))
            except (ValueError, KeyError, TypeError):
                continue
    except OSError:
        pass
    return out
