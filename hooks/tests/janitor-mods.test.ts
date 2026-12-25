import { expect, mock, test } from "claude-code/testing"

import { LIST_TOOL_FULL, RELOADED_KEY, RELOAD_GRACE_MS, RUN_TOOL_FULL } from "../harness-command/logic"
import { register } from "../janitor-mods"
import { GRACE_MS } from "../nudge/logic"
import { World } from "./turns-world"

// hooks/janitor-mods.ts, two ways. Direct: `register` gets a recording `on`, and the hooks it hands
// over are called with a fake `$`, so the REAL handlers of either mod can be made to throw in every
// shared event (at a timer cancel before `next`, at a clock read after it), which no stub of the
// test kit can do. Engine: events fired through the loaded module, with every engine answer stubbed.
// The rules of each mod are tested in its own tests folder, against its own register.ts.
// Run: scripts/run_secret_shield_tests.py --mod janitor-mods.

const SHARED = ["session.start", "session.state", "session.stop", "prompt.submit"]
// turn.start runs the nudge and then the guards, turn.complete the nudge alone.
const OF_TURN = ["turn.start", "turn.complete"]
const NUDGE = "nudge"
const HARNESS = "harness-command"
const T0 = 1_700_000_000_000
const SEC = 1_000
/** The five groups load in each engine test, and a full machine lets it run past the 5 s of the test kit. */
const PATIENT = { timeoutMs: 30_000 }

// ---------- Direct ----------

type Row = { event: string; matcher: any; hook: any; onError: any }

function registered(): Row[] {
  const rows: Row[] = []
  const on = (event: string, ...rest: any[]) => {
    const row: Row = { event, matcher: rest.length > 1 ? rest[0] : null, hook: rest[rest.length - 1], onError: null }
    rows.push(row)
    return { catch: (handler: any) => { row.onError = handler } }
  }
  register(on as any, {} as any)
  return rows
}

const hookOf = (event: string): any => registered().find(r => r.event === event)?.hook

/** One fake engine: which mod owns a timer is told by its delay, the grace of that mod. */
function fake() {
  const w = {
    /** The mods whose timer throws when it is cancelled: both mods cancel theirs before they call `next`. */
    cancelThrows: [] as string[],
    /** The n-th $.clock.now() call that rejects, 0 for none: both mods read the clock after `next`. */
    nowThrowsAt: 0,
    logThrows: false,
    scheduled: [] as string[],
    cancelled: [] as string[],
    logs: [] as { text: string; to: string | undefined }[],
    nexts: [] as unknown[],
    nowCalls: 0,
  }
  const $ = {
    clock: {
      now: async () => {
        w.nowCalls += 1
        if (w.nowCalls === w.nowThrowsAt) throw new Error("clock refused")
        return T0
      },
      every: () => ({ cancel: () => undefined }),
      after: (ms: number) => {
        // harness-command also moves the reload ack from a timer of its own, which schedules nothing to wait for.
        if (ms === 0) return { cancel: () => undefined }
        const owner = ms === GRACE_MS ? NUDGE : ms === RELOAD_GRACE_MS ? HARNESS : `unknown ${ms}`
        w.scheduled.push(owner)
        return {
          cancel: () => {
            w.cancelled.push(owner)
            if (w.cancelThrows.includes(owner)) throw new Error(`${owner} timer broke`)
          },
        }
      },
    },
    tool: { register: async () => ({ tool: "" }) },
    ui: {
      status: () => undefined,
      log: (text: string, options?: { to?: string }) => {
        if (w.logThrows) throw new Error("log refused")
        w.logs.push({ text, to: options?.to })
      },
    },
  }
  const answer = { from: "claude code" }
  const next = async (e: unknown) => {
    w.nexts.push(e)
    return answer
  }
  const reset = () => {
    w.scheduled = []
    w.cancelled = []
    w.logs = []
    w.nexts = []
    w.nowCalls = 0
  }
  // The module state is shared by every direct test of this file, so each one starts a session first:
  // that arms one timer per mod, and a timer from an earlier test never throws again.
  const begin = async () => {
    await hookOf("session.start")($, START, next)
    expect(w.scheduled).toEqual([HARNESS, NUDGE])
    reset()
  }
  return { w, $, answer, next, begin }
}

