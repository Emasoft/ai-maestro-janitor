// Text, JSON and time as the janitor's Python code reads and writes them. The files of this group are shared with
// Python programs (the daemon, the dispatcher, the findings CLI), and a hash of a JSON line is compared across the two.

// What Python calls white space in str.split, str.strip and \s. JavaScript's \s differs: it has U+FEFF, and it
// lacks U+001C to U+001F and U+0085.
export const SPACE = "\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000"
const SPACES = new RegExp(`[${SPACE}]+`, "g")
const EDGES = new RegExp(`^[${SPACE}]+|[${SPACE}]+$`, "g")

export function strip(text: string): string {
  return text.replace(EDGES, "")
}

/** " ".join(text.split()) */
export function collapse(text: string): string {
  return strip(text.replace(SPACES, " "))
}

/** str.splitlines() */
export function splitLines(text: string): string[] {
  const lines = text.split(/\r\n|[\n\r\x0b\x0c\x1c-\x1e\x85\u2028\u2029]/)
  if (lines[lines.length - 1] === "") lines.pop()
  return lines
}

/** text[:count], which counts characters and not UTF-16 units. */
export function firstChars(text: string, count: number): string {
  if (text.length <= count) return text
  if (!/[\ud800-\udfff]/.test(text.slice(0, count * 2))) return text.slice(0, count)
  return Array.from(text).slice(0, count).join("")
}

/** str(value) for what json.loads can answer. */
export function str(value: unknown): string {
  if (typeof value === "string") return value
  if (value === null || value === undefined) return "None"
  if (value === true) return "True"
  if (value === false) return "False"
  return typeof value === "number" ? String(value) : dumps(value)
}

/** json.dumps(value), with sort_keys and the compact separators on request. */
export function dumps(value: unknown, options: { sort?: boolean; compact?: boolean } = {}): string {
  const comma = options.compact === true ? "," : ", "
  const colon = options.compact === true ? ":" : ": "
  const text = (s: string): string => JSON.stringify(s).replace(/[\x7f-\uffff]/g, c => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`)
  const write = (v: unknown): string => {
    if (typeof v === "string") return text(v)
    if (Array.isArray(v)) return `[${v.map(write).join(comma)}]`
    if (isRecord(v)) {
      const keys = Object.keys(v)
      if (options.sort === true) keys.sort()
      return `{${keys.map(k => `${text(k)}${colon}${write(v[k])}`).join(comma)}}`
    }
    return v === undefined ? "null" : JSON.stringify(v)
  }
  return write(value)
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}

/** The parsed value, or undefined where the text is not JSON. */
export function parseJson(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return undefined
  }
}

const two = (n: number): string => String(n).padStart(2, "0")

/** Local time as `%Y-%m-%d %H:%M`. */
export function localMinute(ms: number): string {
  const d = new Date(ms)
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())} ${two(d.getHours())}:${two(d.getMinutes())}`
}

/** Local time with its offset, as `%Y-%m-%dT%H:%M:%S%z`. */
export function localStamp(ms: number): string {
  const d = new Date(ms)
  const offset = -d.getTimezoneOffset()
  const size = Math.abs(offset)
  return `${localMinute(ms).replace(" ", "T")}:${two(d.getSeconds())}${offset < 0 ? "-" : "+"}${two(Math.floor(size / 60))}${two(size % 60)}`
}

/** One line of a janitor log file, as state.log_line writes it. */
export function logLine(ms: number, sessionId: string, message: string): string {
  const session = sessionId === "" ? "" : ` [s:${sessionId.slice(0, 8)}]`
  return `[${localStamp(ms)}]${session} ${message}\n`
}

/**
 * The text of UTF-8 bytes, or null when they are something else. The decoder of a hooks module takes no `fatal` option,
 * so the text is encoded again and has to give the same bytes.
 */
export function utf8(bytes: Uint8Array): string | null {
  const text = new TextDecoder().decode(bytes)
  const again = new TextEncoder().encode(text)
  // The decoder takes a byte order mark off.
  const mark = bytes.length - again.length === 3 && bytes[0] === 0xef && bytes[1] === 0xbb && bytes[2] === 0xbf ? 3 : 0
  if (!again.every((byte, i) => byte === bytes[i + mark])) return null
  return mark > 0 ? `\ufeff${text}` : text
}
export async function sha256(text: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("")
}
