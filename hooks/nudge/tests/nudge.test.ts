import { expect, mock, test } from "claude-code/testing"

import {
  afterError,
  decide,
  FETCH_FLOOR_MS,
  freshHistory,
  GRACE_MS,
  isPersonOrigin,
  killSwitchPaths,
  ledgerContent,
  LEDGER_KEEP_S,
  mainStatus,
  MAX_PER_HOUR,
  MIN_GAP_MS,
  TYPING_MS,
  WORKED_MS,
  nudgeText,
  parseSnapshot,
  sha256Hex,
  snapshotArgv,
  uvCandidates,
  validSessionId,
  type Gate,
  type History,
  type Snapshot,
} from "../logic"

// Engine tests fire events through register.ts with every engine answer stubbed and a mock
// clock; the rules are also tested as the pure functions they are.

const ROOT = "/work"
const HOME = "/home/u"
const UV = `${HOME}/.local/bin/uv`
const KILL = `${HOME}/.claude/janitor-control/kill-switch.flag`
const LEDGER = `${ROOT}/.janitor/state/nudge-submitted.jsonl`
const T0 = 1_700_000_000_000
const SEC = 1_000
const MIN = 60_000

type BoardOpts = { count?: number; issues?: number | null; held?: boolean; done?: boolean; signature?: string; top?: unknown[]; source?: string; age?: number | null }

// One stdout line of scripts/nudge_snapshot.py, in the shape the CLI prints.
function board(o: BoardOpts = {}): string {
  return JSON.stringify({
    columns: { testing: 1, todo: 1, backburner: 5 },
    actionable: { count: o.count ?? 2, top: o.top ?? [{ id: "ABCD1234", column: "testing", title: "Fix the widget" }, { id: "WXYZ9876", column: "todo", title: "Second card" }] },
    non_actionable: { count: 5 },
    open_issues: o.issues === undefined ? 3 : o.issues,
    issues_source: o.source ?? "live",
    issues_age_s: o.age === undefined ? 0 : o.age,
    lease: { held: o.held ?? true },
    done: o.done ?? false,
    signature: o.signature ?? "sig-1",
    epoch: 1,
  })
}

type World = { status: "busy" | "waiting" | "idle"; draft: string; ids: string[]; board: () => string; run: "ok" | "reject"; exists: Set<string>; drop: string | null; slowRunMs: number; clearsBox: boolean }

