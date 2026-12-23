import { expect, mock, test } from "claude-code/testing"

import recorded from "../../../tests/fixtures/mod-parity/sessions/cases"
import { activeCards, lookupFailed, scrubbedReason, updatedAt } from "../cards"
import { withFinding } from "../findings"
import { generation, serverGeneration } from "../heartbeat"
import { places } from "../paths"
import { enabledPlugins, newestVersion } from "../plugins"
import { dumps, firstChars, localStamp, utf8 } from "../python"
import { startsClaude } from "../terminal"
import { absolute, Disk, type Tree } from "./disk"

// Parity: every case of cases.ts was answered by the Python hooks (scripts_dev/record-sessions.py) and is answered
// here by the module, from the same tree and the same git answers. Then the rules the recording cannot show.

type Case = {
  name: string
  event: "SessionStart" | "SessionEnd" | "ConfigChange" | "FileChanged"
  payload: Record<string, unknown>
  env: Record<string, string>
  options: Record<string, unknown>
  enabledPlugins: Record<string, unknown>
  claudeArgs: string
  before: Tree
  vcs: Record<string, { root: string; mainRoot: string } | null>
  expect: { files: Record<string, string | null>; session?: string; trdd?: string; watchPaths?: string[] }
}

const CASES = (recorded as any).cases as Case[]
const NOW: number = (recorded as any).now
const PID = "4242"
const STATE = "/t/project/.janitor/state"
const DATA = "/t/base/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins"
const STORE = `${DATA}/auto-commit-settings.json`
const EMPTY: Tree = { files: {}, dirs: ["/t/base", "/t/project"], links: {} }
/** These tests make hundreds of engine calls, and a full machine lets them run past the 5 s of the test kit. */
const PATIENT = { timeoutMs: 30_000 }

/** Every engine answer the module asks for. */
function world(on: any, c: { before: Tree } & Partial<Case>, below: object = {}) {
  const disk = new Disk(c.before)
  disk.put("/bin/ps", "")
  const w = {
    disk, runs: [] as string[][], logs: [] as { text: string; to: string | undefined }[],
    vcsFails: null as string | null, settingsFail: null as string | null,
    gitFails: false,
  }
  const clock = mock.clock(on, { now: NOW * 1000 })
  disk.now = () => clock.now()
  disk.answer(on)
  mock.env(on, { HOME: "/t/base", ...c.env })
  on("session.root", () => ({ value: "/t/project" }))
  on("process.hookEnv", () => ({ value: { CLAUDE_PID: PID } }))
  on("process.run", (_$: any, e: any) => {
    w.runs.push([...e.argv])
    if (e.argv[0] === "git") {
      // What `git grep --null` prints for the files of the folder it runs in.
      const folder = absolute(e.init.cwd)
      const found = Object.entries(disk.texts()).filter(([path]) => path.slice(0, path.lastIndexOf("/")) === folder).flatMap(([path, text]) =>
        text.split("\n").filter(line => /^(column|status|updated):/.test(line)).map(line => `${path.slice(folder.length + 1)}\0${line}\n`))
      return { value: { exitCode: w.gitFails ? 128 : found.length > 0 ? 0 : 1, stdout: found.join(""), stderr: "" } }
    }
    return { value: { exitCode: 0, stdout: `${c.claudeArgs ?? "claude"}\n`, stderr: "" } }
  })
  on("settings.read", () => (w.settingsFail !== null ? { deny: w.settingsFail } : { value: { enabledPlugins: c.enabledPlugins ?? {} } }))
  on("vcs.detect", (_$: any, e: any) => {
    if (w.vcsFails !== null) throw new Error(w.vcsFails)
    const copy = c.vcs?.[e.path] ?? null
    return copy === null ? null : { vcs: "git", revision: null, branch: null, defaultBranch: null, remote: null, ...copy }
  })
  on("ui.log", (_$: any, e: any) => {
    w.logs.push({ text: e.text, to: e.to })
    return { value: undefined }
  })
  for (const event of ["SessionStart", "UserPromptSubmit", "SessionEnd", "ConfigChange", "FileChanged"]) on(`classic.${event}`, () => below)
  return { ...w, w, clock }
}

const lines = (log: string | null): string[] => (log ?? "").split("\n").sort()
const local = (text: string): string => text.replace(/since \d{4}-\d\d-\d\d \d\d:\d\d /, "since <LOCAL> ")

