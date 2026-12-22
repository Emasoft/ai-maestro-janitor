// harness-command (TRDD-O6ZCSAK6): run Claude Code harness slash commands (/reload-plugins --force,
// /reload-skills, /compact, /model, ...) from inside the harness process with $.command.run, instead
// of typing them into the terminal from an outside process (osascript, tmux send-keys), which the
// tool guard refused and which needs iTerm or tmux. Pure functions only: register.ts feeds engine
// answers in and carries the decisions out, so every rule below is unit-tested without the engine.
//
// The run and list_commands tools are adapted from the self-command dev tools of
// mods-expert-developer-plugin (hooks/self-command), which adapt the MIT self-command and command-hub
// mods; see NOTICE in this folder.
import type { CommandInfo } from "claude-code"

export const PLUGIN = "ai-maestro-janitor"
export const PLUGIN_KEY = "ai-maestro-janitor@ai-maestro-plugins"
export const RUN_TOOL = "run"
export const LIST_TOOL = "list_commands"
/** The full tool names Claude sees: mcp__<plugin>__<tool>. */
export const RUN_TOOL_FULL = `mcp__${PLUGIN}__${RUN_TOOL}`
export const LIST_TOOL_FULL = `mcp__${PLUGIN}__${LIST_TOOL}`

/** Every janitor sender of /reload-plugins forces it (user directive 2026-07-10, fleet_inject._ACTION_COMMAND). */
export const RELOAD_COMMAND = "reload-plugins"
export const RELOAD_ARGS = "--force"

/**
 * Wait after the session goes idle before the update reload: the person may be about to type. Shorter than the
 * nudge wait (hooks/nudge/logic.ts GRACE_MS, 20 s since 2026-12-22): a nudge starts a turn, and the reload would
 * then have to wait for the next idle.
 */
export const RELOAD_GRACE_MS = 10_000
/** Safety poll: session.state is not raised at load and bursts fold, so a tick looks again. */
export const TICK_MS = 60_000
/** $.store key: per session id, the installed janitor version this session already reloaded for. */
export const RELOADED_KEY = "harness-command-reloaded"
/** Sessions kept in RELOADED_KEY, newest first; older ones are dropped. */
export const MAX_SESSIONS = 50

/**
 * The commands that clear, end or swap the session: the run tool refuses them. The janitor never
 * types /clear on its own (TRDD-HM8WOCOO); lifting any of these is an owner decision.
 */
export const BLOCKED: ReadonlySet<string> = new Set(["clear", "exit", "quit", "logout", "login", "resume", "rewind", "branch"])

/** The one form a command name is compared in: leading slashes dropped, lowercase. */
export const normalName = (name: string): string => name.replace(/^\/+/, "").toLowerCase()

export const RUN_DESCRIPTION = [
  "Runs a Claude Code slash command of this session inside the harness, as if the person typed it, for example reload-plugins with args --force, reload-skills, compact or model.",
  "A command cannot run during your turn, so it is queued and runs once the session is idle, after this turn ends; its output is written to the transcript.",
  "Call this tool last in a turn, then end the turn.",
  "A command that opens a dialog (for example /model, which asks to confirm the switch) waits for the person to answer it.",
  `Refused: ${[...BLOCKED].map(n => `/${n}`).join(", ")}, because they clear, end or swap the session. list_commands names the rest.`,
].join(" ")

export const RUN_SCHEMA = {
  type: "object",
  properties: {
    command: { type: "string", description: "The command name without the slash, for example reload-plugins" },
    args: { type: "string", description: "The text after the name, as the person would type it, for example --force; omit it for none" },
  },
  required: ["command"],
  additionalProperties: false,
}

export const LIST_DESCRIPTION = "Lists the slash commands of this session by where they come from, with the ones the run tool refuses marked (blocked). With query it answers the commands whose name or description contains it."

export const LIST_SCHEMA = {
  type: "object",
  properties: { query: { type: "string", description: "Text to look for in command names and descriptions, any case" } },
  additionalProperties: false,
}

export type RunRequest = { command: string; args: string }

