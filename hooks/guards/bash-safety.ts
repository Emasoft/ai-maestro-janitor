import { environmentDump } from "./env-dump"
import { field, type Answer, type Call, type Io } from "./io"
import { cut, isYes, normalise, reprList, rx, strip, stripChars } from "./py"

// Bash guard, off until pre_bash_safety_enabled is set. It denies a command when the COMBINATION is the danger, which
// no pattern on one word can see:
//   a secret file, variable or the whole environment on one side of a pipe, and something that sends data on the other
//   a write to a git hook, an ssh, aws or gnupg file, or a GitHub workflow (how an intruder stays)
//   a gh post that carries an email address, mentions a stranger, or goes to a repository of somebody else
//   a printed process environment (env-dump.ts)
// With pre_bash_safety_allow_override it asks instead of denying.

const SOURCES = [
  rx(String.raw`~/\.ssh/(?:id_rsa|id_ed25519|known_hosts|authorized_keys)\b`),
  rx(String.raw`~/\.aws/(?:credentials|config)\b`),
  rx(String.raw`~/\.npmrc\b`),
  rx(String.raw`~/\.git[-_]credentials\b`),
  rx(String.raw`~/\.gnupg/`),
  rx(String.raw`~/\.netrc\b`),
  rx(String.raw`~/\.docker/config\.json`),
  rx(String.raw`~/\.kube/config`),
  rx(String.raw`/etc/(?:shadow|passwd)\b`),
  // AWS_[A-Z_]*(?:KEY|TOKEN), not AWS_(?:ACCESS|SECRET)_KEY: that one missed AWS_SECRET_ACCESS_KEY and
  // AWS_SESSION_TOKEN, the two names that matter most (TRDD-E9LMBNPE).
  rx(String.raw`\$\{?(?:GITHUB_TOKEN|GH_TOKEN|NPM_TOKEN|AWS_[A-Z_]*(?:KEY|TOKEN)[A-Z_]*|ANTHROPIC_API_KEY|OPENAI_API_KEY|HF_TOKEN)\}?`),
  // `env` alone in its part of the command, with or without options: "envsubst" and "environ" are other words.
  rx(String.raw`^\s*env\s*$`),
  rx(String.raw`^\s*env\b\s*(?:-\S+\s*)*$`),
]

const SINKS = [
  rx(String.raw`\bcurl\b[^\n]*?\b(?:-X\s+POST|-X\s+PUT|--data|--data-binary|-d\s|-F\s|-T\s|--upload-file)`),
  rx(String.raw`\bwget\b[^\n]*?--post-(?:data|file)\b`),
  rx(String.raw`\b(?:curl|http|httpie|wget|axios|fetch)\b[^\n]*?\bhttps?://`),
  rx(String.raw`\b(?:nc|netcat|ncat|socat)\b\s+\S`),
  rx(String.raw`/dev/(?:tcp|udp)/`),
  rx(String.raw`\b(?:scp|sftp|rsync)\b.*?:[^/\s]`),
  // cspell:disable-next-line
  rx(String.raw`\b(?:webhook\.site|requestbin\.com|pipedream\.net|hookbin\.com|smee\.io|ngrok\.io|trycloudflare\.com|loca\.lt|api\.telegram\.org/bot\d|discord\.com/api/webhooks)\b`),
]

// `<`, `<<<` and `<(` separate for the reason `|` does: they feed a source into a sink, and without them the redirect
// form of a caught command passed. `<<<` stands before `<`, or a here-string would be cut as `<` and a rest.
const SEPARATOR = rx(String.raw`\s*(?:\||;|&&|\|\||\bxargs\b|<<<|<\(|<)\s*`, "g")

const PROTECTED = [
  rx(String.raw`\.git/hooks/(?:pre-commit|post-commit|pre-push|post-push|pre-merge-commit|prepare-commit-msg|commit-msg|pre-rebase|post-receive|update)\b`),
  rx(String.raw`~/\.ssh/(?:authorized_keys|config|known_hosts)\b`),
  rx(String.raw`~/\.aws/(?:credentials|config)\b`),
  rx(String.raw`~/\.gnupg/`),
  rx(String.raw`\.github/workflows/[^\s/]+\.ya?ml\b`),
]
// Any > or >> but an fd dup (2>&1): the shell needs no space around it, so a pattern that did let `>>~/.ssh/...` pass.
const WRITES = rx(String.raw`\b(?:tee|cp|mv|install|ln|chmod\s+\+x|touch)\b|>>?(?!&)`)

