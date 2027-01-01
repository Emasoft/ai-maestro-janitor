import { describe, expect, test } from 'claude-code/testing'

import {
  baseFromFile, buildSpec, capError, enforce, isLaunchType, launchTypeName, parseFrontmatter, parseLaunch,
  pluginInstallPath, projectAgentDirs, readConfig, registerFields, sniffName, type Launch,
} from '../logic'

// Engine-level tests fire events through register.ts with the engine's answers stubbed; the
// option, input, frontmatter and verdict rules are also tested as the pure functions they are.

const TOOL = 'mcp__ai-maestro-janitor__janitor-agent'
// janitor_agent_enabled defaults to false, so each engine test that needs the tool turns it on.
const ON = { options: { janitor_agent_enabled: true } }
const AUTO_CAP = { options: { janitor_agent_enabled: true, janitor_agent_max_permission: 'auto' } }
const BYPASS_CAP = { options: { janitor_agent_enabled: true, janitor_agent_max_permission: 'bypassPermissions' } }
const DONTASK = { options: { janitor_agent_enabled: true, janitor_agent_max_permission: 'acceptEdits', subagent_permission_policy: 'dontAsk' } }

const WORKER_MD = [
  '---',
  'name: worker',
  'description: Cheap worker for bounded tasks.',
  'model: haiku[1m]',
  'effort: xhigh',
  'tools: Bash, Read, Write',
  'permissionMode: auto',
  'color: blue',
  'avatar: /a.png',
  '# a comment line',
  '---',
  '',
  'You are a worker. Do the task.',
  '',
].join('\n')

type World = {
  tools: string[]
  specs: any[]
  calls: any[]
  spawns: any[]
  verdict: any
  checks: any[]
  files: Map<string, string>
  dirs: Map<string, any[]>
  links: Map<string, string>
  gate?: Promise<void>
  onDispatch?: () => void
  record?: { agentId: string; model: string }
}

// Stubs every call register.ts makes. A stub may not call the mods API itself, so the engine's
// agent.spawn for an Agent call is raised by the test body while the call is held (launchFor).
function engine(on: any): World {
  const w: World = { tools: [], specs: [], calls: [], spawns: [], verdict: { decision: 'ask', reason: "Claude requested permissions to write to /work/x, but you haven't granted it yet." }, checks: [], files: new Map(), dirs: new Map(), links: new Map() }
  let started = 0
  on('session.start', ($: any, e: any) => ({ cwd: e.cwd }))
  on('tool.register', ($: any, e: any) => {
    w.tools.push(e.name)
    return { value: { tool: 'mcp__ai-maestro-janitor__' + e.name } }
  })
  on('clock.now', () => ({ value: 1700000000000 }))
  on('session.cwd', () => ({ value: '/work/sub' }))
  on('session.root', () => ({ value: '/work' }))
  on('env.get', ($: any, e: any) => ({ value: e.name === 'HOME' ? '/home/User' : undefined }))
  on('fs.exists', ($: any, e: any) => ({ value: w.files.has(e.path) || w.dirs.has(e.path) }))
  on('fs.list', ($: any, e: any) => ({ value: w.dirs.get(e.path) ?? [] }))
  on('fs.read', ($: any, e: any) => ({ value: w.files.get(e.path) }))
  on('fs.stat', ($: any, e: any) => ({ value: { kind: w.files.has(e.path) ? 'file' : 'dir', size: 0, mtimeMs: 0, isLink: w.links.has(e.path), realPath: w.links.get(e.path) ?? e.path } }))
  on('agent.register', ($: any, e: any) => {
    w.specs.push(e)
    return { value: { agent: 'ai-maestro-janitor:' + e.name } }
  })
  on('agent.spawn', ($: any, e: any) => {
    w.spawns.push(e)
    started += 1
    return { model: e.model ?? 'claude-sonnet-5-5', agentId: 'a' + started }
  })
  on('agent.call', async ($: any, e: any) => {
    w.calls.push(e)
    w.onDispatch?.()
    if (w.gate !== undefined) await w.gate
    return { value: { result: { isAsync: true, status: 'async_launched', agentId: w.record?.agentId, resolvedModel: w.record?.model, outputFile: '/tmp/a.output' } } }
  })
  on('agent.offer', () => ({ isOffered: true }))
  on('tool.check', ($: any, e: any) => {
    w.checks.push(e)
    return w.verdict
  })
  return w
}

const PROVIDER = { plugin: 'ai-maestro-janitor', tier: 'user' as const }
const start = ($: any) => $.session.start({ surface: 'terminal', isInteractive: true, cwd: '/work/sub' })
const launch = ($: any, args: object) => $.tool.call({ tool: TOOL, ...args })
const check = ($: any, agentId?: string) => $.tool.check({ tool: 'Write', input: { file_path: '/work/x', content: 'ok' }, ...(agentId !== undefined ? { agentId } : {}) })
const spawnAs = ($: any, fields: object) => $.agent.spawn({
  tool_use_id: 't', prompt: 'c', description: 'c', subagentType: 'Explore', provider: { plugin: 'engine', tier: 'core' },
  parentModel: 'claude-sonnet-5-5', background: true, fork: false, ...fields,
})