/**
 * The command a run call asks for, or why it is refused. The name is normalized once and every
 * check compares that one form: BLOCKED first, then the session command list. A name written with
 * its arguments ("compact keep the API") is split at the first space when args is left out.
 */
export function requestOf(input: Record<string, unknown>, commands: readonly Pick<CommandInfo, "name">[]): RunRequest | string {
  const written = typeof input.command === "string" ? input.command.trim() : ""
  const [first = "", ...rest] = written.split(/\s+/)
  const name = normalName(first)
  if (name === "") return "command is required: the command name without its slash"
  if (BLOCKED.has(name)) return `/${name} clears, ends or swaps the session, so the run tool refuses it`
  const listed = commands.find(c => normalName(c.name) === name)
  if (listed === undefined) return `/${name} is not a command of this session (list_commands names them)`
  const args = typeof input.args === "string" ? input.args.trim() : rest.join(" ")
  return { command: listed.name, args }
}

export const shown = (r: RunRequest): string => (r.args === "" ? `/${r.command}` : `/${r.command} ${r.args}`)

export const queuedText = (r: RunRequest): string =>
  `queued: ${shown(r)} runs once this turn ends and the session is idle; its output is written to the transcript. It has not run yet, so do not report an outcome now.`

/** One debug/ui log line for an outcome: the first line of the output or of the error. */
export function outcomeLine(r: RunRequest, outcome: { text?: string } | { error: string }): string {
  if ("error" in outcome) return `harness-command: ${shown(r)} did not run: ${firstLine(outcome.error)}`
  const out = firstLine(outcome.text ?? "")
  return `harness-command: ${shown(r)} ran${out === "" ? "" : `: ${out}`}`
}

export function firstLine(text: string): string {
  return (text.split("\n").map(l => l.trim()).find(l => l !== "") ?? "")
}

/** Where a command comes from, in words. */
export function sourceLabel(c: Pick<CommandInfo, "source" | "plugin">): string {
  if (c.source === "builtin") return "built-in"
  if (c.source === "user") return "user or project"
  if (c.source === "mcp") return "MCP server"
  return c.plugin === undefined ? "plugin" : `plugin ${c.plugin}`
}

/** The list_commands answer: names by source without a query, matching commands with descriptions with one. */
export function listText(commands: readonly CommandInfo[], query = ""): string {
  const q = query.trim().toLowerCase()
  const marked = (c: CommandInfo): string => (BLOCKED.has(normalName(c.name)) ? `${c.name} (blocked)` : c.name)
  const hits = q === "" ? [...commands] : commands.filter(c => c.name.toLowerCase().includes(q) || c.description.toLowerCase().includes(q))
  if (hits.length === 0) return `No command matches "${query.trim()}".`
  const groups = new Map<string, CommandInfo[]>()
  for (const c of hits) groups.set(sourceLabel(c), [...(groups.get(sourceLabel(c)) ?? []), c])
  if (q === "") {
    return [`${commands.length} commands; (blocked) means the run tool refuses it.`, ...[...groups].map(([label, m]) => `${label}: ${m.map(marked).join(", ")}`)].join("\n")
  }
  const lines = [`${hits.length} of ${commands.length} commands match "${query.trim()}".`]
  for (const [label, members] of groups) {
    lines.push(`${label}:`)
    for (const c of members) lines.push(`- /${marked(c)}: ${c.description}`)
  }
  return lines.join("\n")
}

// ---------- Reload after a janitor self-update ----------

/** One install record of installed_plugins.json (format version 2), the fields this mod reads. */
export type InstallRecord = { scope: string; projectPath?: string; installPath: string; version: string }

const trimSlash = (p: string): string => p.replace(/\/+$/, "") || "/"

/**
 * The install of this plugin that applies to `projectRoot`: a local or project install whose
 * projectPath is the root wins over the user install, as Claude Code resolves scopes. null when
 * the file is unreadable, of another shape, or names no install for this plugin.
 */
