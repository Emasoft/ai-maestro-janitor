import { field, type Answer, type Call, type Io } from "./io"
import { basename, isNotNo, shlex } from "./py"

// Refuses a Bash `git worktree add` and names the `git twig new` that does the same with copy-on-write files
// (TRDD-WC4CCTLO; owner, 2026-12-25: "worktrees are using too much disk space. let's make the janitor force all agents
// to use twig."). Only `add`: list, remove, prune and the rest of `git worktree` pass. Where git twig is not installed
// the call passes, so a worktree can always be made. Off with worktree_twig_enabled.

/** Options of git itself that take the next word as their value. */
const WITH_VALUE = new Set(["-C", "-c", "--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env", "--attr-source", "--list-cmds", "--exec-path"])
/** Words that run the command after them. */
const WRAPPERS = new Set(["command", "exec", "env", "nice", "nohup", "time", "builtin", "caffeinate"])
const SHELLS = new Set(["sh", "bash", "zsh", "dash", "ksh"])
/** A token that ends one command: an operator, a redirection or a bracket, which shlex gives as a word of its own. */
const END = /^[();<>|&!{}$]+$/
const ASSIGNMENT = /^[A-Za-z_][A-Za-z0-9_]*=/

/** A word as the shell reads it back: quoted only where it has to be. */
export const quoted = (word: string): string => /^[A-Za-z0-9_@%+=:,./-]+$/.test(word) ? word : `'${word.replaceAll("'", `'\\''`)}'`

/** The `git twig new` that stands for the first `git worktree add` of `command`, or null when it has none. */
export function twigCommand(command: string, depth = 0): string | null {
  if (depth > 3 || !command.includes("worktree")) return null
  // A new line and a backtick end a command too; shlex takes both for space.
  const tokens = shlex(command.replaceAll("\\\n", " ").replace(/[\n`]/g, " ; "), true)
  if (tokens === null) return null
  let start = 0
  for (let at = 0; at <= tokens.length; at++) {
    if (at < tokens.length && !END.test(tokens[at]!)) continue
    const words = tokens.slice(start, at)
    // The number of a redirected stream (`2>&1`) is no word of the command.
    if (at < tokens.length && /^[<>]/.test(tokens[at]!) && /^\d+$/.test(words[words.length - 1] ?? "")) words.pop()
    const found = inOne(words, depth)
    if (found !== null) return found
    start = at + 1
  }
  return null
}

function inOne(words: readonly string[], depth: number): string | null {
  let at = 0
  // Variables set for the command, and the words that run it, with their own options: `env -i git ...`.
  while (at < words.length && (ASSIGNMENT.test(words[at]!) || WRAPPERS.has(basename(words[at]!)) || (at > 0 && words[at]!.startsWith("-")))) at++
  const program = words[at]
  if (program === undefined) return null
  const name = basename(program)
  if (SHELLS.has(name) && words[at + 1] === "-c" && words[at + 2] !== undefined) return twigCommand(words[at + 2]!, depth + 1)
  if (name === "eval") return twigCommand(words.slice(at + 1).join(" "), depth + 1)
  if (name !== "git") return null
  let sub = at + 1
  while (sub < words.length && words[sub]!.startsWith("-")) sub += WITH_VALUE.has(words[sub]!) ? 2 : 1
  if (words[sub] !== "worktree" || words[sub + 1] !== "add") return null
  return [...words.slice(0, sub), "twig", "new", ...words.slice(sub + 2)].map(quoted).join(" ")
}

/** Whether git-twig is in a folder of PATH or one of the usual ones (a session started from the Dock has a short PATH). */
async function twigInstalled(io: Io): Promise<boolean> {
  const home = (await io.variable("HOME")) ?? ""
  const path = (await io.variable("PATH")) ?? ""
  const folders = [...path.split(":").filter(folder => folder.startsWith("/")), `${home}/.local/bin`, `${home}/.cargo/bin`, "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]
  for (const folder of new Set(folders)) {
    if ((await io.stat(`${folder.replace(/\/+$/, "")}/git-twig`))?.kind === "file") return true
  }
  return false
}

export async function worktreeTwig(io: Io, call: Call): Promise<Answer> {
  const twin = twigCommand(field(call.input, "command"))
  if (twin === null) return {}
  if (!isNotNo(await io.option("WORKTREE_TWIG_ENABLED"), true)) return {}
  if (!(await twigInstalled(io))) return {}
  return {
    decision: "deny",
    reason: "[worktree-twig] Make the worktree with git twig: it shares the unchanged tracked files on disk, where `git worktree add` writes a full copy of each. "
      + `Run this in its place, with the same options and path:\n  ${twin}\n`
      + "The other `git worktree` commands (list, remove, prune, ...) are not refused. The setting worktree_twig_enabled "
      + "(CLAUDE_PLUGIN_OPTION_WORKTREE_TWIG_ENABLED=false) turns this off.",
  }
}
