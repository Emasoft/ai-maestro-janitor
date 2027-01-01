# TRDD draft: janitor process reaper (old janitor duplicates + zombies)

Draft for the main agent (design_dev, not a card). Proposed card title: `Janitor process reaper ends stale janitor processes and reports zombies`. task-type: feature.

## Owner order (verbatim, 2026-12-20)

"immediately implement a new chore in the janitor to kill old processes like that or zombie processes of any kind (there is a mod installed that kills zombie processes, but it doesn't do it automatically.. instead the janitor should.. it is called /rest-in-pid .. study it with the mods-expert agent and ask the mods-expert agent to create a mood [mod] for the janitor that do the same thing automatically.. one mod that kills both those old duplicate instances of chron/daemon/background processes, and the zombie processes"

## 1. What /rest-in-pid does (studied: cache 1.0.4 enabled, 1.0.5 present)

- Source: github.com/jwchang0206/rest-in-pid, author Jeong Woo Chang, MIT. Not Emasoft-owned: no issue or PR there.
- Its "zombie" is NOT a defunct process: it is a process a Claude Code session or worktree spawned whose session ended. Evidence, in order: the env the process started with (`CLAUDE_PID`, `CLAUDE_CODE_SESSION_ID`, read with `ps eww`) names a host that is gone or younger than the process; a Bash-tool shell whose shell snapshot was deleted; last, an orphan (ppid = launchd) sitting in a `.claude/worktrees/<x>` folder that is deleted or has no live session.
- Defunct (Z) processes are never signalled: "it goes once its parent does".
- Kill: manual only (a pane button, plus an arm-then-confirm "Kill all"). Re-scans, then `stillSame` (same pid, lstart, command, own uid, not a claude host, not Z, not protected), `/bin/kill -TERM` deepest first, `GRACE_MS` later `-KILL` to what outlived it. Toasts when new zombies appear. That manual step is what the owner wants automated.

## 2. Step 0 answers (mods-tutorial-quickstart)

| Question | Answer |
|---|---|
| Surface | none needed for the job; later, at most a status count and a `/janitor-reap` report command |
| Update frequency | one pass every 600 s |
| Starts on or off | dry-run (logs what it would end); `on` by setting |
| Scope | machine-wide, own uid only |
| Name | `process-reaper` |

Mod or something else: the job is a machine-wide singleton action that matters most when NO session is open (orphans appear when sessions end). A mod runs only inside sessions, once per session, so N sessions would race the same kills. The daemon chore fits the job; a mod is the right home only for the in-session surface.

## 3. The mod is blocked (exact refusal)

`tests/test_secret_shield_wiring_gate.py::wiring_refusal` on `{"modules": ["./nudge/register.ts", "./process-reaper/register.ts"]}` against the live board returns:

`hooks/hooks.json has a 'modules' key, which loads the secret-shield mod, but these blockers of TRDD-2V7OAUPE have not shipped (each needs a column that is both terminal and done): TRDD-3GP0D06D (column 'blocked'), TRDD-KADV0ZO6 (column 'blocked'), TRDD-OT4NW627 (column 'todo'), TRDD-TEP6F3A3 (column 'design')`

Only `["./nudge/register.ts"]` passes. The gate and the shield were not touched.

## 4. Narrowest route taken: a Python library the daemon calls

Implemented (committed by the repo auto-commit hook, not by this agent):
- `scripts/lib/process_reaper.py` (pure planner + guarded executor + machine I/O helpers + `run_once()` for the daemon).
- `tests/test_process_reaper.py` (76 tests, fixtures only, fake signal / ps / lsof / sleep).

Reuses: `runaway_guard.parse_etime`, `runaway_guard.base_name`, `runaway_guard.janitor_own_paths`, `daemon_runaway.parse_cpu_time`, `bg_launch.JOB_RE`, `bg_launch.SESSION_PREFIX`, `bg_launch.SLOT_MAX_AGE_S`, `bg_launch._claude_bin` (pytest-safe), `global_state.daemon_pid/kill_switch_present/global_state_dir`, `launchd_keepalive.data_dir`, `state.plugin_option/log_line`, `exe_path.exe`. One new ps parser: no existing one carries stat, uid and lstart, which the zombie and identity checks need.

