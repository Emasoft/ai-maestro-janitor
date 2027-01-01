# A-1: a second, independent abandonment signal for the runaway guard

Card: TRDD-ZIKYQQY0, item A-0 and A-1.
Repo: <repo>

## Why this change exists

A test that drove the real chore against the real process table made the guard
select pid 29880 as its victim: a LIVE pytest run in this repo, 5675 s old,
belonging to another session and running at that moment. The project's sandbox
guard blocked the signal, so nothing was killed. The attempt is the measurement.

With the age gate relaxed to 0, THIRTY-TWO processes become killable, and the
two largest are a LIVE plugin-validation run (221 MB) and a LIVE pytest run
(184 MB) belonging to other sessions. `pytest` is on the runaway-shape
allowlist because an agent's abandoned test run is a real runaway shape, and a
live pytest run matches that pattern EXACTLY. The shape alone cannot tell them
apart, so today the ONLY thing protecting another session's running work is the
age gate — and the age gate has no floor, so an owner who sets it to 0 to "make
it more responsive" starts killing other sessions' work.

This change adds a SECOND, INDEPENDENT discriminator for "abandoned", so the
guard can no longer be talked into killing live work by a knob.

## The discriminator, settled by MEASUREMENT on the live host (2026-10-20)

The candidate in the card is "reparented to launchd (ppid=1)". MEASURED, that
alone is WRONG: on this host the janitor's OWN launchd keepalive
(pid 11907, `daemon_keepalive_entry.py --keepalive`) and `claude-health-monitor`
(pid 11883) are BOTH ppid=1 and 8.5 h old, and neither is an orphan. ppid=1
means "reparented", which is a necessary but not sufficient condition: launchd
adopts children of ANY exited session, and a deliberately installed
launchd agent is adopted at birth.

The DISCRIMINATOR THAT WORKS is the one the code already has: the ancestry
channel. The rule is:

    A candidate is ABANDONED iff its ancestor chain does NOT reach a live
    `claude` session process.

MEASURED on the live table (2026-10-20, `python3 /tmp/a1_probe2.py`):

| pid | ppid | rss_kb | age_s | claude_ancestor | verdict |
|---|---|---|---|---|---|
| 29880 | 29811 | 453632 | 5675 | 91163 | LIVE — a live `claude` session ancestor |
| 29811 | 29775 | 17696 | 5675 | 91163 | LIVE |
| 20756 | 20714 | 251856 | 715 | 91163 | LIVE |
| 20714 | 20711 | 27376 | 715 | 91163 | LIVE |
| 11907 | 1 | 74224 | 30500 | None | not a session descendant at all |
| 11883 | 1 | 23520 | 30500 | None | not a session descendant at all |

The near-miss process (29880) reaches pid 91163, which is a live
`claude --continue --add-dir /tmp --dangerously-skip-permissions` process. So
the chain is: 29880 -> 29811 -> 29775 -> 91163(claude). The orphan case — a
watcher whose session exited — has ppid=1 and NO claude ancestor, because its
session process is gone.

Note this ALSO explains the reparented-orphan case correctly: a reparented
orphan's parent is launchd (ppid=1), so `claude_ancestor` returns None — the
chain dead-ends. The reparented orphan IS caught, and the live session's work
is NOT.

## What to implement

Add a function to `scripts/lib/runaway_guard.py`:

```python
def is_abandoned(row: ProcRow, ancestry: dict[int, tuple[int, str]]) -> bool:
    """True iff the process has NO live `claude` session ancestor.

    THE SECOND, INDEPENDENT ABANDONMENT SIGNAL (TRDD-ZIKYQQY0 A-1).
    ...
    """
    return claude_ancestor(row.pid, ancestry) is None
```

Then change `is_killable` so that a candidate must be BOTH attributable AND
abandoned, and change `select_victim` to pass the ancestry table through.

Concretely, the current `is_killable` ending is:

```python
    probe = env_probe if env_probe is not None else has_claude_env
    if probe(row.pid):
        return True
    return claude_ancestor(row.pid, ancestry) is not None
```

The NEW ending must be:

```python
    probe = env_probe if env_probe is not None else has_claude_env
    if not (probe(row.pid) or claude_ancestor(row.pid, ancestry) is not None):
        return False
    # ATTRIBUTION alone is not kill-worthiness: the process must also be
    # ABANDONED (no live `claude` session ancestor). ...
    return is_abandoned(row, ancestry)
```

READ THE ACTUAL FILE FIRST (`tldr body scripts/lib/runaway_guard.py --from 620
--to 760 -f text`) — the line numbers above are from the current tree, but the
worker must re-read before editing, and it must use `fastedit` for the edit.

### The critical safety property: a MISSING ancestry table must NOT mean "abandoned"

`claude_ancestor` returns None both when the chain genuinely dead-ends AND when
the ancestry table is EMPTY (the snapshot failed, or the caller passed
`ancestry={}`). If `is_abandoned` treats an empty table as "abandoned", then a
failed snapshot makes EVERY attributed process look abandoned and killable —
the exact opposite of the intent. This is the single most important property of
this change.

So: when the ancestry table is EMPTY, `is_abandoned` must return False (NOT
abandoned — "unknown" is not "abandoned"), which means nothing is killed on a
failed snapshot. A candidate whose chain is present but dead-ends at ppid=1 IS
abandoned.