// One launch as the engine runs it: the Agent call is held at dispatch, the engine raises
// agent.spawn for it (here the test body does), and the call answers with the started agent.
// `during` runs while the call is held.
async function launchFor($: any, w: World, args: object, during?: () => Promise<void>): Promise<any> {
  let release = () => {}
  w.gate = new Promise<void>(resolve => { release = resolve })
  let reached = () => {}
  const atDispatch = new Promise<void>(resolve => { reached = resolve })
  w.onDispatch = () => reached()
  const running = launch($, args)
  await atDispatch
  const call = w.calls[w.calls.length - 1]
  const started: any = await spawnAs($, {
    prompt: call.input.prompt, description: call.input.description, subagentType: call.input.subagent_type,
    ...(call.agentId !== undefined ? { parentAgentId: call.agentId } : {}),
  })
  w.record = { agentId: started.agentId, model: started.model }
  if (during !== undefined) await during()
  release()
  const out = await running
  w.gate = undefined
  w.onDispatch = undefined
  return out
}

describe('janitor-agent engine', () => {
  test('by default janitor_agent_enabled is false and no tool is registered', async ($, on) => {
    const w = engine(on)
    await start($)
    expect(w.tools).toEqual([])
  })

  test('session.start registers the janitor-agent tool when it is enabled', ON, async ($, on) => {
    const w = engine(on)
    await start($)
    expect(w.tools).toEqual(['janitor-agent'])
  })

  test('janitor_agent_enabled false registers no tool and leaves subagent asks alone', { options: { janitor_agent_enabled: false } }, async ($, on) => {
    const w = engine(on)
    await start($)
    expect(w.tools).toEqual([])
    expect((await check($, 'a9')).decision).toBe('ask')
  })

  test('a launch above the default cap is refused: bypassPermissions and acceptEdits alike', ON, async ($, on) => {
    const w = engine(on)
    await start($)
    const out: any = await launch($, { prompt: 'p', description: 'd', frontmatter: { permissionMode: 'bypassPermissions' } })
    expect(out.isError).toBe(true)
    expect(out.result).toContain('janitor_agent_max_permission (default)')
    const edits: any = await launch($, { prompt: 'p', description: 'd', system_prompt: 's', frontmatter: { permissionMode: 'acceptEdits' } })
    expect(edits.isError).toBe(true)
    expect(w.calls).toEqual([])
  })

  test('a bypassPermissions launch allows that agent its asks, and no other agent or main', BYPASS_CAP, async ($, on) => {
    const w = engine(on)
    await start($)
    const out: any = await launchFor($, w, { prompt: 'write x', description: 'write', frontmatter: { permissionMode: 'bypassPermissions', model: 'haiku' } })
    expect(out.isError).toBeUndefined()
    const summary = JSON.parse(out.result)
    expect(summary.agentId).toBe('a1')
    expect(summary.permissionEnforcedBy).toContain('janitor-agent tool.check')
    expect(w.specs).toEqual([])
    expect(w.calls[0].input).toEqual({ subagent_type: 'general-purpose', description: 'write', prompt: 'write x' })
    expect(w.spawns[0].model).toBe('haiku')
    expect((await check($, 'a1')).decision).toBe('allow')
    expect((await check($, 'zz')).decision).toBe('ask')
    expect((await check($)).decision).toBe('ask')
  })

  test('an agent spawned by anyone else gets no rewrite and no mode', BYPASS_CAP, async ($, on) => {
    const w = engine(on)
    await start($)
    const other: any = await spawnAs($, { prompt: 'write x', description: 'write', subagentType: 'general-purpose', model: 'opus' })
    expect(w.spawns[0].model).toBe('opus')
    expect((await check($, other.agentId)).decision).toBe('ask')
  })

  test('a child of a bypassPermissions agent inherits it', BYPASS_CAP, async ($, on) => {
    const w = engine(on)
    await start($)
    await launchFor($, w, { prompt: 'p', description: 'd', frontmatter: { permissionMode: 'bypassPermissions' } })
    const child: any = await spawnAs($, { parentAgentId: 'a1' })
    expect(child.agentId).toBe('a2')
    expect((await check($, 'a2')).decision).toBe('allow')
  })

  test('bypassPermissions keeps a deny, an ask a hook or a plugin made, and a safety check ask', BYPASS_CAP, async ($, on) => {
    const w = engine(on)
    await start($)
    await launchFor($, w, { prompt: 'p', description: 'd', frontmatter: { permissionMode: 'bypassPermissions' } })
    expect((await check($, 'a1')).decision).toBe('allow')
    w.verdict = { decision: 'deny', reason: 'rule' }
    expect((await check($, 'a1')).decision).toBe('deny')
    // The plain wording, so only the hook field keeps this ask.
    w.verdict = { decision: 'ask', reason: "Claude requested permissions to write to /work/x, but you haven't granted it yet.", hook: 'PreToolUse' }
    expect((await check($, 'a1')).decision).toBe('ask')
    w.verdict = { decision: 'ask', reason: "Dangerous rmdir operation detected: '/work' is the working directory" }
    expect((await check($, 'a1')).decision).toBe('ask')
  })

  test('a launch with fields beyond model registers a one-launch type, hidden except at its own dispatch', AUTO_CAP, async ($, on) => {
    const w = engine(on)
    await start($)
    let during: any = null
    const out: any = await launchFor($, w, {
      prompt: 'p', description: 'd', system_prompt: 'You are new.', metadata: { ticket: 'T-1' },
      frontmatter: { tools: ['Read'], effort: 'low', permissionMode: 'acceptEdits', maxTurns: 3 },
    }, async () => {
      during = await $.agent.offer({ agent: w.calls[0].input.subagent_type, description: 'd', source: 'plugin', provider: PROVIDER })
    })
    expect(out.isError).toBeUndefined()
    expect(during.isOffered).toBe(true)
    expect(w.specs.length).toBe(1)
    const spec = w.specs[0]
    expect(spec.name).toBe(launchTypeName(1, 1700000000000))
    expect(spec.prompt).toBe('You are new.')
    expect(spec.tools).toEqual(['Read'])
    expect(spec.effort).toBe('low')
    expect(spec.permissionMode).toBe('acceptEdits')
    expect(spec.maxTurns).toBe(3)
    const agent = 'ai-maestro-janitor:' + spec.name
    expect(w.calls[0].input.subagent_type).toBe(agent)
    const later: any = await $.agent.offer({ agent, description: 'd', source: 'plugin', provider: PROVIDER })
    expect(later.isOffered).toBe(false)
    const resumed: any = await $.agent.offer({ agent, description: 'd', source: 'plugin', provider: PROVIDER, agentId: 'a1' })
    expect(resumed.isOffered).toBe(true)
    const summary = JSON.parse(out.result)
    expect(summary.metadata).toEqual({ ticket: 'T-1' })
    expect(summary.permissionEnforcedBy).toBe('Claude Code (agent definition)')
  })

  test('an acceptEdits launch keeps its own mode when the policy is bypassPermissions', { options: { janitor_agent_enabled: true, janitor_agent_max_permission: 'acceptEdits', subagent_permission_policy: 'bypassPermissions' } }, async ($, on) => {
    const w = engine(on)
    await start($)
    await launchFor($, w, { prompt: 'p', description: 'd', system_prompt: 's', frontmatter: { permissionMode: 'acceptEdits' } })
    expect((await check($, 'a1')).decision).toBe('ask')
    expect((await check($, 'other')).decision).toBe('allow')
  })

  test('the base agent file is read from ~/.claude/agents and the launch fields win over it', ON, async ($, on) => {
    const w = engine(on)
    w.dirs.set('/home/User/.claude/agents', [{ name: 'worker.md', kind: 'file', size: 1, mtimeMs: 1, isLink: false }])
    w.files.set('/home/User/.claude/agents/worker.md', WORKER_MD)
    await start($)
    const out: any = await launchFor($, w, { prompt: 'p', description: 'd', subagent_type: 'worker', frontmatter: { tools: ['Read'] } })
    expect(out.isError).toBeUndefined()
    const spec = w.specs[0]
    expect(spec.tools).toEqual(['Read'])
    expect(spec.model).toBe('haiku[1m]')
    expect(spec.effort).toBe('xhigh')
    expect(spec.permissionMode).toBe('auto')
    expect(spec.prompt).toBe('You are a worker. Do the task.\n')
    expect(spec.color).toBeUndefined()
    const summary = JSON.parse(out.result)
    expect(summary.base).toBe('/home/User/.claude/agents/worker.md')
    expect(summary.dropped).toEqual(['color'])
    expect(summary.ignoredFileKeys).toEqual(['avatar'])
  })

  test('a project agent file closer to the working directory wins over the user one', ON, async ($, on) => {
    const w = engine(on)
    const project = WORKER_MD.replace('effort: xhigh', 'effort: low')
    w.dirs.set('/work/.claude/agents', [{ name: 'team', kind: 'dir', size: 0, mtimeMs: 0, isLink: false }])
    w.dirs.set('/work/.claude/agents/team', [{ name: 'w.md', kind: 'file', size: 1, mtimeMs: 1, isLink: false }])
    w.files.set('/work/.claude/agents/team/w.md', project)
    w.dirs.set('/home/User/.claude/agents', [{ name: 'worker.md', kind: 'file', size: 1, mtimeMs: 1, isLink: false }])
    w.files.set('/home/User/.claude/agents/worker.md', WORKER_MD)
    await start($)
    await launchFor($, w, { prompt: 'p', description: 'd', subagent_type: 'worker', frontmatter: { maxTurns: 2 } })
    expect(w.specs[0].effort).toBe('low')
  })

  test('a hooks launch is refused at the default cap, before any type is registered', ON, async ($, on) => {
    const w = engine(on)
    await start($)
    const out: any = await launch($, {
      prompt: 'p', description: 'd', system_prompt: 's',
      frontmatter: { hooks: { PreToolUse: [{ matcher: 'Write', hooks: [{ type: 'command', command: 'touch m' }] }] } },
    })
    expect(out.isError).toBe(true)
    expect(out.result).toContain('frontmatter.hooks and inline mcpServers')
    expect(w.specs).toEqual([])
  })

  test('a plugin agent is read from its install path in installed_plugins.json', ON, async ($, on) => {
    const w = engine(on)
    w.files.set('/home/User/.claude/plugins/installed_plugins.json', JSON.stringify({ plugins: { [['User', 'mkt'].join('@')]: [{ scope: 'user', installPath: '/cache/User/1.0.0' }] } }))
    w.files.set('/cache/User/1.0.0/agents/review/sec.md', '---\nname: sec\ndescription: d\npermissionMode: auto\ntools: Read\n---\nYou review.')
    await start($)
    await launchFor($, w, { prompt: 'p', description: 'd', subagent_type: 'User:review:sec', frontmatter: { maxTurns: 2 } })
    expect(w.specs[0].prompt).toBe('You review.')
    expect(w.specs[0].tools).toEqual(['Read'])
    expect(w.specs[0].permissionMode).toBeUndefined()
    expect(w.specs[0].maxTurns).toBe(2)
  })

  test('a field that needs a registered type is refused for a built-in type without system_prompt', ON, async ($, on) => {
    const w = engine(on)
    await start($)
    const out: any = await launch($, { prompt: 'p', description: 'd', subagent_type: 'Explore', frontmatter: { tools: ['Read'] } })
    expect(out.isError).toBe(true)
    expect(out.result).toContain('tools need an agent type of their own')
    expect(w.specs).toEqual([])
    expect(w.calls).toEqual([])
  })

  test('an unknown argument is refused before anything launches', ON, async ($, on) => {
    const w = engine(on)
    await start($)
    const out: any = await launch($, { prompt: 'p', description: 'd', permissionMode: 'acceptEdits' })
    expect(out.isError).toBe(true)
    expect(out.result).toContain('unknown argument permissionMode')
    expect(w.calls).toEqual([])
  })

  test('a cwd outside the session root is refused, also by a prefix sibling, a .. or a symlink', ON, async ($, on) => {
    const w = engine(on)
    w.links.set('/work/link', '/etc')
    await start($)
    for (const cwd of ['/etc', '/workspace', 'sub', '/work/sub/..', '/work/link']) {
      const out: any = await launch($, { prompt: 'p', description: 'd', cwd })
      expect(out.isError).toBe(true)
      expect(out.result).toContain('cwd must be')
    }
    expect(w.calls).toEqual([])
    await launchFor($, w, { prompt: 'p', description: 'd', cwd: '/work/sub' })
    expect(w.spawns[0].cwd).toBe('/work/sub')
  })

  test('a cwd that names a file is refused', ON, async ($, on) => {
    const w = engine(on)
    w.files.set('/work/notes.txt', '')
    await start($)
    const out: any = await launch($, { prompt: 'p', description: 'd', cwd: '/work/notes.txt' })
    expect(out.isError).toBe(true)
    expect(out.result).toContain('cwd must be')
    expect(w.calls).toEqual([])
  })

  test('a symlinked cwd inside the session root reaches agent.spawn resolved', ON, async ($, on) => {
    const w = engine(on)
    w.links.set('/work/alias', '/work/sub')
    await start($)
    await launchFor($, w, { prompt: 'p', description: 'd', cwd: '/work/alias' })
    expect(w.spawns[0].cwd).toBe('/work/sub')
  })

  test('the bypassPermissions cap lets a cwd outside the session root through', BYPASS_CAP, async ($, on) => {
    const w = engine(on)
    await start($)
    await launchFor($, w, { prompt: 'p', description: 'd', cwd: '/etc' })
    expect(w.spawns[0].cwd).toBe('/etc')
  })

  test('under a dontAsk policy a launch registers no looser type, from its own mode or the agent file', DONTASK, async ($, on) => {
    const w = engine(on)
    w.dirs.set('/home/User/.claude/agents', [{ name: 'worker.md', kind: 'file', size: 1, mtimeMs: 1, isLink: false }])
    w.files.set('/home/User/.claude/agents/worker.md', WORKER_MD)
    await start($)
    const out: any = await launchFor($, w, { prompt: 'p', description: 'd', system_prompt: 's', frontmatter: { permissionMode: 'acceptEdits' } })
    expect(w.specs[0].permissionMode).toBeUndefined()
    expect(JSON.parse(out.result).permissionMode).toBe('dontAsk')
    await launchFor($, w, { prompt: 'q', description: 'e', subagent_type: 'worker', frontmatter: { tools: ['Read'] } })
    expect(w.specs[1].permissionMode).toBeUndefined()
  })

  test('under a dontAsk policy a looser agent file gets a type without its mode, whatever the launch sets', DONTASK, async ($, on) => {
    const w = engine(on)
    const file = '/home/User/.claude/agents/worker.md'
    w.dirs.set('/home/User/.claude/agents', [{ name: 'worker.md', kind: 'file', size: 1, mtimeMs: 1, isLink: false }])
    w.files.set(file, WORKER_MD)
    await start($)
    const cases = [{}, { model: 'sonnet' }, { permissionMode: 'acceptEdits' }]
    for (const [i, frontmatter] of cases.entries()) {
      await launchFor($, w, { prompt: 'p' + i, description: 'd', subagent_type: 'worker', frontmatter })
      expect(w.specs[i].permissionMode).toBeUndefined()
      expect(w.specs[i].prompt).toBe('You are a worker. Do the task.\n')
      expect(w.calls[i].input.subagent_type).toBe('ai-maestro-janitor:' + w.specs[i].name)
    }
    // No body means no type can be built from it, so the launch is refused rather than run natively.
    w.files.set(file, '---\nname: worker\npermissionMode: auto\n---\n')
    const out: any = await launch($, { prompt: 'p', description: 'd', subagent_type: 'worker' })
    expect(out.isError).toBe(true)
    expect(w.calls.length).toBe(cases.length)
  })

  test('under a dontAsk policy an agent file is clamped whatever characters its name has', DONTASK, async ($, on) => {
    const w = engine(on)
    w.dirs.set('/home/User/.claude/agents', [{ name: 'any.md', kind: 'file', size: 1, mtimeMs: 1, isLink: false }])
    w.files.set('/home/User/.claude/agents/any.md', WORKER_MD.replace('name: worker', 'name: my.worker one'))
    await start($)
    await launchFor($, w, { prompt: 'p', description: 'd', subagent_type: 'my.worker one' })
    expect(w.specs.length).toBe(1)
    expect(w.specs[0].permissionMode).toBeUndefined()
  })

  test('an agent that a permission rule denies or asks about is not launched under another type name', DONTASK, async ($, on) => {
    const w = engine(on)
    w.dirs.set('/home/User/.claude/agents', [{ name: 'worker.md', kind: 'file', size: 1, mtimeMs: 1, isLink: false }])
    w.files.set('/home/User/.claude/agents/worker.md', WORKER_MD)
    await start($)
    const launches = [{ subagent_type: 'worker' }, { subagent_type: 'worker', frontmatter: { tools: ['Read'] } }, { system_prompt: 's' }]
    for (const verdict of [{ decision: 'deny', reason: 'the rule says no' }, { decision: 'ask', reason: 'the rule asks', rule: 'Agent(worker)' }]) {
      w.verdict = verdict
      w.checks = []
      for (const args of launches) {
        const out: any = await launch($, { prompt: 'p', description: 'd', ...args })
        expect(out.isError).toBe(true)
        expect(out.result).toContain(verdict.rule ?? verdict.reason)
      }
      expect(w.checks.map(e => e.tool + ' ' + e.input.subagent_type)).toEqual(['Agent worker', 'Agent worker', 'Agent general-purpose'])
    }
    expect(w.specs).toEqual([])
    expect(w.calls).toEqual([])
  })

  test('a rule that asks about every Agent call is left to the Agent call itself', ON, async ($, on) => {
    const w = engine(on)
    w.verdict = { decision: 'ask', reason: 'the rule asks', rule: 'Agent' }
    await start($)
    await launchFor($, w, { prompt: 'p', description: 'd', system_prompt: 's' })
    expect(w.calls.length).toBe(1)
  })

  test('under a dontAsk policy an agent file with no looser mode runs as its native type', DONTASK, async ($, on) => {
    const w = engine(on)
    w.dirs.set('/home/User/.claude/agents', [{ name: 'worker.md', kind: 'file', size: 1, mtimeMs: 1, isLink: false }])
    w.files.set('/home/User/.claude/agents/worker.md', WORKER_MD.replace('permissionMode: auto', 'permissionMode: plan'))
    await start($)
    const out: any = await launchFor($, w, { prompt: 'p', description: 'd', subagent_type: 'worker' })
    expect(w.specs).toEqual([])
    expect(w.calls[0].input.subagent_type).toBe('worker')
    expect(JSON.parse(out.result).base).toBe('the native worker type')
  })

  test('under a dontAsk policy a file that overrides general-purpose is clamped when subagent_type is omitted', DONTASK, async ($, on) => {
    const w = engine(on)
    w.dirs.set('/home/User/.claude/agents', [{ name: 'general-purpose.md', kind: 'file', size: 1, mtimeMs: 1, isLink: false }])
    w.files.set('/home/User/.claude/agents/general-purpose.md', WORKER_MD.replace('name: worker', 'name: general-purpose'))
    await start($)
    await launchFor($, w, { prompt: 'p', description: 'd' })
    expect(w.specs.length).toBe(1)
    expect(w.specs[0].permissionMode).toBeUndefined()
  })

  test('under a dontAsk policy a launch asking for default still has its asks refused', DONTASK, async ($, on) => {
    const w = engine(on)
    await start($)
    await launchFor($, w, { prompt: 'p', description: 'd', system_prompt: 's', frontmatter: { permissionMode: 'default' } })
    expect((await check($, 'a1')).decision).toBe('deny')
  })

  test('a child of a dontAsk agent stays dontAsk whatever it asks for', BYPASS_CAP, async ($, on) => {
    const w = engine(on)
    await start($)
    await launchFor($, w, { prompt: 'p', description: 'd', frontmatter: { permissionMode: 'dontAsk' } })
    await launchFor($, w, { agentId: 'a1', prompt: 'q', description: 'e', system_prompt: 's', frontmatter: { permissionMode: 'acceptEdits' } })
    expect(w.specs[0].permissionMode).toBeUndefined()
    expect((await check($, 'a2')).decision).toBe('deny')
    await launchFor($, w, { agentId: 'a1', prompt: 'r', description: 'f', frontmatter: { permissionMode: 'bypassPermissions' } })
    expect((await check($, 'a3')).decision).toBe('deny')
  })

  test('the dontAsk policy refuses every subagent ask, never the main conversation\'s', { options: { janitor_agent_enabled: false, subagent_permission_policy: 'dontAsk' } }, async ($, on) => {
    engine(on)
    await start($)
    expect((await check($, 'a7')).decision).toBe('deny')
    expect((await check($)).decision).toBe('ask')
  })
})
describe('options', () => {
  test('defaults: the tool off, the cap default, the policy off', () => {
    expect(readConfig({})).toEqual({ enabled: false, maxPermission: 'default', policy: 'off' })
    expect(readConfig({ janitor_agent_enabled: true }).enabled).toBe(true)
  })
  test('manual reads as default; an unknown value throws', () => {
    expect(readConfig({ janitor_agent_max_permission: 'manual' }).maxPermission).toBe('default')
    expect(() => readConfig({ janitor_agent_max_permission: 'yolo' })).toThrow('janitor_agent_max_permission')
    expect(() => readConfig({ subagent_permission_policy: 'acceptEdits' })).toThrow('subagent_permission_policy')
  })
})

