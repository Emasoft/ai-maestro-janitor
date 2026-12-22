import { expect, mock, test } from "claude-code/testing"

import {
  BLOCKED,
  RELOADED_KEY,
  RELOAD_GRACE_MS,
  confirmedReloadAt,
  decideReload,
  installFor,
  killSwitchPaths,
  listText,
  markReloaded,
  modOffPath,
  nextAck,
  reloadedFor,
  requestOf,
  type InstallRecord,
  type ReloadGate,
} from "../logic"

// Pure rules first, then engine tests that fire events through register.ts with every engine
// answer stubbed and a mock clock (the pattern of hooks/nudge/tests).

const ROOT = "/work"
const HOME = "/home/u"
const KEY = "ai-maestro-janitor@ai-maestro-plugins"
const T0 = 1_700_000_000_000
const SEC = 1_000
const RUN = "mcp__ai-maestro-janitor__run"
const LIST = "mcp__ai-maestro-janitor__list_commands"
const COMMANDS = [
  { name: "reload-plugins", description: "Reload plugins", source: "builtin" },
  { name: "reload-skills", description: "Reload skills", source: "builtin" },
  { name: "compact", description: "Compact the conversation", source: "builtin" },
  { name: "clear", description: "Clear the conversation", source: "builtin" },
  { name: "janitor-doctor", description: "Janitor health", source: "plugin", plugin: "ai-maestro-janitor" },
] as const

const installed = (records: InstallRecord[]): string => JSON.stringify({ version: 2, plugins: { [KEY]: records } })

// ---------- requestOf / listText ----------

test("requestOf keeps the listed name, splits args written into the name, and refuses blocked and unknown names", () => {
  expect(requestOf({ command: "/Reload-Plugins", args: " --force " }, COMMANDS)).toEqual({ command: "reload-plugins", args: "--force" })
  expect(requestOf({ command: "compact keep the API notes" }, COMMANDS)).toEqual({ command: "compact", args: "keep the API notes" })
  expect(requestOf({ command: "clear" }, COMMANDS)).toBe("/clear clears, ends or swaps the session, so the run tool refuses it")
  expect(requestOf({ command: "deploy" }, COMMANDS)).toBe("/deploy is not a command of this session (list_commands names them)")
  expect(requestOf({}, COMMANDS)).toBe("command is required: the command name without its slash")
  for (const name of ["clear", "exit", "quit", "logout", "login", "resume", "rewind", "branch"]) expect(BLOCKED.has(name)).toBe(true)
})

test("listText groups by source and marks the blocked commands", () => {
  const all = listText(COMMANDS as any)
  expect(all).toContain("built-in: reload-plugins, reload-skills, compact, clear (blocked)")
  expect(all).toContain("plugin ai-maestro-janitor: janitor-doctor")
  expect(listText(COMMANDS as any, "reload")).toContain("- /reload-skills: Reload skills")
  expect(listText(COMMANDS as any, "nothing-like-this")).toBe(`No command matches "nothing-like-this".`)
})

// ---------- installFor ----------

test("installFor prefers a local, then a project install at the root, over the user install", () => {
  const user = { scope: "user", installPath: "/c/3.1.0", version: "3.1.0" }
  const local = { scope: "local", projectPath: "/work/", installPath: "/c/3.0.0", version: "3.0.0" }
  const project = { scope: "project", projectPath: "/work", installPath: "/c/2.0.0", version: "2.0.0" }
  const elsewhere = { scope: "local", projectPath: "/other", installPath: "/c/1.0.0", version: "1.0.0" }
  expect(installFor(installed([user, elsewhere, project, local]), ROOT)).toEqual(local)
  expect(installFor(installed([user, project]), ROOT)).toEqual(project)
  expect(installFor(installed([elsewhere, user]), ROOT)).toEqual(user)
  expect(installFor(installed([elsewhere]), ROOT)).toBeNull()
  expect(installFor("{not json", ROOT)).toBeNull()
  expect(installFor(JSON.stringify({ plugins: { [KEY]: "x" } }), ROOT)).toBeNull()
})

// ---------- decideReload ----------

const gate = (over: Partial<ReloadGate> = {}): ReloadGate => ({
  interactive: true,
  killSwitch: false,
  modOff: false,
  vetoed: false,
  status: "idle",
  promptEmpty: true,
  idleForMs: RELOAD_GRACE_MS,
  runningRoot: "/c/ai-maestro-janitor/3.13.1",
  runningVersion: "3.13.1",
  install: { scope: "user", installPath: "/c/ai-maestro-janitor/3.14.0", version: "3.14.0" },
  installSettled: true,
  reloadedFor: null,
  ...over,
})