// Stubs every call register.ts makes; records the nudges, board reads, files and status lines.
function engine(on: any, over: Partial<World> = {}) {
  const world: World = { status: "idle", draft: "", ids: ["s1"], board: () => board(), run: "ok", exists: new Set([UV]), drop: null, slowRunMs: 0, clearsBox: false, ...over }
  let idIndex = 0
  const submits: { at: number; text: string; origin: any }[] = []
  const statuses: (string | undefined)[] = []
  const notes: string[] = []
  const fills: string[] = []
  const runs: { at: number; argv: string[]; init: any }[] = []
  const files = new Map<string, string>()
  const clock = mock.clock(on, { now: T0 })
  mock.env(on, { HOME })
  on("session.start", () => ({ cwd: ROOT }))
  on("session.state", ($: any, e: any) => ({ status: e.status }))
  on("turn.start", ($: any, e: any) => ({ turnId: e.turnId }))
  on("turn.complete", ($: any, e: any) => ({ text: e.answer ?? "" }))
  on("prompt.fill", ($: any, e: any) => {
    fills.push(e.text)
    world.draft = e.text
    return { isFilled: true }
  })
  on("session.stop", ($: any, e: any) => ({ isTurnRunning: e.isTurnRunning }))
  on("session.id", () => ({ value: world.ids[Math.min(idIndex, world.ids.length - 1)] }))
  on("session.root", () => ({ value: ROOT }))
  on("session.info", () => ({ value: { transcriptPath: "", state: { status: world.status } } }))
  on("prompt.read", () => ({ value: { text: world.draft, cursor: 0 } }))
  on("prompt.submit", ($: any, e: any) => {
    if (e.origin?.kind === "plugin") {
      submits.push({ at: clock.now(), text: e.text, origin: e.origin })
      if (world.drop !== null) return { drop: world.drop }
      if (world.clearsBox) world.draft = ""
    }
    return { text: e.text, origin: e.origin }
  })
  on("process.hookEnv", () => ({ value: { CLAUDE_PROJECT_DIR: ROOT } }))
  on("process.run", async ($: any, e: any) => {
    runs.push({ at: clock.now(), argv: [...e.argv], init: e.init })
    // A slow read (the live gh call after the cache expiry): answers once the test has moved the clock on.
    if (world.slowRunMs > 0) await clock.sleep(world.slowRunMs)
    if (world.run === "reject") return { deny: "spawn failed" }
    return { value: { exitCode: 0, stdout: `${world.board()}\n`, stderr: "", isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on("fs.exists", ($: any, e: any) => ({ value: world.exists.has(e.path) || files.has(e.path) }))
  on("fs.read", ($: any, e: any) => (files.has(e.path) ? { value: files.get(e.path) } : { deny: "ENOENT" }))
  on("fs.write", ($: any, e: any) => {
    files.set(e.path, e.text)
    return { value: undefined }
  })
  on("ui.status", ($: any, e: any) => {
    statuses.push(e.text)
    return { value: undefined }
  })
  on("ui.notify", ($: any, e: any) => {
    notes.push(e.text)
    return { value: { isSent: true, channel: "terminal_bell" } }
  })
  // Moves the mock clock to T0 + offset in small steps, so each timer fires near its due time.
  async function to(offset: number, step = SEC): Promise<void> {
    while (clock.now() < T0 + offset) {
      await clock.advance(Math.min(step, T0 + offset - clock.now()))
      await clock.settle()
    }
  }
  return { world, submits, statuses, notes, fills, runs, files, clock, to, nextId: () => { idIndex += 1 } }
}

const start = ($: any, isInteractive = true) => $.session.start({ surface: isInteractive ? "terminal" : null, isInteractive, cwd: ROOT })
// A turn of the main agent, as the engine tells it: the session goes busy, then the loop starts.
const begin = async ($: any, w: any, turnId = "t1") => {
  w.world.status = "busy"
  await $.session.state({ status: "busy" })
  await $.turn.start({ turnId, text: "" })
}
// Its end. The session goes idle only when no background agent runs.
const end = async ($: any, w: any, turnId = "t1", withAgents = false) => {
  await $.turn.complete({ turnId, answer: "", durationMs: 0, reason: "answer" })
  if (withAgents) return
  w.world.status = "idle"
  await $.session.state({ status: "idle" })
}
const said = (statuses: (string | undefined)[], words: string) => statuses.some(s => s !== undefined && s.includes(words))
const gaps = (times: number[]) => times.slice(1).map((t, i) => t - (times[i] ?? t))

test("an idle session with work gets one nudge after the grace, typed as the person, naming the ranked card", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  await w.to(19 * SEC)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
  await w.to(21 * SEC)
  expect(w.submits.length).toBe(1)
  const s = w.submits[0]!
  expect(s.origin).toMatchObject({ kind: "plugin", asUser: true })
  expect(s.text).toContain("TRDD-ABCD1234")
  expect(s.text).toContain("3 open GitHub issues")
  expect(s.text.startsWith("[janitor-")).toBe(false)
  await w.to(39 * SEC)
  expect(w.submits.length).toBe(1)
  // The presence ledger holds the sha256 of the exact text.
  const line = JSON.parse((w.files.get(LEDGER) ?? "{}").trim())
  expect(line).toMatchObject({ sha256: sha256Hex(s.text), session_id: "s1" })
  // The board CLI: uv by absolute path, the session id exactly, the project root, 30 s.
  const run = w.runs[0]!
  expect(run.argv[0]).toBe(UV)
  expect(run.argv.slice(1, 4)).toEqual(["run", "--script", "--quiet"])
  expect((run.argv[4] ?? "").endsWith("/scripts/nudge_snapshot.py")).toBe(true)
  expect(run.argv.slice(5)).toEqual(["--session-id", "s1", "--project-root", ROOT])
  expect(run.init).toMatchObject({ cwd: ROOT, timeoutMs: 30_000 })
})

test("busy before the grace ends: no nudge, no board read; the next idle starts a fresh grace", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  await w.to(10 * SEC)
  await begin($, w)
  await w.to(190 * SEC)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
  w.world.status = "idle"
  await $.session.state({ status: "idle" })
  await w.to(209 * SEC)
  expect(w.submits.length).toBe(0)
  await w.to(211 * SEC)
  expect(w.submits.length).toBe(1)
})

test("an idle the events missed still waits the whole grace from when the tick saw it", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  await w.to(1 * SEC)
  await begin($, w)
  await w.to(55 * SEC)
  // Idle again, but no session.state arrives (a folded burst): the 60 s tick is the first to see it.
  w.world.status = "idle"
  await w.to(79 * SEC)
  expect(w.submits.length).toBe(0)
  await w.to(81 * SEC)
  expect(w.submits.length).toBe(1)
})

test("text left in the prompt box holds the nudge 20 s, and the nudge leaves the text there", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { draft: "half a thought", clearsBox: true })
  await start($)
  // Seen first by the check at 20 s, so the person may have typed it right then.
  await w.to(39 * SEC)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
  await w.to(42 * SEC)
  expect(w.submits.length).toBe(1)
  expect(w.fills).toEqual(["half a thought"])
})

test("a person who keeps typing is never interrupted; 20 s after the last change the nudge comes", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  for (let s = 5; s <= 300; s += 5) {
    w.world.draft = "x".repeat(s)
    await w.to(s * SEC)
  }
  expect(w.submits.length).toBe(0)
  await w.to(345 * SEC)
  expect(w.submits.length).toBe(1)
  expect(w.fills).toEqual([])
})

test("background agents still running: the main agent is nudged 20 s after its turn, though the session stays busy", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  await w.to(5 * SEC)
  await begin($, w)
  await $.turn.start({ turnId: "sub", agentId: "a1", text: "go" })
  await w.to(2 * MIN)
  expect(w.submits.length).toBe(0)
  await end($, w, "t1", true)
  await w.to(2 * MIN + 19 * SEC)
  expect(w.submits.length).toBe(0)
  await w.to(2 * MIN + 21 * SEC)
  expect(w.submits.length).toBe(1)
  // An agent that starts, ends or keeps the session busy says nothing about the main agent.
  await $.turn.complete({ turnId: "sub", agentId: "a1", answer: "", durationMs: 0, reason: "answer", isAborted: false })
  await $.turn.start({ turnId: "sub2", agentId: "a2", text: "go" })
  await $.session.state({ status: "busy" })
  await w.to(3 * MIN)
  expect(w.submits.length).toBe(2)
})

