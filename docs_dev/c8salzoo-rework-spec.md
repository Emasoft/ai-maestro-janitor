# REWORK SPEC — the host-pressure gate, after the adversarial review (TRDD-C8SALZOO)

The review fork returned **do not land as-is**. Its findings were checked against the tree; the
verdicts below are the ones I verified myself. This spec is the exact change to make. It is a
SPEC, not a plan: every item is a concrete edit.

**DO NOT TOUCH** `scripts/lib/runaway_guard.py`, `scripts/lib/runaway_alert.py`,
`tests/test_runaway_guard.py` — they carry a REFUTED implementation that is deliberately HELD
uncommitted. Do not commit anything. Do not touch git at all.

## FILES IN SCOPE

- `scripts/lib/host_pressure.py` — remove PART 2 entirely (the `read_process_env` helper and
  its section banner). The module becomes a pressure probe and nothing else.
- `scripts/daemon.py` — the gate, the latch, the registry flags.
- `scripts/dispatch.py` — the detector-path gate.
- `tests/test_host_pressure_gate.py` — the tests.

## ITEM 1 — REMOVE A-2 COMPLETELY (the review's strongest reason not to land)

The kill record's project directory is read from the killed process's OWN environment, AFTER
the process was killed. A terminated pid is gone from the process table or is an unreaped zombie
with an empty argv, so the read ALWAYS returns None in production: the feature is a no-op that
its own test mocks into working. The test stubs `read_process_env` to return a value for a pid
that was never killed, so it asserts the plumbing and not the behaviour.

Delete, in full:

- the `victim_project = _victim_project_dir(victim.pid)` line and the `project_dir=victim_project`
  kwarg in the `findings_ledger.record(...)` call in `task_runaway_guard` — the call goes back to
  the pre-A-2 shape (no `project_dir` kwarg, so the entry lands in the janitor's own ledger,
  which is the guaranteed-writable one);
- the whole `_victim_project_dir` function and its docstring;
- the PART 2 section of `scripts/lib/host_pressure.py` (`read_process_env` and its banner), and
  the `Path` import it alone needed — `os` and `subprocess` are still used by the probe, so check
  before removing anything;
- the two A-2 tests in `tests/test_host_pressure_gate.py`:
  `test_the_kill_record_lands_in_the_KILLED_PROCESS_s_own_ledger` and
  `test_a_victim_without_a_project_falls_back_to_the_current_behaviour`, and the
  `victim_project` parameter plus the `read_process_env` stubbing inside the `_run_the_kill_beat`
  helper.

A-2 stays an OPEN FINDING on TRDD-ZIKYQQY0, to be reworked on its own with the environment
captured BEFORE the kill. It is not dropped.

## ITEM 2 — KEEP A-3, BUT FIX THE TEST TO EXERCISE THE SUPPRESSION PATH

Dropping `actor="human"` is CORRECT and stays: a kill the janitor already performed is not a
remedy an agent must surface to a human, and the marker makes the delivery line say
"HUMAN-ONLY — surface this to your human and move on" about a finding whose content is "I did it".
The severity stays `HIGH`, and `HIGH` is in `NEVER_SUPPRESSED_SEVERITIES` (findings_ledger.py:55),
so a project's own `.janitor.toml` still cannot silence it.

But the current test asserts `captured[0]["sev"] in fl.NEVER_SUPPRESSED_SEVERITIES` — a membership
check on a CONSTANT, not an exercise of the path the claim rests on. Rewrite it to write a
`.janitor.toml` in the victim's project that suppresses the `RUNAWAY-KILLED` code, then assert
the entry is STILL written to the ledger file. The suppression path is findings_ledger.py:293-300
(`is_suppressed(code, project_dir)`), gated on `actor != HUMAN_ONLY_ACTOR` and
`sev not in NEVER_SUPPRESSED_SEVERITIES` — so with `actor` absent and `sev == "HIGH"` the entry
must survive. Read `is_suppressed` and the `.janitor.toml` format before writing the test; use
the format the repo's own tests use, not a guess.

## ITEM 3 — KEEP A-4 (the printed-kill stamp)

The bounded stamp and the recency window stay as they are. `state.atomic_write(target, value)`
exists at scripts/lib/state.py:253 with exactly that signature (the review's finding 15 is
REFUTED), and it raises only `OSError` from the filesystem calls, so the existing
`except OSError` is adequate — do not widen it to `Exception` on the review's say-so.

One honesty fix: the A-4 docstring says the stamp's union is written so "nothing already
printed is re-printed". Do NOT reintroduce a "never LOST" wording anywhere in A-4's comments —
that claim belonged to A-2 and goes away with ITEM 1.

## ITEM 4 — FIX THE HOST-DEPENDENT TEST (the review's finding 5)

