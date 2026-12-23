import { lines, strip, stripChars } from "./py"

// The settings pkg-guard.ts compares stand at the top of a file, or in one table of it. The mods API has no YAML or
// TOML parser, so these readers look for those keys and nothing else. A YAML form they do not follow, at a place where
// it could set such a key, is Unreadable: never "the key is not there".

/** A value of a file: a scalar, or how full a list or a mapping is. */
export type Value = string | number | boolean | null | { float: number } | { items: number }
export type Values = ReadonlyMap<string, Value>
export class Unreadable extends Error {}

export function readNpmrc(text: string): Values {
  const out = new Map<string, Value>()
  for (const raw of lines(text)) {
    const line = strip(raw)
    const at = line.indexOf("=")
    if (at === -1 || /^(?:#|;|\/\/)/.test(line)) continue
    out.set(strip(line.slice(0, at)).toLowerCase(), stripChars(stripChars(strip(line.slice(at + 1)), '"'), "'"))
  }
  return out
}

/** The mapping under `key` of a JSON file; empty when the file, or what is there, is something else. */
export function readJson(text: string, key: string): Values {
  let all: unknown
  try { all = JSON.parse(text) } catch { return new Map() }
  const isMapping = (v: unknown): v is Record<string, unknown> => v !== null && typeof v === "object" && !Array.isArray(v)
  const under = isMapping(all) ? all[key] : undefined
  if (!isMapping(under)) return new Map()
  return new Map(Object.entries(under).map(([k, v]) => [k, v !== null && typeof v === "object" ? { items: Object.keys(v).length } : v as Value]))
}

/** A plain word as YAML 1.1 reads it: yes and on are true, 7_200, 0x10 and 1:30 are numbers. */
function plain(word: string): Value {
  if (/^(?:yes|Yes|YES|true|True|TRUE|on|On|ON)$/.test(word)) return true
  if (/^(?:no|No|NO|false|False|FALSE|off|Off|OFF)$/.test(word)) return false
  if (/^(?:~|null|Null|NULL|)$/.test(word)) return null
  const sign = word.startsWith("-") ? -1 : 1
  const digits = word.replace(/^[-+]/, "").replaceAll("_", "")
  if (/^[-+]?0b[01_]+$/.test(word)) return sign * parseInt(digits.slice(2), 2)
  if (/^[-+]?0x[0-9a-fA-F_]+$/.test(word)) return sign * parseInt(digits.slice(2), 16)
  if (/^[-+]?0[0-7_]+$/.test(word)) return sign * parseInt(digits, 8)
  if (/^[-+]?(?:0|[1-9][0-9_]*)$/.test(word)) return sign * Number(digits)
  if (/^[-+]?[1-9][0-9_]*(?::[0-5]?[0-9])+$/.test(word)) return sign * digits.split(":").reduce((n, part) => n * 60 + Number(part), 0)
  if (/^[-+]?(?:[0-9][0-9_]*\.[0-9_]*|\.[0-9][0-9_]*)(?:[eE][-+][0-9]+)?$/.test(word)) return { float: sign * Number(digits) }
  return word
}

function scalar(raw: string): Value {
  const s = strip(raw)
  const quoted = /^(?:"([^"\\]*)"|'((?:[^']|'')*)')(?:\s+#.*)?$/.exec(s)
  if (quoted !== null) return quoted[1] ?? quoted[2]!.replaceAll("''", "'")
  const bare = strip(s.replace(/(?:^|\s)#.*$/, ""))
  if (/^(?:\{\s*\}|\[\s*\])$/.test(bare)) return { items: 0 }
  if (/^[{[]/.test(bare)) return { items: 1 }
  if (/^["'&*!|>%@`]/.test(bare)) throw new Unreadable("a value this guard does not follow")
  return plain(bare)
}

/** Those of `keys` that stand at the top of a YAML file. */
export function readYaml(text: string, keys: readonly string[]): Values {
  const out = new Map<string, Value>()
  // An escape inside a quoted key can spell any name.
  if (!keys.some(key => text.includes(key)) && !text.includes("\\")) return out
  const isBlank = (row: string): boolean => /^\s*(?:#.*)?$/.test(row)
  const depth = (row: string): number => /^ */.exec(row)![0].length
  const rows = text.replace(/^\ufeff/, "").split(/\r\n?|[\n\x85\u2028\u2029]/)
  let top = -1
  let started = false
  for (let r = 0; r < rows.length;) {
    const row = rows[r++]!
    if (isBlank(row) || (top === -1 && !started && row.startsWith("%"))) continue
    if (/^\.\.\.(?:\s|$)/.test(row)) break
    if (/^---(?:\s|$)/.test(row)) {
      if (started || top !== -1) return new Map() // a second document: no parser of these tools takes the file
      if (!isBlank(row.slice(3))) throw new Unreadable("a value on the --- line")
      started = true
      continue
    }
    if (top === -1) top = depth(row)
    if (depth(row) !== top) return new Map() // no valid YAML
    const line = row.slice(top)
    if (/^(?:-(?:\s|$)|\[)/.test(line)) return new Map() // a list
    if (/^(?:[{&*!]|\?(?:\s|$)|<<\s*:|"[^"]*\\)/.test(line)) throw new Unreadable("a key this guard does not follow")
    const m = /^(?:"([^"]*)"|'((?:[^']|'')*)'|(.*?))\s*:(?=\s|$)(.*)$/.exec(line)
    if (m === null) return new Map()
    const key = m[1] ?? m[2]?.replaceAll("''", "'") ?? m[3]!
    // Deeper lines belong to this key; a list may stand at the key's own depth.
    const under: string[] = []
    while (r < rows.length && (isBlank(rows[r]!) || depth(rows[r]!) > top || (isBlank(m[4]!) && /^-(?:\s|$)/.test(rows[r]!.slice(top))))) {
      if (!isBlank(rows[r]!)) under.push(strip(rows[r]!))
      r++
    }
    if (!keys.includes(key)) continue
    if (under.length === 0) out.set(key, scalar(m[4]!))
    else if (!isBlank(m[4]!)) throw new Unreadable("a value over several lines")
    else if (/^-(?:\s|$)/.test(under[0]!) || /^[^"'].*?:(?:\s|$)/.test(under[0]!)) out.set(key, { items: 1 })
    else if (under.length === 1) out.set(key, scalar(under[0]!))
    else throw new Unreadable("a value over several lines")
  }
  return out
}

const TOML_WORD = String.raw`(?:[A-Za-z0-9_-]+|"[^"\n]*"|'[^'\n]*')`
const TOML_KEY = String.raw`[ \t]*(${TOML_WORD}(?:[ \t]*\.[ \t]*${TOML_WORD})*)[ \t]*`
const DIGITS = String.raw`\d(?:_?\d)*`
const TOML_SCALAR = [
  String.raw`"(?:[^"\\\n]|\\.)*"|'[^'\n]*'`,
  String.raw`\d{4}-\d\d-\d\d(?:[Tt ]\d\d:\d\d:\d\d(?:\.\d+)?(?:[Zz]|[+-]\d\d:\d\d)?)?|\d\d:\d\d:\d\d(?:\.\d+)?`,
  String.raw`[+-]?(?:0x[\dA-Fa-f_]+|0o[0-7_]+|0b[01_]+|inf|nan|(?:${DIGITS}(?:\.(?:${DIGITS})?)?|\.${DIGITS})(?:[eE][+-]?${DIGITS})?)`,
  String.raw`[A-Za-z_$][\w$-]*`, // no TOML, but Bun reads `a = [install]` as a list with that text, and it is Bun that reads the file
].join("|")
/** A key, a scalar, a sign, or anything else. */
const TOML_PARTS = new RegExp(String.raw`${TOML_KEY}(?==)|(${TOML_SCALAR})(?=[\s,=\[\]{}]|$)|([,=\[\]{}])|\S`, "g")

/** Is this text one value and nothing more? */
function isTomlValue(text: string): boolean {
  let shape = ""
  for (const [, key, scalar, sign] of text.matchAll(TOML_PARTS)) {
    if (key === undefined && scalar === undefined && sign === undefined) return false
    shape += sign ?? (scalar === undefined ? "k" : "v")
  }
  // A list or a table of values is a value: from the inside out, until one is left.
  for (;;) {
    const less = shape.replace(/\[(?:v(?:,v)*,?)?\]|\{(?:k=v(?:,k=v)*,?)?\}/g, "v")
    if (less === shape) return shape === "v"
    shape = less
  }
}

/**
 * The value of `key` in `table` of a TOML file, spelled `[table]`, `table.key = ...` or `table = { key = ... }`.
 * A file with a line that is no TOML has no values at all, as for the program that reads it.
 */
export function tomlValue(text: string, table: string, key: string): Value | undefined {
  // From left to right, so a comment mark inside a string and a quote inside a comment stay what they are.
  const clean = text.replace(/"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:[^"\\\n]|\\.)*"|'[^'\n]*'|#[^\n]*/g, found => found[0] === "#" ? "" : /^(?:"""|''')/.test(found) ? '""' : found)
  const header = new RegExp(String.raw`^[ \t]*(\[\[?)${TOML_KEY}(\]\]?)[ \t]*$`)
  const entry = new RegExp(String.raw`^${TOML_KEY}=[ \t]*(\S.*)$`)
  const inline = new RegExp(String.raw`^\{(?:.*?,)?[ \t]*["']?${key}["']?[ \t]*=[ \t]*([^,}]*)`)
  const names = (path: string): string => (path.match(new RegExp(TOML_WORD, "g")) ?? []).map(part => part.replace(/^(["'])(.*)\1$/, "$2")).join("\0")
  const read = (value: string): Value => /^true[ \t]*$/.test(value) ? true : /^false[ \t]*$/.test(value) ? false : value
  const brackets = (value: string): number => [...value.replace(/"(?:[^"\\]|\\.)*"|'[^']*'/g, "")].reduce((n, c) => n + ("[{".includes(c) ? 1 : "]}".includes(c) ? -1 : 0), 0)
  const seen = new Set<string>()
  let at = ""
  let value = ""
  let open = 0 // brackets of a value that runs over several lines
  let broken = /[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/.test(text) // no control character may stand anywhere, but a tab and a line end
  let out: Value | undefined
  for (const line of clean.split(/\r?\n/)) {
    if (open > 0) {
      value += "\n" + line
      open += brackets(line)
    } else {
      if (/^[ \t]*$/.test(line)) continue
      const head = header.exec(line)
      if (head !== null && head[1]!.length === head[3]!.length) {
        const list = head[1] === "[["
        if (list) seen.clear() // each entry of a list of tables has the same keys again
        at = names(head[2]!) + (list ? "\0[]\0" : "\0")
        continue
      }
      const found = entry.exec(line)
      if (found === null) return undefined
      const name = at + names(found[1]!)
      if (seen.has(name)) broken = true // no key may stand twice
      seen.add(name)
      value = found[2]!
      open = brackets(value)
      const hit = name === `${table}\0${key}` ? value : name === table ? inline.exec(value)?.[1] : undefined
      if (hit !== undefined) {
        if (out !== undefined) return undefined
        out = read(hit)
      }
    }
    if (open <= 0 && !isTomlValue(value)) broken = true
  }
  // Bun reads a few files that are no TOML, so an unsafe value is told even when it stands in a broken one.
  return open > 0 || (broken && out !== false) ? undefined : out
}
