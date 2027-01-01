# A-1 spec — the abandonment signal becomes POSITIVE owner liveness (TRDD-ZIKYQQY0)

The design is settled by `docs_dev/advisor-abandonment-polarity.md` (ADVISOR, 2026-10-20) and by
the card's own section 'THE DESIGN CONSULT RETURNED'. Implement EXACTLY that. Do not invent an
alternative.

## WHAT IS BEING REPLACED

Today (uncommitted working tree):

    def is_abandoned(row, ancestry) -> bool:
        if not ancestry: return False
        if row.pid not in ancestry: return False
        return claude_ancestor(row.pid, ancestry) is None

`claude_ancestor` matches the parent's first whitespace-delimited token's basename against
exactly `("claude", "claude.exe")` — CASE-SENSITIVE, lowercase-only.

THE DEFECT: "abandoned" is the NEGATION of the attribution channel. The attribution clause is
`if not (probe(row.pid) or claude_ancestor(...) is not None): return False`, so a process
attributed BY ancestry can never be a victim — the ancestry channel is incapable of producing a
kill. And the rule is "kill unless PROVEN Claude-owned", which is the INVERSE of the owner's
directive. MEASURED: Claude Desktop is installed on this host as a binary named `Claude`
(CAPITAL C) — `ls /Applications/Claude.app/Contents/MacOS` — so a live Desktop session's
descendants have no `claude`-named ancestor and read as ABANDONED.

ROOT-WALKING IS REFUTED ON macOS and MUST NOT BE BUILT. Every long-lived tree roots at
`launchd` (pid 1), which is exactly where a dead session's children are REPARENTED. "Walk to the
root, is the root Claude-family?" answers "no" for precisely the processes the feature exists to
kill.

## THE MECHANISM: `CLAUDE_PID`

MEASURED on this host, one `ps eww -axo pid=,command=` read:

  * `CLAUDE_PID` is a POSITIVE descendant→session pointer. It SURVIVES reparenting.
  * The set of owner pids is STABLE; the COUNT of processes carrying a pointer is NOT (68, 74,
    94 across three reads minutes apart) — never quote the count as a host property.
  * NINE owner pids point at a process ALIVE with `comm` exactly `claude`:
    53551, 27435, 33461, 91163, 65246, 91843, 84126, 71925, 57726.
  * EXACTLY ONE owner pid (20716) is ABSENT from the process table (`ps -p 20716` exits 1), with
    FOUR descendants still running: 13033 (`tsx server.mjs`, RSS 27 MB, age 12:20), 13145
    (`node --require .../ai-maestro/...`, RSS 433 MB), 13160 and 13167 (`esbuild --service`).
    All four carry `CLAUDE_PID=20716` and `CLAUDE_CODE_SESSION_ID=cf5ac927-…`.
  * There is also a template artefact: the literal token `CLAUDE_PID={v}` — a pid of `{v}` — and
    a `CLAUDE_PID=[0-9]*` inside a shell command line. NEITHER is a pointer.

`CLAUDE_PID` is NOT in `CLAUDE_ENV_MARKERS` (runaway_guard.py:136). It must be read as a PARSED
VALUE, not a boolean marker.

## THE RULE

    Abandoned := the Claude owner of this process is POSITIVELY IDENTIFIED
                 AND its target is PROVABLY DEAD.

Owner resolution, in order:
  1. the parsed `CLAUDE_PID` from the process's own environment;
  2. else the nearest `claude`-FAMILY ancestor (case-insensitive basename, so `Claude`
     Desktop counts);
  3. else UNKNOWN.

Owner liveness is a THREE-CASE check, not two. `kern.maxproc` is 16000, so pids ARE recycled:

  (a) owner pid ABSENT from the process table  => owner DEAD      => ABANDONED
  (b) owner pid PRESENT and its name is a Claude-family name => ALIVE => REFUSE
  (c) owner pid PRESENT but its name is NOT Claude-family => the pid was RECYCLED, the real
      owner is gone, but the pointer can no longer prove it => UNKNOWN => REFUSE

