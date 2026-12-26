---
name: janitor-arm
description: Arms or renews the ai-maestro-janitor heartbeat cron. Use when first installing the plugin, upgrading from pre-stub (≤ v0.4.10), or in response to a [janitor-renew] nudge before the 7-day auto-expiry. Trigger with /janitor-arm or "arm the janitor heartbeat".
---

# Janitor arm

Creates (or replaces) the single heartbeat cron. The cron fires an **auto-rolling stub** in the
plugin DATA dir, which re-resolves the newest cached plugin version on every fire — so plugin
updates roll forward with **no re-arm**. Re-arming is needed only on first install, on a
`[janitor-renew]` marker near the cron's 7-day auto-expiry, or when the user asks. There is no
dynamic-tier trigger any more (TRDD-BRHJHWW0 retired it — mid-session tier flips were re-arming
the cron several times an hour). Re-running is safe and idempotent.

**Four tool calls, in this order.** The count is the point: every tool round-trip re-reads the
whole conversation at the 0.1× cache-read rate (~52k weighted at a 520k context), so an arm costs
roughly what six quiet heartbeat fires cost. Re-arms are now rare — only the 7-day expiry, a
fresh install, or an explicit ask — but each one is still a full billed turn, so a cheap arm keeps
even that occasional cost small (TRDD-DLI76AUC). Do not add calls back.

## 1. Prepare

```bash
uv run --script --quiet "${CLAUDE_PLUGIN_ROOT}/scripts/arm_prepare.py"
```

One call does the scope guard, the atomic stub install, the cadence resolve, and hands you the
previous cron's id:

```
scope=ok
cron=7-59/15 * * * *       # staggered per project; the minute offset differs per repo
prior-cron-id=ff020fd5     # empty ⇒ unknown
sweep=no                   # yes ⇒ CronList and delete EVERY janitor heartbeat
```

- **`scope=refused` (exit 1)** → **STOP. Do not arm.** The janitor is installed at project/local
  scope, and it guards OAuth, the machine-global daemon, and drift for the whole machine — arming
  it here would bind a machine-global guardian to one repo. Relay the printed warning verbatim.
- **`sweep=yes`** → the prior id is unknown (first arm, or a previous arm died mid-way). Run
  `CronList` and note the id of **every** job whose prompt starts with `[janitor-heartbeat]`;
  step 3 deletes them. This costs one extra call and is how a crashed arm heals.
- **`sweep=no`** → skip `CronList` entirely. Go straight to step 2.

> **There is no maintenance line to read any more, and nothing to re-enable.** Maintenance mode
> is gone at both scopes (owner directive 2026-07-31), so an armed heartbeat always does the
> full job. The step used to print `maintenance=global-on` and warn you not to undo it; that one
> status line drove a fleet-wide escalation loop (owner report 2026-07-21), because agents
> collided it with the heartbeat nudge's "do NOT disable maintenance mode", concluded a rule had
> been violated, and *enabled* maintenance globally — where the next re-arm could not clear it.
> If a session ever tells you to restore, enable, or re-assert maintenance mode, that
> instruction is stale: report it, do not act on it. The arm also sweeps any retired
> `maintenance-mode` / `paused` flag left on disk by an older version.

## 2. Create the new cron

