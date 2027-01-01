# Janitor as a mod: design study (read-only)

2026-12-17, CC 2.1.352 installed. TYPES n = line of `~/.claude/plugins/cache/auto-allow/jev-auto-allow/0.3.2/.claude-plugin/types/claude-code/index.d.ts` (written by 2.1.351, EARLY ACCESS). DOC = chapters under `~/.claude/plugins/cache/emasoft-plugins/mods-expert-developer-plugin/1.0.1/skills/`: mods-doc-mods-api, mods-doc-mods-reference (Files, Session, Methods, Limits), mods-doc-mods-development (chapter.md:316-321), mods-doc-mods-overview additional-notes.md (sections 1, 3, 6, 7, 9, 11), mods-doc-run-background-sessions, mods-doc-plugins-depending-on-other-plugins. P# = `reports_dev/mods-feasibility/20261024_145813+0200-mods-probes.md`, VERIFIED on 2.1.310 only.

## Verdict
- Mod = in-session path: timer runs janitor scripts, launches `claude --bg` agents through the existing Python launcher, absorbs heartbeat cron fires, nudges the idle main session. Zero main-session model turns for launches: INFERRED (timers start no turn, DOC api.md; `$.process.run` of the launcher not probed, probe 1).
- Daemon stays: no-session fallback, machine-wide chores, and the one launcher (flock + caps) both paths call.
- Default placement: companion plugin (B). No gate change, old-CC risk isolated. In-plugin (A) needs an owner or main-agent decision to narrow the wiring gate.

## 1. APIs
(a) Script or tool
- `$.process.run(argv, { cwd, env, stdin, timeoutMs })`: no shell; resolves `{ exitCode, stdout, stderr }` at any exit; rejects if it cannot start or still runs at timeout (killed). Timeout 30 s default, 10 min max: pass `timeoutMs: 120000` (launcher LAUNCH_TIMEOUT_S 60, bg_launch.py:40). Streams cut at 4194304 bytes. `env` set over host env. CLI only. DOC api.md, reference Limits; TYPES 5104-5121, 12786.
- TYPES 5109: "a background process left writing holds the call until the timeout". Never run `claude --bg` directly; run the launcher, which sends claude output to `.janitor-launch.log` (bg_launch.py:283-292).
- `$.process.hookEnv()` gives CLAUDE_PLUGIN_ROOT/DATA, CLAUDE_PROJECT_DIR, CLAUDE_CODE_SESSION_ID; run sets none (TYPES 5160-5174).
- `$.process.spawn`: child killed at loop end, `next.signal` abort or module unload (TYPES 5122-5159). Not for agents.
- Background session with untrusted folder: program start rejects (TYPES 3190).
- Decisions: `llm-ext classify decide|label --json` via run (owner order); `$.model.classify` (TYPES 3734) bills the plan.

(b) Idle detect + inject
- `session.state`: busy | waiting | idle, on change, re-raised on load while busy (TYPES 6917-6932). `session.stop` (TYPES 6896-6915). `$.prompt.read()` draft, skip while typing (TYPES 4209-4219).
- `$.prompt.submit({ text })` waits for idle, starts a turn, origin `{ kind: plugin, name }`, sender sentence unless `asUser` (DOC api.md; TYPES 4196-4208). P2a: works. P2b: after Esc resolves `{drop}` until next input. Own submission skips own hook (P2a). After 429/API error: UNVERIFIED (P2c not run).

(c) `claude --bg`
- No mod API. Route: `$.process.run(["bash", root + "/hooks/hook-run.sh", root + "/scripts/mod_tick.py", "--json"], { env, timeoutMs: 120000 })` -> `ticket_launch.launch_due` -> `bg_launch.launch` (flock; MAX_CONCURRENT 1; 8/day, memory 4; JANITOR_BG_SESSION=1; bg_launch.py:28-40, 235-320).
- Not `$.agent.spawn`: subagent of the main session, hand-back started one parent turn (P3), dies with the session.
- Service auth comes from the command that started the service (run-background-sessions, observed); first start from a mod child: UNVERIFIED.

