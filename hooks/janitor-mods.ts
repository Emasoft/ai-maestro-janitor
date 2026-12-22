// The one hooks module of the janitor (TRDD-O6ZCSAK6): it loads hooks/nudge and hooks/harness-command
// together, because "modules" in hooks.json takes one path. Both mods handle session.start,
// session.state, session.stop and prompt.submit, and a second `on` for the same event and matcher
// stops a module from loading, so each of those events is registered once here and runs
// nudge, then harness-command, then the rest of the chain. No decision is made in this file.
//
// It may import from those two folders only: tests/test_secret_shield_wiring_gate.py follows the
// imports from here and refuses any that reaches another mod (secret-shield, liveness, janitor-agent).
import type { EngineInterface, Register } from "claude-code"

import { harnessPromptSubmit, harnessSessionStart, harnessSessionState, harnessSessionStop, registerHarnessTools } from "./harness-command/register"
import { nudgePromptSubmit, nudgeSessionStart, nudgeSessionState, nudgeSessionStop } from "./nudge/register"

type Pass<E, R> = (e: E) => Promise<R>
type Handler<E, R> = ($: EngineInterface, e: E, next: Pass<E, R>) => R | Promise<R>

function logThrow($: EngineInterface, where: string, err: unknown): void {
  try {
    $.ui.log(`janitor-mods: ${where} threw, the event went on without it: ${err instanceof Error ? err.message : String(err)}`, { to: "debug" })
  } catch {
    // A failed log line must not cost the event either.
  }
}

/**
 * Runs one mod with the rest of the chain below it. A throw in the mod is logged and the event goes
 * on: the result from below stands when the mod had already asked for it, else it is asked for now.
 * A failure from below is not the mod: it goes up unchanged and unlogged, as if the mod were absent.
 */
async function contained<E, R>($: EngineInterface, e: E, next: Pass<E, R>, where: string, handler: Handler<E, R>): Promise<R> {
  let below: Promise<R> | null = null
  let belowFailed: { err: unknown } | null = null
  // Memoized: every call of `next` really runs what is below again, and a mod that threw after
  // calling it (awaited or not) must not make the event, or the mod below, happen twice.
  const once: Pass<E, R> = event => (below ??= next(event).catch((err: unknown) => {
    belowFailed = { err }
    throw err
  }))
  try {
    // Called with no await before it: both mods note session.state and session.stop synchronously.
    return await handler($, e, once)
  } catch (err) {
    if (belowFailed === null || (belowFailed as { err: unknown }).err !== err) logThrow($, where, err)
    return once(e)
  }
}

function both<E, R>($: EngineInterface, e: E, next: Pass<E, R>, event: string, nudge: Handler<E, R>, harness: Handler<E, R>): Promise<R> {
  return contained($, e, seen => contained($, seen, next, `harness-command ${event}`, harness), `nudge ${event}`, nudge)
}

export const register: Register = (on, options) => {
  on("session.start", ($, e, next) => both($, e, next, "session.start", nudgeSessionStart, harnessSessionStart))
  on("session.state", ($, e, next) => both($, e, next, "session.state", nudgeSessionState, harnessSessionState))
  on("session.stop", ($, e, next) => both($, e, next, "session.stop", nudgeSessionStop, harnessSessionStop))
  // The pass-through .catch both mods have on their own: a prompt is never lost to a failure or a timeout here.
  on("prompt.submit", ($, e, next) => both($, e, next, "prompt.submit", nudgePromptSubmit, harnessPromptSubmit)).catch(($, e, next) => next(e))
  registerHarnessTools(on, options)
}