### What it ends

| Kind | Shape (script must be the program run, under a janitor root of any installed version or the data dir) | Ends when |
|---|---|---|
| detector | `scripts/detectors/<name>.py --one-shot` | age >= 1800 s, or orphan (ppid 1) and age >= 600 s |
| dispatch | `scripts/dispatch.py` | age >= 3600 s, or orphan and age >= 900 s |
| stub | `dispatcher-stub.py` (data dir) or `scripts/dispatcher-stub.py` | same as dispatch |
| daemon | `scripts/daemon.py`, `scripts/daemon_keepalive_entry.py` | a second one, not the canonical daemon (self / daemon.pid), its ancestors or workers, age >= 600 s; never when no canonical daemon is alive |
| bg ticket session | `claude agents --json`: kind background, name `janitor-<job id>`, cwd under the data dir, not finished | age (younger of name epoch and startedAt) >= 3 h (bg_launch slot limit), not busy / working, and not `blocked` unless the owner opted in; ended with `claude stop <id>` (conversation and worktree kept). `claude daemon --help` says the transient daemon then exits; not observed on this host |

Zombies (stat Z): never signalled. One under a target goes when its parent goes; the rest are reported in one deduplicated line.

### Guards (each mutation-checked, see section 6)

1. Own uid; never pid 0/1, self, the canonical daemon, their ancestors, the daemon's children, or any process naming claude (a whole subtree holding one is skipped).
2. Exact script path under a janitor root, as the program (argv[0], a python with only flags before it, or `uv run` with only flags); an editor or pytest holding the path never matches; a detector without `--one-shot` never matches.
3. Age gates clamped to a 300 s floor.
4. Right before SIGTERM, after a 5 s sample: same pid, lstart, command and parent (a changed member skips the whole group); no CPU used since the plan (unknown counts as work); no open `*.lock` / `*.flock` / `*.lck` (lsof failure or a pid lsof did not answer skips).
5. SIGTERM deepest first; SIGKILL after 15 s only to the same pid + lstart + command.
6. `CLAUDE_PLUGIN_OPTION_PROCESS_REAPER_MODE` = off | dry-run | on, default dry-run, unknown spelling = dry-run, janitor kill switch = off. Every signal and stop is logged every pass; repeated reports only on change.

### Live plan-only probe (no signal sent), 2026-12-20

- Janitor scripts seen: stub, dispatch (uv + python), detectors, canonical daemon 73120; none stale, 0 groups.
- Zombies: 6 of own uid, all under live parents (claude sessions x5, a macos-harness python x1): report only. They are Claude Code / third-party leaks, not janitor-owned.
- Old idle janitor bg sessions: `janitor-T-RVZX688P-1797762859` (ee78220e, ~7 h, blocked) and `janitor-T-0R4PS5KD-1797773686` (52162b16, ~4 h, blocked; holds transient `claude daemon` pid 46611 open). Both are `blocked`, so the reaper leaves them alone until the owner opt-in.

## 5. Decisions for the main agent

1. TRDD-JM1U649N says of an over-age janitor bg session: "It is never killed: it may hold work, and only its owner can tell." The owner order of 2026-12-20 targets that case. Implemented: a `blocked` (parked) session is stopped only with the owner opt-in `CLAUDE_PLUGIN_OPTION_PROCESS_REAPER_STOP_BLOCKED_SESSIONS=1`; `claude stop` keeps the conversation (`claude attach <id>`) and the worktree. Record the supersession on JM1U649N if the owner sets it.
2. Default mode: dry-run (house precedent: fleet-stop, runaway-guard ship inert). The owner said "immediately ... kill": set `CLAUDE_PLUGIN_OPTION_PROCESS_REAPER_MODE=on` in settings.json `env` (the daemon reads the mirror) after one look at the dry-run lines, or change DEFAULT_MODE.
3. Pressure gate: proposed gated (not pressure-exempt); it is cleanup, not the pressure relief path.