Case (c) is a safety requirement, not a nicety: a liveness test alone sees "pid exists" and
concludes "session alive", so the orphan is refused forever and the guard reads as inert — the
exact symptom this card has been fighting. NEVER treat case (c) as (a).

UNKNOWN owner => NEVER abandoned => REFUSE the kill. Every unknown fails SAFE.

## THE IMPLEMENTATION

### 1. `CLAUDE_FAMILY_EXECUTABLES` + a case-insensitive family test

Add a module-level tuple of the Claude-FAMILY executable basenames — `claude`, `claude.exe`,
and the Desktop binary `Claude` (which the case-insensitive comparison covers). The comparison
is `os.path.basename(words[0]).lower() in {name.lower() for name in CLAUDE_FAMILY_EXECUTABLES}`.

`claude_ancestor` must use it. So must any new owner-name test. Do NOT change
`_CLAUDE_ANYTHING` (the interactive-session regex) beyond what the item below says — it is a
DIFFERENT check, and the interactive check is the one that protects the session the user types
into.

### 2. `CLAUDE_PID` — parsed, never boolean

Add a new module constant `CLAUDE_PID_ENV = "CLAUDE_PID"` — it is NOT added to
`CLAUDE_ENV_MARKERS`, because a boolean marker test cannot read a VALUE.

Add a sibling to `has_claude_env`:

    def read_claude_pid(pid: int) -> Optional[int]:
        """The parsed CLAUDE_PID owner pid carried by the LIVE process `pid`,
        or None."""

Read it with the SAME `ps eww -o command= -p <pid>` discipline as `has_claude_env` — the
environment comes back appended to the command line — and match only a `NAME=value` TOKEN
(a bare `CLAUDE_PID` with no `=` is part of the argv and is ignored, exactly as in
`has_claude_env`).

THE VALUE MUST BE A REAL PID. Reject:
  * a non-numeric value (`{v}` — the template artefact);
  * a value that is not a plausible pid (must be a positive int, `<= kern.maxproc`-ish; use
    `1 < value < 2**31` and reject anything else);
  * a value equal to the process's own pid (a self-pointer is not an owner).

### 3. `claude_owner_pid` — the resolution, in order

    def claude_owner_pid(row, ancestry, *, owner_probe=None) -> Optional[int]:
        """The Claude owner pid of `row`, or None when the owner is UNKNOWN."""

  1. `owner_probe(row.pid)` (default: `read_claude_pid`) -> parsed value, if any;
  2. else `claude_ancestor(row.pid, ancestry)` — the case-insensitive-family version;
  3. else None.

`owner_probe` is an INJECTION SEAM, exactly like `env_probe`, so the rule is testable without a
subprocess per row. Its default must be the real `read_claude_pid`.

### 4. `owner_state` — the THREE-CASE liveness test

    def owner_state(owner_pid: int, liveness_probe=None) -> str:
        """One of "dead", "alive", "unknown"."""

  * `liveness_probe` (default: the real probe) returns, for an owner pid, one of:
      - the owner pid's `comm` NAME if the pid is PRESENT (or None if the pid is ABSENT);
      - the injection seam mirrors that shape: it returns the name string, or None for absent.
  * absent (None) => "dead";
  * present AND the name is Claude-family (case-insensitive) => "alive";
  * present AND the name is NOT Claude-family => "unknown" (RECYCLED).

The real liveness probe: `ps -p <pid> -o comm=` (a single pid, no subprocess storm). If the
call fails, returns non-zero, or returns empty output => the pid is ABSENT => "dead". If it
returns a name => PRESENT.

