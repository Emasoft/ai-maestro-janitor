import type { EngineInterface, EventName, EventResult, Hook, Register } from "claude-code"

import { isolate, release, status, VCS, type Host, type Variable } from "./logic"

// hooks/janitor-mods.ts imports from ./<group>/register only (tests/test_secret_shield_wiring_gate.py), so the label
// its matchers need is handed on from here.
export { VCS }

// Worktrees made with git twig (TRDD-WC4CCTLO), as handlers that hooks/janitor-mods.ts registers:
//   vcs.isolate   worktreesIsolate   a subagent's or a session's worktree, made by git twig, else by the engine
//   vcs.status    worktreesStatus    what one of those worktrees holds (matcher: vcs "twig", this mod's copies only)
//   vcs.release   worktreesRelease   removes one that holds nothing (same matcher)
// The engine raises vcs.isolate for an Agent call with isolation "worktree", a workflow agent, EnterWorktree,
// --worktree and a Remote Control spawn (types of 2.1.354), so no WorktreeCreate hook is needed. A copy this mod
// answered is the mod's: the engine runs no version control in it and asks vcs.status and vcs.release about it.

type Event<N extends EventName> = Parameters<Hook<N>>[1]
type Result<N extends EventName> = Promise<EventResult<N>>
type Next<N extends EventName> = (e: Event<N>) => Result<N>
type Options = Readonly<Record<string, unknown>>

const found = new Map<string, string>()
/** One notice per session (one process) when stock git makes a worktree in place of twig. */
let told = false

/** The host as the decisions see it. The engine wants each variable's name spelled out where it is read. */
export function hostOf($: EngineInterface, options: Options): Host {
  const variables: Record<Variable, () => Promise<string | undefined>> = {
    PATH: () => $.env.get("PATH"),
    GIT_SSH_COMMAND: () => $.env.get("GIT_SSH_COMMAND"),
    GIT_SSH: () => $.env.get("GIT_SSH"),
  }
  return {
    // The variable wins, as for the guards; an empty one counts as not set.
    option: async () => {
      const own = await $.env.get("CLAUDE_PLUGIN_OPTION_WORKTREE_TWIG_ENABLED")
      if (own !== undefined && own.trim() !== "") return own
      const configured = options.worktree_twig_enabled
      return configured === undefined || configured === null ? undefined : String(configured)
    },
    variable: name => variables[name](),
    // PATH first, then the usual folders: a session started from the Dock has a short PATH.
    which: async name => {
      const known = found.get(name)
      if (known !== undefined && (await $.fs.exists(known))) return known
      const home = (await $.env.get("HOME")) ?? ""
      const path = (await $.env.get("PATH")) ?? ""
      const folders = [...path.split(":").filter(folder => folder.startsWith("/")), `${home}/.local/bin`, `${home}/.cargo/bin`, "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]
      for (const folder of new Set(folders)) {
        const candidate = `${folder.replace(/\/+$/, "")}/${name}`
        if (await $.fs.exists(candidate)) {
          found.set(name, candidate)
          return candidate
        }
      }
      return null
    },
    run: (argv, { cwd, env, stdin, timeoutMs }) => $.process.run(argv, { cwd, timeoutMs, ...(env === undefined ? {} : { env }), ...(stdin === undefined ? {} : { stdin }) }),
    // Missing is null; a refused look rejects, so it is never taken for "nothing there".
    stat: async path => {
      try {
        const seen = await $.fs.stat(path)
        return { kind: seen.kind, isLink: seen.isLink, mtimeMs: seen.mtimeMs }
      } catch (err) {
        if (err instanceof Error && / failed: ENOENT$/.test(err.message)) return null
        throw err
      }
    },
    copy: (from, to) => $.fs.copy(from, to),
    readText: path => $.fs.read(path),
    now: () => $.clock.now(),
  }
}

function say($: EngineInterface, text: string, toPerson: boolean): void {
  try {
    $.ui.log(text, toPerson ? {} : { to: "debug" })
  } catch { /* a failed log line decides nothing */ }
}

export async function worktreesIsolate($: EngineInterface, e: Event<"vcs.isolate">, next: Next<"vcs.isolate">, options: Options): Result<"vcs.isolate"> {
  const outcome = await isolate(hostOf($, options), e)
  say($, `janitor worktrees: ${e.for} ${e.name}: ${outcome.note}`, false)
  if (outcome.kind === "pass") {
    if (outcome.tell !== undefined && !told) {
      told = true
      say($, `ai-maestro-janitor: ${outcome.tell}`, true)
    }
    return next(e)
  }
  if (outcome.kind !== "deny" && outcome.tell !== undefined) say($, `ai-maestro-janitor: ${outcome.tell}`, true)
  return outcome.result
}

// Generic in the event: the matcher on `vcs` narrows what the engine hands over, and `next` takes the same.
export async function worktreesStatus<E extends Event<"vcs.status">>($: EngineInterface, e: E, next: (e: E) => Result<"vcs.status">): Result<"vcs.status"> {
  return (await status(hostOf($, {}), e)) ?? next(e)
}

export async function worktreesRelease<E extends Event<"vcs.release">>($: EngineInterface, e: E, _next: (e: E) => Result<"vcs.release">): Result<"vcs.release"> {
  const { result, note } = await release(hostOf($, {}), e)
  say($, `janitor worktrees: ${e.name}: ${note}`, false)
  return result
}

/** For tests only: the notice may be given again. */
export function forgetNotice(): void {
  told = false
}

/** The worktrees as a mod of their own, for the test kit and a live probe; in the janitor hooks/janitor-mods.ts makes these calls. */
export const register: Register = (on, options) => {
  on("vcs.isolate", ($, e, next) => worktreesIsolate($, e, next, options)).catch(($, e, next) => next(e))
  on("vcs.status", { vcs: VCS }, ($, e, next) => worktreesStatus($, e, next)).catch(($, e, next) => next(e))
  on("vcs.release", { vcs: VCS }, ($, e, next) => worktreesRelease($, e, next)).catch(($, e, next) => next(e))
}
