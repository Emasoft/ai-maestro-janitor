import type { EngineInterface, EventName, EventResult, Hook, Register } from "claude-code"

import type { Io, Option, Variable } from "./io"
import { check, judge } from "./logic"
import { newMeter, startTurn } from "./token-budget"

// The janitor's guards and checks of a tool call (TRDD-A42NUWKO), as handlers that hooks/janitor-mods.ts registers:
//   classic.PreToolUse   guardsPreToolUse    refuses a call, asks about it, or adds a note
//   classic.PostToolUse  guardsPostToolUse   adds a note, or cleans what an MCP server returned
//   turn.start           guardsTurnStart     the running turn's cost, which the token budget guard reads
//   turn.step            guardsTurnStep      (an async generator, as that event asks for)
// A guard that throws is one line in the debug log; the call goes on under the other guards.

type Event<N extends EventName> = Parameters<Hook<N>>[1]
type Result<N extends EventName> = Promise<EventResult<N>>
type Next<N extends EventName> = (e: Event<N>) => Result<N>
type Options = Readonly<Record<string, unknown>>

/** The host as the guards see it. The engine wants each variable's name spelled out where it is read. */
export function ioOf($: EngineInterface, options: Options): Io {
  const read: Record<Option, () => Promise<string | undefined>> = {
    PRE_BASH_SAFETY_ENABLED: () => $.env.get("CLAUDE_PLUGIN_OPTION_PRE_BASH_SAFETY_ENABLED"),
    PRE_BASH_SAFETY_ALLOW_OVERRIDE: () => $.env.get("CLAUDE_PLUGIN_OPTION_PRE_BASH_SAFETY_ALLOW_OVERRIDE"),
    WIKIMEM_WRITE_PATH_ENFORCED: () => $.env.get("CLAUDE_PLUGIN_OPTION_WIKIMEM_WRITE_PATH_ENFORCED"),
    AGENT_GENERATOR_GUARD_ENABLED: () => $.env.get("CLAUDE_PLUGIN_OPTION_AGENT_GENERATOR_GUARD_ENABLED"),
    PUBLISH_LOCK_MAX_AGE_S: () => $.env.get("CLAUDE_PLUGIN_OPTION_PUBLISH_LOCK_MAX_AGE_S"),
    PKG_MANAGER_MIN_RELEASE_AGE_MINUTES: () => $.env.get("CLAUDE_PLUGIN_OPTION_PKG_MANAGER_MIN_RELEASE_AGE_MINUTES"),
    PKG_MANAGER_HOOK_ALLOW_USER_OVERRIDE: () => $.env.get("CLAUDE_PLUGIN_OPTION_PKG_MANAGER_HOOK_ALLOW_USER_OVERRIDE"),
    TOKEN_BUDGET_ENABLED: () => $.env.get("CLAUDE_PLUGIN_OPTION_TOKEN_BUDGET_ENABLED"),
    TOKEN_BUDGET_TURN_OUTPUT_HARD: () => $.env.get("CLAUDE_PLUGIN_OPTION_TOKEN_BUDGET_TURN_OUTPUT_HARD"),
    TOKEN_BUDGET_TURN_CACHE_CREATION_HARD: () => $.env.get("CLAUDE_PLUGIN_OPTION_TOKEN_BUDGET_TURN_CACHE_CREATION_HARD"),
    TOKEN_BUDGET_ENFORCE: () => $.env.get("CLAUDE_PLUGIN_OPTION_TOKEN_BUDGET_ENFORCE"),
    TOKEN_BUDGET_REPEAT_S: () => $.env.get("CLAUDE_PLUGIN_OPTION_TOKEN_BUDGET_REPEAT_S"),
    RELEASE_AGE_GUARD_ENABLED: () => $.env.get("CLAUDE_PLUGIN_OPTION_RELEASE_AGE_GUARD_ENABLED"),
    RELEASE_AGE_OBSERVATION_MINUTES: () => $.env.get("CLAUDE_PLUGIN_OPTION_RELEASE_AGE_OBSERVATION_MINUTES"),
    RELEASE_AGE_HOOK_ALLOW_USER_OVERRIDE: () => $.env.get("CLAUDE_PLUGIN_OPTION_RELEASE_AGE_HOOK_ALLOW_USER_OVERRIDE"),
    RELEASE_AGE_REGISTRY_BASE: () => $.env.get("CLAUDE_PLUGIN_OPTION_RELEASE_AGE_REGISTRY_BASE"),
    POST_EDIT_SAFETY_ENABLED: () => $.env.get("CLAUDE_PLUGIN_OPTION_POST_EDIT_SAFETY_ENABLED"),
    MEMORY_CORRECTION_ADVISORY: () => $.env.get("CLAUDE_PLUGIN_OPTION_MEMORY_CORRECTION_ADVISORY"),
    WIKIMEM_LINT_ON_EDIT: () => $.env.get("CLAUDE_PLUGIN_OPTION_WIKIMEM_LINT_ON_EDIT"),
    POST_MCP_SANITIZER_ENABLED: () => $.env.get("CLAUDE_PLUGIN_OPTION_POST_MCP_SANITIZER_ENABLED"),
    POST_MCP_SANITIZER_STRIP: () => $.env.get("CLAUDE_PLUGIN_OPTION_POST_MCP_SANITIZER_STRIP"),
    WORKTREE_TWIG_ENABLED: () => $.env.get("CLAUDE_PLUGIN_OPTION_WORKTREE_TWIG_ENABLED"),
  }
  const variables: Record<Variable, () => Promise<string | undefined>> = {
    HOME: () => $.env.get("HOME"),
    PATH: () => $.env.get("PATH"),
    MEMGREP_BIN: () => $.env.get("MEMGREP_BIN"),
    GH_ISSUES_MONITOR_STATE_DIR: () => $.env.get("GH_ISSUES_MONITOR_STATE_DIR"),
    JANITOR_GLOBAL_STATE_DIR: () => $.env.get("JANITOR_GLOBAL_STATE_DIR"),
    XDG_STATE_HOME: () => $.env.get("XDG_STATE_HOME"),
  }
  return {
    // The variable wins: the messages of the guards tell the person to set it. An empty one counts as not set.
    option: async name => {
      const own = await read[name]()
      if (own !== undefined && own.trim() !== "") return own
      const configured = options[name.toLowerCase()]
      return configured === undefined || configured === null ? undefined : String(configured)
    },
    variable: name => variables[name](),
    plugin: $.plugin.root,
    root: () => $.session.root(),
    now: () => $.clock.now(),
    read: (path, offset, length) => length === undefined ? $.fs.read(path) : $.fs.read(path, { offset: offset ?? 0, length }),
    stat: async path => {
      const stat = await $.fs.stat(path, { resolve: true }).catch(() => null)
      // No real path: a link to nowhere, or a look that was refused. Neither is "it is there".
      return stat === null || stat.realPath === undefined ? null : { kind: stat.kind, size: stat.size, real: stat.realPath }
    },
    files: async folder => (await $.fs.list(folder).catch(() => [])).filter(entry => entry.kind === "file").map(entry => entry.name),
    write: async (path, text) => { await $.fs.write(path, text) },
    rename: (from, to) => $.fs.rename(from, to),
    run: (argv, { stdin = "", timeoutMs = 5_000, env = {} } = {}) => $.process.run(argv, { stdin, timeoutMs, env }),
    fetch: async (url, headers, timeoutMs) => {
      const answer = await $.http.fetch(url, { headers, timeoutMs })
      return answer.ok ? answer.text : null
    },
  }
}