### 5. `is_abandoned` — the new contract

    def is_abandoned(row, ancestry, *, owner_pid=None, owner_probe=None,
                     liveness_probe=None) -> bool:
        """True iff the Claude owner of this process is POSITIVELY IDENTIFIED
        and PROVABLY DEAD.

        Every UNKNOWN (no owner identified, or a RECYCLED owner pid) is NOT
        abandoned — the kill is refused.
        """

  * owner = `owner_pid` if given, else `claude_owner_pid(row, ancestry, owner_probe=owner_probe)`;
  * if owner is None => return False (UNKNOWN => never abandoned);
  * state = `owner_state(owner, liveness_probe)`;
  * return state == "dead".

The ancestry table is no longer consulted for "is there a claude ancestor" as a NEGATIVE test.
The EMPTY-TABLE rule survives in a different form: an empty table means the ancestry FALLBACK
cannot resolve an owner, and the env pointer still can. Do not return "abandoned" merely
because a table was empty.

### 6. `is_killable` — the reordering

The clause sequence, each a refusal (each fails SAFE):

  1. protected pid -> refuse.
  2. janitor's own installation -> refuse.
  3. ownership NOT PROVEN (no Claude env marker AND no claude-family ancestor) -> refuse. This
     stays a hard gate and stays where it is, BEFORE the shape and age gates.
  4. forbidden client (name list) -> refuse.
  5. interactive `claude` / Claude Desktop session -> refuse.
  6. shape allowlist -> refuse if not matched.
  7. age gate (floor `MIN_RUNAWAY_ETIME_S`) -> refuse if too young.
  8. owner NOT POSITIVELY IDENTIFIED -> refuse (UNKNOWN).
  9. owner ALIVE -> refuse.

and the kill happens only when every clause passed AND the owner is PROVABLY DEAD.

Clause 3 is the "PROVEN Claude-owned" half of the directive and it must remain a hard gate. The
ENV PROBE is an INHERITANCE test, so a process started by a foreign client from a Claude-spawned
shell inherits the markers and is indistinguishable by that channel alone — the forbidden-client
list is what refuses the NAMED ones, and the shape allowlist is what bounds the rest. Do not
weaken clause 3.

The current code's clause 7 is

    if not (probe(row.pid) or claude_ancestor(row.pid, ancestry) is not None): return False

Keep it, but with the case-insensitive family test.

### 7. `select_victim` — thread the new seam

Add `owner_probe=None` and `liveness_probe=None` parameters, defaulted to the real
`read_claude_pid` and the real liveness probe, and pass them through to `is_killable`.

### 8. `gemini` joins the forbidden list