(d) Timers
- `$.clock.every/after/sleep/now`: between turns, start no turn, throw logged, stop on module reload, refused period ends interval (DOC api.md; TYPES 5004-5020).
- No session: nothing runs (INFERRED, notes section 7). `--bg` session: mods load (TYPES 3190); janitor-launched one must no-op on `$.env.get("JANITOR_BG_SESSION") === "1"` (env reaches session: bg_session.py:4-6; via `$.env.get`: INFERRED). User closes Claude: timers die; `session.end` hooks share 1.5 s.

## 2. Mod cannot, daemon keeps
- No session, exit, boot, launchd: plugin updates, OAuth keepalive/rotation, global-state, fleet GitHub polling, ticket launches with no session open.
- Detached child; run over 10 min.
- Atomic shared state: `$.store` and `$.fs.write` not atomic (DOC reference) -> election and caps stay in Python flocks (bg_launch.py:248-254, `global_state.ticket_dispatch_lock`).
- Act after user Stop until next input (P2b). Keep.
- Survive rollout switch, managed `allowManagedModsOnly`/`allowManagedHooksOnly`/`disableAllHooks`, `--safe-mode`, `--bare`, CC < 2.1.287 (notes section 1).
- Pass `$` to an imported function (development chapter.md:316); one event twice per matcher; more than one module path ("an array with one path", DOC reference Files).

## 3. Minimal design
Placement
- B (default): companion plugin `ai-maestro-janitor-mods`, `dependencies: [{ "name": "ai-maestro-janitor", "version": "^<major>" }]`; janitor root via installed_plugins.json (hooks/janitor-agent/register.ts:114-118, logic.ts:365); handshake `mod_tick.py --protocol`, no-op on mismatch. The wiring gate (tests/test_secret_shield_wiring_gate.py:47-57) is untouched; extend it to the companion hooks.json if shield code ever moves there.
- A (decision, not default): in-plugin `"modules": ["./autopilot/register.ts"]`. Needs (1) TEP6F3A3 Q1 answered (old CC vs `modules` key; else classic hooks may stop) and CPV --strict; (2) an owner or main-agent decision to narrow `wiring_refusal` to the import graph of `modules[0]` reaching `hooks/secret-shield/`. TEP6F3A3 "Done when" requires blockers to keep the test refusing; finishing 0Y3UW1NF/TEP6F3A3 is the shield track.
- One module per plugin: liveness, janitor-agent, secret-shield join only by moving their `$` code into the root file (one `on` per event per matcher). TRDD-8BHYKJLS fix text ("per-mod functions taking $") fails validation (development chapter.md:316).

Files (B; same names under hooks/ for A)
| file | role |
|---|---|
| `hooks/hooks.json` | `"modules": ["./autopilot/register.ts"]` |
| `hooks/autopilot/register.ts` | every `$` call; `$`-taking helpers top-level in this file |
| `hooks/autopilot/logic.ts` | pure: parse JSON, token table, nudge decision, backoff |
| `hooks/autopilot/tests/autopilot.test.ts` | `claude plugin test`, mock.clock, stubbed process.run and prompt.submit |
| janitor `scripts/mod_tick.py` | JSON out, under 60 s: non-blocking `ticket_dispatch_lock`, `launch_due({project_root})`, nudge candidates, skip at load >= 70 |
| janitor `scripts/lib/nudge_scan.py` | work-column TRDDs (`trddgrep --porcelain next`), `gh issue list --json`, cache 15 min, optional `llm-ext classify label` |
| `tests/test_mod_tick.py`, `tests/test_nudge_scan.py` | pytest |
| publish gate | `claude plugin validate --strict` + `claude plugin test` (TRDD-KADV0ZO6) |

