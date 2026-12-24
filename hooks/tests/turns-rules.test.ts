import { expect, test } from "claude-code/testing"

import { INVITE } from "../turns/autorecall"
import { matchesGlob, planCommit, settingsOf } from "../turns/auto-commit"
import { DATA_DIR_NAME, METER } from "../turns/data"
import { turnsUserPromptSubmitFailed } from "../turns/register"
import { fireKind, tailEntries, turnUsage } from "../turns/token-meter"
import { byteLength, firstWord, pyJson, pySplitlines, shellQuote } from "../turns/text"
import { INTERNAL_ERROR, SAVE_FAILED, screenChunks, userMemCommand } from "../turns/user-mem"
import { World } from "./turns-world"

// What the recorded cases cannot show (hooks/tests/turns.test.ts has those): the rules of the mod itself, its behaviour
// when a call fails, and the decisions that differ from the Python hooks on purpose (TRDD-HYHUEHDK).

const HOME = "/h"
const PROJECT = "/p"
const NOW = 1_790_000_000
const STORE = `${HOME}/.claude/projects/-p/memory/user-mem`
const STATE = `${PROJECT}/.janitor/state`
const SESSION = { session_id: "abcdefgh-1", cwd: PROJECT, transcript_path: "" }

function world(on: any, files: Record<string, string> = {}, env: Record<string, string> = {}) {
  const w = new World()
  w.env = { HOME, ...env }
  w.project = PROJECT
  w.put(PROJECT, { dir: true })
  for (const [path, text] of Object.entries(files)) w.put(path, { text, mtimeMs: (NOW - 5000) * 1000 })
  const clock = w.stub(on, NOW * 1000)
  return { w, clock }
}

const prompt = (text: string) => ({ ...SESSION, prompt: text })

// ---------------------------------------------------------------- the private user memory

for (const command of ["/janitor-memory-user-add", "/ai-maestro-janitor:janitor-memory-user-add", "/some.plugin:to-user-mem"]) {
  test(`${command}: the text is stored, and nothing below, in the answer or in a log holds it`, async ($, on) => {
    const { w } = world(on)
    let below = 0
    on("classic.UserPromptSubmit", () => { below += 1; return {} })
    const answer = await $.classic.UserPromptSubmit(prompt(`${command} walrus-secret`))
    expect(answer.suppressOriginalPrompt).toBe(true)
    expect(answer.block).toStartWith("[user-mem] saved #1 (13 chars)")
    expect(below).toBe(0)
    expect(JSON.stringify([answer, w.shown, w.debug, w.processes])).not.toContain("walrus-secret")
    const holders = [...w.texts()].filter(([, text]) => text.includes("walrus-secret")).map(([path]) => path)
    expect(holders).toEqual([`${STORE}/000001.md`])
  })
}

test("a search shows its results on the screen and in no field of the answer; the query is on no command line", async ($, on) => {
  const memgrep = "/private/tmp/turns-rec/bin/memgrep"
  const { w } = world(on, { [`${STORE}/000004.md`]: "---\nnumber: 4\nnode_type: user-memory\n---\nwalrus-secret\n" }, { MEMGREP_BIN: memgrep })
  w.memgrep = [{ argv: [memgrep, "find", "-", STORE, "--use-index", "--top", "50"], stdin: "walrus", stdout: `-\t${STORE}/000004.md\twalrus-secret\n` }]
  on("classic.UserPromptSubmit", () => ({}))
  const answer = await $.classic.UserPromptSubmit(prompt("/ai-maestro-janitor:janitor-memory-user-search walrus"))
  expect(w.shown.join("\n")).toContain("#4  walrus-secret")
  expect(JSON.stringify([answer, w.debug, w.processes])).not.toContain("walrus")
  expect(answer).toEqual({ block: "[user-mem] search done (1 result(s)) \u2014 results shown to you only.", suppressOriginalPrompt: true })
})

