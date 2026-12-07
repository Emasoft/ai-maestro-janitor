"""Per-project findings ledger — the ONE choke point for finding events (TRDD-FENWWB4E).

Implements `design/ARCHITECTURE.md` §4 (RATIFIED rev 3 on janitor#100, 2026-07-17):
`gather → route → record → surface`, with routing strictly per-project. The ledger is an
append-only INDEX — one sanitized JSON line per finding EVENT — never a payload: bodies
live in the ticket / proposal TRDD named by `ref`, so a human can quote `T-XXXXXXXX` to
the affected project's Claude, which reads the ticket ("traceable, recorded, easily
referenced" — the owner's requirement).

THE LINE SHAPE IS A FROZEN CONTRACT: `{"ts","sev","code","src","ref","msg"}`, ≤ ~200
chars, sanitized. The ai-maestro dashboard tails its own agents' ledger FILES and renders
them (their §6.5 acceptance) — any shape change must be re-negotiated on #100 as a new
ARCHITECTURE.md revision BEFORE code changes it.

Three sinks, one `record()` call:
  1. the AFFECTED project's ledger — `<project>/.janitor/state/findings-ledger.ndjsonl`.
     The daemon writes X's findings into X's OWN state dir (the per-project mailbox);
     per-session detectors write their own project's. That routing IS the isolation.
  2. the firing session's drift line — `record()` RETURNS the rendered line iff the
     affected project is the CURRENT project (TRDD-X92VBFNF: an automatic surface may
     carry only the project it fires in), else None. The caller prints it (or ignores it
     when it already emits a richer line, e.g. `issue_catalog.raise_issue`).
  3. the human push — the `notify` SEAM: a callable invoked with the entry dict.
     TRDD-4649ZLE0 (plan Phase 5) supplies the real severity-gated / deduped /
     no-live-session push; until then callers pass None and the sink is inert.

Fail-open everywhere: a ledger failure must never break a detector, a hook, or the
daemon loop.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tomllib
from collections import Counter
from pathlib import Path
from typing import Callable, Optional

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

import dedupe  # noqa: E402  -- sibling lib (the once-per-episode ack, generalized here)
import state  # noqa: E402  -- sibling lib
import suppression  # noqa: E402  -- sibling lib (.janitor.toml [lint] ignore)
import token_meter  # noqa: E402  -- trim_log (the structural-cap pattern, TRDD-a4e41e89)

LEDGER_NAME = "findings-ledger.ndjsonl"
CURSOR_NAME = "findings-ledger.cursor"
SURFACED_TO_HUMAN_NAME = "surfaced-to-human.seen"
CONFIG_ERROR_CODE = "CONFIG-001"  # a bad .janitor.toml; never itself suppressible
NEVER_SUPPRESSED_SEVERITIES = frozenset({"HIGH", "CRITICAL", "ERROR"})  # .janitor.toml cannot silence these
CONFIG_ERROR_SEEN_NAME = "config-001.seen"  # once-per-distinct-error latch (dedupe.emit_once)

# TRDD-KU3ERYFX (janitor#234) — the human-only findings class. `actor="human"` marks a
# finding whose remedy is a GUI toggle or a credential decision an agent structurally
# cannot perform (e.g. a macOS TCC/Automation grant). It is NOT a new ledger field — the
# line shape `{ts,sev,code,src,ref,msg}` is a FROZEN CONTRACT (the dashboard feed, §4) —
# the marker is instead a fixed prefix on `msg` itself, so it survives on disk, in the
# rendered drift line, and in any consumer that only reads `msg`.
HUMAN_ONLY_ACTOR = "human"
HUMAN_ONLY_DIRECTIVE = (
    "HUMAN-ONLY — surface this to your human and move on; do not re-evaluate or "
    "attempt this yourself: "
)

# Caps. `msg` is truncated so one JSON line stays ≤ ~200 chars (the ratified shape).
# The cap governs the FINDING's own words only: the human-only directive is stored as
# an `actor` field and applied by `render_line`, so marking a finding human-only can
# never eat the budget its content needs (see `record`).
# the file is structurally trimmed so the mailbox of a project unattended for months
# stays bounded (every append site must rotate or trim — the S3+S4 invariant).
MAX_MSG_CHARS = 120
KEEP_LINES = 500
MAX_BYTES = 120_000

# SessionStart surfacing budget (the owner's conciseness requirement: "as concise as
# possible to avoid burning the context before even starting to work").
SURFACE_CAP_LINES = 10
SURFACE_BUDGET_BYTES = 1024

# OWNER DIRECTIVE (2026-08-07, janitor#230): account-window telemetry must never be PUSHED
# into an agent's context — rotation is the daemon's job, and an agent reading burn-rate
# numbers is only distracted by them. `window-burn-rate` is opt-in at the DETECTOR (commit
# dc2084c6, so no NEW findings of this code should normally appear), but this ledger's
# SessionStart surfacing still has a BACKLOG of already-recorded entries, so filtering only
# the producer does not stop the push. Codes in this set are still `record()`-ed (so
# `/janitor-findings` keeps showing them — the data is kept) and still ADVANCE the surface
# cursor (so a filtered entry never re-accumulates into a permanent unread backlog); they
# are only excluded from the SessionStart `surface_block()` injection. Add a code here when
# a future detector's findings are useful on-demand but must never be auto-pushed.
# ledger-to-card skips these codes too, which MEMPASS-WAITING needs: its queue waits for an agent launch, and a ticket
# would spend one of the very launches it waits for (TRDD-JM1U649N).
# WORKTREE-IDLE (TRDD-93VV5M1K): a per-class daily record for the owner to read on demand, never pushed into a session.
NEVER_SURFACE_CODES = frozenset({"WINDOW-BURN", "MEMPASS-WAITING", "WORKTREE-IDLE"})


def _enabled() -> bool:
    return state.is_truthy_env("CLAUDE_PLUGIN_OPTION_FINDINGS_LEDGER_ENABLED", True)


def state_dir_for(project_dir: str | os.PathLike[str] | None = None) -> Path:
    """The janitor state dir of the AFFECTED project. None ⇒ the CURRENT project
    (state.state_dir() — the per-session caller's own mailbox); a path ⇒ that project's
    `<dir>/.janitor/state` (the daemon writing into the affected project's mailbox)."""
    if project_dir is None:
        return state.state_dir()
    return Path(project_dir) / ".janitor" / "state"


def ledger_path(project_dir: str | os.PathLike[str] | None = None) -> Path:
    return state_dir_for(project_dir) / LEDGER_NAME


def _cursor_path(project_dir: str | os.PathLike[str] | None = None) -> Path:
    return state_dir_for(project_dir) / CURSOR_NAME


def _clean(text: object, cap: int) -> str:
    """One ledger FIELD: sanitize (defang brackets, strip control/bidi chars), then
    COLLAPSE all whitespace to single spaces, then cap. The collapse matters on top of
    `sanitize_for_drift_line` because that helper deliberately keeps tab + newline —
    fine for a drift line printed as-is, but a ledger entry must render as ONE line
    (an embedded newline in `msg` would split the rendered line and let attacker text
    fake a standalone finding/marker line)."""
    return " ".join(state.sanitize_for_drift_line(str(text)).split())[:cap]


def _is_current_project(project_dir: str | os.PathLike[str] | None) -> bool:
    """Sink-2 gate (TRDD-X92VBFNF): the drift line may surface ONLY in the affected
    project's own session. None means "the caller's own project" by construction."""
    if project_dir is None:
        return True
    try:
        return Path(project_dir).resolve() == state.project_root().resolve()
    except Exception:  # noqa: BLE001 -- an unresolvable path must not crash the caller
        return False


def is_suppressed(code: str, project_dir: str | os.PathLike[str] | None = None) -> bool:
    """True iff `[lint] ignore` in the project root's `.janitor.toml` selects issue `code`.

    Only `ignore` counts: the same file configures memgrep lint, so `select` /
    `per-file-ignores` there must not silence ledger records.

    WHY it swallows every config error: this runs inside a background observer
    (`record()`, the heartbeat). A typo in the owner's config must not stop it, so a
    broken file suppresses NOTHING and the typo is itself reported once as CONFIG-001.
    """
    try:
        root = Path(project_dir) if project_dir is not None else state.project_root()
        cfg = root / ".janitor.toml"
        if not cfg.is_file():
            return False
        lint = tomllib.loads(cfg.read_text(encoding="utf-8")).get("lint", {})
        if not isinstance(lint, dict):
            raise ValueError("`lint` must be a table")
        ignore = lint.get("ignore", [])
        if not isinstance(ignore, list):
            raise ValueError("`lint.ignore` must be a list")
        seen = state_dir_for(project_dir) / CONFIG_ERROR_SEEN_NAME
        for key in _read_lines(seen):
            dedupe.emit_forget(seen, key)  # parses cleanly: a later re-break reports again
        # An empty selector would match every code under startswith semantics.
        return suppression._selects([s for s in ignore if s], code, None)  # noqa: SLF001 -- the shared selector rule
    except Exception as exc:  # noqa: BLE001 -- record() must never raise
        err = f"{type(exc).__name__}: {exc}"
        key = hashlib.sha256(err.encode("utf-8")).hexdigest()[:16]
        try:
            seen = state_dir_for(project_dir) / CONFIG_ERROR_SEEN_NAME
            if dedupe.emit_once(seen, key, "x") is not None:
                record(
                    sev="MEDIUM",
                    code=CONFIG_ERROR_CODE,
                    src="suppression",
                    msg=f".janitor.toml unreadable, nothing suppressed: {err}",
                    project_dir=project_dir,
                )
        except Exception:  # noqa: BLE001 -- reporting the typo is best-effort
            try:
                # why: state.log_line raises OSError (init_state, open, write), RuntimeError (Path.expanduser in log_dir on JANITOR_LOG_DIR) or ValueError (UnicodeEncodeError on a non-UTF-8 session id); the guard keeps is_suppressed() from raising
                state.log_line("findings-surface", "config-error report skipped")
            except (OSError, RuntimeError, ValueError):
                pass
        return False


def _read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def _age_phrase(entry: dict, now: int) -> str:
    """How long ago the finding was MEASURED (TRDD-D6RDPZIU).

    Rendered on every line, unconditionally — never only when the finding is "old enough
    to matter". Shown sometimes, its absence would mean either "fresh" or "no timestamp",
    and a reader cannot tell those apart; that is the same ambiguity one level down
    (`ATOM-ZFUE-H8IZ`).

    A missing or malformed `ts` therefore renders an explicit unknown rather than nothing.
    Entries come off disk where any process could have written them, so this is reachable
    without a bug anywhere in the janitor.
    """
    raw = entry.get("ts")
    if not isinstance(raw, (int, float)) or isinstance(raw, bool):
        return "age unknown"
    delta = now - int(raw)
    # A clock that went backwards (NTP step, a restored file, a hand-edited entry) must not
    # print a negative age as if it were a measurement from the future.
    if delta < 0:
        return "age unknown"
    if delta < 90:
        return "just now"
    if delta < 3600:
        return f"{delta // 60}m ago"
    if delta < 86400:
        return f"{delta // 3600}h ago"
    return f"{delta // 86400}d ago"


def render_line(entry: dict, *, now: Optional[int] = None) -> str:
    """One greppable session line for a ledger entry. Values were sanitized at record
    time, but render defensively anyway — an entry may come off DISK, where any process
    could have written it.

    Carries the measurement's AGE. Without it a finding resurfaced hours later reads as a
    current measurement: on 2026-08-16 a `system-daemon-runaway` line reporting "CPU 390%"
    was surfaced while that process measured 5.3%, and re-running the detector produced
    nothing — the alarm was an old finding in the present tense. The age goes at the END
    because every existing assertion and grep keys on the `[findings] <sev> <code>` head.
    """
    import time  # noqa: PLC0415 -- stdlib, keep module import-light (same as `record`)

    stamp = int(time.time()) if now is None else int(now)
    sev = _clean(entry.get("sev", ""), 12)
    code = _clean(entry.get("code", ""), 24)
    src = _clean(entry.get("src", ""), 32)
    ref = _clean(entry.get("ref", "-"), 24)
    msg = _clean(entry.get("msg", ""), MAX_MSG_CHARS)
    # The human-only directive is applied HERE, at delivery, so it never competes with
    # the finding for the `msg` cap (see `record`). Sanitizing the stored fields first
    # and prepending a MODULE CONSTANT after also means a hostile on-disk entry cannot
    # forge the directive's authority into a position the reader trusts — the marker is
    # ours, the content is theirs, and the two can no longer be confused.
    if entry.get("actor") == HUMAN_ONLY_ACTOR:
        msg = HUMAN_ONLY_DIRECTIVE + msg
    return f"[findings] {sev} {code} ({src}): {msg} — ref {ref} — {_age_phrase(entry, stamp)}"


def record(
    *,
    sev: str,
    code: str,
    src: str,
    msg: str,
    ref: str = "-",
    actor: str = "agent",
    project_dir: str | os.PathLike[str] | None = None,
    now: Optional[int] = None,
    notify: Optional[Callable[[dict], None]] = None,
) -> str | None:
    """THE choke point: record one finding event into the affected project's ledger.

    Returns the rendered drift line iff the affected project is the CURRENT project
    (sink 2 — the caller decides whether to print it), else None. Sink 3 (`notify`)
    is the TRDD-4649ZLE0 seam — invoked best-effort with the entry dict when supplied;
    Phase 5 provides the real push, so today every caller passes None.

    `actor="human"` (TRDD-KU3ERYFX, janitor#234) marks a finding an agent structurally
    cannot act on — the remedy is a GUI toggle or a credential decision only a human at
    the keyboard can perform. Two effects, both DELIVERY properties (never a change to
    the finding's CONTENT):
      * the entry carries `actor: "human"`, and `render_line` prepends
        `HUMAN_ONLY_DIRECTIVE` at delivery so the reading agent's correct move is explicit
        — surface it and stop, not investigate or attempt a fix. Stored as a field rather
        than spliced into `msg` precisely so it stays a delivery property: the directive is
        98 chars against a 120-char `msg` cap, so prefixing the content used to truncate
        the finding down to 22 characters of itself.
      * the drift line is emitted ONCE per distinct (code, content) observation — the
        `dispatch.py` iTerm-alarm hash-ack pattern, generalized here so every caller gets
        it for free. The ledger ENTRY is still always appended (data is never lost, only
        the repeat PRINT is suppressed) — see `mark_surfaced_to_human` /
        `clear_surfaced_to_human` for the stamp that backs this and the never-reported vs
        reported-pending read (`surfaced_to_human_status`).

    Never raises; a failed append returns the sink-2 answer anyway (surfacing beats
    bookkeeping — a finding that reached the session is not lost even if the mailbox
    write failed).
    """
    import time  # noqa: PLC0415 -- stdlib, keep module import-light

    # Owner-ignored codes (.janitor.toml) are never written. WHY HIGH/CRITICAL/ERROR and
    # human-only are exempt: a repository's own file must not be able to silence a
    # security or human-only alert. CONFIG-001 is exempt so a broken config can always
    # report itself (and is_suppressed -> record cannot recurse).
    if (
        code != CONFIG_ERROR_CODE
        and actor != HUMAN_ONLY_ACTOR
        and str(sev).upper() not in NEVER_SUPPRESSED_SEVERITIES
        and is_suppressed(code, project_dir)
    ):
        return None

    # The directive is a DELIVERY property, so it is stored as the `actor` FIELD and
    # applied by `render_line` — NOT concatenated into `msg`. Prefixing the content was
    # self-defeating: the directive is 98 chars and `_clean` caps `msg` at 120, so a
    # human-only finding kept 22 characters of itself and silently lost the rest. The
    # first real caller (dispatch's self-cost alarm) recorded "7d heartbeat cost 5000"
    # with the budget it was measured against truncated away — a finding reduced to a
    # number with nothing to compare it to. Nothing caught it before because the feature
    # shipped (2a6b8edd) with no caller at all, so the cap was never exercised.
    human_only = actor == HUMAN_ONLY_ACTOR
    entry = {
        "ts": int(time.time()) if now is None else int(now),
        "sev": _clean(sev, 12),
        "code": _clean(code, 24),
        "src": _clean(src, 32),
        "ref": _clean(ref or "-", 24),
        "msg": _clean(msg, MAX_MSG_CHARS),
    }
    if human_only:
        entry["actor"] = HUMAN_ONLY_ACTOR
    if _enabled():
        try:
            path = ledger_path(project_dir)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, separators=(",", ":")) + "\n")
            token_meter.trim_log(path, keep_lines=KEEP_LINES, max_bytes=MAX_BYTES)
        except Exception:  # noqa: BLE001 -- the mailbox must never break its writers
            try:
                # why: state.log_line raises OSError (init_state, open, write), RuntimeError (Path.expanduser in log_dir on JANITOR_LOG_DIR) or ValueError (UnicodeEncodeError on a non-UTF-8 session id); the guard keeps record() from raising
                state.log_line("findings-surface", "ledger append skipped")
            except (OSError, RuntimeError, ValueError):
                pass
    if notify is not None:
        try:
            notify(entry)
        except Exception:  # noqa: BLE001 -- the push seam must never break the record
            try:
                # why: state.log_line raises OSError (init_state, open, write), RuntimeError (Path.expanduser in log_dir on JANITOR_LOG_DIR) or ValueError (UnicodeEncodeError on a non-UTF-8 session id); the guard keeps record() from raising
                state.log_line("findings-surface", "notify push skipped")
            except (OSError, RuntimeError, ValueError):  # a failed skip line must not break record() either
                pass
    if human_only:
        content_hash = hashlib.sha256(
            f"{entry['sev']}|{entry['code']}|{entry['msg']}".encode("utf-8")
        ).hexdigest()[:16]
        if not mark_surfaced_to_human(str(entry["code"]), content_hash, project_dir=project_dir):
            return None  # already surfaced this episode — the ledger kept it, the print didn't repeat
    return render_line(entry) if _is_current_project(project_dir) else None