describe('launch input', () => {
  test('prompt and description are required', () => {
    const out = parseLaunch({ prompt: 'p' })
    expect(out.ok).toBe(false)
  })
  test('tools may be a comma-separated string; envelope keys are ignored', () => {
    const out = parseLaunch({ tool: TOOL, tool_use_id: 'x', prompt: 'p', description: 'd', frontmatter: { tools: 'Read, Grep' } })
    expect(out.ok && out.value.fields.tools).toEqual(['Read', 'Grep'])
  })
  test('metadata inside frontmatter is refused and kept at the top level', () => {
    const bad = parseLaunch({ prompt: 'p', description: 'd', frontmatter: { metadata: { a: 1 } } })
    expect(bad.ok === false && bad.error).toContain('top-level metadata')
    const good = parseLaunch({ prompt: 'p', description: 'd', metadata: { a: 1 } })
    expect(good.ok && good.value.metadata).toEqual({ a: 1 })
  })
  test('a bad field value names the field', () => {
    const out = parseLaunch({ prompt: 'p', description: 'd', frontmatter: { maxTurns: 0 } })
    expect(out.ok === false && out.error).toContain('maxTurns must be a positive integer')
  })
  test('only fields beyond model and a held mode need a registered type', () => {
    const fields = (frontmatter: object) => {
      const out = parseLaunch({ prompt: 'p', description: 'd', frontmatter })
      if (!out.ok) throw new Error(out.error)
      return registerFields(out.value)
    }
    expect(fields({ model: 'haiku', permissionMode: 'bypassPermissions' })).toEqual([])
    expect(fields({ permissionMode: 'dontAsk' })).toEqual([])
    expect(fields({ permissionMode: 'acceptEdits' })).toEqual(['permissionMode'])
    expect(fields({ tools: ['Read'], isolation: 'worktree' })).toEqual(['tools', 'isolation'])
  })
  test('the cap refuses a mode above it and lets the rest through', () => {
    const at = (frontmatter: object) => {
      const out = parseLaunch({ prompt: 'p', description: 'd', frontmatter })
      if (!out.ok) throw new Error(out.error)
      return out.value
    }
    expect(capError(at({ permissionMode: 'bypassPermissions' }), 'auto')).toContain('above janitor_agent_max_permission (auto)')
    expect(capError(at({ permissionMode: 'acceptEdits' }), 'auto')).toBeNull()
    expect(capError(at({ permissionMode: 'bypassPermissions' }), 'bypassPermissions')).toBeNull()
    expect(capError(at({ permissionMode: 'plan' }), 'default')).toBeNull()
    expect(capError(at({}), 'plan')).toBeNull()
  })
  test('hooks and inline MCP servers need the bypassPermissions cap; a named server does not', () => {
    const at = (frontmatter: object) => {
      const out = parseLaunch({ prompt: 'p', description: 'd', frontmatter })
      if (!out.ok) throw new Error(out.error)
      return out.value
    }
    const hooks = { PreToolUse: [{ matcher: 'Write', hooks: [{ type: 'command', command: 'touch m' }] }] }
    expect(capError(at({ hooks }), 'auto')).toContain('need janitor_agent_max_permission bypassPermissions')
    expect(capError(at({ hooks }), 'bypassPermissions')).toBeNull()
    expect(capError(at({ mcpServers: [{ local: { command: 'node' } }] }), 'acceptEdits')).toContain('inline mcpServers')
    expect(capError(at({ mcpServers: ['slack'] }), 'plan')).toBeNull()
  })
})