test("a turn of the main agent is never nudged, however many background agents end meanwhile", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  await begin($, w)
  await $.turn.complete({ turnId: "sub", agentId: "a1", answer: "", durationMs: 0, reason: "answer", isAborted: false })
  await w.to(10 * MIN, 5 * SEC)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
})

test("a prompt that never became a turn starts the 20 s over, and the nudge still comes", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  await w.to(15 * SEC)
  await $.prompt.submit({ text: "refused by a hook", wait: false, origin: { kind: "composer" } })
  await w.to(34 * SEC)
  expect(w.submits.length).toBe(0)
  await w.to(36 * SEC)
  expect(w.submits.length).toBe(1)
})

test("waiting on the person (a permission prompt) never nudges", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  w.world.status = "waiting"
  await $.session.state({ status: "waiting", waitingFor: "permission prompt" })
  await w.to(10 * MIN)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
})

test("a -p or SDK session is never nudged, reads nothing and shows nothing", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($, false)
  await $.session.state({ status: "busy" })
  await $.session.state({ status: "idle" })
  await $.session.stop({ isTurnRunning: false })
  await w.to(120 * MIN, 10 * SEC)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
  expect(w.statuses.length).toBe(0)
})

test("Stop vetoes the nudge until the person types; a peer message does not lift it", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  await w.to(10 * SEC)
  await $.session.stop({ isTurnRunning: false, source: "user", via: "terminal" })
  await w.to(10 * MIN)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
  expect(said(w.statuses, "paused after Stop")).toBe(true)
  await $.prompt.submit({ text: "a message from another session", wait: false, origin: { kind: "peer" } })
  await $.session.state({ status: "idle" })
  await w.to(15 * MIN)
  expect(w.submits.length).toBe(0)
  await $.prompt.submit({ text: "carry on", wait: false, origin: { kind: "composer" } })
  await $.session.state({ status: "idle" })
  await w.to(15 * MIN + 21 * SEC)
  expect(w.submits.length).toBe(1)
})

test("a drained board on a live issue count: no nudge, the status says so, a board read every 10 min at most", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { board: () => board({ count: 0, issues: 0, done: true, top: [] }) })
  await start($)
  await w.to(30 * MIN, 5 * SEC)
  expect(w.submits.length).toBe(0)
  expect(said(w.statuses, "board drained")).toBe(true)
  expect(w.runs.length).toBe(3)
})

test("done on a cache younger than 600 s is trusted", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { board: () => board({ count: 0, issues: 0, done: true, top: [], source: "cache", age: 599 }) })
  await start($)
  await w.to(2 * MIN)
  expect(w.submits.length).toBe(0)
  expect(said(w.statuses, "board drained")).toBe(true)
})

test("done from the capped snapshot is not trusted: no done status, no nudge, backoff", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { board: () => board({ count: 0, issues: 0, done: true, top: [], source: "snapshot", age: null }) })
  await start($)
  await w.to(30 * MIN, 5 * SEC)
  expect(w.submits.length).toBe(0)
  expect(said(w.statuses, "board drained")).toBe(false)
  expect(said(w.statuses, "not confirmed (source snapshot)")).toBe(true)
  expect(w.runs.length).toBe(3)
  for (const g of gaps(w.runs.map(r => r.at))) expect(g >= FETCH_FLOOR_MS).toBe(true)
})

test("done from a cache 600 s old or more is not trusted", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { board: () => board({ count: 0, issues: 0, done: true, top: [], source: "cache", age: 700 }) })
  await start($)
  await w.to(2 * MIN)
  expect(w.submits.length).toBe(0)
  expect(said(w.statuses, "board drained")).toBe(false)
  expect(said(w.statuses, "not confirmed (source cache)")).toBe(true)
})

test("no issue source and no card: no nudge, the count is reported unknown", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { board: () => board({ count: 0, issues: null, done: false, top: [], source: "none", age: null }) })
  await start($)
  await w.to(2 * MIN)
  expect(w.submits.length).toBe(0)
  expect(said(w.statuses, "open issue count unknown")).toBe(true)
})

test("no progress: three nudges, then the board is read only when a nudge follows, after 2 then 5 min", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  // The fake session never goes busy after a nudge, so the 60 s tick is what looks again.
  await w.to(125 * SEC)
  expect(w.submits.map(s => s.at - T0)).toEqual([20 * SEC, 60 * SEC, 120 * SEC])
  await w.to(239 * SEC)
  expect(w.submits.length).toBe(3)
  expect(w.notes.length).toBe(1)
  expect(w.notes[0]).toContain("No board progress after 3 nudges")
  await w.to(245 * SEC)
  expect(w.submits.length).toBe(4)
  await w.to(539 * SEC)
  expect(w.submits.length).toBe(4)
  await w.to(545 * SEC)
  expect(w.submits.length).toBe(5)
  expect(w.notes.length).toBe(1)
  // Every board read led to a nudge: no read renewed the lease without one.
  expect(w.runs.map(r => r.at)).toEqual(w.submits.map(s => s.at))
  // A new signature: the next read (after the 10 min step) starts the count over.
  w.world.board = () => board({ signature: "sig-2" })
  await w.to(1139 * SEC, 5 * SEC)
  expect(w.submits.length).toBe(5)
  await w.to(1145 * SEC)
  expect(w.submits.length).toBe(6)
  await w.to(1205 * SEC)
  // No 2 min wait after that nudge: the count started over.
  expect(w.submits.length).toBeGreaterThan(6)
})

