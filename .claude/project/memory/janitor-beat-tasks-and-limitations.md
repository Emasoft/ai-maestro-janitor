---
name: janitor-beat-tasks-and-limitations
description: "what is the heartbeat rate / is the heartbeat cadence still adaptive or fixed / which heartbeat settings do nothing / which daemon chores run on this machine / how often does the janitor run each task / daemon beat cadences and intervals / list of periodic daemon tasks / why did my user-scope plugin take up to an hour to update / can the per-session heartbeat update user-scope plugins / the single-writer limitation / why the fleet is excluded from auto-update / how fast does a global disarm reach every session / which beats are opt-in / the heartbeat keeps telling me to resume an agent I stopped / pending agents nag after TaskStop / how do I clear a pending agent entry / dynamic heartbeat tiers fast mid slow / user-plugins-update stamp frozen / who updates user scope plugins now / where did the plugin sweep go / why is marketplace-refresh missing / is marketplace-refresh retired / UserPromptSubmit hook timed out after 2s / why did my hook time out under load / the heartbeat cron is now staggered offset-59/N / never parse cron with startswith slash-star / is the external_clear next-fire fix landed yet — the janitor's two-clock schedule and its known limitations"
ocd: 2026-07-12
lmd: 2026-12-27
metadata:
  node_type: memory
  type: project
  tier: component
  globs:
    - "scripts/daemon.py"
    - "scripts/dispatch.py"
    - "scripts/lib/heartbeat_cadence.py"
publish-globally: false
---

# Janitor beat tasks + limitations

The janitor runs on **two independent clocks**. Knowing which clock owns a job —
and its cadence — explains every "why did X take so long to happen" question, and
the **single-writer limitation** is the reason a whole class of work is on the
slow clock at all. This is the component page under [[janitor-architecture]]; read
that hub first for the two-tier model, then this for the exact schedule + limits.

## The two clocks

- **Clock A — the per-session heartbeat** (project scope): a `CronCreate`, one per
  project, fires a fresh Claude turn. Runs the project-scoped detectors and surfaces
  drift + resume/renew/reload markers. Silent when nothing drifts. **It is
  SESSION-SCOPED, by platform design** — Claude Code scheduled tasks live in the
  current conversation, are restored only on `--resume`/`--continue`, and auto-expire
  after 7 days; there is **no** parameter that outlives the session. The heartbeat
  therefore CANNOT survive a Claude restart on its own, and the SessionStart re-arm
  nudge + the `[janitor-renew]` marker are not workarounds for a bug — they ARE the
  survival mechanism.[^cron-session-scoped]
- **Clock B — the global daemon loop** (`daemon.py`): ONE machine-wide singleton,
  loop ceiling **60 s**. Each tick runs every DUE `Task` (`Task.is_due()` gates on
  its interval; `Task.run()` stamps `<name>.last-run.ts` unconditionally in
  `finally`, so a stale stamp = "not running", never "silently failing").

A job is on Clock B (not A) precisely when it is a **user/global-scope mutation**
that N concurrent sessions must not each run — the single-writer invariant below.

## Clock A — heartbeat cadence (one fixed schedule; TRDD-BRHJHWW0)

The heartbeat has ONE schedule per project. `arm_prepare.resolve_cron` takes the first of these:
the project's `.janitor/state/desired-cadence.cron` (written by hand only), the setting
`heartbeat_cron`, the default `*/15 * * * *`. `_stagger` then moves it by an offset that belongs to
the project, so the armed cron reads `<offset>-59/15 * * * *` and the sessions of one machine do not
all fire in the same minute. The real gap is the period PLUS the jitter of the cron.[^2]

Nothing re-arms it in the middle of a session. `[janitor-renew]` comes only when the armed cron is
`heartbeat_renewal_threshold_days` old (default 6), before the platform's 7-day expiry. A longer
period costs less, and it also means a longer wait after a rate limit, because the same cron is the
wake-up. The adaptive tiers this page described until 2026-12-27 are gone, and nothing reads the
settings that steered them (TRDD-0K6I0TS8). [^9]

## Clock B — the daemon beat tasks (`_build_tasks`)

Every periodic daemon Task, its DEFAULT interval, and what it does. Each interval is
overridable via its `CLAUDE_PLUGIN_OPTION_DAEMON_*_INTERVAL` env var. [^1]

