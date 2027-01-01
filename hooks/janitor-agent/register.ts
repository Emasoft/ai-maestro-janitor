import type { EngineInterface, Register } from 'claude-code'

import {
  baseFromFile, buildSpec, capError, dropLooserMode, enforce, isHeld, isLaunchType, isPlainAbsolute, isWithin, launchTypeName, MODES,
  parseLaunch, pendingKey, pluginInstallPath, projectAgentDirs, readConfig, registerFields, sniffName,
  type BaseAgent, type Config, type Enforcement, type Launch, type Mode,
} from './logic'

// janitor-agent (TRDD-3092LQ5N): a tool that launches a subagent with any agent-definition field
// set for that one launch, over the agent file's own frontmatter and the settings defaults, and a
// janitor-wide permission policy for every subagent. The routes below were measured on 2.1.332:
// reports_dev/mods-expert-developer-agent/20261127_074039+0100-janitor-agent-design.md.

const TOOL = 'mcp__ai-maestro-janitor__janitor-agent'
const MAX_SCAN_DEPTH = 4
const PATH_PART = /^[A-Za-z0-9_-]+$/
const PLUGIN_NAME = /^[A-Za-z0-9][A-Za-z0-9_.-]*$/

type Pending = { model?: string; cwd?: string; mode?: Enforcement }
type Answer = { result: string; isError?: true; context?: readonly string[] }

// agentId -> what tool.check applies to that subagent's asks. A child of a listed agent inherits it.
const enforced = new Map<string, Enforcement>()
// Launch key -> what agent.spawn applies to the Agent call janitor-agent raised (model, cwd, mode).
const pending = new Map<string, Pending>()
// One-launch types whose own Agent call is running. WHY: agent.offer hides them from the model,
// but hiding a type at its own dispatch fails the call (measured: "Agent type ... not found").
const dispatching = new Set<string>()
let launches = 0

const FIELD_SCHEMA = {
  description: { type: 'string', description: 'When to delegate to this agent: its listing line.' },
  tools: { type: 'array', items: { type: 'string' }, description: 'The only tools the subagent may call.' },
  disallowedTools: { type: 'array', items: { type: 'string' } },
  model: { type: 'string', description: 'An alias (haiku, sonnet, opus, fable), a full model id, or inherit.' },
  effort: { type: ['string', 'integer'], description: 'low, medium, high, xhigh, max, or a token budget.' },
  permissionMode: { type: 'string', enum: [...MODES, 'manual'] },
  mcpServers: { type: 'array', items: { type: ['string', 'object'] } },
  hooks: { type: 'object', description: 'Settings hooks in the settings.json hooks shape.' },
  maxTurns: { type: 'integer', minimum: 1 },
  autoCompactWindow: { type: 'integer', minimum: 100000 },
  skills: { type: 'array', items: { type: 'string' } },
  initialPrompt: { type: 'string' },
  memory: { type: 'string', enum: ['user', 'project', 'local'] },
  background: { type: 'boolean' },
  omitClaudeMd: { type: 'boolean' },
  isolation: { type: 'string', enum: ['worktree', 'remote'] },
}

const INPUT_SCHEMA = {
  type: 'object',
  properties: {
    prompt: { type: 'string', description: 'The task for the subagent.' },
    description: { type: 'string', description: 'A short (3-5 word) description of the task.' },
    subagent_type: {
      type: 'string',
      description: 'The agent to start from: an agent file in .claude/agents, ~/.claude/agents or a plugin (plugin:name). Default general-purpose. Built-in types have no file, so with them only frontmatter.model and a bypassPermissions or dontAsk permissionMode apply, unless system_prompt is given.',
    },
    name: { type: 'string', description: 'A name SendMessage can address the subagent by.' },
    cwd: { type: 'string', description: 'The directory the subagent runs in: an absolute path inside the session root, unless janitor_agent_max_permission is bypassPermissions.' },
    system_prompt: { type: 'string', description: 'The system prompt, replacing the agent file body.' },
    metadata: { type: 'object', description: 'Free data echoed back in the tool result only. It does not change the subagent.' },
    frontmatter: {
      type: 'object',
      description: 'Agent-definition fields for this launch only. They win over the agent file and the settings defaults.',
      properties: FIELD_SCHEMA,
      additionalProperties: false,
    },
  },
  required: ['prompt', 'description'],
  additionalProperties: false,
}

