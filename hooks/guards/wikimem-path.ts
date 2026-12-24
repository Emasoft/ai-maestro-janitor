import { field, type Answer, type Call, type Io } from "./io"
import { basename, isNotNo, path, rx, splitSpaces, strip } from "./py"

// memgrep is the only way to write a memory page (owner ruling 2026-08-22, TRDD-VOWAUVE5): it builds each element
// itself, so a malformed page cannot exist, and a page written by hand has lost that guarantee. This guard denies the
// edit tools on a page, and a Bash command that writes or removes one.
// It reads the command as text. A target that only exists at run time (`xargs rm`, `> "$FILE"`, `python -c`) is out of
// sight; post-edit.ts lints what was edited. Where it is unsure about a command that names a page, it denies.

const PAGE = rx(String.raw`(?:^|/)memory/.*\.md$`)
// .maint-staging/ and .memgrep/ are memgrep's own.
const NOT_A_PAGE = rx(String.raw`(?:^|/)user-mem/|(?:^|/)\.memgrep/|(?:^|/)MEMORY\.md$|(?:^|/)memory-index\.md$|(?:^|/)\.maint-staging/`)
const TREE = rx(String.raw`(?:^|/)memory(?:/|$)`)
const NOT_A_TREE = rx(String.raw`(?:^|/)user-mem/|(?:^|/)\.memgrep/|(?:^|/)\.maint-staging/`)
/** The backup copy of the user memory: a copy out of it into a memory folder is how a lost store comes back. */
const MIRROR = "ai-maestro-janitor-memory"

const REASON = `This is a wikimem memory page, and memgrep is the only write path to one
(USER ruling 2026-08-22, TRDD-VOWAUVE5).

Use the write verb that matches the intent — each SYNTHESISES the element, so a malformed
atom/page/lesson is impossible by construction, and each validates + reindexes as it writes:

  memgrep new-mem-topic     --scope local --name N --tier component --type reference --description "..."
  memgrep new-mem-atom      --page <path> --desc "..." --keywords "..."  # a new fact (body on stdin)
  memgrep update-mem-atom   --page <path> --lesson --atom <id> --keywords "..."  # a [^N] lesson
  memgrep update-mem-topic  --page <path> --old-file F1 --new-file F2   # CAS replace of exact text
  memgrep update-mem-atom   --page <path> --atom <id> --body-file F     # rewrite ONE atom, id kept (a call changing nothing is refused)
  memgrep migrate-mem-atom  <atom> --from <page> --to <page>            # move an atom + its lessons

Also available: \`delete-mem-topic\`/\`delete-mem-atom\` (remove, never bypassing the recall
guarantees), \`merge-mem-topic\`/\`merge-mem-atom\` (fold duplicates together), \`split-mem-topic\`/
\`split-mem-atom\` (break up an over-long page or atom), \`move-mem-atom\` (lift an atom out of a
footer section), and \`reference-mem-topic\`/
\`reference-mem-atom\` (wire a bidirectional \`[[wikilink]]\`) — reach for whichever matches the
edit you actually intend, instead of hand-authoring it.

Correct a WRONG fact with \`update-mem-atom --lesson --supersedes\` (same atom id) — never by
overwriting it. Then: \`memgrep validate <page> && memgrep lint <page>\`.

Editing the file directly bypasses the parser, the CAS staleness guard, and the scope lock, so
the corpus loses the guarantees the memory system is built on. Nothing here forbids the CONTENT
you were about to write — only the path it takes to get in.`
const SHELL_REASON = `${REASON}

The blocked command wrote to (or destroyed) a memory page THROUGH THE SHELL. Run the memgrep
verb DIRECTLY instead — never shell-redirect, pipe, copy or sed into a page. Feeding stdin via
a heredoc INTO a memgrep verb is fine (that is memgrep's normal channel); anything that bypasses
it is not. If you were copying a page into or out of a memory tree, do it with a memgrep verb
(\`migrate-mem-atom\`, \`merge-mem-topic\`, ...) or ask the janitor repair flow to do it.
`

