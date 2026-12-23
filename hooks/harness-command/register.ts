import type { EngineInterface, EventName, EventResult, Hook, Register } from "claude-code"

import {
  RELOADED_KEY,
  RELOAD_ARGS,
  RELOAD_COMMAND,
  RELOAD_GRACE_MS,
  LIST_DESCRIPTION,
  LIST_SCHEMA,
  LIST_TOOL,
  RUN_DESCRIPTION,
  RUN_SCHEMA,
  RUN_TOOL,
  TICK_MS,
  decideReload,
  installFor,
  killSwitchPaths,
  listText,
  manifestVersion,
  markReloaded,
  modOffPath,
  nextAck,
  outcomeLine,
  queuedText,
  reloadedFor,
  requestOf,
  type JanitorEnv,
  type RunRequest,
} from "./logic"

// harness-command (TRDD-O6ZCSAK6): the janitor runs harness slash commands inside the harness
// process with $.command.run, never by typing into the terminal from an outside process.
// Two functions, both off with ~/.claude/janitor-control/harness-command-off.flag or the janitor
// kill switch:
//  1. The tools mcp__ai-maestro-janitor__run and mcp__ai-maestro-janitor__list_commands, so a
//     skill (janitor-reload-plugins, janitor-reload-skills, ...) asks for /reload-plugins --force,
//     /reload-skills, /compact or /model instead of running scripts/reload_trigger.py.
//  2. After the janitor updated itself, /reload-plugins --force once per new installed version per
//     session, only while the session is idle with an empty prompt box (decideReload).
// Every decision is in logic.ts. $.command.run is never awaited inside a hook: the engine rejects it
// inside a hook the turn or the session start waits on, so it runs from a timer callback only.

type Timer = ReturnType<EngineInterface["clock"]["after"]>

type ModState = {
  interactive: boolean
  status: string
  idleSince: number | null
  vetoed: boolean
  pending: Timer | null
  tick: Timer | null
  checking: boolean
  lastWhy: string | null
}

// Module state: a reload reruns register, so it starts fresh and session.start arms it again.
// What must outlive a reload (the version this session reloaded for) is in $.store.
const mod: ModState = { interactive: false, status: "idle", idleSince: null, vetoed: false, pending: null, tick: null, checking: false, lastWhy: null }

const errText = (err: unknown): string => (err instanceof Error ? err.message : String(err))

async function janitorEnv($: EngineInterface): Promise<JanitorEnv> {
  return {
    home: await $.env.get("HOME"),
    controlDir: await $.env.get("JANITOR_CONTROL_DIR"),
    globalStateDir: await $.env.get("JANITOR_GLOBAL_STATE_DIR"),
    xdgStateHome: await $.env.get("XDG_STATE_HOME"),
  }
}

async function exists($: EngineInterface, path: string | null): Promise<boolean> {
  if (path === null) return false
  try {
    return await $.fs.exists(path)
  } catch {
    // Unreadable reads as absent, as global_state._flag_present_dual does.
    return false
  }
}

async function readText($: EngineInterface, path: string): Promise<string | null> {
  try {
    return await $.fs.read(path)
  } catch {
    return null
  }
}

async function switches($: EngineInterface, env: JanitorEnv): Promise<{ killSwitch: boolean; modOff: boolean }> {
  let killSwitch = false
  for (const flag of killSwitchPaths(env)) if (await exists($, flag)) killSwitch = true
  return { killSwitch, modOff: await exists($, modOffPath(env)) }
}

/** Runs one command (queued by the engine until the session is idle) and logs its outcome. */
async function runCommand($: EngineInterface, request: RunRequest): Promise<{ text?: string } | { error: string }> {
  const outcome = await $.command.run(request).then(
    r => ({ text: r.text }),
    (err: unknown) => ({ error: errText(err) }),
  )
  // A reload that applied replaced this copy: its $ calls are refused from now on, which is fine.
  try {
    $.ui.log(outcomeLine(request, outcome))
  } catch {
    // ignored: this copy is no longer loaded
  }
  return outcome
}

function cancelPending(): void {
  mod.pending?.cancel()
  mod.pending = null
}

function scheduleCheck($: EngineInterface, delayMs: number): void {
  cancelPending()
  mod.pending = $.clock.after(Math.max(delayMs, 1_000), () => {
    mod.pending = null
    checkReload($).catch(() => undefined)
  })
}

/** The copy this session runs, the copy installed for this project, and whether that one is settled on disk. */
async function copies($: EngineInterface, env: JanitorEnv, root: string) {
  const runningRoot = $.plugin.root.replace(/\/+$/, "")
  // The running copy first: its own plugin.json names the version this session runs.
  const running = await readText($, `${runningRoot}/.claude-plugin/plugin.json`)
  const { home } = env
  const installed = home === undefined ? null : await readText($, `${home}/.claude/plugins/installed_plugins.json`)
  const install = installed === null ? null : installFor(installed, root)
  const manifest = install === null ? null : await readText($, `${install.installPath}/.claude-plugin/plugin.json`)
  return {
    runningRoot,
    runningVersion: running === null ? null : manifestVersion(running),
    install,
    installSettled: install !== null && manifest !== null && manifestVersion(manifest) === install.version,
  }
}

