// The machine under the turns mod in its tests (TRDD-HYHUEHDK): files in memory, a fixed clock, the environment of
// a recorded case, and the answers git and memgrep gave when the case was recorded. A call no case prepared for
// is written down in `surprises`, so a test cannot pass because a stub said nothing.
import { mock } from "claude-code/testing"

export type Row = { dir?: boolean; link?: string; text?: string; base64?: string; mtimeMs?: number; x?: boolean }
export type Answer = { args: string[]; exitCode: number; stdout: string }
export type Run = {
  now: number
  payload: Record<string, unknown>
  change: Record<string, Row | null>
  git: Answer[]
  memgrep: { argv: string[]; stdin: string; stdout: string }[]
  answer: { block?: string; shown?: string; context?: string[]; title?: string }
  written: Record<string, string | null>
  started: string[][]
  worker?: string
}
export type Case = { event: string; name: string; env: Record<string, string>; project: string; runs: Run[] }

type File = Row & { version: number }

// Programs of the recording machine that stand outside the sandbox.
const PROGRAMS = new Set(["/usr/bin/git", "/opt/homebrew/bin/uv", "/private/tmp/turns-rec/bin/memgrep"])
const missing = (what: string) => ({ deny: `${what} failed: ENOENT` })

export class World {
  files = new Map<string, File>()
  git: Answer[] = []
  memgrep: Run["memgrep"] = []
  env: Record<string, string> = {}
  project = ""
  /** Transcript lines and debug lines of $.ui.log. */
  shown: string[] = []
  debug: string[] = []
  started: { argv: string[]; log: string }[] = []
  processes: string[][] = []
  surprises: string[] = []
  /** Writes straight onto a file another program may be reading: only the private store may do that, once per name. */
  direct: string[] = []
  /** Paths whose next write or rename is refused. */
  refuse: (op: string, path: string) => boolean = () => false
  hookEnvFails = false
  private serial = 0

  put(path: string, row: Row): void {
    this.files.set(path, { mtimeMs: 0, ...row, version: ++this.serial })
    // A file brings its folders.
    for (let cut = path.lastIndexOf("/"); cut > 0; cut = path.lastIndexOf("/", cut - 1)) {
      const folder = path.slice(0, cut)
      if (!this.files.has(folder)) this.files.set(folder, { dir: true, version: ++this.serial })
    }
  }

  apply(change: Record<string, Row | null>): void {
    for (const [path, row] of Object.entries(change)) {
      if (row === null) this.files.delete(path)
      else this.put(path, row)
    }
  }

  /** The row a path leads to, links followed. */
  at(path: string): File | undefined {
    const row = this.files.get(path)
    return row?.link === undefined ? row : this.files.get(row.link)
  }

  texts(): Map<string, string> {
    return new Map([...this.files].filter(([, row]) => row.dir !== true && row.link === undefined).map(([path, row]) => [path, row.text ?? row.base64 ?? ""]))
  }

  private bytes = (text: string): Uint8Array => new TextEncoder().encode(text)

  private run(argv: string[], init: { stdin?: string }): { exitCode: number; stdout: string } | null {
    const [program, second, script] = argv
    if (program === "/usr/bin/env" && second === "/usr/bin/git") {
      const known = this.git.find(answer => JSON.stringify(answer.args) === JSON.stringify(argv.slice(2)))
      return known ?? null
    }
    if (program === "/bin/sh" && script?.includes('[ -x "$f" ]')) {
      return { exitCode: 0, stdout: argv.slice(4).map(path => (this.files.get(path)?.x === true ? "1\n" : "0\n")).join("") }
    }
    if (program === "/bin/sh" && script?.includes("nohup")) {
      this.started.push({ log: argv[3] ?? "", argv: argv.slice(4) })
      return { exitCode: 0, stdout: "" }
    }
    const search = this.memgrep.find(row => JSON.stringify(row.argv) === JSON.stringify(argv) && row.stdin === init.stdin)
    return search === undefined ? null : { exitCode: 0, stdout: search.stdout }
  }

