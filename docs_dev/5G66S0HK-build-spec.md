# TRDD-5G66S0HK — build spec: the runaway-kill daemon

## What to build

A NEW daemon chore that detects host resource exhaustion and kills runaway
processes **attributable to Claude Code**, plus a broadcast of every kill.

Files to create:
- `scripts/lib/runaway_guard.py`  — the pure logic + the host-pressure probe
- `scripts/lib/runaway_alert.py`  — the daemon->session broadcast channel
- `tests/test_runaway_guard.py`   — the tests (see ACCEPTANCE)

Files to modify:
- `scripts/daemon.py`             — new `task_runaway_guard()` + a `Task(...)` entry
- `scripts/lib/harness_backend.py` — add the chore to `GLOBAL_CHORES`
- `scripts/dispatch.py`           — a `_phase_runaway_alert()` that prints the drift line

## HARD CONSTRAINTS (from the card + the owner)

1. **DEFAULT-OFF.** The chore must not run unless
   `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED` is truthy. Absence = host exactly
   as it is today. No other code path, no enabling flag inside memory-guard.
2. **NEVER kill an interactive `claude` session.** Not even when it is the
   largest process on the host. This is the load-bearing safety test.
3. **NEVER kill a Codex / Copilot / LM Studio / other-AI-client process**,
   even one whose ancestor chain reaches a `claude` session.
4. **NEVER kill the janitor's own daemon, its launchd agent, or the janitor's
   own children.** Protected-pid set must include the daemon pid, its parent,
   and the pid of any `launchd` agent whose label is the janitor's.
5. **NEVER kill a process whose ancestry proves it is the USER'S OWN FOREGROUND
   WORK** (a dev server, a `vite` build, a `pytest` run the user started in
   their terminal). See "ATTRIBUTION" below.
6. **AT MOST ONE kill per beat.** Pressure is re-evaluated next beat.
7. **Every kill is BROADCAST** to all sessions as one DESCRIPTIVE drift line
   (never imperative — the codebase has been burned by imperative status lines
   being executed by autonomous readers).
8. **The broadcast payload must be HOST-LEVEL and IDENTICAL for every
   project.** Per the per-project channeling invariant (TRDD-X92VBFNF): the
   payload may name the pid, the process's BASE NAME, its RSS, its age and the
   pressure readings — but NEVER a project path, NEVER a project name, and
   NEVER a command line that carries one. Redact the command line to its base
   name in the broadcast copy. The FULL command line goes only to the daemon's
   own log and to the affected project's own ledger entry.
9. **Kill discipline**: reuse `memory_guard.kill_process(pid)` — SIGTERM, grace,
   SIGKILL. Never kill more than one per beat.
10. **Fail soft.** Any probe failure = NO-OP for that beat. Never kill on
    missing or partial data.

## THE PRESSURE PROBE

The free-memory probe alone cannot see the condition that actually killed the
machine on 2026-10-20 (`100% of segments limit (BAD), 69 swapfiles`). The probe
must read, per beat:
- free memory MB (reuse `memory_guard.free_memory_mb()`)
- swap: total/used/free MB **and the swapfile count**, from `sysctl -n vm.swapusage`
  (measured on this host: `vm.swapusage: total = 0.00M  used = 0.00M  free = 0.00M (encrypted)`)
- compressor pages, from `vm_stat`'s `Pages occupied by compressor`

State machine, all thresholds read from plugin options with sane defaults:
- `healthy`   — free memory above the floor AND swap usage below the swap bar
- `elevated`  — free memory below the floor OR swap usage above the swap bar
- `critical`  — free memory below the floor AND (swap usage above the swap bar
                 OR the swapfile count is at/above the swapfile bar OR the
                 compressor is at/above the compressor bar)

Only `critical` arms the kill path. `elevated` logs and does nothing else.

