// Pure logic of the presence step (was scripts/hooks/on-prompt-submit.py and scripts/lib/session_title.py):
// whether a prompt is a person's, the record of that presence, the consent tokens a person's words
// mint, the crumbs of the lines the janitor typed itself, and the name of a session born from /clear.
// The regular expressions and the command lists come from scripts/lib/user_intent.py through data.ts.
import { NEGATION_PATTERN, PANE_ID_ENV_VARS, VERB_COMMANDS, VERB_PHRASES, MACHINE_TYPED_TTL_S } from "./data"
import { baseName, collapse, head, isHarnessNotice, isRecord, parseObject, pyJson, pyLstrip, pySplitlines, pyStrip } from "./text"

// Enough to clear a context block another plugin put before the marker, far short of a long prompt (#113).
const MARKER_SCAN_LINES = 5

/** True for a heartbeat or a harness notice: a prompt that is not the person at the keyboard. */
export function isMachinePrompt(prompt: string): boolean {
  return pySplitlines(prompt).slice(0, MARKER_SCAN_LINES).some(line => {
    const text = pyStrip(line)
    return text.startsWith("[janitor-") || isHarnessNotice(text)
  })
}

// ---------------------------------------------------------------- presence record

/** The three fields the MANAGER's presence tracker reads; never one more. */
export const presenceRecord = (epoch: number): string =>
  pyJson({ last_user_input_epoch: epoch, source: "janitor", written_at_epoch: epoch })

export type PaneEnv = Readonly<Record<string, string | undefined>>

/** state.terminal_pane_key: `<source>-<sanitized id>` of this terminal pane, or null. */
export function presencePaneKey(env: PaneEnv): string | null {
  for (const [source, name] of PANE_ID_ENV_VARS) {
    const id = pyStrip(env[name] ?? "").replace(/[^A-Za-z0-9._]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 128)
    if (id !== "") return `${source}-${id}`
  }
  return null
}

/** user_intent._pane_key: the pane id the fleet actuator looks a transcript up by, or null. */
export function transcriptPaneKey(env: PaneEnv): string | null {
  const pane = pyStrip(env["TMUX_PANE"] ?? "")
  if (/^%[0-9]+$/.test(pane)) return pane
  const id = pyStrip(pyStrip(env["ITERM_SESSION_ID"] ?? "").split(":").pop() ?? "")
  return /^[0-9a-fA-F-]{8,64}$/.test(id) ? id : null
}

// ---------------------------------------------------------------- lines the janitor typed itself

/** The first non-empty line, stripped: what the typer wrote into its crumb (user_intent._normalize_typed). */
export function normalizeTyped(text: string): string {
  for (const line of pySplitlines(text)) if (pyStrip(line) !== "") return pyStrip(line)
  return ""
}

/** The command word only: a log line must not copy the text behind /goal. */
export const commandToken = (normalized: string): string => collapse(normalized).split(" ")[0] ?? ""

export type Crumb = { path: string; text: string; epoch: number }

export function parseCrumb(path: string, content: string): Crumb | null {
  const record = parseObject(content)
  if (record === null || !("text" in record)) return null
  const epoch = Math.trunc(Number(record.epoch))
  return record.epoch === null || record.epoch === undefined || !Number.isFinite(epoch) ? null : { path, text: String(record.text), epoch }
}

export type CrumbVerdict = {
  /** Expired crumbs, to remove. */
  expired: Crumb[]
  /** The one crumb this prompt spends (the oldest that matches), or null. */
  spend: Crumb | null
  /** The measurement line for a typed command that arrived in a form no crumb matches, or null. */
  probe: string | null
}

/** user_intent.spend_machine_typed without its file calls. */
export function judgeCrumbs(prompt: string, crumbs: readonly Crumb[], epoch: number): CrumbVerdict {
  const wanted = normalizeTyped(prompt)
  const expired = crumbs.filter(crumb => epoch - crumb.epoch > MACHINE_TYPED_TTL_S)
  const live = crumbs.filter(crumb => epoch - crumb.epoch <= MACHINE_TYPED_TTL_S)
  const matches = live.filter(crumb => wanted !== "" && crumb.text === wanted)
  matches.sort((a, b) => a.epoch - b.epoch || (a.path < b.path ? -1 : 1))
  const spend = matches[0] ?? null
  const missed = spend === null && live.length > 0 && mayBeMissedForm(prompt, live.map(crumb => crumb.text))
  return { expired, spend, probe: missed ? `machine-typed: no crumb matched ${pyRepr(head(prompt, 60))} (${live.length} unexpired crumb(s))` : null }
}

export const spentLine = (crumb: Crumb, epoch: number): string =>
  `machine-typed crumb spent for ${pyRepr(commandToken(crumb.text))} (age ${epoch - crumb.epoch}s)`

// Two shaped forms only (a wrapped paste, a namespaced command), so plain prose never reaches the log.
function mayBeMissedForm(prompt: string, liveTexts: readonly string[]): boolean {
  if (pyStrip(prompt).startsWith("<")) {
    const lines = new Set(pySplitlines(prompt).map(pyStrip))
    if (liveTexts.some(text => text !== "" && lines.has(text))) return true
  }
  const namespaced = /^\/[\w.-]+:(\S+)/.exec(normalizeTyped(prompt))
  return namespaced !== null && liveTexts.some(text => commandToken(text) === `/${namespaced[1]}`)
}

