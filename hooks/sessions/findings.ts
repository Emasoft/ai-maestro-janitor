import { collapse, dumps, firstChars, isRecord, parseJson, sha256, splitLines, str, strip, utf8 } from "./python"

// The unread part of the project's findings ledger (scripts/lib/findings_ledger.py: surface_block, render_line,
// record). The daemon and the detectors append to the ledger; /janitor-findings reads the same cursor file.

export const LEDGER = "findings-ledger.ndjsonl"
export const CURSOR = "findings-ledger.cursor"

const MAX_LINES = 10
const MAX_BYTES = 1024
const KEEP_LINES = 500
const KEEP_BYTES = 120_000
const MESSAGE_CHARS = 120
// Kept in the ledger and acknowledged, never pushed into a session.
const NEVER_SHOWN = new Set(["WINDOW-BURN", "MEMPASS-WAITING", "WORKTREE-IDLE"])
const HUMAN_ONLY = "HUMAN-ONLY — surface this to your human and move on; do not re-evaluate or attempt this yourself: "
const RANKS: Readonly<Record<string, number>> = {
  CRITICAL: 0, HIGH: 1, ERROR: 1, MAJOR: 1, MEDIUM: 2, MED: 2, WARN: 2, WARNING: 2, LOW: 3, MINOR: 3, INFO: 4,
}

type Entry = Record<string, unknown> & { ts: number }

/** Text of a finding may imitate a janitor marker, hide control characters or carry an address: none of it gets through. */
export function defanged(text: string): string {
  return text
    .replace(/[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]/g, "")
    .replaceAll("[", "⟦")
    .replaceAll("]", "⟧")
    .replace(/([A-Za-z0-9._%+-]+)@([A-Za-z0-9.-]+\.[A-Za-z]{2,})/g, (_all, name: string) => `${name.slice(0, 2)}…@⟨redacted⟩`)
}

const clean = (value: unknown, cap: number): string => firstChars(collapse(defanged(str(value))), cap)

function age(ts: unknown, nowS: number): string {
  const seconds = typeof ts === "number" ? nowS - Math.trunc(ts) : -1
  if (seconds < 0) return "age unknown"
  if (seconds < 90) return "just now"
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  return seconds < 86_400 ? `${Math.floor(seconds / 3600)}h ago` : `${Math.floor(seconds / 86_400)}d ago`
}

const field = (entry: Entry, key: string, missing: string): unknown => (key in entry ? entry[key] : missing)

export function rendered(entry: Entry, nowS: number): string {
  const message = `${entry["actor"] === "human" ? HUMAN_ONLY : ""}${clean(field(entry, "msg", ""), MESSAGE_CHARS)}`
  const head = `[findings] ${clean(field(entry, "sev", ""), 12)} ${clean(field(entry, "code", ""), 24)} (${clean(field(entry, "src", ""), 32)})`
  return `${head}: ${message} — ref ${clean(field(entry, "ref", "-"), 24)} — ${age(entry.ts, nowS)}`
}

const rank = (entry: Entry): number => (typeof entry["sev"] === "string" ? RANKS[strip(entry["sev"]).toUpperCase()] ?? 2 : 2)

/** The lines of a file with the byte each one starts at; the cursor counts bytes. */
function* byteLines(raw: Uint8Array): Generator<{ start: number; text: string | null }> {
  let start = 0
  for (let i = 0; i < raw.length; i += 1) {
    if (raw[i] !== 10 && raw[i] !== 13 && i !== raw.length - 1) continue
    if (raw[i] === 13 && raw[i + 1] === 10) i += 1
    // A torn write is not UTF-8: no text, but its bytes still count.
    yield { start, text: utf8(raw.subarray(start, i + 1)) }
    start = i + 1
  }
}

type Cursor = { offset: number; ts: number; pending: Map<string, number> }

function readCursor(text: string | null): Cursor {
  const none: Cursor = { offset: 0, ts: 0, pending: new Map() }
  const data = text === null ? undefined : parseJson(text)
  if (!isRecord(data)) return none
  const offset = data["offset"] ?? 0
  const ts = data["ts"] ?? 0
  const keys = data["pending"] ?? []
  if (typeof offset !== "number" || typeof ts !== "number" || !Array.isArray(keys) || !keys.every(k => typeof k === "string")) return none
  const pending = new Map<string, number>()
  for (const key of keys) pending.set(key, (pending.get(key) ?? 0) + 1)
  return { offset: Math.trunc(offset), ts: Math.trunc(ts), pending }
}

/** Names one event across a trimmed file and a moved cursor. Python computes the same hash. */
const entryKey = (entry: Entry): Promise<string> => sha256(dumps(entry, { sort: true }))

/**
 * What a session start shows of the ledger, and the cursor that marks it as shown. The entries that did not fit
 * stay unread by their hash.
 */
export async function surfaced(ledger: Uint8Array, cursorText: string | null, nowS: number): Promise<{ text: string; cursor: string; counts: string }> {
  const cursor = readCursor(cursorText)
  const unread: Entry[] = []
  let newest = 0
  for (const { start, text } of byteLines(ledger)) {
    const data = text === null ? undefined : parseJson(text)
    if (!isRecord(data) || typeof data["ts"] !== "number") continue
    const entry = data as Entry
    newest = Math.max(newest, Math.trunc(entry.ts))
    let folded = false
    if (cursor.pending.size > 0) {
      const key = await entryKey(entry)
      const left = cursor.pending.get(key) ?? 0
      folded = left > 0
      if (folded) cursor.pending.set(key, left - 1)
    }
    // A file shorter than the offset was trimmed: its bytes moved, so the time decides.
    if (folded || (cursor.offset > ledger.length ? entry.ts > cursor.ts : start >= cursor.offset)) unread.push(entry)
  }
  const ordered = unread.reverse().filter(entry => !NEVER_SHOWN.has(str(entry["code"]))).sort((a, b) => rank(a) - rank(b))
  const lines: string[] = []
  const pending: string[] = []
  const counts: Record<string, { folded: number; shown: number; unread: number }> = {}
  let used = 0
  for (const entry of ordered) {
    const count = (counts[str(field(entry, "sev", "UNKNOWN")).toUpperCase()] ??= { folded: 0, shown: 0, unread: 0 })
    count.unread += 1
    const line = rendered(entry, nowS)
    const size = new TextEncoder().encode(line).length
    if (lines.length >= MAX_LINES || used + size > MAX_BYTES) {
      pending.push(await entryKey(entry))
      count.folded += 1
      continue
    }
    lines.push(line)
    used += size
    count.shown += 1
  }
  if (pending.length > 0) lines.push(`[findings] …${pending.length} older unread — \`/janitor-findings\` to browse`)
  return { text: lines.join("\n"), cursor: dumps({ offset: ledger.length, ts: newest, pending }), counts: dumps(counts, { sort: true }) }
}

/** The ledger text with one more finding, cut to its newest lines once it is too big. */
export function withFinding(ledger: string, finding: { sev: string; code: string; src: string; msg: string }, nowS: number): string {
  const entry = {
    ts: nowS, sev: clean(finding.sev, 12), code: clean(finding.code, 24), src: clean(finding.src, 32), ref: "-", msg: clean(finding.msg, MESSAGE_CHARS),
  }
  const text = `${ledger}${dumps(entry, { compact: true })}\n`
  if (new TextEncoder().encode(text).length <= KEEP_BYTES) return text
  return `${splitLines(text).filter(line => strip(line) !== "").slice(-KEEP_LINES).join("\n")}\n`
}
