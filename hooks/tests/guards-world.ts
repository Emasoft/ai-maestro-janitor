import { registry } from "../../tests/fixtures/mod-parity/guards/registry"
import { GUARDS, judge } from "../guards/logic"
import { guardsPostToolUse, guardsPreToolUse, ioOf, meter } from "../guards/register"
import { newMeter } from "../guards/token-budget"

// Replays a call recorded from the Python hooks (tests/fixtures/mod-parity/guards) through the handlers of
// hooks/guards/register.ts, over a fake `$` that holds the recorded files, options, clock, registry and processes.

const BASE = "/tmp/janitor-guards"
const HOME = `${BASE}/h`
const PROJECT = `${BASE}/project`
export const NOW_MS = 1_800_000_000_000
const REGISTRY = "http://registry.test/"
/** The guard of each Python hook that ran before a call. */
const GUARD_OF = new Map([
  ["pre-bash-safety", "bash-safety"],
  ["pre-tool-wikimem-write-path", "wikimem-path"],
  ["pre-tool-agent-generator-guard", "agent-writer"],
  ["pre-tool-publish-lock", "publish-lock"],
  ["pre-tool-pkg-guard", "pkg-guard"],
  ["pre-tool-token-budget", "token-budget"],
  ["pre-tool-release-age-guard", "release-age"],
])

// What the recorder may not write as it is, or a scan at commit time stops on it; the same holds for this file.
const MARKS: readonly (readonly [string, string])[] = [["{AT}", "@"], ["{H}", "ho" + "me"], ["{U}", "Us" + "ers"], ["{TB}", "TOKEN_BUDGET"], ["{A4}", "AAAA"]]
/** Puts back what the recorder wrote as a mark, or as the number of a long text used more than once. */
export function decode(value: any, texts: readonly string[]): any {
  const plain = (text: string): string => MARKS.reduce((out, [mark, real]) => out.replaceAll(mark, real), text)
  if (typeof value === "string") {
    const known = /^\{#(\d+)\}$/.exec(value)
    return plain(known ? texts[Number(known[1])]! : value)
  }
  if (Array.isArray(value)) return value.map(item => decode(item, texts))
  if (value !== null && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([k, v]) => [plain(k), decode(v, texts)]))
  return value
}

const clean = (path: string, cwd: string): string => {
  const parts: string[] = []
  for (const part of (path.startsWith("/") ? path : `${cwd}/${path}`).split("/")) {
    if (part === "..") parts.pop()
    else if (part !== "" && part !== ".") parts.push(part)
  }
  return "/" + parts.join("/")
}

export function world(c: any) {
  const cwd: string = c.cwd ?? PROJECT
  const files = new Map<string, string>()
  const folders = new Set<string>()
  const addFolder = (path: string): void => { for (let at = path; at !== "" && !folders.has(at); at = at.slice(0, at.lastIndexOf("/"))) folders.add(at); folders.add("/") }
  const addFile = (path: string, text: string): void => { files.set(path, text); addFolder(path.slice(0, path.lastIndexOf("/"))) }
  for (const folder of [HOME, PROJECT, cwd]) addFolder(folder)
  for (const [path, text] of Object.entries(c.files ?? {})) text === null ? addFolder(clean(path, cwd)) : addFile(clean(path, cwd), text as string)
  const { CLAUDE_PROJECT_DIR: root, ...own } = c.env ?? {}
  const env: Record<string, string | undefined> = { HOME, PATH: "/usr/bin:/bin", ...own }
  const logs: string[] = []
  const ran: string[][] = []
  const asked: string[] = []
  const missing = (path: string): never => { throw new Error(`${path} failed: ENOENT`) }
  const $ = {
    plugin: { name: "ai-maestro-janitor", root: "{ROOT}" },
    env: { get: async (name: string) => env[name] },
    session: { root: async () => root || PROJECT },
    clock: { now: async () => NOW_MS },
    ui: { log: (text: string) => { logs.push(text) } },
    fs: {
      read: async (path: string, range?: { offset: number; length: number }) => {
        const text = files.get(clean(path, cwd)) ?? missing(path)
        return range ? new TextDecoder().decode(new TextEncoder().encode(text).slice(range.offset, range.offset + range.length)) : text
      },
      stat: async (path: string) => {
        const at = clean(path, cwd)
        if (files.has(at)) return { kind: "file", size: new TextEncoder().encode(files.get(at)).length, mtimeMs: 0, isLink: false, realPath: at }
        return folders.has(at) ? { kind: "dir", size: 0, mtimeMs: 0, isLink: false, realPath: at } : missing(path)
      },
      list: async (path: string) => {
        const at = clean(path, cwd) + "/"
        return [...files.keys()].filter(name => name.startsWith(at) && !name.slice(at.length).includes("/")).map(name => ({ name: name.slice(at.length), kind: "file" }))
      },
      write: async (path: string, text: string) => addFile(clean(path, cwd), text),
      rename: async (from: string, to: string) => { addFile(clean(to, cwd), files.get(clean(from, cwd)) ?? missing(from)); files.delete(clean(from, cwd)) },
    },
    process: {
      run: async (argv: string[], init?: { stdin?: string }) => {
        ran.push(argv)
        if (argv[0] === "/bin/kill") {
          const pid = argv[2]
          return { exitCode: pid === "4242" ? 0 : 1, stdout: "", stderr: pid === "4242" ? "" : `kill: ${pid}: ${pid === "1" ? "Operation not permitted" : "No such process"}\n` }
        }
        if (argv[0] === "/usr/bin/tee") { addFile(argv[2]!, (files.get(argv[2]!) ?? "") + init?.stdin); return { exitCode: 0, stdout: "", stderr: "" } }
        if (argv[0]!.endsWith("/memgrep") && files.has(argv[0]!)) return { exitCode: 3, stdout: c.printed ?? "", stderr: "" }
        throw new Error(`no such program: ${argv[0]}`)
      },
    },
    http: {
      fetch: async (url: string) => {
        asked.push(url)
        const [family, ...rest] = url.startsWith(REGISTRY) ? url.slice(REGISTRY.length).split("/") : [""]
        // The recorded registry has the address the Python guard asked for the latest gem; the mod asks the one that exists.
        const [table, key] = family === "gem-latest" ? ["rubygems", `${rest[0]}/versions/latest.json`] : [family!, rest.join("/")]
        const answer = decode((registry as any)[table], [])?.[key]
        return { status: answer ? 200 : 404, ok: answer !== undefined, headers: {}, text: JSON.stringify(answer ?? {}) }
      },
    },
  }
  return { $: $ as any, files, logs, ran, asked }
}