/** repr() of a short text for a log line. */
function pyRepr(text: string): string {
  const quote = text.includes("'") && !text.includes('"') ? '"' : "'"
  const body = text.replaceAll("\\", "\\\\").replaceAll("\n", "\\n").replaceAll("\r", "\\r").replaceAll("\t", "\\t")
  return quote + (quote === "'" ? body.replaceAll("'", "\\'") : body) + quote
}

// ---------------------------------------------------------------- consent tokens

const NEGATION_RE = new RegExp(NEGATION_PATTERN, "i")
const PHRASES: Readonly<Record<string, readonly RegExp[]>> = Object.fromEntries(
  Object.entries(VERB_PHRASES).map(([verb, patterns]) => [verb, patterns.map(pattern => new RegExp(pattern, "i"))]),
)

/**
 * The verbs a person's raw words ask for (user_intent.record_intent_from_prompt). Conservative on purpose:
 * a goal text, a message of another agent, or one negation anywhere authorizes nothing.
 */
export function verbsAskedFor(prompt: string): string[] {
  if (pyStrip(prompt) === "" || pyLstrip(prompt).startsWith("/goal")) return []
  if (prompt.includes("<cross-session-message") || NEGATION_RE.test(prompt)) return []
  return Object.entries(VERB_COMMANDS)
    .filter(([verb, commands]) => commands.some(command => prompt.includes(command)) || (PHRASES[verb] ?? []).some(re => re.test(prompt)))
    .map(([verb]) => verb)
}

// ---------------------------------------------------------------- session title (issue #357)

const TITLE_MAX = 60
const HANDOFF_MAX_AGE_MS = 60 * 60 * 1000
const HEAD_LINES = 200
export const TRANSCRIPT_HEAD_BYTES = 64 * 1024

/** True when Claude Code has no usable title: none, blank, or the "/command" echo of a cleared session. */
export function needsTitle(title: unknown): boolean {
  if (typeof title !== "string") return true
  const stripped = pyStrip(title)
  return stripped === "" || stripped.startsWith("/")
}

/** A blank title is the janitor's to fill only in a session whose first prompt was /clear. */
export const titleNeedsClearProof = (title: unknown): boolean => typeof title !== "string" || pyStrip(title) === ""

function recordText(record: Record<string, unknown>): string {
  const content = isRecord(record.message) ? record.message.content : undefined
  if (typeof content === "string") return content
  if (!Array.isArray(content)) return ""
  return content.filter(isRecord).map(block => block.text).filter(text => typeof text === "string").join("\n")
}

export function bornFromClear(transcriptHead: string): boolean {
  for (const line of transcriptHead.split(/\r\n|\n|\r/).slice(0, HEAD_LINES)) {
    const record = parseObject(line)
    if (record === null || record.type !== "user") continue
    const text = recordText(record)
    if (text.includes("<local-command-caveat>")) continue
    return text.includes("<command-name>/clear</command-name>")
  }
  return false
}

/** Keeps [A-Za-z0-9 ._:#()-], at most 60 characters, cut at a word. Never empty. */
export function sanitiseTitle(raw: string, fallback: string): string {
  let text = raw.replace(/\s+/g, " ").replace(/[^A-Za-z0-9 ._:#()-]/g, "").replace(/ +/g, " ").trim()
  if (text.length > TITLE_MAX) {
    let cut = text.slice(0, TITLE_MAX)
    if (text[TITLE_MAX] !== " " && cut.includes(" ")) cut = cut.slice(0, cut.lastIndexOf(" "))
    text = cut.trimEnd()
  }
  return text === "" ? fallback : text
}

/** The newest agent-handoff*.md written within the last hour, by name, or null. */
export function freshHandoff(entries: readonly { name: string; mtimeMs: number }[], nowMs: number): string | null {
  let newest: { name: string; mtimeMs: number } | null = null
  for (const entry of entries) {
    if (!entry.name.startsWith("agent-handoff") || !entry.name.endsWith(".md")) continue
    if (newest === null || entry.mtimeMs > newest.mtimeMs) newest = entry
  }
  return newest === null || nowMs - newest.mtimeMs > HANDOFF_MAX_AGE_MS ? null : newest.name
}

/** The one card of the in-flight section, or null when it lists none or several. */
export function inFlightCard(handoff: string): { id: string; title: string } | null {
  const bullets: string[] = []
  let inSection = false
  for (const line of pySplitlines(handoff)) {
    if (line.startsWith("## ")) inSection = pyStrip(line).toLowerCase().startsWith("## in-flight cards")
    else if (inSection && line.startsWith("- ")) bullets.push(line.trimEnd())
  }
  const match = bullets.length === 1 ? /^- TRDD-([A-Z0-9]{8}) \(`[^`]*`\) \u2014 (.+)$/.exec(bullets[0] ?? "") : null
  return match === null ? null : { id: match[1] ?? "", title: match[2] ?? "" }
}

export function sessionName(projectDir: string, handoff: string | null): string {
  const project = baseName(projectDir)
  const base = sanitiseTitle(project, "session")
  const card = handoff === null ? null : inFlightCard(handoff)
  return card === null ? base : sanitiseTitle(`${project} TRDD-${card.id} ${card.title}`, base)
}