def _surfaced_seen_path(project_dir: str | os.PathLike[str] | None = None) -> Path:
    return state_dir_for(project_dir) / SURFACED_TO_HUMAN_NAME


def surfaced_to_human_key(code: str, content_hash: str) -> str:
    """Stable dedupe key for one (code, content) human-only observation."""
    return f"{code}:{content_hash}"


def mark_surfaced_to_human(
    code: str, content_hash: str, *, project_dir: str | os.PathLike[str] | None = None
) -> bool:
    """Record that this exact human-only observation was surfaced this episode.

    Returns True the FIRST time (the caller should actually emit); False on a repeat
    (already surfaced — dedupe.emit_once's per-episode ack, generalized). Fail-open on
    lock contention (dedupe's own contract): a dropped mark just means one repeat print
    is suppressed a beat later than ideal, never that a NEW observation goes unseen.
    """
    key = surfaced_to_human_key(code, content_hash)
    return dedupe.emit_once(_surfaced_seen_path(project_dir), key, "x") is not None


def clear_surfaced_to_human(code: str, *, project_dir: str | os.PathLike[str] | None = None) -> bool:
    """The underlying condition resolved — forget every stamp recorded under `code` so a
    future recurrence (even with an unchanged content hash) surfaces again.

    Pair this with whatever clears the finding itself (TRDD-KU3ERYFX LIVE INSTANCE #2:
    a `surfaced-to-human` stamp must not outlive the condition it was surfaced for, or
    the ledger shows "reported-pending" for a finding that already resolved itself —
    the exact staleness class TRDD-88ZVEQY7 is about). Best-effort; never raises.

    Returns True iff at least one stamp for `code` was FOUND (and a forget attempted);
    False when none was found or the seen file was unreadable. True is not a success
    signal for the forget itself: `dedupe.emit_forget` reports none and is a no-op under
    lock contention, so a stamp can survive and the caller may act twice (a harmless
    duplicate).
    """
    seen_file = _surfaced_seen_path(project_dir)
    try:
        # A corrupt seen-file must not raise here either: this function is
        # documented as never raising, and UnicodeDecodeError is NOT an OSError,
        # so a corrupt file would escape the except clause and break the
        # caller. Decoding is done on BYTES with an explicit
        # UnicodeDecodeError branch, because a corrupt file's real content
        # is unknown: reading it with errors="replace" yields a WRONG key set
        # (the undecodable bytes become one replacement character), and a
        # wrong key set answers the wrong question — it says the finding was
        # never reported when it may well have been.
        #
        # A CORRUPT FILE IS NOT REWRITTEN HERE, DELIBERATELY, and this
        # differs from `dedupe._read_seen_lines`, which wipes its file. This
        # file records "we told the HUMAN about this finding" and is a
        # DURABLE record; wiping it because it is corrupt would discard the
        # fact that the human was notified, and the finding would then be
        # re-surfaced to a human who already saw it. `dedupe`'s file is an
        # EPISODE LATCH — a transient "already said this" marker — so a
        # corrupt one is discarded and rebuilt. The two are different kinds
        # of record and take different actions on corruption.
        raw = seen_file.read_bytes()
        try:
            lines = raw.decode("utf-8").splitlines()
        except UnicodeDecodeError:
            # Corrupt: the stamps in it cannot be trusted, so answer
            # "unreadable" and let the caller re-surface the finding.
            return False
    except OSError:
        return False
    prefix = f"{code}:"
    keys = [line for line in lines if line.startswith(prefix)]
    for key in keys:
        dedupe.emit_forget(seen_file, key)
    return bool(keys)