test("decideReload reloads once a newer copy is installed and the session idled through the grace", () => {
  expect(decideReload(gate())).toEqual({ kind: "reload", version: "3.14.0" })
})

test("decideReload never reloads with a kill switch, switched off, non-interactive, or with no install record", () => {
  expect(decideReload(gate({ killSwitch: true })).kind).toBe("none")
  expect(decideReload(gate({ modOff: true })).kind).toBe("none")
  expect(decideReload(gate({ interactive: false })).kind).toBe("none")
  expect(decideReload(gate({ install: null })).kind).toBe("none")
})

test("decideReload: once per installed version per session, and never for the copy it already runs or a --plugin-dir copy", () => {
  expect(decideReload(gate({ reloadedFor: "3.14.0" })).kind).toBe("none")
  expect(decideReload(gate({ reloadedFor: "3.13.9" })).kind).toBe("reload")
  expect(decideReload(gate({ runningRoot: "/c/ai-maestro-janitor/3.14.0/" })).kind).toBe("none")
  expect(decideReload(gate({ runningRoot: "/repo/ai-maestro-janitor" }))).toEqual({ kind: "none", why: "this session runs a copy from outside the plugin cache" })
})

test("decideReload waits while busy, after a Stop, with a draft, mid-refetch, or inside the grace", () => {
  expect(decideReload(gate({ status: "busy" })).kind).toBe("wait")
  expect(decideReload(gate({ status: "waiting" })).kind).toBe("wait")
  expect(decideReload(gate({ vetoed: true })).kind).toBe("wait")
  expect(decideReload(gate({ promptEmpty: false })).kind).toBe("wait")
  expect(decideReload(gate({ installSettled: false })).kind).toBe("wait")
  expect(decideReload(gate({ idleForMs: RELOAD_GRACE_MS - 5 * SEC }))).toEqual({ kind: "wait", why: "idle grace not over", retryInMs: 5 * SEC })
  // Only the grace wait asks for a retry time; the others wait for the next tick or idle.
  expect(decideReload(gate({ promptEmpty: false }))).toEqual({ kind: "wait", why: "the prompt box holds a draft" })
})

test("markReloaded and reloadedFor keep one entry per session, newest first, capped", () => {
  let stored: unknown = undefined
  for (let i = 0; i < 60; i += 1) stored = markReloaded(stored, `s${i}`, "1.0.0", i)
  expect(Object.keys(stored as object).length).toBe(50)
  expect(reloadedFor(stored, "s59")).toBe("1.0.0")
  expect(reloadedFor(stored, "s0")).toBeNull()
  expect(reloadedFor("corrupt", "s1")).toBeNull()
  expect(reloadedFor(markReloaded({ s1: { version: "1.0.0", at: 1 } }, "s1", "2.0.0", 2), "s1")).toBe("2.0.0")
})

test("confirmedReloadAt proves a reload only when the marked, the running and the installed version are one", () => {
  const stored = { s1: { version: "2.0.0", at: 77 } }
  expect(confirmedReloadAt(stored, "s1", "2.0.0", "2.0.0")).toBe(77)
  expect(confirmedReloadAt(stored, "s1", "1.0.0", "2.0.0")).toBeNull()
  expect(confirmedReloadAt(stored, "s1", "2.0.0", "3.0.0")).toBeNull()
  expect(confirmedReloadAt(stored, "s1", "3.0.0", "3.0.0")).toBeNull()
  expect(confirmedReloadAt(stored, "s2", "2.0.0", "2.0.0")).toBeNull()
  expect(confirmedReloadAt(stored, "s1", null, null)).toBeNull()
  expect(confirmedReloadAt({ s1: { version: "2.0.0" } }, "s1", "2.0.0", "2.0.0")).toBeNull()
  expect(confirmedReloadAt("corrupt", "s1", "2.0.0", "2.0.0")).toBeNull()
})

test("nextAck only moves the dispatcher ack forward", () => {
  expect(nextAck(null, 100)).toBe("100")
  expect(nextAck("99\n", 100)).toBe("100")
  expect(nextAck("100", 100)).toBeNull()
  expect(nextAck("200", 100)).toBeNull()
  expect(nextAck("garbage", 100)).toBe("100")
})

