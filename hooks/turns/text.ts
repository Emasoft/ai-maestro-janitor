// Text helpers of the turns mod (TRDD-HYHUEHDK): the string rules of the Python hooks this folder replaces.
// WHY not the JavaScript ones: str.split(), str.strip() and str.splitlines() know more separators than
// split(/\s/), trim() and split("\n"). A command word cut at another place than today would let a private
// text through, and a file written with another JSON spacing would no longer be the file Python writes.

// The characters str.isspace() accepts.
const SPACE = "\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000"
const STRIP_RE = new RegExp(`^[${SPACE}]+|[${SPACE}]+$`, "g")
const LSTRIP_RE = new RegExp(`^[${SPACE}]+`)
const FIRST_WORD_RE = new RegExp(`^([^${SPACE}]+)(?:[${SPACE}]+([^]*))?$`)
const SPACES_RE = new RegExp(`[${SPACE}]+`, "g")
// eslint-disable-next-line no-control-regex
const LINE_RE = /\r\n|[\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029]/

export const pyStrip = (text: string): string => text.replace(STRIP_RE, "")
export const pyLstrip = (text: string): string => text.replace(LSTRIP_RE, "")

/** str.splitlines(): no empty last line when the text ends with a line break. */
export function pySplitlines(text: string): string[] {
  const lines = text.split(LINE_RE)
  if (lines[lines.length - 1] === "") lines.pop()
  return lines
}

/** str.split(maxsplit=1): the first word and the rest, or null for blank text. */
export function firstWord(text: string): { word: string; rest: string } | null {
  const match = FIRST_WORD_RE.exec(pyStrip(text))
  return match === null ? null : { word: match[1] ?? "", rest: match[2] ?? "" }
}

/** " ".join(text.split()) */
export const collapse = (text: string): string => pyStrip(text.replace(SPACES_RE, " "))

/** The first `limit` characters, counted as Python counts them (code points). */
export function head(text: string, limit: number): string {
  if (text.length <= limit) return text
  return Array.from(text).slice(0, limit).join("")
}

/** One line of printable text of at most `limit` characters, as auto_commit._clean. */
export const cleanLine = (text: unknown, limit: number): string =>
  head(collapse(String(text ?? "").replace(/[\p{C}\p{Z}]/gu, " ")), limit)

/** The length of a text in UTF-8 bytes, what a file size counts. */
export function byteLength(text: string): number {
  let bytes = 0
  for (const ch of text) {
    const cp = ch.codePointAt(0) ?? 0
    bytes += cp < 0x80 ? 1 : cp < 0x800 ? 2 : cp < 0x10000 ? 3 : 4
  }
  return bytes
}

export type Json = null | boolean | number | string | readonly Json[] | { readonly [key: string]: Json | undefined }

/** json.dumps: `compact` is separators=(",", ":"), `unicode` is ensure_ascii=False. */
export function pyJson(value: Json, options: { compact?: boolean; unicode?: boolean } = {}): string {
  const [comma, colon] = options.compact === true ? [",", ":"] : [", ", ": "]
  const quote = (text: string): string => {
    const quoted = JSON.stringify(text)
    return options.unicode === true ? quoted : quoted.replace(/[\u007f-\uffff]/g, ch => `\\u${ch.charCodeAt(0).toString(16).padStart(4, "0")}`)
  }
  const write = (item: Json): string => {
    if (typeof item === "string") return quote(item)
    if (item === null || typeof item !== "object") return JSON.stringify(item)
    if (Array.isArray(item)) return `[${(item as readonly Json[]).map(write).join(comma)}]`
    const fields = Object.entries(item).filter((field): field is [string, Json] => field[1] !== undefined)
    return `{${fields.map(([key, field]) => `${quote(key)}${colon}${write(field)}`).join(comma)}}`
  }
  return write(value)
}

/** json.loads for a file that must hold an object; null for anything else. */
export function parseObject(text: string | null): Record<string, unknown> | null {
  if (text === null) return null
  try {
    const data: unknown = JSON.parse(text)
    return isRecord(data) ? data : null
  } catch {
    return null
  }
}

export const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value)

/** shlex.quote */
export const shellQuote = (text: string): string =>
  text === "" ? "''" : /[^\w@%+=:,./-]/.test(text) ? `'${text.replaceAll("'", `'"'"'`)}'` : text

/** Local time with the GMT offset, %Y-%m-%dT%H:%M:%S%z, the stamp every janitor log line starts with. */
export function localStamp(epochMs: number): string {
  const at = new Date(epochMs)
  const two = (n: number): string => String(Math.trunc(n)).padStart(2, "0")
  const offset = -at.getTimezoneOffset()
  const zone = `${offset < 0 ? "-" : "+"}${two(Math.abs(offset) / 60)}${two(Math.abs(offset) % 60)}`
  return `${at.getFullYear()}-${two(at.getMonth() + 1)}-${two(at.getDate())}T${two(at.getHours())}:${two(at.getMinutes())}:${two(at.getSeconds())}${zone}`
}

/** hashlib.sha256(text.encode()).hexdigest() */
export async function sha256(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("")
}

/** The yes/no rule of state.is_truthy_env, for an option or an environment value; unset or blank is `fallback`. */
export function truthy(value: unknown, fallback: boolean): boolean {
  if (value === undefined || value === null) return fallback
  const text = pyStrip(String(value)).toLowerCase()
  return text === "" ? fallback : !["false", "0", "no", "off"].includes(text)
}

export const baseName = (path: string): string => path.replace(/\/+$/, "").split("/").pop() ?? ""
export function dirName(path: string): string {
  const cut = path.replace(/\/+$/, "").lastIndexOf("/")
  return cut <= 0 ? "/" : path.slice(0, cut)
}

/** True for a prompt the harness wrote about a background task: nobody asked anything. */
export const isHarnessNotice = (stripped: string): boolean =>
  stripped.startsWith("<task-notification>") || stripped.startsWith("[SYSTEM NOTIFICATION")