export function installFor(raw: string, projectRoot: string, key = PLUGIN_KEY): InstallRecord | null {
  let data: unknown
  try { data = JSON.parse(raw) } catch { return null }
  const list = (data as { plugins?: Record<string, unknown> } | null)?.plugins?.[key]
  if (!Array.isArray(list)) return null
  const records = list.filter((r): r is InstallRecord => typeof r === "object" && r !== null && typeof (r as InstallRecord).installPath === "string" && typeof (r as InstallRecord).version === "string" && typeof (r as InstallRecord).scope === "string")
  const root = trimSlash(projectRoot)
  const atRoot = (scope: string) => records.find(r => r.scope === scope && typeof r.projectPath === "string" && trimSlash(r.projectPath) === root)
  return atRoot("local") ?? atRoot("project") ?? records.find(r => r.scope === "user") ?? null
}

/** The folder that holds a path: the cache folder of the plugin when the path is one installed version. */
const parentOf = (p: string): string => {
  const t = trimSlash(p)
  const at = t.lastIndexOf("/")
  return at <= 0 ? "/" : t.slice(0, at)
}

/** Inputs of one reload decision, all read fresh right before it. */
export type ReloadGate = {
  interactive: boolean
  killSwitch: boolean
  modOff: boolean
  /** The person pressed Stop and has not typed since: the engine refuses $.command.run until then. */
  vetoed: boolean
  status: string
  promptEmpty: boolean
  idleForMs: number
  /** $.plugin.root: the copy this session runs. */
  runningRoot: string
  /** The version the plugin.json of the running copy names, or null when unreadable. */
  runningVersion: string | null
  install: InstallRecord | null
  /** plugin.json of the installed copy is readable and names install.version: the cache is settled. */
  installSettled: boolean
  /** The installed version this session already reloaded for, or null. */
  reloadedFor: string | null
}

/** A wait with retryInMs is looked at again then; any other wait waits for the next tick or idle. */
export type ReloadDecision = { kind: "reload"; version: string } | { kind: "wait"; why: string; retryInMs?: number } | { kind: "none"; why: string }

/**
 * Whether to run /reload-plugins --force now. Once per new installed version per session
 * (reloadedFor), only while the session is idle with an empty prompt box for RELOAD_GRACE_MS,
 * never in a non-interactive session, never with a kill switch set, never after a Stop until the
 * person types again, never while the new copy is still being fetched (janitor#271: a reload
 * mid-refetch returns fewer plugins), and never for a copy loaded from outside the plugin cache
 * (a --plugin-dir development session: a reload would not move it to the installed copy).
 */
export function decideReload(g: ReloadGate): ReloadDecision {
  if (g.killSwitch) return { kind: "none", why: "the janitor kill switch is set" }
  if (g.modOff) return { kind: "none", why: "harness-command is switched off" }
  if (!g.interactive) return { kind: "none", why: "not an interactive session" }
  if (g.install === null) return { kind: "none", why: "no install record for this plugin" }
  if (trimSlash(g.install.installPath) === trimSlash(g.runningRoot)) return { kind: "none", why: "this session runs the installed copy" }
  if (g.runningVersion === g.install.version) return { kind: "none", why: "this session runs the installed version" }
  if (parentOf(g.install.installPath) !== parentOf(g.runningRoot)) return { kind: "none", why: "this session runs a copy from outside the plugin cache" }
  if (g.reloadedFor === g.install.version) return { kind: "none", why: `already reloaded for ${g.install.version} in this session` }
  if (g.vetoed) return { kind: "wait", why: "the person pressed Stop; waiting for their next prompt" }
  if (!g.installSettled) return { kind: "wait", why: "the installed copy is not readable yet (cache mid-refetch)" }
  if (g.status !== "idle") return { kind: "wait", why: `session is ${g.status}` }
  if (!g.promptEmpty) return { kind: "wait", why: "the prompt box holds a draft" }
  if (g.idleForMs < RELOAD_GRACE_MS) return { kind: "wait", why: "idle grace not over", retryInMs: RELOAD_GRACE_MS - g.idleForMs }
  return { kind: "reload", version: g.install.version }
}

