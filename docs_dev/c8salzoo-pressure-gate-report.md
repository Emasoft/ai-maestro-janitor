# C8SALZOO — the host-pressure gate: implementation report

**Card:** `TRDD-20261020_181936+0200-C8SALZOO` (janitor chores must yield to host
pressure and never compete) · **Peer card:** `TRDD-20261020_190756+0200-ZIKYQQY0`
(A-2, A-3, A-4) · **Worker:** lean-worker (this session) · **Date:** 2026-10-20

**Nothing was committed and nothing was pushed.** The main agent stages by name.

---

## 1. What changed

| File | Status | What |
|---|---|---|
| `scripts/lib/host_pressure.py` | **NEW** (278 lines) | The runnable-count probe, the bar, the fail-open rule, the `HostPressure` value object, and (PART 2) the live-process environment reader used by A-2. |
| `scripts/daemon.py` | **MODIFIED** (+278/−) | The gate at the dispatch point, the `Task.pressure_exempt` flag, the `runaway-guard` registration, the episode latch, and the A-2/A-3 ledger changes. |
| `scripts/dispatch.py` | **MODIFIED** (+298/−) | A-4 (the bounded, recency-gated kill stamp) and the detector-path gate for the heavy detectors. |
| `tests/test_host_pressure_gate.py` | **NEW** (992 lines, 22 tests) | The spec's five required tests, plus the A-2/A-3/A-4 assertions and the detector-path assertions. |

**`scripts/lib/runaway_guard.py` and `tests/test_runaway_guard.py` were NOT
touched** — they belong to the concurrent worker (A-0/A-1/A-5). The A-2
environment reader lives in `host_pressure.py` for that reason, with a
`TODO(ZIKYQQY0)` at both ends naming the module it should be folded into once
`runaway_guard.py` is unowned.

### 1.1 The gate lives at the dispatch point, not in each chore

`scripts/daemon.py::_run_due_tasks` is the per-pass structure, so ONE reading is
taken there and handed down. The card's requirement (b) — "the gate must not add
a per-chore probe that costs a subprocess spawn each" — is met by construction,
and a test counts the probes (M20 proves a per-chore probe fails it).

The exemption is the `Task.pressure_exempt` **flag**, not a name comparison. A
name comparison is a string that a future edit can change without anyone
noticing; the flag is visible at the registration site and defaults to "gated",
so a chore added tomorrow is covered without anyone remembering to opt it out.
The card's acceptance clause 3 asked for exactly this ("a chore cannot be added
to the exempt set by accident").

`runaway-guard` is the ONLY exempt chore, and the reason is written at its
registration: it is the mechanism that ENDS host pressure, so a gate that
deferred it whenever the host was busy would suppress the one chore that
exists to relieve the busy — a deadlock, and the 2026-10-20 incident is exactly
when it is needed most.

### 1.2 The signal is the RUNNABLE COUNT, and the card's core-relative bar was REFUTED

The card's acceptance clause 4 asked for a bar "derived from the host's core
count". The spec's own measurement refutes that, and the spec says so: on this
host the load average sits permanently at 13.2x–13.8x the core count and does
not move with the condition the owner described, because macOS's load average
counts uninterruptible-sleep processes. A runnable count is not a rate, so
"cores x N" has no meaning for it.

The bar is therefore a **measured absolute runnable count: 300**
(`DEFAULT_PRESSURE_BAR`), overridable per host with
`CLAUDE_PLUGIN_OPTION_PRESSURE_RUNNABLE_BAR` (a value of 0 or a non-number
falls back to the default — a zero bar would close the gate on every host,
including a calm one).

### 1.3 `ps` state parsing counts the FIRST character

Measured on this host, the distinct `ps -axo state=` tokens are `Ss`, `S`,
`S+`, `R`, `Rs`, `RN`, `R+`, `SN`, `Z`, `U` and `?E`. A comparison against the
WHOLE token would miss `Rs`, `RN` and `R+` — three of the four runnable
spellings — and undercount the pressure signal by roughly a third. Only the
first character decides. M12 proves it.

