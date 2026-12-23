import { basename, rx, shlex, strip } from "./py"

// Does a shell command print a process environment where an agent can read or store it (janitor issue #354)?
// A dump passes only when the next stage of its own pipeline reduces it to a count or to variable names, so no value
// can reach a file or the conversation. It reads words, not meaning: an alias, a variable that holds a command name, a
// wrapper with options of its own (`sudo -u root env`, `timeout 5 env`, `xargs env`), `docker exec ... env` and a
// program that prints its own environment (`perl -e 'print %ENV'`, `jq -n env`) are out of reach; the detector
// scripts/detectors/env-secret-on-disk.py looks for what passes here.

const MAX_DEPTH = 4 // nesting of bash -c, eval, $(...) and here-documents that is followed
const WRAPPERS = ["sudo", "command", "exec", "nohup", "time", "builtin", "noglob"]
/** Words that open a command position: `{ env; }`, `if x; then env; fi`, `! env`. */
const KEYWORDS = ["{", "!", "if", "then", "else", "elif", "while", "until", "do"]
const SHELLS = ["sh", "bash", "zsh", "dash", "ksh"]
const INTERPRETERS = ["python", "node", "deno", "bun"]
const ASSIGNMENT = rx(String.raw`^[A-Za-z_]\w*=`)
/** -c, -lc, -ec: the next word is a command. */
const COMMAND_OPTION = /^-[A-Za-z]*c[A-Za-z]*$/
const PROC_ENVIRON = rx(String.raw`/proc/(?:[^/\s]*/+)*environ\b`)
const WHOLE_ENV = rx(String.raw`\bos\.environb?\b(?!\s*(?:\[|\.get\(|\.pop\(|\.setdefault\())|\bprocess\.env\b(?!\s*[.\[])`)
/** `<<` or `<<-` with its delimiter, never the here-string `<<<`. */
const HEREDOC = rx(String.raw`(?<!<)<<(?!<)-?[ \t]*(?:'([^']+)'|"([^"]+)"|\\?(\w+))`, "g")
const LETTERS = /^\p{L}+$/u

type Stage = { argv: string[]; toFile: boolean; hereString: string | null }
const stage = (): Stage => ({ argv: [], toFile: false, hereString: null })

/**
 * The text with every command substitution replaced by $SUBST, and the body of each. The whole text is scanned, not
 * the words of a stage: that is what catches one in a here-string, in an assignment and inside a path.
 */
function splitSubstitutions(text: string): [string, string[]] {
  let out = ""
  const bodies: string[] = []
  let single = false
  let double = false
  let i = 0
  while (i < text.length) {
    const ch = text[i]!
    if (single) single = ch !== "'"
    else if (ch === "\\" && i + 1 < text.length) {
      out += text.slice(i, i + 2)
      i += 2
      continue
    } else if (ch === "'" && !double) single = true
    else if (ch === '"') double = !double
    else if (text.startsWith("$(", i) && !text.startsWith("$((", i)) {
      let depth = 1
      let j = i + 2
      while (j < text.length && depth > 0) {
        depth += text[j] === "(" ? 1 : text[j] === ")" ? -1 : 0
        j++
      }
      bodies.push(text.slice(i + 2, depth === 0 ? j - 1 : j))
      out += "$SUBST"
      i = j
      continue
    } else if (ch === "`") {
      let j = text.indexOf("`", i + 1)
      if (j === -1) j = text.length
      bodies.push(text.slice(i + 1, j))
      out += "$SUBST"
      i = j + 1
      continue
    }
    out += ch
    i++
  }
  return [out, bodies]
}

const isInterpreter = (name: string): boolean => INTERPRETERS.some(prefix => name.startsWith(prefix))