test("a board that never changes is still nudged at least every 10 min: an idle session is never left for longer", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  await w.to(60 * MIN, 5 * SEC)
  const at = w.submits.map(s => s.at)
  expect(at.length).toBeGreaterThanOrEqual(9)
  for (const [i, t] of at.entries()) expect(t - (at[i - 1] ?? t)).toBeLessThanOrEqual(10 * MIN + 5 * SEC)
  expect(T0 + 60 * MIN - (at.at(-1) ?? 0)).toBeLessThanOrEqual(10 * MIN + 5 * SEC)
})

test("a board CLI that cannot start backs off 5, 10 min: no tight loop, never under the fetch floor", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { run: "reject" })
  await start($)
  await w.to(20 * MIN, 5 * SEC)
  expect(w.submits.length).toBe(0)
  expect(w.runs.map(r => r.at - T0)).toEqual([20 * SEC, 320 * SEC, 920 * SEC])
  expect(said(w.statuses, "board check failed")).toBe(true)
})

test("an error line from the CLI is a failed read, not a board", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { board: () => JSON.stringify({ error: "OSError: no design dir" }) })
  await start($)
  await w.to(2 * MIN)
  expect(w.submits.length).toBe(0)
  expect(said(w.statuses, "board CLI: OSError: no design dir")).toBe(true)
})

test("a nudge that a hook refused is tried again after 5 min, with or without the person", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { drop: "a hook said no" })
  await start($)
  await w.to(5 * MIN + 15 * SEC)
  expect(w.submits.length).toBe(1)
  expect(said(w.statuses, "nudge refused: a hook said no")).toBe(true)
  w.world.drop = null
  await w.to(5 * MIN + 45 * SEC)
  expect(w.submits.length).toBe(2)
})

test("a refused first nudge of a session: a worked turn ends the wait, the next nudge comes 20 s after it", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { drop: "a hook said no" })
  await start($)
  await w.to(30 * SEC)
  expect(w.submits.length).toBe(1)
  w.world.drop = null
  await begin($, w)
  await w.to(2 * MIN, 5 * SEC)
  await end($, w)
  await w.to(2 * MIN + 19 * SEC)
  expect(w.submits.length).toBe(1)
  await w.to(2 * MIN + 21 * SEC)
  expect(w.submits.length).toBe(2)
})

test("a refused first nudge of a session: a turn under a minute leaves the 5 min wait", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { drop: "a hook said no" })
  await start($)
  await w.to(30 * SEC)
  w.world.drop = null
  await begin($, w)
  await w.to(80 * SEC, 5 * SEC)
  await end($, w)
  await w.to(5 * MIN + 19 * SEC, 5 * SEC)
  expect(w.submits.length).toBe(1)
  await w.to(5 * MIN + 21 * SEC)
  expect(w.submits.length).toBe(2)
})

test("a worked turn that ended before the refused nudge does not end its wait", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { drop: "a hook said no" })
  await start($)
  await begin($, w)
  await w.to(90 * SEC, 5 * SEC)
  await end($, w)
  await w.to(2 * MIN)
  expect(w.submits.length).toBe(1)
  w.world.drop = null
  await w.to(6 * MIN + 49 * SEC, 5 * SEC)
  expect(w.submits.length).toBe(1)
  await w.to(6 * MIN + 51 * SEC)
  expect(w.submits.length).toBe(2)
})

test("another session holding the lease: no nudge here, a board read every 5 min at most", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { board: () => board({ held: false }) })
  await start($)
  await w.to(20 * MIN, 5 * SEC)
  expect(w.submits.length).toBe(0)
  expect(said(w.statuses, "another session is draining this board")).toBe(true)
  expect(w.runs.map(r => r.at - T0)).toEqual([20 * SEC, 320 * SEC, 620 * SEC, 920 * SEC])
})

test("at most 60 nudges an hour, at least 20 s apart, while the board keeps changing", { timeoutMs: 30000 }, async ($, on) => {
  let n = 0
  const w = engine(on, { board: () => board({ signature: `sig-${n++}` }) })
  await start($)
  await w.to(3610 * SEC, 5 * SEC)
  expect(w.submits.length).toBe(MAX_PER_HOUR)
  for (const g of gaps(w.submits.map(s => s.at))) expect(g >= MIN_GAP_MS).toBe(true)
  expect(said(w.statuses, `${MAX_PER_HOUR} nudges in the last hour`)).toBe(true)
  await w.to(3625 * SEC)
  expect(w.submits.length).toBe(MAX_PER_HOUR + 1)
  // The cap holds before the read: no board read while capped.
  expect(w.runs.length).toBe(MAX_PER_HOUR + 1)
})

test("after each turn that did work, the nudge comes 20 s after idle, though the board never changes", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  await w.to(20 * SEC)
  for (let turn = 1; turn <= 6; turn++) {
    const idleAt = turn * 5 * MIN
    await begin($, w, `t${turn}`)
    await w.to(idleAt, 5 * SEC)
    await end($, w, `t${turn}`)
    await w.to(idleAt + 19 * SEC)
    expect(w.submits.length).toBe(turn)
    await w.to(idleAt + 21 * SEC)
    expect(w.submits.length).toBe(turn + 1)
  }
  expect(w.notes.length).toBe(0)
})

