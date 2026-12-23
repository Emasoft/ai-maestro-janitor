// Pure logic of the private user-memory commands (was scripts/hooks/on-prompt-submit-user-mem.py and the
// store half of scripts/lib/user_mem_lib.py, TRDD-4334aad0): which prompt is one of them, what is stored,
// and what the person is told. Nothing here returns private text for a channel Claude or the transcript
// file reads, except the one gate a person asks for by number (share).
import { USER_MEM_ALIASES } from "./data"
import { firstWord, isRecord, pyStrip } from "./text"

export type UserMemCommand = { command: "add" | "search" | "share"; args: string }

const ALIASES: Readonly<Record<string, UserMemCommand["command"] | undefined>> = USER_MEM_ALIASES

/**
 * The user-memory command a prompt is, or null. The first word must be one of the six names exactly, so
 * a lookalike (/to-user-memory) stays an ordinary prompt.
 * WHY the `/<plugin>:` form counts too: the command picker inserts it, and the Python hook did not know it.
 * Measured 2026-12-23: `/<plugin>:janitor-memory-user-add <text>` reached Claude with the private text.
 */
export function userMemCommand(prompt: string): UserMemCommand | null {
  const first = firstWord(prompt)
  if (first === null) return null
  const command = ALIASES[first.word] ?? ALIASES[first.word.replace(/^\/[\w.-]+:/, "/")]
  return command === undefined ? null : { command, args: pyStrip(first.rest) }
}

// ---------------------------------------------------------------- what the person is told

// Claude Code shows a block reason to the person and keeps it in the transcript file, so it never holds
// a query, a result or a saved text; those go to $.ui.log, which the transcript file does not keep.
export const INTERNAL_ERROR = "[user-mem] internal error \u2014 prompt withheld to protect the private text."
export const NOTHING_TO_SAVE = "[user-mem] nothing to save (no text given and no previous message found)."
export const SAVE_FAILED = "[user-mem] save failed (storage error)."
export const SEARCH_USAGE = "[user-mem] search needs a query: /search-user-mem <keywords>"
export const SEARCH_UNAVAILABLE = "[user-mem] search unavailable: memgrep binary not found."
export const SHARE_USAGE = "[user-mem] usage: /share-user-mem <number> (a memory number from /search-user-mem)."
export const saved = (number: number, text: string): string =>
  `[user-mem] saved #${number} (${Array.from(text).length} chars) \u2014 content withheld from agent context.`
export const searchDone = (count: number): string => `[user-mem] search done (${count} result(s)) \u2014 results shown to you only.`
export const notFound = (number: string): string => `[user-mem] memory #${number} not found.`
export const shared = (number: string, text: string): string => `[user-mem #${number} \u2014 shared by the user]\n${text}`

export type Hit = { number: number; summary: string }

export function resultsText(hits: readonly Hit[], query: string): string {
  if (hits.length === 0) return `[user-mem] search "${query}" \u2014 0 results.`
  return [
    `[user-mem] search "${query}" \u2014 ${hits.length} result(s):`,
    ...hits.map(hit => `  #${hit.number}  ${hit.summary}`),
    "Use /share-user-mem <number> to inject one into context.",
  ].join("\n")
}

/** The terminal draws the first 2000 characters of one $.ui.log line: a long list goes out in several. */
export function screenChunks(text: string, limit = 1_900): string[] {
  const chunks: string[] = []
  let chunk = ""
  for (const line of text.split("\n")) {
    if (chunk !== "" && chunk.length + 1 + line.length > limit) {
      chunks.push(chunk)
      chunk = line
    } else chunk = chunk === "" ? line : `${chunk}\n${line}`
  }
  return [...chunks, chunk]
}

// ---------------------------------------------------------------- the store files

export const COUNTER_NAME = ".counter"
export const memoryFileName = (number: number): string => `${String(number).padStart(6, "0")}.md`
export const memoryFile = (number: number, text: string): string => `---\nnumber: ${number}\nnode_type: user-memory\n---\n${text}\n`

/** A whole number at or above 0, else 0: an unreadable counter must not stop a save. */
export const parseCounter = (text: string | null): number => (/^\d+$/.test(pyStrip(text ?? "")) ? Number(pyStrip(text ?? "")) : 0)

/**
 * The next number: one above the counter, and above every memory on disk. The second half only matters
 * when the counter was lost or cut short: a number that names a memory is never handed out again.
 */
export function nextNumber(counter: number, fileNames: readonly string[]): number {
  const onDisk = fileNames.map(name => /^(\d+)\.md$/.exec(name)?.[1]).filter(stem => stem !== undefined).map(Number)
  return Math.max(counter, 0, ...onDisk) + 1
}

/** Splits at the first `count` lines that hold only `---` (re.split with a maxsplit). */
function splitAtFences(text: string, count: number): string[] {
  const fence = /^---\s*$/gm
  const parts: string[] = []
  let from = 0
  for (let i = 0; i < count; i++) {
    const match = fence.exec(text)
    if (match === null) break
    parts.push(text.slice(from, match.index))
    from = match.index + match[0].length
  }
  return [...parts, text.slice(from)]
}

/** The saved text behind the frontmatter, or the whole file when it has none. */
export function memoryBody(file: string): string {
  const parts = file.startsWith("---") ? splitAtFences(file, 2) : []
  return parts.length === 3 ? (parts[2] ?? "").replace(/^\n/, "").replace(/\n$/, "") : file
}

/** The number in the frontmatter of a memory file; a `number:` line of the body does not count. */
export function frontmatterNumber(file: string): number | null {
  const parts = splitAtFences(file, 2)
  if (parts.length < 3 || pyStrip(parts[0] ?? "") !== "") return null
  const match = /^number:\s*(\d+)\s*$/m.exec(parts[1] ?? "")
  return match === null ? null : Number(match[1])
}

/** One `memgrep find` row as (path, summary): the tab columns of today, or the em-dash form of older builds. */
export function parseHit(line: string): { path: string; summary: string } | null {
  const layered = /^(?:-|\d{4}-\d{2}-\d{2}\S*)\t([^\t]+)\t(.*)$/.exec(line)
  if (layered !== null) return { path: pyStrip(layered[1] ?? ""), summary: pyStrip(layered[2] ?? "") }
  for (const separator of [" \u2014 ", "\u2014"]) {
    const at = line.indexOf(separator)
    if (at >= 0) return { path: pyStrip(line.slice(0, at)), summary: pyStrip(line.slice(at + separator.length)) }
  }
  return null
}

// ---------------------------------------------------------------- the message before a bare "add"

function messageText(content: unknown): string {
  if (typeof content === "string") return content
  if (!Array.isArray(content)) return ""
  return content.map(block => (isRecord(block) ? block.text : block)).filter(text => typeof text === "string").join("\n")
}

/** The last message a person wrote, from the entries of a transcript tail; our own commands are not one. */
export function previousUserMessage(entries: readonly Record<string, unknown>[]): string | null {
  let last: string | null = null
  for (const entry of entries) {
    if (entry.type !== "user" || entry.isMeta === true || !isRecord(entry.message) || entry.message.role !== "user") continue
    const text = pyStrip(messageText(entry.message.content))
    if (text !== "" && userMemCommand(text) === null) last = text
  }
  return last
}