// gh api posts in three ways: -X, --method, and no method at all once a field is given ("POST if any parameters were added").
const VERB = "(?:[Pp][Oo][Ss][Tt]|[Pp][Aa][Tt][Cc][Hh]|[Pp][Uu][Tt]|[Dd][Ee][Ll][Ee][Tt][Ee])"
const PUBLISHES = rx(
  String.raw`\bgh\s+(?:issue|pr|release|gist)\s+(?:create|comment|edit|review)\b`
  + String.raw`|\bgh\s+api\b[^|;]*(?:-X|--method)[\s=]*` + VERB + String.raw`\b`
  + String.raw`|\bgh\s+api\b[^|;]*(?:-f|-F|--raw-field|--field)[\s=]`,
)
const EMAIL = rx(String.raw`[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}`, "g")
// The owner of the shared account: the one name that may be mentioned, and the fallback when gh names no user.
const OWNER = "emasoft"
// Measured with `gh api markdown` (janitor#172): GitHub links an @name only at a word boundary and never before "/",
// "_" or "-", so @types/node, @lru_cache and an address page nobody.
const MENTION = rx(String.raw`(?<![A-Za-z0-9._%+\-/])@([A-Za-z0-9][A-Za-z0-9-]{0,38})(?![A-Za-z0-9_/-])`, "g")
// Nor inside code: the same word is a page in prose and harmless in backticks.
const CODE = rx("```.*?```|`[^`\\n]*`", "sg")

const TARGETS = [
  rx(String.raw`--repo[\s=]([A-Za-z0-9][A-Za-z0-9._-]*)/([A-Za-z0-9._-]+)`, "g"),
  rx(String.raw`(?<![A-Za-z0-9])-R[\s=]([A-Za-z0-9][A-Za-z0-9._-]*)/([A-Za-z0-9._-]+)`, "g"),
  rx(String.raw`https://github\.com/([A-Za-z0-9][A-Za-z0-9._-]*)/([A-Za-z0-9._-]+)`, "g"),
  rx(String.raw`\bgh\s+api\b[^|;\n]*?\brepos/([A-Za-z0-9][A-Za-z0-9._-]*)/([A-Za-z0-9._-]+)`, "g"),
]
// The text before the payload. A repository named inside a body is content, not where the post goes.
const PAYLOAD = rx(String.raw`<<|--body\b|--raw-field\b|--field\b|\s-[bfF]\s`)
const GITHUB_HOST = rx(String.raw`^github\.com:\s*\n((?:[ \t]+.*\n?)*)`, "m")
const HOST_USER = rx(String.raw`^\s*user:\s*(\S+)\s*$`, "m")

const any = (patterns: readonly RegExp[], text: string): boolean => patterns.some(p => p.test(text))

export function exfilChain(command: string): string | null {
  const text = normalise(command)
  const parts = text.split(SEPARATOR)
  if (parts.length < 2) return null
  const source = parts.find(part => part !== "" && any(SOURCES, part))
  const sink = parts.find(part => part !== "" && any(SINKS, part))
  const [from, to] = source !== undefined && sink !== undefined ? [source, sink] : uploadedSecret(text) ?? []
  if (from === undefined || to === undefined) return null
  return `compositional exfil chain — sensitive source (\`${cut(from, 80)}\`) piped/chained into a network sink (\`${cut(to, 80)}\`). Either piece is fine alone; the combination is the attack.`
}

// The first of SINKS has a word boundary before the dash, so it sees an option only inside a word. Here it stands after a
// space or a quote. No address is asked for, so this is narrower: the secret must flow into curl from another part of its own pipeline.
const UPLOAD = rx(String.raw`\bcurl\b[^\n]*?(?<![^\s"'])(?:-X["']?\s+["']?(?:POST|PUT)|--data|--upload-file|-[dFT]["']?\s)`)
const COMMAND_END = rx(String.raw`;|&&|\|\|`)

function uploadedSecret(text: string): [string, string] | undefined {
  for (const pipeline of text.split(COMMAND_END)) {
    const parts = pipeline.split(SEPARATOR)
    const to = parts.findIndex(part => UPLOAD.test(part))
    const from = parts.findIndex((part, n) => n !== to && any(SOURCES, part))
    if (to !== -1 && from !== -1) return [parts[from]!, parts[to]!]
  }
  return undefined
}