### 1.4 FAIL-OPEN

An unreadable reading NEVER blocks a chore or a detector. A janitor that
silently stops working because one `ps` call failed is worse than one that runs
a chore during a busy minute. `HostPressure.over` is False for a None count.

### 1.5 The deferral is VISIBLE once per episode

The card's acceptance (6): "a chore that slips to the night is VISIBLE and not
silently starved". The first deferral of an episode is logged with the chore's
name and the reading; the rest of the episode is silent — a per-beat line would
drown the log in exactly the situation the log exists for. The latch is a
PROCESS-LOCAL set, not a file: the episode is a property of this daemon's own
passes, and a file would outlive the daemon and make a NEW daemon's first
deferral look like a repeat. The latch is cleared when the host goes calm, so a
second episode (a busy afternoon, then a busy evening) is announced again.

**The gate never stamps `last-run`**: a deferred chore stays DUE and runs at the
next calm beat. M04 proves it.

---

## 2. A-2 — the kill record lands in the KILLED PROCESS's own ledger

**The defect, as verified by the peer agent:** `findings_ledger.record(...)` was
called with NO `project_dir`, so the finding landed in the ledger of whichever
project the daemon ran against. The daemon has no project of its own, so the
kill landed in the janitor's own mailbox and the affected project never learned
its process had been killed.

**The fix.** The killed process's project is READABLE FROM THE PROCESS ITSELF:
an agent's children carry `CLAUDE_PROJECT_DIR` in their inherited environment.
MEASURED on this host: four live agent-descendant processes carried it, each
pointing at its own project (pids 47214, 47296, 47343, 47521), while the
interactive `claude` sessions carry none.

The read is `ps eww -o command= -p <pid>` — the SAME discipline
`runaway_guard.has_claude_env` uses, with the same caution that only a
`NAME=value` token counts (a bare name is argv). It lives in
`scripts/lib/host_pressure.py::read_process_env`, NOT in `runaway_guard.py`,
because that file was owned by a concurrent worker at the time. The duplication
is explained at both ends with a `TODO(ZIKYQQY0)` naming the module to fold it
into later.

**The fallback.** When the victim carries no `CLAUDE_PROJECT_DIR`, the call
falls back to the CURRENT behaviour (no `project_dir`), which resolves to the
caller's own ledger. The entry is never LOST — it is only in the wrong mailbox,
and the daemon's own log line carries the full command line either way. A
truncated path (one containing a space, which the whitespace-delimited `ps eww`
read cannot carry) is REFUSED rather than written, because a ledger entry
pointing at a non-existent directory is worse than no entry.

**The broadcast was NOT touched.** No project path goes into
`ral.record_kill` / `ral.kill_record` — the host-level channeling invariant
(TRDD-X92VBFNF) forbids it, and `runaway_alert.py` is not this worker's file.

## 3. A-3 — the kill entry is not marked HUMAN-ONLY

**The defect:** `actor="human"` is findings_ledger's HUMAN-ONLY marker meaning
"a remedy an agent structurally cannot perform — surface it to your human and
move on" (TRDD-KU3ERYFX, janitor#234). It also makes the entry exempt from
suppression and prepends a HUMAN-ONLY directive at delivery.

A kill the janitor ALREADY performed is neither human-only nor a directive:
there is nothing to attempt and nothing to re-evaluate, so the directive is a
lie about a finding whose content is "I did it".

**The fix:** the `actor` field is DROPPED, which leaves the ledger's default
("agent") — the accurate reading: the janitor acted, and this is the record that
it did. The severity stays `HIGH`, which is in `NEVER_SUPPRESSED_SEVERITIES`,
so a project's own `.janitor.toml` cannot silence the kill.

**Both halves are tested:** the actor is NOT the human-only marker (M07), AND
the entry is still recorded and still rendered, with no HUMAN-ONLY directive in
the ledger file or in the rendered line.

