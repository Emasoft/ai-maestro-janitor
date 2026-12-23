import { isRecord, parseJson } from "./python"

// The turn-end auto-commit can be paused "until this session ends" (scripts/lib/auto_commit.py: end_session). The
// store is one file for the machine, written by the auto-commit command line too.

const isLive = (pause: unknown, nowS: number): boolean => isRecord(pause) && typeof pause["until"] === "number" && nowS < pause["until"]

function sorted(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(sorted)
  return isRecord(value) ? Object.fromEntries(Object.keys(value).sort().map(key => [key, sorted(value[key])])) : value
}

/**
 * The store without the pauses that end with this session, and the projects they belonged to. Null when there is
 * nothing to clear or the store cannot be read: then the file is not touched.
 */
export function withoutSession(store: string, session: string, nowS: number): { text: string; projects: string[] } | null {
  const data = parseJson(store)
  if (session === "" || !isRecord(data) || !isRecord(data["projects"]) || !isRecord(data["settings"] ?? {})) return null
  const cleared: string[] = []
  const projects: Record<string, unknown> = {}
  for (const [key, entry] of Object.entries(data["projects"])) {
    if (!isRecord(entry)) continue
    const { pause, ...rest } = entry
    const ends = isRecord(pause) && Boolean(pause["until_session_end"]) && pause["session"] === session
    if (ends) cleared.push(key)
    const left = !ends && isLive(pause, nowS) ? entry : rest
    if (Object.keys(left).length > 0) projects[key] = left
  }
  if (cleared.length === 0) return null
  const text = JSON.stringify(sorted({ projects, settings: data["settings"] ?? {} }), null, 2)
  return { text: `${text.replace(/[\x7f-\uffff]/g, c => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`)}\n`, projects: cleared }
}