const RESTORES = ["checkout", "restore", "stash", "reset", "revert", "merge", "rebase", "pull"]
// The longest operator first. `>&1` duplicates a descriptor and names no file; `>|` is one operator.
const REDIRECT = rx(String.raw`(?:>>|2>>|&>>|>\||2>|&>|<>|>)(?!>&)\s*(\S+)`, "g")
// grep -i is no in-place edit: only sed and perl are looked at. The page may stand anywhere in the command.
const SED_IN_PLACE = rx(String.raw`\bsed\b[^\n|;&]*?\s-i\b`)
const PERL_IN_PLACE = rx(String.raw`\bperl\b[^\n|;&]*?\s-(?:pi|p|i)\b`)
// Quotes are not read here, so `echo 'a; rm memory/p.md'` is denied. That is the safe side.
const SEGMENT = rx(String.raw`&&|\|\||(?<!>)\||;|\n`)
/** "&" that ends a command, not the one of `2>&1`, `&>file` or `\&`. */
const BACKGROUND = rx(String.raw`(?<![<>&\\])&(?![&>])`, "g")
/** Programs that run the command after them, and the words a shell allows before one. */
const WRAPPERS = ["sudo", "env", "command", "exec", "nohup", "time", "builtin"]
const OPENERS = ["{", "!", "if", "then", "else", "elif", "while", "until", "do"]
const ASSIGNMENT = rx(String.raw`^[A-Za-z_]\w*=`)
const COPIES = ["cp", "rsync", "install"]
const REMOVES = ["rm", "unlink", "shred", "rmdir"]

const unquote = (token: string): string => token.length >= 2 && token[0] === token[token.length - 1] && (token[0] === '"' || token[0] === "'") ? token.slice(1, -1) : token
const isPage = (p: string): boolean => p.endsWith(".md") && PAGE.test(p) && !NOT_A_PAGE.test(p)
const inTree = (p: string): boolean => { const clean = p === "" ? "" : path(p); return clean !== "" && TREE.test(clean) && !NOT_A_TREE.test(clean) }
const isMemory = (token: string): boolean => { const p = unquote(token); return isPage(p) || inTree(p) }
/** A whole folder name: a look-alike such as x-ai-maestro-janitor-memory gets no exemption. */
const inMirror = (p: string): boolean => p.split("/").includes(MIRROR)
const inTrash = (p: string): boolean => path(p).split("/").includes(".trashcan")
const operands = (tokens: readonly string[]): string[] => tokens.filter(token => !token.startsWith("-"))

export const isMemoryPage = (file: string): boolean => file !== "" && isPage(path(file))

/** Where the command of a segment stands: `sudo -n rm p`, `A=1 rm p` and `do rm p` all run rm. */
function commandAt(tokens: readonly string[]): number {
  const last = tokens.length - 1
  let at = 0
  while (at < last) {
    if (WRAPPERS.includes(tokens[at]!)) {
      at++
      while (at < last && tokens[at]!.startsWith("-")) at += ["-u", "-g"].includes(tokens[at]!) ? 2 : 1
    } else if (OPENERS.includes(tokens[at]!) || ASSIGNMENT.test(tokens[at]!)) at++
    else break
  }
  return Math.min(at, last)
}

function segmentWrites(segment: string): boolean {
  const tokens = splitSpaces(strip(segment))
  const at = commandAt(tokens)
  // What may write a page: memgrep, and git putting back a committed one. Each must be the command: as a word after `rm page`
  // it excused the removal. The janitor's safe-delete needs no excuse, since no rule below knows its name.
  if (tokens[0]!.endsWith("memgrep") || (tokens[at] === "git" && RESTORES.includes(operands(tokens.slice(at + 1))[0] ?? ""))) return false

  for (const m of segment.matchAll(REDIRECT)) {
    const target = m[1]!
    if (!target.startsWith(">(") && !target.startsWith("<(") && isMemory(target)) return true // `>(cmd)` is a command
  }
  // Every operand of tee is a file it writes; what stands before it only reads.
  const tee = tokens.indexOf("tee")
  if (tee !== -1 && operands(tokens.slice(tee + 1)).some(isMemory)) return true
  if ((SED_IN_PLACE.test(segment) || PERL_IN_PLACE.test(segment)) && tokens.some(isMemory)) return true

  const command = tokens[at]!
  const rest = tokens.slice(at + 1)
  const names = operands(rest)
  if (COPIES.includes(command)) {
    const to = unquote(names[names.length - 1] ?? "")
    const from = names.length >= 2 ? unquote(names[0]!) : ""
    if (to !== "" && !(inMirror(from) && inTree(to)) && isMemory(to)) return true
    return !inMirror(from) && rest.some((token, i) => token === "-t" && i + 1 < rest.length && isMemory(rest[i + 1]!))
  }
  if (command === "dd") return rest.some(token => token.startsWith("of=") && isMemory(token.slice(3)))
  if (command === "mv") {
    // Out of a memory folder is a removal, unless it goes to the trash can.
    const to = names[names.length - 1] ?? ""
    return names.length >= 2 && !inTrash(to) && (isMemory(to) || isMemory(names[0]!))
  }
  // touch makes an empty page, which is a malformed one.
  return (command === "truncate" || command === "touch" || REMOVES.includes(command)) && names.some(isMemory)
}

