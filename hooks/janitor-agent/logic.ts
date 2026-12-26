// Pure logic of the janitor-agent mod (TRDD-3092LQ5N): the plugin options, the launch input, the
// agent-file frontmatter, the one-launch agent spec, the permission cap and the tool.check verdict.
// No mods API call is made here, so every rule is tested without an engine.

export const MODES = ['plan', 'dontAsk', 'default', 'acceptEdits', 'auto', 'bypassPermissions'] as const
export type Mode = (typeof MODES)[number]

// How much a mode lets a subagent do without a person. The cap compares these ranks. plan and
// dontAsk let nothing through that default would ask about, so they rank below default.
const RANK: Record<Mode, number> = { plan: 0, dontAsk: 0, default: 1, acceptEdits: 2, auto: 3, bypassPermissions: 4 }

// WHY held modes exist: measured on 2.1.332, a registered agent type with permissionMode
// bypassPermissions still asked for its Write while the parent ran in default mode (the subagents
// chapter: bypassPermissions applies only when the main conversation runs in it), and agent.spawn
// pins permissionMode. So the mod itself applies these two at tool.check, keyed by agentId.
export type HeldMode = 'bypassPermissions' | 'dontAsk'
// What tool.check applies to one subagent: a held mode, or 'off' (core's decision stands).
export type Enforcement = HeldMode | 'off'

export type Config = { enabled: boolean; maxPermission: Mode; policy: Enforcement }

export function parseMode(value: unknown): Mode | null {
  if (value === 'manual') return 'default'
  return typeof value === 'string' && (MODES as readonly string[]).includes(value) ? (value as Mode) : null
}

export function isHeld(mode: Mode | undefined): mode is HeldMode {
  return mode === 'bypassPermissions' || mode === 'dontAsk'
}

// WHY it throws: a value the mod cannot read must not quietly turn into a weaker or a stronger
// permission rule. A throw in register fails the load, so no hook runs and nothing is elevated.
export function readConfig(options: Readonly<Record<string, unknown>>): Config {
  // WHY off and default by default (main-agent ruling 2026-11-27): the tool and any escalation over a
  // default-mode parent wait until the owner turns them on with /plugin configure.
  const enabled = options.janitor_agent_enabled === true
  const rawMax = options.janitor_agent_max_permission ?? 'default'
  const maxPermission = parseMode(rawMax)
  if (maxPermission === null) {
    throw new Error('janitor_agent_max_permission must be one of ' + MODES.join(', ') + '; got ' + JSON.stringify(rawMax))
  }
  const policy = options.subagent_permission_policy ?? 'off'
  if (policy !== 'off' && policy !== 'bypassPermissions' && policy !== 'dontAsk') {
    throw new Error('subagent_permission_policy must be off, bypassPermissions or dontAsk; got ' + JSON.stringify(policy))
  }
  return { enabled, maxPermission, policy }
}

// --- The one-launch agent spec -----------------------------------------------------------------

// The agent-definition fields $.agent.register takes (AgentSpec, besides name, description and
// prompt), in the order the result reports them.
export const SPEC_FIELDS = [
  'tools', 'disallowedTools', 'model', 'effort', 'permissionMode', 'mcpServers', 'hooks', 'maxTurns',
  'autoCompactWindow', 'skills', 'initialPrompt', 'memory', 'background', 'omitClaudeMd', 'isolation',
] as const
export type SpecField = (typeof SPEC_FIELDS)[number]
export type SpecValues = Partial<Record<SpecField, unknown>>

// Agent-file keys AgentSpec has no field for: the launch reports them as dropped.
const DROPPED_FILE_KEYS = ['color', 'experimental']

const EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max']

// WHY commas inside parentheses do not split: agent files write tools like Agent(worker, researcher)
// and Bash(git push:*), and cutting those apart would hand the engine broken tool names.
function splitList(text: string): string[] {
  const parts: string[] = []
  let depth = 0
  let current = ''
  for (const ch of text) {
    if (ch === '(') depth += 1
    if (ch === ')') depth = Math.max(0, depth - 1)
    if (ch === ',' && depth === 0) {
      parts.push(current)
      current = ''
    } else {
      current += ch
    }
  }
  parts.push(current)
  return parts
}