  stub(on: any, now: number) {
    const clock = mock.clock(on, { now })
    on("env.get", ($: any, e: any) => ({ value: e.name === "PATH" ? "/opt/homebrew/bin:/usr/bin:/bin" : this.env[e.name] }))
    on("process.hookEnv", () => (this.hookEnvFails ? { deny: "no data folder" } : {
      value: { CLAUDE_PROJECT_DIR: this.project, ...(this.env.CLAUDE_PLUGIN_DATA === undefined ? {} : { CLAUDE_PLUGIN_DATA: this.env.CLAUDE_PLUGIN_DATA }) },
    }))
    on("process.run", ($: any, e: any) => {
      this.processes.push([...e.argv])
      const result = this.run([...e.argv], e.init ?? {})
      if (result === null) {
        this.surprises.push(`process.run ${JSON.stringify(e.argv)}`)
        return { deny: "no answer recorded" }
      }
      return { value: { exitCode: result.exitCode, stdout: result.stdout, stderr: "", isStdoutTruncated: false, isStderrTruncated: false } }
    })
    on("ui.log", ($: any, e: any) => {
      ;(e.to === "debug" ? this.debug : this.shown).push(e.text)
      return { value: undefined }
    })
    on("fs.exists", ($: any, e: any) => ({ value: PROGRAMS.has(e.path) || this.at(e.path) !== undefined }))
    on("fs.stat", ($: any, e: any) => {
      const own = this.files.get(e.path)
      const row = this.at(e.path)
      if (own === undefined || row === undefined) return missing("fs.stat")
      const size = row.dir === true ? 0 : this.bytes(row.text ?? "").length
      return { value: { kind: row.dir === true ? "dir" : "file", size, mtimeMs: row.mtimeMs ?? 0, isLink: own.link !== undefined, version: own.version, ...(e.resolve === true ? { realPath: own.link ?? e.path } : {}) } }
    })
    on("fs.list", ($: any, e: any) => {
      if (this.at(e.path)?.dir !== true) return missing("fs.list")
      const inside = [...this.files].filter(([path]) => path.startsWith(`${e.path}/`) && !path.slice(e.path.length + 1).includes("/"))
      return { value: inside.map(([path, row]) => ({
        name: path.slice(e.path.length + 1),
        kind: row.link !== undefined ? "other" : row.dir === true ? "dir" : "file",
        size: this.bytes(row.text ?? "").length,
        mtimeMs: row.link !== undefined || row.dir === true ? 0 : (row.mtimeMs ?? 0),
        isLink: row.link !== undefined,
      })) }
    })
    on("fs.read", ($: any, e: any) => {
      const row = this.at(e.path)
      if (row === undefined || row.dir === true || this.refuse("read", e.path)) return missing("fs.read")
      if (e.offset === undefined && e.length === undefined) return { value: row.text ?? "" }
      const from = e.offset ?? 0
      return { value: new TextDecoder().decode(this.bytes(row.text ?? "").slice(from, e.length === undefined ? undefined : from + e.length)) }
    })
    on("fs.write", ($: any, e: any) => {
      if (this.refuse("write", e.path)) return { deny: "fs.write failed: EACCES" }
      if (!/\.tmp\.[^/]*$|\.modlock$|\/user-mem\/[^/]*$/.test(e.path)) this.direct.push(e.path)
      const version = this.files.get(e.path)?.version ?? 0
      if (e.ifVersion !== undefined && e.ifVersion !== version) return { value: { isSet: false, version } }
      this.put(e.path, { text: e.text, mtimeMs: clock.now() })
      return { value: e.ifVersion === undefined ? undefined : { isSet: true, version: this.files.get(e.path)?.version } }
    })
    on("fs.remove", ($: any, e: any) => {
      if (!this.files.has(e.path) || this.refuse("remove", e.path)) return missing("fs.remove")
      this.files.delete(e.path)
      return { value: undefined }
    })
    on("fs.rename", ($: any, e: any) => {
      const row = this.files.get(e.from)
      if (row === undefined || this.refuse("rename", e.to)) return missing("fs.rename")
      this.files.delete(e.from)
      this.put(e.to, row)
      return { value: undefined }
    })
    return clock
  }
}