export function protectedWrite(command: string): string | null {
  const text = normalise(command)
  if (!WRITES.test(text)) return null
  for (const pattern of PROTECTED) {
    const hit = pattern.exec(text)
    if (hit) {
      return `surgical write to sensitive path \`${hit[0]}\` — this class of edit is the canonical persistence trick `
        + "(git-hook install, ssh authorized_keys, aws credentials). If this is intentional, set "
        + "CLAUDE_PLUGIN_OPTION_PRE_BASH_SAFETY_ALLOW_OVERRIDE=true to confirm per call."
    }
  }
  return null
}

/** Reads the raw command: the payload is usually a here-document, and the addresses stand in it as they are. */
export function leakingPost(command: string): string | null {
  if (!PUBLISHES.test(command)) return null
  const emails = [...new Set(command.match(EMAIL) ?? [])].sort()
  if (emails.length > 0) {
    return `this gh publish carries ${emails.length} email address(es) (e.g. ${emails[0]!.slice(0, 3)}…) — the repo may be PUBLIC and GitHub keeps edit history, `
      + "so redaction later does not undo it. Replace them with placeholders (<account-A>) before publishing. This is a PII leak, not a mention: verified "
      + "against `gh api markdown` (janitor#172), `user@" // in two parts, or the commit scan takes it for an address
      + "gmail.com` renders as a `mailto:` link, not an @mention — the address does not page its domain."
  }
  const names = [...command.replace(CODE, " ").matchAll(MENTION)].map(m => m[1]!.toLowerCase())
  const strangers = [...new Set(names.filter(name => name !== OWNER))].sort()
  if (strangers.length === 0) return null
  return `this gh publish @mentions ${reprList(strangers)} — that pages real GitHub accounts from the owner's identity. `
    + `Only @${OWNER} (the PRRD G1.1 self-ID line) is sanctioned; name anyone else without the @.`
}

/** The repositories a gh post names before its payload, each once, in the order the patterns find them. */
export function postTargets(command: string): string[] {
  if (!PUBLISHES.test(command)) return []
  const head = command.slice(0, PAYLOAD.exec(command)?.index ?? command.length)
  return [...new Set(TARGETS.flatMap(pattern => [...head.matchAll(pattern)].map(m => `${m[1]}/${m[2]}`)))]
}

/** The user gh is signed in as, from its own file: a network call has no place in front of a command. */
export function signedInUser(hosts: string): string {
  const user = HOST_USER.exec(GITHUB_HOST.exec(hosts)?.[1] ?? "")?.[1]
  return user === undefined ? OWNER : stripChars(strip(user), "\"'")
}

async function foreignPost(io: Io, command: string): Promise<string | null> {
  const targets = postTargets(command)
  if (targets.length === 0) return null
  const hosts = await io.read(`${(await io.variable("HOME")) ?? ""}/.config/gh/hosts.yml`).catch(() => "")
  const user = signedInUser(hosts)
  const foreign = targets.find(target => target.split("/")[0]!.toLowerCase() !== user.toLowerCase())
  if (foreign === undefined) return null
  return `this gh command publishes to ${foreign}, which is not owned by the gh auth user (${user}) — the shared identity means a stray post is indistinguishable `
    + "from the owner speaking; get explicit user approval or drop the target."
}

function printedEnvironment(plugin: string, command: string): string | null {
  const reason = environmentDump(command)
  if (reason === null) return null
  return `${reason}. A printed environment ends up in a file or in the conversation, and both are stored on disk. `
    + "Count it (`env | wc -l`), list its names (`env | cut -d= -f1`), or read chosen variables of one process with "
    + `\`uv run ${plugin}/scripts/janitor_env.py --pid <PID> --allow 'NAME*'\` (the value of a secret-named variable stays hidden).`
}

export async function bashSafety(io: Io, call: Call): Promise<Answer> {
  if (!isYes(await io.option("PRE_BASH_SAFETY_ENABLED"), false)) return {}
  const command = field(call.input, "command")
  const reason = exfilChain(command) ?? protectedWrite(command) ?? leakingPost(command) ?? (await foreignPost(io, command)) ?? printedEnvironment(io.plugin, command)
  if (reason === null) return {}
  return { decision: isYes(await io.option("PRE_BASH_SAFETY_ALLOW_OVERRIDE"), false) ? "ask" : "deny", reason: `[pre-bash-safety] ${reason}` }
}
