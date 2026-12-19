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
  MAX_PER_HOUR,
  MIN_GAP_MS,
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

type World = { status: "busy" | "waiting" | "idle"; draft: string; ids: string[]; board: () => string; run: "ok" | "reject"; exists: Set<string>; drop: string | null }

// Stubs every call register.ts makes; records the nudges, board reads, files and status lines.
function engine(on: any, over: Partial<World> = {}) {
  const world: World = { status: "idle", draft: "", ids: ["s1"], board: () => board(), run: "ok", exists: new Set([UV]), drop: null, ...over }
  let idIndex = 0
  const submits: { at: number; text: string; origin: any }[] = []
  const statuses: (string | undefined)[] = []
  const notes: string[] = []
  const runs: { at: number; argv: string[]; init: any }[] = []
  const files = new Map<string, string>()
  const clock = mock.clock(on, { now: T0 })
  mock.env(on, { HOME })
  on("session.start", () => ({ cwd: ROOT }))
  on("session.state", ($: any, e: any) => ({ status: e.status }))
  on("session.stop", ($: any, e: any) => ({ isTurnRunning: e.isTurnRunning }))
  on("session.id", () => ({ value: world.ids[Math.min(idIndex, world.ids.length - 1)] }))
  on("session.root", () => ({ value: ROOT }))
  on("session.info", () => ({ value: { transcriptPath: "", state: { status: world.status } } }))
  on("prompt.read", () => ({ value: { text: world.draft, cursor: 0 } }))
  on("prompt.submit", ($: any, e: any) => {
    if (e.origin?.kind === "plugin") {
      submits.push({ at: clock.now(), text: e.text, origin: e.origin })
      if (world.drop !== null) return { drop: world.drop }
    }
    return { text: e.text, origin: e.origin }
  })
  on("process.hookEnv", () => ({ value: { CLAUDE_PROJECT_DIR: ROOT } }))
  on("process.run", ($: any, e: any) => {
    runs.push({ at: clock.now(), argv: [...e.argv], init: e.init })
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
  return { world, submits, statuses, notes, runs, files, clock, to, nextId: () => { idIndex += 1 } }
}

const start = ($: any, isInteractive = true) => $.session.start({ surface: isInteractive ? "terminal" : null, isInteractive, cwd: ROOT })
const said = (statuses: (string | undefined)[], words: string) => statuses.some(s => s !== undefined && s.includes(words))
const gaps = (times: number[]) => times.slice(1).map((t, i) => t - (times[i] ?? t))

test("an idle session with work gets one nudge after the grace, typed as the person, naming the ranked card", async ($, on) => {
  const w = engine(on)
  await start($)
  await w.to(44 * SEC)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
  await w.to(46 * SEC)
  expect(w.submits.length).toBe(1)
  const s = w.submits[0]!
  expect(s.origin).toMatchObject({ kind: "plugin", asUser: true })
  expect(s.text).toContain("TRDD-ABCD1234")
  expect(s.text).toContain("3 open GitHub issues")
  expect(s.text.startsWith("[janitor-")).toBe(false)
  await w.to(59 * SEC)
  expect(w.submits.length).toBe(1)
  // The presence ledger holds the sha256 of the exact text.
  const line = JSON.parse((w.files.get(LEDGER) ?? "{}").trim())
  expect(line).toMatchObject({ sha256: await sha256Hex(s.text), session_id: "s1" })
  // The board CLI: uv by absolute path, the session id exactly, the project root, 30 s.
  const run = w.runs[0]!
  expect(run.argv[0]).toBe(UV)
  expect(run.argv.slice(1, 4)).toEqual(["run", "--script", "--quiet"])
  expect((run.argv[4] ?? "").endsWith("/scripts/nudge_snapshot.py")).toBe(true)
  expect(run.argv.slice(5)).toEqual(["--session-id", "s1", "--project-root", ROOT])
  expect(run.init).toMatchObject({ cwd: ROOT, timeoutMs: 30_000 })
})

test("busy before the grace ends: no nudge, no board read; the next idle starts a fresh grace", async ($, on) => {
  const w = engine(on)
  await start($)
  await w.to(10 * SEC)
  w.world.status = "busy"
  await $.session.state({ status: "busy" })
  await w.to(190 * SEC)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
  w.world.status = "idle"
  await $.session.state({ status: "idle" })
  await w.to(234 * SEC)
  expect(w.submits.length).toBe(0)
  await w.to(236 * SEC)
  expect(w.submits.length).toBe(1)
})

test("an idle the events missed still waits the whole grace from when the tick saw it", async ($, on) => {
  const w = engine(on)
  await start($)
  await w.to(1 * SEC)
  w.world.status = "busy"
  await $.session.state({ status: "busy" })
  await w.to(55 * SEC)
  // Idle again, but no session.state arrives (a folded burst): the 60 s tick is the first to see it.
  w.world.status = "idle"
  await w.to(104 * SEC)
  expect(w.submits.length).toBe(0)
  await w.to(106 * SEC)
  expect(w.submits.length).toBe(1)
})

test("a draft in the prompt box blocks the nudge and the board read", async ($, on) => {
  const w = engine(on, { draft: "half a thought" })
  await start($)
  await w.to(5 * MIN)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
  w.world.draft = ""
  await w.to(6 * MIN + 5 * SEC)
  expect(w.submits.length).toBe(1)
})

test("waiting on the person (a permission prompt) never nudges", async ($, on) => {
  const w = engine(on)
  await start($)
  w.world.status = "waiting"
  await $.session.state({ status: "waiting", waitingFor: "permission prompt" })
  await w.to(10 * MIN)
  expect(w.submits.length).toBe(0)
  expect(w.runs.length).toBe(0)
})

test("a -p or SDK session is never nudged, reads nothing and shows nothing", async ($, on) => {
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

test("Stop vetoes the nudge until the person types; a peer message does not lift it", async ($, on) => {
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
  await w.to(15 * MIN + 46 * SEC)
  expect(w.submits.length).toBe(1)
})
