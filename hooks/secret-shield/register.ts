import type { EngineInterface, Register } from 'claude-code'

import { addHits, countOf, isSecretFile, label, MARK_BODY, openKeyChars, redactDeep, redactText, type Hits } from './patterns'
import { shieldRow, withheldRow } from './rows'

// This session's tally; a reload starts it over, the all-time totals are in $.store.
const session: Hits = {}
const toasted = new Set<string>()

async function record($: EngineInterface, hits: Hits, source: string) {
  addHits(session, hits)
  const fresh = Object.keys(hits).filter(kind => !toasted.has(kind))
  if (fresh.length > 0) {
    for (const kind of fresh) toasted.add(kind)
    const what = Object.entries(hits).map(([kind, n]) => label(kind, n)).join(', ')
    $.ui.toast(`secret-shield hid ${what} from ${source}`)
  }
  const totals = ((await $.store.get('totals')) ?? {}) as Hits
  await $.store.set('totals', addHits({ ...totals }, hits))
}

function sourceOf(origin: { kind: string; tool?: unknown }): string {
  if (origin.kind === 'tool' && typeof origin.tool === 'string') return `${origin.tool} output`
  if (origin.kind === 'hook') return 'a hook'
  return 'the conversation'
}

function report(hits: Hits): string {
  const lines = Object.entries(hits)
    .sort((a, b) => b[1] - a[1])
    .map(([kind, n]) => `  ${label(kind, n)}`)
  return lines.length === 0 ? '  nothing yet' : lines.join('\n')
}

// The write-back guard (TRDD-0Y3UW1NF). Redaction shows Claude a marker in place of a secret; a write that restates
// that marker would put it over the real secret on disk. Built from MARK_BODY, the one source of the marker grammar.
// Not global, so no lastIndex is carried between calls. The placeholder written with <kind> in angle brackets does
// not match, which is the form docs and cards use.
const FULL_MARKER = new RegExp(MARK_BODY)
const WRITE_BACK_DENY =
  'secret-shield: this text holds a marker that stands for a hidden secret; the real file holds the secret, not the marker. ' +
  'Ask the user for the value or leave that line unchanged. To search for markers, use JANITOR-REDACTED without the brackets.'

/** Whether `value` holds a full marker. A non-string or absent field counts as empty. */
function holdsMarker(value: unknown): boolean {
  return typeof value === 'string' && value.match(FULL_MARKER) !== null
}

/** Whether a tool call would write a marker: Edit old_string or new_string, Write content, NotebookEdit new_source (not a delete), Bash command. */
function writesMarker(tool: string, input: Record<string, unknown>): boolean {
  if (tool === 'Edit') return holdsMarker(input.old_string) || holdsMarker(input.new_string)
  if (tool === 'Write') return holdsMarker(input.content)
  if (tool === 'NotebookEdit') return input.edit_mode !== 'delete' && holdsMarker(input.new_source)
  if (tool === 'Bash') return holdsMarker(input.command)
  return false
}