def surfaced_to_human_status(
    code: str, content_hash: str, *, project_dir: str | os.PathLike[str] | None = None
) -> str:
    """`"reported-pending"` if this exact (code, content) observation was already
    surfaced this episode, else `"never-reported"` — the ledger's answer to the peer's
    ask (janitor#234): distinguish "surfaced to the human, awaiting their action" from
    "never told anyone at all". Read-only — never mutates the stamp."""
    key = surfaced_to_human_key(code, content_hash)
    try:
        # Same reason as clear_surfaced_to_human: a corrupt seen-file must not
        # raise out of a read-only status query — the caller asks this to
        # decide whether to surface a finding, and an exception there would
        # suppress the finding instead of answering the question. A corrupt
        # file's stamps cannot be trusted, so it answers "never-reported":
        # the finding is re-surfaced rather than silently suppressed.
        raw = _surfaced_seen_path(project_dir).read_bytes()
        try:
            seen = raw.decode("utf-8").splitlines()
        except UnicodeDecodeError:
            seen = []
    except OSError:
        seen = []
    return "reported-pending" if key in seen else "never-reported"


def _read_raw(project_dir: str | os.PathLike[str] | None = None) -> tuple[list[dict], int]:
    """(entries in file order, total file size in bytes). Corrupt lines are skipped —
    the ledger is append-only NDJSON, so one torn write must not hide the rest."""
    try:
        raw = ledger_path(project_dir).read_bytes()
    except OSError:
        return [], 0
    entries: list[dict] = []
    for line in raw.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and isinstance(data.get("ts"), (int, float)):
            entries.append(data)
    return entries, len(raw)