const TOOL_DESCRIPTION = [
  'Launch a subagent in the background with any agent-definition field set for this launch only:',
  'tools, disallowedTools, model, effort, permissionMode, mcpServers, hooks, maxTurns, skills, memory, isolation,',
  'omitClaudeMd, initialPrompt, and the system prompt. They override the agent file and the settings defaults.',
  'The report arrives as a task notification, as for a background Agent call.',
  'A permissionMode above the janitor_agent_max_permission option is refused, and so are hooks and inline mcpServers unless that option is bypassPermissions.',
].join(' ')

function fail(message: string): Answer {
  return { result: message, isError: true }
}

async function configDir($: EngineInterface): Promise<string> {
  const custom = await $.env.get('CLAUDE_CONFIG_DIR')
  if (custom !== undefined && custom !== '') return custom
  const home = await $.env.get('HOME')
  if (home === undefined || home === '') throw new Error('janitor-agent: HOME is not set, so ~/.claude/agents cannot be found')
  return home + '/.claude'
}

// The agent file named `name` in dir or below it, matched on its frontmatter name as Claude Code
// matches project and user agents: files of a folder first, then its subfolders.
async function findInDir($: EngineInterface, dir: string, name: string, depth: number): Promise<BaseAgent | null> {
  if (!(await $.fs.exists(dir))) return null
  const entries = await $.fs.list(dir)
  for (const entry of entries) {
    if (!entry.name.endsWith('.md') || (entry.kind !== 'file' && !entry.isLink)) continue
    const path = dir + '/' + entry.name
    const text = await $.fs.read(path)
    if (sniffName(text) === name) return baseFromFile(text, path)
  }
  if (depth >= MAX_SCAN_DEPTH) return null
  for (const entry of entries) {
    if (entry.kind !== 'dir') continue
    const found = await findInDir($, dir + '/' + entry.name, name, depth + 1)
    if (found !== null) return found
  }
  return null
}

async function pluginRoot($: EngineInterface, plugin: string): Promise<string | null> {
  if (plugin === $.plugin.name) return $.plugin.root
  const registry = (await configDir($)) + '/plugins/installed_plugins.json'
  if (!(await $.fs.exists(registry))) return null
  return pluginInstallPath(JSON.parse(await $.fs.read(registry)), plugin, await $.session.root())
}

// The agent file a subagent type comes from, or null when it has none (a built-in type, or a
// file janitor-agent cannot reach, such as an --agents or managed definition).
async function resolveBase($: EngineInterface, agentType: string): Promise<BaseAgent | null> {
  const [plugin, ...segments] = agentType.split(':')
  if (plugin !== undefined && segments.length > 0) {
    if (!PLUGIN_NAME.test(plugin) || !segments.every(part => PATH_PART.test(part))) return null
    const root = await pluginRoot($, plugin)
    if (root === null) return null
    const path = root + '/agents/' + segments.join('/') + '.md'
    // WHY true: Claude Code ignores permissionMode, hooks and mcpServers in a plugin's agent file.
    return (await $.fs.exists(path)) ? baseFromFile(await $.fs.read(path), path, true) : null
  }
  // WHY no PATH_PART test here: Claude Code loads agents with dots or spaces in the name, and the name is only
  // compared with the frontmatter, never put into a path. A name skipped here would run with its file's mode.
  const dirs = projectAgentDirs(await $.session.cwd(), await $.session.root())
  dirs.push((await configDir($)) + '/agents')
  for (const dir of dirs) {
    const found = await findInDir($, dir, agentType, 0)
    if (found !== null) return found
  }
  return null
}

// Whether the subagent `parent` (undefined for the main conversation) works under dontAsk: its own
// enforcement, else the janitor-wide policy, as tool.check reads it.
function isUnderDontAsk(parent: string | undefined, config: Config): boolean {
  return ((parent !== undefined ? enforced.get(parent) : undefined) ?? config.policy) === 'dontAsk'
}

