// The one hooks module of the janitor (TRDD-O6ZCSAK6, TRDD-WUIN2IGF): "modules" in hooks.json takes one path, so
// this file loads six groups, each in a folder of its own:
//   nudge, harness-command   an open session: idle nudge, commands typed for Claude, two tools
//   guards                   tool calls, and the token count of the running turn
//   turns                    prompts, turn ends, subagents
//   sessions                 session start and end, changed settings and files, the proof that this module runs
//   worktrees                the worktree of a subagent or a session, made with git twig (TRDD-WC4CCTLO)
// A second `on` for the same event and matcher stops a module from loading, so each event is registered once
// here: nudge, then harness-command, then the group that owns the event, then the rest of the chain. turn.start runs
// nudge, then guards, and turn.complete is the nudge's alone. No decision is made in this file.
//
// It may import from those six folders only: tests/test_secret_shield_wiring_gate.py follows the
// imports from here and refuses any that reaches another mod (secret-shield, liveness, janitor-agent).
import type { EngineInterface, Register } from "claude-code"

import { guardsPostToolUse, guardsPreToolUse, guardsTurnStart, guardsTurnStep } from "./guards/register"
import { harnessPromptSubmit, harnessSessionStart, harnessSessionState, harnessSessionStop, registerHarnessTools } from "./harness-command/register"
import { nudgePromptSubmit, nudgeSessionStart, nudgeSessionState, nudgeSessionStop, nudgeTurnComplete, nudgeTurnStart } from "./nudge/register"
import { sessionsConfigChange, sessionsFileChanged, sessionsSessionEnd, sessionsSessionStart, sessionsUserPromptSubmit } from "./sessions/register"
import { turnsStop, turnsStopFailure, turnsSubagentStart, turnsSubagentStop, turnsUserPromptSubmit, turnsUserPromptSubmitFailed } from "./turns/register"
import { VCS, worktreesIsolate, worktreesRelease, worktreesStatus } from "./worktrees/register"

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

/** nudge, then the mod `second`, then `next`. */
function chained<E, R>(e: E, next: Pass<E, R>, nudge: Step<E, R>, step: Step<E, R>, onThrow: OnThrow, second = "harness-command"): Promise<R> {
  return contained(e, seen => contained(seen, next, second, step, onThrow), "nudge", nudge, onThrow)
}