The cleanest way to distinguish "table missing" from "chain dead-ends": a
genuine dead-end has the candidate's OWN pid present in the table (we know its
ppid) and the walk stopping at ppid<=1 or a missing parent. An empty table
means the candidate itself is absent. So:

```python
def is_abandoned(row, ancestry) -> bool:
    if not ancestry:
        return False          # no table: unknown, never "abandoned"
    if row.pid not in ancestry:
        return False          # this row is not in the table: unknown
    return claude_ancestor(row.pid, ancestry) is None
```

The worker may implement the same semantics differently, but the BEHAVIOUR is
fixed: an empty or partial table must never yield "abandoned" for a process
that the table does not contain.

## A-0: the age gate must have a FLOOR

The card's A-0 says the age gate's shipped 3600 s value "was one minute from
expiring on a live process" and that "the age gate is load-bearing and the knob
has no floor". With A-1 in place the age gate is no longer the ONLY protection,
but the knob still must not be settable to 0. Add a floor constant and clamp
the effective value:

```python
DEFAULT_RUNAWAY_ETIME_S = 3600
MIN_RUNAWAY_ETIME_S = 900   # the knob may be raised, never lowered below this
```

Clamp wherever the effective gate is computed, so a caller passing 0 gets 900
rather than 0. The clamp must be observable in a test: passing
`min_etime_s=0` must still refuse a process younger than the floor.

## What to test (tests/test_runaway_guard.py)

Every new assertion must be MUTATION-VERIFIED: restore the buggy form and
confirm the test FAILS ON THE RULE, not on silence. Remember the three
vacuous tests this card already found — a test must make the clause under test
the ONLY thing that can refuse its subject.

1. `test_a_live_session_ancestor_makes_a_process_not_a_victim` — a process
   whose chain reaches a `claude` ancestor is NOT selected, even with the age
   gate relaxed to 0 and the env probe saying YES. This is the near-miss
   regression, and it is the most important test in the change. Make the
   shape allowlist MATCH the subject (so the allowlist is not what refuses it)
   and make the age gate pass (so the age gate is not what refuses it), so the
   ONLY thing refusing the subject is the abandonment rule.

2. `test_an_orphaned_process_with_no_session_ancestor_is_still_a_victim` — the
   complement: ppid=1, no claude ancestor, env probe YES, old enough → still
   selected. This proves the new rule did not simply disable the guard.

3. `test_an_empty_ancestry_table_never_makes_a_process_abandoned` — with
   `ancestry={}` and the env probe saying YES, a process that is old enough and
   shape-matching is NOT selected. This is the safety property above. It must
   FAIL if `is_abandoned` is written as a bare `claude_ancestor(...) is None`.

4. `test_a_process_absent_from_the_ancestry_table_is_not_abandoned` — the
   partial-table case: a table that contains SOME pids but not the candidate's.

5. `test_the_age_gate_knob_cannot_be_lowered_below_the_floor` — passing
   `min_etime_s=0` must not make a 10-second-old process a victim.

Note: several existing tests pass `ancestry={}` and expect a victim (e.g. the
env-signal tests around line 326, and `test_a_process_attributable_only_by_a_
claude_ancestor_is_selected` at line 645). Those tests will now fail, because
an empty table is not "abandoned". THAT IS CORRECT BEHAVIOUR and they must be
UPDATED to pass a table that contains the candidate's dead-end chain (e.g.
`{pid: (1, "launchd")}`), so the candidate IS abandoned. Read each failing
test, decide whether the OLD expectation or the NEW behaviour is right, and
change the test only where the new behaviour is the correct one. A test whose
subject is refused by an EARLIER clause (shape allowlist, age gate) is
vacuous — fix that too by widening the allowlist inside the test so the
abandonment clause is the only one that can refuse it.

## Also on this card, if you have budget (each is independent)

- A-5: remove the dead `drift_parts` from `scripts/lib/runaway_alert.py` and
  fix its false docstring (it claims an ack mechanism that does not exist);
  remove the unused `REPEAT_S` and `MAX_MSG_CHARS`; remove the unused
  `min_etime_s` parameter from `select_refused_alert` (or actually use it).
- A-8: the compressor docstring must say PROXY, not the thing. The code
  measures "Pages occupied by compressor" as a PERCENTAGE OF PHYSICAL RAM; the
  panic condition was "100% of segments limit", a different quantity.

Do NOT do A-2, A-3, A-4, A-6 or A-7 — they touch other files and other
concerns.

## Constraints

- NEVER `git push`. Do not commit — the main agent stages and commits by name.
- Do not edit any file other than `scripts/lib/runaway_guard.py` and
  `tests/test_runaway_guard.py` (and `scripts/lib/runaway_alert.py` for A-5).
- Card writes go through `trddgrep` only (PRRD G12.1) — but you do NOT need
  to write the card; report the results and the main agent will record them.
- Use `tldr` to read and `fastedit` to write. Do not use `sed -i`, heredocs,
  or the Edit/Write tools.

## Verify before reporting

```
cd <repo>
uv run pytest tests/test_runaway_guard.py -q
uv run ruff check scripts tests
uv run mypy scripts/ --ignore-missing-imports
uvx --with pyright pyright scripts/lib/runaway_guard.py scripts/lib/runaway_alert.py
```

ALL must pass. A clean run of any two proves nothing — the gate runs all three.

## Report

Write ALL detailed output to `docs_dev/a1-second-abandonment-signal.md` and
return ONLY: `[DONE/FAILED] <task> - <one-line result>. Report: <filepath>`.