function stripPrefix(argv: readonly string[]): string[] {
  let from = 0
  while (from < argv.length) {
    const word = argv[from]!
    if (word === "function") from += 2 // `function f { env; }`: the name is no command, the brace opens the body
    else if (WRAPPERS.includes(word) || KEYWORDS.includes(word) || ASSIGNMENT.test(word)) from++
    else break
  }
  return argv.slice(from)
}

/** The BSD keyword e (no dash) or the option -E. A dashed -e only means every process. */
function psShowsEnvironment(args: readonly string[]): boolean {
  let skip = false
  for (const arg of args) {
    if (skip) { skip = false; continue }
    const dashed = arg.startsWith("-")
    const letters = arg.replace(/^-+/, "")
    if (!LETTERS.test(letters)) continue // a pid, a format list
    if (dashed ? letters.includes("E") : letters.includes("e")) return true
    skip = "opOutUgG".includes(letters[letters.length - 1]!) // the next word is this option's value
  }
  return false
}

// The first three are those of hooks/secret-shield/patterns.ts, which this module may not import, and of
// scripts/lib/secret_names.py; tests/test_secret_names.py is what compares such copies. The fourth has the words an
// environment holds that the shield's list does not.
const SECRET_NAME = /(^|[_.-])(secrets?|token|password|passwd|passphrase|pwd|pass|api_?key|apikey|private_?key|access_?key|access_?token|auth_?key|auth_?token|client_?secret|secret_?key|credentials?|signing_?key|encryption_?key|session_?key|master_?key)([_.-]|$)/
const NOT_SECRET_NAME = /[_.-](url|uri|endpoint|path|file|dir|name|type|expiry|expires|expires_at|ttl|length|header|id|count|limit|size|prefix|env|var|mode|enabled|required|policy|hint|prompt|label|placeholder|field|format)$/
const STRONG_NAME = /(^|_)(storage|account)_?key(_|$)/
const ENV_EXTRA_NAME = /(^|[_.-])(pat|cookies?|oauth|bearer|key)([_.-]|$)/

/** Does the NAME of a variable say that its value is a secret? */
export function isSecretName(name: string): boolean {
  if (name === "PWD") return false // the working directory, not a password
  const snake = name.replace(/([a-z0-9])([A-Z])/g, "$1_$2").toLowerCase().replace(/[-.]/g, "_")
  return (SECRET_NAME.test(snake) || STRONG_NAME.test(snake) || ENV_EXTRA_NAME.test(snake)) && !NOT_SECRET_NAME.test(snake)
}

function commandDumps(words: readonly string[]): string | null {
  const argv = stripPrefix(words)
  if (argv.length === 0) return null
  const command = basename(argv[0]!)
  const args = argv.slice(1)
  if (command === "env") {
    let i = 0
    while (i < args.length) { // step over env's own options and NAME=value words
      const arg = args[i]!
      if (["-u", "-S", "-P", "-C"].includes(arg)) i += 2
      else if (arg.startsWith("-") || arg.includes("=")) i++
      else return commandDumps(args.slice(i)) // env runs a command: judge that one
    }
    return args.includes("-i") ? null : "env with no command prints the whole environment"
  }
  if (command === "printenv") {
    const names = args.filter(a => !a.startsWith("-"))
    if (names.length === 0) return "printenv with no name prints the whole environment"
    const secret = names.find(isSecretName)
    return secret === undefined ? null : `printenv prints the value of ${secret}`
  }
  if (command === "ps" && psShowsEnvironment(args)) return "ps with the keyword e or the option -E prints the environment of other processes"
  if (["export", "declare", "typeset"].includes(command) && args.every(a => a.startsWith("-")) && !args.some(a => a.toLowerCase().includes("f"))) {
    return `${command} with no name prints every variable it covers`
  }
  if (command === "set" && args.length === 0) return "set with no argument prints every shell variable"
  if (command === "pm2" && args[0] === "env") return "pm2 env prints the environment of a managed process"
  if (args.some(a => PROC_ENVIRON.test(a))) return "the command reads /proc/<pid>/environ"
  if (isInterpreter(command) && WHOLE_ENV.test(args.join(" "))) return "an inline script reads the whole environment mapping"
  return null
}