test("the recording holds every event and source", () => {
  expect(CASES.length).toBe(59)
  for (const source of ["startup", "resume", "clear", "compact", "fork"]) expect(CASES.some(c => c.payload["source"] === source)).toBe(true)
  for (const event of ["SessionStart", "SessionEnd", "ConfigChange", "FileChanged"]) expect(CASES.some(c => c.event === event)).toBe(true)
})

for (const c of CASES) {
  test(`as Python: ${c.name}`, { options: c.options as any, ...PATIENT }, async ($, on) => {
    const { disk, clock, runs } = world(on, c)
    const before = disk.texts()
    const answer: any = await ($ as any).classic[c.event](c.payload)
    await clock.settle()

    if (c.event === "SessionStart") {
      expect((answer.additionalContext ?? []).map(local)).toEqual([c.expect.session, c.expect.trdd].filter(text => text !== ""))
      expect(answer.watchPaths).toEqual(c.expect.watchPaths)
      expect(runs.filter(argv => argv[0] !== "git")).toEqual(c.env["JANITOR_BG_SESSION"] === "1" ? [] : [["/bin/ps", "-p", PID, "-o", "args="]])
      expect(runs.filter(argv => argv[0] === "git").length <= 2).toBe(true)
    } else {
      expect(answer).toEqual({})
      expect(runs).toEqual([])
    }

    const wanted = { ...c.expect.files }
    // The proof that the module runs in this session has no counterpart in Python.
    if (c.event === "SessionStart") wanted[`${STATE}/mod-alive/${c.payload["session_id"]}`] = String(NOW)
    // The one other difference: Python writes the pause store again at every session end, the module only to clear a pause.
    if (!Object.keys(wanted).some(path => path.endsWith("/auto-commit.log"))) delete wanted[STORE]
    const after = disk.texts()
    const changed = [...new Set([...Object.keys(before), ...Object.keys(after)])].filter(path => before[path] !== after[path])
    expect(changed.sort()).toEqual(Object.keys(wanted).sort())
    for (const [path, text] of Object.entries(wanted)) {
      const real = text?.replaceAll("<NOW>", localStamp(NOW * 1000)).replaceAll("<PID>", PID) ?? null
      // The order of the log lines differs: what runs after the answer is logged last.
      // Why there is no PROJECT memory stands in this log too; Python has a file of its own for it.
      if (path.endsWith(".log")) expect(lines(disk.text(path)).filter(line => !line.includes("no PROJECT memory"))).toEqual(lines(real))
      else expect(disk.text(path)).toBe(real)
    }
  })
}

const START = { source: "startup", session_id: "5e55-0001", cwd: "/t/project" }
const named = (name: string): Case => CASES.find(c => c.name === name) as Case

test("a session start answers before anything is written, and later replaces files in one step", PATIENT, async ($, on) => {
  const { disk, clock, runs } = world(on, named("three memory scopes"))
  await ($ as any).classic.SessionStart(START)
  expect(disk.changes).toEqual([])
  expect(runs).toEqual([])
  await clock.settle()
  const plain = disk.changes.filter(change => change.startsWith("write ") && !/\.tmp\.5e55-0001-\d+$/.test(change))
  expect(plain).toEqual([])
  expect(disk.changes.filter(change => change.startsWith("write? ")).every(change => change.endsWith(".log"))).toBe(true)
  expect(Object.keys(disk.texts()).filter(path => path.includes(".tmp."))).toEqual([])
})

test("what the hooks below answer is kept, after the text of the janitor", PATIENT, async ($, on) => {
  world(on, { before: EMPTY }, { additionalContext: ["theirs"], watchPaths: ["/x"], sessionTitle: "kept" })
  const answer: any = await ($ as any).classic.SessionStart(START)
  expect(answer.additionalContext.length).toBe(2)
  expect(answer.additionalContext[1]).toBe("theirs")
  expect(answer.watchPaths).toEqual(["/t/project/.gitignore", "/t/project/.mcp.json", "/x"])
  expect(answer.sessionTitle).toBe("kept")
})

test("a second start of the same session repeats neither the cron line, nor a finding, nor ps", PATIENT, async ($, on) => {
  const c = named("findings, cursor inside the file")
  const { clock, runs } = world(on, { ...c, claudeArgs: "claude -c" })
  const first: any = await ($ as any).classic.SessionStart(c.payload)
  await clock.settle()
  const second: any = await ($ as any).classic.SessionStart({ ...c.payload, source: "compact" })
  await clock.settle()
  expect(first.additionalContext[0]).toContain("CronList")
  expect(first.additionalContext[0]).toContain("[findings] LOW NEW")
  expect(second.additionalContext[0]).not.toContain("CronList")
  expect(second.additionalContext[0]).not.toContain("[findings]")
  expect(runs.length).toBe(1)
})

