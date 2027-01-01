import type { EngineInterface, Register } from 'claude-code'

// Throwaway probe mod for TRDD-M7RALXUW. Measurement only: every call and its result goes to LOG.
// LOG sits OUTSIDE the plugin folder on purpose: --plugin-dir watches the plugin folder, so a log
// written inside it could trigger hot reloads and corrupt the reload counter of probe P1.
const LOG = '<repo>/samples_dev/mods-probe/probe.log'
// A fresh id per module instance: a new id after /reload-plugins proves register() ran again.
const MODULE_ID = crypto.randomUUID().slice(0, 8)
const COMMANDS = ['probe-clear', 'probe-reload', 'probe-model', 'probe-submit', 'probe-esc', 'probe-spawn', 'probe-cron', 'probe-cronlist', 'probe-crondel', 'probe-inhook']

// $.fs.write replaces the whole file, so append = read + write, serialized through one chain.
let chain: Promise<void> = Promise.resolve()
// Set by /probe-esc; the next aborted main-loop turn arms the two P2b submits.
let escArmed = false

async function appendLine($: EngineInterface, msg: string): Promise<void> {
  const ts = new Date(await $.clock.now()).toISOString()
  const prev = (await $.fs.exists(LOG)) ? String(await $.fs.read(LOG)) : ''
  await $.fs.write(LOG, prev + ts + ' [' + MODULE_ID + '] ' + msg + '\n')
}

function log($: EngineInterface, msg: string): Promise<void> {
  chain = chain.then(() => appendLine($, msg)).catch(() => undefined)
  return chain
}

function show(v: unknown): string {
  let s: string
  try { s = JSON.stringify(v) ?? String(v) } catch { s = String(v) }
  return s.length > 700 ? s.slice(0, 700) + '...' : s
}

function errText(err: unknown): string {
  return err instanceof Error ? 'ERROR ' + err.name + ': ' + err.message : 'ERROR ' + show(err)
}

// Runs a slash command outside any hook (from a timer), logging before, the resolved value, or the rejection.
async function runCmd($: EngineInterface, command: string, args: string): Promise<void> {
  await log($, 'CALL $.command.run ' + show({ command, args }) + ' sessionId=' + (await $.session.id()) + ' model=' + (await $.session.model()))
  try {
    const r = await $.command.run({ command, args })
    await log($, 'RESULT $.command.run ' + command + ' -> ' + show(r) + ' sessionId=' + (await $.session.id()) + ' model=' + (await $.session.model()))
  } catch (err) {
    await log($, 'REJECT $.command.run ' + command + ' -> ' + errText(err))
  }
}

async function submit($: EngineInterface, label: string): Promise<void> {
  const text = label + ' probe: reply with just the word ok'
  await log($, 'CALL $.prompt.submit ' + show({ text }))
  try {
    const r = await $.prompt.submit({ text })
    await log($, 'RESULT $.prompt.submit ' + label + ' -> ' + show(r))
  } catch (err) {
    await log($, 'REJECT $.prompt.submit ' + label + ' -> ' + errText(err))
  }
}

async function spawnAgent($: EngineInterface): Promise<void> {
  const input = { prompt: 'P3-AGENT probe: reply with just the word ok', description: 'mods probe agent', model: 'haiku' }
  await log($, 'CALL $.agent.spawn ' + show(input) + ' turns=' + (await $.session.turns()))
  try {
    const r = await $.agent.spawn(input)
    await log($, 'RESULT $.agent.spawn -> ' + show(r) + ' turns=' + (await $.session.turns()))
  } catch (err) {
    await log($, 'REJECT $.agent.spawn -> ' + errText(err))
  }
}

async function callTool($: EngineInterface, input: { tool: string } & Record<string, unknown>): Promise<void> {
  await log($, 'CALL $.tool.call ' + show(input))
  try {
    const r = await $.tool.call(input as Parameters<EngineInterface['tool']['call']>[0])
    await log($, 'RESULT $.tool.call ' + input.tool + ' -> ' + show(r))
  } catch (err) {
    await log($, 'REJECT $.tool.call ' + input.tool + ' -> ' + errText(err))
  }
}

// Each probe command answers at once and does the real call 1.5 s later from a timer, because
// $.command.run is refused inside a hook the turn waits on, and a command hook is such a hook.
function later($: EngineInterface, ms: number, label: string, work: () => Promise<void>): void {
  $.clock.after(ms, () => {
    void log($, 'TIMER fired ' + label).then(work).catch((err: unknown) => log($, 'TIMER error ' + label + ' ' + errText(err)))
  })
}