MEASURED: `gemini` (Google's CLI, /opt/homebrew/bin/gemini -> gemini-cli/0.46.0) was RUNNING on
this host as pid 65811 with RSS 152 MB, carrying `CLAUDE_PID=20716` — the DEAD owner — plus
`CLAUDE_CODE_CHILD_SESSION=1` and `CLAUDE_CODE_ENTRYPOINT=cli`. It is NOT in
`_FORBIDDEN_EXECUTABLES`. Under a WIDENED shape allowlist (which the usefulness goal needs) its
shape — a `node` process running a foreign AI client under a dead owner — is exactly what the
widened list would match, so the name entry is a SAFETY entry.

IT IS NOT RUNNING NOW (measured 2026-10-20 23:5x: no `gemini` in the process table) — that is
irrelevant to the correctness of the rule; the rule must be right for the population that
appears.

### 9. The forbidden-list comment must stop contradicting itself

The comment on the `late` entry says the list is "the ONLY protection" AND that it is "a LOWER
BOUND, not a closed set". The two sentences contradict, and the "ONLY" is FALSE: the age gate,
the shape allowlist, the ownership gate and the owner-liveness test also refuse. Rewrite the
comment so it says what is true: the list is a LOWER BOUND on the set of foreign clients the
owner forbade, and it is a DEFENCE IN DEPTH, not the only defence — with the measured `gemini`
case named as the reason a missing entry is a SAFETY bug once the shape list widens.

### 10. The A-2 env reader moves OUT of `host_pressure.py`

`scripts/lib/host_pressure.py` PART 2 holds `read_process_env(pid, name)`. It is A-2's
post-kill env read, and A-2 IS PULLED OUT OF THE PRESSURE-GATE SCOPE (it stays an OPEN FINDING
on TRDD-ZIKYQQY0, to be reworked with the environment captured BEFORE the kill). DELETE the
PART 2 section from `host_pressure.py` and the module's PART-2 docstring paragraphs, and delete
`read_process_env` if it has no other caller. The new `read_claude_pid` in `runaway_guard.py` is
a DIFFERENT function with a DIFFERENT purpose and it lives in `runaway_guard.py`.

### 11. `swapfile_total_matches_count` and `swapfile_size_bytes` — CALL THEM OR DROP THEM

MEASURED: they are defined in `runaway_guard.py` and referenced only by their own test. Either
wire the cross-check into the decision path (so a swapfile count that does not match the swap
total is treated as UNKNOWN) or delete both functions and their test. Choose ONE and do it
completely. Recommended: WIRE IT — `read_swap` already returns `(used, total, count)`, so
`read_swap` can verify `count * per_file_size == total` and return None for the count when the
cross-check fails. A count that disagrees with the total is not a count.

### 12. The `select_refused_alert` age floor — REMOVE IT

MEASURED: both the kill path and the alert path receive `min_etime_s = 3600`, so the alert path
silently gained a 1-hour age floor it never had, and it now refuses to report a 9 GB
`codex --serve` that is 10 seconds old — precisely the "enormous but young" case the alert
exists for. The alert path has NO kill surface, so the floor's stated purpose (bounding the KILL
surface) does not apply to it. REMOVE the age filter from the alert path and remove the
`min_etime_s` parameter from `select_refused_alert` and its call site.

### 13. `compressor_segment_pct` must be CONFIGURABLE, like every other bar

MEASURED: `host_pressure` takes it as a parameter defaulting to 90, but the DAEMON does not pass
it, so the bar is in effect at 90 and only its configurability is missing. The daemon reads
every other bar from `state.plugin_option(...)`. Add a plugin option for the segment bar
(`CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_COMPRESSOR_SEGMENT_PCT`) and pass it, exactly as the
other bars are passed.

### 14. `select_refused_alert` — widen it to EVERY refusal, with a reason

The advisor's Step 6: today the alert selects only processes refused by `is_forbidden_client` or
`is_interactive_claude`. Widen it to the largest process refused by ANY kill-path clause, and
carry the REASON. On this host `alcore serve` at 1 545 MB is the largest real hog and the guard
would be SILENT about it. The reason must be a short stable token, not a free-text sentence.

Do this ONLY IF it does not require restructuring the kill path's clause evaluation into a
reason-carrying API. If it does, the minimum acceptable change is: add a function that returns
`(row, reason)` for the largest refused row, where the reason is computed by evaluating the
clauses in the same order as `is_killable` — WITHOUT changing `is_killable`'s own behaviour.

### 15. THE FIXTURE — a test that can actually fail

The advisor's Step 0 and the card's own measurement: this host has NO long-lived
shape-matching process, so any test written against a live host snapshot is VACUOUS. Build the
fixture from a SYNTHETIC process table.

The required fixture, all four properties at once:
  * CLAUDE-OWNED (carries `CLAUDE_PID` pointing at an owner pid);
  * ORPHANED (the owner pid is ABSENT — case (a));
  * LONG-LIVED (older than the age gate);
  * SHAPE-MATCHING (its command matches a `RUNAWAY_SHAPES` pattern).

and THE RULE MUST SELECT IT. The shape allowlist must therefore be widened to include the
MEASURED real orphan shapes: `tsx server.mjs`, `node --require`, `esbuild --service`. Use
patterns tight enough that they cannot match a foreign client's process by accident — and note
that `gemini` under a dead owner is exactly the kind of process a widened `node` pattern would
match, which is why item 8 is in this spec and not optional.