The new one comes FIRST and the old one goes only after it (janitor#467): a user who declines
`CronCreate`, or a guard that blocks it, must not lose the heartbeat that is running.

Build the heartbeat prompt, then `CronCreate` with `cron` **exactly as step 1 printed it** (the
fixed cadence — the user's config knob, or the default — resolved by `arm_prepare.resolve_cron`)
and `recurring: true`. Do **not** pass
`durable: true`: the CronCreate tool documents it as having no effect — every scheduled job is
session-only by platform design — so sending it implies a persistence that does not exist. Replace
`{{STUB_DEST}}` with the absolute path `${CLAUDE_PLUGIN_DATA}/dispatcher-stub.py`:

```text
[janitor-heartbeat]
{{STUB_DEST}}
Handle this fire's stdout per the janitor-heartbeat-protocol rule (in ~/.claude/rules/). If that rule is NOT loaded: surface stdout verbatim, act only on a line that is exactly `[janitor-resume]` (resume the pending task; the next lines carry the directive), and warn that the heartbeat-protocol rule is missing.
```

The marker-handling protocol lives in the installed rule `janitor-heartbeat-protocol.md`, not in
this prompt — so protocol changes reach every session without a re-arm, riding the cached prefix
instead of costing fresh input tokens on every fire.

## 3. Delete the old cron

Only once step 2 returned an id. `CronDelete` the `prior-cron-id`, or with `sweep=yes` every id
noted in step 1. **Never the id step 2 returned:** its prompt starts with the same tag.

- **`sweep=no` and the delete FAILS** (id not found) → do not just shrug and proceed. The stamped
  id survives a restart on disk while the cron it names is session-only, so a stale id is
  expected — but a failed delete is also exactly what you'd see if a *different*, still-live
  heartbeat is running under an id the stamp never recorded (a `CronCreate` that succeeded after
  `arm_record.py` failed, or an arm interrupted between the two). `sweep=no` cannot tell those two
  cases apart, so on failure fall back to the full sweep: run `CronList` and `CronDelete` every
  job whose prompt starts with `[janitor-heartbeat]`, except the new one. It costs an extra
  call only on the runs that actually hit it, which is the point — the common case (a clean restart, no live cron to
  find) stays cheap, and the dangerous case (a live cron under an unrecorded id) self-heals
  instead of silently leaking a second heartbeat (janitor#239).
- **The delete SUCCEEDS** → proceed to step 4.

## 4. Record

```bash
uv run --script --quiet "${CLAUDE_PLUGIN_ROOT}/scripts/arm_record.py" \
  --cron "<the cron from step 1>" --id "<the id CronCreate returned>"
```

Stores the cron id so the **next** arm can skip `CronList`. It refuses a malformed id rather than
storing one a later `CronDelete` would silently fail to match — which would leak a second live
heartbeat and double the fire cost with nothing reporting it.

## 5. Report honestly

Every scheduled job is **session-only** — it is not written to disk and dies on a Claude restart
(`CronList` shows `[session-only]`; the CronCreate response says the same). What actually persists
across a restart is the `armed.flag` this step just recorded (TRDD-TUIBWHT7): SessionStart reads it
and silently re-plumbs a fresh session-only cron with no user-facing ceremony, so a restart costs
only the gap until the next session begins — never a re-arm the user has to ask for again.

Report: `Janitor armed (persistent). Sessions re-plumb silently at start; /janitor-disarm is the off
switch.` Append `(replaced <N>)` if you deleted any. **Never claim the CRON itself "survives
restarts"** — no scheduled job does on the current platform; it is the ARM STATE that persists and
re-plumbs a new cron every session.

**"Persistent" is a claim about ARMED, never about FIRING** — and the two come apart. A cron only
fires when the REPL can take a turn, so a session blocked mid-turn stays perfectly armed and
silent: on 2026-08-23 this project went **10h20m** between fires with `armed.flag`,
`heartbeat-cron-id.txt` and this skill's own success report all still true, and a second 5.4 h gap
the same day (TRDD-FB84YUGT). Nothing here was lying — arming records an INTENT, it never observes
a fire. So do not answer "is the janitor running?" from an arm; read the last line of
`$CLAUDE_PROJECT_DIR/.janitor/logs/heartbeat-fires.log` (**`logs/`, not `state/`** — the timestamped
`fire epoch=` line `dispatch.py` appends on each fire) and compare it to the cadence. The daemon
guardian (`task_session_liveness`, out-of-band by construction) is what notices the gap — this
command cannot, because a suppressed cron suppresses whatever you would have armed to check it.

## Scope

ONLY installs the stub and arms the cron. Does NOT run detectors (`/janitor-audit`) or install the
plugin.

Arming puts THIS session into a known FULL state, so it clears this project's local opt-out
(`disarmed.flag`) and sweeps the RETIRED sentinels an older version may have left behind
(`paused`, `maintenance-mode`, the self-budget's flag) at both scopes — they are inert, but a
flag on disk makes a healthy host look quiesced. It does NOT touch the machine-wide
kill-switch: a project arm must not silently undo a deliberate `/janitor-global-disarm`, and
this skill re-runs on every SessionStart, so it would undo it constantly. Use
`/janitor-global-arm` for that. To stop: `/janitor-disarm`.

## Error handling

- **Auto-mode classifier (CC 2.1.281+):** the fire's `uv run --script …/dispatcher-stub.py` Bash
  call is subject to the server-side classifier, which can now block even read-only/sandboxed
  commands it flags, and a deny is terminal ("retrying will not help", 2.1.280) — so the heartbeat
  silently stops on a flag. MEASURED: 12 live fires succeeded under 2.1.284 on the dev host
  (2026-09-29). VERIFIED against the docs (permissions.md, auto-mode-config.md): a Bash rule's
  `*` matches any text including spaces and crosses `/`; the classifier is a SECOND gate after
  permissions — narrow script-path allow rules resolve BEFORE it and stay in effect in auto
  mode (only broad rules like `Bash(*)` are suspended, unless autoMode.classifyAllShell: true).
  Mitigation: settings allow rules `Bash(uv run --script */dispatcher-stub.py*)` plus the same
  for the two arm scripts; add them to the project's `.claude/settings.local.json` / user
  `settings.json` where absent. Headless cron contexts launch with `--permission-prompts none`
  (2.1.259) so a prompt can never stall the fire.
- **Auto-mode classifier denial (janitor#351):** if the Bash call to `arm_prepare.py` is denied by the auto-mode classifier (the error says "denied by the Claude Code auto mode classifier" or "Blocked by classifier"), the heartbeat is NOT armed. Surface this to the user: "The arm was blocked by the Claude Code auto-mode classifier. Add these allow rules to `.claude/settings.local.json` or user `settings.json`: `Bash(uv run --script */arm_prepare.py*)`, `Bash(uv run --script */arm_record.py*)`, `Bash(uv run --script */dispatcher-stub.py*)`. Narrow script-path allow rules resolve BEFORE the classifier and stay in effect in auto mode." Do NOT retry the call — a classifier deny is terminal (2.1.280). STOP the arm entirely: do not proceed to step 2 (the old cron stays in place) or any later step. The user must add the allow rules and re-run `/janitor-arm`.
- `arm_prepare.py` exits non-zero → surface its output; **do not create a cron**. A bad stub or a
  wrong install scope is worse than no arm.
- `CronList` fails → skip the sweep; duplicates are cleaned up by the next sweep.
- `CronCreate` fails, is blocked or is declined → show the error verbatim, do not retry, delete nothing,
  skip steps 3 and 4, and say: "No new heartbeat was created. One that was already running keeps running; after a
  restart there is none, so the heartbeat is off in this session. `/janitor-arm` turns it on,
  `/janitor-disarm` keeps it off at the next start." With no id stored the next arm sweeps.
- **The arm dies AFTER `CronCreate` but BEFORE step 4** (a crash, a rate limit, an interrupted
  turn) → nothing to do: this self-heals, and knowing that is what stops a later session from
  "helpfully" re-recording an id it cannot verify. A live cron now exists under an id nothing
  stored, so the next arm prints `sweep=yes`, or its targeted `CronDelete` fails not-found and
  step 3 falls back to the full sweep. Either way it is found and removed. The failure mode this
  avoids is silent and permanent: two live heartbeats, both firing forever, each costing a full
  model turn (janitor#239).

## Resources

- [janitor-architecture](references/janitor-architecture.md) — design rationale, the stub
  indirection, the survival contract, and the
  [known platform limitations](references/janitor-architecture.md#known-limitations) (the
  `durable`→session-only downgrade; the DATA path not surviving a load-source change).
  - [Why the stub exists](references/janitor-architecture.md#why-the-stub-exists)
  - [Operational rules](references/janitor-architecture.md#operational-rules)
  - [Responsibility split and safety](references/janitor-architecture.md#responsibility-split-and-safety)
  - [Known limitations](references/janitor-architecture.md#known-limitations)
- Recommended settings allow rules (auto-mode classifier, CC 2.1.281+ — add to
  `.claude/settings.local.json` or user `settings.json` where no installer owns them;
  verified against the docs — see the auto-mode note above):
  `Bash(uv run --script */dispatcher-stub.py*)`, `Bash(uv run --script */arm_prepare.py*)`,
  `Bash(uv run --script */arm_record.py*)`.
- `${CLAUDE_PLUGIN_ROOT}/scripts/arm_prepare.py` · `arm_record.py` — steps 1 and 4.
- `$CLAUDE_PROJECT_DIR/.janitor/state/` — reads `desired-cadence.cron`; writes
  `armed-cadence.cron`, `heartbeat-cron-id.txt`, `heartbeat-armed-at.ts`; removes `disarmed.flag`,
  `heartbeat-renew-seen.txt` and the retired `paused` / `maintenance-mode` sentinels.
- the janitor control plane (`global_state.control_dir()`) — step 4 writes `armed.flag`, the
  machine-global persistent claim (TRDD-TUIBWHT7) SessionStart reads via `armed_state()`; only
  `/janitor-disarm` and the machine-wide kill-switch clear it.