Option names (each with a default):
- `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED`      (default FALSE — opt-in)
- `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_MIN_FREE_MB`   (default 1024)
- `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_SWAP_USED_MB`  (default 2048)
- `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_SWAPFILES`     (default 32)
- `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_COMPRESSOR_PCT`(default 60)
- `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_RUNAWAY_ETIME_S`(default 3600)
- `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_INTERVAL_S`   (default 120, used by the Task)

Read them with `state.plugin_option(...)` + `state.coerce_int(...)` /
`state.is_truthy_env(...)` — the existing conventions in `scripts/lib/state.py`.

## ATTRIBUTION — MEASURED ON THIS HOST, 2026-10-20

The card's open question (how to tell an agent's runaway from the user's own
work) is settled by the MEASUREMENT below. Use BOTH signals; either is enough
for "Claude-attributable", and NEITHER is sufficient for "killable".

### Signal A — the environment signal (survives reparenting)

A process is Claude-attributable when its OWN environment carries any of:
`CLAUDECODE`, `CLAUDE_PROJECT_DIR`, `CLAUDE_PLUGIN_DATA`,
`CLAUDE_CODE_SESSION_ID`, `CLAUDE_CODE_CHILD_SESSION`.

MEASURED: `ps eww -o command= -p <pid>` shows these on the process's own
environment. Crucially it SURVIVES REPARENTING: pid 49190 (`alcore serve`) has
ppid=1 (reparented to launchd) yet carries 3 such variables. Ancestry alone
misses it; the env signal catches it. Conversely the user's interactive
`claude` sessions carry NONE (they are the parent, not the child).

Read it with `ps eww -o command= -p <pid>` per candidate — NOT for the whole
table (that is far too slow on a 1400-process host). Only the CANDIDATES need
it, and there are few after the shape filter.

### Signal B — the ancestry signal

`state.parse_ps_table(text)` -> `{pid: (ppid, command)}` from
`ps -axo pid=,ppid=,command=`; `state.claude_ancestor_pid(pid, table)` gives
the nearest ancestor whose executable basename is `claude`. Already exists in
`scripts/lib/state.py` (lines 987 / 1046) — REUSE, do not re-implement.

### THE DISCRIMINATOR THAT SOLVES THE CARD'S OPEN QUESTION

The env signal is INHERITED DOWNWARD. A process the user started in their
terminal inherits their shell's environment — which does NOT carry the Claude
variables, because the user typed the command at a plain shell prompt. A
process an AGENT started inherits the agent's environment, which DOES carry
them. Measured on this host:
- `alstore` (pid 737, 4.5 GB) — env sig 2, ancestor chain
  `alstore -> bash ./scripts/drain-raw-bodies.sh -> bash` (reparented to
  launchd). Claude-attributable.
- `alcore serve` (pid 49190, 2.6 GB) — ppid=1, env sig 3. Claude-attributable.
- the user's `claude` sessions (pid 84126 etc.) — env sig 0, and they are
  ancestors, not descendants. NOT attributable, and separately protected.
- iOS Simulator daemons (166 of them, the current CPU storm) — env sig 0,
  no claude ancestor. NOT attributable.