const START = { surface: "terminal", isInteractive: true, cwd: "/work" }

// Every shared event with a place where each mod can throw. `effect` is what the OTHER mod does in
// that event, the proof that it was not skipped: it sets its timer, or it cancels it.
const CASES = [
  { name: "session.start", event: "session.start", e: START, at: "after", effect: "scheduled" },
  { name: "session.state idle", event: "session.state", e: { status: "idle" }, at: "after", effect: "scheduled" },
  { name: "session.state waiting", event: "session.state", e: { status: "waiting" }, at: "before", effect: "cancelled" },
  { name: "session.stop", event: "session.stop", e: { isTurnRunning: false }, at: "before", effect: "cancelled" },
  { name: "prompt.submit", event: "prompt.submit", e: { text: "go on", wait: false, origin: { kind: "composer" } }, at: "before", effect: "cancelled" },
] as const

test("each event is registered once; the shared ones come first, then those of a turn, then the two tools, then the events of one group", () => {
  const rows = registered()
  const owned = OWNED.map(([, event]) => event)
  expect(rows.map(r => r.event)).toEqual([...SHARED, ...OF_TURN, "tool.call", "tool.call", ...owned.slice(0, 2), "turn.step", ...owned.slice(2)])
  const tools = rows.filter(r => r.event === "tool.call")
  const names = [RUN_TOOL_FULL, LIST_TOOL_FULL]
  for (const [i, tool] of tools.entries()) {
    expect(names.map(name => tool.matcher.tool.test(name))).toEqual(names.map((_, j) => i === j))
    expect(typeof tool.onError).toBe("function")
  }
  // Three other events look at a part of their calls: the tool outputs the guards check, and the worktrees labelled twig.
  const narrowed = rows.filter(r => r.matcher !== null && !tools.includes(r))
  expect(narrowed.map(r => r.event)).toEqual(["classic.PostToolUse", "vcs.status", "vcs.release"])
  expect(narrowed.slice(1).map(r => r.matcher)).toEqual([{ vcs: "twig" }, { vcs: "twig" }])
  const { tool_name: looksAt } = rows.find(r => r.event === "classic.PostToolUse")?.matcher
  expect(["Edit", "Write", "MultiEdit", "NotebookEdit", "Bash", "mcp__a__b"].every(name => looksAt.test(name))).toBe(true)
  expect(["Read", "Edits", "BashOutput", "x_mcp__a", "Agent"].some(name => looksAt.test(name))).toBe(false)
})

test("prompt.submit keeps its pass-through .catch", async () => {
  const f = fake()
  const row = registered().find(r => r.event === "prompt.submit")
  const e = { text: "hello" }
  expect(await row?.onError(f.$, e, f.next)).toBe(f.answer)
  expect(f.w.nexts).toEqual([e])
})