test("short heartbeat replies never end the no-progress wait: at most one nudge every 10 min", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  // A 2 s reply every 5 min for 2 h, on a board that never changes.
  for (let t = 5 * MIN; t <= 120 * MIN; t += 5 * MIN) {
    await w.to(t, 5 * SEC)
    await begin($, w, `t${t}`)
    await w.to(t + 2 * SEC)
    await end($, w, `t${t}`)
  }
  const late = w.submits.map(s => s.at - T0).filter(at => at > 20 * MIN)
  expect(late.length).toBeGreaterThan(5)
  for (const g of gaps(late)) expect(g).toBeGreaterThanOrEqual(10 * MIN)
})

// Five nudges on an unchanged board, at 20, 60, 120, 240 and 540 s: the next one waits until 1140 s, unless a turn did real work.
const fiveQuietNudges = async (w: any) => {
  await w.to(545 * SEC)
  expect(w.submits.length).toBe(5)
}

test("a second idle event does not wipe the work of the turn before it", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  await fiveQuietNudges(w)
  await begin($, w)
  await w.to(645 * SEC, 5 * SEC)
  await end($, w)
  await $.session.state({ status: "idle" })
  await w.to(667 * SEC)
  expect(w.submits.length).toBe(6)
})

test("a short reply whose end no event reported is not taken for work", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  await fiveQuietNudges(w)
  await begin($, w)
  // The turn ends after 2 s, but only a later check sees it, more than a minute after the start.
  await w.to(547 * SEC)
  w.world.status = "idle"
  await w.to(1139 * SEC, 5 * SEC)
  expect(w.submits.length).toBe(5)
})

test("an agent that resumes by itself within the 20 s is not nudged", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on)
  await start($)
  await w.to(15 * SEC)
  await begin($, w)
  await w.to(5 * MIN, 5 * SEC)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
})

test("an agent that resumes while the board is read, works and stops again is nudged 20 s after that", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { slowRunMs: 5 * SEC })
  await start($)
  await w.to(22 * SEC)
  expect(w.runs.length).toBe(1)
  await begin($, w)
  await w.to(2 * MIN)
  expect(w.submits.length).toBe(0)
  await end($, w)
  await w.to(2 * MIN + 19 * SEC)
  expect(w.submits.length).toBe(0)
  await w.to(2 * MIN + 27 * SEC)
  expect(w.submits.length).toBe(1)
})

test("the janitor kill switch stops the nudge visibly; removing it lets the nudge resume", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { exists: new Set([UV, KILL]) })
  await start($)
  await w.to(10 * MIN, 5 * SEC)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
  expect(said(w.statuses, "kill switch")).toBe(true)
  w.world.exists.delete(KILL)
  await w.to(11 * MIN + 5 * SEC)
  expect(w.submits.length).toBe(1)
})

test("/clear: a new session id starts a fresh record and the CLI gets the new id", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { ids: ["s1", "s2"] })
  await start($)
  await w.to(170 * SEC)
  expect(w.submits.length).toBe(3)
  w.nextId()
  await w.to(185 * SEC)
  expect(w.submits.length).toBe(4)
  expect(w.runs.at(-1)?.argv).toContain("s2")
})

test("no uv found: no nudge, a failed read with a backoff", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { exists: new Set<string>() })
  await start($)
  await w.to(2 * MIN)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
  expect(said(w.statuses, "uv not found")).toBe(true)
})

// Pure rules.

const GATE: Gate = { interactive: true, killSwitch: false, veto: null, status: "idle", idleSince: 0, lastTurnMs: 0, draft: "", draftSince: 0 }
const NOW = GRACE_MS
const SNAP: Snapshot = {
  actionable: 2,
  next: { id: "ABCD1234", column: "testing", title: "Fix the widget" },
  nonActionable: 5,
  openIssues: 3,
  leaseHeld: true,
  done: false,
  signature: "sig-1",
  issuesSource: "live",
  issuesAgeS: 0,
  uncommitted: null,
}
const reason = (gate: Partial<Gate>, history: Partial<History> = {}, snapshot?: Snapshot | { error: string }, now = NOW) => {
  const d = decide({ gate: { ...GATE, ...gate }, history: { ...freshHistory(), ...history }, now, snapshot }).decision
  return d.kind === "skip" ? d.reason : d.kind
}