- JumpConnect (161% CPU) — env sig 0, no claude ancestor. NOT attributable.
  (It is the owner's own remote-desktop app — it must never be killed.)

So: **env-signal-present = the agent (or a plugin the agent started) started
this.** That is the discriminator the card could not solve, and it is what
separates an agent's runaway from the user's own foreground work.

## THE KILLABLE SHAPE ALLOWLIST (positive list, required)

Attribution proves RELATEDNESS, never KILL-WORTHINESS. A candidate must ALSO
match a positive allowlist of runaway SHAPES. Keep the list tight — adding a
pattern widens the kill surface.

Baseline (measure the real shapes on this host first, then write the list):
- `agentlenspro statusline` and `aimaestro-statusline-capture.sh` — measured:
  43 statusline processes alive at once during a fan-out, and they are spawned
  by the agent (env sig present, ancestry reaches a claude session).
- `claude plugin update` / `claude plugin marketplace update` / `claude plugin list`
  — the janitor-owned shapes `memory_guard.JANITOR_WORKLOAD_SIGNATURES` already
  lists; REUSE that tuple rather than re-typing the patterns.
- `uv run pytest` / `pytest` invocations whose env carries the Claude signal
  AND whose age exceeds the runaway gate — an agent's abandoned test run.

EXCLUDE by shape even when attributed and huge:
- anything whose command contains `codex`, `copilot`, `lm studio`, `lmstudio`,
  `cursor`, `aider` — the owner's other AI clients, explicitly forbidden.
- an interactive `claude` session (argv[0] basename is `claude`/`claude.exe`
  with no plugin subcommand) — use `memory_guard._CLAUDE_ANYTHING` +
  the janitor's own signature tuple to tell the two apart.
- the janitor daemon itself and `scripts/daemon.py` / `scripts/dispatch.py` in
  any command line.

## THE BROADCAST CHANNEL

Use the `rotator-alert.json` PATTERN, not a write into every project's state
dir. The daemon writes ONE file into the GLOBAL state dir
(`global_state.global_state_dir()`); `dispatch.py` reads it and prints ONE drift
line per session.

- File: `<global_state_dir>/runaway-alert.json`
- Shape: `{"kills": [{"pid": int, "name": str, "rss_mb": int, "age_s": int,
  "reason": str, "readings": {...}, "at": float}], "last_notified": float}`
- `name` = the process's BASE NAME ONLY (never the full command line — see
  constraint 8).
- The drift line is DESCRIPTIVE: e.g.
  `runaway guard: killed pid 1234 node (rss 2100MB, age 7200s) — host swap exhausted (swap 4096MB, 48 swapfiles)`.
  NEVER an imperative, never a bare `@name`, never a project path.
- Print it through `state.sanitize_for_drift_line(...)` so a repo-controlled
  process name cannot mimic a janitor marker.
- Back it off so a standing condition does not reprint every fire: print the
  FIRST kill immediately, then at most once per hour for an unchanged
  (pid, name, reason) signature. Keep a per-project stamp file like
  `_phase_rotator_alert` does (see `scripts/dispatch.py` around line 2186 for
  the exact stamp pattern) — but the STAMP is per-project while the PAYLOAD is
  host-level and identical, which is what makes it legal under TRDD-X92VBFNF.
- The daemon must also write the kill into the AFFECTED PROJECT's findings
  ledger via `findings_ledger.record(sev=..., code=..., src=..., msg=..., ref=...)`
  with the CONSEQUENCE leading (the ledger caps `msg` at 120 chars and cuts hard
  mid-word). The FULL command line goes only to the daemon's own log
  (`state.log_line("daemon", ...)`).

## ACCEPTANCE — the tests, in `tests/test_runaway_guard.py`

Every test must be REAL (no mocks of the behaviour under test). Follow the
existing test conventions in `tests/test_repo_state.py`:
- load the module with `importlib.util.spec_from_file_location` — do NOT pollute
  `sys.path`; the module is at `scripts/lib/<name>.py`
- `import json` at module level, not inside a function

1. A host simulated as SWAP-EXHAUSTED with HEALTHY free memory still reports
   `critical`. (This is the card's clause 2: the free-memory probe alone cannot
   see the panic condition.)
2. An interactive `claude` session is NEVER selected as a victim even when it is
   the LARGEST process on the host. **This is the load-bearing safety test.**
3. A Codex / Copilot / LM Studio process is never selected, INCLUDING one whose
   ancestor chain reaches a `claude` session.