/** cut -d= -f1, in any order, joined or not: keeps what stands before the first equals sign. */
function cutKeepsNames(args: readonly string[]): boolean {
  if (args.includes("--complement")) return false // keeps every field but the first: the values
  let delimiter: string | undefined
  let fields: string | undefined
  for (let i = 0; i < args.length; i++) {
    const arg = args[i]!
    if (arg === "-d" && i + 1 < args.length) delimiter = args[++i]
    else if (arg.startsWith("-d") && arg.length > 2) delimiter = arg.slice(2)
    else if (arg === "-f" && i + 1 < args.length) fields = args[++i]
    else if (arg.startsWith("-f") && arg.length > 2) fields = arg.slice(2)
    else if (arg.startsWith("--fields=")) fields = arg.slice("--fields=".length)
    else if (arg.startsWith("--delimiter=")) delimiter = arg.slice("--delimiter=".length)
  }
  return delimiter === "=" && fields === "1"
}

function onlyCountsOrNames(words: readonly string[]): boolean {
  const argv = stripPrefix(words)
  if (argv.length === 0) return false
  const command = basename(argv[0]!)
  const args = argv.slice(1)
  if (command === "wc") return true
  if (command === "grep") return args.some(a => ["--count", "--quiet", "--silent"].includes(a) || /^-[A-Za-z]*[cq][A-Za-z]*$/.test(a))
  return command === "cut" && cutKeepsNames(args)
}

type HereDocument = { header: string; body: string; expands: boolean }

/**
 * Gives a line of a command without its comment, as a shell reads one: it ends with the line, and a # inside a word starts
 * none (written \#, for shlex takes every # for one). Made for one command: an open quote goes on in the next line.
 */
function commentRemover(): (row: string) => string {
  let quote = ""
  return row => {
    let out = ""
    let inWord = false
    for (let k = 0; k < row.length; k++) {
      let c = row[k]!
      if (c === "\\" && quote !== "'") c += row[++k] ?? ""
      else if (quote !== "") quote = c === quote ? "" : quote
      else if (c === "'" || c === '"') quote = c
      else if (c === "#") {
        if (!inWord) break
        c = "\\#"
      }
      out += c
      inWord = !" \t;&|()<>".includes(c)
    }
    return out
  }
}

/** The command without its here-document bodies, and each body. An unquoted delimiter lets the shell run $(...) in it. */
function splitHeredocs(command: string, read: (row: string) => string): [string, HereDocument[]] {
  const all = command.split("\n")
  const kept: string[] = []
  const found: HereDocument[] = []
  let i = 0
  while (i < all.length) {
    const line = read(all[i++]!)
    kept.push(line)
    for (const m of line.matchAll(HEREDOC)) {
      const delimiter = m[1] ?? m[2] ?? m[3]
      const quoted = m[3] === undefined || m[0].includes("\\")
      const body: string[] = []
      while (i < all.length && strip(all[i]!) !== delimiter) body.push(all[i++]!)
      i++ // the delimiter line itself
      found.push({ header: line, body: body.join("\n"), expands: !quoted })
    }
  }
  return [kept.join("\n"), found]
}

