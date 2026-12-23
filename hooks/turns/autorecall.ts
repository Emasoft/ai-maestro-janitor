// Pure logic of the recall invite (was scripts/hooks/on-prompt-submit-autorecall.py): on an ordinary
// prompt, when a memory corpus exists, one fixed line asks the agent to run memgrep itself. The hook
// recalls nothing on its own (owner, 2026-12-03) and never names a memory.
import { DETECTOR_OUTPUT_SUFFIX, EXCLUDED_DIRNAMES, NON_NOTE_BASENAMES } from "./data"
import { isHarnessNotice, pyStrip } from "./text"

// The owner's own wording, 2026-12-03. It rides every ordinary prompt, so it stays one line.
export const INVITE =
  "[janitor-memory] You are invited to proactively use memgrep to check the wikimem for related memories to the actions " +
  "you plan to do, in order to avoid REPEATING the same mistakes did before."

// "yes", "do it", "push" carry nothing to recall on (issue #45).
const MIN_PROMPT_CHARS = 12

/** False for a heartbeat, a slash command, a harness notice (janitor#326) and a short confirmation. */
export function invitesRecall(prompt: string): boolean {
  const text = pyStrip(prompt)
  if (text.startsWith("[janitor-") || text.startsWith("/") || isHarnessNotice(text)) return false
  return Array.from(text).length >= MIN_PROMPT_CHARS
}

const excludedNames: ReadonlySet<string> = new Set(EXCLUDED_DIRNAMES)
const indexNames: ReadonlySet<string> = new Set(NON_NOTE_BASENAMES)

export const isExcludedDir = (name: string): boolean => excludedNames.has(name)

/** memory_scopes.is_note_file: a real note, not an index, a detector report or anything of the private store. */
export function isNotePath(path: string): boolean {
  const parts = path.split("/")
  const name = parts[parts.length - 1] ?? ""
  if (!name.endsWith(".md") || indexNames.has(name) || name.endsWith(DETECTOR_OUTPUT_SUFFIX)) return false
  return !parts.some(isExcludedDir)
}

/** memory_scopes.project_slug: how the harness names the folder of a project. */
export const projectSlug = (projectDir: string): string => projectDir.replace(/[^A-Za-z0-9]/gu, "-")