def entries(project_dir: str | os.PathLike[str] | None = None) -> list[dict]:
    """Every readable ledger entry, in file order — a READ-ONLY view.

    WHY (TRDD-IP23RNLY R2): the ledger-to-card detector must judge recurrence over the whole retained
    window, but `unread_entries`/`surface_block`/`advance_cursor` all ACK what they return, which would
    eat the owner's unread state. This wrapper reads the file and touches neither the cursor nor the
    surfaced-to-human stamps, and exposes `_read_raw` without making callers import a private name."""
    return _read_raw(project_dir)[0]


_SEV_RANK = {
    "CRITICAL": 0,
    "HIGH": 1, "ERROR": 1, "MAJOR": 1,
    "MEDIUM": 2, "MED": 2, "WARN": 2, "WARNING": 2,
    "LOW": 3, "MINOR": 3,
    "INFO": 4,
}


def _sev_rank(entry: dict) -> int:
    # Case-normalised (ledger holds `MEDIUM` and `medium`); unknown/missing/non-string ranks 2
    # with MEDIUM so a typo or new level name is never buried under LOW lines.
    sev = entry.get("sev")
    return _SEV_RANK.get(sev.strip().upper(), 2) if isinstance(sev, str) else 2


def _unread_snapshot(project_dir: str | os.PathLike[str] | None) -> tuple[list[dict], int, int]:
    """Read one ledger snapshot, retaining folded event identities across cursor advances."""
    try:
        raw = ledger_path(project_dir).read_bytes()
    except OSError:
        return [], 0, 0
    try:
        cursor = json.loads(_cursor_path(project_dir).read_text(encoding="utf-8"))
        offset, stamp = int(cursor.get("offset", 0)), int(cursor.get("ts", 0))
        pending_keys = cursor.get("pending", [])
        if not isinstance(pending_keys, list) or not all(isinstance(key, str) for key in pending_keys):
            raise ValueError("cursor pending must be a list of event hashes")
        pending = Counter(pending_keys)
    except (OSError, ValueError, TypeError, AttributeError):
        offset, stamp, pending = 0, 0, Counter()
    unread: list[dict] = []
    consumed = newest = 0
    for raw_line in raw.splitlines(keepends=True):
        start = consumed
        consumed += len(raw_line)
        try:
            entry = json.loads(raw_line)
        except (ValueError, UnicodeDecodeError):
            continue
        if not isinstance(entry, dict) or not isinstance(entry.get("ts"), (int, float)):
            continue
        newest = max(newest, int(entry["ts"]))
        key = _entry_key(entry)
        folded = pending[key] > 0
        if folded:
            pending[key] -= 1
        fresh = entry["ts"] > stamp if offset > len(raw) else start >= offset
        if folded or fresh:
            unread.append(entry)
    return unread, len(raw), newest