function stringList(value: unknown, what: string): string[] {
  const items = typeof value === 'string' ? splitList(value) : value
  if (!Array.isArray(items)) throw new Error(what + ' must be a list of names or a comma-separated string')
  const names = items.map(item => {
    if (typeof item !== 'string' || item.trim() === '') throw new Error(what + ' holds an empty or non-string entry')
    return item.trim()
  })
  return names
}

// Checks one field and returns it in the shape AgentSpec takes. Throws with the field's name.
export function normalizeField(field: SpecField, value: unknown): unknown {
  const fail = (rule: string): never => {
    throw new Error(field + ' ' + rule + '; got ' + JSON.stringify(value))
  }
  switch (field) {
    case 'tools':
    case 'disallowedTools':
    case 'skills':
      return stringList(value, field)
    case 'model':
    case 'initialPrompt':
      return typeof value === 'string' && value.trim() !== '' ? value : fail('must be a non-empty string')
    case 'effort':
      if (typeof value === 'string' && EFFORTS.includes(value)) return value
      return Number.isInteger(value) && (value as number) > 0 ? value : fail('must be one of ' + EFFORTS.join(', ') + ' or a positive integer')
    case 'permissionMode':
      return parseMode(value) ?? fail('must be one of ' + MODES.join(', '))
    case 'mcpServers':
      if (!Array.isArray(value)) return fail('must be a list')
      for (const server of value) {
        const isEntry = typeof server === 'string' || (server !== null && typeof server === 'object' && !Array.isArray(server))
        if (!isEntry) fail('entries must be a server name or a { name: config } object')
      }
      return value
    case 'hooks':
      return value !== null && typeof value === 'object' && !Array.isArray(value) ? value : fail('must be an object in the settings.json hooks shape')
    case 'maxTurns':
      return Number.isInteger(value) && (value as number) > 0 ? value : fail('must be a positive integer')
    case 'autoCompactWindow':
      return Number.isInteger(value) && (value as number) >= 100000 ? value : fail('must be an integer of at least 100000')
    case 'memory':
      return value === 'user' || value === 'project' || value === 'local' ? value : fail('must be user, project or local')
    case 'background':
    case 'omitClaudeMd':
      // AgentSpec takes only true for these two; false is the same as leaving them out.
      return typeof value === 'boolean' ? value : fail('must be true or false')
    case 'isolation':
      return value === 'worktree' || value === 'remote' ? value : fail('must be worktree or remote')
  }
}

// --- The launch input ------------------------------------------------------------------------

export type Launch = {
  prompt: string
  description: string
  subagentType?: string
  name?: string
  cwd?: string
  systemPrompt?: string
  whenToUse?: string
  metadata?: Record<string, unknown>
  fields: SpecValues
}

const TOP_KEYS = ['prompt', 'description', 'subagent_type', 'name', 'cwd', 'system_prompt', 'metadata', 'frontmatter']
// Keys tool.call adds beside the tool's own arguments; never part of the launch.
const ENVELOPE_KEYS = ['tool', 'tool_use_id', 'agentId', 'requestMeta', 'consent']

export type Parsed<T> = { ok: true; value: T } | { ok: false; error: string }

function optionalString(input: Record<string, unknown>, key: string): string | undefined {
  const value = input[key]
  if (value === undefined) return undefined
  if (typeof value !== 'string' || value.trim() === '') throw new Error(key + ' must be a non-empty string')
  return value
}