`test_the_pressure_probe_is_taken_ONCE_PER_PASS_not_once_per_chore` passes `pressure=None`, so
the pass takes the REAL reading from the LIVE host, and then asserts `ran["n"] == 5` ("the chores
did not run — the pass is broken"). On a host with >=300 runnable processes — the exact condition
the feature exists for, and this host has reached 427 — the five chores are correctly deferred
and the test FAILS. It is a deterministic failure whenever the host is busy, not a flake.

Fix, with no seam change: `monkeypatch.setenv("JANITOR_RUNNABLE_COUNT", "130")` before the call.
`read_pressure()` then returns 130 without spawning `ps`, the five chores run deterministically,
and the probe is STILL taken exactly once — the count, which is what the test asserts, is
unaffected.

## ITEM 5 — THE OAUTH CHORES GET THE SAME REASONING AS THE KILL CHORE (finding 7)

`oauth-rotator-tick` is `own_thread=True` and is skipped by the main loop before the gate is
reached, so it was never at risk. But `oauth-rotator-supervisor` and `oauth-recovery` ARE
main-loop chores and ARE currently deferrable. The rotator is the mechanism that keeps a session
ALIVE — the same anti-starvation argument that makes the runaway-kill beat exempt applies to it:
a busy host is exactly when a session is most likely to run out of usable accounts.

Mark BOTH `oauth-rotator-supervisor` and `oauth-recovery` with `pressure_exempt=True`, with the
reason written at their registration site, next to the existing `runaway-guard` exemption. Do NOT
mark `oauth-rotator-tick` (it is `own_thread` and the main loop never dispatches it; marking it
would be a false claim about a path that does not exist). Update
`test_the_registry_marks_exactly_the_runaway_kill_chore_as_pressure_exempt` — it asserts the
exempt set is exactly `["runaway-guard"]`, so it must now assert the new set, and the test's
name and docstring must say what it actually asserts.

## ITEM 6 — HYSTERESIS ON THE EPISODE LATCH (finding 10)

`_clear_pressure_deferrals` clears the WHOLE latch on the first calm reading, so a host hovering
at 299/300 alternates busy -> announce -> clear -> busy -> announce, and the once-per-episode
discipline fails exactly in the band where it matters.

Add a hysteresis band: the latch is cleared only when the reading is below a LOWER threshold
than the bar — e.g. `bar * 0.7` — so a reading between 0.7*bar and bar does NOT clear the
latch. A reading that is `None` (unreadable) must NOT clear it either: an unreadable reading is
not evidence of a calm host, and fail-open here means "do not change the latch". Put the lower
threshold in `scripts/lib/host_pressure.py` next to `DEFAULT_PRESSURE_BAR` as a named constant
(`DEFAULT_PRESSURE_CLEAR_FRACTION`, or whatever name reads best), make it a fraction of the bar
so it moves with the bar, and expose it on the `HostPressure` object so the daemon does not
recompute it. `HostPressure` is a `NamedTuple` and its fields are POSITIONAL — the field is
named `runnable` NOT `count` because `tuple` already has a `count` method and overriding it
breaks mypy AND pyright. Keep that name.

Also fix `_clear_pressure_deferrals(tasks, pressure)`: it takes `tasks` and NEVER USES it, and
its docstring claims "the latch is cleared only for the chores that are no longer deferred, so a
chore that stays deferred keeps its 'already said it' state" — which is NOT what the code does
(it clears all of them). Either implement the per-chore behaviour the docstring describes, or
delete the `tasks` parameter and rewrite the docstring to match the code. The docstring must
never describe behaviour the code does not have. Prefer rewriting the docstring to match the
code, and state plainly WHY the whole-latch clear is acceptable.

## ITEM 7 — NO THUNDERING HERD (finding 9)

"the gate NEVER stamps last-run: the chore stays DUE and runs at the next calm beat" means a
chore deferred for twelve hours runs at the FIRST moment the host dips under the bar — all the
deferred chores at once, in one pass. A brief dip during an incident therefore releases the
entire backlog simultaneously, which is the opposite of what the owner asked for.

Mitigation, using the state that already exists: the latch set IS the list of deferred chores.
On a calm beat, release AT MOST ONE chore from the latch per pass; the others stay in the latch
and are released on subsequent calm passes, one per pass. A chore that is NOT in the latch is
never gated, so the ordinary path is unaffected. A pass that releases one must also record that
it released one, so the next pass knows there is more to release.

Write the rule down where the gate is implemented, with the reason. If you find a cleaner
formulation that keeps the latch as the single source of truth, use it — but the observable
behaviour must be: after an episode, the deferred chores come back ONE PER CALM PASS, not all at
once. Add a test that defers three chores, goes calm, and asserts that ONE ran and the other
two are still deferred.

## ITEM 8 — THE DETECTOR PATH: MOVE THE GATE AFTER THE DUE-CHECK, AND LOG ONCE PER FIRE (finding 11)

Two defects in `scripts/dispatch.py`:

(a) The gate is evaluated BEFORE the detector's own due-check. `_run_detector` returns early
when `not _detector_is_due(name, interval)` (dispatch.py:1472). So on a busy host the log claims
a detector was "deferred" when it may not have been due at all — a false statement in the log a
human reads when asking "why did this not run?".

Fix: check DUE FIRST, and only then consult the pressure gate. The gate must not stamp the
last-run stamp (so a deferred detector stays due), but it must not REPORT a deferral for a
detector that was not going to run anyway. The cleanest shape is to move the due-check OUT of
`_run_detector` into the caller, or to add an explicit "is this detector due?" helper the
caller uses before the gate — whichever you choose, the detector must still not run and must
still not stamp last-run.

(b) The gate logs `host-pressure: deferring detector '<name>' under host pressure` on
EVERY fire for EVERY heavy detector. The daemon path has a whole documented discipline against
exactly this ("a per-beat line would drown the log in the exact situation the log is for"). The
heartbeat runs from a fresh process each fire, so a process-local latch does not help there.

Fix: log ONCE PER EPISODE, not once per fire and not once per detector. A file-based episode
stamp in the project's state dir is the mechanism (the daemon's `runaway-alert-printed.txt` is
the existing precedent for a file-based stamp in the state dir). A file that outlives the process
is correct HERE precisely because the heartbeat is a fresh process each fire — the daemon path's
reason for using a process-local set does not apply to it. The line must name how many
detectors were deferred and the reading.