test("each gate holds the nudge back, before the board is read", () => {
  expect(reason({})).toBe("fetch")
  expect(reason({}, {}, SNAP)).toBe("submit")
  expect(reason({ interactive: false }, {}, SNAP)).toBe("not-interactive")
  expect(reason({ killSwitch: true }, {}, SNAP)).toBe("kill-switch")
  expect(reason({ veto: { kind: "stop" } }, {}, SNAP)).toBe("veto")
  expect(reason({ status: "busy" }, {}, SNAP)).toBe("not-idle")
  expect(reason({ status: "waiting" }, {}, SNAP)).toBe("not-idle")
  expect(reason({ idleSince: null }, {}, SNAP)).toBe("not-idle")
  expect(reason({ idleSince: 1 }, {}, SNAP)).toBe("grace")
  expect(reason({ draft: " x ", draftSince: NOW - TYPING_MS + 1 }, {}, SNAP)).toBe("draft")
  expect(reason({ draft: " x ", draftSince: NOW - TYPING_MS }, {}, SNAP)).toBe("submit")
  expect(reason({}, { retryAt: NOW + 1 })).toBe("retry-wait")
  expect(reason({}, { lastSentAt: NOW - MIN_GAP_MS + 1 })).toBe("min-gap")
  expect(reason({}, { sent: Array.from({ length: MAX_PER_HOUR }, (_, i) => NOW - i * 1000 - MIN_GAP_MS) })).toBe("hour-cap")
  expect(reason({ idleSince: NOW - FETCH_FLOOR_MS }, { noNudgeFetchAt: NOW - FETCH_FLOOR_MS + 1 })).toBe("fetch-floor")
  expect(reason({}, { noNudgeFetchAt: NOW - FETCH_FLOOR_MS })).toBe("fetch")
  expect(reason({ lastTurnMs: WORKED_MS }, { noNudgeFetchAt: -1 })).toBe("fetch")
  // The waits a read set (a failed read, a lease held elsewhere) end after a worked turn too, never after a short one.
  expect(reason({ lastTurnMs: WORKED_MS }, { noNudgeFetchAt: -1, retryAt: NOW + MIN })).toBe("fetch")
  expect(reason({ lastTurnMs: WORKED_MS - 1 }, { noNudgeFetchAt: -1, retryAt: NOW + MIN })).toBe("retry-wait")
  expect(reason({ lastTurnMs: WORKED_MS - 1 }, { noNudgeFetchAt: -1 })).toBe("fetch-floor")
  // The read came after the turn ended: that turn says nothing about it.
  expect(reason({ lastTurnMs: WORKED_MS }, { noNudgeFetchAt: 1 })).toBe("fetch-floor")
  // Idle all the time since the last nudge: no turn worked in between.
  expect(reason({ idleSince: NOW - 2 * MIN }, { unchanged: 3, lastSentAt: NOW - 2 * MIN + 1, lastSignature: "sig-1" })).toBe("no-progress")
  expect(reason({ idleSince: NOW - 2 * MIN }, { unchanged: 3, lastSentAt: NOW - 2 * MIN, lastSignature: "sig-1" })).toBe("fetch")
  expect(reason({}, { unchanged: 2, lastSentAt: NOW - MIN, lastSignature: "sig-1" })).toBe("fetch")
  // Idle again after a turn of WORKED_MS or more: the unchanged board no longer holds the nudge back.
  expect(reason({ lastTurnMs: WORKED_MS }, { unchanged: 9, lastSentAt: -WORKED_MS, lastSignature: "sig-1" })).toBe("fetch")
  // A short turn long after the nudge is no work: only the length of the turn counts.
  expect(reason({ lastTurnMs: 2 * SEC }, { unchanged: 9, lastSentAt: -8 * MIN, lastSignature: "sig-1" })).toBe("no-progress")
  const after = decide({ gate: { ...GATE, lastTurnMs: WORKED_MS }, history: { ...freshHistory(), unchanged: 9, lastSentAt: -WORKED_MS, lastSignature: "sig-1" }, now: NOW, snapshot: SNAP })
  expect(after.history).toMatchObject({ unchanged: 1, lastSignature: "sig-1" })
})

test("busy counts only while a turn of the main agent runs", () => {
  expect(mainStatus("busy", true)).toBe("busy")
  expect(mainStatus("busy", false)).toBe("idle")
  expect(mainStatus("waiting", false)).toBe("waiting")
  expect(mainStatus("idle", true)).toBe("idle")
  expect(mainStatus(null, false)).toBe(null)
})

test("each board answer but work is no nudge, and starts the fetch floor", () => {
  expect(reason({}, {}, { error: "boom" })).toBe("error")
  expect(reason({}, {}, { ...SNAP, leaseHeld: false })).toBe("lease")
  const drained = { ...SNAP, actionable: 0, next: null, openIssues: 0, done: true }
  expect(reason({}, {}, drained)).toBe("done")
  expect(reason({}, {}, { ...drained, issuesSource: "cache", issuesAgeS: 599 })).toBe("done")
  expect(reason({}, {}, { ...drained, issuesSource: "cache", issuesAgeS: 600 })).toBe("done-unknown")
  expect(reason({}, {}, { ...drained, issuesSource: "cache", issuesAgeS: null })).toBe("done-unknown")
  expect(reason({}, {}, { ...drained, issuesSource: "snapshot", issuesAgeS: null })).toBe("done-unknown")
  expect(reason({}, {}, { ...drained, issuesSource: "none", issuesAgeS: null })).toBe("done-unknown")
  expect(reason({}, {}, { ...drained, done: false, openIssues: null, issuesSource: "none" })).toBe("nothing-actionable")
  expect(reason({}, {}, { ...SNAP, actionable: 0, next: null, openIssues: 4 })).toBe("submit")
  const lease = decide({ gate: GATE, history: freshHistory(), now: NOW, snapshot: { ...SNAP, leaseHeld: false } })
  expect(lease.history.noNudgeFetchAt).toBe(NOW)
  const sent = decide({ gate: GATE, history: { ...freshHistory(), noNudgeFetchAt: NOW - FETCH_FLOOR_MS }, now: NOW, snapshot: SNAP })
  expect(sent.history).toMatchObject({ noNudgeFetchAt: null, unchanged: 1, lastSentAt: NOW, lastSignature: "sig-1" })
})

test("failed reads in a row wait 5, then 10 min and never longer", () => {
  let h = freshHistory()
  const waits: number[] = []
  for (let i = 0; i < 6; i++) {
    const f = afterError(h, 0, "x")
    waits.push(f.retryAt / MIN)
    h = f.history
  }
  expect(waits).toEqual([5, 10, 10, 10, 10, 10])
})