4. The janitor's own daemon and its launchd agent are never selected.
5. A process with the Claude env signal but a shape NOT on the allowlist
   (e.g. a user's dev server) is never selected.
6. A process WITHOUT any Claude signal (no env signal, no claude ancestor) is
   never selected, even if it is the largest process on the host.
7. The env signal is detected on a process whose ppid is 1 (reparented) — the
   case ancestry alone misses.
8. At most ONE victim is selected per call.
9. The broadcast payload contains NO project path: a kill record built from a
   command line containing `/Volumes/.../some-project/tests` must have NO
   `some-project` in the broadcast copy.
10. The kill is NOT performed when the chore is disabled (default-off): with
    `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED` absent, the chore is a no-op.
11. A failing probe (vm_stat or sysctl unavailable) yields NO kill and NO
    state change — fail soft.

MUTATION-VERIFY each count/selection test: restore the buggy form and confirm
the test FAILS on the selection itself, not merely on the guard staying silent.
A test that cannot fail against its defect is worse than no test — the same
lesson the TRDD-03G3CSUU card learned nine times.

## WHERE THINGS LIVE (do not re-implement; read them first)

- `scripts/lib/memory_guard.py` — `ProcRow`, `parse_ps_snapshot`,
  `parse_etime`, `kill_process`, `free_memory_mb`, `JANITOR_WORKLOAD_SIGNATURES`,
  `_CLAUDE_ANYTHING`, `select_victim` (read it for the discipline, do not call it)
- `scripts/lib/state.py` — `parse_ps_table` (line 987), `process_ancestry`
  (1006), `is_claude_command` (1033), `claude_ancestor_pid` (1046),
  `plugin_option` (604), `is_truthy_env` (645), `coerce_int` (708),
  `log_line` (1154), `sanitize_for_drift_line` (1367)
- `scripts/lib/global_state.py` — `global_state_dir()` (116)
- `scripts/lib/findings_ledger.py` — `record(sev=, code=, src=, msg=, ref=)`
  (249). `msg` is capped at 120 chars and cut hard mid-word; `ref` at 24.
- `scripts/lib/rotator_alert.py` — `drift_parts` (328), for the channel shape
- `scripts/dispatch.py` — `_phase_rotator_alert` (2186), for the stamp pattern
- `scripts/daemon.py` — `task_memory_guard` (1041) for the chore's shape, the
  `Task(...)` registry at ~3107-3129, `_INTERVAL_MEMORY_GUARD` at 233
- `scripts/lib/harness_backend.py` — `GLOBAL_CHORES` (100). NOTE:
  `tests/test_harness_backend.py` asserts this dict matches daemon.py's Task
  registry NAME-FOR-NAME and DEFAULT-FOR-DEFAULT, so the new chore must be in
  BOTH or the suite fails.

## VERIFICATION (all four must pass, and the suite is the gate)

```
cd <repo>
uv run pytest tests/test_runaway_guard.py -q
uv run pytest -q
uv run ruff check scripts tests
uv run mypy scripts/ --ignore-missing-imports
uvx --with pyright pyright
```

ALL FIVE. A clean run of any two proves nothing (see CLAUDE.md).

## THE FOUR CLIs (binding — use these, never Read/Edit/Write/sed/grep-for-structure)

- READ a file: `tldr body "<file>" --from 1 --to "$(grep -ac '' "<file>")" -f text`
  (whole file) or `--from A --to B` (a range). `tldr structure <file>` for the
  symbol map. NEVER `cat`/`head`/`sed -n` to read code.
- LOCATE code by meaning: `jgrep "<what it does>" <dir>`
- TRIAGE bulk content for a verdict: `node ~/.claude/skills/quicksilver/scripts/qs.mjs filter|classify|rank|find|ask ...`
- WRITE a file: `fastedit create <path> --content '...'` (or pipe on stdin) for
  NEW files; `fastedit edit <file> --replace <symbol> --snippet @<file>` for
  existing code — you must RESTATE THE WHOLE symbol. NEVER the Edit/Write
  tools, NEVER `sed -i`, NEVER a heredoc redirect.
- After every edit: `fastedit diff <file>`.

## REPORTING

Write ALL detailed output to `docs_dev/5G66S0HK-build-report.md`.
Return to the orchestrator ONLY:
"[DONE|FAILED] <task> - <one-line result>. Report: docs_dev/5G66S0HK-build-report.md"
Max 2 lines of text back. NEVER paste file contents, code blocks, or long lists.

Do NOT commit. The orchestrator stages and commits.
Do NOT push. NEVER `git push` — publishing goes through `scripts/publish.py` ONLY.
