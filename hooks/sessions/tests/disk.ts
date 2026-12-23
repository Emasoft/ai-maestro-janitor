// A disk in memory that answers $.fs in a test, with the rules the module relies on: a version that moves with every
// write, a write that only lands at a version, a rename that replaces in one step, links that lead somewhere.

type Node = { kind: "dir" } | { kind: "link"; to: string } | { kind: "file"; data: Uint8Array; version: number; mtimeMs: number }
export type Tree = { files: Record<string, string>; dirs: string[]; links: Record<string, string> }

const encode = (text: string): Uint8Array => new TextEncoder().encode(text)
const decode = (data: Uint8Array): string => new TextDecoder().decode(data)
const parent = (path: string): string => path.slice(0, path.lastIndexOf("/")) || "/"
/** The path with every ".." taken, as the engine hands it on. */
export const absolute = (path: string): string => (/\/[^/]+\/\.\.(?=\/|$)/.test(path) ? absolute(path.replace(/\/[^/]+\/\.\.(?=\/|$)/, "")) : path || "/")

export class Disk {
  nodes = new Map<string, Node>()
  /** Every change in order, as `write <path>`, `write? <path>` (at a version), `rename <path>` and `remove <path>`. */
  changes: string[] = []
  /** How many calls were answered. */
  calls = 0
  /** Called before a call is answered; a returned text refuses the call. */
  refuse: (call: string, path: string) => string | null = () => null
  /** The time a write leaves on a file. */
  now: () => number = () => 0
  private clock = 1

  constructor(tree: Tree) {
    for (const dir of tree.dirs) this.mkdir(dir)
    for (const [path, text] of Object.entries(tree.files)) this.put(path, encode(text))
    for (const [path, to] of Object.entries(tree.links)) {
      this.mkdir(parent(path))
      this.nodes.set(path, { kind: "link", to })
    }
  }

  mkdir(dir: string): void {
    for (let at = dir; at !== "/" && !this.nodes.has(at); at = parent(at)) this.nodes.set(at, { kind: "dir" })
  }

  put(path: string, data: Uint8Array | string, mtimeMs = this.now()): void {
    this.mkdir(parent(path))
    this.nodes.set(path, { kind: "file", data: typeof data === "string" ? encode(data) : data, version: (this.clock += 1), mtimeMs })
  }

  text(path: string): string | null {
    const node = this.nodes.get(path)
    return node?.kind === "file" ? decode(node.data) : null
  }

  texts(): Record<string, string> {
    return Object.fromEntries([...this.nodes].flatMap(([path, node]) => (node.kind === "file" ? [[path, decode(node.data)]] : [])))
  }

  private follow(path: string): string {
    const node = this.nodes.get(path)
    return node?.kind === "link" ? this.follow(node.to) : path
  }

  private file(path: string): { data: Uint8Array; version: number } | null {
    const node = this.nodes.get(this.follow(path))
    return node?.kind === "file" ? node : null
  }

  answer(on: any): void {
    const call = (name: string, run: (e: any) => unknown): void => {
      on(`fs.${name}`, (_$: unknown, given: any) => {
        this.calls += 1
        const e = { ...given, ...(typeof given.path === "string" ? { path: absolute(given.path) } : {}) }
        const reason = this.refuse(name, e.path ?? e.to)
        if (reason !== null) return { deny: reason }
        try {
          return { value: run(e) }
        } catch (err) {
          return { deny: `failed: ${(err as Error).message}` }
        }
      })
    }
    const missing = (): never => {
      throw new Error("ENOENT")
    }
    call("read", e => {
      const { data } = this.file(e.path) ?? missing()
      const from = e.offset ?? 0
      const part = data.subarray(from, e.length === undefined ? undefined : from + e.length)
      return e.as === "bytes" ? { base64: btoa(String.fromCharCode(...part)) } : decode(part)
    })
    call("write", e => {
      const old = this.file(e.path)
      if (e.ifVersion === undefined) {
        this.changes.push(`write ${e.path}`)
        this.put(e.path, e.text)
        return undefined
      }
      if ((old?.version ?? 0) !== e.ifVersion) return { isSet: false, version: old?.version ?? 0 }
      this.changes.push(`write? ${e.path}`)
      this.put(e.path, e.text)
      return { isSet: true, version: this.clock }
    })
    call("rename", e => {
      const { data } = this.file(e.from) ?? missing()
      this.changes.push(`rename ${e.to}`)
      this.nodes.delete(e.from)
      this.put(e.to, data)
      return undefined
    })
    call("remove", e => {
      if (!this.nodes.has(e.path)) missing()
      this.changes.push(`remove ${e.path}`)
      this.nodes.delete(e.path)
      return undefined
    })
    call("exists", e => this.nodes.has(e.path))
    call("stat", e => {
      const real = this.follow(e.path)
      const own = this.nodes.get(e.path) ?? missing()
      const node = this.nodes.get(real)
      return {
        kind: node?.kind === "file" || node?.kind === "dir" ? node.kind : "other",
        size: node?.kind === "file" ? node.data.length : 0,
        mtimeMs: node?.kind === "file" ? node.mtimeMs : 0,
        isLink: own.kind === "link",
        version: node?.kind === "file" ? node.version : 1,
        ...(e.resolve === true && node !== undefined ? { realPath: real } : {}),
      }
    })
    call("list", e => {
      if (this.nodes.get(e.path)?.kind !== "dir") missing()
      return [...this.nodes].filter(([path]) => path !== "/" && parent(path) === e.path).map(([path, node]) => ({
        name: path.slice(e.path.length + 1),
        kind: node.kind === "link" ? "other" : node.kind,
        size: node.kind === "file" ? node.data.length : 0,
        mtimeMs: node?.kind === "file" ? node.mtimeMs : 0,
        isLink: node.kind === "link",
      }))
    })
  }
}