test("a private command stays blocked when the store cannot be written", async ($, on) => {
  const { w } = world(on)
  w.refuse = (op, path) => op === "write" && path.includes("/user-mem/")
  on("classic.UserPromptSubmit", () => ({}))
  const answer = await $.classic.UserPromptSubmit(prompt("/janitor-memory-user-add walrus-secret"))
  expect(answer).toEqual({ block: SAVE_FAILED, suppressOriginalPrompt: true })
  expect(JSON.stringify(w.debug)).not.toContain("walrus-secret")
})

test("a private command stays blocked without a home folder, and an ordinary prompt goes on", async ($, on) => {
  const { w } = world(on)
  w.env = {}
  on("classic.UserPromptSubmit", () => ({ additionalContext: ["from below"] }))
  expect(await $.classic.UserPromptSubmit(prompt("/janitor-memory-user-add walrus-secret"))).toEqual({ block: INTERNAL_ERROR, suppressOriginalPrompt: true })
  expect(await $.classic.UserPromptSubmit(prompt("a long ordinary prompt"))).toEqual({ additionalContext: ["from below"] })
  expect(w.debug.some(line => line.includes("HOME is not set"))).toBe(true)
})

test("the .catch of the event blocks a private command and lets every other prompt go on", async () => {
  const below = async () => ({ additionalContext: ["from below"] })
  expect(await turnsUserPromptSubmitFailed({ prompt: "/x:to-user-mem walrus-secret" } as any, below)).toEqual({ block: INTERNAL_ERROR, suppressOriginalPrompt: true })
  expect(await turnsUserPromptSubmitFailed({ prompt: "walrus" } as any, below)).toEqual({ additionalContext: ["from below"] })
})