function report($: EngineInterface, guard: string, err: unknown): void {
  try {
    $.ui.log(`janitor guards: ${guard} threw, the call went on without it: ${err instanceof Error ? err.message : String(err)}`, { to: "debug" })
  } catch { /* a failed log line decides nothing */ }
}

// One session, one meter. A reload in the middle of a turn starts it empty: silent until the next turn.
export const meter = newMeter()

export async function guardsPreToolUse($: EngineInterface, e: Event<"classic.PreToolUse">, next: Next<"classic.PreToolUse">, options: Options): Result<"classic.PreToolUse"> {
  const { tool, tool_use_id: _id, ...input } = e as Record<string, unknown> & { tool: string }
  const verdict = await judge(ioOf($, options), { tool, input }, meter, (guard, err) => report($, guard, err))
  if (verdict.decision === "deny") return { deny: verdict.reason ?? "", ...(verdict.context.length > 0 ? { additionalContext: verdict.context } : {}) }
  const below = await next(e)
  if (verdict.decision === undefined && verdict.context.length === 0) return below
  const additionalContext = [...verdict.context, ...(below.additionalContext ?? [])]
  const notes = additionalContext.length > 0 ? { additionalContext } : {}
  if (verdict.decision === undefined || below.deny !== undefined) return { ...below, ...notes }
  // Our question wins over an allow from below, and is asked together with one from below.
  const ask = [verdict.reason ?? "", ...(below.ask !== undefined ? [below.ask] : [])].join("\n")
  return { ask, ...notes, ...(below.updatedInput !== undefined ? { updatedInput: below.updatedInput } : {}) }
}

