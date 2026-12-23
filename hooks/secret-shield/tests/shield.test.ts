import { expect, mock, test } from 'claude-code/testing'

import { isScanned, shieldRow, withheldRow, WITHHELD } from '../rows'
import { mark } from '../patterns'

// This build's test kit cannot answer beneath `session.append` (a stub that
// answers is skipped, and nothing else does), so the hook's row logic is
// tested here as the pure function it calls, and end to end in a live run.

const j = (...parts: string[]) => parts.join('')
const fakeGithubToken = () => j('gh', 'p_', 'aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY3zA5')
const TOKEN = fakeGithubToken()
const AWS = j('AKIA', 'Q3EGRVJ4Z7XWLP2N')
const TYPED = { origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 100 } } as const

const bashRow = (text: string) => ({
  door: 'tool-result',
  message: { content: [{ type: 'tool_result', tool_use_id: 'toolu_1', content: text }] },
})

test('a token in Bash output comes back redacted, with what was hidden', () => {
  const shielded = shieldRow(bashRow(`GH=${TOKEN}\nKEY=${AWS}`), false)
  expect(shielded?.content).toEqual([
    { type: 'tool_result', tool_use_id: 'toolu_1', content: 'GH=' + mark('github-token') + '\nKEY=' + mark('aws-access-key') },
  ])
  expect(shielded?.hits).toEqual({ 'github-token': 1, 'aws-access-key': 1 })
})

test('a clean row is left as it is', () => {
  expect(shieldRow(bashRow('total 0\ndrwxr-xr-x  2 me  staff  64 .'), false)).toBeUndefined()
})

test('tool output, attachments and hook context are scanned; replies are not', () => {
  for (const door of ['tool-result', 'tool-message', 'attachment', 'hook-context', 'delivery']) expect(isScanned(door, false)).toBe(true)
  for (const door of ['response', 'command', 'note', 'notice', 'compaction']) expect(isScanned(door, false)).toBe(false)
})

test('prompts are scanned only with redactPrompts', () => {
  const prompt = { door: 'prompt', message: { content: [{ type: 'text', text: `use ${TOKEN}` }] } }
  expect(shieldRow(prompt, false)).toBeUndefined()
  expect(shieldRow(prompt, true)?.content).toEqual([{ type: 'text', text: 'use ' + mark('github-token') }])
})

test('a row that could not be scanned keeps its shape, not its text', () => {
  expect(withheldRow(bashRow(TOKEN), false)).toEqual([{ type: 'tool_result', tool_use_id: 'toolu_1', content: WITHHELD }])
  expect(withheldRow({ door: 'response', message: { content: [] } }, false)).toBeUndefined()
})

test('a private key with no END line hides to the end and the call says how much (janitor#453)', async ($, on) => {
  const open = `${j('-----BEGIN ', 'RSA PRIVATE KEY-----')}\nbody\nlater command output`
  const read = (content: string) => ({ type: 'text' as const, file: { filePath: 'x', content, numLines: 1, startLine: 1, totalLines: 1 } })
  let content = `before\n${open}`
  on('ui.toast', () => ({ value: undefined }))
  on('tool.call', () => ({ result: read(content), context: ['kept'] }))

  const cut = await $.tool.call({ tool: 'Read', file_path: '/work/a.txt' })
  expect(cut.result).toEqual(read(`before\n${mark('private-key')}`))
  expect(cut.context?.length).toBe(2)
  expect(cut.context?.[0]).toBe('kept')
  expect(cut.context?.[1]).toContain(`hid ${open.length} characters`)
  expect(cut.context?.[1]).toContain('no END line')

  content = `${open}\n${j('-----END ', 'RSA PRIVATE KEY-----')}`
  const closed = await $.tool.call({ tool: 'Read', file_path: '/work/a.txt' })
  expect(closed.context).toEqual(['kept'])
})

test('secret files are readable by default', async ($, on) => {
  on('tool.call', () => ({ result: { type: 'text', file: { filePath: '.env', content: '', numLines: 0, startLine: 1, totalLines: 0 } } }))
  const out = await $.tool.call({ tool: 'Read', file_path: '/work/.env' })
  expect(out.deny).toBeUndefined()
})