## 4. A-4 — the printed-kill stamp is bounded and does not replay history

**The defect, as verified by the peer agent, in `scripts/dispatch.py::_phase_runaway_alert`:** the per-session suppression of a re-printed kill is a per-PROJECT stamp file
(`state.state_dir() / "runaway-alert-printed.txt"`) holding the set of kill
signatures (`pid:name:reason`) already printed. Two problems, both real:

1. **THE STAMP WAS UNBOUNDED** — it accumulated every signature ever printed
   and was never trimmed. Past the daemon's own 50-kill retention no entry can
   ever match a live kill again: it is dead weight on a machine that is already
   under pressure.
2. **A NEW SESSION RE-PRINTED THE WHOLE HISTORICAL KILL LIST** — the stamp
   lives in the PROJECT's state dir, so a session that has never seen the kills
   (a fresh project, or a project whose state dir was reset) starts with an
   EMPTY stamp, finds every retained kill "unseen", and prints all of them as if
   they had just happened. The daemon's file is never cleared (there is no ack),
   so the history is permanent and every new project re-plays it.

### 4.1 The bound

The stamp is now capped at `RUNAWAY_ALERT_STAMP_MAX = 50` — the SAME bound the
daemon's own broadcast keeps (`runaway_alert.record_kill` trims to the last 50
kills), so the stamp can never be the larger of the two.

The ORDER is preserved rather than sorted: the caller passes the already-printed
signatures first and the fresh ones after, so the file's line order is the print
order, and the trim (which drops from the front) drops the OLDEST — the ones a
future kill is least likely to match. The old writer SORTED the union, which
destroyed exactly the order the trim needs.

### 4.2 The recency discriminator, and WHY it is a window and not the session start

`kill_record` stamps every kill with `at` (a float epoch), so a kill can be
told apart from another with no session bookkeeping at all:

- a kill NEWER than `RUNAWAY_ALERT_RECENCY_S` (24 h) is **NEWS** — it happened
  while the host was busy and the reader may still be living with it. It is
  printed, once, as a fact.
- a kill OLDER than the window is **HISTORY**. It is NOT printed, and it is NOT
  presented as a current event.

**WHY NOT "newer than the session start":** the session's start is not knowable
here — dispatch.py runs from the cron stub with no hook payload, and the only
session identity it has is `CLAUDE_CODE_SESSION_ID`. A long-lived session open
for hours would then never learn of a kill that happened an hour ago, even
though that session has NEVER seen the line and the killed process may be one
it was about to depend on. The window is about RECENCY, not identity.

**WHY NOT "never print":** the broadcast is HOST-level, and a session that has
never seen the kill DOES need to know the host killed something — the silence
would read as "nothing happened". So a recent kill is printed ONCE, as a fact;
an old one is not printed at all, because re-printing the whole kill history to
every new project is exactly the defect.

**A kill with an unreadable `at`** (missing, or a hand-written record) is NOT
printed: a timestamp that cannot be read is not evidence that the kill is
recent, and printing it would re-introduce the defect through the back door
(M18).

### 4.3 `scripts/dispatch.py` is MINE ALONE for A-4

The peer asked for this to be explicit: this worker did NOT implement the
pressure gate in the detector path's caller in any way that overlaps another
writer — `scripts/dispatch.py` was touched ONLY by this worker, for A-4 and for
the detector-path gate described in §5. No other agent wrote to it during this
task.

---

## 5. The detector path (`scripts/dispatch.py`) — the card's acceptance (5)

The card's acceptance (5) asks that the gate apply in BOTH the daemon's Task
registry AND the per-project heartbeat detectors, **or** that the card state
which path it covers and why the other is exempt. This section is that
statement, in the code where the decision is made.

**BOTH paths are covered, but the detector path is covered SELECTIVELY.**