export async function guardsPostToolUse($: EngineInterface, e: Event<"classic.PostToolUse">, next: Next<"classic.PostToolUse">, options: Options): Result<"classic.PostToolUse"> {
  const { updatedToolOutput, updatedMCPToolOutput, ...below } = await next(e)
  // What another hook made of the output is what Claude would read, so that is what is judged.
  const shown = updatedMCPToolOutput ?? updatedToolOutput
  const input = e.tool_input !== null && typeof e.tool_input === "object" ? e.tool_input as Record<string, unknown> : {}
  const found = await check(ioOf($, options), { tool: e.tool_name, input }, shown ?? e.tool_response, (guard, err) => report($, guard, err))
  for (const line of found.logs) $.ui.log(line, { to: "debug" })
  return {
    ...below,
    ...(found.context.length > 0 ? { additionalContext: [...(below.additionalContext ?? []), ...found.context] } : {}),
    ...(found.output !== undefined ? { updatedToolOutput: found.output } : {
      ...(updatedToolOutput !== undefined ? { updatedToolOutput } : {}),
      ...(updatedMCPToolOutput !== undefined ? { updatedMCPToolOutput } : {}),
    }),
  }
}

// The main conversation only: a subagent's calls are judged by the turn that started it, as its hooks were before.
export function guardsTurnStart(_$: EngineInterface, e: Event<"turn.start">, next: Next<"turn.start">): Result<"turn.start"> {
  if (e.agentId === undefined) startTurn(meter)
  return next(e)
}

export async function* guardsTurnStep(_$: EngineInterface, e: Event<"turn.step">, next: Parameters<Hook<"turn.step">>[2]): ReturnType<Hook<"turn.step">> {
  const result = yield* next(e)
  if (e.agentId === undefined && meter.turn !== null && result.usage !== null) {
    meter.turn.output += result.usage.output_tokens
    meter.turn.cacheWrite += result.usage.cache_creation_input_tokens
  }
  return result
}

/** The guards as a mod of their own, for the test kit and the probe; in the janitor hooks/janitor-mods.ts makes these four calls. */
export const register: Register = (on, options) => {
  on("classic.PreToolUse", ($, e, next) => guardsPreToolUse($, e, next, options))
  on("classic.PostToolUse", { tool_name: /^(?:Edit|Write|MultiEdit|NotebookEdit|Bash|mcp__.*)$/ }, ($, e, next) => guardsPostToolUse($, e, next, options))
  on("turn.start", guardsTurnStart)
  on("turn.step", guardsTurnStep)
}