export function parseLaunch(input: Readonly<Record<string, unknown>>): Parsed<Launch> {
  try {
    for (const key of Object.keys(input)) {
      if (ENVELOPE_KEYS.includes(key)) continue
      if (!TOP_KEYS.includes(key)) {
        throw new Error('unknown argument ' + key + '; agent-definition fields go inside frontmatter (' + SPEC_FIELDS.join(', ') + ')')
      }
    }
    const prompt = optionalString(input, 'prompt')
    const description = optionalString(input, 'description')
    if (prompt === undefined || description === undefined) throw new Error('prompt and description are required')
    const metadata = input.metadata
    if (metadata !== undefined && (metadata === null || typeof metadata !== 'object' || Array.isArray(metadata))) {
      throw new Error('metadata must be an object')
    }
    const frontmatter = input.frontmatter ?? {}
    if (frontmatter === null || typeof frontmatter !== 'object' || Array.isArray(frontmatter)) throw new Error('frontmatter must be an object')
    const fields: SpecValues = {}
    let whenToUse: string | undefined
    for (const [key, value] of Object.entries(frontmatter as Record<string, unknown>)) {
      if (key === 'description') {
        if (typeof value !== 'string' || value.trim() === '') throw new Error('frontmatter.description must be a non-empty string')
        whenToUse = value
        continue
      }
      if (key === 'metadata') throw new Error('metadata is not an agent-definition field; pass it as the top-level metadata argument, which the launch record keeps')
      if (!(SPEC_FIELDS as readonly string[]).includes(key)) {
        throw new Error('frontmatter.' + key + ' is not a field janitor-agent can set; it takes ' + SPEC_FIELDS.join(', ') + ' and description')
      }
      fields[key as SpecField] = normalizeField(key as SpecField, value)
    }
    return {
      ok: true,
      value: {
        prompt, description, fields, whenToUse,
        subagentType: optionalString(input, 'subagent_type'),
        name: optionalString(input, 'name'),
        cwd: optionalString(input, 'cwd'),
        systemPrompt: optionalString(input, 'system_prompt'),
        metadata: metadata as Record<string, unknown> | undefined,
      },
    }
  } catch (err) {
    return { ok: false, error: 'janitor-agent: ' + (err instanceof Error ? err.message : String(err)) }
  }
}

// The fields that need a registered one-launch type: everything but model (agent.spawn rewrites
// it) and a held permission mode (tool.check applies it).
export function registerFields(launch: Launch): string[] {
  const names: string[] = []
  for (const field of SPEC_FIELDS) {
    const value = launch.fields[field]
    if (value === undefined || field === 'model') continue
    if (field === 'permissionMode' && isHeld(value as Mode)) continue
    names.push(field)
  }
  if (launch.systemPrompt !== undefined) names.push('system_prompt')
  if (launch.whenToUse !== undefined) names.push('description')
  return names
}

// WHY a cap: the model writes janitor-agent's input, so without one any prompt it reads could
// launch a subagent that runs with no permission checks. The person raises the cap, not the model.
export function capError(launch: Launch, cap: Mode): string | null {
  const requested = launch.fields.permissionMode as Mode | undefined
  if (requested !== undefined && RANK[requested] > RANK[cap]) {
    return 'janitor-agent: permissionMode ' + requested + ' is above janitor_agent_max_permission (' + cap + '). The person sets that option with /plugin configure; a launch cannot raise it.'
  }
  // WHY hooks and inline MCP servers sit under the same cap: measured on 2.1.332, a registered
  // type's PreToolUse hook ran its command (it wrote a marker file) while the subagent's own Write
  // still asked, so a launch could run any command with no permission check at all.
  const servers = launch.fields.mcpServers as readonly unknown[] | undefined
  const runsCommands = launch.fields.hooks !== undefined || (servers ?? []).some(server => typeof server !== 'string')
  if (runsCommands && cap !== 'bypassPermissions') {
    return 'janitor-agent: frontmatter.hooks and inline mcpServers run commands with no permission check, so they need janitor_agent_max_permission bypassPermissions (now ' + cap + '). A server already configured by name is fine.'
  }
  return null
}

// WHY (TRDD-GASOJLQG): under a dontAsk parent neither the launch nor the agent file may register a type
// looser than the parent. default and plan stay: with dontAsk enforced they let nothing more through.
export function dropLooserMode(fields: SpecValues): boolean {
  const mode = fields.permissionMode as Mode | undefined
  if (mode === undefined || RANK[mode] <= RANK.default) return false
  delete fields.permissionMode
  return true
}

