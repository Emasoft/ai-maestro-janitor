import { describe, expect, test } from 'claude-code/testing'

import { ALIVE_STALE_MS, KICK_EVERY_MS, MAX_PENDING, needsKick, readConfig, remember, skipReason, spoolDir, spoolName, spoolRecord, subagentTranscript } from '../logic'

// Engine-level tests fire turn events through register.ts with the engine's answers stubbed; the
// option, skip, path and record rules are also tested as the pure functions they are.

const HOME = '/home/User'
const MAIN = HOME + '/.claude/projects/-work/s1.jsonl'
const SUB = HOME + '/.claude/projects/-work/s1/subagents/agent-a1.jsonl'
const SPOOL = spoolDir(HOME)
const ALIVE = HOME + '/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/memory-distill/worker.alive'

type World = { writes: Map<string, string>; runs: string[][]; sizes: Map<string, number>; now: { t: number }; alive: { mtime: number | null }; fail: { write: boolean; run: boolean } }

function engine(on: any): World {
  const w: World = { writes: new Map(), runs: [], sizes: new Map([[MAIN, 1000]]), now: { t: 1_700_000_000_000 }, alive: { mtime: null }, fail: { write: false, run: false } }
  on('turn.start', ($: any, e: any) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('session.info', () => ({ value: { transcriptPath: MAIN } }))
  on('session.id', () => ({ value: 's1' }))
  on('session.root', () => ({ value: '/work' }))
  on('env.get', ($: any, e: any) => ({ value: e.name === 'HOME' ? HOME : undefined }))
  on('clock.now', () => ({ value: w.now.t }))
  on('fs.exists', ($: any, e: any) => ({ value: w.sizes.has(e.path) || (e.path === ALIVE && w.alive.mtime !== null) }))
  on('fs.stat', ($: any, e: any) => ({ value: e.path === ALIVE ? { kind: 'file', size: 0, mtimeMs: w.alive.mtime, isLink: false } : { kind: 'file', size: w.sizes.get(e.path) ?? 0, mtimeMs: 0, isLink: false } }))
  on('fs.write', ($: any, e: any) => {
    if (w.fail.write) throw new Error('disk full')
    w.writes.set(e.path, e.text)
    return { value: undefined }
  })
  on('process.run', ($: any, e: any) => {
    if (w.fail.run) throw new Error('uv: command not found')
    w.runs.push(e.argv ?? e)
    return { value: { exitCode: 0, stdout: '', stderr: '' } }
  })
  return w
}

const startTurn = ($: any, turnId: string, text: string, agentId?: string) => $.turn.start({ text, turnId, ...(agentId === undefined ? {} : { agentId }) })
const endTurn = ($: any, turnId: string, extra: object = {}) =>
  $.turn.complete({ turnId, answer: 'done', durationMs: 1, isAborted: false, reason: 'answer', ...extra })

describe('options', () => {
  test('the mod is on by default with the locals-mlx profile', () => {
    expect(readConfig({})).toEqual({ enabled: true, profile: 'locals-mlx' })
  })
  test('memory_distill_enabled false turns it off', () => {
    expect(readConfig({ memory_distill_enabled: false }).enabled).toBe(false)
  })
  test('a profile name that is not one plain word fails the load', () => {
    expect(() => readConfig({ memory_distill_profile: 'free; rm -rf /' })).toThrow()
    expect(() => readConfig({ memory_distill_profile: 7 })).toThrow()
  })
})

describe('pure rules', () => {
  test('a heartbeat, a review fork and a measure fork are skipped at the start', () => {
    expect(skipReason('  [janitor-heartbeat]\n/path')).toBe('heartbeat')
    expect(skipReason('ROLE: REVIEW the change')).toBe('review-fork')
    expect(skipReason('ROLE: MEASURE it')).toBe('measure-fork')
    expect(skipReason('why does the build fail')).toBe(null)
  })
  test('a subagent transcript is derived from the main one, and a bad id gives none', () => {
    expect(subagentTranscript(MAIN, 's1', 'a1')).toBe(SUB)
    expect(subagentTranscript(MAIN, 's1', '../a1')).toBe(null)
    expect(subagentTranscript('/x/transcript.txt', 's1', 'a1')).toBe(null)
  })
  test('spool names sort oldest first and refuse an id that is not one path segment', () => {
    const a = spoolName(999, 't1') as string
    const b = spoolName(1_700_000_000_000, 't1') as string
    expect(a < b).toBe(true)
    expect(spoolName(1, '../t')).toBe(null)
  })
  test('the spool record carries no turn text', () => {
    const record = spoolRecord({ sessionId: 's1', agentId: undefined, turnId: 't1', transcriptPath: MAIN, startSize: 10, endSize: 20, root: '/work', profile: 'p', endedAt: 5 })
    expect(Object.keys(record).sort()).toEqual(['agentId', 'endSize', 'endedAt', 'profile', 'root', 'sessionId', 'startSize', 'transcriptPath', 'turnId', 'v'])
    expect(record.agentId).toBe(null)
  })
  test('a kick happens only when the alive file is stale and none happened lately', () => {
    expect(needsKick(null, 0, KICK_EVERY_MS + 1)).toBe(true)
    expect(needsKick(1_000, 0, 1_000 + ALIVE_STALE_MS - 1)).toBe(false)
    expect(needsKick(null, 1_000, 1_000 + KICK_EVERY_MS - 1)).toBe(false)
  })
  test('the turn-start map keeps at most MAX_PENDING entries, oldest dropped first', () => {
    const map = new Map<string, number>()
    for (let i = 0; i < MAX_PENDING + 3; i += 1) remember(map, 't' + i, i)
    expect(map.size).toBe(MAX_PENDING)
    expect(map.has('t0')).toBe(false)
    expect(map.has('t' + (MAX_PENDING + 2))).toBe(true)
  })
})

describe('engine', () => {
  test('a main turn writes one spool record with the byte range and kicks the worker once', async ($, on) => {
    const w = engine(on)
    await startTurn($, 't1', 'why does the build fail')
    w.sizes.set(MAIN, 4000)
    await endTurn($, 't1')
    const [path, text] = [...w.writes.entries()][0] as [string, string]
    expect(path).toBe(SPOOL + '/' + spoolName(w.now.t, 't1'))
    expect(JSON.parse(text)).toEqual({ v: 1, sessionId: 's1', agentId: null, turnId: 't1', transcriptPath: MAIN, startSize: 1000, endSize: 4000, root: '/work', profile: 'locals-mlx', endedAt: w.now.t })
    expect(w.runs.length).toBe(1)
    expect(w.runs[0]?.slice(0, 4)).toEqual(['uv', 'run', '--script', '--quiet'])
    expect(w.runs[0]?.at(-1)).toBe('--kick')
    await startTurn($, 't2', 'and the second question')
    await endTurn($, 't2')
    expect(w.writes.size).toBe(2)
    expect(w.runs.length).toBe(1)
  })

  test('a heartbeat turn and an interrupted turn write nothing', async ($, on) => {
    const w = engine(on)
    await startTurn($, 't1', '[janitor-heartbeat]\n/x/dispatcher-stub.py')
    await endTurn($, 't1')
    await startTurn($, 't2', 'a real question')
    await endTurn($, 't2', { isAborted: true, reason: 'aborted' })
    await startTurn($, 't3', 'another question')
    await endTurn($, 't3', { reason: 'error' })
    expect(w.writes.size).toBe(0)
    expect(w.runs.length).toBe(0)
  })

  test('a subagent turn measures its own transcript and records the main path and its agentId', async ($, on) => {
    const w = engine(on)
    w.sizes.set(SUB, 50)
    await startTurn($, 't9', 'Count the files.', 'a1')
    w.sizes.set(SUB, 900)
    await endTurn($, 't9', { agentId: 'a1' })
    const record = JSON.parse([...w.writes.values()][0] as string)
    expect(record).toEqual(expect.objectContaining({ agentId: 'a1', transcriptPath: MAIN, startSize: 50, endSize: 900 }))
  })

  test('a fresh alive file means a worker runs, so no kick', async ($, on) => {
    const w = engine(on)
    w.alive.mtime = w.now.t - 1_000
    await startTurn($, 't1', 'a question here')
    await endTurn($, 't1')
    expect(w.writes.size).toBe(1)
    expect(w.runs.length).toBe(0)
  })

  test('a spool write or a kick that fails after the turn leaves the turn result as it was', async ($, on) => {
    const w = engine(on)
    await startTurn($, 't0', 'a question here')
    const ok = await endTurn($, 't0')
    w.now.t += 60_000
    w.fail.run = true
    await startTurn($, 't1', 'a second question')
    expect(await endTurn($, 't1')).toEqual(ok)
    expect(w.writes.size).toBe(2)
    w.now.t += 60_000
    w.fail.write = true
    await startTurn($, 't2', 'a third question')
    expect(await endTurn($, 't2')).toEqual(ok)
    expect(w.writes.size).toBe(2)
    expect(w.runs.length).toBe(1)
  })

  test('memory_distill_enabled false registers no hook', { options: { memory_distill_enabled: false } }, async ($, on) => {
    const w = engine(on)
    await startTurn($, 't1', 'a question here')
    await endTurn($, 't1')
    expect(w.writes.size).toBe(0)
  })
})
