// Pure logic of the memory-distill mod (TRDD-UDQLNMWP): the options, which turns are spooled, where
// the transcript of a turn lives, and the spool record the worker (scripts/memory_distill_worker.py)
// reads. No mods API call is made here, so every rule is tested without an engine.

// One path segment of an id: anything else could walk out of the folder it is joined onto.
const ID = /^[A-Za-z0-9_-]{1,64}$/

export const DATA_DIR = 'ai-maestro-janitor-ai-maestro-plugins' // memory_scopes.JANITOR_DATA_DIR_NAME
export const SPOOL_VERSION = 1
// The worker touches its alive file every 20 s; older than this, no worker runs and the mod kicks one.
export const ALIVE_STALE_MS = 60_000
// At most one kick per this interval from one session, so a burst of turn ends starts one process.
export const KICK_EVERY_MS = 30_000
// Turn starts remembered at once; a turn whose end never comes must not grow the map forever.
export const MAX_PENDING = 256

export type Config = { enabled: boolean; profile: string }

// WHY default ON: provisional (card UDQLNMWP, 2026-11-29: the owner was asked and has not answered
// yet); memory_distill_enabled false turns every hook off. WHY it throws on a bad profile name: the
// name goes on a command line, and a value the mod cannot read must fail the load, not run a guess.
export function readConfig(options: Readonly<Record<string, unknown>>): Config {
  const enabled = options.memory_distill_enabled !== false
  const profile = options.memory_distill_profile ?? 'locals-mlx'
  if (typeof profile !== 'string' || !ID.test(profile)) {
    throw new Error('memory_distill_profile must be an llm-ext profile name (letters, digits, _ and -); got ' + JSON.stringify(profile))
  }
  return { enabled, profile }
}

// Turns that are never distilled, decided from the prompt turn.start carries, so they cost no disk
// write and no process: a heartbeat fire (the janitor talking to itself) and a review or measure
// fork (it judges other work; it is not knowledge). The worker checks the same again.
const SKIP_PREFIXES: ReadonlyArray<[string, string]> = [
  ['[janitor-', 'heartbeat'],
  ['ROLE: REVIEW', 'review-fork'],
  ['ROLE: MEASURE', 'measure-fork'],
]

export function skipReason(prompt: string): string | null {
  const text = prompt.trimStart()
  for (const [prefix, reason] of SKIP_PREFIXES) if (text.startsWith(prefix)) return reason
  return null
}

// The transcript of a subagent, derived from the MAIN transcript path: inside a subagent's event
// $.session.info().transcriptPath is the main one (measured on 2.1.332). A workflow subagent sits one
// level deeper under a run id the mod never learns; the worker finds it, the mod returns this path.
export function subagentTranscript(main: string, sessionId: string, agentId: string): string | null {
  if (!main.endsWith('.jsonl') || !ID.test(sessionId) || !ID.test(agentId)) return null
  const dir = main.slice(0, main.lastIndexOf('/'))
  return dir + '/' + sessionId + '/subagents/agent-' + agentId + '.jsonl'
}

export function spoolDir(home: string): string {
  return home + '/.claude/plugins/data/' + DATA_DIR + '/memory-distill/spool'
}

export function aliveFile(home: string): string {
  return home + '/.claude/plugins/data/' + DATA_DIR + '/memory-distill/worker.alive'
}

// Zero-padded time first, so the worker's name sort is oldest first.
export function spoolName(endedAt: number, turnId: string): string | null {
  if (!ID.test(turnId) || !Number.isSafeInteger(endedAt) || endedAt < 0) return null
  return String(endedAt).padStart(15, '0') + '-' + turnId + '.json'
}

export type SpoolInput = {
  sessionId: string
  agentId: string | undefined
  turnId: string
  transcriptPath: string
  startSize: number
  endSize: number
  root: string
  profile: string
  endedAt: number
}

// The record holds ids, a path and byte offsets only. WHY no turn text: the turn may carry secrets,
// and the spool is a plain file; the worker reads the turn from the transcript and redacts it before
// anything else sees it. endSize 0 means unknown (read to the end); startSize -1 means unknown.
export function spoolRecord(input: SpoolInput): Record<string, unknown> {
  return {
    v: SPOOL_VERSION,
    sessionId: input.sessionId,
    agentId: input.agentId ?? null,
    turnId: input.turnId,
    transcriptPath: input.transcriptPath,
    startSize: input.startSize,
    endSize: input.endSize,
    root: input.root,
    profile: input.profile,
    endedAt: input.endedAt,
  }
}

export function needsKick(aliveMtimeMs: number | null, lastKickMs: number, now: number): boolean {
  if (now - lastKickMs < KICK_EVERY_MS) return false
  return aliveMtimeMs === null || now - aliveMtimeMs > ALIVE_STALE_MS
}

// Keeps at most MAX_PENDING turn starts, dropping the oldest (Map keeps insertion order).
export function remember(map: Map<string, number>, turnId: string, size: number): void {
  map.set(turnId, size)
  while (map.size > MAX_PENDING) {
    const oldest = map.keys().next().value
    if (oldest === undefined) break
    map.delete(oldest)
  }
}
