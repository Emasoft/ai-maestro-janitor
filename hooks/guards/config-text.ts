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

export const YAML_LINE_END = /\r\n?|[\n\x85\u2028\u2029]/
/** Without the blanks of YAML around it. Any other space, such as a no-break space, belongs to the value. */
const trim = (text: string): string => text.replace(/^[ \t]+|[ \t]+$/g, "")

function scalar(raw: string): Value {
  const s = trim(raw)
  const quoted = /^(?:"([^"\\]*)"|'((?:[^']|'')*)')(?:[ \t]+#.*)?$/.exec(s)
  if (quoted !== null) return quoted[1] ?? quoted[2]!.replaceAll("''", "'")
  const bare = trim(s.replace(/(?:^|[ \t])#.*$/, ""))
  if (/^(?:\{[ \t]*\}|\[[ \t]*\])$/.test(bare)) return { items: 0 }
  if (/^[{[]/.test(bare)) return { items: 1 }
  if (/^["'&*!|>%@`]/.test(bare)) throw new Unreadable("a value this guard does not follow")
  return plain(bare)
}

/** Does this text name one of the keys, or have a quoted key with an escape in it, which can spell any name? */
export const mayName = (text: string, keys: readonly string[]): boolean => keys.some(key => text.includes(key)) || /"[^"\n]*\\[^"\n]*"[ \t]*:/.test(text)

/**
 * Those of `keys` that stand at the top of a YAML file. A row that is no key at that depth is passed over, and `followed` is
 * false then: the row may belong to a text over several lines, or the file is broken or no mapping.
 */
export function readYaml(text: string, keys: readonly string[]): { values: Map<string, Value>; followed: boolean } {
  const out = new Map<string, Value>()
  let followed = true
  if (!mayName(text, keys)) return { values: out, followed }
  const isBlank = (row: string): boolean => /^[ \t]*(?:#.*)?$/.test(row)
  const depth = (row: string): number => /^ */.exec(row)![0].length
  const rows = text.replace(/^\ufeff/, "").split(YAML_LINE_END)
  let top = -1
  let started = false
  for (let r = 0; r < rows.length;) {
    const row = rows[r++]!
    if (isBlank(row) || (top === -1 && !started && row.startsWith("%"))) continue
    if (/^\.\.\.(?:[ \t]|$)/.test(row)) break
    if (/^---(?:[ \t]|$)/.test(row)) {
      if (started || top !== -1) return { values: new Map(), followed: true } // a second document: no parser of these tools takes the file
      if (!isBlank(row.slice(3))) throw new Unreadable("a value on the --- line")
      started = true
      continue
    }
    if (top === -1) top = depth(row)
    if (depth(row) !== top || /^(?:-(?:[ \t]|$)|\[)/.test(row.slice(top))) { followed = false; continue }
    const line = row.slice(top)
    if (/^(?:[{&*!]|\?(?:[ \t]|$)|<<[ \t]*:|"[^"]*\\)/.test(line)) throw new Unreadable("a key this guard does not follow")
    const m = /^(?:"([^"]*)"|'((?:[^']|'')*)'|(.*?))[ \t]*:(?=[ \t]|$)(.*)$/.exec(line)
    if (m === null) { followed = false; continue }
    const key = m[1] ?? m[2]?.replaceAll("''", "'") ?? m[3]!
    // Deeper lines belong to this key; a list may stand at the key's own depth.
    const under: string[] = []
    while (r < rows.length && (isBlank(rows[r]!) || depth(rows[r]!) > top || (isBlank(m[4]!) && /^-(?:\s|$)/.test(rows[r]!.slice(top))))) {
      if (!isBlank(rows[r]!)) under.push(trim(rows[r]!))
      r++
    }
    if (!keys.includes(key)) continue
    if (under.length === 0) out.set(key, scalar(m[4]!))
    else if (!isBlank(m[4]!)) throw new Unreadable("a value over several lines")
    else if (/^-(?:[ \t]|$)/.test(under[0]!) || /^[^"'].*?:(?:[ \t]|$)/.test(under[0]!)) out.set(key, { items: 1 })
    else if (under.length === 1) out.set(key, scalar(under[0]!))
    else throw new Unreadable("a value over several lines")
  }
  return { values: out, followed }
}

/** No character that YAML allows in a file. */
const NOT_PRINTABLE = /[^\t\n\r\x20-\x7e\x85\xa0-\ud7ff\ue000-\ufffd\u{10000}-\u{10ffff}]/u
const QUOTED = String.raw`"[^"\\]*"|'(?:[^']|'')*'`
/** Text without quotes: no sign of YAML at its start, and in it neither a colon before a space nor a # after one. */
const PLAIN = String.raw`(?:[^\s\-?:,[\]{}#&*!|>'"%@\x60=]|[-?:](?=[^\s\-]))(?:[^\s:]|:(?=\S)| +(?=[^\s#:]))*`
const ITEM = String.raw`(?:${QUOTED}|[^\s\-?:,[\]{}#&*!|>'"%@\x60=][^\s?:,[\]{}#]*)`
/** A key and what follows it. A merge key and the end of a document are none, and a key ends within 1024 characters. */
const ENTRY = new RegExp(String.raw`^(?!<<|\.\.\. |.{1000})(?:${QUOTED}|${PLAIN}) *:(?: +(.*))?$`)
const ONE_LINE = new RegExp(String.raw`^(?:${QUOTED}|\{ *\}|\[ *(?:${ITEM}(?: *, *${ITEM})* *,? *)?\]|${PLAIN})(?: +#.*)? *$`)

/**
 * Is this text shown to be one sound YAML mapping? Known are nested mappings and lists, values of one line and block texts;
 * whatever else stands in it, sound or not, is a no.
 */
export function isSoundYaml(text: string): boolean {
  if (NOT_PRINTABLE.test(text)) return false
  const rows = text.replace(/^\ufeff/, "").split(YAML_LINE_END)
  const blank = (row: string): boolean => /^ *(?:#.*)?$/.test(row)
  let r = 0
  /** The depth of the next row that holds something; -1 at the end. */
  const next = (): number => { while (r < rows.length && blank(rows[r]!)) r++; return r < rows.length ? /^ */.exec(rows[r]!)![0].length : -1 }
  const dash = (depth: number): boolean => /^-(?: |$)/.test(rows[r]!.slice(depth))
  /** What stands behind a key or a dash at `depth`, and the rows that belong to it. */
  const value = (rest: string, depth: number, afterKey: boolean): boolean => {
    r++
    if (/^(?:#.*)?$/.test(rest)) {
      const under = next()
      return under > depth ? block(under) : under !== depth || !afterKey || !dash(depth) || block(depth)
    }
    if (!/^[|>][+-]? *$/.test(rest)) return ONE_LINE.test(rest)
    const start = r
    while (r < rows.length && (/^ *$/.test(rows[r]!) || /^ */.exec(rows[r]!)![0].length > depth)) r++
    const texts = rows.slice(start, r).map(row => ({ depth: /^ */.exec(row)![0].length, empty: /^ *$/.test(row) }))
    const first = texts.find(row => !row.empty)?.depth ?? 0
    return texts.every(row => row.empty ? row.depth <= first : row.depth >= first)
  }
  const block = (depth: number): boolean => {
    const list = dash(depth)
    while (next() === depth) {
      const line = rows[r]!.slice(depth)
      if (dash(depth) !== list) return list // the list under a key may stand at the depth of the key
      if (list) {
        const rest = line.slice(1).replace(/^ +/, "")
        const inner = depth + line.length - rest.length
        if (ENTRY.test(rest) || /^-(?: |$)/.test(rest)) {
          rows[r] = " ".repeat(inner) + rest
          if (!block(inner)) return false
        } else if (!value(rest, depth, false)) return false
      } else {
        const entry = ENTRY.exec(line)
        if (entry === null || !value(entry[1] ?? "", depth, true)) return false
      }
    }
    return next() < depth
  }
  if (next() !== -1 && /^--- *(?: #.*)?$/.test(rows[r]!)) r++
  const depth = next()
  return depth !== -1 && !dash(depth) && block(depth) && next() === -1
}

type Table = Map<string, unknown>
class BrokenToml extends Error {}
const ESCAPE = String.raw`\\(?:[btnfr"\\]|u(?![dD][89a-fA-F])[0-9A-Fa-f]{4}|U(?:0000(?![dD][89a-fA-F])|000[1-9A-Fa-f]|0010)[0-9A-Fa-f]{4})`
const BASIC = new RegExp(String.raw`"((?:[^"\\\n]|${ESCAPE})*)"`, "y")
const LITERAL = /'([^'\n]*)'/y
const LONG_TEXT = new RegExp(String.raw`"""(?:(?!""")(?:[^\\]|${ESCAPE}|\\[ \t]*\n))*"""(?:"{0,2})|'''[\s\S]*?'''(?:'{0,2})`, "y")
const DATE = /(\d{4})-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])(?:[Tt ](?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:[Zz]|[+-](?:[01]\d|2[0-3]):[0-5]\d)?)?/y
const NUMBER = /(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?|0(?:x[\dA-Fa-f](?:_?[\dA-Fa-f])*|b[01](?:_?[01])*|o[0-7](?:_?[0-7])*)|[+-]?(?:0|[1-9](?:_?\d)*)(?:\.\d(?:_?\d)*)?(?:[eE][+-]?\d(?:_?\d)*)?|[+-]?(?:inf|nan)/y
const LETTERS: Readonly<Record<string, string>> = { b: "\b", t: "\t", n: "\n", f: "\f", r: "\r" }
const unescape = (text: string): string => text.replace(/\\(?:U(.{8})|u(.{4})|(.))/g, (_, long, short, one) => one === undefined ? String.fromCodePoint(parseInt(long ?? short, 16)) : LETTERS[one] ?? one)

/**
 * A TOML file, or null when it breaks a rule of TOML anywhere: the rules are those of Python's tomllib. One form more is taken,
 * a list of one bare word: Bun, for which the file is written, reads `a = [install]` as a list of that text.
 */
export function readToml(source: string): Table | null {
  const text = source.replaceAll("\r\n", "\n")
  if (/[\x00-\x08\x0b-\x1f\x7f]/.test(text)) return null
  let at = 0
  let depth = 0
  const root: Table = new Map()
  let current = root
  const declared = new Set<unknown>() // tables with a header of their own, which no other line may open again
  const closed = new Set<unknown>() // tables in braces, to which nothing may be added
  let dotted: Table[] = [] // tables opened by a dotted key: they count as declared from the next header on
  const take = (pattern: RegExp): RegExpExecArray | null => {
    pattern.lastIndex = at
    const m = pattern.exec(text)
    if (m !== null) at = pattern.lastIndex
    return m
  }
  const fail = (): never => { throw new BrokenToml() }
  const need = (pattern: RegExp): RegExpExecArray => take(pattern) ?? fail()

  function keys(): string[] {
    const out: string[] = []
    do {
      take(/[ \t]*/y)
      const basic = take(BASIC)
      out.push(basic !== null ? unescape(basic[1]!) : take(LITERAL)?.[1] ?? need(/[A-Za-z0-9_-]+/y)[0])
      take(/[ \t]*/y)
    } while (take(/\./y) !== null)
    return out
  }
  function value(): unknown {
    if (++depth > 100) fail()
    let out: unknown = "a value"
    const word = take(/true|false/y)
    if (word !== null) out = word[0] === "true"
    else if (take(/\[[ \t]*install[ \t]*\]/y) !== null) out = "a list"
    else if (take(/\[/y) !== null) {
      const gap = /(?:[ \t\n]|#[^\n]*)*/y
      take(gap)
      while (take(/\]/y) === null) {
        value()
        take(gap)
        if (take(/,/y) === null) { need(/\]/y); break }
        take(gap)
      }
    } else if (take(/\{[ \t]*/y) !== null) {
      const table: Table = new Map()
      if (take(/\}/y) === null) do assign(table); while (need(/[ \t]*([,}])[ \t]*/y)[1] === ",")
      closed.add(table)
      out = table
    } else if ((take(LONG_TEXT) ?? take(BASIC) ?? take(LITERAL)) === null) {
      const date = take(DATE)
      if (date === null) need(NUMBER)
      else {
        const [year, month, day] = date.slice(1, 4).map(Number)
        if (year === 0 || new Date(Date.UTC(year! + 400, month! - 1, day)).getUTCDate() !== day) fail()
      }
    }
    depth--
    return out
  }
  function assign(into: Table): void {
    const path = keys()
    need(/=[ \t]*/y)
    const found = value()
    let holder = into
    for (const key of path.slice(0, -1)) {
      const there = holder.get(key) ?? new Map()
      if (!(there instanceof Map) || declared.has(there) || closed.has(there)) fail()
      holder.set(key, there)
      holder = there as Table
      dotted.push(holder)
    }
    if (holder.has(path[path.length - 1]!)) fail()
    holder.set(path[path.length - 1]!, found)
  }
  function header(): void {
    const list = take(/\[\[/y) !== null
    if (!list) need(/\[/y)
    for (const table of dotted) declared.add(table)
    dotted = []
    const path = keys()
    let holder = root
    for (const key of path.slice(0, -1)) {
      let there = holder.get(key) ?? new Map()
      holder.set(key, there)
      if (Array.isArray(there)) there = there[there.length - 1]
      if (!(there instanceof Map) || closed.has(there)) fail()
      holder = there as Table
    }
    const last = path[path.length - 1]!
    const there = holder.get(last) ?? (list ? [] : new Map())
    holder.set(last, there)
    if (list ? !Array.isArray(there) : !(there instanceof Map) || declared.has(there) || closed.has(there)) fail()
    current = list ? new Map() : there as Table
    if (list) (there as Table[]).push(current)
    else declared.add(current)
    need(list ? /\]\]/y : /\]/y)
  }

  try {
    for (;;) {
      take(/[ \t\n]*/y)
      if (at === text.length) return root
      if (text[at] === "[") header()
      else if (text[at] !== "#") assign(current)
      need(/[ \t]*(?:#[^\n]*)?(?=\n|$)/y)
    }
  } catch (err) {
    if (err instanceof BrokenToml) return null
    throw err
  }
}