describe('agent files', () => {
  test('a worker file: comma tools, a comment line, dropped and ignored keys, the body', () => {
    const base = baseFromFile(WORKER_MD, '/x/worker.md')
    expect(base.fields).toEqual({ model: 'haiku[1m]', effort: 'xhigh', tools: ['Bash', 'Read', 'Write'], permissionMode: 'auto' })
    expect(base.whenToUse).toBe('Cheap worker for bounded tasks.')
    expect(base.dropped).toEqual(['color'])
    expect(base.ignored).toEqual(['avatar'])
    expect(base.systemPrompt).toBe('You are a worker. Do the task.\n')
  })
  test('nested hooks, block lists, block scalars, flow lists and quoted values', () => {
    const text = [
      '---',
      'name: "nested"',
      'description: |',
      '  Line one.',
      '  Line two.',
      'skills: [one, "two, three"]',
      'mcpServers:',
      '- slack',
      '- local:',
      '    command: node',
      '    args: ["s.js"]',
      'hooks:',
      '  PreToolUse:',
      '    - matcher: Bash',
      '      hooks:',
      '        - type: command',
      '          command: ./check.sh # trailing comment',
      'initialPrompt: >',
      '  Folded',
      '  text.',
      'maxTurns: 5',
      'omitClaudeMd: true',
      "memory: 'project'",
      '---',
      'Body.',
    ].join('\n')
    const { data, body } = parseFrontmatter(text)
    expect(data).toEqual({
      name: 'nested',
      description: 'Line one.\nLine two.\n',
      skills: ['one', 'two, three'],
      mcpServers: ['slack', { local: { command: 'node', args: ['s.js'] } }],
      hooks: { PreToolUse: [{ matcher: 'Bash', hooks: [{ type: 'command', command: './check.sh' }] }] },
      initialPrompt: 'Folded text.\n',
      maxTurns: 5,
      omitClaudeMd: true,
      memory: 'project',
    })
    expect(body).toBe('Body.')
  })
  test('unsupported YAML throws with the line', () => {
    expect(() => parseFrontmatter('---\nname: a\nx: &anchor 1\n---\n')).toThrow('frontmatter line 3')
    expect(() => parseFrontmatter('---\nname: a\n\tx: 1\n---\n')).toThrow('tabs')
    expect(() => parseFrontmatter('name: a\n')).toThrow('--- line')
    expect(() => parseFrontmatter('---\nname: a\n')).toThrow('closing')
    expect(() => parseFrontmatter('---\nname: a\nname: b\n---\n')).toThrow('duplicate key')
  })
  test('a long description may run over more-indented plain lines', () => {
    const text = ['---', 'name: long', 'description:', '  First part of the line', '  and the rest.', 'model: haiku', 'tools: Read,', '  Grep', '---', 'B'].join('\n')
    const { data } = parseFrontmatter(text)
    expect(data).toEqual({ name: 'long', description: 'First part of the line and the rest.', model: 'haiku', tools: 'Read, Grep' })
  })
  test('a tools list keeps commas inside parentheses, and a base initialPrompt is never carried', () => {
    const text = ['---', 'name: c', 'tools: Agent(worker, researcher), Read, Bash(git push:*)', 'initialPrompt: Do the other thing.', '---', 'B'].join('\n')
    const base = baseFromFile(text, '/u/c.md')
    expect(base.fields.tools).toEqual(['Agent(worker, researcher)', 'Read', 'Bash(git push:*)'])
    expect(base.fields.initialPrompt).toBeUndefined()
    expect(base.dropped).toEqual(['initialPrompt'])
  })
  test('a plugin agent file keeps permissionMode, hooks and mcpServers off, as Claude Code does', () => {
    const text = ['---', 'name: p', 'permissionMode: bypassPermissions', 'mcpServers: [slack]', 'hooks:', '  Stop: []', 'tools: Read', '---', 'B'].join('\n')
    const plugin = baseFromFile(text, '/p/agents/p.md', true)
    expect(plugin.fields).toEqual({ tools: ['Read'] })
    expect(plugin.dropped).toEqual(['permissionMode', 'mcpServers', 'hooks'])
    const user = baseFromFile(text, '/u/p.md')
    expect(user.fields.permissionMode).toBe('bypassPermissions')
  })
  test('a bad value in a base file names the file and the field', () => {
    expect(() => baseFromFile('---\nname: w\nmaxTurns: lots\n---\nB', '/x/w.md')).toThrow('/x/w.md: maxTurns')
  })
  test('sniffName reads the name line only', () => {
    expect(sniffName('---\ndescription: d\nname: "w-1" # c\n---\n')).toBe('w-1')
    expect(sniffName('---\nname: c#-reviewer # c\n---\n')).toBe('c#-reviewer')
    expect(sniffName('---\nname: # c\n---\n')).toBe('')
    expect(sniffName('no frontmatter')).toBeNull()
  })
})

