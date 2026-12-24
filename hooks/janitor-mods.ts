// The one hooks module of the janitor (TRDD-O6ZCSAK6): it loads hooks/nudge and hooks/harness-command
// together, because "modules" in hooks.json takes one path. Both mods handle session.start,
// session.state, session.stop and prompt.submit, and a second `on` for the same event and matcher
// stops a module from loading, so each of those events is registered once here and runs
// nudge, then harness-command, then the rest of the chain. turn.start and turn.complete are the nudge's alone. No decision is made in this file.
//
// It may import from those two folders only: tests/test_secret_shield_wiring_gate.py follows the
// imports from here and refuses any that reaches another mod (secret-shield, liveness, janitor-agent).
import type { EngineInterface, Register } from "claude-code"

import { harnessPromptSubmit, harnessSessionStart, harnessSessionState, harnessSessionStop, registerHarnessTools } from "./harness-command/register"
import { nudgePromptSubmit, nudgeSessionStart, nudgeSessionState, nudgeSessionStop, nudgeTurnComplete, nudgeTurnStart } from "./nudge/register"

type Pass<E, R> = (e: E) => Promise<R>
type Step<E, R> = (e: E, next: Pass<E, R>) => R | Promise<R>
type OnThrow = (mod: string, err: unknown) => void

function logThrow($: EngineInterface, event: string, mod: string, err: unknown): void {
  try {
    $.ui.log(`janitor-mods: ${mod} ${event} threw, the event went on without it: ${err instanceof Error ? err.message : String(err)}`, { to: "debug" })
  } catch {
    // A failed log line must not cost the event either.
  }
}

/**
 * Runs one mod with the rest of the chain below it. A throw in the mod is reported and the event goes
 * on: the result from below stands when the mod had already asked for it, else it is asked for now.
 * A failure from below is not the mod: it goes up unchanged and unreported, as if the mod were absent.
 */
async function contained<E, R>(e: E, next: Pass<E, R>, mod: string, step: Step<E, R>, onThrow: OnThrow): Promise<R> {
  let below: Promise<R> | null = null
  const failedBelow: unknown[] = []
  // Memoized: every call of `next` really runs what is below again, and a mod that threw after
  // calling it (awaited or not) must not make the event, or the mod below, happen twice.
  const once: Pass<E, R> = seen => (below ??= next(seen).catch((err: unknown) => {
    failedBelow.push(err)
    throw err
  }))
  try {
    // Called with no await before it: both mods note session.state and session.stop synchronously.
    return await step(e, once)
  } catch (err) {
    if (!failedBelow.includes(err)) onThrow(mod, err)
    return once(e)
  }
}

/** nudge, then harness-command, then `next`. */
function chained<E, R>(e: E, next: Pass<E, R>, nudge: Step<E, R>, harness: Step<E, R>, onThrow: OnThrow): Promise<R> {
  return contained(e, seen => contained(seen, next, "harness-command", harness, onThrow), "nudge", nudge, onThrow)
}

// The engine follows `$` only into a function the call names: one declared at the top of this file, or
// a function declaration imported from a file of the module. A handler handed over as a parameter, or
// imported as a const bound to an arrow, stops the whole module from loading. So each hook names both
// handlers here, and the chain above never sees `$`.
export const register: Register = on => {
  on("session.start", ($, e, next) => chained(
    e, next,
    (seen, below) => nudgeSessionStart($, seen, below),
    (seen, below) => harnessSessionStart($, seen, below),
    (mod, err) => logThrow($, "session.start", mod, err),
  ))
  on("session.state", ($, e, next) => chained(
    e, next,
    (seen, below) => nudgeSessionState($, seen, below),
    (seen, below) => harnessSessionState($, seen, below),
    (mod, err) => logThrow($, "session.state", mod, err),
  ))
  on("session.stop", ($, e, next) => chained(
    e, next,
    (seen, below) => nudgeSessionStop($, seen, below),
    (seen, below) => harnessSessionStop($, seen, below),
    (mod, err) => logThrow($, "session.stop", mod, err),
  ))
  // The pass-through .catch both mods have on their own: a prompt is never lost to a failure or a timeout here.
  on("prompt.submit", ($, e, next) => chained(
    e, next,
    (seen, below) => nudgePromptSubmit($, seen, below),
    (seen, below) => harnessPromptSubmit($, seen, below),
    (mod, err) => logThrow($, "prompt.submit", mod, err),
  )).catch(($, e, next) => next(e))
  on("turn.start", ($, e, next) => contained(
    e, next, "nudge",
    (seen, below) => nudgeTurnStart($, seen, below),
    (mod, err) => logThrow($, "turn.start", mod, err),
  ))
  on("turn.complete", ($, e, next) => contained(
    e, next, "nudge",
    (seen, below) => nudgeTurnComplete($, seen, below),
    (mod, err) => logThrow($, "turn.complete", mod, err),
  ))
  registerHarnessTools(on)
}