| Task | Interval | Purpose / opt-in |
|---|---|---|
| `fleet-plugins-update` | 21600 s (6 h) | update every enabled PROJECT- and LOCAL-scope plugin in every project of the machine. |
| `version-update` | 21600 s (6 h) | janitor self-update when GitHub is ahead of the cache; sets the reload flag. |
| `oauth-rotator-supervisor` | 600 s (10 min) | OAuth-rotator governance and alerts. **No-op unless `/janitor-auto-manage-oauth-on`.** |
| `oauth-rotator-tick` | 60 s | refresh the LIVE OAuth credential. **No-op unless opted-in AND a real `claude` is running.** |
| `oauth-recovery` | 120 s (2 min) | finish a recovery after a rate limit that the session hook started and may not have completed. |
| `memory-guard` | 120 s (2 min) | OOM guard: one cheap free-memory read; the process snapshot and the kill only run under real memory pressure. |
| `runaway-guard` | 60 s | end runaway processes. **Off unless `CLAUDE_PLUGIN_OPTION_RUNAWAY_GUARD_ENABLED`.** |
| `process-reaper` | 600 s (10 min) | end stale janitor script processes and report zombies. |
| `spawn-watch` | 900 s (15 min) | sample process starts for 20 s and tell the culprit of a storm. |
| `herdr-recovery` | 60 s | free sessions in Herdr terminals that are stuck on a usage-limit wait. |
| `session-liveness` | 120 s (2 min) | fleet guardian: recover a frozen, cron-dead or version-mismatched session from outside, each one at most every 15 minutes. The in-session cron cannot do this, because it is the thing that died. |
| `fleet-stop` | 60 s | reach every armed session with a machine-wide disarm within about a minute. **No-op unless `CLAUDE_PLUGIN_OPTION_FLEET_STOP_ENABLED=1`.** |
| `ticket-launch` | 300 s (5 min) | launch due support tickets as background agents. |
| `gh-notify-inbox` | 60 s | fetch the GitHub notifications of the account once, for every project to read. |
| `cache-prune` | 21600 s (6 h) | prune stale plugin-cache version folders. |
| `rules-cleanup` | 3600 s (1 h) | remove orphaned installed rules ONLY when the janitor is CONFIRMED fully uninstalled (the daemon outlives the plugin on its orphaned cache for about 7 days). |
| `github-config-audit` | 21600 s (6 h) | GitHub-config audit of all projects. |
| `integrity-repin` | 21600 s (6 h) | certify the newest cached version as the last good one. |
| ~~`marketplace-refresh`~~ | — | **RETIRED 2026-09-17 (TRDD-5A4SGMD6)** — ran bulk `claude plugin marketplace update` across all marketplaces; removed together with the ai-maestro server twin `RefreshAllMarketplaces` (its own churn preceded fseventsd growing to 27 GB). Kept: `marketplace-op.lock` (four callers), `plugin-updates.py`'s single-name refresh, `version-update`'s own by-name refresh. |
| ~~`user-plugins-update`~~ | — | **RETIRED 2026-08-20 (TRDD-E39YT9G6)** — the harness self-updates user-scope plugins (autoUpdate catalogs), so the hourly sweep duplicated it; the targeted `_consume_plugin_update_requests` consumer stays. |

Checked against `_build_tasks` and `GLOBAL_CHORES` on 2026-12-27. How a due task runs:

- **Bulk lane** (`background=True`, one at a time in a child process): `fleet-plugins-update`,
  `version-update`, `github-config-audit`, `herdr-recovery`, `ticket-launch`.
- **Own thread:** `oauth-rotator-tick` and `spawn-watch`.
- **Put off while the machine is under pressure:** every task except `runaway-guard`,
  `oauth-rotator-supervisor`, `oauth-recovery` and the two with their own thread. A task that is put
  off stays due.
- **Run by the ai-maestro server instead, where one is active** (`SERVER_ABSORBED_TASKS`):
  `version-update`, `oauth-rotator-supervisor`, `oauth-rotator-tick`, `github-config-audit`.

**Not cadenced — per-loop consumers** (run EVERY daemon loop, after the
stop branch, before the due-loop): `_consume_version_update_request`
and `_consume_plugin_update_requests` drain the request QUEUEs a per-session detector
raised, so a signalled update lands in ≤ ~60 s rather than waiting for the 6 h / 1 h
beat. This is the request-flag→daemon-consume substrate (see the limitation below).

## The load-bearing limitation — single writer (issue #7 / PRRD S2.1)

**Every user/global-scope command runs on Clock B ONLY.** The per-session detectors
hard-refuse `scope in (user, managed)` and only ever pass a specific `<marketplace>`
arg — they never run argless bulk `claude plugin marketplace update`, `claude plugin
update --scope user`, or the janitor self-update. Reason: N sessions across N projects
would stampede the same machine-global command. The daemon holds a cross-process
marketplace lock (skip-if-held) and is the SOLE writer.

Consequence + the fix: a behind user-scope plugin used to lag up to the daemon's **1 h**
`user-plugins-update` sweep (the janitor's own 0.39→0.41 sat for hours — the symptom that
motivated this). The single writer can't be given up, so the detector **SIGNALS** and the
daemon **WRITES**:
- **TRDD-Y9KM5RCJ** — the `version-update` detector raises `request_version_update()`;
  the daemon consumes it each loop → janitor self-update in ~5-6 min, not 6 h.
- **TRDD-YMTUPQER** — the `plugin-updates` detector enqueues `request_plugin_update(id,
  "user", …)` for every behind user-scope plugin; the daemon consumes → update in ~5-6 min,
  not 1 h. Single-writer preserved (detector signals, daemon writes).

A cheap idempotent **file** write to user scope (installing rule files) may stay
per-session but MUST be atomic (tmp + `os.replace`) — the file analogue of the lock
(PRRD S3.1).

## The second limitation — the ai-maestro fleet is excluded (TRDD-db169d9e R2)

