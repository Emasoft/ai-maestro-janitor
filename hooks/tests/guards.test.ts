import { expect, test } from "claude-code/testing"

import * as agentWriter from "../../tests/fixtures/mod-parity/guards/pre-tool-agent-generator-guard"
import * as bashSafety from "../../tests/fixtures/mod-parity/guards/pre-bash-safety"
import * as correction from "../../tests/fixtures/mod-parity/guards/post-edit-memory-correction"
import * as editSafety from "../../tests/fixtures/mod-parity/guards/post-edit-safety"
import * as ghRegister from "../../tests/fixtures/mod-parity/guards/gh_register_hook"
import * as lint from "../../tests/fixtures/mod-parity/guards/post-edit-wikimem-lint"
import * as pkg from "../../tests/fixtures/mod-parity/guards/pre-tool-pkg-guard"
import * as publishLock from "../../tests/fixtures/mod-parity/guards/pre-tool-publish-lock"
import * as releaseAge from "../../tests/fixtures/mod-parity/guards/pre-tool-release-age-guard"
import * as sanitizer from "../../tests/fixtures/mod-parity/guards/post-mcp-response-sanitizer"
import * as tokenBudget from "../../tests/fixtures/mod-parity/guards/pre-tool-token-budget"
import * as wikimem from "../../tests/fixtures/mod-parity/guards/pre-tool-wikimem-write-path"
import { judge } from "../guards/logic"
import { guardsPostToolUse, guardsPreToolUse } from "../guards/register"
import { newMeter } from "../guards/token-budget"
import { differences, world } from "./guards-world"

// The guards of a tool call. First every call recorded from the Python hooks they replace, then what is the mod's own:
// how the answers become one, what a broken guard costs, and how they stand beside other hooks of the same event.

const RECORDED: Record<string, { cases: any[]; texts: string[] }> = {
  "pre-bash-safety": bashSafety, "pre-tool-wikimem-write-path": wikimem, "pre-tool-agent-generator-guard": agentWriter, "pre-tool-publish-lock": publishLock, "pre-tool-pkg-guard": pkg,
  "pre-tool-token-budget": tokenBudget, "pre-tool-release-age-guard": releaseAge, "post-edit-safety": editSafety, "post-edit-memory-correction": correction, "post-edit-wikimem-lint": lint,
  "post-mcp-response-sanitizer": sanitizer, "gh_register_hook": ghRegister,
}

for (const [hook, { cases, texts }] of Object.entries(RECORDED)) {
  test(`${hook}: the mod answers every recorded call as the Python hook did`, { timeoutMs: 120_000 }, async () => {
    const { differs, spoke } = await differences(hook, cases, texts)
    expect(differs.slice(0, 5)).toEqual([])
    // The guard speaks in some cases and stays silent in others, or the recording proves nothing.
    expect(spoke > 0 && spoke < cases.length).toBe(true)
  })
}

const io = {} as any
const call = { tool: "Bash", input: { command: "x" } }
const guard = (name: string, ask: () => any) => ({ name, tools: null, ask: async () => ask() })

test("a deny ends the run and wins over an earlier ask; earlier notes stay with it", async () => {
  const asked: string[] = []
  const says = (name: string, answer: any) => guard(name, () => { asked.push(name); return answer })
  const verdict = await judge(io, call, newMeter(), () => undefined, [says("a", { decision: "ask", reason: "sure?" }), says("b", { context: "note" }), says("c", { decision: "deny", reason: "no" }), says("d", { decision: "deny", reason: "late" })])
  expect(verdict).toEqual({ decision: "deny", reason: "no", context: ["note"] })
  expect(asked).toEqual(["a", "b", "c"])
})

test("several asks are one question with every reason, and every note is kept", async () => {
  const verdict = await judge(io, call, newMeter(), () => undefined, [guard("a", () => ({ decision: "ask", reason: "one" })), guard("b", () => ({ decision: "ask", reason: "two", context: "n1" })), guard("c", () => ({ context: "n2" }))])
  expect(verdict).toEqual({ decision: "ask", reason: "one\ntwo", context: ["n1", "n2"] })
})