test('secret_shield_block_files keeps Claude out of .env and keys, not .env.example', { options: { secret_shield_block_files: true } }, async ($, on) => {
  const toasts: string[] = []
  on('ui.toast', ($, e) => (toasts.push(e.text), { value: undefined }))
  on('tool.call', () => ({ result: { type: 'text', file: { filePath: 'x', content: '', numLines: 0, startLine: 1, totalLines: 0 } } }))

  const env = await $.tool.call({ tool: 'Read', file_path: '/work/.env.local' })
  const example = await $.tool.call({ tool: 'Read', file_path: '/work/.env.example' })
  const key = await $.tool.call({ tool: 'Edit', file_path: '/home/User/.ssh/id_ed25519', old_string: 'a', new_string: 'b' })
  const code = await $.tool.call({ tool: 'Write', file_path: '/work/src/env.ts', content: 'x' })

  expect(env.deny).toMatch(/holds secrets/)
  expect(example.deny).toBeUndefined()
  expect(key.deny).toMatch(/holds secrets/)
  expect(code.deny).toBeUndefined()
  expect(toasts).toEqual(['secret-shield kept Claude out of .env.local', 'secret-shield kept Claude out of id_ed25519'])
})

test('/janitor-secret-shield test dry-runs a text', async ($, on) => {
  const dry = await $.command.run({ command: 'janitor-secret-shield', args: `test token=${TOKEN}`, ...TYPED })
  expect(dry.text).toMatch(/would hide 1 GitHub token/)
  expect(dry.text).toContain(mark('github-token'))

  const clean = await $.command.run({ command: 'janitor-secret-shield', args: 'test hello world', ...TYPED })
  expect(clean.text).toBe('secret-shield: nothing to hide in that text.')
})

test('/janitor-secret-shield reports the all-time tally from the store', async ($, on) => {
  mock.store(on, { totals: { 'github-token': 4, 'aws-access-key': 1 } })

  const status = await $.command.run({ command: 'janitor-secret-shield', args: '', ...TYPED })

  expect(status.text).toMatch(/^secret-shield is on\./)
  expect(status.text).toMatch(/Hidden this session \(0\):\n {2}nothing yet/)
  expect(status.text).toMatch(/Hidden all time \(5\):\n {2}4 GitHub tokens\n {2}1 AWS access key/)
})

test('the session.start hook registers /janitor-secret-shield', async ($, on) => {
  const names: string[] = []
  on('command.register', ($, e) => (names.push(e.name), { value: { command: e.name } }))
  on('session.start', () => ({ cwd: '/work' }))

  await $.session.start({ surface: 'terminal', isInteractive: true, cwd: '/work' })

  expect(names).toEqual(['janitor-secret-shield'])
})

test('a tool\'s own result is redacted too, so the display copy keeps no secret', async ($, on) => {
  mock.store(on)
  const toasts: string[] = []
  on('ui.toast', ($, e) => (toasts.push(e.text), { value: undefined }))
  const stdout = `pushed with ${fakeGithubToken()}`
  on('tool.call', () => ({ result: { stdout, stderr: '', interrupted: false } }))

  const out = await $.tool.call({ tool: 'Bash', command: 'cat build.log' })

  expect(out.result).not.toEqual({ stdout, stderr: '', interrupted: false })
  expect(out.result).toEqual({ stdout: 'pushed with ' + mark('github-token'), stderr: '', interrupted: false })
  expect(toasts).toEqual(['secret-shield hid 1 GitHub token from Bash output'])
})

test('a result with nothing to hide comes back as core gave it', async ($, on) => {
  const given = { result: { stdout: 'ok', stderr: '', interrupted: false } }
  on('tool.call', () => given)

  const out = await $.tool.call({ tool: 'Bash', command: 'echo ok' })

  expect(out).toEqual(given)
})

test('nested results (Read) are walked and keep their shape', async ($, on) => {
  mock.store(on)
  on('ui.toast', () => ({ value: undefined }))
  on('tool.call', () => ({ result: { type: 'text', file: { filePath: '/w/a.txt', content: `KEY=${AWS}\n`, numLines: 1, startLine: 1, totalLines: 1 } } }))

  const out = await $.tool.call({ tool: 'Read', file_path: '/w/a.txt' })

  expect(out.result).toEqual({ type: 'text', file: { filePath: '/w/a.txt', content: 'KEY=' + mark('aws-access-key') + '\n', numLines: 1, startLine: 1, totalLines: 1 } })
})

// Pass-through guards: an error result must come back as core gave it. core checks
// a hook's `result` against the tool's output schema even with isError set (2.1.318
// live probe), so a rewritten error text breaks the call. The error text the model
// reads is redacted at session.append instead (the two row tests below).
test('tool.call returns a Bash error untouched (pass-through guard)', async ($, on) => {
  const error = `Exit code 128\nfatal: could not read from https://x:${TOKEN}@github.com/o/r.git\n  (check credentials)\n`
  const given = { result: error, isError: true, text: error, ref: 3 } as const
  on('tool.call', () => given)

  const out = await $.tool.call({ tool: 'Bash', command: 'git fetch' })

  expect(out).toEqual(given)
})

test('tool.call returns an MCP tool error untouched, context included (pass-through guard)', async ($, on) => {
  const error = `request failed: 403 for key ${AWS} (region eu-west-1)`
  const given = { result: error, isError: true, text: error, ref: 4, context: ['retry later'] } as const
  on('tool.call', () => given)

  const out = await $.tool.call({ tool: 'mcp__srv__run', query: 'x' })

  expect(out).toEqual(given)
})