The ai-maestro fleet plugins (maintainer / orchestrator / CPV / …) are **never
auto-updated one-at-a-time** through the YMTUPQER signal path (nor by the hourly user
sweep, while that existed; retired 2026-08-20, TRDD-E39YT9G6). `state.is_ai_maestro_plugin_id()` (the `@ai-maestro-plugins`
suffix is authoritative) excludes them in BOTH the detector (don't signal) and the
daemon consumer (don't act, defense-in-depth). Fleet versions are owned by each
plugin's own release pipeline; auto-bumping them piecemeal causes version skew. The
janitor's OWN id is excluded here too — its self-update is the separate
`version-update` / Y9KM5RCJ path (USER decision 2026-07-12, AskUserQuestion: "all
user plugins EXCEPT the ai-maestro fleet").

## Other cadence caveats

- **Heartbeat modes** (`_resolve_heartbeat_mode`): two. `full` runs the due detectors and starts the
  daemon if it is dead; `stop` self-disarms (`[janitor-self-disarm]` → `/janitor-disarm` deletes the
  cron). Pause and maintenance were removed on 2026-07-31, because a session that fired and did no
  work looked like a healthy one.
- **Opt-in beats cost nothing when off:** the OAuth-rotator, fleet-stop, and (via the
  opt-in flag) other gated tasks are no-ops for a non-opted-in install, so their fine
  cadences are free.
- **Fail-soft (PRRD S6.1):** a detector/task that raises or whose optional dependency
  is missing degrades to zero findings and logs once — one broken unit never crashes the
  heartbeat or blocks the others.


^ATOM-ET56-UFQN [desc: "TaskStop does NOT clear the pending-agents manifest — the killing session must call mark_stopped itself", keywords: the_heartbeat_keeps_telling_me_to_resume_an_agent_I_stopped pending_agents_nag_after_TaskStop stub_lists_a_background_agent_that_no_longer_exists resume_directive_names_a_killed_agent how_do_I_clear_a_pending_agent_entry does_TaskStop_clear_the_pending-agents_manifest what_is_pending_agents_mark_stopped why_does_the_agent_id_stay_in_the_list_after_i_killed_it is_it_safe_to_call_mark_stopped_on_an_unknown_id mark_stopped_vs_remove, ocd: 2026-08-21, lmd: 2026-08-21]

`TaskStop` does NOT clear the janitor's pending-agents manifest. There is no TaskStop hook on the platform, and `on-subagent-stop.py` (SubagentStop) is never invoked by a kill — so a deliberately stopped agent keeps appearing in every heartbeat's resume list until the manifest's time sweep ages it out. `pending_agents.mark_stopped(agent_id)` exists for exactly this and has **NO production caller**: the KILLING SESSION is the intended caller (TRDD-PGN5XSHA closed on the shipped code plus a unit test, without ever observing this live).

Clear it by hand right after the kill:

```
uv run python -c "import sys; sys.path.insert(0,'scripts/lib'); import pending_agents as pa; pa.mark_stopped('<agentId>')"
```

`mark_stopped` KEEPS the entry (sets `stopped: True`) so it stays auditable while `directive_lines()` and the pending count skip it — verified live 2026-08-21: the directive went from naming the agent to `[]` immediately after the call. Prefer it over `remove()`, which drops the row entirely. It is fail-open on an unknown id, so a stale id costs nothing. [^5]


^ATOM-56QK-O652 [desc: "Commit 7ed4cdeb: under load every session fired hooks in the same minute; arm_prepare.py now staggers the cron to {offset}-59/N and hook timeouts widened to 10s.", keywords: UserPromptSubmit_hook_timed_out_after_2s why_did_my_hook_time_out_under_load heartbeat_cron_stagger_per_project_offset offset-59/N_cron_shape sha256_project_dir_modulo_N hook_timeout_widened_to_10_seconds hooks_json_timeout_10s CPU_run-queue_wait_load_average_50-117 all_sessions_heartbeat_fire_in_the_same_minute 30-60_concurrent_hook_launches_burst hook_timeout_sized_for_uncontended_launch 7ed4cdeb_stagger_commit, ocd: 2026-09-24, lmd: 2026-10-08]
Commit 7ed4cdeb (2026-09-24; measurement report: LOCAL scope). Under load, every armed session shared the identical */N * * * * cron grid, so a host's heartbeat prompts -- and every hook each one fires -- all started in the same wall-clock minute; measured burst: 30-60 concurrent hook launches pushed 1.4-2.0s of CPU run-queue wait at load average 50-117, which then tripped hooks armed with a 2-3s timeout sized for an UNcontended launch (the hook's own work is ~0.1s: ~45ms Python startup + ~45-50ms of imports). Two coupled fixes landed together: (1) arm_prepare.py now STAGGERS the minute-step cron it arms onto a per-project offset: */N * * * * -> {offset}-59/N * * * *, offset = sha256(project_dir) % N, stable across re-arms of the same project -- so a host's sessions no longer all fire in the same minute. (2) every hook's own timeout widened from 2-3s to 10s (hooks/hooks.json) so a launch still landing in a smaller residual cluster has headroom. [^8]


^ATOM-RARK-CDNK [desc: "Every reader of the staggered armed cron string must go through cron_period.py, never a hand-rolled startswith; the last such reader, external_clear.py, landed in 9efd5df3.", keywords: cron_reader_must_use_cron_period.py do_not_parse_cron_with_startswith_slash-star does_my_code_understand_the_staggered_cron fleet_scan_stale_threshold_for_wrong_default orphaned_resume_cadence_seconds_wrong_default external_clear_seconds_until_next_fire_cron_period is_the_external_clear_next-fire_fix_landed_yet external_clear_follow-up_landed_9efd5df3 writing_a_new_reader_of_the_armed_cron_string cron_period_parse_offset_step_tuple my_staleness_detector_uses_the_wrong_window staggered_cron_offset-59/N_reader_rule, ocd: 2026-10-08, lmd: 2026-10-08]

A staggered cron is NOT the plain */N shape any more: every reader of the armed/desired cron string (fleet_scan.stale_threshold_for, orphaned_resume.cadence_seconds, and any future one) MUST go through the new shared parser scripts/lib/cron_period.py::period_minutes() (or its parse() -> (offset, step)), never a hand-rolled check -- a reader using field.startswith('*/') silently falls back to its own stricter default staleness window on the new {offset}-59/N form instead of the real period. As of 2026-09-24, this landed for every remaining reader too: commit 9efd5df3 gave scripts/lib/external_clear.py::seconds_until_next_fire the same treatment (it now delegates to cron_period.parse() as well), closing the one reader 7ed4cdeb's own follow-up had left open. [^7]

^ATOM-PHXC-VE71 [desc:"The 'Control flow' section that stood in CLAUDE.md until 2026-08-14 (step 3a corrected on 2026-12-27): dispatch.py's numbered heartbeat steps 1-8+3a, the daemon loop + background bulk lane, and the release-triggered self-update fast path", keywords: control_flow_heartbeat_dispatch.py_steps_numbered daemon_loop_bulk_lane_background_tasks release_triggered_self_update_version-update-requested_flag dispatcher_stub_os.execv_auto_roll what_happens_during_a_janitor_heartbeat_fire why_does_a_plugin_update_auto-roll_without_re-arming what_is_the_dynamic_TTL-aware_cadence why_does_the_bulk_lane_run_in_one_detached_child what_is_the_1800s_task_run_cap why_is_version-update_latency_5-6_min_not_6h, type: project, ocd: 2026-08-02, lmd: 2026-12-27] [^2] [^4] [^6]

**Control flow**

**Heartbeat (per session):** cron prompt → `${CLAUDE_PLUGIN_DATA}/dispatcher-stub.py`
(re-resolves latest cached `<ver>/scripts/dispatch.py`, `os.execv`s into it — so
plugin updates auto-roll with NO re-arm) → `dispatch.py`:
1. `rate-limited.flag` present → emit `[janitor-resume]`, clear flag (also clears the compact-resume flag).
2. `resume-after-compact.flag` present → emit `[janitor-resume] …continue TRDD-xxxx…`, clear flag (post-compact auto-resume; the PostCompact hook wrote it — TRDD-31095269).
   Both resume phases also stamp `last-resume.ts` and RETURN EARLY. The stamp is the cadence phase's ONLY view of a resume — it runs later in the same `main()`, by which point the flag is already unlinked, so reading the flags there is dead code (fixed 2026-07-11).
3. cron near 7-day expiry → emit `[janitor-renew]` (Claude re-runs /janitor-arm).
3a. (removed) the adaptive cadence of TRDD-0QQX9H0G; the schedule is fixed since TRDD-BRHJHWW0, see "Clock A" above. [^9]
4. `ensure_daemon_running()` (lazy-spawn the singleton if dead).
5. daemon stale/old-version → request restart (auto-roll the daemon too).
6. run each **due** detector `--one-shot`; emit only NEW findings (seen-file dedupe).
7. `reload-needed.flag` → emit `[janitor-reload]` (Claude runs /reload-plugins).
8. `skills-reload-needed.flag` (bumped by `/janitor-global-reload-skills`) → emit `[janitor-reload-skills]` once-per-session (per-project ack) → Claude runs /janitor-reload-skills → /reload-skills (standalone non-plugin skills/commands). TRDD-LQU7OXXV.

**Daemon loop (`daemon.py`):** acquire singleton flock (else exit) → every tick,
run each due `Task`; `_run_workload` runs subprocess with **1800s cap** +
periodic heartbeat ticks. `Task.run()` stamps `<name>.last-run.ts`
**unconditionally** in `finally` (so stale last-run = task not *running*, not
failing-silently). **Background bulk lane (TRDD-H7NVKSAX, 2026-07-17 oauth-starvation
incident):** the BULK tasks (`fleet-plugins-update`,
`version-update`, `github-config-audit`, `herdr-recovery`, `ticket-launch`; `user-plugins-update` was one until its
2026-08-20 retirement — TRDD-E39YT9G6, and `marketplace-refresh` was one until its
2026-09-17 retirement — TRDD-5A4SGMD6) carry `background=True` and run in ONE detached
child at a time (`daemon.py --run-task <name>`, parent reaps + stamps from the child rc)
so a ~20-min bulk run can NEVER block the loop's 60s survival beats (oauth-rotator-tick
above all — two back-to-back 1190s marketplace refreshes once blinded rotation while an
account hit its 5h wall). One lane preserves the old bulk-chore serialization; file locks
remain the backstop. Tasks: `version-update` (21600s, self-update + sets reload-flag),
`rules-cleanup` (3600s, TRDD-H9IBY95W — when the janitor is CONFIRMED uninstalled, removes
provenance-marked orphaned rules from `~/.claude/rules/`; the only actor that can act after a
full uninstall since CC has no uninstall hook + the daemon outlives the plugin on its orphaned
cache ~7d; opt-out `CLAUDE_PLUGIN_OPTION_RULES_CLEANUP_ENABLED`; NEVER touches memory).
`marketplace-op.lock` (four callers) remains for the surviving per-marketplace
refresh paths (`plugin-updates.py`'s single-name refresh, `version-update`'s own
by-name refresh) — skip-if-held.
**Release-triggered self-update (TRDD-Y9KM5RCJ):** the 6h `version-update` beat is too
slow to land a fresh janitor release (v0.41.0 sat at cache 0.39.0 for hours). The
per-session `version-update` detector now RAISES `gs.request_version_update()`
(`version-update-requested.flag`, global-state) when the cache is behind GitHub AND
`auto_update_on_new_release` is on; the daemon's `_consume_version_update_request(tasks)`
runs each loop AFTER the stop branch, BEFORE the due-loop —
clear-before-run, then `version-update` Task `.run()` NOW (≤~60s). Single-writer preserved
(the detector only requests; issue #7/PRRD S2.1). Latency ~5-6min not 6h. Opt-out
`CLAUDE_PLUGIN_OPTION_VERSION_UPDATE_ON_RELEASE_TRIGGER`; fail-open to the 6h beat.


^ATOM-XRW5-KCG6 [desc:"a heartbeat fire costs context x NUMBER OF TOOL CALLS, not context x 1 — measured at 3.2M tokens and $1.72 for one six-call fire", keywords: how_much_does_one_heartbeat_fire_actually_cost why_is_the_janitor_the_top_token_consumer heartbeat_cost_per_fire_dollars cache_read_millions_of_tokens_on_an_idle_session is_a_quiet_fire_cheap does_cost_scale_with_context_or_with_api_calls why_is_a_janitor-quiet_reply_the_biggest_cost_lever how_do_I_measure_heartbeat_cost_with_agentlenspro why_was_my_cost_estimate_wrong_by_18x how_many_api_calls_did_the_measured_fire_make, ocd: 2026-08-04, lmd: 2026-08-04]

MEASURED, not estimated (`agentlenspro heartbeat-cost`, 2026-08-04): ONE heartbeat fire on a 406k-token session cost **3,239,112 tokens = $1.7153** — cache_read 3,231,555, output 2,792, across **6 API calls** in 15.0s. The law this establishes, and the one I had wrong: a fire costs `context x NUMBER OF API CALLS IN THE TURN`, not `context x 1`. Every tool round-trip re-reads the whole transcript, so a fire that makes 6 tool calls costs SIX times a fire that answers immediately. My own estimate before measuring was ~18k weighted per fire; the true figure is ~323k weighted — wrong by 18x, and wrong in the direction that makes idle sessions look harmless. CONSEQUENCES: (1) the zero-output contract is not politeness, it is the single biggest cost lever — a `[janitor-quiet]` fire answered with the EMPTY string is ~1 call, an investigated one is 6+; (2) the agent's own curiosity, not the cron cadence, is usually why a janitor session tops the fleet burn table — halving the cadence saves less than not investigating on a quiet fire; (3) never estimate this from context size alone, ALWAYS measure with `agentlenspro heartbeat-cost`. See [[janitor-tool-call-cost-law]] and [[window-burn-rate-alarm-contract]]. [^3]

## Governed by

- [[janitor-architecture]] — the two-tier hub this page details the schedule for.

## See also

- [[claude-md-canonical-form]] — the per-turn cost measured here is WHY CLAUDE.md is capped to four elements (PRRD G7.3).
- [[oauth-rotation-renew-reauth-cascade]] — what the 60 s `oauth-rotator-tick` / 10 min
  supervisor beats actually do.
- [[agentlens-diagnostics-integration]] — the observability detectors' optional
  agentlensPro cross-check (informs the TTL-regime probe direction).
- [[janitor-architecture-control-flow]] — the narrative of the two tiers whose exact cadences stand here.

## Notes and lessons learned

[^1]: [id:ATOM-MG06-0014, status:valid, keywords:"verify_cadence_against_source_constants staged_plan_is_not_what_runs interval_default_cron_source_of_truth", ocd:2026-07-12, lmd:2026-07-12] Verified the beat cadences against
  `scripts/daemon.py` `_INTERVAL_*` constants and the tier crons against
  `heartbeat_cadence.py` `_DEFAULT_CRON` at authoring time (0.41.0-dev). The plan file
  `staged-kindling-lynx.md` proposes a DIFFERENT `*/15`/`*/30`/`*/45` tier set plus an
  agentlensPro TTL probe — that is UNIMPLEMENTED; the shipped tiers were `*/5`/`*/15`/`*/30` (removed in August 2026, see ATOM-BT9K-FX15).
  Lesson: verify cadence numbers against the `_INTERVAL_*`/`_DEFAULT_CRON` source, not a
  staged plan — a plan describes what MIGHT ship, not what runs.

[^cron-session-scoped]: [id:ATOM-MG06-0015, status:valid, keywords:"durable_cron_parameter_does_not_exist session_scoped_cron_by_design inferred_platform_guarantee_from_param_name", ocd:2026-07-13, lmd:2026-07-13] This page previously called Clock A
  "a **durable** `CronCreate`", and the codebase (CLAUDE.md, the `/janitor-arm` skill,
  ai-maestro-janitor#23) treated every session-only cron as a BUILD BUG — "some Claude Code
  builds silently downgrade `durable: true` to session-only". That framing is WRONG. A
  2026-07-13 sweep of the official docs (`tools-reference`, `scheduled-tasks`) found **no
  `durable` parameter at all**: scheduled tasks are documented as *session-scoped* — they
  live in the current conversation, are restored only on `--resume`/`--continue`, and expire
  after 7 days; the docs point to Routines / desktop scheduled tasks / GitHub Actions for
  anything that must outlive a session. So the cron never "downgraded"; it always behaved as
  designed and `durable: true` was simply an ignored argument. WHY the error persisted: we
  inferred a platform guarantee from a parameter NAME we passed, and when observation
  (session-only) contradicted the inference we filed a bug against the platform instead of
  checking the spec — the same "a name is a hypothesis, not a contract" trap. Consequence
  worth keeping: the SessionStart re-arm + `[janitor-renew]` are not a workaround for an
  upstream defect, they are the ONLY survival mechanism, so they must never be "cleaned up"
  once #23 is closed. Lesson: before filing a platform bug, READ THE SPEC — an argument the
  platform ignores is not a broken promise, it is a promise never made.
[^2]: [id:ATOM-0AOD-B2GJ, status:valid, desc:"The tier table's latency claim ignored cron jitter; the two jitter sources disagree", keywords:"recovery_latency_cron_jitter heartbeat_tier_worst_case_gap cron_fires_late_sources_disagree measure_fire_times_not_turn_end janitor_resume_slow_after_compact", ocd:2026-08-02, lmd:2026-08-02] DO NOT quote a heartbeat tier's recovery latency as exactly its cron period (this page pre-2026-08-02 read 'FAST */5 — recovery latency unchanged / ZERO regression'), BECAUSE a scheduled fire lands LATE by a documented jitter and the two sources for it DISAGREE (CronCreate tool: <=10% of the period, max 15 min; CC docs page: up to HALF the interval for sub-hourly tasks — both checked 2026-08-02), so */5 is really ~5 min + 0.5-2.5 min and */30 is ~30 min + 3-15 min. DO state period + jitter range with source and check date, and measure the real distribution ONLY from FIRE timestamps (.janitor/logs/heartbeat-fires.log, stamped by dispatch.main since TRDD-LI7ENU2A) — never token-meter turn-END times, whose ts-mod-300 is UNIFORM (they measure turn duration, not jitter).
[^3]: [id:ATOM-3YQE-ACXU, status:valid, desc:"measure token and context numbers with agentlenspro, never state a remembered or felt figure", keywords:"I_estimated_the_context_percentage_instead_of_measuring_it how_full_is_my_context am_I_about_to_auto-compact do_not_guess_token_numbers", ocd:2026-08-04, lmd:2026-08-04] DO NOT state a context-percentage or token cost from memory, feel, or a hook warning read several turns ago, BECAUSE those numbers go stale the instant a compaction lands and a confidently wrong one gets acted on — on 2026-08-04 I claimed "~95% context" from a pre-compaction warning, when the measured figure was 406,239/700,000, and used the invented number to decline work the owner had asked for. DO run the agentlenspro CLI (owner directive 2026-08-04: always use it) — `heartbeat-cost` for a fire's real cost, `cache-expired` / `last-compact` for cache and compaction state — and quote what it prints.
[^4]: [id: ATOM-GLM6-PIK9, status: valid, desc: "TRDD-E39YT9G6 retirement — this page's task table carried the sweep as live until 2026-08-20", keywords: "user-plugins-update_stamp_frozen where_did_the_plugin_sweep_go daemon_chore_missing_from_roster who_updates_user_scope_plugins_now sweep_retired_harness_autoupdate", ocd: 2026-08-19, lmd: 2026-08-19] DO NOT treat user-plugins-update as a live daemon chore or expect its last-run stamp to advance, BECAUSE it was RETIRED 2026-08-20 (TRDD-E39YT9G6): the harness self-updates user-scope plugins from autoUpdate catalogs, so the hourly sweep duplicated harness work and under load its serial spawns timed out until the workload cap SIGKILLed the child (2026-08-19, rc=-9 at 2184 s). DO use the targeted _consume_plugin_update_requests consumer for per-plugin updates — it is not a chore and stays daemon-owned.
[^5]: [id: ATOM-JSLZ-XJNO, status: valid, desc: "after a TaskStop, clear the manifest yourself", keywords: "I_stopped_an_agent_and_the_heartbeat_still_lists_it do_not_resume_a_stopped_agent resuming_a_killed_agent_re-runs_what_killed_it", ocd: 2026-08-21, lmd: 2026-08-21] DO NOT walk away after `TaskStop`-ing a background agent, BECAUSE nothing clears the pending-agents manifest for you — no TaskStop hook exists — so every later heartbeat re-offers the corpse as a resume candidate, and the stub's own warning is that resuming a DIED agent re-runs the request that killed it. DO call `pending_agents.mark_stopped('<agentId>')` in the same turn as the kill; confirm with `pa.directive_lines() == []`.
[^6]: [id: ATOM-3VKX-C7AI, status: valid, keywords: "marketplace_refresh_retired why_is_marketplace-refresh_missing daemon_throttle_gone marketplace-refresh.last-run.ts_absent is_marketplace-refresh_still_a_bulk_task fseventsd_27gb_marketplace_churn bulk_lane_task_list_changed RefreshAllMarketplaces_retired why_did_fseventsd_grow_to_27gb marketplace_update_churn_removed", ocd: 2026-09-17, lmd: 2026-09-17] DO NOT treat marketplace-refresh as a live daemon bulk task or expect its last-run stamp to advance, BECAUSE it was RETIRED 2026-09-17 (TRDD-5A4SGMD6) together with its ai-maestro server twin RefreshAllMarketplaces: the bulk 'claude plugin marketplace update' churn preceded fseventsd growing to 27 GB. DO expect marketplace-op.lock, plugin-updates.py's single-name refresh, and version-update's by-name refresh to be the only surviving marketplace-refresh paths.
[^7]: [id: ATOM-E2J6-6R1E, status: valid, desc: "Guardrail: any new reader of the heartbeat cron string must go through cron_period.py, never a hand-rolled startswith('*/') check.", keywords: "never_parse_cron_with_startswith_slash-star cron_reader_silently_falls_back_to_wrong_default staggered_cron_offset-59/N_shape does_my_code_understand_the_staggered_cron cron_period_period_minutes_parse_helper fleet_scan_stale_threshold_for_wrong_default orphaned_resume_cadence_seconds_wrong_default my_staleness_detector_uses_the_wrong_window why_is_my_cadence_check_off_after_the_stagger_fix writing_a_new_reader_of_the_armed_cron_string", ocd: 2026-09-24, lmd: 2026-09-24] DO NOT parse an armed/desired heartbeat cron string with field.startswith("*/"), BECAUSE the janitor-armed cron is now the staggered {offset}-59/N * * * * shape (7ed4cdeb, arm_prepare._stagger), not the old plain */N -- a startswith("*/") check silently misses it and falls back to a stricter default staleness window instead of the real period, which is exactly what orphaned_resume.cadence_seconds and fleet_scan.stale_threshold_for used to do. DO delegate to scripts/lib/cron_period.py::period_minutes() (or parse() for the raw (offset, step) tuple) instead of hand-rolling a check.
[^8]: [id: ATOM-G9A2-UNI5, status: valid, supersedes: ATOM-56QK-O652, desc: "Correction: the external_clear next-fire follow-up landed in 9efd5df3 on 2026-09-24; it is no longer uncommitted/in-progress.", keywords: "is_the_external_clear_fix_landed seconds_until_next_fire_staggered_cron cron_period_parse_delegation 9efd5df3_landed_commit do_not_call_this_uncommitted_any_more external_clear_cron_period_integration stale_in-progress_status_corrected TRDD-D7RLXAN1_follow-up_landed verify_before_repeating_an_in-progress_claim external_handoff_clear_headroom_check", ocd: 2026-09-24, lmd: 2026-09-24] DO NOT describe the external_clear.py seconds_until_next_fire staggered-cron fix as an uncommitted or in-progress follow-up, BECAUSE it LANDED in commit 9efd5df3 (2026-09-24): seconds_until_next_fire now delegates to cron_period.parse(), the same shared parser period_minutes() already used. DO cite 9efd5df3 as landed, and check git log before repeating a stale in-progress claim. SUPERSEDED BODY: Commit 7ed4cdeb (2026-09-24), reports/hook-timeout/20260924_175736+0200-startup-timing.md. Under load, every armed session shared the identical */N * * * * cron grid, so a host's heartbeat prompts -- and every hook each one fires -- all started in the same wall-clock minute; measured burst: 30-60 concurrent hook launches pushed 1.4-2.0s of CPU run-queue wait at load average 50-117, which then tripped hooks armed with a 2-3s timeout sized for an UNcontended launch (the hook's own work is ~0.1s: ~45ms Python startup + ~45-50ms of imports). Two coupled fixes landed together: (1) arm_prepare.py now STAGGERS the minute-step cron it arms onto a per-project offset: */N * * * * -> {offset}-59/N * * * *, offset = sha256(project_dir) % N, stable across re-arms of the same project -- so a host's sessions no longer all fire in the same minute. (2) every hook's own timeout widened from 2-3s to 10s (hooks/hooks.json) so a launch still landing in a smaller residual cluster has headroom. A staggered cron is NOT the plain */N shape any more: every reader of the armed/desired cron string (fleet_scan.stale_threshold_for, orphaned_resume.cadence_seconds, and any future one) MUST go through the new shared parser scripts/lib/cron_period.py::period_minutes() (or its parse() -> (offset, step)), never a hand-rolled check -- a reader using field.startswith('*/') silently falls back to its own stricter default staleness window on the new {offset}-59/N form instead of the real period. Known follow-up, UNCOMMITTED as of 2026-09-24 (working tree only, not landed on main): scripts/lib/external_clear.py::seconds_until_next_fire has a third, pre-existing copy of the same */N-only pattern (needs the fire offset as well as the period) -- do not describe this follow-up as landed.
[^9]: [id: ATOM-BT9K-FX15, status: valid, desc: "The heartbeat has one fixed schedule; the adaptive tiers and the maintenance mode are gone", keywords: "is_the_heartbeat_cadence_still_adaptive heartbeat_tiers_fast_mid_slow_retired heartbeat_cron_slow_has_no_effect why_does_the_janitor_not_slow_down_when_idle how_do_I_make_the_heartbeat_cheaper heartbeat_cadence_dynamic_does_nothing maintenance_mode_no_longer_exists which_heartbeat_setting_works janitor_re-arms_its_cron_several_times_an_hour desired-cadence.cron_not_written_any_more memory_page_describes_retired_heartbeat_tiers page_not_updated_after_a_card_closed", ocd: 2026-12-27, lmd: 2026-12-27] DO NOT expect the heartbeat to change its own rate, and do not set `heartbeat_cron_fast`, `heartbeat_cron_mid`, `heartbeat_cron_slow`, `heartbeat_cadence_demote_fires` or `heartbeat_cadence_dwell_s`, BECAUSE TRDD-BRHJHWW0 removed the tiers in August 2026: one session was re-armed five times in about 6.5 hours, and each re-arm cost about as much as six quiet fires. DO set `heartbeat_cron` for all projects or write `.janitor/state/desired-cadence.cron` for one, then re-arm. This page kept the old text for four months, because the card left the correction to "the next memorize pass": correct the page in the same change instead. SUPERSEDED BODY: ## Clock A — heartbeat cadence (dynamic, TTL-aware; TRDD-0QQX9H0G / #83) The fire is NOT a fixed `*/5` anymore. `dispatch.py` self-selects a tier each fire (`heartbeat_cadence.py`), re-arming via the reused `[janitor-renew]` channel when the armed tier differs from the desired one (dispatch can't call `CronCreate` — a model tool — so it asks the model to re-arm). Shipped tier crons (SLOW-TTL regime, each config-overridable via `heartbeat_cron_{fast,mid,slow}`): | Tier | Cron | When | |---|---|---| | FAST | `*/5 * * * *` | actively waiting — rate-limit flag, post-compact resume, pending resume directive, `keep-going`, or a pending background agent. **Same FIRING FREQUENCY as pre-#83** (no regression there); the worst-case recovery GAP is the period PLUS cron jitter — the two sources disagree (CronCreate tool: ≤10% of the period, max 15 min; CC docs: up to half the interval for sub-hourly — checked 2026-08-02), so `*/5` ≈ 5 min + 0.5–2.5 min. | | MID | `*/15 * * * *` | recent user activity (presence breadcrumb fresh) but nothing waiting. 3× cheaper than `*/5`. | | SLOW | `*/30 * * * *` | idle keep-warm / maintenance. 6× cheaper than `*/5`; 30-min gaps stay under the 1 h subscription cache-TTL. | `*/30` is the **safe floor** for a uniform cron: any `*/N` with 30 ≤ N < 60 fires exactly twice an hour (minutes 0 and N), so `*/45` is no cheaper than `*/30`; only a single-minute hourly cron beats 2/h and its 60-min gap == the TTL (too tight). **Hysteresis:** promote to a faster tier immediately; demote only after `heartbeat_cadence_demote_fires` (default 2) consecutive quiet fires — no flapping. Under a **fast-TTL regime** (cache-TTL < 30 min, e.g. API-key auth) all tiers collapse to `*/5` (no safe slowdown). Off entirely when `heartbeat_cadence_dynamic` is false ⇒ the fixed `CLAUDE_PLUGIN_OPTION_HEARTBEAT_CRON` (default `*/5`). Why it exists: a quiet fire on a ~510k-context session ≈ 507k cache_read ≈ $0.76, so `*/5` idle ≈ ~$9/h just to stay cache-warm; demoting to SLOW cuts that ~6×. 3a. **dynamic TTL-aware cadence** (TRDD-0QQX9H0G, #83): pick a tier from live state — FAST `*/5` (actively waiting: a `last-resume.ts` stamp <30min old / pending directive / pending agents / keep-going — same firing FREQUENCY as pre-#83; worst-case gap = period + cron jitter, sources disagree on the jitter), MID `*/15` (recent user activity), SLOW `*/30` (idle) — bounded by the REAL cache-TTL (authoritative via the `agentlenspro get_account_status` probe → `cacheTtl.minutes`, fail-open + cached; fast-TTL regime <30min ⇒ all tiers `*/5`). Writes `desired-cadence.cron`; RE-USES `[janitor-renew]` to re-arm when the armed tier differs (dispatch can't call CronCreate). Runs after the resume/keep-going phases; the SLOW tier is the only sanctioned answer to cost (fewer fires, same work) since the self-budget clamp was removed; hysteresis (`heartbeat_cadence_demote_fires`, default 2) demotes slowly, promotes now. No-op when `heartbeat_cadence_dynamic` is off. Cuts idle heartbeat cost ~6x (measured: a quiet fire on a ~510k-context session ≈ 507k cache_read ≈ $0.76; `*/5`=12 fires/h → ~$9/h idle vs `*/30`=2/h). `*/30` is the safe floor — any `*/N` with 30≤N<60 fires exactly 2×/h, so a slower uniform cron needs a 60-min (at-TTL) gap. - **Heartbeat modes** (`_resolve_heartbeat_mode`): FULL runs due detectors + daemon spawn; MAINTENANCE fires cache-refresh-only (no detectors, no daemon spawn) at the 0.1× cache-read rate; STOP self-disarms (`[janitor-self-disarm]` → `/janitor-disarm` deletes the cron). The cadence phase runs in both FULL and MAINTENANCE (maintenance ⇒ idle ⇒ SLOW).
