// Python's text rules (TRDD-A42NUWKO). The guards of this folder were Python hooks, and a pattern copied as it
// stands into JavaScript is a different pattern: there \w, \b and \d know only ASCII, "." also stops at \r, and "$"
// does not match before a last line break. rx() keeps the Python meaning, so no pattern became weaker by the move.

const WORD = "\\p{L}\\p{N}_"
const SPACE = "\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000"
const BOUNDARY = `(?:(?<=[${WORD}])(?![${WORD}])|(?<![${WORD}])(?=[${WORD}]))`
const OUTSIDE: Readonly<Record<string, string>> = {
  b: BOUNDARY,
  w: `[${WORD}]`, W: `[^${WORD}]`,
  s: `[${SPACE}]`, S: `[^${SPACE}]`,
  d: "\\p{Nd}", D: "\\P{Nd}",
}
const INSIDE: Readonly<Record<string, string>> = { w: WORD, s: SPACE, d: "\\p{Nd}" }

/** A Python `re` pattern as a RegExp. Flags are Python's: i, m (MULTILINE), s (DOTALL); g is JavaScript's own. */
export function rx(pattern: string, flags = ""): RegExp {
  const multi = flags.includes("m")
  let out = ""
  let inClass = false
  for (let i = 0; i < pattern.length; i++) {
    const c = pattern[i]!
    if (c === "\\") {
      const n = pattern[++i]!
      const own = (inClass ? INSIDE : OUTSIDE)[n]
      if (own !== undefined) out += own
      else if (/[nrtfv0-9xu]/.test(n) || /[\^$\\.*+?()[\]{}|/]/.test(n) || (inClass && n === "-")) out += "\\" + n
      else if (/[A-Za-z]/.test(n)) throw new Error(`rx: \\${n} is not translated`)
      else out += n
    } else if (inClass) {
      if (c === "]") inClass = false
      out += c
    } else if (c === "[") {
      inClass = true
      out += c
      // "]" right after "[" or "[^" is a member of the class in Python.
      if (pattern[i + 1] === "^") out += pattern[++i]
      if (pattern[i + 1] === "]") { out += "\\]"; i++ }
    } else if (c === ".") out += flags.includes("s") ? "[\\s\\S]" : "[^\\n]"
    else if (c === "^") out += multi ? "(?<![^\\n])" : "^"
    else if (c === "$") out += multi ? "(?![^\\n])" : "(?=\\n?$)"
    else out += c
  }
  return new RegExp(out, "u" + (flags.includes("i") ? "i" : "") + (flags.includes("g") ? "g" : ""))
}

const STRIP = new RegExp(`^[${SPACE}]+|[${SPACE}]+$`, "gu")
const SPACES = new RegExp(`[${SPACE}]+`, "gu")

/** str.strip() */
export const strip = (s: string): string => s.replace(STRIP, "")
/** str.split() with no argument */
export const words = (s: string): string[] => { const t = strip(s); return t === "" ? [] : t.split(SPACES) }
/** re.split(r"\s+", s) */
export const splitSpaces = (s: string): string[] => s.split(SPACES)
/** re.sub(r"\s+", " ", s).strip(): a line continuation or a tab cannot hide a command from a pattern. */
export const normalise = (s: string): string => strip(s.replace(SPACES, " "))
/** str.splitlines() */
export function lines(s: string): string[] {
  const all = s.split(/\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/)
  if (all[all.length - 1] === "") all.pop()
  return all
}
/** s[:n], counted in code points */
export function cut(s: string, n: number): string {
  if (s.length <= n) return s
  let end = 0
  for (let k = 0; k < n && end < s.length; k++) end += s.codePointAt(end)! > 0xffff ? 2 : 1
  return s.slice(0, end)
}
/** len(s), in code points */
export const size = (s: string): number => { let n = 0; for (const _ of s) n++; return n }
/** str.strip(chars) */
export function stripChars(s: string, chars: string): string {
  let a = 0
  let b = s.length
  while (a < b && chars.includes(s[a]!)) a++
  while (b > a && chars.includes(s[b - 1]!)) b--
  return s.slice(a, b)
}
/** os.path.basename(p) */
export const basename = (p: string): string => p.slice(p.lastIndexOf("/") + 1)
/** str(PurePosixPath(p)): "a//b/./c/" is "a/b/c", "" is "."; ".." stays */
export function path(p: string): string {
  const root = p.startsWith("//") && !p.startsWith("///") ? "//" : p.startsWith("/") ? "/" : ""
  return root + p.split("/").filter(part => part !== "" && part !== ".").join("/") || "."
}
/** round(x): a tie goes to the even number */
export function round(x: number): number {
  const low = Math.floor(x)
  return x - low === 0.5 ? low + (low % 2 === 0 ? 0 : 1) : Math.round(x)
}
/** repr(s) */
export function repr(s: string): string {
  const quote = s.includes("'") && !s.includes('"') ? '"' : "'"
  let out = ""
  for (const c of s) {
    const code = c.codePointAt(0)!
    if (c === quote || c === "\\") out += "\\" + c
    else if (c === "\n") out += "\\n"
    else if (c === "\r") out += "\\r"
    else if (c === "\t") out += "\\t"
    else if (c !== " " && /[\p{C}\p{Z}]/u.test(c)) out += code < 0x100 ? "\\x" + hex(code, 2) : code < 0x10000 ? "\\u" + hex(code, 4) : "\\U" + hex(code, 8)
    else out += c
  }
  return quote + out + quote
}
const hex = (n: number, width: number): string => n.toString(16).padStart(width, "0")
/** repr() of a list of strings */
export const reprList = (items: readonly string[]): string => "[" + items.map(repr).join(", ") + "]"