test('tool.call returns a structured MCP error made of content blocks untouched (pass-through guard)', async ($, on) => {
  const blocks = [{ type: 'text', text: 'request failed' }, { type: 'text', text: `token ${TOKEN} was rejected` }]
  const given = { result: blocks, isError: true, text: `request failed\ntoken ${TOKEN} was rejected`, ref: 6 } as const
  on('tool.call', () => given)

  const out = await $.tool.call({ tool: 'mcp__srv__run', query: 'x' })

  expect(out).toEqual(given)
})

test('an error tool_result row is redacted where the model reads it, is_error and the rest kept', () => {
  const row = {
    door: 'tool-result',
    message: { content: [{ type: 'tool_result', tool_use_id: 'toolu_9', is_error: true, content: [{ type: 'text', text: `Exit code 3\ntoken=${TOKEN} (bad)` }] }] },
  }
  const shielded = shieldRow(row, false)
  expect(shielded?.content).toEqual([
    { type: 'tool_result', tool_use_id: 'toolu_9', is_error: true, content: [{ type: 'text', text: `Exit code 3\ntoken=${mark('github-token')} (bad)` }] },
  ])
  expect(shielded?.hits).toEqual({ 'github-token': 1 })
})

test('an error tool_result row with plain string content is redacted, is_error kept', () => {
  const row = {
    door: 'tool-result',
    message: { content: [{ type: 'tool_result', tool_use_id: 'toolu_10', is_error: true, content: `Exit code 3\nfatal: token ${TOKEN} rejected` }] },
  }
  const shielded = shieldRow(row, false)
  expect(shielded?.content).toEqual([
    { type: 'tool_result', tool_use_id: 'toolu_10', is_error: true, content: `Exit code 3\nfatal: token ${mark('github-token')} rejected` },
  ])
  expect(shielded?.hits).toEqual({ 'github-token': 1 })
})

test('/janitor-secret-shield counts what this session hid', async ($, on) => {
  mock.store(on, { totals: { 'github-token': 4 } })
  on('ui.toast', () => ({ value: undefined }))
  on('tool.call', () => ({ result: { stdout: TOKEN, stderr: '', interrupted: false } }))

  await $.tool.call({ tool: 'Bash', command: 'env' })
  const status = await $.command.run({ command: 'janitor-secret-shield', args: '', ...TYPED })

  expect(status.text).toMatch(/Hidden this session \(1\):\n {2}1 GitHub token/)
  expect(status.text).toMatch(/Hidden all time \(5\):\n {2}5 GitHub tokens/)
})

test('secret_shield_enabled false registers no hook but the write-back guard', { options: { secret_shield_enabled: false } }, async ($, on) => {
  const names: string[] = []
  on('command.register', ($, e) => (names.push(e.name), { value: { command: e.name } }))
  on('session.start', () => ({ cwd: '/work' }))
  const stdout = `pushed with ${fakeGithubToken()}`
  on('tool.call', () => ({ result: { stdout, stderr: '', interrupted: false } }))

  const out = await $.tool.call({ tool: 'Bash', command: 'cat build.log' })
  await $.session.start({ surface: 'terminal', isInteractive: true, cwd: '/work' })

  expect(out.result).toEqual({ stdout, stderr: '', interrupted: false })
  expect(names).toEqual([])
})

// The write-back guard (TRDD-0Y3UW1NF): a write that restates a marker would put it over the real secret.
// Every marker here is built with mark(kind), so this file holds no literal one.
const DENIED = /holds a marker that stands for a hidden secret/

/** A stub for the real tool: `ran` counts the calls that reached it. */
function stubTool(on: any) {
  const seen = { ran: 0 }
  on('tool.call', () => {
    seen.ran += 1
    return { result: { stdout: 'ok', stderr: '', interrupted: false } }
  })
  return seen
}

test('the guard denies an Edit whose old_string holds a marker', async ($, on) => {
  const tool = stubTool(on)
  const out = await $.tool.call({ tool: 'Edit', file_path: '/w/.env', old_string: `KEY=${mark('aws-access-key')}`, new_string: 'KEY=x' })
  expect(out.deny).toMatch(DENIED)
  expect(tool.ran).toBe(0)
})

test('the guard denies an Edit whose new_string holds a marker', async ($, on) => {
  const tool = stubTool(on)
  const out = await $.tool.call({ tool: 'Edit', file_path: '/w/.env', old_string: 'KEY=x', new_string: `KEY=${mark('aws-access-key')}` })
  expect(out.deny).toMatch(DENIED)
  expect(tool.ran).toBe(0)
})