// WHY (TRDD-GASOJLQG): the model writes cwd and the native Agent tool has no such argument, so without
// the raised cap it must not move a subagent out of the session root. Both paths are resolved, so a
// symlink inside the root cannot lead out of it, and the subagent gets the resolved path, so a link
// repointed after this check does not move it.
async function checkCwd($: EngineInterface, cwd: string, cap: Mode): Promise<{ cwd: string } | { refused: string }> {
  if (cap === 'bypassPermissions') return { cwd }
  const root = await $.session.root()
  if (isPlainAbsolute(cwd)) {
    const stat = await $.fs.stat(cwd, { resolve: true }).catch(() => undefined)
    const real = stat?.realPath
    const realRoot = (await $.fs.stat(root, { resolve: true }).catch(() => undefined))?.realPath
    if (stat?.kind === 'dir' && real !== undefined && realRoot !== undefined && isWithin(real, realRoot)) return { cwd: real }
  }
  return { refused: 'janitor-agent: cwd must be an absolute path without .. to an existing directory inside the session root (' + root + ') unless janitor_agent_max_permission is bypassPermissions.' }
}

async function launchAgent($: EngineInterface, launch: Launch, config: Config, caller: string | undefined): Promise<Answer> {
  const refused = capError(launch, config.maxPermission)
  if (refused !== null) return fail(refused)
  if (launch.cwd !== undefined) {
    const checked = await checkCwd($, launch.cwd, config.maxPermission)
    if ('refused' in checked) return fail(checked.refused)
    launch.cwd = checked.cwd
  }
  const isClamped = isUnderDontAsk(caller, config)
  if (isClamped) dropLooserMode(launch.fields)
  const requested = launch.fields.permissionMode as Mode | undefined
  let agentType = launch.subagentType ?? 'general-purpose'
  const needed = registerFields(launch)
  let base: BaseAgent | null = null
  let built: ReturnType<typeof buildSpec> | null = null
  // WHY (TRDD-GASOJLQG): a native type runs with its agent file's permissionMode, so under dontAsk the
  // file is read even when no field needs a type, and a looser mode forces a type without it. Also for an
  // omitted subagent_type: a user or project file named general-purpose overrides the built-in. Not for a
  // plugin's agent (plugin:name), whose file cannot set a mode.
  if (needed.length > 0 ? launch.subagentType !== undefined : isClamped && !agentType.includes(':')) base = await resolveBase($, agentType)
  const isFileLooser = isClamped && base !== null && dropLooserMode(base.fields)
  if (needed.length > 0 || isFileLooser) {
    if (base === null && launch.systemPrompt === undefined) {
      return fail('janitor-agent: ' + needed.join(', ') + ' need an agent type of their own, built from the agent file of ' + agentType + ', and no agent file was found for it (built-in types have none). Give system_prompt to define the agent, or leave those fields out.')
    }
    // WHY (TRDD-GASOJLQG): the subagent runs under a type name of its own, which a rule for the named agent, such as
    // Agent(worker), does not match. So the rules are asked about the real name first, general-purpose when none is given.
    const { decision, reason, rule } = await $.tool.check({ tool: 'Agent', input: { subagent_type: agentType, description: launch.description, prompt: launch.prompt } })
    if (decision === 'deny') return fail('janitor-agent: the agent ' + agentType + ' is refused' + (reason !== undefined ? ': ' + reason : '.'))
    // A rule for the whole Agent tool also matches the new name, so the Agent call below asks the person by itself.
    if (decision === 'ask' && rule?.includes('(') === true) {
      return fail('janitor-agent: the permission rule ' + rule + ' wants a person asked about the agent ' + agentType + ', and that rule does not match a launch under a type of its own. Launch it with the Agent tool.')
    }
    launches += 1
    built = buildSpec(launchTypeName(launches, await $.clock.now()), base, launch)
    const registered = await $.agent.register(built.spec as unknown as Parameters<EngineInterface['agent']['register']>[0])
    agentType = registered.agent
  }
  // WHY 'off' for a non-held explicit mode: the launch named its mode, so the janitor-wide policy
  // must not replace it for this agent.
  const mode: Enforcement | undefined = isHeld(requested) ? requested : requested !== undefined ? 'off' : undefined
  const key = pendingKey(agentType, launch.description, launch.prompt)
  pending.set(key, { model: launch.fields.model as string | undefined, cwd: launch.cwd, mode })
  dispatching.add(agentType)
  const input: Record<string, unknown> = { subagent_type: agentType, description: launch.description, prompt: launch.prompt }
  if (launch.name !== undefined) input.name = launch.name
  let ran: Awaited<ReturnType<EngineInterface['agent']['call']>>
  try {
    // WHY $.agent.call and not $.agent.spawn: an Agent call becomes the caller's background task,
    // whose report reaches it as a task notification (measured); a bare spawn reports to nobody.
    ran = caller === undefined ? await $.agent.call({ tool: 'Agent', input }) : await $.agent.call({ tool: 'Agent', input, agentId: caller })
  } finally {
    dispatching.delete(agentType)
    pending.delete(key)
  }
  if (ran.deny !== undefined) return fail('janitor-agent: the Agent call was refused: ' + ran.deny)
  if (ran.isError === true) return fail('janitor-agent: the Agent call failed: ' + (ran.text ?? String(ran.result)))
  const record = (ran.result ?? {}) as { agentId?: string; status?: string; resolvedModel?: string; outputFile?: string }
  const summary = {
    status: record.status ?? 'launched',
    agentId: record.agentId,
    agentType,
    base: built === null ? 'the native ' + agentType + ' type' : base?.source ?? 'none: the launch fields alone',
    resolvedModel: record.resolvedModel,
    outputFile: record.outputFile,
    permissionMode: isClamped ? 'dontAsk' : requested ?? 'inherited',
    permissionEnforcedBy: isClamped || isHeld(requested) ? 'janitor-agent tool.check for this agent and its children' : requested !== undefined ? 'Claude Code (agent definition)' : 'Claude Code',
    applied: [...(built?.applied ?? []), ...(launch.fields.model !== undefined && built === null ? ['model'] : []), ...(launch.cwd !== undefined ? ['cwd'] : [])],
    dropped: built?.dropped ?? [],
    ignoredFileKeys: built?.ignored ?? [],
    metadata: launch.metadata,
    note: 'The subagent runs in the background; its report arrives as a task notification.',
  }
  const answer: Answer = { result: JSON.stringify(summary, null, 2) }
  if (ran.context !== undefined) answer.context = ran.context
  return answer
}