test("the waits are measured from the later of the last read without a nudge and the last failure", () => {
  const worked = { lastTurnMs: WORKED_MS }
  // A refused nudge or a failed ledger write leaves no board read behind: the failure alone starts the wait.
  expect(reason(worked, { failedAt: -1, retryAt: NOW + MIN })).toBe("fetch")
  // The turn lies between the two times, in either order: it says nothing about the newer wait.
  expect(reason(worked, { noNudgeFetchAt: 1, failedAt: -1, retryAt: NOW + MIN })).toBe("retry-wait")
  expect(reason(worked, { noNudgeFetchAt: -1, failedAt: 1, retryAt: NOW + MIN })).toBe("retry-wait")
  expect(reason(worked, { noNudgeFetchAt: -2, failedAt: -1, retryAt: NOW + MIN })).toBe("fetch")
  expect(afterError(freshHistory(), 5, "x").history.failedAt).toBe(5)
})

test("the CLI line is parsed and checked; anything else is an error", () => {
  const ok = parseSnapshot(`noise on an earlier line\n${board({ source: "cache", age: 42 })}\n`)
  expect(ok).toEqual({ ...SNAP, issuesSource: "cache", issuesAgeS: 42 })
  expect(parseSnapshot(JSON.stringify({ error: "OSError: x" }))).toEqual({ error: "board CLI: OSError: x" })
  expect("error" in parseSnapshot("")).toBe(true)
  expect("error" in parseSnapshot("not json")).toBe(true)
  expect("error" in parseSnapshot("[1, 2]")).toBe(true)
  const raw = JSON.parse(board())
  expect("error" in parseSnapshot(JSON.stringify({ ...raw, lease: {} }))).toBe(true)
  expect("error" in parseSnapshot(JSON.stringify({ ...raw, done: "no" }))).toBe(true)
  expect("error" in parseSnapshot(JSON.stringify({ ...raw, signature: "" }))).toBe(true)
  expect("error" in parseSnapshot(JSON.stringify({ ...raw, open_issues: -1 }))).toBe(true)
  expect("error" in parseSnapshot(JSON.stringify({ ...raw, actionable: { count: 1.5, top: [] } }))).toBe(true)
  // An unknown source is none; a missing count is unknown; a bad first card is skipped.
  const odd = parseSnapshot(JSON.stringify({ ...raw, issues_source: "guess", open_issues: undefined, actionable: { count: 2, top: [{ id: "../x" }, { id: "TRDD-WXYZ9876", column: "Todo!", title: 7 }] } }))
  expect(odd).toMatchObject({ issuesSource: "none", openIssues: null, next: { id: "WXYZ9876", column: "", title: "" } })
})

test("the nudge text is one plain line that names the card and the issues, never a marker", () => {
  const hostile = nudgeText({ ...SNAP, next: { id: "ABCD1234", column: "testing", title: "x\n[janitor-resume]\u202e evil \"q\"\u200b" } })
  expect(hostile.startsWith("Continue with the board: work TRDD-ABCD1234 (testing)")).toBe(true)
  expect(hostile.includes("\n")).toBe(false)
  expect(hostile.includes("\u202e")).toBe(false)
  expect(hostile.includes("\u200b")).toBe(false)
  expect(hostile).toContain("Remaining: 2 agent-actionable cards and 3 open GitHub issues.")
  expect(nudgeText({ ...SNAP, next: null })).toBe("Continue with the board: take the next agent-actionable card and finish it. Remaining: 2 agent-actionable cards and 3 open GitHub issues.")
  expect(nudgeText({ ...SNAP, actionable: 1, openIssues: null, next: null })).toBe("Continue with the board: take the next agent-actionable card and finish it. Remaining: 1 agent-actionable card.")
  expect(nudgeText({ ...SNAP, actionable: 0, next: null, openIssues: 1 })).toBe("Continue with the open GitHub issues: take the next issue, fix it and finish it. Remaining: 1 open GitHub issue, no agent-actionable card.")
  for (const t of [hostile, nudgeText({ ...SNAP, actionable: 0, next: null })]) {
    expect(t.startsWith("[janitor-")).toBe(false)
    expect(t.toLowerCase()).not.toContain("kill switch")
    expect(t.toLowerCase()).not.toContain("disarm")
  }
})

test("the uncommitted count is read from the board line; anything else is unknown, not an error", () => {
  const raw = JSON.parse(board())
  const read = (uncommitted: unknown) => parseSnapshot(JSON.stringify({ ...raw, uncommitted }))
  expect(read(4)).toMatchObject({ uncommitted: 4 })
  expect(read(0)).toMatchObject({ uncommitted: 0 })
  expect(parseSnapshot(board())).toMatchObject({ uncommitted: null })
  for (const odd of [null, -1, 1.5, "3", true, {}]) expect(read(odd)).toMatchObject({ uncommitted: null, signature: "sig-1" })
})

test("the nudge text states uncommitted entries last, only when there are some", () => {
  for (const snap of [SNAP, { ...SNAP, next: null }, { ...SNAP, actionable: 0, next: null }]) {
    const plain = nudgeText({ ...snap, uncommitted: null })
    expect(plain).not.toContain("Uncommitted")
    expect(nudgeText({ ...snap, uncommitted: 0 })).toBe(plain)
    expect(nudgeText({ ...snap, uncommitted: 1 })).toBe(`${plain} Uncommitted: 1 entry in the working tree (git status), some may not be yours.`)
    expect(nudgeText({ ...snap, uncommitted: 4 })).toBe(`${plain} Uncommitted: 4 entries in the working tree (git status), some may not be yours.`)
  }
})