**WHY THE HEARTBEAT IS NOT GATED AS A WHOLE:** the heartbeat IS the mechanism
that would NOTICE a pressure problem. Gating it would mean the janitor stops
watching exactly when the host is in trouble — the 2026-10-20 incident inverted
into its own cause. So the gate is applied only to the detectors heavy enough
to be worth deferring.

**WHICH DETECTORS ARE HEAVY — MEASURED, not guessed.** Timed on the owner's host
on 2026-10-20 with `python3 scripts/detectors/<name>.py --one-shot`, two runs
each, a 25 s cap:

| detector | seconds (2-run average) |
|---|---|
| `trdd-state-reconciliation` | 25.1 (capped — the real cost is higher) |
| `trdd-drift` | 25.1 (capped — the real cost is higher) |
| `trdd-cross-card-blindspot` | 22.4 |
| `trdd-reminder` | 20.8 |
| `memory-librarian` | 10.9 |
| `worktree-janitor` | 7.3 |
| `memory-maintenance` | 6.7 |
| `memgrep-index-health` | 4.3 |
| everything else | < 2 s |

The bar for membership is **5 s**: a detector under it costs less than the
heartbeat's own tick, so deferring it would cost the janitor a whole heartbeat
interval to save a fraction of a second — a bad trade. A detector over it is
worth deferring: it is the work the owner is complaining about when they say
"the system is too busy".

**THE `host-load` DETECTOR IS EXEMPT** by the same reasoning that exempts the
whole heartbeat: it is the detector that MEASURES the pressure, so gating it
would blind the janitor to the very condition the gate reacts to. It is also
cheap (0.32 s measured), so it is not in the heavy set either.

**THE READING IS TAKEN ONCE PER FIRE**, at the top of the detector loop, and
only when the roster actually holds a heavy detector — so a fire whose roster is
all cheap detectors pays nothing. The gate is FAIL-OPEN, exactly like the
daemon's. A deferred detector STAYS DUE: the gate does not stamp
`last-run-<name>.ts`, so it runs at the next calm beat instead of being skipped
for its whole interval.

---

## 6. The mutation battery

Every new assertion was mutation-verified: the buggy form was restored, the
test was run, and the result recorded. **A test whose subject is refused by an
EARLIER clause is VACUOUS** — this area has already produced three of them in
this repo — so every test here is written so that the clause under test is the
ONLY thing that can refuse its subject.

**24 mutations, 24 CAUGHT.** Every failure was on the RULE — the assertion the
test exists for — never on silence and never on an unrelated error.