Widening the shape list makes the guard USEFUL for the first time on this host; the fixture
test is the proof that the polarity fix and the widening together produce an observable
change. A fix that produces NO observable change in killable count is what a wrong fix looks
like.

## THE TESTS THAT MUST EXIST, EACH ABLE TO FAIL

Build the fixtures from SYNTHETIC tables, not from a live host. Use the `owner_probe` and
`liveness_probe` seams so no test spawns a subprocess.

  1. `test_a_claude_owned_orphaned_shape_matching_process_is_selected` — the fixture above;
     assert `select_victim` returns it. FAILS on the current code (the ancestry channel cannot
     attribute it, so clause 7 refuses it).
  2. `test_a_process_whose_claude_owner_is_alive_is_refused` — the owner pid is present with
     name `claude`; every other clause passes; assert NO victim. This is the one the old rule
     broke, and it must be expressible with the age gate at its floor.
  3. `test_a_recycled_owner_pid_is_unknown_and_never_abandoned` — the owner pid is PRESENT but
     its name is NOT Claude-family (e.g. `codex`); assert NOT abandoned and NO victim. FAILS if
     the liveness test is two-case.
  4. `test_an_unknown_owner_is_never_abandoned` — no `CLAUDE_PID`, no claude-family ancestor;
     assert NOT abandoned.
  5. `test_a_claude_desktop_ancestor_is_recognised_case_insensitively` — the chain's root is a
     process named `Claude` (CAPITAL C); assert the owner resolves to it. FAILS on the current
     case-sensitive test.
  6. `test_a_claude_desktop_session_is_never_a_victim` — a `Claude`-rooted chain whose owner is
     ALIVE; assert no victim.
  7. `test_a_gemini_process_is_never_a_victim` — a `gemini`-named process with a DEAD
     `CLAUDE_PID` owner, shape-matching, long-lived; assert no victim. Proves the forbidden
     list is load-bearing for safety.
  8. `test_a_recycled_owner_pid_never_reads_as_dead` — the explicit case-(c) assertion, spelled
     out separately from test 3 so its intent is legible.
  9. `test_the_template_artefact_is_not_an_owner_pointer` — the literal value `{v}` and a
     non-numeric value are rejected by the parser; assert `read_claude_pid`'s parser returns
     None for them. Use a PARSER-level seam so the test does not need a live process.
  10. `test_the_alert_path_reports_an_enormous_but_young_process` — the 9 GB / 10-second case;
        assert the alert path reports it. FAILS with the 1-hour floor in place.

EXISTING TESTS that will need updating, because the semantics changed: every test that asserts
`rg.is_abandoned(row, ancestry)` is True or False against a bare ancestry table. The new
`is_abandoned` needs an owner pid, so those assertions must supply one (an owner probe or an
`owner_pid=` argument) and the test bodies must be re-read — a test that still passes for the
wrong reason is a test that no longer proves anything. Read each one and decide, per test, what
it was actually proving.