## 6. Checklist

| Item | Status |
|---|---|
| rest-in-pid studied, owner named | done |
| gate refusal quoted, gate and shield untouched | done |
| ownership by exact path + parent chain, never by pattern alone | done, tested |
| age floor, never younger than threshold | done, tested |
| never holding a lock / doing work | done, tested |
| never current session / claude / other uid | done, tested |
| SIGTERM then SIGKILL after grace, identity re-checked | done, tested |
| dry-run mode + kill switch | done, tested |
| every kill logged | done, tested |
| zombies never signalled, reported | done, tested |
| no real process touched by tests | done (fakes only) |
| mutation check of every guard | done: 32 mutations, 0 survivors (`reports_dev/mods-expert-developer-agent/mutate_reaper.py`) |
| ruff / mypy / pyright on both files | done, clean |
| daemon chore wired | done: daemon.py Task + interval + import, GLOBAL_CHORES (unabsorbed), blackout pin; 5 related test files pass singly |
| blocked bg sessions | never stopped without `CLAUDE_PLUGIN_OPTION_PROCESS_REAPER_STOP_BLOCKED_SESSIONS=1`, tested |
| installed version dirs found from the staged daemon copy | done (`roots_for`), tested, live plan confirms |
| live end-to-end reap | done on a spawned stand-in (orphaned fake detector + its zombie): TERM, both gone |
| real stale duplicate / transient daemon exit on this host | UNPROVEN (none existed; exit only documented by `claude daemon --help`) |
| mod (in-session surface) | BLOCKED by the gate (section 3) |

## 7. Daemon wiring (APPLIED 2026-12-20, dry-run by default)

- `scripts/daemon.py`: `_INTERVAL_PROCESS_REAPER = _env_interval("CLAUDE_PLUGIN_OPTION_DAEMON_PROCESS_REAPER_INTERVAL", 600)`; `def task_process_reaper() -> None: process_reaper.run_once()`; `Task("process-reaper", _INTERVAL_PROCESS_REAPER, task_process_reaper)` in `_build_tasks` (not background: one ps, one lsof, one `claude agents --json`; worst case ~20 s of sleeps when it acts).
- `scripts/lib/harness_backend.py` `GLOBAL_CHORES`: `"process-reaper": ("CLAUDE_PLUGIN_OPTION_DAEMON_PROCESS_REAPER_INTERVAL", 600)`, unabsorbed (the ai-maestro server has no such chore).
- `tests/test_global_chore_blackout.py`: add `"process-reaper"` to the expected `unabsorbed_chores()` set with its reason.
- `tests/test_harness_backend.py`: the registry/roster parity test then passes unchanged; run it, `tests/test_daemon_task_registry_unique.py` and `tests/test_chore_coordination.py` singly.

## 8. Derived TRDDs to open

- EHT: wire the chore (section 7).
- EHT: `userConfig` entry in `.claude-plugin/plugin.json` for the mode, so the person can set it without editing settings.json.
- Root cause: `dispatch.py` runs detectors with `subprocess.run(..., timeout=)`, which on timeout kills the `uv run` wrapper only; the python under it survives as an orphan. Start detectors in their own session and kill the process group on timeout.
- Root cause: janitor bg ticket sessions reach state `blocked` and sit for hours (two seen today); find what they block on.
- After the gate opens: `hooks/process-reaper/register.ts` as a thin mod. Observe: `session.start` (arm). Do: `$.clock.every(600_000)` to run `uv run --script scripts/process_reaper_cli.py --report` (read-only, needs a small CLI) and `$.ui.status` with the zombie / would-end counts; `$.command.register("janitor-reap")` to show the last report. It never signals anything itself: the daemon stays the only actor, so N sessions cannot race.