const ON = ["1", "true", "yes", "on", "y", "t"]
const OFF = ["false", "0", "no", "off"]
/** An option of which only a yes word turns it on. */
export const isYes = (raw: string | undefined, fallback: boolean): boolean => !raw ? fallback : ON.includes(strip(raw).toLowerCase())
/** An option of which only a no word turns it off. */
export const isNotNo = (raw: string | undefined, fallback: boolean): boolean => { const v = strip(raw ?? ""); return v === "" ? fallback : !OFF.includes(v.toLowerCase()) }
/** int(raw): plain or with "_" between digits; null when it is no whole number */
export function int(raw: string): number | null {
  const v = strip(raw)
  return /^[+-]?\d+(?:_\d+)*$/.test(v) ? Number(v.replaceAll("_", "")) : null
}
/** scripts/lib/state.py parse_nonneg_int: also "1e6" and "2.7e5"; anything else gives the default */
export function count(raw: string | undefined, fallback: number): number {
  const v = strip(raw ?? "")
  let n = int(v)
  if (n === null && /^[+-]?(?:\d+(?:_\d+)*\.?(?:\d+(?:_\d+)*)?|\.\d+(?:_\d+)*)(?:[eE][+-]?\d+(?:_\d+)*)?$/.test(v)) n = Number(v.replaceAll("_", ""))
  return n !== null && Number.isInteger(n) && n >= 0 ? n : fallback
}

const PUNCTUATION = "();<>|&"

/**
 * Python's shlex in posix mode with whitespace_split, state for state. `shell` is shlex.shlex(punctuation_chars=True),
 * which also gives operators as tokens of their own and drops a # comment; without it this is shlex.split().
 * Null where Python raises: a quote or an escape that never ends.
 */
export function shlex(text: string, shell: boolean): string[] | null {
  const tokens: string[] = []
  const chars = [...text]
  let at = 0
  let pushed: string | null = null
  let state = " "
  let ended = false
  while (!ended) {
    let token = ""
    let quoted = false
    let escaped = " "
    for (;;) {
      let c: string
      if (pushed !== null) { c = pushed; pushed = null } else c = chars[at++] ?? ""
      const space = c === " " || c === "\t" || c === "\r" || c === "\n"
      const comment = shell && c === "#"
      const mark = shell && c !== "" && PUNCTUATION.includes(c)
      if (state === " ") {
        if (c === "") { ended = true; break }
        if (space) { if (token !== "" || quoted) break; continue }
        if (comment) { while (at < chars.length && chars[at++] !== "\n"); continue }
        if (c === "\\") { escaped = "a"; state = c }
        else if (mark) { token = c; state = "c" }
        else if (c === "'" || c === '"') state = c
        else { token = c; state = "a" }
      } else if (state === "'" || state === '"') {
        quoted = true
        if (c === "") return null
        if (c === state) state = "a"
        else if (c === "\\" && state === '"') { escaped = state; state = c }
        else token += c
      } else if (state === "\\") {
        if (c === "") return null
        if (escaped === '"' && c !== "\\" && c !== '"') token += "\\"
        token += c
        state = escaped
      } else {
        if (c === "") { ended = true; break }
        if (space) { state = " "; if (token !== "" || quoted) break; continue }
        if (comment) {
          while (at < chars.length && chars[at++] !== "\n");
          state = " "
          if (token !== "" || quoted) break
          continue
        }
        if (state === "c") {
          if (mark) { token += c; continue }
          pushed = c
          state = " "
          break
        }
        if (c === "'" || c === '"') state = c
        else if (c === "\\") { escaped = "a"; state = c }
        else if (!mark) token += c
        else { pushed = c; state = " "; if (token !== "" || quoted) break }
      }
    }
    if (token !== "" || quoted) tokens.push(token)
  }
  return tokens
}

/** Flatten a tool's response of any shape (text, list, object) to the texts in it. */
export function texts(node: unknown, out: string[] = []): string[] {
  if (typeof node === "string") out.push(node)
  else if (node !== null && typeof node === "object") for (const value of Object.values(node)) texts(value, out)
  return out
}