test("the kill switch and the off flag sit in the janitor control dir", () => {
  expect(killSwitchPaths({ home: HOME })).toEqual([`${HOME}/.claude/janitor-control/kill-switch.flag`, `${HOME}/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state/kill-switch.flag`])
  expect(modOffPath({ home: HOME })).toBe(`${HOME}/.claude/janitor-control/harness-command-off.flag`)
  expect(modOffPath({ home: HOME, controlDir: "/ctl" })).toBe("/ctl/harness-command-off.flag")
  expect(modOffPath({})).toBeNull()
})

// ---------- engine ----------

type World = { status: "idle" | "busy" | "waiting"; draft: string; session: string; files: Map<string, string>; ran: string[]; failing: string | null; store: Map<string, unknown>; logs: string[]; registered: string[]; running: string | null; runningVersion: string; newSettled: boolean }

const MANIFEST = "/.claude-plugin/plugin.json"
const INSTALLED = `${HOME}/.claude/plugins/installed_plugins.json`

function engine(on: any, $: any, over: Partial<World> = {}) {
  const w: World = { status: "idle", draft: "", session: "s1", files: new Map(), ran: [], failing: null, store: new Map(), logs: [], registered: [], running: null, runningVersion: "3.13.1", newSettled: true, ...over }
  const clock = mock.clock(on, { now: T0 })
  on("session.start", () => ({ cwd: ROOT }))
  on("session.state", ($$: any, e: any) => ({ status: e.status }))
  on("session.stop", ($$: any, e: any) => ({ isTurnRunning: e.isTurnRunning }))
  on("session.id", () => ({ value: w.session }))
  on("session.root", () => ({ value: ROOT }))
  on("session.info", () => ({ value: { transcriptPath: "", state: { status: w.status } } }))
  on("prompt.read", () => ({ value: { text: w.draft, cursor: 0 } }))
  on("prompt.submit", ($$: any, e: any) => ({ text: e.text, origin: e.origin }))
  on("env.get", ($$: any, e: any) => ({ value: e.name === "HOME" ? HOME : undefined }))
  on("store.get", ($$: any, e: any) => ({ value: w.store.get(e.key) }))
  on("store.set", ($$: any, e: any) => {
    w.store.set(e.key, e.value)
    return { value: undefined }
  })
  on("tool.register", ($$: any, e: any) => {
    w.registered.push(e.name)
    return { value: { tool: `mcp__ai-maestro-janitor__${e.name}` } }
  })
  on("command.list", () => ({ value: COMMANDS }))
  // A throw makes $.command.run reject, as the engine refusal would.
  on("command.run", ($$: any, e: any) => {
    if (e.command === w.failing) throw new Error(`${e.command} refused`)
    w.ran.push(`${e.command} ${e.args}`.trim())
    return { text: `${e.command} done` }
  })
  on("fs.exists", ($$: any, e: any) => ({ value: w.files.has(e.path) }))
  on("fs.read", ($$: any, e: any) => {
    const path = String(e.path)
    // The mod reads the running copy manifest under $.plugin.root first; that path tells the test
    // where the running copy is, and the installed copy is put beside it in the same cache folder.
    if (path.endsWith(MANIFEST)) {
      const dir = path.slice(0, -MANIFEST.length)
      if (dir.endsWith("/9.9.9")) return w.newSettled ? { value: JSON.stringify({ version: "9.9.9" }) } : { deny: "ENOENT" }
      w.running = dir
      return { value: JSON.stringify({ name: "ai-maestro-janitor", version: w.runningVersion }) }
    }
    if (path === INSTALLED) {
      if (w.running === null) return { deny: "ENOENT" }
      const next = `${w.running.slice(0, w.running.lastIndexOf("/"))}/9.9.9`
      return { value: installed([{ scope: "user", installPath: next, version: "9.9.9" }]) }
    }
    return w.files.has(path) ? { value: w.files.get(path) } : { deny: "ENOENT" }
  })
  on("fs.write", ($$: any, e: any) => {
    w.files.set(e.path, String(e.data ?? e.text))
    return { value: undefined }
  })
  on("fs.remove", ($$: any, e: any) => {
    w.files.delete(e.path)
    return { value: undefined }
  })
  on("ui.log", ($$: any, e: any) => {
    w.logs.push(e.text)
    return { value: undefined }
  })
  async function to(offset: number, step = SEC): Promise<void> {
    while (clock.now() < T0 + offset) {
      await clock.advance(Math.min(step, T0 + offset - clock.now()))
      await clock.settle()
    }
  }
  return { w, clock, to }
}