| id | the mutation | the test that caught it | failed on |
|---|---|---|---|
| M01 | the gate never defers (the over-bar verdict ignored) | `test_a_chore_is_deferred_when_the_host_is_over_the_bar` | "the chore ran while the host was over the bar" |
| M02 | the exemption is ignored | `test_the_runaway_kill_chore_runs_even_when_the_host_is_over_the_bar` | "the runaway-kill chore was deferred under pressure — that is the deadlock" |
| M03 | fail-CLOSED: an unreadable reading blocks | `test_an_unreadable_pressure_reading_does_not_block_the_chores` | "an unreadable pressure reading blocked a chore" |
| M04 | the deferral stamps `last-run` | `test_a_chore_is_deferred_when_the_host_is_over_the_bar` | "the deferred chore's last-run stamp was written — it would never run again" |
| M05 | the deferral is logged on EVERY beat (no episode latch) | `test_the_deferral_is_logged_once_per_episode_and_not_on_every_beat` | "the deferral repeated on every beat" |
| M06 | A-2: the ledger `project_dir` is dropped | `test_the_kill_record_lands_in_the_KILLED_PROCESS_s_own_ledger` | "the kill record did NOT land in the killed process's own ledger" |
| M07 | A-3: the entry is marked human-only again | `test_the_kill_entry_is_NOT_marked_human_only` | "the kill entry is marked HUMAN-ONLY" |
| M08 | A-4: the stamp is unbounded again | `test_the_printed_kill_stamp_is_BOUNDED` | "the stamp grew to N lines, past the bound of 50" |
| M09 | A-4: the recency discriminator is removed | `test_a_NEW_session_does_NOT_re_print_the_historical_kill_list` | "the HISTORICAL kill was re-printed as a current event" |
| M10 | the named heavy detector leaves the roster | `test_a_heavy_detector_is_deferred_when_the_host_is_over_the_bar` | "'memory-librarian' is no longer a heavy detector" |
| M11 | the gate refuses LIGHT detectors too | `test_a_LIGHT_detector_is_never_deferred_by_the_gate` | "a LIGHT detector was deferred — the whole heartbeat must not be gated" |
| M12 | the probe counts only the whole token `R` | `test_the_runnable_count_probe_counts_every_runnable_state` | "the probe must count R, Rs, RN and R+ — and only those" |
| M13 | the bar is inverted | `test_the_bar_is_the_measured_runnable_count_and_not_a_core_multiple` | "assert True is False" |
| M14 | the episode latch is never cleared | `test_the_deferral_is_logged_once_per_episode_and_not_on_every_beat` | "a SECOND episode was not announced" |
| M15 | A-2: the WRONG env variable is read | `test_the_kill_record_lands_in_the_KILLED_PROCESS_s_own_ledger` | "project_dir was None" |
| M16 | A-4: the recency window is 100x too long | `test_a_NEW_session_does_NOT_re_print_the_historical_kill_list` | "the HISTORICAL kill was re-printed as a current event" |
| M17 | the detector gate's reading is inverted | `test_a_heavy_detector_is_deferred_when_the_host_is_over_the_bar` | "a heavy detector was NOT deferred under pressure" |
| M18 | A-4: an unreadable `at` is printed as "just now" | `test_a_kill_with_an_UNREADABLE_timestamp_is_not_printed` | "a kill with no readable timestamp was printed" |
| M19 | A-4: the stamp stops recording what was printed | `test_a_recent_kill_is_printed_EXACTLY_ONCE_across_fires` | "the kill was re-printed on the second fire" |
| M20 | the probe is taken per CHORE, not per pass | `test_the_pressure_probe_is_taken_ONCE_PER_PASS_not_once_per_chore` | "the pressure probe was taken 6 times for one pass over 5 chores" |
| M21 | the exemption becomes a NAME comparison | `test_the_runaway_kill_chore_runs_even_when_the_host_is_over_the_bar` | "the runaway-kill chore was deferred under pressure" |
| M22 | A-3: the severity leaves `NEVER_SUPPRESSED_SEVERITIES` | `test_the_kill_entry_is_NOT_marked_human_only` | "the kill entry's severity changed: 'LOW'" |
| M23 | the registration drops the exempt flag | `test_the_registry_marks_exactly_the_runaway_kill_chore_as_pressure_exempt` | "the exempt set must be exactly the runaway-kill beat, got []" |
| M24 | A-4: the stamp cap is raised past the asserted bound | `test_the_printed_kill_stamp_is_BOUNDED` | "the stamp grew to N lines, past the bound of 50" |

### 6.1 Five vacuous tests the battery FOUND AND FIXED

This is the part worth the reader's attention: the battery did not just confirm
the tests — it exposed five of them as vacuous, and each was rewritten until the
mutation was caught. Recorded here because the same failure shape is what the
repo's three earlier vacuous tests had.

1. **M08 — the bounded-stamp test was asserting the DAEMON's trim, not the
   STAMP's bound.** The kills were written through `runaway_alert.record_kill`,
   which trims the broadcast to 50 — so the test could only ever deliver 50
   kills, and reverting the STAMP's trim left it passing. **Fixed:** the
   broadcast is now written RAW (200 kills), and the asserted bound is an
   ABSOLUTE 50, not the module's own constant. (M24 — raising the cap to
   10000 — is now caught too.)
2. **M10 — the heavy-detector test picked its subject OUT of the roster it was
   testing.** Emptying the roster emptied the subject, and the test asserted
   about nothing. **Fixed:** the subject is the FIXED name `memory-librarian`
   and its membership is a separate, explicit assertion.