def _entry_key(entry: dict) -> str:
    """Stable event identity independent of rendering age and ledger byte position."""
    return hashlib.sha256(json.dumps(entry, sort_keys=True).encode("utf-8")).hexdigest()


def unread_entries(
    project_dir: str | os.PathLike[str] | None = None,
    *,
    cap: int = SURFACE_CAP_LINES,
    budget_bytes: int = SURFACE_BUDGET_BYTES,
    exclude_codes: frozenset[str] = frozenset(),
    severity_first: bool = False,
) -> tuple[list[str], int]:
    """(rendered unread lines, capped by count AND byte budget; total unread count).
    Order: NEWEST first by default; with `severity_first`, by severity rank (CRITICAL,
    HIGH/ERROR/MAJOR, MEDIUM/WARN/WARNING and unknown, LOW/MINOR, INFO) and NEWEST first
    within one severity. Read-only — `advance_cursor()` is the separate ack, so a
    surfacing path that crashes mid-print re-surfaces instead of losing entries.

    Cursor semantics: the primary mark is the consumed BYTE OFFSET (exact). When the
    structural trim rewrote the file smaller than the stored offset, the offset no
    longer addresses the same bytes — fall back to the stored newest-surfaced TS
    (entries with ts > cursor ts are unread), so a trim can neither re-inject the
    whole history nor lose the tail. Folded event identities (content hashes) kept in
    the cursor's "pending" list stay unread regardless of offset.

    `exclude_codes` drops entries whose `code` is a member BEFORE counting/capping — the
    janitor#230 owner directive: those codes are still recorded and still ack'd by
    `surface_block()`, they are simply invisible to this read (callers that need the
    full picture, e.g. `/janitor-findings`, pass the default empty set).
    """
    unread, _size, _stamp = _unread_snapshot(project_dir)
    unread = [e for e in unread if e.get("code") not in exclude_codes]
    ordered = list(reversed(unread))
    if severity_first:
        ordered.sort(key=_sev_rank)
    lines: list[str] = []
    used = 0
    for entry in ordered:
        line = render_line(entry)
        if len(lines) >= cap or used + len(line.encode("utf-8")) > budget_bytes:
            break
        lines.append(line)
        used += len(line.encode("utf-8"))
    return lines, len(unread)


