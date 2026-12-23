// Pure logic of the background-agent manifest (was scripts/hooks/on-subagent-start.py and on-subagent-stop.py;
// the format is scripts/lib/pending_agents.py, TRDD-82OP4EN9). The dispatcher reads the manifest to list the
// agents a session limit killed, so each entry keeps the fields and the sweep rules of the Python side.
import { PENDING } from "./data"
import { baseName, dirName, head, isRecord, pyJson, pyStrip, type Json } from "./text"

export type Agent = {
  agentId: string
  description: string
  ts: number
  nudges: number
  lastNudge?: number
  transcript: string
  agentDir: string
  stopped?: boolean
}

const int = (value: unknown): number | null => (typeof value === "number" && Number.isInteger(value) ? value : null)
const text = (value: unknown): string => (value === null || value === undefined || value === false || value === 0 ? "" : String(value))

/** One stored record as a clean entry, or null when it is swept: too old, never nudged for an hour, or spent. */
function normalize(entry: unknown, now: number): Agent | null {
  if (!isRecord(entry)) return null
  const agentId = pyStrip(text(entry.agentId))
  const ts = int(entry.ts) ?? 0
  const nudges = Math.max(int(entry.nudges) ?? 0, 0)
  if (agentId === "" || now - ts > PENDING.maxAgeS || nudges >= PENDING.maxNudges) return null
  if (nudges === 0 && now - ts > PENDING.unnudgedMaxAgeS) return null
  return {
    agentId,
    description: head(text(entry.description), PENDING.maxDescLen),
    ts,
    nudges,
    lastNudge: int(entry.lastNudge) ?? 0,
    transcript: text(entry.transcript),
    agentDir: text(entry.agentDir),
    stopped: Boolean(entry.stopped),
  }
}

/** The live entries of a manifest; a corrupt or missing one is empty, never an error. */
export function parseManifest(content: string | null, now: number): Agent[] {
  try {
    const data: unknown = JSON.parse(content ?? "")
    return Array.isArray(data) ? data.map(entry => normalize(entry, now)).filter(entry => entry !== null) : []
  } catch {
    return []
  }
}

const render = (agents: readonly Agent[]): string => pyJson(agents as unknown as Json, { unicode: true })

export type StartedAgent = { id: string; label: string; transcript: string; agentDir: string }

export type AgentStartInput = { agent_id?: unknown; agent_type?: unknown; description?: unknown; transcript_path?: unknown; session_id?: unknown }

/**
 * What to remember of an agent that starts, or null without an id.
 * The transcript path is the way back when a resume fails, so it is kept only when it is the agent's own: a
 * file named after the session is the session's, and its first prompt is another job. The folder where the
 * agent's own file will appear is kept instead.
 */
export function startedAgent(input: AgentStartInput): StartedAgent | null {
  const id = pyStrip(text(input.agent_id))
  if (id === "") return null
  const label = text(input.agent_type) || text(input.description)
  const transcript = text(input.transcript_path)
  const session = pyStrip(text(input.session_id))
  const isParents = session !== "" && transcript !== "" && baseName(transcript).replace(/(?<=.)\.[^.]*$/, "") === session
  return isParents ? { id, label, transcript: "", agentDir: `${dirName(transcript)}/${session}/subagents` } : { id, label, transcript, agentDir: "" }
}

/** The manifest with the agent added; an id that starts again takes a fresh entry. */
export function withAgent(content: string | null, agent: StartedAgent, now: number): string {
  const kept = parseManifest(content, now).filter(entry => entry.agentId !== agent.id)
  const added: Agent = { agentId: agent.id, description: head(agent.label, PENDING.maxDescLen), ts: now, nudges: 0, transcript: agent.transcript, agentDir: agent.agentDir }
  return render([...kept, added].slice(-PENDING.maxEntries))
}

/** The manifest without the agent, or null when it does not list it and nothing is to be written. */
export function withoutAgent(content: string | null, agentId: unknown, now: number): string | null {
  const id = pyStrip(text(agentId))
  const entries = parseManifest(content, now)
  const kept = entries.filter(entry => entry.agentId !== id)
  return id === "" || kept.length === entries.length ? null : render(kept)
}