// WHY (TRDD-GASOJLQG): the spelling a cwd must have before it is resolved. Relative paths and .. are
// refused outright, because the engine and the file system may read them differently.
export function isPlainAbsolute(path: string): boolean {
  return /^([\\/]|[A-Za-z]:[\\/])/.test(path) && !path.split(/[\\/]/).includes('..')
}

// Whether path is root or below it; both resolved. The separator follows the root, so a backslash in
// a POSIX file name does not pass for one.
export function isWithin(path: string, root: string): boolean {
  const sep = root.startsWith('/') ? '/' : '\\'
  return path === root || path.startsWith(root.endsWith(sep) ? root : root + sep)
}

// --- Agent files -----------------------------------------------------------------------------

export type BaseAgent = {
  source: string
  whenToUse?: string
  systemPrompt: string
  fields: SpecValues
  dropped: string[]
  ignored: string[]
}

// Fields Claude Code ignores in a plugin's agent file (subagents chapter, frontmatter table). A
// plugin base keeps ignoring them here: registering it again must not switch them on.
const PLUGIN_IGNORED = ['permissionMode', 'hooks', 'mcpServers']
// WHY initialPrompt never comes from a base file: Claude Code uses it only when the agent runs as
// the main session agent, while in a registered type it becomes the subagent's first user turn and
// would replace the launch's own prompt. Only a value the launch sets is used.
const BASE_IGNORED = ['initialPrompt']

export function baseFromFile(text: string, source: string, isPlugin = false): BaseAgent {
  const { data, body } = parseFrontmatter(text)
  const fields: SpecValues = {}
  const dropped: string[] = []
  const ignored: string[] = []
  for (const [key, value] of Object.entries(data)) {
    if (key === 'name') continue
    if (key === 'description') continue
    if (DROPPED_FILE_KEYS.includes(key) || BASE_IGNORED.includes(key) || (isPlugin && PLUGIN_IGNORED.includes(key))) {
      dropped.push(key)
      continue
    }
    if (!(SPEC_FIELDS as readonly string[]).includes(key)) {
      ignored.push(key)
      continue
    }
    try {
      fields[key as SpecField] = normalizeField(key as SpecField, value)
    } catch (err) {
      throw new Error(source + ': ' + (err instanceof Error ? err.message : String(err)))
    }
  }
  const whenToUse = typeof data.description === 'string' ? data.description : undefined
  return { source, whenToUse, systemPrompt: body, fields, dropped, ignored }
}

// The frontmatter name of an agent file, read without parsing the whole block, so a broken file
// that is not the one asked for cannot fail a search.
export function sniffName(text: string): string | null {
  const lines = text.replace(/^\uFEFF/, '').split(/\r?\n/)
  if (lines[0]?.trim() !== '---') return null
  for (let i = 1; i < lines.length; i++) {
    const line = lines[i] ?? ''
    if (line.trim() === '---') break
    // A # opens a comment only after a space, so an unquoted name such as c#-reviewer is kept whole.
    const match = /^name:\s*(?:"([^"]*)"|'([^']*)'|(?!#)(.*?))\s*(?:\s#.*)?$/.exec(line)
    if (match) return (match[1] ?? match[2] ?? match[3] ?? '').trim()
  }
  return null
}

export type SpecBuild = { spec: Record<string, unknown>; applied: string[]; dropped: string[]; ignored: string[] }

// The one-launch type: the base agent file, then the launch's own fields over it.
export function buildSpec(name: string, base: BaseAgent | null, launch: Launch): SpecBuild {
  const prompt = launch.systemPrompt ?? base?.systemPrompt
  if (prompt === undefined || prompt.trim() === '') throw new Error('janitor-agent: the agent needs a system prompt: give system_prompt, or a subagent_type whose agent file has a body')
  const spec: Record<string, unknown> = {
    name,
    description: launch.whenToUse ?? base?.whenToUse ?? 'janitor-agent launch of ' + (launch.subagentType ?? 'a new agent'),
    prompt,
  }
  const applied: string[] = []
  for (const field of SPEC_FIELDS) {
    const own = launch.fields[field]
    const isOwn = own !== undefined && !(field === 'permissionMode' && isHeld(own as Mode))
    const value = isOwn ? own : base?.fields[field]
    // WHY false is left out: AgentSpec takes only true for background and omitClaudeMd.
    if (value === undefined || value === false) continue
    spec[field] = value
    if (isOwn) applied.push(field)
  }
  if (launch.systemPrompt !== undefined) applied.push('system_prompt')
  if (launch.whenToUse !== undefined) applied.push('description')
  return { spec, applied, dropped: base?.dropped ?? [], ignored: base?.ignored ?? [] }
}