def advance_cursor(project_dir: str | os.PathLike[str] | None = None) -> None:
    """Mark everything currently in the ledger as surfaced (the ack). Atomic; never raises.
    Writes no "pending" list, so it also acks every event `surface_block()` had folded —
    the full-ack path `/janitor-findings` uses after showing the whole ledger."""
    try:
        entries, size = _read_raw(project_dir)
        newest_ts = max((int(e["ts"]) for e in entries), default=0)
        payload = json.dumps({"offset": size, "ts": newest_ts})
        state.atomic_write(_cursor_path(project_dir), payload)
    except Exception:  # noqa: BLE001 -- an unacked cursor merely re-surfaces; never crash
        try:
            # why: state.log_line raises OSError (init_state, open, write), RuntimeError (Path.expanduser in log_dir on JANITOR_LOG_DIR) or ValueError (UnicodeEncodeError on a non-UTF-8 session id); the guard keeps advance_cursor from raising
            state.log_line("findings-surface", "cursor advance skipped")
        except (OSError, RuntimeError, ValueError):
            pass


def surface_block(project_dir: str | os.PathLike[str] | None = None) -> str:
    """The SessionStart injection: capped severity-first unread lines + ONE fold line.
    Empty string when nothing is unread (silence — no empty-inbox chatter).
    ≤ ~1 KB by construction (the owner's context-budget constraint).

    `NEVER_SURFACE_CODES` (janitor#230 — account-window telemetry must never be PUSHED
    into an agent's context) is excluded from what gets INJECTED here but still acked
    like a shown entry, so it never piles up into a permanent backlog. Only shown and
    excluded events are acked; folded ones are kept in the cursor's "pending" list.
    `/janitor-findings` reads `unread_entries()` with no `exclude_codes`, so the data is
    never lost, only unpushed.
    """
    unread, size, stamp = _unread_snapshot(project_dir)
    ordered = [e for e in reversed(unread) if e.get("code") not in NEVER_SURFACE_CODES]
    # severity_first: a HIGH must not fold behind newer LOW lines (TRDD-6ESS2MGE).
    ordered.sort(key=_sev_rank)
    lines: list[str] = []
    pending: list[str] = []
    counts: dict[str, dict[str, int]] = {}
    used = 0
    for entry in ordered:
        severity = str(entry.get("sev", "UNKNOWN")).upper()
        count = counts.setdefault(severity, {"unread": 0, "shown": 0, "folded": 0})
        count["unread"] += 1
        line = render_line(entry)
        if len(lines) >= SURFACE_CAP_LINES or used + len(line.encode("utf-8")) > SURFACE_BUDGET_BYTES:
            pending.append(_entry_key(entry))
            count["folded"] += 1
            continue
        lines.append(line)
        used += len(line.encode("utf-8"))
        count["shown"] += 1
    # TRDD-J9ZJ2DAR: the offset acknowledges this snapshot, not unseen appends; pending
    # identities retain only folded events, including duplicates and events surviving trim.
    try:
        state.atomic_write(_cursor_path(project_dir), json.dumps({"offset": size, "ts": stamp, "pending": pending}))
    # why: the ack write can raise OSError (atomic_write: mkdir, write, os.replace) and ValueError (with project_dir None and CLAUDE_PROJECT_DIR unset, state_dir() runs git rev-parse with text=True, and a non-decodable toplevel path raises UnicodeDecodeError); RuntimeError is not raised on this path (no expanduser in state_dir or atomic_write), so it is not caught; json.dumps of ints and a str list cannot raise
    except (OSError, ValueError):  # a failed ack repeats findings rather than losing them
        pass
    if project_dir is None:
        try:
            state.log_line("findings-surface", json.dumps(counts, sort_keys=True))
        # why: narrowed from Exception (B110): log_line raises OSError (filesystem), ValueError (UnicodeEncodeError when CLAUDE_CODE_SESSION_ID holds a non-UTF-8 byte) or RuntimeError (Path.expanduser on JANITOR_LOG_DIR); nothing else on this path
        except (OSError, RuntimeError, ValueError):  # diagnostic failure does not undo a successful ack
            pass
    if pending:
        lines.append(f"[findings] …{len(pending)} older unread — `/janitor-findings` to browse")
    return "\n".join(lines)