/**
 * Moves the dispatcher ack of this project to the time this copy was loaded. This module runs only when the
 * plugins of the session are loaded, so every update made before `loadedAt` is in, whoever asked for the load:
 * the person, another plugin, or this mod. The dispatcher emits [janitor-reload] while its generation is above
 * the ack; without this, a reload started by anyone else was followed by a second one, and each reload bills the
 * whole conversation again (seen live 2026-12-23, card TRDD-O6ZCSAK6). When the running copy is not the installed
 * one the load did not take the update, so the ack stays and the marker of the heartbeat remains the fallback.
 */
async function ackThisLoad($: EngineInterface, loadedAt: number): Promise<void> {
  const env = await janitorEnv($)
  if ((await switches($, env)).killSwitch) return
  const root = await $.session.root()
  const { runningVersion, install } = await copies($, env, root)
  if (runningVersion === null || runningVersion !== install?.version) return
  const ackPath = `${root.replace(/\/+$/, "")}/.janitor/state/reload-acked.ts`
  const ack = nextAck(await readText($, ackPath), Math.floor(loadedAt / 1000))
  if (ack !== null) await $.fs.write(ackPath, ack)
}

/** Reads every input fresh, decides, and runs /reload-plugins --force at most once per version. */
async function checkReload($: EngineInterface): Promise<void> {
  if (mod.checking || !mod.interactive) return
  mod.checking = true
  try {
    const now = await $.clock.now()
    const env = await janitorEnv($)
    const sw = await switches($, env)
    const info = await $.session.info()
    const status = info.state?.status ?? mod.status
    if (status !== "idle") mod.idleSince = null
    else if (mod.idleSince === null) mod.idleSince = now
    mod.status = status
    const box = await $.prompt.read()
    const root = await $.session.root()
    const { runningRoot, runningVersion, install, installSettled } = await copies($, env, root)
    const session = await $.session.id()
    const stored = await $.store.get(RELOADED_KEY)
    const decision = decideReload({
      interactive: mod.interactive,
      killSwitch: sw.killSwitch,
      modOff: sw.modOff,
      vetoed: mod.vetoed,
      status,
      promptEmpty: box.text.trim() === "",
      idleForMs: mod.idleSince === null ? 0 : now - mod.idleSince,
      runningRoot,
      runningVersion,
      install,
      installSettled,
      reloadedFor: reloadedFor(stored, session),
    })
    if (decision.kind !== "reload") {
      if (decision.kind === "wait" && decision.retryInMs !== undefined) scheduleCheck($, decision.retryInMs)
      if (decision.why !== mod.lastWhy) {
        mod.lastWhy = decision.why
        $.ui.log(`harness-command: no reload: ${decision.why}`, { to: "debug" })
      }
      return
    }
    // Marked BEFORE the run: a reload that does not replace this copy must not loop.
    await $.store.set(RELOADED_KEY, markReloaded(stored, session, decision.version, now))
    // The dispatcher ack is not touched here: an outcome without an error does not prove that the new copy
    // runs. The new copy moves it itself (ackThisLoad), so a reload that was refused, never returned
    // or changed nothing leaves [janitor-reload] of the heartbeat as the fallback.
    $.ui.log(`harness-command: ai-maestro-janitor ${decision.version} is installed; running /${RELOAD_COMMAND} ${RELOAD_ARGS}`)
    await runCommand($, { command: RELOAD_COMMAND, args: RELOAD_ARGS })
  } finally {
    mod.checking = false
  }
}

const failClosed = (tool: string, error: { message?: string; kind: string }): { deny: string } => ({
  deny: `${tool} failed before it could run: ${error.message || error.kind}`,
})

/** Why both tools refuse right now, read fresh on every call, or null when neither switch is set. */
async function offReason($: EngineInterface): Promise<string | null> {
  const sw = await switches($, await janitorEnv($))
  if (sw.killSwitch) return "the janitor kill switch is set, so harness-command runs nothing"
  if (sw.modOff) return "harness-command is switched off (harness-command-off.flag in the janitor control dir)"
  return null
}

// The four handlers are exported because hooks/janitor-mods.ts chains them with the ones of
// hooks/nudge: hooks.json loads one module, and a second `on` for the same event and matcher stops
// a module from loading. They are function declarations because the engine follows `$` past an import
// into nothing else: a const bound to an arrow stops the module from loading too. `next` is typed as
// the bare call, since that is all the chain passes on: a handler that reads next.signal or
// next.budget does not type-check.
type SharedEvent<N extends EventName> = Parameters<Hook<N>>[1]
type SharedResult<N extends EventName> = Promise<EventResult<N>>
type SharedNext<N extends EventName> = (e: SharedEvent<N>) => SharedResult<N>