// Names of one-launch types: letters, digits and dashes, under 64 characters. The time part keeps
// a name unique across reloads, which restart the counter.
export const LAUNCH_PREFIX = 'jagent-'
export function launchTypeName(counter: number, nowMs: number): string {
  return LAUNCH_PREFIX + Math.floor(nowMs).toString(36) + '-' + counter
}

export function isLaunchType(agent: string, plugin: string): boolean {
  return agent.startsWith(plugin + ':' + LAUNCH_PREFIX)
}

// The key that ties an Agent call janitor-agent raised to the agent.spawn it causes: the spawn
// carries no id of the call, but it carries the type, the description and the prompt.
export function pendingKey(subagentType: string, description: string, prompt: string): string {
  return subagentType + '\u0000' + description + '\u0000' + prompt
}

// The project agent folders Claude Code reads, closest first: .claude/agents in the working
// directory and in each folder above it, up to the session root.
export function projectAgentDirs(cwd: string, root: string): string[] {
  const trim = (path: string) => (path.length > 1 ? path.replace(/\/+$/, '') : path)
  const top = trim(root)
  let dir = trim(cwd)
  const dirs: string[] = []
  const isInside = dir === top || dir.startsWith(top === '/' ? '/' : top + '/')
  for (;;) {
    dirs.push((dir === '/' ? '' : dir) + '/.claude/agents')
    if (!isInside || dir === top || dir === '/' || dir === '') break
    const cut = dir.lastIndexOf('/')
    dir = cut <= 0 ? '/' : dir.slice(0, cut)
  }
  return dirs
}

// The install folder of a plugin in installed_plugins.json: the entry of this project first, then
// the user-scope one. Throws when the name matches plugins of two marketplaces.
export function pluginInstallPath(registry: unknown, plugin: string, projectRoot: string): string | null {
  const plugins = (registry as { plugins?: Record<string, unknown> } | null)?.plugins
  if (plugins === undefined || plugins === null || typeof plugins !== 'object') return null
  const keys = Object.keys(plugins).filter(key => key.split('@')[0] === plugin)
  if (keys.length === 0) return null
  if (keys.length > 1) throw new Error('janitor-agent: plugin ' + plugin + ' is installed from more than one marketplace (' + keys.join(', ') + '); name the agent file with system_prompt instead')
  const [key] = keys
  const entries = key === undefined ? undefined : plugins[key]
  if (!Array.isArray(entries)) return null
  type Entry = { scope?: string; installPath?: string; projectPath?: string }
  const list = entries as Entry[]
  const ours = list.find(entry => entry.projectPath === projectRoot && typeof entry.installPath === 'string')
  const user = list.find(entry => entry.scope === 'user' && typeof entry.installPath === 'string')
  return ours?.installPath ?? user?.installPath ?? null
}

// --- The tool.check verdict ------------------------------------------------------------------

export type Verdict = { decision: 'allow' | 'ask' | 'deny'; reason?: string; rule?: string; hook?: string; setting?: string; plugin?: string }

// What tool.check answers for a subagent's call, or null to keep core's decision.
// WHY only an ask changes: a deny came from a rule or a hook and must hold, and an allow passed
// every check already.
// The wording core gives the mode's own ask (measured on 2.1.332 for Write, for an edit under
// .claude/ and .git/, and for Bash). WHY an allowlist on it: real bypassPermissions still asks for
// a few safety checks that carry no field of their own (measured: a critical-path rmdir asks with
// "Dangerous rmdir operation detected" even under bypassPermissions), so only an ask known to be
// the mode's plain one is allowed. If core rewords it, nothing is allowed: subagents ask again.
const PLAIN_ASK = /^Claude requested permissions to /