for (const c of CASES) {
  test(`${c.name}: both mods see it, next runs once with the event, and its result comes back`, async () => {
    const f = fake()
    await f.begin()
    expect(await hookOf(c.event)(f.$, c.e, f.next)).toBe(f.answer)
    expect(f.w.nexts.length).toBe(1)
    expect(f.w.nexts[0]).toBe(c.e)
    expect([...f.w[c.effect]].sort()).toEqual([HARNESS, NUDGE].sort())
    expect(f.w.logs).toEqual([])
  })

  for (const broken of [NUDGE, HARNESS]) {
    test(`${c.name}: a throw in ${broken} ${c.at} next is logged to debug, the other mod runs, next runs once`, async () => {
      const f = fake()
      await f.begin()
      // The clock is read by harness-command first: it sits below nudge, so its code after `next` runs first.
      if (c.at === "after") f.w.nowThrowsAt = broken === HARNESS ? 1 : 2
      else f.w.cancelThrows = [broken]
      const result = await hookOf(c.event)(f.$, c.e, f.next)
      f.w.cancelThrows = []
      expect(result).toBe(f.answer)
      expect(f.w.nexts.length).toBe(1)
      expect(f.w[c.effect]).toContain(broken === NUDGE ? HARNESS : NUDGE)
      expect(f.w.logs.length).toBe(1)
      expect(f.w.logs[0]?.to).toBe("debug")
      expect(f.w.logs[0]?.text.startsWith(`janitor-mods: ${broken} ${c.event} threw, the event went on without it: `)).toBe(true)
    })
  }

  test(`${c.name}: a failure from below goes up as it came, asked for once and blamed on no mod`, async () => {
    const f = fake()
    await f.begin()
    const failure = new Error("the event itself failed")
    let calls = 0
    let caught: unknown = null
    try {
      await hookOf(c.event)(f.$, c.e, async () => {
        calls += 1
        throw failure
      })
    } catch (err) {
      caught = err
    }
    expect(caught).toBe(failure)
    expect(calls).toBe(1)
    expect(f.w.logs).toEqual([])
  })
}

test("turn.start: the nudge and the guards both see it, a throw in either is logged, and next runs once", async () => {
  for (const broken of [[], [NUDGE], ["guards"], [NUDGE, "guards"]]) {
    const f = fake()
    await f.begin()
    let reads = 0
    let readsAtNext = 0
    // guards calls nothing that could fail here, but each mod reads agentId once, nudge first: the second read is that of guards.
    const e = {
      turnId: "t",
      text: "go",
      get agentId() {
        reads += 1
        if (reads === 2 && broken.includes("guards")) throw new Error("agentId refused")
        return undefined
      },
    }
    if (broken.includes(NUDGE)) f.w.cancelThrows = [NUDGE]
    const result = await hookOf("turn.start")(f.$, e, async (seen: unknown) => {
      readsAtNext = reads
      return f.next(seen)
    })
    f.w.cancelThrows = []
    // Counted before the toBe(e) below, which reads every field of the event once more.
    expect([readsAtNext, reads]).toEqual([2, 2])
    expect(result).toBe(f.answer)
    expect(f.w.nexts.length).toBe(1)
    expect(f.w.nexts[0]).toBe(e)
    expect(f.w.cancelled).toEqual([NUDGE])
    expect(f.w.logs.map(l => [l.text.split(" threw")[0], l.to]).sort()).toEqual([...broken].sort().map(mod => [`janitor-mods: ${mod} turn.start`, "debug"]))
  }
})

test("both mods throwing in one event: two log lines, next once, the result comes back", async () => {
  const f = fake()
  await f.begin()
  f.w.cancelThrows = [NUDGE, HARNESS]
  const result = await hookOf("session.stop")(f.$, { isTurnRunning: true }, f.next)
  f.w.cancelThrows = []
  expect(result).toBe(f.answer)
  expect(f.w.nexts.length).toBe(1)
  expect(f.w.logs.map(l => l.text.split(" threw")[0])).toEqual(["janitor-mods: nudge session.stop", "janitor-mods: harness-command session.stop"])
})

test("a log call that throws does not cost the event either", async () => {
  const f = fake()
  await f.begin()
  f.w.cancelThrows = [NUDGE]
  f.w.logThrows = true
  const result = await hookOf("prompt.submit")(f.$, { text: "x", origin: { kind: "composer" } }, f.next)
  f.w.cancelThrows = []
  expect(result).toBe(f.answer)
  expect(f.w.nexts.length).toBe(1)
})

test("both mods note a Stop and a session that waits before anything is awaited", async () => {
  for (const [event, e] of [["session.stop", { isTurnRunning: true }], ["session.state", { status: "waiting" }]] as const) {
    const f = fake()
    await f.begin()
    const running = hookOf(event)(f.$, e, f.next)
    // Still in the same turn of the event loop: a move that folds in behind an idle must win.
    expect(f.w.cancelled).toEqual([NUDGE, HARNESS])
    expect(f.w.nexts.length).toBe(1)
    await running
  }
})