// The body of a here-document with a quoted delimiter is data: the shell neither redirects nor runs anything in it, and
// an arrow before a page's name in a note was read as a redirect (janitor#418). It is left out of the scan, unless a
// shell or an interpreter is what reads it. The line that opens it stays in.
const HEREDOC = rx(String.raw`(?<!<)<<(-?)\s*(?:'([^'\n]+)'|"([^"\n]+)"|\\([A-Za-z_][A-Za-z0-9_]*))`, "g")
const RUNNERS = ["sh", "bash", "zsh", "dash", "ksh", "fish", "node", "nodejs", "perl", "ruby", "php", "osascript", "awk", "eval", "source", ".", "bun", "deno", "lua", "tsx", "ts-node"]
const runs = (token: string): boolean => { const name = basename(token); return RUNNERS.includes(name) || name.startsWith("python") }

/** Does the text end outside any quote? A guess, not a shell parser: a miss denies too much. */
function outsideQuotes(text: string): boolean {
  let quote = ""
  for (let i = 0; i < text.length; i++) {
    const c = text[i]!
    if (c === "\\" && quote !== "'") i++
    else if (quote !== "") { if (c === quote) quote = "" }
    else if (c === "'" || c === '"') quote = c
  }
  return quote === ""
}

export function withoutQuotedBodies(command: string): string {
  const out: string[] = []
  const open: { delimiter: string; tabs: boolean; keep: boolean }[] = []
  for (const line of command.split("\n")) {
    const first = open[0]
    if (first !== undefined) {
      if (first.keep) out.push(line)
      if ((first.tabs ? line.replace(/^\t+/, "") : line) === first.delimiter) open.shift()
      continue
    }
    out.push(line)
    // An opener inside a quoted argument is text; taken for real it would hide the lines after it.
    const openers = [...line.matchAll(HEREDOC)].filter(m => outsideQuotes(line.slice(0, m.index)))
    if (openers.length === 0) continue
    const keep = splitSpaces(line.replace(HEREDOC, " ")).some(runs)
    for (const m of openers) open.push({ delimiter: m[2] ?? m[3] ?? m[4]!, tabs: m[1] !== "", keep })
  }
  return out.join("\n")
}

/**
 * A segment, whole, and what stands between its "&" signs. One inside a quoted word is text (`--desc "Q&A"`); where a quote
 * stays open, as in a text over several lines, that cannot be told and each one cuts.
 */
function parts(segment: string): string[] {
  const closed = outsideQuotes(segment)
  const out = [segment]
  let from = 0
  for (const { index } of segment.matchAll(BACKGROUND)) {
    if (closed && !outsideQuotes(segment.slice(0, index))) continue
    out.push(segment.slice(from, index))
    from = index + 1
  }
  return from === 0 ? out : [...out, segment.slice(from)]
}

/** Each command of the line is judged alone: `git checkout x && rm memory/p.md` is not excused by its first half. */
export const writesMemory = (command: string): boolean =>
  withoutQuotedBodies(command).split(SEGMENT).flatMap(parts).some(part => strip(part) !== "" && segmentWrites(part))

export async function wikimemPath(io: Io, call: Call): Promise<Answer> {
  const bash = call.tool === "Bash"
  const hit = bash ? writesMemory(field(call.input, "command")) : isMemoryPage(field(call.input, "file_path") || field(call.input, "notebook_path"))
  if (!hit || !isNotNo(await io.option("WIKIMEM_WRITE_PATH_ENFORCED"), true)) return {}
  return { decision: "deny", reason: bash ? SHELL_REASON : REASON }
}