test("two saves never share a number, and a memory on disk is never overwritten when the counter is lost", async ($, on) => {
  const { w } = world(on, { [`${STORE}/000007.md`]: "---\nnumber: 7\n---\nkept\n", [`${STORE}/.counter`]: "" })
  on("classic.UserPromptSubmit", () => ({}))
  const answers = await Promise.all(["one", "two", "three"].map(text => $.classic.UserPromptSubmit(prompt(`/to-user-mem ${text}`))))
  expect(answers.map(answer => /#(\d+)/.exec(answer.block ?? "")?.[1]).sort()).toEqual(["10", "8", "9"])
  expect(w.at(`${STORE}/000007.md`)?.text).toContain("kept")
})

test("a number another program took meanwhile is not used, and the text is not lost", async ($, on) => {
  const { w } = world(on)
  let taken = false
  w.refuse = (op, path) => {
    // Another program writes memory 1 after this save has looked at the folder.
    if (op === "write" && path.endsWith("/.counter") && !taken) {
      taken = true
      w.put(`${STORE}/000001.md`, { text: "---\nnumber: 1\n---\ntheirs\n" })
    }
    return false
  }
  on("classic.UserPromptSubmit", () => ({}))
  expect((await $.classic.UserPromptSubmit(prompt("/to-user-mem mine"))).block).toContain("saved #2 ")
  expect(w.at(`${STORE}/000001.md`)?.text).toContain("theirs")
  expect(w.at(`${STORE}/000002.md`)?.text).toContain("mine")
})

test("the command word is found behind every blank Python knows, and only the exact name counts", () => {
  expect(userMemCommand("\u2028/to-user-mem\x1ctext here ")).toEqual({ command: "add", args: "text here" })
  expect(userMemCommand("/x:janitor-memory-user-share 3")).toEqual({ command: "share", args: "3" })
  for (const text of ["/to-user-memory x", "/x:to-user-memory x", "to-user-mem x", "say /to-user-mem x", "/a/b:to-user-mem x", ""]) expect(userMemCommand(text)).toBeNull()
})

test("a long result list goes to the screen in pieces the terminal draws whole", () => {
  const lines = Array.from({ length: 50 }, (_, i) => `  #${i}  ${"x".repeat(100)}`)
  const chunks = screenChunks(lines.join("\n"))
  expect(chunks.length).toBeGreaterThan(1)
  expect(chunks.every(chunk => chunk.length <= 2_000)).toBe(true)
  expect(chunks.join("\n")).toBe(lines.join("\n"))
})

// ---------------------------------------------------------------- answers and switches

test("what the hooks below answered is kept, and the invite is added behind it", async ($, on) => {
  world(on, { [`${HOME}/.claude/projects/-p/memory/a.md`]: "x", [`${HOME}/.cargo/bin/memgrep`]: "" })
  on("classic.UserPromptSubmit", () => ({ additionalContext: ["from below"], sessionTitle: "theirs" }))
  expect(await $.classic.UserPromptSubmit(prompt("a long ordinary prompt"))).toEqual({ additionalContext: ["from below", INVITE], sessionTitle: "theirs" })
})

for (const option of ["memory_autorecall", "memory_recall_invite"]) {
  test(`the option ${option} switches the invite off`, { options: { [option]: false } }, async ($, on) => {
    world(on, { [`${HOME}/.claude/projects/-p/memory/a.md`]: "x", [`${HOME}/.cargo/bin/memgrep`]: "" })
    on("classic.UserPromptSubmit", () => ({}))
    expect(await $.classic.UserPromptSubmit(prompt("a long ordinary prompt"))).toEqual({})
  })
}

test("a step that fails is reported once and costs neither the answer nor the other steps", async ($, on) => {
  const { w } = world(on, { [`${HOME}/.claude/projects/-p/memory/a.md`]: "x", [`${HOME}/.cargo/bin/memgrep`]: "" })
  w.refuse = (op, path) => op === "write" && path.includes("/.aimaestro/")
  on("classic.UserPromptSubmit", () => ({}))
  expect(await $.classic.UserPromptSubmit(prompt("/janitor-arm"))).toEqual({})
  expect(w.debug.filter(line => line.includes("presence")).length).toBe(1)
  expect(w.at(`${STATE}/user-intent-arm.ts`)?.text).toBe(String(NOW))
})

test("the event's own folder is used when Claude Code cannot make the plugin data folder", async ($, on) => {
  const { w } = world(on)
  w.hookEnvFails = true
  on("classic.SubagentStart", () => ({}))
  await $.classic.SubagentStart({ ...SESSION, cwd: "/elsewhere", agent_id: "a1", agent_type: "x" })
  expect(w.at("/elsewhere/.janitor/state/pending-agents.json")?.text).toContain('"agentId": "a1"')
})

// ---------------------------------------------------------------- files other programs read

test("agents that start together are all in the manifest", async ($, on) => {
  const { w } = world(on)
  on("classic.SubagentStart", () => ({}))
  await Promise.all(Array.from({ length: 8 }, (_, i) => $.classic.SubagentStart({ ...SESSION, agent_id: `a${i}`, agent_type: "x" })))
  expect(JSON.parse(w.at(`${STATE}/pending-agents.json`)?.text ?? "").map((agent: any) => agent.agentId).sort()).toEqual(["a0", "a1", "a2", "a3", "a4", "a5", "a6", "a7"])
})

test("a manifest that Python changes meanwhile is read again, not overwritten", async ($, on) => {
  const { w } = world(on)
  const path = `${STATE}/pending-agents.json`
  let raced = false
  w.refuse = (op, target) => {
    // The dispatcher writes its own entry between the read and the rename.
    if (op === "write" && target.startsWith(`${path}.tmp.`) && !raced) {
      raced = true
      w.put(path, { text: JSON.stringify([{ agentId: "python", ts: NOW, nudges: 1 }]) })
    }
    return false
  }
  on("classic.SubagentStart", () => ({}))
  await $.classic.SubagentStart({ ...SESSION, agent_id: "mod", agent_type: "x" })
  expect(JSON.parse(w.at(path)?.text ?? "").map((agent: any) => agent.agentId)).toEqual(["python", "mod"])
})

test("a file that is there but cannot be read is left alone", async ($, on) => {
  const path = `${STATE}/pending-agents.json`
  const { w } = world(on, { [path]: "[1]" })
  w.refuse = (op, target) => op === "read" && target === path
  on("classic.SubagentStart", () => ({}))
  await $.classic.SubagentStart({ ...SESSION, agent_id: "mod", agent_type: "x" })
  expect(w.at(path)?.text).toBe("[1]")
  expect(w.debug.some(line => line.includes("SubagentStart failed"))).toBe(true)
  expect(w.files.has(`${path}.modlock`)).toBe(false)
})

test("a lock another session left behind is taken over", async ($, on) => {
  const path = `${STATE}/pending-agents.json`
  const { w } = world(on, { [`${path}.modlock`]: "other" })
  on("classic.SubagentStart", () => ({}))
  await $.classic.SubagentStart({ ...SESSION, agent_id: "mod", agent_type: "x" })
  expect(w.at(path)?.text).toContain("mod")
  expect(w.files.has(`${path}.modlock`)).toBe(false)
})

// ---------------------------------------------------------------- the meter

const line = (entry: unknown) => `${JSON.stringify(entry)}\n`
const asked = line({ type: "user", message: { role: "user", content: "do it" } })
const answered = (text: string) => line({ type: "assistant", message: { id: text, content: [{ type: "text", text }], usage: { input_tokens: 1, output_tokens: 2 } } })

test("a turn whose last entry is not written yet is measured when it is", async ($, on) => {
  const { w, clock } = world(on, { "/t.jsonl": asked + answered("first") })
  on("classic.Stop", () => ({}))
  const stopping = $.classic.Stop({ ...SESSION, transcript_path: "/t.jsonl", stop_hook_active: false, last_assistant_message: "second" })
  await clock.advance(150)
  w.put("/t.jsonl", { text: asked + answered("first") + answered("second") })
  await clock.advance(200)
  await stopping
  expect(w.at(`${STATE}/token-meter.jsonl`)?.text).toContain('"output":4')
})

test("the wait for the last entry ends after a second", async ($, on) => {
  const { w, clock } = world(on, { "/t.jsonl": asked + answered("first") })
  on("classic.Stop", () => ({}))
  const stopping = $.classic.Stop({ ...SESSION, transcript_path: "/t.jsonl", stop_hook_active: false, last_assistant_message: "never written" })
  await clock.advance(1_200)
  await stopping
  expect(w.at(`${STATE}/token-meter.jsonl`)?.text).toContain('"output":2')
})

test("the tail of a long transcript: a cut first line is dropped, a prompt out of reach measures nothing", async ($, on) => {
  const filler = line({ type: "user", message: { content: [{ type: "tool_result", content: "x".repeat(METER.tailBytes) }] } })
  const { w } = world(on, { "/far.jsonl": asked + filler + answered("end"), "/near.jsonl": filler + asked + answered("end") })
  on("classic.Stop", () => ({}))
  await $.classic.Stop({ ...SESSION, transcript_path: "/far.jsonl", stop_hook_active: false })
  expect(w.at(`${STATE}/token-meter.jsonl`)).toBeUndefined()
  await $.classic.Stop({ ...SESSION, transcript_path: "/near.jsonl", stop_hook_active: false })
  expect(w.at(`${STATE}/token-meter.jsonl`)?.text).toContain('"output":2')
})

test("the meter file over a megabyte keeps its last 5000 lines", async ($, on) => {
  const rows = Array.from({ length: 6_000 }, (_, i) => line({ ts: i, pad: "x".repeat(170) })).join("")
  const { w } = world(on, { "/t.jsonl": asked + answered("end"), [`${STATE}/token-meter.jsonl`]: rows })
  on("classic.Stop", () => ({}))
  await $.classic.Stop({ ...SESSION, transcript_path: "/t.jsonl", stop_hook_active: false })
  const kept = (w.at(`${STATE}/token-meter.jsonl`)?.text ?? "").trimEnd().split("\n")
  expect(kept.length).toBe(5_000)
  expect(kept[4_999]).toContain('"output":2')
})

test("tailEntries keeps a line that starts exactly at the cut", () => {
  expect(tailEntries(`\n${asked}`, true).length).toBe(1)
  expect(tailEntries(`agment"}\n${asked}`, true).length).toBe(1)
  expect(tailEntries("no line break at all", true)).toEqual([])
  expect(turnUsage([])).toBeNull()
  expect(fireKind(tailEntries(asked, false))).toBeNull()
})

test("a janitor log over a megabyte moves to .1 first", async ($, on) => {
  const log = `${PROJECT}/.janitor/logs/stop-failure.log`
  const { w } = world(on, { [log]: "x".repeat(1_048_577) })
  on("classic.StopFailure", () => ({}))
  await $.classic.StopFailure({ ...SESSION, error: "rate_limit" })
  expect(w.at(`${log}.1`)?.text?.length).toBe(1_048_577)
  expect(w.at(log)?.text).toMatch(/^\[[^\]]+\] \[s:abcdefgh\] turn-ending API error captured \(type=rate_limit\)/)
})

// ---------------------------------------------------------------- a failed turn

test("the resume flag is written although every step behind it fails", async ($, on) => {
  const { w } = world(on)
  w.refuse = (op, path) => op !== "read" && !path.includes("rate-limited")
  on("classic.StopFailure", () => ({}))
  await $.classic.StopFailure({ ...SESSION, error: "rate_limit" })
  expect(w.files.has(`${STATE}/rate-limited.flag`)).toBe(true)
  expect(w.at(`${STATE}/rate-limited-since.ts`)?.text).toBe(String(NOW))
})

// ---------------------------------------------------------------- the turn-end commit

const REPO = { [`${PROJECT}/.git/HEAD`]: "ref: refs/heads/main\n", [`${HOME}/.claude/plugins/data/${DATA_DIR_NAME}/x`]: "" }

test("git that gives no answer in time leaves the decision to the worker", async ($, on) => {
  const { w } = world(on, REPO)
  on("classic.Stop", () => ({}))
  await $.classic.Stop({ ...SESSION, stop_hook_active: false, background_tasks: [] })
  expect(w.started.length).toBe(1)
  expect(w.started[0]?.argv.slice(1, 4)).toEqual(["run", "--script", "--quiet"])
  expect(w.started[0]?.log).toBe(`${PROJECT}/.janitor/logs/auto-commit-worker.log`)
})

// ---------------------------------------------------------------- the commit request (scripts/lib/commit_requests.py)

const CONTROL = `${HOME}/.claude/janitor-control`
const REQUESTS = `${HOME}/.claude/plugins/data/${DATA_DIR_NAME}/global-state/commit-requests`
// commit_requests.request_key("/p")
const KEY = "00d74baf14ea415c"
const STATUS = ["--literal-pathspecs", "-C", PROJECT, "status", "--porcelain=v1", "-z", "--branch", "--untracked-files=all", "--ignore-submodules=all"]
const REQUEST_FILE = `${REQUESTS}/${KEY}.json`
const ENDING = { ...SESSION, stop_hook_active: false, background_tasks: [] }

/** A repository with one changed file, and a daemon that gave a sign of life `beatAge` seconds ago (null: none). */
function repository(on: any, { beatAge = 5 as number | null, files = {}, env = {}, status = "## main\0 M a.txt\0" } = {}) {
  const beat: Record<string, string> = beatAge === null ? {} : { [`${CONTROL}/commit-requests.last-run.ts`]: String(NOW - beatAge) }
  const made = world(on, { ...REPO, [`${STATE}/x`]: "", ...beat, ...files }, env)
  made.w.git = [{ args: STATUS, exitCode: 0, stdout: status }]
  on("classic.Stop", () => ({}))
  const request = (path = REQUEST_FILE) => { const text = made.w.at(path)?.text; return text === undefined ? null : JSON.parse(text) }
  return { ...made, request }
}
const waitingSince = (requested_at: number, session = SESSION.session_id) => JSON.stringify({ version: 1, root: PROJECT, session, requested_at })

test("a change to commit becomes one request file, written in one step, and no program starts", async ($, on) => {
  const { w, request } = repository(on)
  await $.classic.Stop(ENDING)
  expect(request()).toEqual({ version: 1, root: PROJECT, session: "abcdefgh-1", requested_at: NOW })
  expect(w.started).toEqual([])
  expect(w.direct).toEqual([])
  expect([...w.files.keys()].filter(path => path.startsWith(`${REQUESTS}/`))).toEqual([REQUEST_FILE])
  expect(w.processes.length).toBe(1)
})

test("the request goes where the daemon looks: the folders follow the variables Python reads", async ($, on) => {
  const { w, request } = repository(on, { beatAge: null, files: { "/c/commit-requests.last-run.ts": String(NOW) }, env: { JANITOR_CONTROL_DIR: "/c", JANITOR_GLOBAL_STATE_DIR: "/g" } })
  await $.classic.Stop(ENDING)
  expect(request(`/g/commit-requests/${KEY}.json`)?.root).toBe(PROJECT)
  expect(w.started).toEqual([])
})

test("a newer request replaces the one that waits, and keeps the time since when nobody took it", async ($, on) => {
  const { w, request } = repository(on, { files: { [REQUEST_FILE]: waitingSince(NOW - 600, "older") } })
  await $.classic.Stop(ENDING)
  expect(request()).toEqual({ version: 1, root: PROJECT, session: "abcdefgh-1", requested_at: NOW - 600 })
  expect(w.started).toEqual([])
})

test("a daemon that takes nothing is found out although a turn ends every few minutes", async ($, on) => {
  const { w, clock, request } = repository(on)
  for (const minute of [0, 4, 8]) {
    await clock.set((NOW + minute * 60) * 1000)
    w.put(`${CONTROL}/commit-requests.last-run.ts`, { text: String(NOW + minute * 60) })
    await $.classic.Stop(ENDING)
    expect([request()?.requested_at, w.started.length]).toEqual([NOW, 0])
  }
  await clock.set((NOW + 12 * 60) * 1000)
  w.put(`${CONTROL}/commit-requests.last-run.ts`, { text: String(NOW + 12 * 60) })
  await $.classic.Stop(ENDING)
  expect([request(), w.started.length]).toEqual([null, 1])
})

for (const [why, setting, left] of [
  ["no daemon", { beatAge: null }, null],
  ["a daemon silent for three minutes", { beatAge: 180 }, null],
  ["a sign of life from the future", { beatAge: -180 }, null],
  ["a sign of life that is no time", { beatAge: null, files: { [`${CONTROL}/commit-requests.last-run.ts`]: "soon" } }, null],
  ["a daemon that was refused this folder", { files: { [`${REQUESTS}/${KEY}.denied`]: JSON.stringify({ version: 1, root_hash: KEY, denied_at: NOW - 3599 }) } }, null],
  ["a refusal that does not say when", { files: { [`${REQUESTS}/${KEY}.denied`]: "{" } }, null],
  ["a request nobody took for ten minutes", { files: { [REQUEST_FILE]: waitingSince(NOW - 601) } }, null],
  ["a request that does not say when", { files: { [REQUEST_FILE]: "{}" } }, null],
  ["no daemon, and a request that waits", { beatAge: null, files: { [REQUEST_FILE]: waitingSince(NOW - 60) } }, waitingSince(NOW - 60)],
] as const) {
  test(`the worker commits: ${why}`, async ($, on) => {
    const { w } = repository(on, setting as any)
    await $.classic.Stop(ENDING)
    expect(w.started.map(({ argv }) => argv.slice(1, 4))).toEqual([["run", "--script", "--quiet"]])
    expect(w.at(REQUEST_FILE)?.text ?? null).toBe(left)
  })
}

test("a refusal older than an hour is asked about again", async ($, on) => {
  const { w, request } = repository(on, { files: { [`${REQUESTS}/${KEY}.denied`]: JSON.stringify({ denied_at: NOW - 3600 }) } })
  await $.classic.Stop(ENDING)
  expect([request()?.requested_at, w.started.length]).toEqual([NOW, 0])
})

test("the worker commits where the daemon would refuse the folder or the request cannot be written", async ($, on) => {
  const { w, request } = repository(on)
  for (const spoil of [
    () => { for (const path of [...w.files.keys()]) if (path.startsWith(`${PROJECT}/.janitor`)) w.files.delete(path) },
    () => { w.files.delete(`${PROJECT}/.janitor`); w.put("/elsewhere", { dir: true }); w.put(`${PROJECT}/.janitor`, { link: "/elsewhere" }) },
    () => { w.files.delete(`${PROJECT}/.janitor`); w.put(`${PROJECT}/.janitor`, { dir: true }); w.refuse = (op, path) => op === "rename" && path === REQUEST_FILE },
  ]) {
    spoil()
    w.started = []
    await $.classic.Stop(ENDING)
    expect([request(), w.started.length]).toEqual([null, 1])
  }
  expect(w.debug.filter(line => line.includes("commit request failed")).length).toBe(1)
})

for (const [what, status] of [["a clean tree", "## main\0"], ["only new files", "## main\0?? new.txt\0"]] as const) {
  test(`nothing to commit, no request: ${what}`, async ($, on) => {
    const { w, request } = repository(on, { status })
    await $.classic.Stop(ENDING)
    expect([request(), w.started.length]).toEqual([null, 0])
    expect(w.at(`${PROJECT}/.janitor/logs/auto-commit.log`)?.text).toContain("nothing to commit")
  })
}

test("the stop goes on with the answer from below", async ($, on) => {
  world(on, REPO)
  on("classic.Stop", () => ({ block: "review first" }))
  expect(await $.classic.Stop({ ...SESSION, stop_hook_active: false, background_tasks: [] })).toEqual({ block: "review first" })
})

test("an interrupted checkpoint is finished by the worker even with a clean tree", () => {
  const facts = { busyMarker: null, hasIndexLock: false, head: "ref: refs/heads/main", hasJournal: false, status: "## main\0", newFileSizes: {} }
  const settings = settingsOf({ settings: {}, projects: {} })
  expect(planCommit(facts, settings)).toEqual({ kind: "log", line: "nothing to commit" })
  expect(planCommit({ ...facts, hasJournal: true }, settings)).toEqual({ kind: "commit" })
})

test("globs mean what fnmatch means", () => {
  const rows: [string, string, boolean][] = [
    ["design/a/b.md", "design/*", true], ["xdesign/a", "design/*", false], ["a.md", "?.md", true], ["ab.md", "?.md", false], ["a1", "a[0-9]", true],
    ["ax", "a[!0-9]", true], ["a1", "a[!0-9]", false], ["a+b(c)", "a+b(c)", true], ["a[", "a[", true], ["A", "a", false], ["a\nb", "a*", true],
  ]
  for (const [path, glob, want] of rows) expect(matchesGlob(path, glob), `${path} ${glob}`).toBe(want)
})

// ---------------------------------------------------------------- Python's text rules

test("text helpers say what Python says", () => {
  expect(pyJson({ a: 1, b: ["\u00e9", null, true], c: "x\n\u007f" })).toBe('{"a": 1, "b": ["\\u00e9", null, true], "c": "x\\n\\u007f"}')
  expect(pyJson({ a: "\u00e9" }, { unicode: true, compact: true })).toBe('{"a":"\u00e9"}')
  expect(pySplitlines("a\r\nb\x0bc\u2028d\n")).toEqual(["a", "b", "c", "d"])
  expect(pySplitlines("")).toEqual([])
  expect(firstWord(" \t ")).toBeNull()
  expect(shellQuote("/a b/it's")).toBe(`'/a b/it'"'"'s'`)
  expect(shellQuote("/plain-path_1.0")).toBe("/plain-path_1.0")
  expect(byteLength("a\u00e9\u20ac\u{1f600}")).toBe(10)
})