// ---------- Engine ----------

const ROOT = "/work"
const HOME = "/home/u"

/** Stubs what both mods call; `nowDeniedAt` makes the n-th $.clock.now() of the module reject. */
function engine(on: any, nowDeniedAt = 0) {
  const fired: string[] = []
  const registeredTools: string[] = []
  const logs: { text: string; to: string }[] = []
  // What only that mod does on its timer: nudge reads the board, harness-command its reload marker.
  const boardReads: number[] = []
  const markerReads: number[] = []
  let nowCalls = 0
  // mock.clock registers its stubs through the `on` it gets, so one of them can be wrapped.
  const clock = mock.clock(((event: string, hook: any) => on(event, event !== "clock.now" ? hook : ($: any, e: any, next: any) => {
    nowCalls += 1
    return nowCalls === nowDeniedAt ? { deny: "clock refused" } : hook($, e, next)
  })) as any, { now: T0 })
  mock.env(on, { HOME })
  const pass = (event: string, result: (e: any) => unknown) => on(event, ($: any, e: any) => {
    fired.push(event)
    return result(e)
  })
  pass("session.start", () => ({ cwd: ROOT }))
  pass("session.state", e => ({ status: e.status }))
  pass("session.stop", e => ({ isTurnRunning: e.isTurnRunning }))
  pass("prompt.submit", e => ({ text: e.text, origin: e.origin }))
  pass("turn.start", e => ({ turnId: e.turnId }))
  pass("turn.complete", e => ({ text: e.answer }))
  on("session.id", () => ({ value: "s1" }))
  on("session.root", () => ({ value: ROOT }))
  on("session.info", () => ({ value: { transcriptPath: "", state: { status: "idle" } } }))
  on("prompt.read", () => ({ value: { text: "", cursor: 0 } }))
  on("process.hookEnv", () => ({ value: {} }))
  on("process.run", () => {
    boardReads.push(clock.now() - T0)
    return { deny: "no board here" }
  })
  on("store.get", ($: any, e: any) => {
    if (e.key === RELOADED_KEY) markerReads.push(clock.now() - T0)
    return { value: undefined }
  })
  on("tool.register", ($: any, e: any) => {
    registeredTools.push(e.name)
    return { value: { tool: `mcp__ai-maestro-janitor__${e.name}` } }
  })
  on("command.list", () => ({ value: [{ name: "compact", description: "Compact the conversation", source: "builtin" }] }))
  on("fs.exists", ($: any, e: any) => ({ value: e.path === `${HOME}/.local/bin/uv` }))
  on("fs.read", () => ({ deny: "ENOENT" }))
  on("ui.status", () => ({ value: undefined }))
  on("ui.log", ($: any, e: any) => {
    logs.push({ text: e.text, to: e.to })
    return { value: undefined }
  })
  async function to(offset: number): Promise<void> {
    while (clock.now() < T0 + offset) {
      await clock.advance(Math.min(SEC, T0 + offset - clock.now()))
      await clock.settle()
    }
  }
  return { fired, registeredTools, logs, boardReads, markerReads, to }
}

const start = ($: any) => $.session.start({ surface: "terminal", isInteractive: true, cwd: ROOT })
const threw = (logs: { text: string; to: string }[]) => logs.filter(l => l.text.startsWith("janitor-mods: "))

test("loaded by the engine, each event reaches Claude Code once and both mods work from their timers", PATIENT, async ($, on) => {
  const w = engine(on)
  await start($)
  expect(w.registeredTools).toEqual(["run", "list_commands"])
  // An owed reload runs before the nudge starts a turn.
  expect(RELOAD_GRACE_MS).toBeLessThan(GRACE_MS)
  await w.to(RELOAD_GRACE_MS + SEC)
  expect(w.markerReads.length).toBe(1)
  expect(w.boardReads.length).toBe(0)
  await w.to(GRACE_MS + SEC)
  expect(w.boardReads.length).toBe(1)
  await $.session.stop({ isTurnRunning: false } as any)
  await $.prompt.submit({ text: "go on", wait: false, origin: { kind: "composer" } } as any)
  await $.session.state({ status: "busy" } as any)
  await $.turn.start({ turnId: "t1", text: "go on" } as any)
  await $.turn.complete({ turnId: "t1", answer: "", durationMs: 0, reason: "answer" } as any)
  expect(w.fired).toEqual(["session.start", "session.stop", "prompt.submit", "session.state", "turn.start", "turn.complete"])
  expect(String((await $.tool.call({ tool: LIST_TOOL_FULL } as any)).result)).toContain("built-in: compact")
  expect(threw(w.logs)).toEqual([])
})

