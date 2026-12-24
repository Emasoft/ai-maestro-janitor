import { YAML_LINE_END } from "./config-text"

// Which lines of a YAML file set a guarded key, told without reading their values. config-text.ts cannot follow every
// form of YAML; when an edit leaves all of these lines as they were, it has not made a guarded setting less safe,
// whatever the rest of the file holds.

/** Text without quotes that goes on: up to a colon that ends a key, or a comment; between brackets up to their signs too. */
const PLAIN_IN_BLOCK = /(?:(?!:(?:[ \t]|$)|[ \t]+(?:#|$)).)+/y
const PLAIN_IN_BRACKETS = /(?:(?!:(?:[ \t,[\]{}]|$)|[,?[\]{}]|[ \t]+(?:#|$)).)+/y
const REST_OF_QUOTED = { '"': /(?:[^"\\]|\\.)*/y, "'": /(?:[^']|'')*/y }
const ANCHOR_ALIAS_OR_TAG = /[&*][\w-]*|![^ \t]*/y

const depth = (row: string): number => /^ */.exec(row)![0].length

/** The rows of each entry at the top level of a YAML file, without the comments and blank rows between them. */
function topEntries(text: string): { top: number; entries: string[][] } {
  const entries: string[][] = []
  let top = -1
  let brackets = 0
  /** What the row before left open: a quoted text, text without quotes, or a block text. */
  let open: '"' | "'" | "plain" | "block" | null = null
  /** The column of the last key or dash: deeper rows go on with its text. */
  let parent = -1

  // The signs are found as PyYAML's scanner finds them: a quote or a bracket counts only where a value can start.
  const read = (row: string): void => {
    let at = 0
    let start = -1 // the column where the key of this row would start
    const take = (pattern: RegExp): void => {
      pattern.lastIndex = at
      at += pattern.exec(row)?.[0].length ?? 0
    }
    while (at < row.length) {
      if (open === '"' || open === "'") {
        take(REST_OF_QUOTED[open])
        if (row[at] !== open) return
        at++
        open = null
        continue
      }
      take(/[ \t]+/y)
      const sign = row[at]
      if (sign === undefined || sign === "#") {
        if (sign === "#") open = null
        return
      }
      if (open === null) {
        if (start === -1) start = at
        const ends = /^[ \t]?$/.test(row[at + 1] ?? "")
        if ((/[-?:]/.test(sign) && ends) || (brackets > 0 && /[?:]/.test(sign))) {
          if (brackets === 0) {
            parent = sign === ":" ? start : at
            start = -1
          }
          at++
          continue
        }
        if (/[[{]/.test(sign)) brackets++
        else if (/[\]}]/.test(sign)) brackets = Math.max(0, brackets - 1)
        else if (sign === '"' || sign === "'") open = sign
        else if (brackets === 0 && /[|>]/.test(sign)) {
          open = "block"
          return
        } else if (/[&*!]/.test(sign)) {
          take(ANCHOR_ALIAS_OR_TAG)
          continue
        } else if (sign !== "," || brackets === 0) open = "plain"
        if (open !== "plain") {
          at++
          continue
        }
      }
      take(brackets > 0 ? PLAIN_IN_BRACKETS : PLAIN_IN_BLOCK)
      if (/^[ \t]*$/.test(row.slice(at))) return // it may go on in the next row
      open = null
    }
  }

  for (const row of text.replace(/^\ufeff/, "").split(YAML_LINE_END)) {
    const isBlank = /^[ \t]*$/.test(row)
    const goesOn = isBlank || (depth(row) > parent && (open === "block" || !/^[ \t]*#/.test(row)))
    if (brackets === 0 && (open === "block" || open === "plain") && !goesOn) open = null
    if (open === null && brackets === 0) {
      if (isBlank || /^[ \t]*#/.test(row)) continue
      if (/^(?:(?:---|\.\.\.)(?:[ \t]|$)|%)/.test(row)) {
        // The start or end of a document, or a directive: a line of its own, and what follows --- is read as a value.
        entries.push([row])
        if (row.startsWith("---")) read(`   ${row.slice(3)}`)
        continue
      }
      if (top === -1) top = depth(row)
      // A list may stand at the depth of the key it belongs to.
      if (entries.length === 0 || (depth(row) <= top && !/^-(?:[ \t]|$)/.test(row.slice(depth(row))))) entries.push([])
    }
    entries[entries.length - 1]!.push(row)
    if (open !== "block" && !isBlank) read(row)
  }
  return { top, entries }
}

const KEY = /^(?:"([^"\\]*)"|'((?:[^']|'')*)'|([^\s"'[\]{}&*!|>%@`?,#-].*?))[ \t]*:(?=[ \t]|$)/

/**
 * Is this row, below the first one of its entry, a line of the top level that names a key? Then a quote or a bracket that is
 * still open took it in: no parser sees the key there, and a reader that goes line by line does.
 */
const isTakenIn = (row: string, top: number, keys: readonly string[]): boolean => depth(row) <= top && keys.some(key => row.includes(key))

/** The text without such lines. */
export function withoutTakenIn(text: string, keys: readonly string[]): string {
  const { top, entries } = topEntries(text)
  return entries.flatMap(rows => rows.filter((row, i) => i === 0 || !isTakenIn(row, top, keys))).join("\n")
}

/**
 * Every top-level line that sets one of `keys`, or may set one because its key cannot be told (a merge key, an alias, a
 * list in brackets, the start of another document), each with the rows below it that belong to it. Where one of them
 * points to an anchor, the lines with an anchor count too: they hold its value.
 */
function guardedLines(text: string, keys: readonly string[]): string[] {
  const { top, entries } = topEntries(text)
  const sets = (rows: readonly string[]): boolean => {
    const found = KEY.exec(rows[0]!.trimStart())
    const key = found?.[1] ?? found?.[2]?.replaceAll("''", "'") ?? found?.[3]
    // A line with the key that a quote took in counts as well: where the quote is never closed, nobody can say what it was.
    return key === undefined || key === "<<" || /^\.\.\.[ \t]/.test(rows[0]!) || keys.includes(key) || rows.slice(1).some(row => isTakenIn(row, top, keys))
  }
  const guarded = entries.filter(sets)
  const isAnchored = guarded.some(rows => rows.some(row => row.includes("*")))
  // Blank rows after a text count as part of it, and say nothing.
  return (isAnchored ? entries.filter(rows => sets(rows) || rows.some(row => row.includes("&"))) : guarded).map(rows => rows.join("\n").trimEnd())
}

/** Does the edit leave every line that sets one of `keys` as it was? */
export function keepsSettings(before: string, after: string, keys: readonly string[]): boolean {
  const [was, now] = [guardedLines(before, keys), guardedLines(after, keys)]
  return was.length === now.length && was.every((line, i) => line === now[i])
}
