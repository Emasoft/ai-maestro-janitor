import { baseName, isInside } from "./paths"
import { collapse, firstChars, SPACE, splitLines, strip } from "./python"

// The cards that are being worked on, named to a session so their STATE block is read before the work goes on
// (scripts/hooks/on-session-start-trdd-state.py). The cards themselves are never put into the context.

export const MAX_CARDS = 4
/** Bytes that hold the first 4000 characters of a card, whatever characters they are. */
export const HEAD_BYTES = 16_000
const HEAD_CHARS = 4000
const ACTIVE = new Set(["dev", "testing", "ai_review"])

/**
 * The fields of every card in a folder, printed as `<name>\0<line>`; run in that folder. Reading hundreds of cards, or
 * only listing their folder, takes longer than this one program.
 */
export const SEARCH = ["git", "grep", "--no-index", "--text", "--null", "--max-depth", "0", "-E", "^(column|status|updated):", "--", "."]

/**
 * What the search says of each card, by file name. A field also counts here when it stands below the head of its card,
 * so a card looks at least as active and as new as it is: read it before you trust it.
 */
export function searchedFields(stdout: string): Map<string, string> {
  const fields = new Map<string, string>()
  for (const line of stdout.split("\n")) {
    const cut = line.indexOf("\0")
    if (cut > 0) fields.set(line.slice(0, cut), `${fields.get(line.slice(0, cut)) ?? ""}${line.slice(cut + 1)}\n`)
  }
  return fields
}

export function isCardFile(name: string): boolean {
  return name.startsWith("TRDD-") && name.endsWith(".md")
}

const unixLines = (text: string): string => text.replace(/\r\n?/g, "\n")

function field(head: string, name: string): string | null {
  return new RegExp(`^${name}:[${SPACE}]*([^${SPACE}]+)[${SPACE}]*$`, "m").exec(head)?.[1] ?? null
}

/** When `updated:` says, in milliseconds. The offsets differ from card to card, so the text cannot be compared. */
export function updatedAt(value: string | null): number {
  const m = /^(\d{4})-(\d\d?)-(\d\d?)T(\d\d?):(\d\d?):(\d\d?)(?:Z|([+-])(\d\d):?(\d\d))$/.exec(value ?? "")
  if (m === null) return -Infinity
  const [year = 0, month = 0, day = 0, hour = 0, minute = 0, second = 0] = m.slice(1, 7).map(Number)
  const at = new Date(Date.UTC(year, month - 1, day, hour, minute, second))
  if (at.getUTCMonth() !== month - 1 || at.getUTCDate() !== day || hour > 23 || minute > 59 || second > 59) return -Infinity
  const offset = m[7] === undefined ? 0 : (Number(m[8]) * 60 + Number(m[9])) * (m[7] === "-" ? -1 : 1)
  return at.getTime() - offset * 60_000
}

/** The paths of the cards in work, newest `updated:` first, equal ones in the order they came. */
export function activeCards(cards: readonly { path: string; head: string }[]): string[] {
  return cards
    .map(({ path, head }) => ({ path, head: firstChars(unixLines(head), HEAD_CHARS) }))
    .filter(({ head }) => ACTIVE.has(field(head, "column") ?? "") || field(head, "status") === "in-progress")
    .map(({ path, head }) => ({ path, at: updatedAt(field(head, "updated")) }))
    .sort((a, b) => (a.at === b.at ? 0 : b.at - a.at))
    .map(({ path }) => path)
}

/** A name the session can open: relative to the project, else below ~, else whole. */
function shownPath(path: string, projectDir: string, home: string): string {
  if (isInside(path, projectDir)) return path.slice(projectDir.length + 1)
  return isInside(path, home) ? `~${path.slice(home.length)}` : path
}

export function boardLines(cards: readonly { path: string; text: string | null }[], projectDir: string, home: string): string {
  const lines = [
    `[janitor-trdd] ${cards.length} in-progress TRDD(s) in this project. Before touching ` +
      "their work, read the `## STATE` block of each. Files:",
  ]
  for (const card of cards) {
    if (card.text === null) continue
    const text = unixLines(card.text)
    const title = new RegExp(`^title:[${SPACE}]*([^\\n]+)$`, "m").exec(firstChars(text, HEAD_CHARS))?.[1]
    const hasState = splitLines(text).some(line => new RegExp(`^##[${SPACE}]+(?:\\u23f5[${SPACE}]*)?STATE(?![\\p{L}\\p{N}_])`, "u").test(line))
    const state = hasState ? "has ## STATE block" : "NO ## STATE block — read top-to-bottom"
    lines.push(`  • ${shownPath(card.path, projectDir, home)} — ${title === undefined ? baseName(card.path) : strip(title)} (${state})`)
  }
  return lines.join("\n")
}

/** Why the version control lookup failed, on one line and without the paths of this machine. */
export function scrubbedReason(message: string): string {
  const path = /(?<![\w/.~-])(?:~[\w.-]*)?\/(?:[^\s'"`()[\]{}<>,;:]|:(?=[^\s'"`()[\]{}<>,;:]))+/g
  return firstChars(
    collapse(message).replace(/'(?:~[\w.-]*)?\/[^']*'/g, "'<path>'").replace(/"(?:~[\w.-]*)?\/[^"]*"/g, '"<path>"').replace(path, "<path>"),
    200,
  )
}

export function lookupFailed(message: string): string {
  return `[janitor-trdd] git failed resolving the design root (${scrubbedReason(message)}); LOCAL-scope cards are not shown ` +
    "this time (informational; not a task - do not investigate unless asked)"
}