/** RELOADED_KEY with this session marked as reloaded for `version`, newest MAX_SESSIONS kept. */
export function markReloaded(stored: unknown, session: string, version: string, at: number): Record<string, { version: string; at: number }> {
  const base = typeof stored === "object" && stored !== null && !Array.isArray(stored) ? (stored as Record<string, { version: string; at: number }>) : {}
  const next = { ...base, [session]: { version, at } }
  return Object.fromEntries(Object.entries(next).sort(([, a], [, b]) => (b?.at ?? 0) - (a?.at ?? 0)).slice(0, MAX_SESSIONS))
}

export function reloadedFor(stored: unknown, session: string): string | null {
  if (typeof stored !== "object" || stored === null || Array.isArray(stored)) return null
  const v = (stored as Record<string, { version?: unknown }>)[session]?.version
  return typeof v === "string" ? v : null
}

/**
 * When this session reloaded for the copy it runs now (epoch ms), or null when nothing proves a reload: the
 * running version must be the installed one AND the one this session was marked for. A session that started
 * on the installed version, or still runs the old copy after a reload that changed nothing, gives null.
 */
export function confirmedReloadAt(stored: unknown, session: string, runningVersion: string | null, installedVersion: string | null): number | null {
  if (runningVersion === null || runningVersion !== installedVersion || reloadedFor(stored, session) !== runningVersion) return null
  const at = (stored as Record<string, { at?: unknown }>)[session]?.at
  return typeof at === "number" && Number.isFinite(at) ? at : null
}

/** The version a plugin.json text names, or null. */
export function manifestVersion(raw: string): string | null {
  try {
    const v = (JSON.parse(raw) as { version?: unknown }).version
    return typeof v === "string" ? v : null
  } catch { return null }
}

/**
 * The new value of the per-project reload-acked.ts after this session reloaded at `nowS`: the
 * dispatcher emits [janitor-reload] only while its generation (an epoch in seconds) is above the
 * ack, and a --force reload picked up every update made before it, so the ack moves to now. It
 * never moves back. null when nothing should be written.
 */
export function nextAck(currentRaw: string | null, nowS: number): string | null {
  const current = currentRaw === null ? 0 : Number.parseInt(currentRaw.trim(), 10)
  const cur = Number.isFinite(current) ? current : 0
  return nowS > cur ? String(nowS) : null
}

/** Environment values that place the kill switch, as scripts/lib/global_state.py reads them. */
export type JanitorEnv = { home?: string; controlDir?: string; globalStateDir?: string; xdgStateHome?: string }

function absolute(p: string | undefined, home: string | null): string | null {
  if (p === undefined || p === "") return null
  if (p.startsWith("~/") && home !== null) return `${home}${p.slice(1)}`.replace(/\/+$/, "")
  return p.startsWith("/") ? p.replace(/\/+$/, "") || "/" : null
}

/** The janitor control dir: JANITOR_CONTROL_DIR or ~/.claude/janitor-control. */
export function controlDir(env: JanitorEnv): string | null {
  const home = absolute(env.home, null)
  return absolute(env.controlDir, home) ?? (home === null ? null : `${home}/.claude/janitor-control`)
}

/** Both places of the machine-wide kill switch (global_state._flag_present_dual), as hooks/nudge reads them. */
export function killSwitchPaths(env: JanitorEnv): string[] {
  const home = absolute(env.home, null)
  const out: string[] = []
  const control = controlDir(env)
  if (control !== null) out.push(`${control}/kill-switch.flag`)
  const xdg = absolute(env.xdgStateHome, home)
  const globalDir = absolute(env.globalStateDir, home) ?? (xdg !== null ? `${xdg}/janitor` : home === null ? null : `${home}/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state`)
  if (globalDir !== null) out.push(`${globalDir}/kill-switch.flag`)
  return out
}

/** This mod alone off: both tools deny and no reload runs. */
export function modOffPath(env: JanitorEnv): string | null {
  const control = controlDir(env)
  return control === null ? null : `${control}/harness-command-off.flag`
}
