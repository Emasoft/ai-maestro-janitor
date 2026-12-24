import { expect, mock, test } from "claude-code/testing"

import { LIST_TOOL_FULL, RELOADED_KEY, RELOAD_GRACE_MS, RUN_TOOL_FULL } from "../harness-command/logic"
import { register } from "../janitor-mods"
import { GRACE_MS } from "../nudge/logic"

// hooks/janitor-mods.ts, two ways. Direct: `register` gets a recording `on`, and the hooks it hands
// over are called with a fake `$`, so the REAL handlers of either mod can be made to throw in every
// shared event (at a timer cancel before `next`, at a clock read after it), which no stub of the
// test kit can do. Engine: events fired through the loaded module, with every engine answer stubbed.
// The rules of each mod are tested in its own tests folder, against its own register.ts.
// Run: scripts/run_secret_shield_tests.py --mod janitor-mods.

const SHARED = ["session.start", "session.state", "session.stop", "prompt.submit"]
// Events that only the nudge handles.
const OF_NUDGE = ["turn.start", "turn.complete"]
const NUDGE = "nudge"
const HARNESS = "harness-command"
const T0 = 1_700_000_000_000
const SEC = 1_000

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

test("each shared event and each of the nudge is registered once, with no matcher, and beside them only the two tools", () => {
  const rows = registered()
  expect(rows.filter(r => r.matcher === null).map(r => r.event)).toEqual([...SHARED, ...OF_NUDGE])
  const tools = rows.filter(r => r.matcher !== null)
  expect(tools.map(r => r.event)).toEqual(["tool.call", "tool.call"])
  const names = [RUN_TOOL_FULL, LIST_TOOL_FULL]
  for (const [i, tool] of tools.entries()) {
    expect(names.map(name => tool.matcher.tool.test(name))).toEqual(names.map((_, j) => i === j))
    expect(typeof tool.onError).toBe("function")
  }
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

test("loaded by the engine, each event reaches Claude Code once and both mods work from their timers", async ($, on) => {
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

test("in the engine, harness-command failing at session start leaves the nudge running", async ($, on) => {
  const w = engine(on, 1)
  expect((await start($)).cwd).toBe(ROOT)
  expect(w.fired).toEqual(["session.start"])
  expect(threw(w.logs).map(l => [l.text.split(" threw")[0], l.to])).toEqual([["janitor-mods: harness-command session.start", "debug"]])
  await w.to(GRACE_MS + SEC)
  expect(w.boardReads.length).toBe(1)
})

test("in the engine, the nudge failing at session start leaves harness-command running", async ($, on) => {
  const w = engine(on, 2)
  expect((await start($)).cwd).toBe(ROOT)
  expect(w.fired).toEqual(["session.start"])
  expect(threw(w.logs).map(l => [l.text.split(" threw")[0], l.to])).toEqual([["janitor-mods: nudge session.start", "debug"]])
  await w.to(RELOAD_GRACE_MS + SEC)
  expect(w.markerReads.length).toBe(1)
})