test("in the engine, harness-command failing at session start leaves the nudge running", PATIENT, async ($, on) => {
  const w = engine(on, 1)
  expect((await start($)).cwd).toBe(ROOT)
  expect(w.fired).toEqual(["session.start"])
  expect(threw(w.logs).map(l => [l.text.split(" threw")[0], l.to])).toEqual([["janitor-mods: harness-command session.start", "debug"]])
  await w.to(GRACE_MS + SEC)
  expect(w.boardReads.length).toBe(1)
})

test("in the engine, the nudge failing at session start leaves harness-command running", PATIENT, async ($, on) => {
  const w = engine(on, 2)
  expect((await start($)).cwd).toBe(ROOT)
  expect(w.fired).toEqual(["session.start"])
  expect(threw(w.logs).map(l => [l.text.split(" threw")[0], l.to])).toEqual([["janitor-mods: nudge session.start", "debug"]])
  await w.to(RELOAD_GRACE_MS + SEC)
  expect(w.markerReads.length).toBe(1)
})

// ---------- The groups guards, turns, sessions (TRDD-WUIN2IGF) and worktrees (TRDD-WC4CCTLO) ----------

/** The classic events, each of one group, in the order they are registered. */
const OWNED: readonly [string, string][] = [
  ["guards", "classic.PreToolUse"], ["guards", "classic.PostToolUse"],
  ["turns", "classic.UserPromptSubmit"], ["turns", "classic.Stop"], ["turns", "classic.StopFailure"], ["turns", "classic.SubagentStart"], ["turns", "classic.SubagentStop"],
  ["sessions", "classic.SessionStart"], ["sessions", "classic.SessionEnd"], ["sessions", "classic.ConfigChange"], ["sessions", "classic.FileChanged"],
  ["worktrees", "vcs.isolate"], ["worktrees", "vcs.status"], ["worktrees", "vcs.release"],
]
const WHO = { session_id: "abcdefgh-1", cwd: "/p", transcript_path: "" }
const PAYLOADS: Readonly<Record<string, any>> = {
  "classic.PreToolUse": { ...WHO, tool: "Bash", tool_use_id: "t", command: "ls" },
  "classic.PostToolUse": { ...WHO, tool_name: "Bash", tool_input: { command: "ls" }, tool_response: "ok" },
  "turn.start": { turnId: "t", text: "go" },
  "turn.complete": { turnId: "t", answer: "", durationMs: 0, reason: "answer" },
  "classic.UserPromptSubmit": { ...WHO, prompt: "an ordinary prompt" },
  "classic.Stop": { ...WHO, stop_hook_active: false },
  "classic.StopFailure": { ...WHO, error: "rate_limit" },
  "classic.SubagentStart": { ...WHO, agent_id: "a1", agent_type: "x" },
  "classic.SubagentStop": { ...WHO, agent_id: "a1", agent_type: "x" },
  "classic.SessionStart": { ...WHO, source: "startup" },
  "classic.SessionEnd": { ...WHO, reason: "other" },
  "classic.ConfigChange": { ...WHO, source: "skills" },
  "classic.FileChanged": { ...WHO, file_path: "/p/.gitignore" },
  "vcs.isolate": { name: "agent-a1", from: "/p", for: "agent", agentId: "a1", base: "fresh" },
  "vcs.status": { path: "/p/.claude/worktrees/agent-a1", name: "agent-a1", vcs: "twig", since: "abc" },
  "vcs.release": { path: "/p/.claude/worktrees/agent-a1", name: "agent-a1", vcs: "twig", isDiscard: false, reason: "the subagent ended" },
}