const start = ($: any, isInteractive = true) => $.session.start({ surface: isInteractive ? "terminal" : null, isInteractive, cwd: ROOT })
const ACK = `${ROOT}/.janitor/state/reload-acked.ts`

test("both tools register at session start, not deferred", async ($, on) => {
  const { w } = engine(on, $)
  await start($)
  expect(w.registered).toEqual(["run", "list_commands"])
})

test("the run tool queues the command and runs it from a timer, after the hook returned", async ($, on) => {
  const { w, clock } = engine(on, $)
  await start($, false)
  const answer = await $.tool.call({ tool: RUN, command: "reload-plugins", args: "--force" } as any)
  expect(String(answer.result)).toContain("queued: /reload-plugins --force")
  await clock.settle()
  expect(w.ran).toEqual(["reload-plugins --force"])
  expect(w.logs.some(l => l === "harness-command: /reload-plugins --force ran: reload-plugins done")).toBe(true)
})

test("the run tool refuses blocked and unknown commands and runs nothing", async ($, on) => {
  const { w, clock } = engine(on, $)
  await start($, false)
  expect((await $.tool.call({ tool: RUN, command: "clear" } as any)).deny).toBe("/clear clears, ends or swaps the session, so the run tool refuses it")
  expect((await $.tool.call({ tool: RUN, command: "deploy" } as any)).deny).toBe("/deploy is not a command of this session (list_commands names them)")
  await clock.settle()
  expect(w.ran).toEqual([])
})

test("the kill switch and the off flag deny the run tool", async ($, on) => {
  const { w, clock } = engine(on, $)
  await start($, false)
  w.files.set(`${HOME}/.claude/janitor-control/harness-command-off.flag`, "")
  expect((await $.tool.call({ tool: RUN, command: "compact" } as any)).deny).toContain("switched off")
  w.files.set(`${HOME}/.claude/janitor-control/kill-switch.flag`, "")
  expect((await $.tool.call({ tool: RUN, command: "compact" } as any)).deny).toContain("kill switch")
  await clock.settle()
  expect(w.ran).toEqual([])
})

test("list_commands answers the grouped list", async ($, on) => {
  engine(on, $)
  await start($, false)
  expect((await $.tool.call({ tool: LIST } as any)).result).toBe(listText(COMMANDS as any))
})

test("the off flag denies list_commands with the reason run gives, and lifting it brings the list back", async ($, on) => {
  const { w } = engine(on, $)
  await start($, false)
  const flag = `${HOME}/.claude/janitor-control/harness-command-off.flag`
  w.files.set(flag, "")
  const denied = await $.tool.call({ tool: LIST } as any)
  expect(denied.deny).toBe("harness-command is switched off (harness-command-off.flag in the janitor control dir)")
  expect(denied.result).toBeUndefined()
  expect((await $.tool.call({ tool: RUN, command: "compact" } as any)).deny).toBe(denied.deny)
  w.files.delete(flag)
  expect((await $.tool.call({ tool: LIST } as any)).result).toBe(listText(COMMANDS as any))
})

test("either kill switch file denies list_commands, a query included, with the reason run gives", async ($, on) => {
  const { w } = engine(on, $)
  await start($, false)
  for (const flag of killSwitchPaths({ home: HOME })) {
    w.files.set(flag, "")
    const denied = await $.tool.call({ tool: LIST, query: "reload" } as any)
    expect(denied.deny).toBe("the janitor kill switch is set, so harness-command runs nothing")
    expect(denied.result).toBeUndefined()
    expect((await $.tool.call({ tool: RUN, command: "compact" } as any)).deny).toBe(denied.deny)
    w.files.delete(flag)
  }
})

test("the new copy moves the dispatcher ack to the time of the reload that brought it, and only then", async ($, on) => {
  const { w, to } = engine(on, $)
  await start($)
  await to(RELOAD_GRACE_MS + 2 * SEC)
  expect(w.files.has(ACK)).toBe(false)
  const at = (w.store.get(RELOADED_KEY) as Record<string, { at: number }>).s1?.at ?? 0
  w.runningVersion = "9.9.9"
  await to(5 * 60 * SEC)
  expect(at).toBeGreaterThanOrEqual(T0 + RELOAD_GRACE_MS)
  expect(w.files.get(ACK)).toBe(String(Math.floor(at / 1000)))
  expect(w.ran).toEqual(["reload-plugins --force"])
})