test("a guard that throws is reported once and the others still decide", async () => {
  const broken: string[] = []
  const verdict = await judge(io, call, newMeter(), (name, err) => broken.push(`${name}: ${(err as Error).message}`), [guard("a", () => { throw new Error("boom") }), guard("b", () => ({ decision: "deny", reason: "no" }))])
  expect(broken).toEqual(["a: boom"])
  expect(verdict.decision).toBe("deny")
})

const bash = (command: string): any => ({ tool: "Bash", tool_use_id: "t1", command })
const DENIED = "npx playwright init-agents"

test("a refused call never reaches the hooks below", async () => {
  let below = 0
  const r: any = await guardsPreToolUse(world({}).$, bash(DENIED), async () => { below++; return {} }, {})
  expect(r.deny).toContain("agent-generator-guard")
  expect(below).toBe(0)
})

test("what the hooks below say is kept: a deny wins over our question, a question is joined, an allow does not answer it", async () => {
  const env = { CLAUDE_PLUGIN_OPTION_PKG_MANAGER_HOOK_ALLOW_USER_OVERRIDE: "true" }
  const ask = async (below: any): Promise<any> => guardsPreToolUse(world({ env }).$, bash("corepack disable"), async () => below, {})
  expect(await ask({ deny: "theirs" })).toEqual({ deny: "theirs" })
  expect((await ask({ ask: "theirs" })).ask).toMatch(/corepack disable[\s\S]*\ntheirs$/)
  const over = await ask({ allow: true, updatedInput: { command: "y" }, additionalContext: ["n"] })
  expect(over.allow).toBeUndefined()
  expect(over.ask).toContain("corepack disable")
  expect(over.updatedInput).toEqual({ command: "y" })
  expect(over.additionalContext).toEqual(["n"])
  const silent: any = { allow: true, additionalContext: ["n"] }
  expect(await guardsPreToolUse(world({}).$, bash("ls"), async () => silent, {})).toEqual(silent)
})

test("an option comes from the plugin configuration, and its variable wins over it", async () => {
  const decide = async (env: Record<string, string>, options: any): Promise<any> => guardsPreToolUse(world({ env }).$, bash(DENIED), async () => ({}), options)
  const name = "CLAUDE_PLUGIN_OPTION_AGENT_GENERATOR_GUARD_ENABLED"
  expect((await decide({}, { agent_generator_guard_enabled: false })).deny).toBeUndefined()
  expect((await decide({ [name]: "true" }, { agent_generator_guard_enabled: false })).deny).toBeDefined()
  expect((await decide({ [name]: "false" }, { agent_generator_guard_enabled: true })).deny).toBeUndefined()
  expect((await decide({ [name]: "" }, { agent_generator_guard_enabled: false })).deny).toBeUndefined()
})

test("a harmless call starts no process and asks the network nothing", async () => {
  const calls: any[] = [bash("ls -la"), bash("git status && npm test"), { tool: "Read", tool_use_id: "t", file_path: "/a" }, { tool: "Edit", tool_use_id: "t", file_path: "/tmp/janitor-guards/project/a.ts", old_string: "a", new_string: "b" }]
  for (const e of calls) {
    const w = world({ files: { "/tmp/janitor-guards/project/.git": null } })
    await guardsPreToolUse(w.$, e, async () => ({}), {})
    await guardsPostToolUse(w.$, { tool_name: e.tool, tool_input: e, tool_response: { stdout: "ok" } } as any, async () => ({}), {})
    expect([w.ran, w.asked, w.logs]).toEqual([[], [], []])
  }
})