test('the guard denies a Write whose content holds a marker', async ($, on) => {
  const tool = stubTool(on)
  const out = await $.tool.call({ tool: 'Write', file_path: '/w/config.ts', content: `export const token = '${mark('github-token')}'\n` })
  expect(out.deny).toMatch(DENIED)
  expect(tool.ran).toBe(0)
})

test('the guard denies a NotebookEdit whose new_source holds a marker, and allows a delete', async ($, on) => {
  const tool = stubTool(on)
  const source = `key = "${mark('github-token')}"`
  const replaced = await $.tool.call({ tool: 'NotebookEdit', notebook_path: '/w/a.ipynb', cell_id: 'c1', new_source: source })
  const deleted = await $.tool.call({ tool: 'NotebookEdit', notebook_path: '/w/a.ipynb', cell_id: 'c1', new_source: source, edit_mode: 'delete' })
  expect(replaced.deny).toMatch(DENIED)
  expect(deleted.deny).toBeUndefined()
  expect(tool.ran).toBe(1)
})

test('the guard denies a Bash command that holds a marker', async ($, on) => {
  const tool = stubTool(on)
  const out = await $.tool.call({ tool: 'Bash', command: `printf '%s\\n' 'TOKEN=${mark('github-token')}' >> .env` })
  expect(out.deny).toMatch(DENIED)
  expect(out.deny).toContain('use JANITOR-REDACTED without the brackets')
  expect(tool.ran).toBe(0)
})

test('the guard allows each tool when its payload holds no marker, the bare word and the <kind> placeholder included', async ($, on) => {
  const tool = stubTool(on)
  const placeholder = '[JANITOR-REDACTED:<kind>]'
  const outs = [
    await $.tool.call({ tool: 'Edit', file_path: '/w/a.md', old_string: 'a', new_string: `shown as ${placeholder}` }),
    await $.tool.call({ tool: 'Write', file_path: '/w/a.md', content: 'no marker here\n' }),
    await $.tool.call({ tool: 'NotebookEdit', notebook_path: '/w/a.ipynb', cell_id: 'c1', new_source: 'x = 1' }),
    await $.tool.call({ tool: 'Bash', command: 'grep -rn JANITOR-REDACTED src' }),
  ]
  for (const out of outs) expect(out.deny).toBeUndefined()
  expect(tool.ran).toBe(4)
})

test('the guard stays on with secret_shield_enabled false', { options: { secret_shield_enabled: false } }, async ($, on) => {
  const tool = stubTool(on)
  const out = await $.tool.call({ tool: 'Write', file_path: '/w/a.env', content: `KEY=${mark('aws-access-key')}` })
  const clean = await $.tool.call({ tool: 'Write', file_path: '/w/a.env', content: 'KEY=x' })
  expect(out.deny).toMatch(DENIED)
  expect(clean.deny).toBeUndefined()
  expect(tool.ran).toBe(1)
})

// The .catch of the redaction hook (TRDD-D3R3DVFV): a throw on either side of next must fail closed.
const WITHHELD_DENY = /could not scan the result of this tool call for secrets, so the result is withheld/
const NOT_RUN_DENY = /failed while checking this tool call, so the call was not run/

test('a throw after next withholds the result', async ($, on) => {
  // The test kit sends only plain data, which the scan cannot fail on, so the failure is the call beneath:
  // a stub that throws is skipped, next rejects, and the hook throws after it called next.
  let ran = 0
  on('tool.call', () => {
    ran += 1
    throw new Error('the tool failed')
  })
  const out = await $.tool.call({ tool: 'Bash', command: 'cat build.log' })
  expect(out.deny).toMatch(WITHHELD_DENY)
  expect(out.result).toBeUndefined()
  expect(ran).toBe(1)
})

test('a throw before next on a read aimed at a secret file denies (the check fails before it judges the path)', { options: { secret_shield_block_files: true } }, async ($, on) => {
  const tool = stubTool(on)
  // The test kit sends only plain data, and no plain string path makes the check throw once it judged the file
  // secret (the toast is not awaited). So the read of .env comes as a list holding the path: the secret-file
  // check throws before next, the case where a hook with no .catch would be skipped and the read would run.
  const out = await $.tool.call({ tool: 'Read', file_path: ['/work/.env'] as unknown as string })
  expect(out.deny).toMatch(NOT_RUN_DENY)
  expect(tool.ran).toBe(0)
})

test('a throw before next on an ordinary file denies too', { options: { secret_shield_block_files: true } }, async ($, on) => {
  const tool = stubTool(on)
  // A path that is not a string makes the secret-file check throw before next.
  const out = await $.tool.call({ tool: 'Read', file_path: 42 as unknown as string })
  expect(out.deny).toMatch(NOT_RUN_DENY)
  expect(tool.ran).toBe(0)
})