## ITEM 9 — THE HEAVY ROSTER: ASSERT THE REAL ROSTER, NOT THE CONSTANT (finding 6)

The review's claim that the heavy roster might be dead code is REFUTED — I checked the real
`_DETECTORS` roster (78 entries) and all eight heavy names are in it. But the TEST still only
asserts the constant against itself, which is the same "roster emptied -> subject emptied"
vacuity the worker already fixed once in this file. Add an assertion that the heavy set and the
real roster INTERSECT (and, ideally, that every heavy name is a real roster entry). Extract the
roster from the module at test time rather than hardcoding a copy of it. Also remove the
redundant double assertion of `"memory-librarian" in dispatch._PRESSURE_HEAVY_DETECTORS` (the
review's finding 16) — the same expression twice adds nothing.

Also: the probe in `dispatch.py::main` is taken when the roster holds ANY heavy detector, but
the loop then skips detectors that do not run in the harness (`_detector_runs_in_harness`). If
the only heavy detector in the roster is one the harness skips, the fire still pays a `ps` spawn
for a reading it never uses (the review's finding 19). Only take the probe for a heavy
detector that would actually run in this fire.

## ITEM 10 — STATE THE "PAUSE" HALF THE DIRECTIVE ASKS FOR, AND WHY IT IS NOT COVERED (finding 8)

The owner directive says "never execute them when the system is under pressure ... and PAUSE them
as soon as the system becomes too busy again". The implementation prevents STARTING a chore; a
chore already RUNNING is never paused, and no reading is taken during it.

Implementing mid-chore cancellation is a separate change and is OUT OF SCOPE here. But the
coverage gap must be STATED in the code where the gate is, and in the card — a silent gap
between the directive and the change is the kind of thing the next reader mistakes for a
complete implementation. Write it plainly: the gate governs LAUNCH, not INTERRUPTION, and why
(pausing a running detector means killing a child process mid-write, which is its own decision
with its own risks).

## ITEM 11 — A MIS-SET BAR MUST NOT BE INVISIBLE (finding 12)

The fail-open contract covers an UNREADABLE reading. It does nothing for a MIS-SET BAR, which is
the more likely failure: 300 is one measurement of one instantaneous quantity on one host. If a
host's healthy baseline is above 300, the gate is permanently on and every chore is starved,
and the only symptom is one log line per episode in a log nobody reads.

Cheap mitigation, in scope: on the FIRST calm beat after an episode, log a SUMMARY line that
carries how long the episode lasted and how many chores were deferred during it. That gives a
reader the signal — "the gate was closed for 6 hours" — without building a supervisor
subsystem. The full supervisor (a finding of its own when the host pressure is high for an
unusually long time) is a SEPARATE change and is NOT in scope; say so.

## WHAT MUST NOT CHANGE

- The pressure signal stays the RUNNABLE COUNT, not the load average. The measurement that
  settled it is on TRDD-C8SALZOO and in `scripts/lib/host_pressure.py`'s docstring.
- The bar stays a MEASURED ABSOLUTE COUNT (300), env-overridable, with its scope recorded.
- FAIL-OPEN stays: an unreadable reading NEVER blocks a chore.
- The probe stays ONE `ps` CALL PER PASS on the daemon path.
- `host_pressure.py`'s `HostPressure.runnable` field keeps its name (the `tuple.count`
  clash is load-bearing for mypy AND pyright).

## THE CHECK

Run all of these and report the output:

    cd <repo>
    uv run ruff check scripts tests
    uv run mypy scripts/ --ignore-missing-imports
    uvx --with pyright pyright
    uv run pytest -q

The project's publish gate runs ruff AND mypy AND pyright, and a clean run of any two proves
nothing.

Then run a MUTATION check on the three behaviours that were wrong in the review:
1. remove the `pressure_exempt` flag from `oauth-rotator-supervisor` -> its test must FAIL;
2. set the hysteresis lower threshold to 0 (so any calm reading clears the latch) -> the
   once-per-episode test must FAIL;
3. change the release cap from one-chore-per-calm-pass to all-at-once -> the herd test must FAIL.

Report each mutation's result. A mutation that does NOT fail its test is a test that cannot
fail, and this repo has produced several of those.
