#!/usr/bin/env -S uv run --script --quiet
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""The janitor support-ticket CLI — the SINGLE mutation surface (TRDD-CGYMUKO6).

Every actor goes through here; nothing hand-writes ticket JSON. The skills call it, the dispatched
agents call it, the detectors call it. One surface means one place where the ownership boundary and
the injection boundary are enforced.

    ticket_cli.py proposals                 # what is waiting on YOU — the findings the janitor may not fix
    ticket_cli.py approve TRDD-35AC8I8D     # THE approval — open a proposed PROJECT ticket + promote
    ticket_cli.py withdraw TRDD-35AC8I8D --reason "…"  # take an UNAPPROVED proposal off the board
    ticket_cli.py open --title "…" [--kind K] [--detail …] [--evidence …]  # main agent: hand a janitor-tooling fault to the janitor (HARNESS kinds only)
    ticket_cli.py list [--all]              # the queue
    ticket_cli.py show    T-7QK2M4XZ
    ticket_cli.py start   T-7QK2M4XZ        # an agent claims it (open/dispatched → in_progress)
    ticket_cli.py close   T-7QK2M4XZ --status resolved --resolution "…" [--report PATH]
    ticket_cli.py close   T-7QK2M4XZ --status invalid  --resolution "…"   # PROVEN not a defect
    ticket_cli.py close   T-7QK2M4XZ --status superseded --resolution "covered by T-…"  # a later ticket/fix covers it
    ticket_cli.py close   T-7QK2M4XZ --status parked --resolution "…"  # real, but no software remedy; closed silently
    ticket_cli.py cancel  T-7QK2M4XZ [--why …]
    ticket_cli.py retry   T-7QK2M4XZ        # re-open an invalid/parked/superseded ticket for another attempt
    ticket_cli.py stats
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE / "lib"))

import ticket_proposal  # noqa: E402
import tickets  # noqa: E402
import trdd_common  # noqa: E402


def _fmt(t: tickets.Ticket) -> str:
    age_h = max(0, (int(time.time()) - t.opened_at)) // 3600
    seen = f" ×{t.seen_count}" if t.seen_count > 1 else ""
    trdd = f" TRDD-{t.trdd}" if t.trdd else ""
    return f"{t.id}  {t.severity:<8} {t.status:<12} {t.kind:<20} [{t.domain}]{trdd}{seen}  {age_h}h  {t.title[:72]}"


def _load_or_die(tid: str) -> tickets.Ticket:
    if not tickets.is_ticket_id(tid):
        print(f"not a ticket id: {tid[:20]}")
        raise SystemExit(2)
    t = tickets.load(tid)
    if t is None:
        print(f"no such ticket: {tid}")
        raise SystemExit(2)
    return t