export function enforce(mode: Enforcement | undefined, decided: Verdict, ceiling: string | undefined): Verdict | null {
  if (mode === undefined || mode === 'off' || decided.decision !== 'ask') return null
  if (mode === 'dontAsk') {
    // Tightening is always safe: dontAsk refuses every ask, whoever made it.
    return { decision: 'deny', reason: 'janitor-agent: this subagent runs in dontAsk, so a call that would ask for permission is refused' }
  }
  // WHY these asks stay asks under bypassPermissions: an explicit ask rule (`rule`), an option's
  // own check (`setting`, such as blockReadsOutsideWorkingDirectories) and the safety checks still
  // prompt in real bypassPermissions (permission-modes chapter, "Actions no mode auto-approves";
  // measured for the rule and the rmdir check); a hook's or a plugin's ask is a deliberate request
  // for a person, and allowing it would silence another guard; a ceiling is the organisation's limit.
  if (decided.rule !== undefined || decided.setting !== undefined) return null
  if (decided.hook !== undefined || decided.plugin !== undefined) return null
  if (ceiling !== undefined) return null
  if (!PLAIN_ASK.test(decided.reason ?? '')) return null
  return { decision: 'allow', reason: 'janitor-agent: this subagent runs in bypassPermissions' }
}

// --- A YAML subset for agent-file frontmatter ------------------------------------------------
//
// WHY a parser of its own: a hooks module may import only its own files, and agent files use
// a small part of YAML. What is not supported (anchors, aliases, tags, tabs, nested flow
// collections that are not JSON) throws with the line, never guesses.

type Cursor = { lines: string[]; i: number; offset: number }

function yamlError(c: Cursor, message: string): Error {
  return new Error('frontmatter line ' + (c.i + c.offset) + ': ' + message)
}

function peek(c: Cursor): string | undefined {
  return c.lines[c.i]
}

function indentOf(c: Cursor, line: string): number {
  const spaces = /^ */.exec(line)?.[0].length ?? 0
  if (line[spaces] === '\t') throw yamlError(c, 'tabs are not allowed for indentation')
  return spaces
}

function isSkippable(line: string): boolean {
  const text = line.trim()
  return text === '' || text.startsWith('#')
}

function skipBlank(c: Cursor): void {
  for (let line = peek(c); line !== undefined && isSkippable(line); line = peek(c)) c.i++
}

export function parseFrontmatter(text: string): { data: Record<string, unknown>; body: string } {
  const lines = text.replace(/^\uFEFF/, '').split(/\r?\n/)
  if (lines[0]?.trim() !== '---') throw new Error('frontmatter: the file must start with a --- line')
  let end = 1
  while (end < lines.length && (lines[end] ?? '').trim() !== '---') end++
  if (end >= lines.length) throw new Error('frontmatter: no closing --- line')
  const c: Cursor = { lines: lines.slice(1, end), i: 0, offset: 2 }
  skipBlank(c)
  const first = peek(c)
  const data = first === undefined ? {} : parseMap(c, indentOf(c, first))
  skipBlank(c)
  if (peek(c) !== undefined) throw yamlError(c, 'unexpected indentation')
  const body = lines.slice(end + 1).join('\n').replace(/^\n+/, '')
  return { data, body }
}

function parseMap(c: Cursor, indent: number): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (;;) {
    skipBlank(c)
    const line = peek(c)
    if (line === undefined) return out
    const at = indentOf(c, line)
    if (at < indent) return out
    if (at > indent) throw yamlError(c, 'unexpected indentation')
    const match = /^("[^"]*"|'[^']*'|[^\s:#'"][^:#]*?)\s*:(?:\s+(.*))?$/.exec(line.slice(at))
    if (match === null) throw yamlError(c, 'expected key: value')
    const rawKey = match[1] ?? ''
    const key = /^["']/.test(rawKey) ? rawKey.slice(1, -1) : rawKey
    if (Object.prototype.hasOwnProperty.call(out, key)) throw yamlError(c, 'duplicate key ' + key)
    out[key] = parseValue(c, match[2] ?? '', indent)
  }
}