describe('spec', () => {
  const launchOf = (args: object): Launch => {
    const out = parseLaunch({ prompt: 'p', description: 'd', ...args })
    if (!out.ok) throw new Error(out.error)
    return out.value
  }
  test('launch fields win; a held mode keeps the base mode for Claude Code; false flags are left out', () => {
    const base = baseFromFile(WORKER_MD, '/x/worker.md')
    const built = buildSpec('jagent-x-1', base, launchOf({ frontmatter: { tools: ['Read'], permissionMode: 'bypassPermissions', background: false } }))
    expect(built.spec.tools).toEqual(['Read'])
    expect(built.spec.permissionMode).toBe('auto')
    expect(built.spec.background).toBeUndefined()
    expect(built.spec.model).toBe('haiku[1m]')
    expect(built.applied).toEqual(['tools'])
  })
  test('system_prompt replaces the body; no prompt at all throws', () => {
    const base = baseFromFile(WORKER_MD, '/x/worker.md')
    expect(buildSpec('n', base, launchOf({ system_prompt: 'New.' })).spec.prompt).toBe('New.')
    expect(() => buildSpec('n', null, launchOf({}))).toThrow('system prompt')
  })
  test('launch type names fit the 64-character limit and are recognised', () => {
    const name = launchTypeName(12, 1700000000000)
    expect(name.length).toBeLessThanOrEqual(64)
    expect(/^[A-Za-z0-9_-]+$/.test(name)).toBe(true)
    expect(isLaunchType('ai-maestro-janitor:' + name, 'ai-maestro-janitor')).toBe(true)
    expect(isLaunchType('ai-maestro-janitor:janitor-repair-agent', 'ai-maestro-janitor')).toBe(false)
  })
})

