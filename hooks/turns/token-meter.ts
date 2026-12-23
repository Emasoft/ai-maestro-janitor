// Pure logic of the token meter (was scripts/hooks/on-stop-token-meter.py and the writer half of
// scripts/lib/token_meter.py, TRDD-a4e41e89): one line per finished turn in token-meter.jsonl. The report,
// the anomaly detector, the turn-budget hook and the dispatcher read that file, so its fields are fixed.
import { METER } from "./data"
import { isRecord, parseObject, pyJson, pyLstrip, pySplitlines, pyStrip } from "./text"

export type Entry = Record<string, unknown>

/** The parsed objects of a transcript tail. `cut` says the read did not start at the file start and `text`
 *  begins one byte early: the first line is then a fragment, dropped unless that byte is the line break. */
export function tailEntries(text: string, cut: boolean): Entry[] {
  let body = text
  if (cut) {
    const newline = body.indexOf("\n")
    body = newline === -1 ? "" : body.slice(newline + 1)
  }
  // Split on "\n" only: Claude Code writes a raw U+2028 inside a message, and splitting there loses that entry.
  return body.split("\n").map(line => parseObject(pyStrip(line))).filter(entry => entry !== null)
}

const contentOf = (entry: Entry): unknown => (isRecord(entry.message) ? entry.message.content : undefined)
const blocksOf = (entry: Entry): Entry[] => {
  const content = contentOf(entry)
  return Array.isArray(content) ? content.filter(isRecord) : []
}

/** A tool result comes as a user entry, but it belongs to the running turn and is not its start. */
const isToolResult = (entry: Entry): boolean => blocksOf(entry).some(block => block.type === "tool_result")

function messageText(entry: Entry): string {
  const content = contentOf(entry)
  return typeof content === "string" ? content : blocksOf(entry).map(block => block.text).filter(text => typeof text === "string").join("\n")
}

function toolResultText(entry: Entry): string {
  return blocksOf(entry).filter(block => block.type === "tool_result").flatMap(block => {
    if (typeof block.content === "string") return [block.content]
    return Array.isArray(block.content) ? block.content.filter(isRecord).map(inner => inner.text).filter(text => typeof text === "string") : []
  }).join("\n")
}

/** Where the last turn starts, or -1 when its first prompt is not inside the tail: no guess then. */
function turnStart(entries: readonly Entry[]): number {
  for (let i = entries.length - 1; i >= 0; i--) {
    const entry = entries[i]
    if (entry !== undefined && entry.type === "user" && !isToolResult(entry)) return i
  }
  return -1
}

const isHeartbeat = (trigger: Entry): boolean => pyLstrip(messageText(trigger)).startsWith(METER.heartbeatMarker)

export type TurnUsage = { heartbeat: boolean; input: number; output: number; cacheRead: number; cacheCreation: number; messages: number; toolCalls: number }

/** The summed usage of the last turn, or null when its start is out of reach. */
export function turnUsage(entries: readonly Entry[]): TurnUsage | null {
  const start = turnStart(entries)
  const trigger = entries[start]
  if (trigger === undefined) return null
  // Claude Code writes one entry per content block, each with the usage of the whole message: count a
  // message once, by its id (summing per entry read 2.1 to 3.7 times too much, 2026-07-07).
  const usage = new Map<string, Entry>()
  let toolCalls = 0
  entries.slice(start + 1).forEach((entry, i) => {
    if (entry.type !== "assistant" || !isRecord(entry.message)) return
    if (isRecord(entry.message.usage)) usage.set(String(entry.message.id || entry.uuid || `entry ${i}`), entry.message.usage)
    toolCalls += blocksOf(entry).filter(block => block.type === "tool_use").length
  })
  const sum = (field: string): number => [...usage.values()].reduce((total, one) => total + Math.trunc(Number(one[field]) || 0), 0)
  return {
    heartbeat: isHeartbeat(trigger),
    input: sum("input_tokens"),
    output: sum("output_tokens"),
    cacheRead: sum("cache_read_input_tokens"),
    cacheCreation: sum("cache_creation_input_tokens"),
    messages: usage.size,
    toolCalls,
  }
}

export const usageLine = (usage: TurnUsage, epoch: number): string => pyJson({
  ts: epoch,
  heartbeat: usage.heartbeat,
  input: usage.input,
  output: usage.output,
  cache_read: usage.cacheRead,
  cache_creation: usage.cacheCreation,
  assistant_msgs: usage.messages,
  tool_calls: usage.toolCalls,
}, { compact: true })

const KIND_RE = new RegExp(METER.kindPattern)

/** The first bare `[janitor-<kind>]` line a heartbeat turn printed, "drift-only" when it printed none. */
export function fireKind(entries: readonly Entry[]): string | null {
  const start = turnStart(entries)
  const trigger = entries[start]
  if (trigger === undefined || !isHeartbeat(trigger)) return null
  for (const entry of entries.slice(start + 1)) {
    if (entry.type !== "user" || !isToolResult(entry)) continue
    for (const line of pySplitlines(toolResultText(entry))) {
      const kind = KIND_RE.exec(pyStrip(line))?.[1]
      if (kind !== undefined) return kind
    }
  }
  return "drift-only"
}

export const kindLine = (epoch: number, kind: string): string => pyJson({ id: epoch, kind }, { compact: true })

/** True when the tail already holds the answer the Stop event reports. The transcript is written behind the
 *  turn, and this step starts sooner than the Python process did, so it may have to wait for the last entry. */
export function holdsAnswer(entries: readonly Entry[], lastAnswer: string | undefined): boolean {
  const answer = pyStrip(lastAnswer ?? "")
  if (answer === "") return true
  return entries.slice(Math.max(turnStart(entries), 0)).some(entry => {
    const text = entry.type === "assistant" ? pyStrip(messageText(entry)) : ""
    return text !== "" && (answer.endsWith(text) || text.endsWith(answer))
  })
}

// ---------------------------------------------------------------- rolling window sums (scripts/lib/token_baseline.py)

/** cache_read counts a tenth, everything else in full: every learned baseline is calibrated on this formula. */
const weighted = (record: Entry): number => {
  const field = (name: string): number => Math.trunc(Number(record[name]) || 0)
  return field("output") + field("input") + field("cache_creation") + Math.floor(field("cache_read") / 10)
}

export const parseLog = (text: string | null): Entry[] => (text ?? "").split("\n").map(line => parseObject(pyStrip(line))).filter(entry => entry !== null)

export const rollingSum = (records: readonly Entry[], windowS: number, now: number): number => records
  .filter(record => typeof record.ts === "number" && now - windowS <= Math.trunc(record.ts) && Math.trunc(record.ts) <= now)
  .reduce((total, record) => total + weighted(record), 0)