3. **M16 — the recency test computed its subject from the constant it was
   testing.** Widening the window 100x moved the "historical" kill with it and
   the test kept passing. **Fixed:** the kill is TWO DAYS old, so the test does
   not depend on the window's exact value.
4. **M20 — there was NO test for the per-pass probe at all.** The outcome tests
   (run / do not run) cannot see a per-chore probe: the outcome is identical
   either way. **Fixed:** a test that COUNTS the probes across a five-chore
   pass and asserts the count is 1.
5. **M18 — the `at is None` guard looked like a rule but is a TYPE NARROWING.**
   The `except (TypeError, ValueError)` below already refuses an unreadable
   timestamp, so removing the guard changes no runtime outcome — the first
   mutation of it was behaviour-preserving. **Fixed:** the mutation now makes
   the unreadable case fall back to "just now", which the test catches, and
   the guard carries a comment saying it exists for pyright and must not be
   "simplified" away.

---

## 7. The live-host measurement

Script: `/tmp/measure_runnable.py` — **NOT in the repo** (a measurement script
is scratch, and the repo must not grow a file that exists only to measure the
repo). It imports the IMPLEMENTED probe (`host_pressure.read_runnable_count`),
so what it reports is what the gate will see.

```
sample 1/7  runnable=170  bar=300  over=False  (runnable 170 (bar 300))
sample 2/7  runnable=158  bar=300  over=False  (runnable 158 (bar 300))
sample 3/7  runnable=156  bar=300  over=False  (runnable 156 (bar 300))
sample 4/7  runnable=155  bar=300  over=False  (runnable 155 (bar 300))
sample 5/7  runnable=171  bar=300  over=False  (runnable 171 (bar 300))
sample 6/7  runnable=145  bar=300  over=False  (runnable 145 (bar 300))
sample 7/7  runnable=130  bar=300  over=False  (runnable 130 (bar 300))

min=130 max=171 last=130
healthy band on this host: 118-169; the 2026-10-20 incident: 427
bar = 300
```

Seven samples, 20 s apart, over two minutes. The observed band (130–171) sits
inside the healthy band (118–169) and far below the incident (427). The bar at
300 separates them with room on both sides: a host at 427 is over it, a host at
the top of the healthy band is not.

---

## 8. The verification output

### 8.1 The required commands

```
$ uv run pytest tests/test_host_pressure_gate.py -q
......................                                                   [100%]
22 passed in 5.13s

$ uv run pytest tests/test_daemon.py tests/test_harness_backend.py -q
........................................................................ [ 96%]
...                                                                      [100%]
75 passed in 18.60s

$ uv run ruff check scripts tests
All checks passed!

$ uv run mypy scripts/ --ignore-missing-imports
Success: no issues found in 540 source files

$ uvx --with pyright pyright scripts/daemon.py scripts/lib/host_pressure.py scripts/dispatch.py
0 errors, 0 warnings, 0 informations
```

The three checkers are all three because the project's gate runs all three and
**a clean run of any two proves nothing** — mypy caught errors here that pyright
passed, and pyright catches the `scripts/lib/` sibling-import class mypy
structurally cannot.

### 8.2 The neighbouring suites

```
$ uv run pytest tests/test_dispatch_phases.py tests/test_runaway_guard.py \
      tests/test_keepalive_stage.py tests/test_global_chore_blackout.py -q
1 failed, 321 passed in 237.92s (0:03:57)
```

The one failure is `tests/test_runaway_guard.py::test_the_swap_ratio_is_what_the_state_machine_uses`
— **in the CONCURRENT WORKER's file, not this worker's.** It reads the LIVE
host's free memory (bar 1024 MB) rather than a stubbed value, and the host was
momentarily at 430 MB free when the suite ran. Re-run alone afterwards, with
the host at 1942 MB free, it PASSES:

```
$ uv run pytest tests/test_runaway_guard.py::test_the_swap_ratio_is_what_the_state_machine_uses -q
.                                                                        [100%]
1 passed in 2.57s
```

It is a host-dependent flake in `tests/test_runaway_guard.py`, which this worker
was explicitly forbidden to edit. Flagging it for its owner.

### 8.3 A type defect found and fixed during this task

The coordinator's checkers rejected the new module on the same line:

```
scripts/lib/host_pressure.py:204: error: Incompatible types in assignment
  (expression has type "int | None", base class "tuple" defined the type as
  "Callable[[Any], int]")   [mypy]
scripts/lib/host_pressure.py:204:5 - error: "count" overrides method of same name
  in class "tuple" with incompatible type "int | None"
  (reportIncompatibleMethodOverride)   [pyright]
```

**Cause:** `HostPressure` is a `NamedTuple` and the field was named `count`;
`tuple` already has a `count` METHOD, so the field overrides it with an
incompatible type.

**Fix:** the field is RENAMED to `runnable` — a rename, not a compatibility
shim, no `# type: ignore`, no alias property. The project's rule is "fail fast,
no compatibility shims, one version of the code". The name is load-bearing for
the build, and the docstring says so, so the next agent does not "simplify" it
back.

**Renaming a NamedTuple field is a signature change** (the fields are
positional), so every construction site and every attribute read moved
together. There was exactly ONE construction site outside the module — the
test helper — and it is positional, so it did not need to change; its
parameter was renamed for clarity anyway. All three checkers were re-run and
are clean (§8.1).

A second type defect was found and fixed in the same pass: pyright rejected
`float(at)` where `at` is `Unknown | None`. The fix is an explicit
`if at is None: continue` narrowing, with a comment saying it is a TYPE
NARROWING rather than a second rule — so nobody removes it.

---

## 9. The spec's behaviour, and where this implementation departs from it

The spec's behaviour is binding; where the code and the spec disagreed, the code
won for line numbers and call shapes. Two places deserve an explicit note.

**9.1 The card's core-relative bar was REFUTED by the spec's own measurement.**
Acceptance clause 4 asked for a bar "derived from the host's core count". The
spec's measurement section shows the load average pinned at 13x the core count
on this host regardless of load, and the spec itself says the bar is not
core-relative. The bar is therefore a measured absolute runnable count (300),
overridable per host. This is the spec's own instruction followed, not a
departure from it — but the card text and the implementation differ, so the
card should be corrected to match.

**9.2 The DETECTOR PATH is gated SELECTIVELY, not as a whole.** The spec says:
"Do NOT gate the whole heartbeat — the heartbeat IS the mechanism that would
notice a pressure problem" and "apply the gate to those [detectors heavy
enough to warrant it]". Both are followed: the heavy set is derived from a
MEASUREMENT (the table in §5), not a guess, and the heartbeat itself is not
gated.

**9.3 The spec's file list allowed `scripts/dispatch.py` "only if you implement
the detector-path gate". The detector-path gate IS implemented there, and A-4
also required it.** `scripts/dispatch.py` was touched only by this worker.

---

## 10. What was NOT done, and why

- **No TRDD card was written.** The card's acceptance (5) asks that the card
  state which path the gate covers and why the other is exempt. The reasoning is
  in the CODE COMMENTS where the dispatch-path decision is made (§5, in
  `scripts/dispatch.py`), and §5 of this report is the text the main agent can
  paste into the card. The prompt states the main agent records the card text.
- **Nothing was committed and nothing was pushed.** The main agent stages by
  name.
- **`scripts/lib/runaway_guard.py` and `tests/test_runaway_guard.py` were not
  touched** — concurrent-writer scope. The A-2 env reader was placed in
  `host_pressure.py` instead, with a `TODO(ZIKYQQY0)` naming where it belongs.
- **`scripts/lib/harness_backend.py` was not changed** — no new chore was added
  to the Task registry, so there was nothing to mirror there. `runaway-guard`
  was already in `GLOBAL_CHORES`.