function parseSeq(c: Cursor, indent: number): unknown[] {
  const out: unknown[] = []
  for (;;) {
    skipBlank(c)
    const line = peek(c)
    if (line === undefined) return out
    const at = indentOf(c, line)
    if (at < indent) return out
    if (at > indent) throw yamlError(c, 'unexpected indentation')
    const item = /^-(?: +(.*))?$/.exec(line.slice(at))
    if (item === null) return out
    const rest = item[1] ?? ''
    if (KEY_LINE.test(rest)) {
      // A map item that starts on the dash line: the dash is replaced by spaces, so the map's
      // keys line up at the column of its first key.
      const column = at + (line.slice(at).length - rest.length)
      c.lines[c.i] = ' '.repeat(column) + rest
      out.push(parseMap(c, column))
    } else {
      out.push(parseValue(c, rest, indent))
    }
  }
}

function parseBlock(c: Cursor, indent: number): unknown {
  const text = (peek(c) ?? '').slice(indent)
  return text === '-' || text.startsWith('- ') ? parseSeq(c, indent) : parseMap(c, indent)
}

// Parses the value that follows a key or a dash on the current line, and whatever block below
// belongs to it. WHY the line advances only after an inline value is read: an error in it must
// name the line it is on.
function parseValue(c: Cursor, raw: string, indent: number): unknown {
  const value = stripComment(c, raw)
  const isBlockScalar = /^[|>][-+]?$/.test(value)
  if (value !== '' && !isBlockScalar) {
    const parsed = parseInline(c, value)
    c.i++
    // A plain scalar may go on over more-indented lines (description: text, then more text).
    const isPlain = typeof parsed === 'string' && !/^["'\[{]/.test(value)
    return isPlain ? joinPlain([parsed as string, ...takeMoreIndented(c, indent)]) : parsed
  }
  c.i++
  if (isBlockScalar) return parseBlockScalar(c, value, indent)
  skipBlank(c)
  const line = peek(c)
  if (line === undefined) return null
  const next = indentOf(c, line)
  const text = line.slice(next)
  if (next > indent) {
    // WHY: YAML reads a more-indented block that is neither a list nor a map as one plain
    // scalar over several lines, as agent files write a long description.
    return isBlockStart(text) ? parseBlock(c, next) : joinPlain(takeMoreIndented(c, indent))
  }
  // A sequence may sit at the key's own indentation (key: then - item).
  if (next === indent && (text === '-' || text.startsWith('- '))) return parseSeq(c, indent)
  return null
}

const KEY_LINE = /^("[^"]*"|'[^']*'|[^\s:#'"\[{][^:#]*?)\s*:(\s|$)/

function isBlockStart(text: string): boolean {
  return text === '-' || text.startsWith('- ') || KEY_LINE.test(text)
}

// The lines below the current one that are indented deeper than `indent`, trimmed; a blank
// line among them stays as an empty entry, which folds to a line break.
function takeMoreIndented(c: Cursor, indent: number): string[] {
  const taken: string[] = []
  for (let line = peek(c); line !== undefined; line = peek(c)) {
    if (line.trim() === '') {
      taken.push('')
      c.i++
      continue
    }
    if (indentOf(c, line) <= indent) break
    taken.push(line.trim())
    c.i++
  }
  while (taken.length > 0 && taken.at(-1) === '') taken.pop()
  return taken
}

function joinPlain(parts: string[]): string {
  let text = ''
  for (const part of parts) {
    if (part === '') text += '\n'
    else text += text === '' || text.endsWith('\n') ? part : ' ' + part
  }
  return text
}

function parseInline(c: Cursor, value: string): unknown {
  if (/^[&*!]/.test(value)) throw yamlError(c, 'anchors, aliases and tags are not supported')
  if (value.startsWith('[')) return parseFlow(c, value, ']')
  if (value.startsWith('{')) return parseFlow(c, value, '}')
  return scalar(c, value)
}

function stripComment(c: Cursor, raw: string): string {
  const value = raw.trim()
  if (value.startsWith('"') || value.startsWith("'")) {
    const quote = value[0]
    let close = 1
    while (close < value.length) {
      if (value[close] === quote) {
        if (quote === "'" && value[close + 1] === "'") {
          close += 2
          continue
        }
        if (quote === '"' && value[close - 1] === '\\') {
          close += 1
          continue
        }
        break
      }
      close += 1
    }
    if (close >= value.length) throw yamlError(c, 'unclosed quote')
    const after = value.slice(close + 1).trim()
    if (after !== '' && !after.startsWith('#')) throw yamlError(c, 'text after a quoted value')
    return value.slice(0, close + 1)
  }
  const hash = value.search(/(^|\s)#/)
  return hash < 0 ? value : value.slice(0, hash).trim()
}

function scalar(c: Cursor, value: string): unknown {
  if (value.startsWith('"')) {
    try {
      return JSON.parse(value)
    } catch {
      throw yamlError(c, 'a double-quoted value uses an escape this parser does not read')
    }
  }
  if (value.startsWith("'")) return value.slice(1, -1).replace(/''/g, "'")
  if (value === 'true' || value === 'True') return true
  if (value === 'false' || value === 'False') return false
  if (value === 'null' || value === '~') return null
  if (/^-?\d+$/.test(value)) return Number(value)
  if (/^-?\d+\.\d+$/.test(value)) return Number(value)
  return value
}

function parseFlow(c: Cursor, value: string, close: string): unknown {
  if (!value.endsWith(close)) throw yamlError(c, 'a flow collection must open and close on one line')
  try {
    return JSON.parse(value)
  } catch {
    // Not JSON: a flat list or map of plain or quoted scalars, the common YAML form.
  }
  const inner = value.slice(1, -1)
  if (/[\[\]{}]/.test(inner)) throw yamlError(c, 'nested flow collections must be written as JSON')
  const parts = splitFlow(c, inner)
  if (close === ']') return parts.map(part => scalar(c, part))
  const out: Record<string, unknown> = {}
  for (const part of parts) {
    const cut = part.indexOf(':')
    if (cut <= 0) throw yamlError(c, 'expected key: value in a flow map')
    const rawKey = part.slice(0, cut).trim()
    const key = /^["']/.test(rawKey) ? rawKey.slice(1, -1) : rawKey
    out[key] = scalar(c, part.slice(cut + 1).trim())
  }
  return out
}

function splitFlow(c: Cursor, inner: string): string[] {
  const parts: string[] = []
  let current = ''
  let quote: string | null = null
  for (const ch of inner) {
    if (quote !== null) {
      current += ch
      if (ch === quote) quote = null
    } else if (ch === '"' || ch === "'") {
      quote = ch
      current += ch
    } else if (ch === ',') {
      parts.push(current.trim())
      current = ''
    } else {
      current += ch
    }
  }
  if (quote !== null) throw yamlError(c, 'unclosed quote in a flow collection')
  if (current.trim() !== '' || parts.length > 0) parts.push(current.trim())
  return parts.filter(part => part !== '')
}

function parseBlockScalar(c: Cursor, indicator: string, indent: number): string {
  const lines: string[] = []
  let content = -1
  for (let line = peek(c); line !== undefined; line = peek(c)) {
    if (line.trim() === '') {
      lines.push('')
      c.i++
      continue
    }
    const at = indentOf(c, line)
    if (at <= indent) break
    if (content < 0) content = at
    if (at < content) break
    lines.push(line.slice(content))
    c.i++
  }
  let trailing = 0
  while (lines.length > 0 && lines.at(-1) === '') {
    lines.pop()
    trailing++
  }
  let text: string
  if (indicator.startsWith('|')) {
    text = lines.join('\n')
  } else {
    text = ''
    for (const line of lines) {
      if (line === '') text += '\n'
      else text += text === '' || text.endsWith('\n') ? line : ' ' + line
    }
  }
  if (indicator.endsWith('-')) return text
  if (indicator.endsWith('+')) return text + '\n'.repeat(trailing + 1)
  return text + '\n'
}