export const register: Register = (on, options) => {
  // Throws on a value it cannot read, which fails the load: nothing is elevated by a typo.
  const config = readConfig(options)

  if (config.enabled) {
    on('session.start', async ($, e, next) => {
      await $.tool.register({ name: 'janitor-agent', description: TOOL_DESCRIPTION, inputSchema: INPUT_SCHEMA })
      return next(e)
    })

    on('tool.call', { tool: TOOL }, async ($, e) => {
      const parsed = parseLaunch(e as unknown as Record<string, unknown>)
      if (!parsed.ok) return fail(parsed.error)
      try {
        return await launchAgent($, parsed.value, config, e.agentId)
      } catch (err) {
        return fail('janitor-agent: ' + (err instanceof Error ? err.message : String(err)))
      }
    }).catch(($, e, next) => (next.called ? next(e) : fail('janitor-agent failed before launching anything: ' + (next.error?.message ?? 'unknown error'))))

    on('agent.offer', async ($, e, next) => {
      if (e.agentId === undefined && isLaunchType(e.agent, $.plugin.name) && !dispatching.has(e.agent)) return { isOffered: false }
      return next(e)
    }).catch(($, e, next) => next(e))

    on('agent.spawn', async ($, e, next) => {
      const key = pendingKey(e.subagentType, e.description, e.prompt)
      const own = e.resume === undefined ? pending.get(key) : undefined
      if (own !== undefined) pending.delete(key)
      const event = own === undefined ? e : { ...e, ...(own.model !== undefined ? { model: own.model } : {}), ...(own.cwd !== undefined ? { cwd: own.cwd } : {}) }
      const started = await next(event)
      const inherited = e.parentAgentId !== undefined ? enforced.get(e.parentAgentId) : undefined
      // WHY (TRDD-GASOJLQG): a dontAsk parent is a ceiling; a launch's own mode never lifts it.
      const mode = isUnderDontAsk(e.parentAgentId, config) ? 'dontAsk' : own?.mode ?? inherited
      if (started.agentId !== undefined && mode !== undefined) enforced.set(started.agentId, mode)
      return started
    }).catch(($, e, next) => next(e))
  }

  if (config.enabled || config.policy !== 'off') {
    on('tool.check', async ($, e, next) => {
      const decided = await next(e)
      if (e.agentId === undefined) return decided
      return enforce(enforced.get(e.agentId) ?? config.policy, decided, e.ceiling) ?? decided
    }).catch(($, e, next) => next(e))
  }
}