## WHAT MUST NOT CHANGE

  * `MIN_RUNAWAY_ETIME_S` (900) and its floor semantics.
  * `is_janitor_own` (A-6) and its path/label checks.
  * The interactive-session refusal.
  * The forbidden-client matching discipline (executable position, path SEGMENT, never a bare
    substring; `lm studio` spelled both ways) — add `gemini`, change nothing else.
  * `has_claude_env`'s `NAME=value`-token discipline.
  * `host_pressure`'s segment-pool arm and the swapfile-count-by-FILE reading (A-7/A-8) — they
    are CORRECT and are landing in the same tree; leave them alone.
  * The pressure gate itself (`host_pressure.py` PART 1, `daemon.py`'s deferral logic,
    `dispatch.py`'s detector gate) — a CONCURRENT worker owns those files. Do not touch
    `scripts/daemon.py`'s pressure logic or `scripts/dispatch.py`.

## THE CHECK

Run ALL FOUR, and paste the real output:

    uv run ruff check scripts tests
    uv run mypy scripts/ --ignore-missing-imports
    uvx --with pyright pyright
    uv run pytest -q

The publish gate runs all three linters, and a clean run of any two proves nothing.

MUTATION-VERIFY these three, one at a time, and show that each breaks a named test:

  M1 — make `owner_state` return "dead" for case (c) (a RECYCLED owner) instead of "unknown";
       `test_a_recycled_owner_pid_is_unknown_and_never_abandoned` MUST fail.
  M2 — make the Claude-family basename test case-SENSITIVE again (drop `.lower()`);
       `test_a_claude_desktop_ancestor_is_recognised_case_insensitively` MUST fail.
  M3 — make `is_abandoned` return True when the owner is None (UNKNOWN);
       `test_an_unknown_owner_is_never_abandoned` MUST fail.

A mutation that no test catches means the test is vacuous — say so in the report rather than
shipping it.

## REPORT

Write `docs_dev/a1-polarity-report.md` with: what changed per file, the four linters' real
output, the pytest summary, the three mutations with the test each one broke, every EXISTING
test you changed and WHY (with the old assertion and the new one), and anything you found and
did NOT change, with the reason.

REPORTING RULES:
- Write ALL detailed output to `docs_dev/a1-polarity-report.md`.
- Return to the orchestrator ONLY: "[DONE/FAILED] <task> - <one-line result>. Report: <filepath>"
- NEVER return code blocks, file contents, long lists, or verbose explanations to the orchestrator.
- Max 2 lines of text back to the orchestrator.

## TOOLING — MANDATORY

Use these CLIs, not the harness tools:

  * `tldr` — read and locate code. `tldr structure <file>` for a file's shape,
    `tldr body "<file>" --from A --to B -f text` for a line range,
    `tldr search "<what it does>" <dir>` to find code by meaning,
    `tldr impact <symbol> <dir>` for who depends on a symbol.
    Whole-file read: `tldr body "<file>" --from 1 --to "$(grep -ac '' "<file>")" -f text".
  * `jgrep` — locate code by what it DOES, before opening many files.
  * `node ~/.claude/skills/quicksilver/scripts/qs.mjs` — bulk judgment over many files.
  * `fastedit` — EVERY write. `fastedit edit <file> --replace <symbol>` to replace a symbol,
    `fastedit insert <file> --after <symbol>` to insert after one,
    `fastedit create <path>` for a new file (pipe the content on stdin).
    NEVER use sed -i, perl -pi, a heredoc redirect, or a python rewrite one-liner.
    `fastedit diff <file>` after every edit; `fastedit undo` to step back.

Plain `grep -n` for an exact identifier is fine.

## HARD CONSTRAINTS

  * Do NOT run `git add`, `git commit`, `git push`, or any git write. The orchestrator commits.
  * Do NOT touch `design/` — the TRDD cards are written by the orchestrator, via `trddgrep` only.
  * Do NOT touch `scripts/daemon.py`'s pressure-gate logic, `scripts/dispatch.py`, or
    `scripts/lib/host_pressure.py`'s PART 1. A concurrent worker owns them. You MAY edit
    `host_pressure.py`'s PART 2 (the `read_process_env` removal) if and only if the concurrent
    worker has not already done it — CHECK FIRST with `git diff scripts/lib/host_pressure.py`,
    and if the worker is mid-edit, leave PART 2 alone and REPORT it instead of racing.
  * `scripts/lib/runaway_guard.py`, `scripts/lib/runaway_alert.py` and
    `tests/test_runaway_guard.py` are YOUR files alone.
  * The `tests/test_runaway_guard.py` file currently has a HOST-DEPENDENT test (one that reads
    the live host's free memory and failed at 430 MB free). Fix it so it does not depend on the
    host's state at run time.