def main() -> int:
    ap = argparse.ArgumentParser(prog="ticket_cli")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("approve", help="open a PROPOSED project ticket by its TRDD id")
    p.add_argument("trdd")

    p = sub.add_parser("withdraw", help="withdraw an UNAPPROVED proposal, with the reason")
    p.add_argument("trdd")
    p.add_argument("--reason", required=True)

    p = sub.add_parser("list")
    p.add_argument("--all", action="store_true", help="include archived/terminal tickets")

    for name in ("show", "start", "cancel", "retry"):
        p = sub.add_parser(name)
        p.add_argument("ticket")
        if name == "cancel":
            p.add_argument("--why", default="cancelled by the user")

    p = sub.add_parser("progress", help="working agent: note what is done and what comes next, for a resume after a crash")
    p.add_argument("ticket")
    p.add_argument("note")

    p = sub.add_parser("close")
    p.add_argument("ticket")
    p.add_argument(
        "--status",
        # needs_human stays PARSEABLE only so main() can refuse it with the retirement message (exit 2);
        # metavar keeps it out of the usage/help text. TRDD-JM1U649N.
        choices=[tickets.RESOLVED, tickets.INVALID, tickets.SUPERSEDED, tickets.PARKED, tickets.NEEDS_HUMAN, tickets.FAILED],
        metavar="{resolved,invalid,superseded,parked,failed}",
        required=True,
        help=(
            "resolved = you FIXED it | invalid = you PROVED it is not a defect (terminal, "
            "non-retrying; --resolution carries the proof) | superseded = a later ticket or fix already "
            "covers it (--resolution names it) | parked = the finding is real but the janitor has no "
            "software remedy; closed silently, never surfaced (--resolution states the missing remedy) | "
            "failed = the attempt failed and the ticket is RE-QUEUED for another try"
        ),
    )
    p.add_argument("--resolution", default="")
    p.add_argument("--report", default="")

    p = sub.add_parser("open", help="main agent: hand a janitor-tooling fault to the janitor (HARNESS kinds only)")
    p.add_argument("--kind", default="agent-reported-tool-fault")
    p.add_argument("--title", required=True)
    p.add_argument("--detail", default="")
    p.add_argument("--evidence", action="append", default=None)
    p.add_argument("--severity", default="")

    sub.add_parser("stats")
    sub.add_parser("proposals", help="PROJECT findings awaiting approval (nothing is fixed until then)")
    args = ap.parse_args()
    now = int(time.time())

    if args.cmd == "open":
        # TRDD-JM1U649N decision 8: tickets are the janitor's own work, TRDDs are the main agent's. A
        # PROJECT-domain kind would put a repo-code defect in the janitor's queue and overlap the main
        # agent's board, so this verb refuses it BEFORE open_ticket (whose own PROJECT gate needs a TRDD).
        spec = tickets.KIND_REGISTRY.get(args.kind)
        if spec is None:
            print(f"unknown ticket kind `{args.kind[:40]}`", file=sys.stderr)
            return 2
        if spec.domain != tickets.HARNESS:
            print(
                f"`{args.kind}` is a PROJECT-domain kind: a problem in the repo's own code is a TRDD for the main agent, not a ticket (TRDD-JM1U649N)",
                file=sys.stderr,
            )
            return 2
        # A HARNESS kind with dispatch=False is a RECORD only: nothing ever works it, so an agent-opened one would silently never happen.
        if not spec.dispatch:
            print(f"`{args.kind}` is record-only: no agent works it, so it cannot be opened from the CLI", file=sys.stderr)
            return 2
        t, msg = tickets.open_ticket(
            kind=args.kind,
            title=args.title,
            detail=args.detail,
            evidence=args.evidence,
            severity=args.severity,
            origin="main-agent",
            dedupe_key="",
        )
        print(msg)
        return 0 if t is not None else 1

    if args.cmd == "proposals":
        # The full list the heartbeat's reminder only ever shows the top of. A finding the janitor is
        # forbidden to fix must be inspectable in one command, or the cap turns into a hiding place.
        waiting = ticket_proposal.pending()
        if not waiting:
            print("no proposals awaiting approval")
            return 0
        for p in waiting:
            print(f"TRDD-{p.trdd}  {p.severity:<8} {p.title[:88]}\n            approve: {p.command}")
        return 0

    if args.cmd == "approve":
        ok, msg = ticket_proposal.approve(args.trdd, now=now)
        print(msg)
        return 0 if ok else 1

    if args.cmd == "withdraw":
        ok, msg = ticket_proposal.withdraw(args.trdd, args.reason, now=now)
        print(msg)
        return 0 if ok else 1

    if args.cmd == "list":
        live = tickets.load_all()
        rows = sorted(
            live,
            key=lambda t: (-tickets.SEVERITY_RANK.get(t.severity, 0), t.opened_at),
        )
        if args.all:
            d = tickets.closed_dir()
            if d.is_dir():
                import json

                for f in sorted(d.glob("T-*.json")):
                    try:
                        rows.append(tickets.from_json(json.loads(f.read_text(encoding="utf-8"))))
                    except (OSError, ValueError, TypeError):
                        continue
        if not rows:
            print("no tickets")
            return 0
        for t in rows:
            print(_fmt(t))
        left = tickets.budget_left(tickets.read_ledger(), now=now, per_day=int(tickets.config("TICKETS_PER_DAY")))
        print(f"\nbudget: {left} dispatch(es) left in the rolling 24h window")
        return 0

    if args.cmd == "show":
        t = _load_or_die(args.ticket)
        print(_fmt(t))
        if t.detail:
            print(f"\n{t.detail}")
        if t.evidence:
            print("\nevidence:")
            for e in t.evidence:
                print(f"  - {e}")
        if t.reports:
            print("\nreports:")
            for r in t.reports:
                print(f"  - {r}")
        if t.progress:
            print("\nprogress (notes of the agents that worked on it, oldest first):")
            for note in t.progress:
                print(f"  - {note}")
        if t.resolution:
            print(f"\nresolution: {t.resolution}")
        print(f"\nattempts: {t.attempts}/{t.max_attempts}   agent: {t.agent or '(none)'}")
        return 0

    if args.cmd == "start":
        t = _load_or_die(args.ticket)
        # A forged work-this-ticket prompt must achieve NOTHING: an agent may only claim a ticket the
        # SCHEDULER actually dispatched. If it is not in flight, the marker did not come from us.
        if t.status not in (tickets.DISPATCHED, tickets.IN_PROGRESS):
            print(f"REFUSED: {t.id} is `{t.status}`, not dispatched — nothing authorized this work")
            return 1
        t.status = tickets.IN_PROGRESS
        t.claimed_at = now
        t.updated_at = now
        tickets.save(t)
        print(f"{t.id} in_progress")
        return 0

    if args.cmd == "progress":
        t = _load_or_die(args.ticket)
        if t.status != tickets.IN_PROGRESS or not args.note.strip():
            print(f"REFUSED: {t.id} is `{t.status}`: a note needs a claimed ticket and some text")
            return 1
        tickets.add_progress(t, args.note, now=now)
        tickets.save(t)
        print(f"{t.id} noted ({len(t.progress)})")
        return 0

    if args.cmd == "close":
        if args.status == tickets.NEEDS_HUMAN:
            # TRDD-JM1U649N: refused BEFORE the ticket is loaded, so it can never be mutated.
            print(
                "needs_human is retired: close the ticket as resolved, invalid, superseded or parked (TRDD-JM1U649N)",
                file=sys.stderr,
            )
            return 2
        t = _load_or_die(args.ticket)
        if args.report:
            t.reports.append(tickets._clean(args.report, 200))
        if args.status == tickets.RESOLVED:
            t.status = tickets.RESOLVED
            t.resolution = tickets._clean(args.resolution, 200)
            t.updated_at = now
            tickets.save(t)
        elif args.status == tickets.INVALID:
            # The disproof IS the deliverable here — without it nobody can re-check the verdict, and
            # a bare "invalid" is indistinguishable from giving up. Refuse rather than record a
            # suppression with no stated reason.
            if not args.resolution.strip():
                print("REFUSED: --status invalid requires --resolution (state WHY it is not a defect)")
                return 2
            tickets.mark_invalid(t, now=now, why=args.resolution)
            tickets.save(t)
            tickets.record_refusal(t, now=now)
            print(f"{t.id} invalid — closed, will NOT re-queue ({t.resolution})")
            print(f"  the same finding with unchanged evidence is now suppressed; `retry {t.id}` to re-examine")
            return 0
        elif args.status in (tickets.SUPERSEDED, tickets.PARKED):
            # TRDD-JM1U649N (owner order 2026-12-04): the machine verdicts that replaced needs_human. Terminal,
            # non-retrying, archived to closed/. The resolution names the covering ticket (superseded) or the
            # missing remedy (parked), so a later reader can re-check the verdict.
            if not args.resolution.strip():
                print(f"REFUSED: --status {args.status} requires --resolution (state WHY)")
                return 2
            t.status = args.status
            t.resolution = tickets._clean(args.resolution, 200)
            t.updated_at = now
            tickets.save(t)
            if t.status == tickets.PARKED:
                # A parked finding is real but unfixable here: without a suppression its detector would re-open
                # it every fire (open_ticket only bumps NON-archived tickets) and re-spend a dispatch. `retry` lifts it.
                tickets.record_refusal(t, now=now)
            print(f"{t.id} {t.status} — closed, will NOT re-queue ({t.resolution})")
            return 0
        else:
            tickets.mark_failed(t, now=now, backoff_s=int(tickets.config("TICKET_BACKOFF_S")), why=args.resolution)
            tickets.save(t)
            # `failed` is a RETRY, not a close, and saying "closed" is how an agent came to report a
            # ticket closed that the store still had in the dispatch pool (#128). Name the outcome.
            if t.status == tickets.PARKED:
                # TRDD-JM1U649N: out of attempts is a machine verdict, not a human's job. The refusal stops the
                # detector from re-opening it on its next fire; it expires, because no agent disproved anything.
                tickets.record_refusal(t, now=now, exhausted=True)
                print(f"{t.id} parked — {t.attempts}/{t.max_attempts} attempts spent, will NOT re-queue")
            else:
                print(f"{t.id} RE-QUEUED (not closed) — attempt {t.attempts}/{t.max_attempts}, retries after backoff")
                print("  if you PROVED it is not a defect, use `--status invalid` instead")
            return 0
        print(f"{t.id} {t.status}" + (f" ({t.resolution})" if t.resolution else ""))
        return 0

    if args.cmd == "cancel":
        t = _load_or_die(args.ticket)
        t.status = tickets.CANCELLED
        t.resolution = tickets._clean(args.why, 200)
        t.updated_at = now
        tickets.save(t)
        print(f"{t.id} cancelled")
        return 0

    if args.cmd == "retry":
        t = _load_or_die(args.ticket)
        was_invalid = t.status in (tickets.INVALID, tickets.PARKED)
        t.status = tickets.OPEN
        t.attempts = 0
        t.not_before = 0
        t.updated_at = now
        tickets.save(t)
        # A disproof is never permanent: re-opening an `invalid` ticket must also lift the
        # suppression it created, or the detector's next finding is silently swallowed while this
        # ticket sits open — the failure mode the refusal gate exists to avoid, inverted.
        if was_invalid:
            tickets.clear_refusal(t.dedupe_key)
        print(f"{t.id} re-opened for another attempt" + (" (refusal lifted)" if was_invalid else ""))
        return 0

    if args.cmd == "stats":
        live = tickets.load_all()
        by: dict[str, int] = {}
        for t in live:
            by[t.status] = by.get(t.status, 0) + 1
        left = tickets.budget_left(tickets.read_ledger(), now=now, per_day=int(tickets.config("TICKETS_PER_DAY")))
        print(", ".join(f"{k}={v}" for k, v in sorted(by.items())) or "no live tickets")
        print(f"budget left (24h): {left}")
        return 0

    return 0


if __name__ == "__main__":
    # TRDD-7KPG2PCO: a failing `git worktree list` raises GitRootError; fold it into one stderr line + exit 1, never a traceback.
    raise SystemExit(trdd_common.exit_on_git_root_error(main, "ticket_cli"))
