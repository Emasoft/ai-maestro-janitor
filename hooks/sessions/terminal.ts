import { baseName } from "./paths"
import { dumps, isRecord, parseJson, strip } from "./python"

// Which pane this session runs in and how claude was started, for the daemon that restarts a frozen or dead session
// from outside (scripts/lib/session_liveness.py: capture_terminal_identity, fleet_restart.py: recorded_argv).

export const IDENTITY = "terminal-identity.json"

export type Panes = { iterm?: string; tmux?: string; program?: string }

const WORD = /^(?:[^\s'"\\]|\\[^]|'[^']*'|"(?:[^"\\]|\\[^])*")+/
const LINE = /^(?:[\s]|[^\s'"\\]|\\[^]|'[^']*'|"(?:[^"\\]|\\[^])*")*$/

/** Only a line that really starts claude may be replayed into a pane later. */
export function startsClaude(args: string): boolean {
  if (!LINE.test(args)) return false
  const first = WORD.exec(args.trimStart())?.[0] ?? ""
  return ["claude", "claude.exe"].includes(baseName(first.replace(/['"]/g, "").replace(/\\([^])/g, "$1")))
}

/** The command line already recorded for this process, so `ps` is asked once per process and not at every /clear. */
export function recordedArgs(identity: string | null, pid: string): string | null {
  const data = identity === null ? undefined : parseJson(identity)
  return isRecord(data) && data["pid"] === pid && typeof data["argv"] === "string" ? data["argv"] : null
}

/** The record, or null when neither a pane nor a command line is known. */
export function identity(panes: Panes, args: string | null, pid: string, nowS: number): string | null {
  const known: Record<string, string> = {}
  for (const [key, value] of [["iterm_session_id", panes.iterm], ["tmux_pane", panes.tmux], ["term_program", panes.program]] as const) {
    if (value !== undefined && strip(value) !== "") known[key] = strip(value)
  }
  if (args !== null) known["argv"] = args
  if (Object.keys(known).length === 0) return null
  return dumps({ ...known, pid, recorded_at: String(nowS) }, { compact: true })
}