/** A `$` whose every call fails as the engine's do, by a rejection. The log works, and a timer never comes. */
function deaf() {
  const logs: { text: string; to: string | undefined }[] = []
  const space = new Proxy({}, { get: (_: unknown, name: string) => (name === "after" ? () => ({ cancel: () => undefined }) : async () => { throw new Error("refused") }) })
  const ui = { log: (text: string, options?: { to?: string }) => logs.push({ text, to: options?.to }) }
  const $ = new Proxy({}, { get: (_: unknown, name: string) => (name === "ui" ? ui : name === "plugin" ? { root: "/plugin" } : space) })
  return { $, logs }
}

const OF_A_TURN: typeof OWNED = [["nudge and guards", "turn.start"], ["nudge", "turn.complete"]]
for (const [group, event] of [...OF_A_TURN, ...OWNED]) {
  test(`${event}: where every call of ${group} fails, the event goes on once with its own result`, async () => {
    const { $, logs } = deaf()
    const answer = { from: "below" }
    const seen: unknown[] = []
    const result = await hookOf(event)($, PAYLOADS[event], async (e: unknown) => { seen.push(e); return answer })
    expect(result).toEqual(answer)
    expect(seen).toEqual([PAYLOADS[event]])
    // Said in the debug log, never to the person.
    expect(logs.every(line => line.to === "debug")).toBe(true)
  })

  test(`${event}: a failure from below goes up as it came, and is blamed on nobody`, async () => {
    const failure = new Error("the event itself failed")
    const { $, logs } = deaf()
    let calls = 0
    const outcome = await hookOf(event)($, PAYLOADS[event], async () => { calls += 1; throw failure }).catch((err: unknown) => err)
    expect(outcome).toBe(failure)
    expect(calls).toBe(1)
    expect(JSON.stringify(logs)).not.toContain(failure.message)
  })
}

test("each event of one group lets the event go on when its handler ran out of time", async () => {
  for (const [, event] of OWNED) {
    const answer = { from: "below" }
    expect(await registered().find(r => r.event === event)?.onError({}, PAYLOADS[event], async () => answer), event).toBe(answer)
  }
})

test("a private command never reaches what is below: not after a refusal of every call, nor when its handler failed", async () => {
  const e = { ...WHO, prompt: "/to-user-mem walrus-secret" }
  const { $, logs } = deaf()
  let below = 0
  const next = async () => { below += 1; return {} }
  const row = registered().find(r => r.event === "classic.UserPromptSubmit")
  for (const answer of [await row?.hook($, e, next), await row?.onError($, e, next)]) {
    expect(answer.suppressOriginalPrompt).toBe(true)
    expect(typeof answer.block).toBe("string")
    expect(JSON.stringify(answer)).not.toContain("walrus")
  }
  expect(below).toBe(0)
  expect(JSON.stringify(logs)).not.toContain("walrus")
})

/** The loaded module on the files of a project, /p, with a daemon that takes commits. */
function project(on: any) {
  const NOW = 1_790_000_000
  const DATA = "/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins"
  const world = new World()
  world.env = { HOME: "/h" }
  world.project = "/p"
  for (const [path, text] of Object.entries({
    "/p/.git/HEAD": "ref: refs/heads/main\n", "/p/.janitor/state/x": "", [`${DATA}/x`]: "",
    "/h/.claude/janitor-control/commit-requests.last-run.ts": String(NOW),
  })) world.put(path, { text, mtimeMs: (NOW - 5_000) * 1_000 })
  world.git = [{ args: ["--literal-pathspecs", "-C", "/p", "status", "--porcelain=v1", "-z", "--branch", "--untracked-files=all", "--ignore-submodules=all"], exitCode: 0, stdout: "## main\0 M a.txt\0" }]
  const clock = world.stub(on, NOW * 1_000)
  on("session.root", () => ({ value: "/p" }))
  on("settings.read", () => ({ value: {} }))
  on("vcs.detect", () => ({ vcs: "git", root: "/p", mainRoot: "/p", revision: null, branch: "main", defaultBranch: null, remote: null }))
  const reached: string[] = []
  for (const [, event] of OWNED) on(event, () => { reached.push(event); return {} })
  const text = (path: string): string | undefined => world.at(path)?.text
  return { world, clock, reached, text, NOW, requests: `${DATA}/global-state/commit-requests/` }
}
const STATE = "/p/.janitor/state"