// The engine follows `$` only into a function the call names: one declared at the top of this file, or
// a function declaration imported from a file of the module. A handler handed over as a parameter, or
// imported as a const bound to an arrow, stops the whole module from loading. So each hook names its
// handlers here, and the chain above never sees `$`.
//
// Every classic event has a .catch that lets the event go on: it answers for a handler that ran out of time,
// which `contained` cannot see.
export const register: Register = (on, options) => {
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
  on("turn.start", ($, e, next) => chained(
    e, next,
    (seen, below) => nudgeTurnStart($, seen, below),
    (seen, below) => guardsTurnStart($, seen, below),
    (mod, err) => logThrow($, "turn.start", mod, err),
    "guards",
  ))
  on("turn.complete", ($, e, next) => contained(
    e, next, "nudge",
    (seen, below) => nudgeTurnComplete($, seen, below),
    (mod, err) => logThrow($, "turn.complete", mod, err),
  ))
  registerHarnessTools(on)

  // ---------- guards: tool calls, and the token count of the running turn ----------
  on("classic.PreToolUse", ($, e, next) => contained(
    e, next, "guards",
    (seen, below) => guardsPreToolUse($, seen, below, options),
    (mod, err) => logThrow($, "classic.PreToolUse", mod, err),
  )).catch(($, e, next) => next(e))
  on("classic.PostToolUse", { tool_name: /^(?:Edit|Write|MultiEdit|NotebookEdit|Bash|mcp__.*)$/ }, ($, e, next) => contained(
    e, next, "guards",
    (seen, below) => guardsPostToolUse($, seen, below, options),
    (mod, err) => logThrow($, "classic.PostToolUse", mod, err),
  )).catch(($, e, next) => next(e))
  // An async generator, which `contained` cannot run. It passes every step on and only adds two numbers after the last.
  on("turn.step", guardsTurnStep)

  // ---------- turns: prompts, turn ends, subagents ----------
  // Not contained: after a throw the event goes on, and a private text would reach Claude. The .catch of its own
  // blocks it. The stamp of the sessions group runs below, so it never sees a private command either.
  on("classic.UserPromptSubmit", ($, e, next) => turnsUserPromptSubmit($, e, seen => contained(
    seen, next, "sessions",
    (shown, below) => sessionsUserPromptSubmit($, shown, below),
    (mod, err) => logThrow($, "classic.UserPromptSubmit", mod, err),
  ), options)).catch(($, e, next) => turnsUserPromptSubmitFailed(e, next))
  on("classic.Stop", ($, e, next) => contained(
    e, next, "turns",
    (seen, below) => turnsStop($, seen, below),
    (mod, err) => logThrow($, "classic.Stop", mod, err),
  )).catch(($, e, next) => next(e))
  on("classic.StopFailure", ($, e, next) => contained(
    e, next, "turns",
    (seen, below) => turnsStopFailure($, seen, below),
    (mod, err) => logThrow($, "classic.StopFailure", mod, err),
  )).catch(($, e, next) => next(e))
  on("classic.SubagentStart", ($, e, next) => contained(
    e, next, "turns",
    (seen, below) => turnsSubagentStart($, seen, below),
    (mod, err) => logThrow($, "classic.SubagentStart", mod, err),
  )).catch(($, e, next) => next(e))
  on("classic.SubagentStop", ($, e, next) => contained(
    e, next, "turns",
    (seen, below) => turnsSubagentStop($, seen, below),
    (mod, err) => logThrow($, "classic.SubagentStop", mod, err),
  )).catch(($, e, next) => next(e))

  // ---------- sessions: start, end, changed settings and files ----------
  on("classic.SessionStart", ($, e, next) => contained(
    e, next, "sessions",
    (seen, below) => sessionsSessionStart($, options, seen, below),
    (mod, err) => logThrow($, "classic.SessionStart", mod, err),
  )).catch(($, e, next) => next(e))
  on("classic.SessionEnd", ($, e, next) => contained(
    e, next, "sessions",
    (seen, below) => sessionsSessionEnd($, seen, below),
    (mod, err) => logThrow($, "classic.SessionEnd", mod, err),
  )).catch(($, e, next) => next(e))
  on("classic.ConfigChange", ($, e, next) => contained(
    e, next, "sessions",
    (seen, below) => sessionsConfigChange($, seen, below),
    (mod, err) => logThrow($, "classic.ConfigChange", mod, err),
  )).catch(($, e, next) => next(e))
  on("classic.FileChanged", ($, e, next) => contained(
    e, next, "sessions",
    (seen, below) => sessionsFileChanged($, seen, below),
    (mod, err) => logThrow($, "classic.FileChanged", mod, err),
  )).catch(($, e, next) => next(e))

  // ---------- worktrees: the copy a subagent or a session works in, made with git twig ----------
  // A throw, or a handler out of time, hands the event on: the engine then makes the worktree, or for a copy of this
  // group answers that it cannot tell (vcs.status) and keeps it (vcs.release). Nothing is removed on a failure.
  on("vcs.isolate", ($, e, next) => contained(
    e, next, "worktrees",
    (seen, below) => worktreesIsolate($, seen, below, options),
    (mod, err) => logThrow($, "vcs.isolate", mod, err),
  )).catch(($, e, next) => next(e))
  on("vcs.status", { vcs: VCS }, ($, e, next) => contained(
    e, next, "worktrees",
    (seen, below) => worktreesStatus($, seen, below),
    (mod, err) => logThrow($, "vcs.status", mod, err),
  )).catch(($, e, next) => next(e))
  on("vcs.release", { vcs: VCS }, ($, e, next) => contained(
    e, next, "worktrees",
    (seen, below) => worktreesRelease($, seen, below),
    (mod, err) => logThrow($, "vcs.release", mod, err),
  )).catch(($, e, next) => next(e))
}