test("the kill switch is looked for where global_state.py looks", () => {
  expect(killSwitchPaths({ home: "/h" })).toEqual(["/h/.claude/janitor-control/kill-switch.flag", "/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state/kill-switch.flag"])
  expect(killSwitchPaths({ home: "/h", xdgStateHome: "/x/" })).toEqual(["/h/.claude/janitor-control/kill-switch.flag", "/x/janitor/kill-switch.flag"])
  expect(killSwitchPaths({ home: "/h", controlDir: "~/c", globalStateDir: "/g" })).toEqual(["/h/c/kill-switch.flag", "/g/kill-switch.flag"])
  expect(killSwitchPaths({})).toEqual([])
})

test("the ledger keeps young lines, drops old and torn ones, and hashes the exact text", async () => {
  const old = JSON.stringify({ sha256: "a", epoch: 1000 - LEDGER_KEEP_S - 1, session_id: "s" })
  const young = JSON.stringify({ sha256: "b", epoch: 990, session_id: "s" })
  const next = { sha256: "c", epoch: 1000, session_id: "s1" }
  expect(ledgerContent(`${old}\n${young}\n{"torn\n`, next)).toBe(`${young}\n${JSON.stringify(next)}\n`)
  expect(ledgerContent("", next)).toBe(`${JSON.stringify(next)}\n`)
  // Checked against crypto.subtle: the FIPS vectors, multi-byte UTF-8, the 55, 56 and 64 byte padding edges, a long text.
  for (const text of ["abc", "", "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq", "work TRDD-ABCD1234 \u00e8 \u4e2d \ud83d\ude00", "a".repeat(55), "a".repeat(56), "a".repeat(64), "x".repeat(5000)]) {
    const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))
    expect(sha256Hex(text)).toBe(Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join(""))
  }
})

test("only Enter at the prompt or Remote Control is the person", () => {
  expect(isPersonOrigin({ kind: "composer" })).toBe(true)
  expect(isPersonOrigin({ kind: "bridge" })).toBe(true)
  for (const kind of ["peer", "peer-send-message", "plugin", "task-notification", "scheduled-trigger", "slack-ping", "unclassified"]) expect(isPersonOrigin({ kind })).toBe(false)
  expect(isPersonOrigin(undefined)).toBe(false)
})

test("the CLI argv, the uv places and the session id check", () => {
  expect(snapshotArgv("/u/uv", "/p/", "s-1", "/w")).toEqual(["/u/uv", "run", "--script", "--quiet", "/p/scripts/nudge_snapshot.py", "--session-id", "s-1", "--project-root", "/w"])
  expect(uvCandidates("/h")).toEqual(["/h/.local/bin/uv", "/h/.cargo/bin/uv", "/opt/homebrew/bin/uv", "/usr/local/bin/uv", "/usr/bin/uv"])
  expect(uvCandidates(undefined)).toEqual(["/opt/homebrew/bin/uv", "/usr/local/bin/uv", "/usr/bin/uv"])
  expect(validSessionId("0b1c-2d_3")).toBe(true)
  expect(validSessionId("../x")).toBe(false)
  expect(validSessionId("")).toBe(false)
})

test("a prompt from the person does not bring the next board read inside the 5 min floor", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { board: () => board({ held: false }) })
  await start($)
  await w.to(25 * SEC)
  expect(w.runs.length).toBe(1)
  // The person types: the wait for the lease is reset, the floor after a read without a nudge is not.
  await $.prompt.submit({ text: "hello", wait: false, origin: { kind: "composer" } })
  await $.session.state({ status: "idle" })
  await w.to(4 * MIN)
  expect(w.runs.length).toBe(1)
  await w.to(5 * MIN + 25 * SEC)
  expect(w.runs.length).toBe(2)
  for (const g of gaps(w.runs.map(r => r.at))) expect(g >= FETCH_FLOOR_MS).toBe(true)
})

test("the person starts typing or a turn starts while the board is read: the recheck after the read holds the nudge, and the read still opens the floor", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { slowRunMs: 5 * SEC })
  await start($)
  // The read starts at 20 s and answers at 25 s; the person types in between.
  await w.to(22 * SEC)
  expect(w.runs.length).toBe(1)
  w.world.draft = "wait, I"
  await w.to(30 * SEC)
  expect(w.submits.length).toBe(0)
  // That read renewed the lease without a nudge: the next one waits for the 5 min floor.
  w.world.draft = ""
  await w.to(5 * MIN + 20 * SEC)
  expect(w.runs.length).toBe(1)
  await w.to(5 * MIN + 27 * SEC)
  expect(w.runs.length).toBe(2)
  // The same with a turn that started during the second read.
  await begin($, w)
  await w.to(6 * MIN + 5 * SEC)
  expect(w.submits.length).toBe(0)
})

test("the tick that fires during a slow board read starts no second read: one read, one nudge", { timeoutMs: 30000 }, async ($, on) => {
  const w = engine(on, { slowRunMs: 45 * SEC })
  await start($)
  // The read starts at 20 s and answers at 65 s; the 60 s tick finds it still running.
  await w.to(70 * SEC)
  expect(w.runs.length).toBe(1)
  expect(w.submits.length).toBe(1)
})