export const register: Register = (on, options) => {
  // WHY before the secret_shield_enabled return: markers already shown in a session outlive the option, so the
  // guard runs whenever the module loads. Flat rule, no file read: it relies on no tracked file holding a literal
  // marker (tests/test_no_literal_janitor_marker.py fails while one does); an edit restating such a line is denied.
  // The matcher keeps it to the four tools it reads; a second matcher-less tool.call hook is refused at load.
  on('tool.call', { tool: ['Edit', 'Write', 'NotebookEdit', 'Bash'] }, async ($, e, next) => {
    if (writesMarker(e.tool, e as unknown as Record<string, unknown>)) return { deny: WRITE_BACK_DENY }
    return next(e)
  })

  // off means no hook but the guard above is registered; anything other than an explicit false
  // (the default true, or a missing value) keeps the shield on, so it fails closed.
  if (options.secret_shield_enabled === false) return
  const blockFiles = options.secret_shield_block_files === true
  const scanPrompts = options.secret_shield_redact_prompts === true

  on('session.start', async ($, e, next) => {
    await $.command.register({
      name: 'janitor-secret-shield',
      description: 'What secret-shield has hidden from Claude, or dry-run it: /janitor-secret-shield test <text>',
      argumentHint: '[test <text>]',
    })
    return next(e)
  })

  on('session.append', async ($, e, next) => {
    const shielded = shieldRow(e, scanPrompts)
    if (shielded === undefined) return next(e)

    const stored = await next({ ...e, message: { ...e.message, content: shielded.content } })
    try {
      await record($, shielded.hits, sourceOf(e.origin))
    } catch {
      // The tally is a nicety; the row is already stored redacted.
    }
    return stored
  }).catch(($, e, next) => {
    // Never store what could not be scanned: the row keeps its shape, not its text.
    const content = next.called ? undefined : withheldRow(e, scanPrompts)
    return content === undefined ? next(e) : next({ ...e, message: { ...e.message, content } })
  })

  on('tool.call', async ($, e, next) => {
    if (blockFiles) {
      const path =
        e.tool === 'Read' || e.tool === 'Edit' || e.tool === 'Write' ? e.file_path
        : e.tool === 'NotebookEdit' ? e.notebook_path
        : undefined
      if (path !== undefined && isSecretFile(path)) {
        $.ui.toast(`secret-shield kept Claude out of ${path.split('/').pop()}`)
        return {
          deny:
            `secret-shield: ${path} holds secrets, and this session keeps Claude out of secret files. ` +
            'Ask the user for the specific non-secret value you need, or use the .env.example file instead.',
        }
      }
    }

    // Redact the tool's own record too: answered with a new `result`, core
    // maps it for the model and stores it as the call's result, so neither
    // the model nor the transcript's display copy keeps the secret.
    const ran = await next(e)
    // An error result comes back exactly as core gave it (TRDD-337UVA3J). This
    // reverts the tool.call error branch of b9207582: core validates a hook's
    // `result` against the tool's output schema even when isError is set, so a
    // hook-built `{ result: <text>, isError: true }` broke every Bash error with a
    // secret in it (2.1.318: "does not match its output shape"). The error text that
    // reaches the model is redacted by the session.append hook above, at door
    // tool-result (proven for Bash on Claude Code 2.1.318 by the 2026-11-04 live
    // probe). Unverified: whether the stored jsonl's structured toolUseResult field
    // still keeps the raw text.
    if (ran.deny !== undefined || ran.isError === true) return ran
    const { value, hits } = redactDeep(ran.result)
    if (countOf(hits) === 0) return ran
    try {
      await record($, hits, `${e.tool} output`)
    } catch {
      // The tally is a nicety.
    }
    // WHY (janitor#453): a private-key BEGIN line with no END line hides everything to the end of the text, later commands' output included, so say how much
    // is gone. It goes into `context`: the marker and the hidden span stay as they are.
    let context = ran.context
    try {
      const gone = (hits['private-key'] ?? 0) > 0 ? openKeyChars(ran.result) : 0
      if (gone > 0) context = [...(context ?? []), `secret-shield hid ${gone} characters of this result: a private-key BEGIN line has no END line, so the rest of that text is hidden with it.`]
    } catch {
      // The note is a nicety; a throw here would make .catch withhold the whole result.
    }
    return context === undefined ? { result: value as typeof ran.result } : { result: value as typeof ran.result, context }
  }).catch(($, e, next) => ({
    // WHY (TRDD-D3R3DVFV): a hook with no .catch that throws or overruns is skipped. Before next that lets a
    // blocked secret file be read; after next it lets the unredacted result through. This answer never calls
    // next and calls no $ API, so it cannot fail itself, and every branch fails closed: after next a deny
    // withholds the result, before next the call does not run, whether or not the file is a secret file.
    deny: next.called
      ? 'secret-shield could not scan the result of this tool call for secrets, so the result is withheld. Ask the user to check the output.'
      : 'secret-shield failed while checking this tool call, so the call was not run. Try again, or ask the user.',
  }))

  on('command.run', { command: 'janitor-secret-shield' }, async ($, e) => {
    const args = e.args.trim()
    if (args.startsWith('test')) {
      const sample = args.slice(4).trim()
      if (sample === '') return { text: 'Usage: /janitor-secret-shield test <text to scan>' }
      // WHY redactText and not redact: the dry run must hide what the live hooks hide, and they read a JSON line of a text as JSON (TRDD-CAZIKQVH).
      const { text, hits } = redactText(sample)
      return {
        text: countOf(hits) === 0
          ? 'secret-shield: nothing to hide in that text.'
          : `secret-shield would hide ${Object.entries(hits).map(([k, n]) => label(k, n)).join(', ')}:\n${text}`,
      }
    }
    const totals = ((await $.store.get('totals')) ?? {}) as Hits
    return {
      text: [
        `secret-shield is on${blockFiles ? ', and blocks secret files' : ''}${scanPrompts ? ', scanning prompts too' : ''}.`,
        `Hidden this session (${countOf(session)}):`,
        report(session),
        `Hidden all time (${countOf(totals)}):`,
        report(totals),
      ].join('\n'),
    }
  })
}