test("a failed repository lookup is said once and the project's own cards still come", PATIENT, async ($, on) => {
  const c = named("board, local and project cards from a subfolder")
  const { w } = world(on, c)
  w.vcsFails = "git worktree list failed inside '/base/me/repo'"
  const failing: any = await ($ as any).classic.SessionStart({ ...c.payload, cwd: "/t/project" })
  const text: string = failing.additionalContext[1]
  expect(text).toContain("[janitor-trdd] git failed resolving the design root (")
  expect(text).not.toContain("/base/me")
  expect(text).toContain("windows line ends")
  expect(text).not.toContain("local card")
})

/**
 * A board of 60 cards. Cards 1 to 5 are in work, 5 the newest. Card 6 looks newer still to the search: its fields stand
 * in the text, far below its head.
 */
function bigBoard(on: any) {
  const folder = "/t/project/design/tasks"
  const card = (n: number, column: string): string => `---\ntitle: card ${n}\ncolumn: ${column}\nupdated: 2026-12-0${n % 10}T10:00:00+0100\n---\n`
  const text = (n: number): string => (n === 6 ? `${"x".repeat(5000)}\n${card(9, "dev")}` : card(n, n >= 1 && n <= 5 ? "dev" : "todo"))
  const files = Object.fromEntries(Array.from({ length: 60 }, (_, n) => [`${folder}/TRDD-${n}-x.md`, text(n)]))
  const made = world(on, { before: { ...EMPTY, files } })
  const read = new Set<string>()
  made.disk.refuse = (call, path) => {
    if (call === "read" && path.startsWith(folder)) read.add(path.slice(folder.length + 1).replace(/^TRDD-|-x\.md$/g, ""))
    return null
  }
  return { ...made, read }
}
const NEWEST = ["TRDD-5-x.md", "TRDD-4-x.md", "TRDD-3-x.md", "TRDD-2-x.md"]
const namesIn = (board: string): string[] => [...board.matchAll(/TRDD-\w+-x\.md/g)].map(m => m[0])

test("on a big board only the cards that can be named are read", PATIENT, async ($, on) => {
  const { disk, runs, read } = bigBoard(on)
  const answer: any = await ($ as any).classic.SessionStart(START)
  // The session waits for every one of these calls; it was one per card once.
  expect(disk.calls < 40).toBe(true)
  expect(runs.map(argv => argv.slice(0, 3).join(" "))).toEqual(["git grep --no-index"])
  expect(namesIn(answer.additionalContext[1])).toEqual(NEWEST)
  // 6 was read and dropped, so 2 came up; card 1 was never needed.
  expect([...read].sort()).toEqual(["2", "3", "4", "5", "6"])
})

test("without the search every card of a big board is read, with the same answer", PATIENT, async ($, on) => {
  const { w, read } = bigBoard(on)
  w.gitFails = true
  const answer: any = await ($ as any).classic.SessionStart(START)
  expect(read.size).toBe(60)
  expect(namesIn(answer.additionalContext[1])).toEqual(NEWEST)
})

test("a start and a prompt leave the proof that the module runs, and proofs older than 7 days go", PATIENT, async ($, on) => {
  const { disk, clock } = world(on, { before: EMPTY }, { additionalContext: ["theirs"] })
  const [mine, old, young] = ["5e55-0001", "old", "young"].map(id => `${STATE}/mod-alive/${id}`) as [string, string, string]
  disk.put(old, "1", (NOW - 7 * 86_400 - 1) * 1000)
  disk.put(young, "1", (NOW - 7 * 86_400 + 1) * 1000)
  await ($ as any).classic.SessionStart(START)
  await clock.settle()
  expect([mine, old, young].map(path => disk.text(path))).toEqual([String(NOW), null, "1"])
  await clock.advance(60_000)
  expect(await ($ as any).classic.UserPromptSubmit({ session_id: "5e55-0001", prompt: "hi" })).toEqual({ additionalContext: ["theirs"] })
  expect(disk.text(mine)).toBe(String(NOW + 60))
})

test("a session id that is no file name leaves no file", PATIENT, async ($, on) => {
  const { disk } = world(on, { before: EMPTY })
  for (const session_id of ["", "../../up", "a/b", "x".repeat(81)]) await ($ as any).classic.UserPromptSubmit({ session_id, prompt: "hi" })
  expect(disk.changes).toEqual([])
})