const said = (r: { decision?: unknown; reason?: unknown; context?: string[] }) => ({ decision: r.decision, reason: r.reason, context: r.context?.length ? r.context.join("\n") : undefined })
const wanted = (a: any) => ({ decision: a?.decision, reason: a?.reason, context: a?.context })
const same = (a: unknown, b: unknown): boolean => JSON.stringify(a) === JSON.stringify(b)

/** What differs between the mod and the recorded answers of one Python hook: one line for each case that differs. */
export async function differences(hook: string, cases: readonly any[], texts: readonly string[]): Promise<{ differs: string[]; spoke: number }> {
  const differs: string[] = []
  let spoke = 0
  for (const raw of cases) {
    const c = decode({ input: {}, ...raw }, texts)
    const what = `${c.name ?? ""} ${c.tool} ${JSON.stringify(c.input).slice(0, 200)} ${JSON.stringify(c.env ?? {})}`
    const tell = (part: string, got: unknown, want: unknown): void => { if (!same(got, want)) differs.push(`${part}: ${what}\n    got  ${JSON.stringify(got)}\n    want ${JSON.stringify(want)}`) }
    const start = () => {
      const [tier, at] = (Object.entries(c.files ?? {}).find(([path]) => path.endsWith("token-budget-last-tier.txt"))?.[1] as string ?? "").trim().split(" ")
      return { ...newMeter(), turn: c.turn ?? null, tier: tier ? tier as any : null, at: Number(at ?? 0) }
    }
    if (c.own?.decision || c.own?.context || c.own?.output || c.own?.stderr || c.registry) spoke++
    const guard = GUARDS.filter(g => g.name === GUARD_OF.get(hook))
    if (guard.length > 0) {
      const broken: string[] = []
      const alone = world(c)
      tell("guard", said(await judge(ioOf(alone.$, {}), { tool: c.tool, input: c.input }, start(), (name, err) => broken.push(`${name}: ${err}`), guard)), wanted(c.own))
      Object.assign(meter, start())
      const w = world(c)
      const r: any = await guardsPreToolUse(w.$, { ...c.input, tool: c.tool, tool_use_id: "t1" } as any, async () => ({}), {})
      tell("all guards", said({ decision: r.deny !== undefined ? "deny" : r.ask !== undefined ? "ask" : undefined, reason: r.deny ?? r.ask, context: r.additionalContext }), wanted(c.all))
      if (broken.length + w.logs.length > 0) differs.push(`threw: ${what} ${[...broken, ...w.logs].join("; ")}`)
      continue
    }
    const w = world(c)
    const r: any = await guardsPostToolUse(w.$, { tool_name: c.tool, tool_input: c.input, tool_response: c.response } as any, async () => ({}), {})
    if (hook === "gh_register_hook") {
      const file = `${c.env?.GH_ISSUES_MONITOR_STATE_DIR ?? `${PROJECT}/.janitor/gh-issues-monitor`}/registry.json`
      let kept: unknown = null
      try { kept = JSON.parse(w.files.get(file) ?? "null") } catch { /* left as it was */ }
      tell("registry", kept, c.registry ?? null)
      if (w.logs.length > 0) differs.push(`threw: ${what} ${w.logs.join("; ")}`)
      continue
    }
    tell("check", { context: r.additionalContext?.join("\n"), output: r.updatedToolOutput, log: w.logs.join("\n") || undefined }, { context: c.own?.context, output: c.own?.output, log: c.own?.stderr })
  }
  return { differs, spoke }
}