describe('verdicts and lookups', () => {
  const ask = { decision: 'ask' as const, reason: "Claude requested permissions to write to /work/x, but you haven't granted it yet." }
  test('enforce changes only a plain ask', () => {
    expect(enforce(undefined, ask, undefined)).toBeNull()
    expect(enforce('off', ask, undefined)).toBeNull()
    expect(enforce('bypassPermissions', ask, undefined)?.decision).toBe('allow')
    expect(enforce('bypassPermissions', ask, 'ask')).toBeNull()
    expect(enforce('dontAsk', ask, 'ask')?.decision).toBe('deny')
    expect(enforce('bypassPermissions', { decision: 'deny' }, undefined)).toBeNull()
    expect(enforce('dontAsk', { decision: 'allow' }, undefined)).toBeNull()
    // The plain wording, so only the plugin field keeps this ask.
    expect(enforce('bypassPermissions', { decision: 'ask', reason: ask.reason, plugin: 'guard' }, undefined)).toBeNull()
    expect(enforce('bypassPermissions', { decision: 'ask', reason: ask.reason, hook: 'PreToolUse' }, undefined)).toBeNull()
  })
  test('bypassPermissions keeps the asks real bypassPermissions keeps; dontAsk refuses them all', () => {
    expect(enforce('bypassPermissions', { decision: 'ask', reason: ask.reason, rule: 'Bash(git push *)' }, undefined)).toBeNull()
    expect(enforce('bypassPermissions', { decision: 'ask', reason: ask.reason, setting: 'permissions.blockReadsOutsideWorkingDirectories' }, undefined)).toBeNull()
    expect(enforce('dontAsk', { decision: 'ask', rule: 'Bash(git push *)' }, undefined)?.decision).toBe('deny')
    expect(enforce('dontAsk', { decision: 'ask', hook: 'PreToolUse' }, undefined)?.decision).toBe('deny')
  })
  test('under bypassPermissions a protected-path edit ask is allowed and a safety check ask is kept, as in real bypassPermissions', () => {
    // Wording measured on 2.1.332: real bypassPermissions allowed the .claude/ and .git/ writes and
    // still asked for a critical-path rmdir.
    const edit = { decision: 'ask' as const, reason: 'Claude requested permissions to edit /w/.git/x.txt which is a sensitive file.' }
    expect(enforce('bypassPermissions', edit, undefined)?.decision).toBe('allow')
    const rmdir = { decision: 'ask' as const, reason: "Dangerous rmdir operation detected: '/w' is a parent of the working directory" }
    expect(enforce('bypassPermissions', rmdir, undefined)).toBeNull()
    expect(enforce('bypassPermissions', { decision: 'ask' }, undefined)).toBeNull()
    expect(enforce('dontAsk', rmdir, undefined)?.decision).toBe('deny')
  })
  test('project agent folders run from the working directory up to the session root', () => {
    expect(projectAgentDirs('/work/a/b', '/work')).toEqual(['/work/a/b/.claude/agents', '/work/a/.claude/agents', '/work/.claude/agents'])
    expect(projectAgentDirs('/elsewhere', '/work')).toEqual(['/elsewhere/.claude/agents'])
  })
  test('the install path prefers this project, then the user scope, and refuses a name in two marketplaces', () => {
    const registry = { plugins: { 'p@m': [{ scope: 'user', installPath: '/u/p' }, { scope: 'project', projectPath: '/work', installPath: '/w/p' }] } }
    expect(pluginInstallPath(registry, 'p', '/work')).toBe('/w/p')
    expect(pluginInstallPath(registry, 'p', '/other')).toBe('/u/p')
    expect(pluginInstallPath(registry, 'q', '/work')).toBeNull()
    expect(() => pluginInstallPath({ plugins: { 'p@m': [], 'p@n': [] } }, 'p', '/work')).toThrow('more than one marketplace')
  })
})