test("one part that fails is logged and costs no other part", PATIENT, async ($, on) => {
  const { w, disk, clock } = world(on, { ...named("armed, startup"), claudeArgs: "claude -c" })
  w.settingsFail = "not today"
  disk.refuse = (call, path) => (call === "rename" && path.endsWith("/terminal-identity.json") ? "read-only" : null)
  const answer: any = await ($ as any).classic.SessionStart(START)
  await clock.settle()
  expect(answer.additionalContext[0]).toContain("[janitor] armed (persistent)")
  expect(disk.text(`${STATE}/reload-acked.ts`)).toBe("0")
  const log = disk.text("/t/project/.janitor/logs/session-start.log") ?? ""
  expect(log).toContain("plugin-version snapshot skipped: ")
  expect(log).toContain("terminal-identity capture skipped: ")
  expect(Object.keys(disk.texts()).filter(path => path.includes(".tmp."))).toEqual([])
})

test("the person sees the lines that ask for something, Claude's own chores stay out of sight", PATIENT, async ($, on) => {
  const { logs } = world(on, named("armed, startup"))
  await ($ as any).classic.SessionStart(START)
  expect(logs).toEqual([])
})

test("the person sees a machine-wide stop", PATIENT, async ($, on) => {
  const { logs } = world(on, named("global stop, hours ago, no reason"))
  await ($ as any).classic.SessionStart(START)
  expect(logs.map(l => l.text.includes("globally DISARMED"))).toEqual([true])
})

for (const [what, spoil] of [
  ["changes while the line is made", (disk: Disk, path: string) => {
    let read = false
    disk.refuse = (call, at) => {
      if (call === "read" && at === path) read = true
      if (read && call === "write" && at.startsWith(`${path}.tmp.`)) disk.put(path, "the harness wrote this\n")
      return null
    }
  }],
  ["is not UTF-8", (disk: Disk, path: string) => disk.put(path, new Uint8Array([35, 255, 254, 10]))],
] as const) {
  test(`MEMORY.md that ${what} is left alone`, PATIENT, async ($, on) => {
    const { disk, clock } = world(on, named("three memory scopes"))
    const path = "/t/base/.claude/projects/-t-project/memory/MEMORY.md"
    spoil(disk, path)
    await ($ as any).classic.SessionStart(START)
    await clock.settle()
    expect(disk.changes.filter(change => change === `rename ${path}`)).toEqual([])
    expect(disk.text(path)).not.toContain("wikimem")
  })
}

test("the search below a folder that is no repository stops at its limit", PATIENT, async ($, on) => {
  const dirs = Array.from({ length: 700 }, (_, i) => `/t/project/d${i}`)
  const { disk, clock } = world(on, { before: { ...EMPTY, dirs: [...EMPTY.dirs, ...dirs, "/t/project/d1/.claude/project/memory"] } })
  await ($ as any).classic.SessionStart(START)
  await clock.settle()
  expect(disk.text("/t/project/.janitor/logs/session-start.log")).toContain("stopped after 600 folders")
})

test("a pause store that cannot be read is never written", PATIENT, async ($, on) => {
  const { disk } = world(on, { before: { ...EMPTY, files: { [STORE]: '{"settings": {}, "proj' } } })
  await ($ as any).classic.SessionEnd({ reason: "other", session_id: "5e55-0001" })
  expect(disk.text(STORE)).toBe('{"settings": {}, "proj')
  expect(disk.text(`${STATE}/session-clean-exit.ts`)).toBe(String(NOW))
})

test("a store that is locked away does not cost the clean-exit stamp", PATIENT, async ($, on) => {
  const c = named("session end clears the pause of this session")
  const { disk, logs } = world(on, c)
  disk.refuse = (call, path) => (call === "rename" && path === STORE ? "read-only" : null)
  await ($ as any).classic.SessionEnd(c.payload)
  expect(disk.text(`${STATE}/session-clean-exit.ts`)).toBe(String(NOW))
  expect(logs.map(l => l.to)).toEqual(["debug"])
})

// ---------- The pure parts ----------

test("JSON is written as Python writes it", () => {
  // Each right side is what json.dumps printed in Python 3.
  expect(dumps({ b: [1, true, null], a: "é\u007f\"\\\n😀" }, { sort: true })).toBe('{"a": "\\u00e9\\u007f\\"\\\\\\n\\ud83d\\ude00", "b": [1, true, null]}')
  expect(dumps({ b: {}, a: [] }, { compact: true })).toBe('{"b":{},"a":[]}')
})

test("characters are counted as Python counts them", () => {
  expect(firstChars("a😀b", 2)).toBe("a😀")
  expect(firstChars("abc", 2)).toBe("ab")
})

