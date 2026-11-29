import type { EngineInterface, Register } from 'claude-code'

import { aliveFile, needsKick, readConfig, remember, skipReason, spoolDir, spoolName, spoolRecord, subagentTranscript } from './logic'

// memory-distill (TRDD-UDQLNMWP): after every turn of the main loop and of every subagent, one small
// spool record (ids, the transcript path, the byte sizes at turn start and end; no turn text) for the
// machine-wide worker scripts/memory_distill_worker.py, which reads the turn, redacts it, asks a LOCAL
// llm-ext model for memories and writes them with memgrep. Observe only: every hook passes the event
// on unchanged and does its own work after next(e), so no turn waits on it beyond a stat and a write.
// Routes measured on 2.1.332 (headless probe, card UDQLNMWP STATE block).

// Per-load state, made inside register so a reload (and each test) starts clean: turnId -> transcript size
// at turn.start (the start of the byte range the worker reads), the turns skipped at their start, and the
// time of this session's last kick.
type State = { starts: Map<string, number>; skipped: Set<string>; lastKick: number }

async function home($: EngineInterface): Promise<string> {
  const value = await $.env.get('HOME')
  if (value === undefined || value === '') throw new Error('memory-distill: HOME is not set, so the spool cannot be found')
  return value
}

// The transcript this event's turn is written to: the main one, or the subagent's derived from it.
async function transcriptOf($: EngineInterface, agentId: string | undefined): Promise<{ main: string; file: string | null; sessionId: string }> {
  const main = (await $.session.info()).transcriptPath
  const sessionId = await $.session.id()
  if (agentId === undefined) return { main, file: main === '' ? null : main, sessionId }
  return { main, file: main === '' ? null : subagentTranscript(main, sessionId, agentId), sessionId }
}

async function sizeOf($: EngineInterface, path: string | null): Promise<number> {
  if (path === null || !(await $.fs.exists(path))) return -1
  return (await $.fs.stat(path)).size
}

async function kick($: EngineInterface, state: State, homeDir: string): Promise<void> {
  const now = await $.clock.now()
  const alive = aliveFile(homeDir)
  const mtime = (await $.fs.exists(alive)) ? (await $.fs.stat(alive)).mtimeMs : null
  if (!needsKick(mtime, state.lastKick, now)) return
  state.lastKick = now
  // WHY uv: the worker is a PEP 723 script for Python 3.11 or later, run the way hooks/hook-run.sh runs every
  // janitor hook (the system python3 here is 3.9). --kick returns once it has started a detached drain, and only
  // when none holds the lock (measured: a setsid child of a $.process.run launcher outlived the claude process).
  // A kick took 0.4 to 1.2 s through uv on 2026-11-29 under load, and comes at most once per KICK_EVERY_MS and only
  // when no worker is alive; 5 s bounds a hung uv, and a kick that fails is caught and tried again 30 s later.
  await $.process.run(['uv', 'run', '--script', '--quiet', $.plugin.root + '/scripts/memory_distill_worker.py', '--kick'], { timeoutMs: 5_000 })
}

export const register: Register = (on, options) => {
  // Throws on a profile name it cannot read, which fails the load: nothing runs on a guess.
  const config = readConfig(options)
  if (!config.enabled) return
  const state: State = { starts: new Map(), skipped: new Set(), lastKick: 0 }

  on('turn.start', async ($, e, next) => {
    const result = await next(e)
    if (skipReason(e.text) !== null) {
      state.skipped.add(e.turnId)
      return result
    }
    const { file } = await transcriptOf($, e.agentId)
    remember(state.starts, e.turnId, await sizeOf($, file))
    return result
  }).catch(($, e, next) => next(e))

  on('turn.complete', async ($, e, next) => {
    const result = await next(e)
    const start = state.starts.get(e.turnId) ?? -1
    state.starts.delete(e.turnId)
    // WHY these three skips: an interrupted or failed turn is half a thought, and a turn skipped at its
    // start is a heartbeat or a review fork. The worker drops trivial and janitor-agent turns itself.
    if (state.skipped.delete(e.turnId) || e.isAborted || e.reason !== 'answer') return result
    const { main, file, sessionId } = await transcriptOf($, e.agentId)
    const now = await $.clock.now()
    const name = spoolName(now, e.turnId)
    if (file === null || name === null) return result
    const end = await sizeOf($, file)
    const homeDir = await home($)
    const record = spoolRecord({
      sessionId, agentId: e.agentId, turnId: e.turnId, transcriptPath: main,
      startSize: start, endSize: end > 0 ? end : 0, root: await $.session.root(), profile: config.profile, endedAt: now,
    })
    await $.fs.write(spoolDir(homeDir) + '/' + name, JSON.stringify(record))
    await kick($, state, homeDir)
    return result
  }).catch(($, e, next) => next(e))
}