/** Pipelines of stages; null when a quote never closes. `lineEnd` stands for each line break. */
function parse(text: string, lineEnd = " ; "): Stage[][] | null {
  const tokens = shlex(text.replaceAll("\n", lineEnd), true)
  if (tokens === null) return null
  const pipelines: Stage[][] = [[stage()]]
  for (let i = 0; i < tokens.length; i++) {
    const token = tokens[i]!
    const pipeline = pipelines[pipelines.length - 1]!
    const now = pipeline[pipeline.length - 1]!
    if (token === "|" || token === "|&") pipeline.push(stage())
    else if ([">", ">>", ">|", "&>", "&>>", ">&"].includes(token)) {
      if (["1", "2"].includes(now.argv[now.argv.length - 1] ?? "")) now.argv.pop() // a file descriptor before the redirect
      const target = tokens[++i] ?? ""
      // 2>&1 joins the pipe. True also for 2>file: a false deny, never a false allow.
      if (target !== "/dev/null" && !(token === ">&" && target === "1")) now.toFile = true
    } else if (token === "<<<") now.hereString = tokens[++i] ?? ""
    else if (token === "<" || token === "<<") continue // the word that follows stays in argv, so /proc/<pid>/environ is seen
    else if ([...token].every(c => ";&|()<>".includes(c))) pipelines.push([stage()])
    else now.argv.push(token)
  }
  return pipelines
}

/** Commands that this stage hands to a shell. */
function nestedCommands(argv: readonly string[], hereString: string | null): string[] {
  const name = basename(argv[0]!)
  if (name === "eval") return [argv.slice(1).join(" ")]
  if (!SHELLS.includes(name)) return []
  const nested: string[] = []
  const at = argv.findIndex((word, index) => index > 0 && COMMAND_OPTION.test(word))
  if (at !== -1) nested.push(...argv.slice(at + 1, at + 2))
  if (hereString) nested.push(hereString)
  return nested
}

/**
 * Why `command` must be denied, or null. It is read twice: with shlex, to which a # hides all that follows, on later
 * lines too, and as a shell reads comments. The first reading keeps every refusal of the Python guard.
 */
export function environmentDump(command: string, depth = 0): string | null {
  return dump(command, depth, false) ?? (command.includes("#") ? dump(command, depth, true) : null)
}

function dump(command: string, depth: number, asShell: boolean): string | null {
  if (depth > MAX_DEPTH) return `commands nested more than ${MAX_DEPTH} levels deep cannot be checked, and a dump can hide in them`
  const inner = (commands: readonly string[]): string | null => {
    for (const one of commands) {
      const reason = environmentDump(one, depth + 1)
      if (reason !== null) return reason
    }
    return null
  }
  // A quoted text keeps its line breaks in the second reading, for the shell that `sh -c` starts ends a comment there too.
  const lineEnd = asShell ? "\n ; " : " ; "
  const [bare, heredocs] = splitHeredocs(command, asShell ? commentRemover() : row => row)
  for (const { header, body, expands } of heredocs) {
    const heads = (parse(header) ?? []).flat().map(s => stripPrefix(s.argv)).filter(argv => argv.length > 0).map(argv => basename(argv[0]!))
    const script = heads.some(h => SHELLS.includes(h)) ? inner([body]) : null
    if (script !== null) return script
    if (heads.some(isInterpreter) && WHOLE_ENV.test(body)) return "an inline script reads the whole environment mapping"
    const run = expands ? inner(splitSubstitutions(body)[1]) : null
    if (run !== null) return run
  }
  const [text, bodies] = splitSubstitutions(bare)
  const substituted = inner(bodies)
  if (substituted !== null) return substituted
  for (const pipeline of parse(text, lineEnd) ?? []) {
    for (const [n, { argv: raw, toFile, hereString }] of pipeline.entries()) {
      const argv = stripPrefix(raw)
      if (argv.length === 0) continue
      const nested = inner(nestedCommands(argv, hereString))
      if (nested !== null) return nested
      if (isInterpreter(basename(argv[0]!)) && hereString && WHOLE_ENV.test(hereString)) return "an inline script reads the whole environment mapping"
      const reason = commandDumps(argv)
      if (reason === null) continue
      if (toFile) return reason + ", and the command stores it in a file"
      if (!onlyCountsOrNames(pipeline[n + 1]?.argv ?? [])) return reason + ", and nothing reduces it to a count or to names"
    }
  }
  return null
}