test("bytes that are not UTF-8 give no text", () => {
  expect(utf8(new TextEncoder().encode("é😀"))).toBe("é😀")
  expect(utf8(new Uint8Array([0xef, 0xbb, 0xbf, 65]))).toBe("\ufeffA")
  expect(utf8(new Uint8Array([65, 0xff]))).toBe(null)
  // A cut character comes back as a mark of the same length.
  expect(utf8(new Uint8Array([0xf0, 0x9f, 0x98]))).toBe(null)
  // The replacement character itself is valid text.
  expect(utf8(new Uint8Array([0xef, 0xbf, 0xbd]))).toBe("\ufffd")
})

test("a local stamp names the same moment", () => {
  const stamp = localStamp(NOW * 1000)
  expect(/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d{4}$/.test(stamp)).toBe(true)
  expect(updatedAt(stamp)).toBe(NOW * 1000)
})

test("card dates are instants, and anything else is no date", () => {
  expect(updatedAt("2026-12-01T10:00:00+0100")).toBe(updatedAt("2026-12-01T09:00:00Z"))
  for (const bad of ["2026-12-01", "2026-02-30T10:00:00+0100", "2026-12-01T25:00:00+0100", "2026-12-01T10:00:00", null]) expect(updatedAt(bad)).toBe(-Infinity)
})

test("a field after the first 4000 characters of a card does not count", () => {
  const card = (gap: number): string => `---\n${"x".repeat(gap)}\ncolumn: dev\n---\n`
  expect(activeCards([{ path: "near", head: card(3900) }, { path: "far", head: card(4000) }])).toEqual(["near"])
})

test("a reason carries no path of this machine", () => {
  expect(scrubbedReason("fatal: '/a b/c' and \"~me/x\" at /usr/lib:1 (and/or)")).toBe("fatal: '<path>' and \"<path>\" at <path> (and/or)")
  expect(lookupFailed("x".repeat(300)).length < 420).toBe(true)
})

test("only a command line that starts claude is kept", () => {
  for (const yes of ["claude", "/opt/bin/claude --model haiku", "'/a b/claude' -c", "/a\\ b/claude.exe"]) expect(startsClaude(yes)).toBe(true)
  for (const no of ["", "node /x/claude", "claude-code", "claude -p don't", "/src/claude/bin/x"]) expect(startsClaude(no)).toBe(false)
})

test("versions are compared by number, enabled means true", () => {
  expect(newestVersion(["1.9.0", "1.10.0", "main"])).toBe("1.10.0")
  expect(newestVersion(["1.0", "1.0.1"])).toBe("1.0.1")
  expect(newestVersion([])).toBe(null)
  expect(enabledPlugins({ enabledPlugins: { "a@m": true, "b@m": false, "c@m": "true" } })).toEqual(["a@m"])
  expect(enabledPlugins({})).toEqual([])
})

test("reload numbers", () => {
  expect(generation([])).toBe(0)
  expect(generation([""])).toBe(0)
  expect(generation(["reloaded", "17\tplugins"])).toBe(17)
  expect(generation(['{"set_at": -3}'])).toBe(1)
  expect(serverGeneration('{"updated_at_epoch": 86400}', 0)).toBe(86_400)
  expect(serverGeneration('{"updated_at_epoch": 86401}', 0)).toBe(0)
  expect(serverGeneration("[]", 0)).toBe(0)
})

test("the flag folders follow the variables Python reads", () => {
  expect(places("/h", "/p", {}).flagDirs).toEqual(["/h/.claude/janitor-control", "/h/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state"])
  expect(places("/h", "/p", { controlDir: "~/c", xdgStateHome: "/x" }).flagDirs).toEqual(["/h/c", "/x/janitor"])
  expect(places("/h", "/p", { globalStateDir: "/g", xdgStateHome: "/x" }).flagDirs[1]).toBe("/g")
  expect(places("/h", "/a.b/c_d é", {}).localMemory).toBe("/h/.claude/projects/-a-b-c-d--/memory")
})

test("a ledger that got too big keeps its newest lines", () => {
  const big = Array.from({ length: 1_000 }, (_, i) => `{"n":${i},"x":"${"y".repeat(200)}"}`).join("\n")
  const kept = withFinding(`${big}\n`, { sev: "HIGH", code: "C", src: "s", msg: "m" }, 5).split("\n")
  expect(kept.length).toBe(501)
  expect(kept[499]).toBe('{"ts":5,"sev":"HIGH","code":"C","src":"s","ref":"-","msg":"m"}')
})