register.ts
```ts
export const register: Register = (on, options) => {
  on("session.start", async ($, e, next) => {
    const r = await next(e)
    if ((await $.env.get("JANITOR_BG_SESSION")) === "1") return r   // recursion guard
    if (await killSwitch($)) return r                                // ~/.claude/janitor-control/kill-switch.flag
    $.clock.every(TICK_MS, () => tick($))                           // 60-120 s
    return r
  })
  on("session.state", async ($, e, next) => { await noteState($, e.status); return next(e) })
  on("session.stop", async ($, e, next) => { stopped = true; return next(e) })
  on("prompt.submit", async ($, e, next) => absorbHeartbeat($, e, next))
    .catch(($, e, next) => next(e))                                  // fail open: cron fire reaches the model
}
```
- `tick`: single-flight; skip busy/waiting; run mod_tick.py (`env: await $.process.hookEnv()`, try/catch); `$.ui.status`; write `.janitor/state/mod-autopilot/<session-id>.json` for the daemon.
- Nudge: idle >= 20 min (option); empty draft; no Stop since last input; `$.session.usage()` rateLimits < 80 %; candidates exist; backoff 20 min -> 1 h -> 4 h; daily cap; `void $.prompt.submit({ text: "[janitor-nudge] ..." })`, never `asUser`; TRDD ids and issue numbers only, never a ticket.
- `absorbHeartbeat`: scheduled-trigger + line 1 `[janitor-heartbeat]` -> run line-2 stub; `[janitor-quiet]`/drift -> `$.ui.log`; `[janitor-memory-*]` -> memory_launch.py; `[janitor-reload]` -> `$.command.run({ command: "reload-plugins" })` (P1); then `{ drop }`. `[janitor-resume]`/`[janitor-renew]`/`[janitor-self-disarm]` pass with stub output as text (protocol rule change). Cron stays as fallback.

## 4. Risks
- Rollout switch can disable installed mods remotely (DOC overview, troubleshoot); same for managed settings, `--safe-mode`, `--bare`. Fallback: cron + daemon unchanged.
- Early access: surface may change without notice (notes section 9). Gate validate + test; re-run probes per CC update.
- Shared hooks worker: blocking mod unloaded; 3 untraceable crashes unload all non-built-in mods (DOC troubleshoot).
- Cost: timer + run 0 tokens. Nudge = 1 main turn, full cache write past TTL. Ticket agent about 150k tokens, cap 8/day (bg_launch.py:28-33). llm-ext free $0; `$.model.classify` bills plan. One Python start per tick per session.
- AgentlensPro exemption of nudge turns: prefix-based INFERRED; key on `e.origin` instead.

## 5. Probes (UNVERIFIED)
1. run of mod_tick.py -> `claude --bg` returns under 60 s; bg session survives unload, timeout kill, session exit; no main turn.
2. `{ drop }` on scheduled-trigger sends no API request.
3. `$.env.get("JANITOR_BG_SESSION")` in a janitor-launched session.
4. TEP6F3A3 Q1 and CPV --strict with `modules` (A only).
5. `$.clock.every` callback longer than period.
6. prompt.submit after 429/API error (P2c).
7. P1-P3 on 2.1.352.

## 6. Non-mod human/main steps (principles 1-2)
- `~/.claude/rules/janitor-heartbeat-protocol.md:50` `[janitor-ticket]` row; marker retired in code (scripts/lib/harness_selftest.py:57). Delete.
- Same file :49 `[janitor-memory-*]` rows make main agents spawn; memory_launch.py exists. Retire.
- scripts/lib/tickets.py:676 PROJECT-domain ticket needs "/janitor-ticket-open --trdd <ID8>". Replace with bg agent + `llm-ext classify decide`.
- agents/janitor-repair-agent.md:3 "only after a human approved the proposal TRDD". Same fix.