test("loaded by the engine: a refused command does not reach the hooks below, an ordinary one does", PATIENT, async ($, on) => {
  const { world, reached } = project(on)
  let ran = 0
  on("tool.call", () => { ran += 1; return { result: "ran" } })
  expect(JSON.stringify(await $.tool.call({ tool: "Bash", command: "npx playwright init-agents" } as any))).toContain("agent-generator-guard")
  expect([reached, ran]).toEqual([[], 0])
  expect((await $.tool.call({ tool: "Bash", command: "ls -la" } as any)).result).toBe("ran")
  expect([reached, ran]).toEqual([["classic.PreToolUse"], 1])
  expect(world.processes).toEqual([])
})

test("loaded by the engine: the output of an MCP tool is cleaned, and a tool of no interest is passed on", PATIENT, async ($, on) => {
  const { reached } = project(on)
  const after = (tool_name: string, tool_response: unknown): Promise<any> => ($.classic as any).PostToolUse({ ...WHO, tool_name, tool_input: {}, tool_response })
  expect((await after("mcp__a__b", "a\u200bb")).updatedToolOutput).toMatch(/sanitized MCP tool output ---\nab$/)
  expect(await after("Read", "a\u200bb")).toEqual({})
  expect(reached).toEqual(["classic.PostToolUse", "classic.PostToolUse"])
})

test("loaded by the engine: a prompt leaves the presence and the proof that the module runs; a private one is stored and goes no further", PATIENT, async ($, on) => {
  const { world, reached, text, NOW } = project(on)
  await ($.classic as any).UserPromptSubmit(PAYLOADS["classic.UserPromptSubmit"])
  expect(reached).toEqual(["classic.UserPromptSubmit"])
  expect(text(`${STATE}/mod-alive/abcdefgh-1`)).toBe(String(NOW))
  expect(JSON.parse(text("/h/.aimaestro/state/user-presence.json") ?? "{}").last_user_input_epoch).toBe(NOW)
  const answer = await ($.classic as any).UserPromptSubmit({ ...WHO, prompt: "/to-user-mem walrus-secret" })
  expect(answer.block).toStartWith("[user-mem] saved #1")
  expect(reached.length).toBe(1)
  expect([...world.texts()].filter(([, content]) => content.includes("walrus-secret")).length).toBe(1)
})

for (const isOn of [true, false]) {
  const options = { agent_generator_guard_enabled: isOn, post_mcp_sanitizer_enabled: isOn, memory_autorecall: isOn, memory_breadcrumb: isOn }
  test(`loaded by the engine: the plugin configuration reaches every group (${isOn ? "on" : "off"})`, { options, ...PATIENT }, async ($, on) => {
    const { world, clock } = project(on)
    world.put("/h/.claude/projects/-p/memory/a.md", { text: "a note" })
    world.put("/h/.cargo/bin/memgrep", { text: "" })
    on("tool.call", () => ({ result: "ran" }))
    const call = await $.tool.call({ tool: "Bash", command: "npx playwright init-agents" } as any)
    const output = await ($.classic as any).PostToolUse({ ...WHO, tool_name: "mcp__a__b", tool_input: {}, tool_response: "a\u200bb" })
    const prompt = await ($.classic as any).UserPromptSubmit({ ...WHO, prompt: "a long ordinary prompt" })
    const start = await ($.classic as any).SessionStart(PAYLOADS["classic.SessionStart"])
    await clock.settle()
    expect([
      JSON.stringify(call).includes("agent-generator-guard"), output.updatedToolOutput !== undefined,
      JSON.stringify(prompt).includes("invited to proactively use memgrep"), JSON.stringify(start).includes("Memory corpus"),
    ]).toEqual([isOn, isOn, isOn, isOn])
  })
}