test("after a self-update an idle session reloads once and marks the version", async ($, on) => {
  const { w, to } = engine(on, $)
  await start($)
  await to(RELOAD_GRACE_MS - 2 * SEC)
  expect(w.ran).toEqual([])
  await to(RELOAD_GRACE_MS + 2 * SEC)
  expect(w.ran).toEqual(["reload-plugins --force"])
  expect(reloadedFor(w.store.get(RELOADED_KEY), "s1")).toBe("9.9.9")
  // The old copy still runs, so nothing is proven yet and the marker of the heartbeat stays owed.
  expect(w.files.has(ACK)).toBe(false)
  // More idles and ticks: still one reload for that version in this session.
  await $.session.state({ status: "busy" })
  await $.session.state({ status: "idle" })
  await to(5 * 60 * SEC)
  expect(w.ran).toEqual(["reload-plugins --force"])
})

test("a non-interactive session never reloads on its own", async ($, on) => {
  const { w, to } = engine(on, $)
  await start($, false)
  await to(5 * 60 * SEC)
  expect(w.ran).toEqual([])
})

test("a draft in the prompt box holds the reload until the box is empty", async ($, on) => {
  const { w, to } = engine(on, $, { draft: "half a sentence" })
  await start($)
  await to(RELOAD_GRACE_MS + 30 * SEC)
  expect(w.ran).toEqual([])
  w.draft = ""
  await to(RELOAD_GRACE_MS + 90 * SEC)
  expect(w.ran).toEqual(["reload-plugins --force"])
})

test("busy cancels the wait; the next idle starts a fresh grace", async ($, on) => {
  const { w, to } = engine(on, $)
  await start($)
  await to(RELOAD_GRACE_MS - 5 * SEC)
  w.status = "busy"
  await $.session.state({ status: "busy" })
  await to(50 * SEC)
  expect(w.ran).toEqual([])
  w.status = "idle"
  await $.session.state({ status: "idle" })
  await to(50 * SEC + RELOAD_GRACE_MS - 2 * SEC)
  expect(w.ran).toEqual([])
  await to(50 * SEC + RELOAD_GRACE_MS + 2 * SEC)
  expect(w.ran).toEqual(["reload-plugins --force"])
})

test("after Stop no reload until the person types again", async ($, on) => {
  const { w, to } = engine(on, $)
  await start($)
  await $.session.stop({ isTurnRunning: false })
  await to(3 * 60 * SEC)
  expect(w.ran).toEqual([])
  await $.prompt.submit({ text: "carry on", wait: false, origin: { kind: "composer" } })
  await $.session.state({ status: "idle" })
  await to(3 * 60 * SEC + RELOAD_GRACE_MS + 2 * SEC)
  expect(w.ran).toEqual(["reload-plugins --force"])
})

test("the kill switch keeps the automatic reload from running", async ($, on) => {
  const { w, to } = engine(on, $)
  w.files.set(`${HOME}/.claude/janitor-control/kill-switch.flag`, "")
  await start($)
  await to(5 * 60 * SEC)
  expect(w.ran).toEqual([])
})

test("a copy still being fetched waits; the reload runs once its plugin.json names the version", async ($, on) => {
  const { w, to } = engine(on, $, { newSettled: false })
  await start($)
  await to(2 * 60 * SEC)
  expect(w.ran).toEqual([])
  w.newSettled = true
  await to(4 * 60 * SEC)
  expect(w.ran).toEqual(["reload-plugins --force"])
})

test("a session already on the installed version never reloads", async ($, on) => {
  const { w, to } = engine(on, $, { runningVersion: "9.9.9" })
  await start($)
  await to(5 * 60 * SEC)
  expect(w.ran).toEqual([])
})

test("a reload that reports success but changes nothing leaves the dispatcher ack alone, so the marker stays the fallback", async ($, on) => {
  const { w, to } = engine(on, $)
  w.files.set(ACK, "1234")
  await start($)
  await to(5 * 60 * SEC)
  expect(w.ran).toEqual(["reload-plugins --force"])
  expect(w.files.get(ACK)).toBe("1234")
})

test("a refused reload leaves the dispatcher ack alone and is not retried for that version", async ($, on) => {
  const { w, to } = engine(on, $, { failing: "reload-plugins" })
  w.files.set(ACK, "1234")
  await start($)
  await to(RELOAD_GRACE_MS + 2 * SEC)
  expect(w.files.get(ACK)).toBe("1234")
  expect(w.logs.some(l => l.startsWith("harness-command: /reload-plugins --force did not run"))).toBe(true)
  await to(5 * 60 * SEC)
  expect(reloadedFor(w.store.get(RELOADED_KEY), "s1")).toBe("9.9.9")
})