async function onCommand($: EngineInterface, command: string, args: string): Promise<string> {
  const a = args.trim()
  switch (command) {
    case 'probe-clear': later($, 1500, command, () => runCmd($, 'clear', '')); break
    case 'probe-reload': later($, 1500, command, () => runCmd($, 'reload-plugins', '')); break
    case 'probe-model': later($, 1500, command, () => runCmd($, 'model', a)); break
    case 'probe-submit': later($, Number(a) > 0 ? Number(a) : 5000, command, () => submit($, 'P2A')); break
    case 'probe-esc': escArmed = true; break
    case 'probe-spawn': later($, 1500, command, () => spawnAgent($)); break
    case 'probe-cron': later($, 1500, command, () => callTool($, { tool: 'CronCreate', cron: '* * * * *', prompt: 'P2D-CRON probe: reply with just the word ok', recurring: false })); break
    case 'probe-cronlist': later($, 1500, command, () => callTool($, { tool: 'CronList' })); break
    case 'probe-crondel': later($, 1500, command, () => callTool($, { tool: 'CronDelete', id: a })); break
    case 'probe-inhook':
      // Deliberately inside the hook: records what the in-hook refusal looks like.
      try {
        const r = await $.command.run({ command: 'help', args: '' })
        await log($, 'RESULT in-hook $.command.run help -> ' + show(r))
      } catch (err) {
        await log($, 'REJECT in-hook $.command.run help -> ' + errText(err))
      }
      break
  }
  await log($, 'COMMAND ' + command + ' args=' + show(a) + ' answered')
  return command + ' scheduled (module ' + MODULE_ID + ')'
}

async function startSession($: EngineInterface, e: unknown): Promise<void> {
  const loads = Number((await $.store.get('loads')) ?? 0) + 1
  await $.store.set('loads', loads)
  const v = await $.session.version()
  await log($, 'SESSION.START load#' + loads + ' sessionId=' + (await $.session.id()) + ' model=' + (await $.session.model()) + ' cwd=' + (await $.session.cwd()) + ' version=' + show(v) + ' e=' + show(e))
  for (const name of COMMANDS) {
    try {
      await $.command.register({ name, description: 'mods-probe ' + name, argumentHint: '[arg]' })
    } catch (err) {
      await log($, 'command.register ' + name + ' failed ' + errText(err))
    }
  }
}

export const register: Register = (on) => {
  on('session.start', async ($, e, next) => {
    try { await startSession($, e) } catch (err) { await log($, 'session.start probe error ' + errText(err)) }
    return next(e)
  })

  on('session.end', async ($, e, next) => {
    await log($, 'SESSION.END ' + show(e))
    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    await log($, 'PROMPT.SUBMIT origin=' + show(e.origin) + ' text=' + show(e.text.slice(0, 200)) + ' command=' + show(e.command))
    const r = await next(e)
    await log($, 'PROMPT.SUBMIT next resolved ' + show(r))
    return r
  })

  on('turn.start', async ($, e, next) => {
    await log($, 'TURN.START turnId=' + e.turnId + ' agentId=' + show(e.agentId) + ' model=' + (await $.session.model()) + ' text=' + show(e.text.slice(0, 200)))
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    await log($, 'TURN.COMPLETE ' + show(e))
    const aborted = (e as { isAborted?: boolean }).isAborted === true
    if (escArmed && aborted && e.agentId === undefined) {
      escArmed = false
      await log($, 'P2B: aborted main turn seen; arming submits at +2000 and +30000 ms')
      later($, 2000, 'p2b-2s', () => submit($, 'P2B-2S'))
      later($, 30000, 'p2b-30s', () => submit($, 'P2B-30S'))
    }
    return next(e)
  })

  on('agent.spawn', async ($, e, next) => {
    await log($, 'AGENT.SPAWN in ' + show(e))
    const r = await next(e)
    await log($, 'AGENT.SPAWN out ' + show(r))
    return r
  })

  on('command.run', async ($, e, next) => {
    if (COMMANDS.includes(e.command)) return { text: await onCommand($, e.command, e.args) }
    await log($, 'COMMAND.RUN pass ' + show({ command: e.command, args: e.args, origin: e.origin }))
    const r = await next(e)
    await log($, 'COMMAND.RUN done ' + e.command + ' -> ' + show(r))
    return r
  })
}