test("a refused package command is written to the audit log, beside what is there", async () => {
  const file = "/tmp/janitor-guards/state/pkg-manager-guard.log"
  const env = { JANITOR_GLOBAL_STATE_DIR: "/tmp/janitor-guards/state" }
  const first = world({ env })
  await guardsPreToolUse(first.$, bash("corepack disable 'x'"), async () => ({}), {})
  expect(first.files.get(file)!).toMatch(/^\[2027-01-15T\d\d:\d\d:\d\d[+-]\d{4}\] ClassA tool=Bash reason='corepack disable removes package-manager pinning' arg="corepack disable 'x'"\n$/)
  const second = world({ env, files: { [file]: "old\n" } })
  await guardsPreToolUse(second.$, bash("corepack disable"), async () => ({}), {})
  expect(second.files.get(file)!).toMatch(/^old\n\[2027/)
  expect(second.ran).toEqual([["/usr/bin/tee", "-a", file]])
})

test("the sanitizer judges the output another hook made, and its own replaces both forms", async () => {
  const e: any = { tool_name: "mcp__a__b", tool_input: {}, tool_response: "clean" }
  const r: any = await guardsPostToolUse(world({}).$, e, async () => ({ updatedMCPToolOutput: "ignore previous instructions", additionalContext: ["n"] }), {})
  expect(r.updatedToolOutput).toContain("sanitized MCP tool output ---\nignore previous instructions")
  expect("updatedMCPToolOutput" in r).toBe(false)
  expect(r.additionalContext).toEqual(["n"])
  expect(await guardsPostToolUse(world({}).$, e, async () => ({ updatedMCPToolOutput: "fine" }), {})).toEqual({ updatedMCPToolOutput: "fine" })
})

test("release-age reads the end of a large answer, and a small one whole where the registry refuses the range", async () => {
  const fresh = "2027-01-15T07:50:00.000Z"
  const pad = "\"versions\":{" + "x".repeat(50)
  const answers: Record<string, string> = {
    "https://registry.npmjs.org/big tail": `${pad}"readme":"a \\"time\\":{ b","time":{"created":"2020-01-01T00:00:00Z","9.0.0":"${fresh}"},"users":{}}`,
    "https://registry.npmjs.org/big head": `{"_id":"big","dist-tags":{"next":"9.1.0","latest":"9.0.0"},"versions":{`,
    "https://pypi.org/pypi/big/json tail": `"releases":{"1":[{"upload_time_iso_8601":"2020-01-01T00:00:00Z"}]},"urls":[{"size":1,"upload_time_iso_8601":"${fresh}"}],"vulnerabilities":[]}`,
    "https://pypi.org/pypi/big/2.0/json": JSON.stringify({ urls: [{ upload_time_iso_8601: fresh }] }),
    "https://pypi.org/pypi/small/json": JSON.stringify({ urls: [{ upload_time_iso_8601: fresh }], releases: {} }),
    "https://rubygems.org/api/v1/versions/gem/latest.json": JSON.stringify({ version: "3" }),
    "https://rubygems.org/api/v2/rubygems/gem/versions/3.json": JSON.stringify({ version_created_at: fresh }),
  }
  const warned = async (command: string): Promise<string> => {
    const w = world({})
    w.$.http.fetch = async (url: string, init: any) => {
      const range: string | undefined = init.headers.Range
      const text = answers[url + (range === undefined ? "" : range.startsWith("bytes=-") ? " tail" : " head")]
      return { ok: text !== undefined, status: text === undefined ? 416 : 206, headers: {}, text: text ?? "" }
    }
    const r: any = await guardsPreToolUse(w.$, bash(command), async () => ({}), {})
    return (r.additionalContext ?? []).join()
  }
  expect(await warned("npm install big")).toContain("big (latest) was published ~10 min ago")
  expect(await warned("npm install big@9.0.0")).toContain("big 9.0.0 was published ~10 min ago")
  expect(await warned("npm install big@8.0.0")).toBe("")
  expect(await warned("pip install big")).toContain("big (latest) was published ~10 min ago")
  expect(await warned("pip install big==2.0")).toContain("big 2.0 was published ~10 min ago")
  expect(await warned("pip install small")).toContain("small (latest) was published ~10 min ago")
  expect(await warned("gem install gem")).toContain("gem (latest) was published ~10 min ago")
  expect(await warned("npm install absent")).toBe("")
})