test("loaded by the engine: a turn end asks the daemon for the commit and starts git alone", PATIENT, async ($, on) => {
  const { world, reached, requests } = project(on)
  await ($.classic as any).Stop({ ...PAYLOADS["classic.Stop"], background_tasks: [] })
  expect(reached).toEqual(["classic.Stop"])
  const [request] = [...world.texts()].filter(([path]) => path.startsWith(requests)).map(([, content]) => JSON.parse(content))
  expect([request?.root, request?.session]).toEqual(["/p", "abcdefgh-1"])
  expect(world.started).toEqual([])
  expect(world.processes.map(argv => argv.slice(0, 2))).toEqual([["/usr/bin/env", "/usr/bin/git"]])
})

test("loaded by the engine: a failed turn, a subagent, and what a session leaves", PATIENT, async ($, on) => {
  const { world, clock, reached, text, NOW } = project(on)
  const fire = (event: string): Promise<any> => ($.classic as any)[event](PAYLOADS[`classic.${event}`])
  await fire("StopFailure")
  expect(text(`${STATE}/rate-limited-since.ts`)).toBe(String(NOW))
  await fire("SubagentStart")
  expect(text(`${STATE}/pending-agents.json`)).toContain('"agentId": "a1"')
  await fire("SubagentStop")
  expect(text(`${STATE}/pending-agents.json`)).not.toContain('"agentId": "a1"')
  const start = await fire("SessionStart")
  await clock.settle()
  expect(start.additionalContext.length).toBeGreaterThan(0)
  expect(start.watchPaths).toEqual(["/p/.gitignore", "/p/.mcp.json"])
  expect(text(`${STATE}/mod-alive/abcdefgh-1`)).toBe(String(NOW))
  await fire("FileChanged")
  expect(text(`${STATE}/watch-paths-observed.ts`)).toBe(String(NOW))
  await fire("ConfigChange")
  await fire("SessionEnd")
  expect(text(`${STATE}/session-clean-exit.ts`)).toBe(String(NOW))
  expect(reached).toEqual(["StopFailure", "SubagentStart", "SubagentStop", "SessionStart", "FileChanged", "ConfigChange", "SessionEnd"].map(name => `classic.${name}`))
  expect(world.debug.filter(line => line.startsWith("janitor-mods: "))).toEqual([])
})

test("loaded by the engine: the steps of a turn come through unchanged and are counted for the token budget", PATIENT, async ($, on) => {
  const { world } = project(on)
  world.env["CLAUDE_PLUGIN_OPTION_TOKEN_BUDGET_ENFORCE"] = "true"
  const usage = { input_tokens: 1, output_tokens: 45_000, cache_read_input_tokens: 0, cache_creation_input_tokens: 0, model: "m" }
  on("turn.start", (_: any, e: any) => ({ turnId: e.turnId }))
  on("turn.step", async function* (_: any, e: any) {
    yield { kind: "text", index: 0, text: "ok" }
    return { turnId: e.turnId, index: e.index, answer: "ok", toolUses: [], stopReason: "end_turn", usage }
  })
  on("tool.call", () => ({ result: "ran" }))
  const spawn = async (): Promise<string> => JSON.stringify(await $.tool.call({ tool: "Agent", description: "d", prompt: "p", subagent_type: "x" } as any))
  await ($ as any).turn.start({ text: "go", turnId: "t" })
  expect(await spawn()).toContain("ran")
  const stream = ($ as any).turn.step({ turnId: "t", index: 0, model: "m", messageCount: 1 })
  const first = await stream.next()
  const last = await stream.next()
  expect([first.value.text, last.done, last.value.usage]).toEqual(["ok", true, usage])
  expect(await spawn()).toContain("token runaway")
})