export async function harnessSessionStart($: EngineInterface, e: SharedEvent<"session.start">, next: SharedNext<"session.start">): SharedResult<"session.start"> {
  const result = await next(e)
  // Registered at start only: a tool added mid-session would change the cached tool list.
  // isDeferred false puts both tools in the prompt tool list, callable without a ToolSearch.
  try {
    await $.tool.register({ name: RUN_TOOL, description: RUN_DESCRIPTION, inputSchema: RUN_SCHEMA, isDeferred: false })
    await $.tool.register({ name: LIST_TOOL, description: LIST_DESCRIPTION, inputSchema: LIST_SCHEMA, isDeferred: false })
  } catch (err) {
    $.ui.log(`harness-command: tool registration failed: ${errText(err)}`)
  }
  // Only a session a person sits at reloads on its own: a -p run has nobody to wait for.
  mod.interactive = e.isInteractive === true
  if (!mod.interactive) return result
  if (mod.tick === null) mod.tick = $.clock.every(TICK_MS, () => {
    checkReload($).catch(() => undefined)
  })
  // A session, and each load of this plugin, starts idle; that is not raised as session.state.
  mod.status = "idle"
  mod.idleSince = await $.clock.now()
  // Now and not at the first check, because a heartbeat can fire a few seconds after the load; from a timer, so
  // the session start does not wait for the files.
  const loadedAt = mod.idleSince
  $.clock.after(0, () => {
    ackThisLoad($, loadedAt).catch((err: unknown) => $.ui.log(`harness-command: reload ack not written: ${errText(err)}`, { to: "debug" }))
  })
  scheduleCheck($, RELOAD_GRACE_MS)
  return result
}

export async function harnessSessionState($: EngineInterface, e: SharedEvent<"session.state">, next: SharedNext<"session.state">): SharedResult<"session.state"> {
  // Noted before any await, so a busy that folds in behind cancels the wait at once.
  mod.status = e.status
  if (e.status !== "idle") {
    mod.idleSince = null
    cancelPending()
  }
  const result = await next(e)
  if (mod.interactive && e.status === "idle" && mod.status === "idle") {
    mod.idleSince = await $.clock.now()
    scheduleCheck($, RELOAD_GRACE_MS)
  }
  return result
}

export function harnessSessionStop($: EngineInterface, e: SharedEvent<"session.stop">, next: SharedNext<"session.stop">): SharedResult<"session.stop"> {
  // After Stop the engine refuses $.command.run until the person types again: wait for that.
  mod.vetoed = true
  cancelPending()
  return next(e)
}

export function harnessPromptSubmit($: EngineInterface, e: SharedEvent<"prompt.submit">, next: SharedNext<"prompt.submit">): SharedResult<"prompt.submit"> {
  // Observe only. Any prompt starts a turn; only the person lifts the Stop veto.
  cancelPending()
  if (e.origin?.kind === "composer" || e.origin?.kind === "bridge") mod.vetoed = false
  return next(e)
}

/** The two tools. No other janitor mod handles them, so hooks/janitor-mods.ts registers them as they are. */
export function registerHarnessTools(on: Parameters<Register>[0]): void {
  // RegExp literals: the string form of a matcher takes only built-in tool names. mcp__<plugin>__<tool>.
  on("tool.call", { tool: /^mcp__ai-maestro-janitor__run$/ }, async ($, e) => {
    const off = await offReason($)
    if (off !== null) return { deny: off }
    const request = requestOf(e as unknown as Record<string, unknown>, await $.command.list())
    if (typeof request === "string") return { deny: request }
    // From a timer, not from this hook: the engine rejects a command run from a hook the turn waits on.
    $.clock.after(0, () => {
      runCommand($, request).catch(() => undefined)
    })
    return { result: queuedText(request) }
  }).catch(async ($, e, next) => failClosed(RUN_TOOL, next.error))

  on("tool.call", { tool: /^mcp__ai-maestro-janitor__list_commands$/ }, async ($, e) => {
    // Refused like run: a list from a switched-off mod reads as an offer to run one of its commands.
    const off = await offReason($)
    if (off !== null) return { deny: off }
    const query = (e as unknown as Record<string, unknown>).query
    return { result: listText(await $.command.list(), typeof query === "string" ? query : "") }
  }).catch(async ($, e, next) => failClosed(LIST_TOOL, next.error))
}

export const register: Register = on => {
  on("session.start", harnessSessionStart)
  on("session.state", harnessSessionState)
  on("session.stop", harnessSessionStop)
  on("prompt.submit", harnessPromptSubmit).catch(($, e, next) => next(e))
  registerHarnessTools(on)
}
