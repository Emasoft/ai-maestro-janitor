import type { VcsChange, VcsIsolateInput, VcsIsolateResult, VcsReleaseInput, VcsReleaseResult, VcsStatusInput, VcsStatusResult } from "claude-code"

// Worktrees made with git twig (TRDD-WC4CCTLO). Owner, 2026-12-25: "worktrees are using too much disk space. let's
// make the janitor force all agents to use twig." git twig makes an ordinary linked worktree whose tracked files are
// copy-on-write clones of the source checkout, so they take no new disk space until they change.
//
// The decisions of the vcs.isolate, vcs.status and vcs.release hooks live here, over a Host that register.ts answers
// from the mods API and a test answers from a table:
//   isolate   the same folder, branch and start as Claude Code's own worktree, made by `git twig new`; anything this
//             file is not sure of goes to the engine (`pass`), which makes the worktree with stock git as before
//   status    what removing one of these worktrees would lose
//   release   removes it, only when it holds nothing: no changed or untracked file, no commit found on no other
//             branch, no lock. Never by force; any doubt keeps it.

/** The label of the copies this mod makes. A matcher on it hands vcs.status and vcs.release only these copies. */
export const VCS = "twig"
const DAY_MS = 86_400_000
/** As the engine: a fetch of the default branch waits at most five seconds, then the cached ref is used. */
const FETCH_TIMEOUT_MS = 5_000
const MAKE_TIMEOUT_MS = 180_000
const GIT_TIMEOUT_MS = 30_000
/** At most this many files listed by .worktreeinclude are copied into one worktree. */
export const MAX_INCLUDED = 5_000
/**
 * Keys of the repository's own git config that make the engine neutralise or refuse its checkout (a filter driver,
 * a conditional include, a program Git LFS runs): a git started by twig would run them, so such a repository keeps
 * the engine's worktree. A partial clone is the engine's too: it has its own way of fetching what is missing.
 */
const ENGINE_ONLY = /^(?:filter\.|include\.|includeif\.|lfs\.|core\.fsmonitor$|core\.hookspath$|extensions\.partialclone$|remote\.[^.]+\.promisor$)/i
/** Read commands take no optional lock, and no command waits for a password or uses a replaced object. */
const GIT_ENV = { GIT_TERMINAL_PROMPT: "0", GIT_OPTIONAL_LOCKS: "0", GIT_NO_REPLACE_OBJECTS: "1" }

export type Ran = { exitCode: number; stdout: string; stderr: string }
/** What a path is, its link not followed for `isLink`; null when nothing is there. */
export type Seen = { kind: "file" | "dir" | "other"; isLink: boolean; mtimeMs: number }
export type Variable = "PATH" | "GIT_SSH_COMMAND" | "GIT_SSH"

/** What the decisions may ask of the host. register.ts answers from the mods API, a test from a table. */
export type Host = {
  /** The setting worktree_twig_enabled: its variable first, then the plugin configuration; undefined when unset. */
  option(): Promise<string | undefined>
  variable(name: Variable): Promise<string | undefined>
  /** The absolute path of the program, or null when it is in none of the usual folders. */
  which(name: "git" | "git-twig"): Promise<string | null>
  /** Rejects when the program cannot start or runs out of time. */
  run(argv: readonly string[], init: { cwd: string; env?: Record<string, string>; stdin?: string; timeoutMs: number }): Promise<Ran>
  stat(path: string): Promise<Seen | null>
  copy(from: string, to: string): Promise<void>
  /** Rejects when the file is missing or cannot be read. */
  readText(path: string): Promise<string>
  now(): Promise<number>
}

const OFF = ["false", "0", "no", "off"]
/** On unless the setting says no: the default is on. */
export const isOn = (raw: string | undefined): boolean => raw === undefined || !OFF.includes(raw.trim().toLowerCase())

/** The folder under .claude/worktrees, as the engine names it: a `/` of the name is a `+` (measured, 2.1.354). */
export const folderFor = (name: string): string => name.replaceAll("/", "+")
/** The branch, as the engine names it: `worktree-` and the folder (measured: `a/b` gives `worktree-a+b`). */
export const branchFor = (name: string): string => `worktree-${folderFor(name)}`
/** The last line of a failure, where git and twig say why; the trace lines of twig come before it. */
const lastLine = (text: string): string => text.trim().split("\n").filter(line => line.trim() !== "").pop()?.trim() ?? ""

export type Listed = { path: string; head: string | null; branch: string | null; locked: string | null; prunable: boolean }

/** `git worktree list --porcelain -z`: one record per worktree, its lines ended by NUL, records parted by an empty line. */
export function parseWorktrees(text: string): Listed[] {
  const out: Listed[] = []
  let one: Listed | null = null
  for (const line of text.split("\0")) {
    if (line === "") { one = null; continue }
    const space = line.indexOf(" ")
    const key = space === -1 ? line : line.slice(0, space)
    const value = space === -1 ? "" : line.slice(space + 1)
    if (key === "worktree") {
      one = { path: value, head: null, branch: null, locked: null, prunable: false }
      out.push(one)
    } else if (one !== null) {
      if (key === "HEAD") one.head = value
      else if (key === "branch") one.branch = value
      else if (key === "locked") one.locked = value
      else if (key === "prunable") one.prunable = true
    }
  }
  return out
}

/** `git status --porcelain=v1 -z`: a rename is the old path deleted and the new one added; a copy only adds. */
export function parseStatus(text: string): VcsChange[] {
  const parts = text.split("\0")
  const out: VcsChange[] = []
  for (let at = 0; at < parts.length; at++) {
    const entry = parts[at]!
    if (entry.length < 4) continue
    const x = entry[0]!
    const y = entry[1]!
    const path = entry.slice(3)
    if (x === "R" || x === "C") {
      const from = parts[++at] ?? ""
      out.push({ path, state: "added" })
      if (x === "R" && from !== "") out.push({ path: from, state: "deleted" })
      continue
    }
    const xy = x + y
    const state: VcsChange["state"] = xy === "??" ? "untracked"
      : x === "U" || y === "U" || xy === "AA" || xy === "DD" ? "conflict"
      : x === "A" || y === "A" ? "added"
      : x === "D" || y === "D" ? "deleted"
      : "modified"
    out.push({ path, state })
  }
  return out
}

function run(host: Host, git: string, cwd: string, args: readonly string[], init: { env?: Record<string, string>; stdin?: string; timeoutMs?: number } = {}): Promise<Ran> {
  // Through env: a git that $.process.run starts by itself is given core.hooksPath=/dev/null by the engine; that path
  // is set here outright, so no hook of the repository runs, as for the engine's own worktree.
  return host.run(["/usr/bin/env", git, "-c", "core.hooksPath=/dev/null", ...args], {
    cwd, env: { ...GIT_ENV, ...init.env }, timeoutMs: init.timeoutMs ?? GIT_TIMEOUT_MS, ...(init.stdin === undefined ? {} : { stdin: init.stdin }),
  })
}

/** The output of a git command that succeeded, else null; a command that could not run counts as failed. */
async function read(host: Host, git: string, cwd: string, args: readonly string[], init: { stdin?: string } = {}): Promise<string | null> {
  try {
    const ran = await run(host, git, cwd, args, init)
    return ran.exitCode === 0 ? ran.stdout : null
  } catch {
    return null
  }
}

const listed = async (host: Host, git: string, cwd: string): Promise<Listed[]> => parseWorktrees((await read(host, git, cwd, ["worktree", "list", "--porcelain", "-z"])) ?? "")

/** Where a fresh worktree starts, as the engine picks it (worktrees.md, "Choose the base branch"). */
async function startOf(host: Host, git: string, root: string, common: string, from: string, base: VcsIsolateInput["base"]): Promise<string | null> {
  const head = async (): Promise<string | null> => (await read(host, git, from, ["rev-parse", "--verify", "--quiet", "HEAD^{commit}"]))?.trim() || null
  if (base === "head") return head()
  // `fresh`: the remote's default branch; with no remote, or no cached origin/HEAD, the local HEAD.
  const remotes = ((await read(host, git, root, ["remote"])) ?? "").split("\n").map(name => name.trim())
  if (!remotes.includes("origin")) return head()
  const ref = (await read(host, git, root, ["symbolic-ref", "--quiet", "refs/remotes/origin/HEAD"]))?.trim() ?? ""
  if (!ref.startsWith("refs/remotes/origin/")) return head()
  const fetched = await host.stat(`${common}/FETCH_HEAD`)
  if (fetched === null || (await host.now()) - fetched.mtimeMs > DAY_MS) await fetchDefault(host, git, root, ref.slice("refs/remotes/origin/".length))
  return (await read(host, git, root, ["rev-parse", "--verify", "--quiet", `${ref}^{commit}`]))?.trim() || head()
}

/** One fetch of the default branch, as the engine's: at most five seconds, never a question in the terminal. */
async function fetchDefault(host: Host, git: string, root: string, branch: string): Promise<void> {
  const env: Record<string, string> = { GCM_INTERACTIVE: "never" }
  // ssh asks on the terminal itself; batch mode refuses instead. A command the person set for ssh is left as it is.
  const ownSsh = (await host.variable("GIT_SSH_COMMAND")) || (await host.variable("GIT_SSH"))
  if (!ownSsh && (await read(host, git, root, ["config", "--get", "core.sshCommand"])) === null) env.GIT_SSH_COMMAND = "ssh -o BatchMode=yes"
  try {
    await run(host, git, root, ["-c", "gc.auto=0", "-c", "maintenance.auto=false", "fetch", "--quiet", "--no-tags", "origin", branch], { env, timeoutMs: FETCH_TIMEOUT_MS })
  } catch {
    // The cached ref is used, as the engine does when its fetch fails.
  }
}

// Whether the engine would copy `name` out of a folder that git ignores as a whole (worktrees.md, "Copy gitignored
// files into worktrees"): only for a line whose first name, after a leading slash or two stars and a slash, is one of
// the names of that folder's path, as `vendor/**/config.json` for vendor/, or two stars and `.claude/skills/*.md` for
// .claude/. A bare file name does not reach in. `wholly` holds those folders, each ending in a slash.
export function reached(name: string, wholly: readonly string[], lines: readonly string[]): boolean {
  const inside = wholly.find(folder => name.startsWith(folder))
  if (inside === undefined) return true
  const names = inside.split("/").filter(part => part !== "")
  return lines.some(raw => {
    const line = raw.trim()
    if (line === "" || line.startsWith("#") || line.startsWith("!")) return false
    const first = line.replace(/^\//, "").replace(/^\*\*\//, "").split("/")[0] ?? ""
    return names.includes(first)
  })
}

/** Copies the gitignored files that .worktreeinclude names, as the engine does for its own worktrees. */
async function copyIncluded(host: Host, git: string, root: string, path: string): Promise<{ note: string; failed: number }> {
  const list = `${root}/.worktreeinclude`
  if ((await host.stat(list))?.kind !== "file") return { note: "", failed: 0 }
  // Untracked files that match a line of .worktreeinclude, then only those git ignores: a tracked file is in the
  // worktree already, and one that is neither tracked nor ignored is not copied by the engine either.
  const matched = await read(host, git, root, ["ls-files", "-z", "--others", "--ignored", `--exclude-from=${list}`])
  if (matched === null) return { note: "; .worktreeinclude could not be read by git", failed: 1 }
  const candidates = matched.split("\0").filter(name => name !== "" && !name.endsWith("/"))
  if (candidates.length === 0) return { note: "; .worktreeinclude matched no file", failed: 0 }
  let ignored: string[]
  try {
    const checked = await run(host, git, root, ["check-ignore", "-z", "--stdin"], { stdin: candidates.join("\0") + "\0" })
    // check-ignore says 1 when none of them is ignored.
    if (checked.exitCode > 1) return { note: `; git check-ignore failed: ${lastLine(checked.stderr)}`, failed: candidates.length }
    ignored = checked.stdout.split("\0").filter(name => name !== "")
  } catch (err) {
    return { note: `; git check-ignore failed: ${err instanceof Error ? err.message : String(err)}`, failed: candidates.length }
  }
  // Out of a folder git ignores as a whole, only what the engine itself would copy.
  const lines = (await host.readText(list)).split("\n")
  const wholly = ((await read(host, git, root, ["ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory"])) ?? "").split("\0").filter(name => name.endsWith("/"))
  const chosen = ignored.filter(name => reached(name, wholly, lines))
  let copied = 0
  let failed = 0
  for (const name of chosen.slice(0, MAX_INCLUDED)) {
    try {
      await host.copy(`${root}/${name}`, `${path}/${name}`)
      copied++
    } catch {
      failed++
    }
  }
  const over = Math.max(0, chosen.length - MAX_INCLUDED)
  return { note: `; copied ${copied} file(s) named by .worktreeinclude${failed > 0 ? `, ${failed} failed` : ""}${over > 0 ? `, ${over} left out over the limit of ${MAX_INCLUDED}` : ""}`, failed: failed + over }
}

/** Deletes a branch this attempt made, only while it still stands at the commit it was made at. */
async function dropBranchAt(host: Host, git: string, root: string, branch: string, at: string): Promise<void> {
  await read(host, git, root, ["update-ref", "-d", `refs/heads/${branch}`, at])
}

export type Isolated =
  | { kind: "made" | "reused"; result: VcsIsolateResult; note: string; tell?: string }
  | { kind: "deny"; result: { deny: string }; note: string }
  | { kind: "pass"; note: string; tell?: string }

const MISSING = "git twig is not installed, so stock git made this worktree, a full copy of every tracked file. "
  + "git twig (npm install -g git-twig, or Homebrew) shares the unchanged files on disk. The setting worktree_twig_enabled turns twig worktrees, and this notice, off."
const pass = (note: string, tell?: string): Isolated => ({ kind: "pass", note, ...(tell === undefined ? {} : { tell }) })

/** The worktree for `e`, made by git twig at the engine's own path, branch and start; `pass` leaves it to the engine. */
export async function isolate(host: Host, e: VcsIsolateInput): Promise<Isolated> {
  if (!isOn(await host.option())) return pass("off by the setting worktree_twig_enabled")
  const git = await host.which("git")
  if (git === null) return pass("git was not found")
  const common = (await read(host, git, e.from, ["rev-parse", "--path-format=absolute", "--git-common-dir"]))?.trim() ?? ""
  // Not a git checkout, a bare repository or another layout: the engine knows what to do (or say) there.
  if (!common.endsWith("/.git")) return pass(`${e.from} is not in a git checkout with a .git folder`)
  const root = common.slice(0, -"/.git".length)
  const branch = branchFor(e.name)
  const path = `${root}/.claude/worktrees/${folderFor(e.name)}`
  // The engine refuses a link on the way, with a message of its own.
  for (const step of [`${root}/.claude`, `${root}/.claude/worktrees`, path]) {
    if ((await host.stat(step))?.isLink) return pass(`${step} is a symbolic link`)
  }
  const known = (await listed(host, git, root)).find(one => one.path === path)
  if (known !== undefined) {
    // The same name again (--worktree <name>, a resume): the worktree as it is, never reset.
    if (known.prunable || known.head === null || (await host.stat(path))?.kind !== "dir") return pass(`${path} is registered but its folder is gone`)
    const name = known.branch?.startsWith("refs/heads/") ? known.branch.slice("refs/heads/".length) : null
    return { kind: "reused", result: { path, vcs: VCS, ...(name === null ? {} : { branch: name }), revision: known.head }, note: `the existing worktree ${path}` }
  }
  if ((await host.stat(path)) !== null) return pass(`${path} is there and is no worktree of this repository`)
  const twig = await host.which("git-twig")
  if (twig === null) return pass("git twig is not installed", MISSING)
  const config = ((await read(host, git, root, ["config", "--local", "--name-only", "--list"])) ?? "").split("\n").map(key => key.trim())
  const engineOnly = config.find(key => ENGINE_ONLY.test(key))
  if (engineOnly !== undefined) return pass(`this repository's own git config sets ${engineOnly}`, `this repository's own git config sets ${engineOnly}, which only Claude Code's own worktree handles safely, so stock git made this worktree.`)
  const start = await startOf(host, git, root, common, e.from, e.base)
  if (start === null) return pass("no commit to start from")
  // The engine reuses a branch of that name (and may move it); left to it, since this file never moves a branch.
  if ((await read(host, git, root, ["show-ref", "--verify", "--quiet", `refs/heads/${branch}`])) !== null) return pass(`the branch ${branch} is already there`)
  // twig takes its copy-on-write path only into a folder that is there (measured, 0.9.0: "stock Git: destination
  // parent does not exist"); the engine makes .claude/worktrees too.
  const parent = await host.run(["/bin/mkdir", "-p", `${root}/.claude/worktrees`], { cwd: root, timeoutMs: GIT_TIMEOUT_MS })
  if (parent.exitCode !== 0) return pass(`${root}/.claude/worktrees could not be made: ${lastLine(parent.stderr)}`)
  const folderOfTwig = twig.slice(0, twig.lastIndexOf("/"))
  let made: Ran
  try {
    // --no-track before -b keeps the copy-on-write path (twig 0.9); the start is a commit, so it cannot move meanwhile.
    made = await run(host, git, root, ["-C", root, "twig", "new", "--no-track", "-b", branch, path, start], {
      env: { PATH: `${folderOfTwig}:${(await host.variable("PATH")) ?? ""}`, TWIG_TRACE: "1" }, timeoutMs: MAKE_TIMEOUT_MS,
    })
  } catch (err) {
    made = { exitCode: -1, stdout: "", stderr: err instanceof Error ? err.message : String(err) }
  }
  const after = (await listed(host, git, root)).find(one => one.path === path)
  const how = made.stderr.split("\n").map(line => line.trim()).find(line => /^git-twig: (?:APFS CoW|Linux reflink CoW|Windows block clone CoW|stock Git):/.test(line)) ?? "no trace line"
  if (after !== undefined) {
    // Registered. A twig that failed after that may have left a whole worktree, or half of one: only a clean one at
    // its start is used; any other is left as it is, for a person to look at (twig's own advice).
    const whole = made.exitCode === 0 || (after.head === start && (await read(host, git, path, ["status", "--porcelain=v1", "-z", "--untracked-files=all"])) === "")
    if (!whole) {
      return { kind: "deny", result: { deny: `git twig new stopped after it began the worktree ${path} (${lastLine(made.stderr) || `exit ${made.exitCode}`}); it is left as it is: look at it with git twig list` }, note: `twig stopped after registering ${path}` }
    }
    let included = { note: "", failed: 0 }
    try {
      included = await copyIncluded(host, git, root, path)
    } catch (err) {
      included = { note: `; .worktreeinclude: ${err instanceof Error ? err.message : String(err)}`, failed: 1 }
    }
    return {
      kind: "made", result: { path, vcs: VCS, branch, revision: after.head ?? start }, note: `made by git twig at ${path} from ${start} (${how})${included.note}`,
      ...(included.failed > 0 ? { tell: `not every file that .worktreeinclude names reached the worktree ${path}${included.note}` } : {}),
    }
  }
  // Nothing registered: a branch this attempt made goes, and the engine makes the worktree with stock git.
  await dropBranchAt(host, git, root, branch, start)
  const reason = lastLine(made.stderr) || `exit ${made.exitCode}`
  return pass(`git twig new failed: ${reason}`, `git twig could not make the worktree ${e.name} (${reason}), so stock git made it.`)
}

type Work = { root: string; changes: VcsChange[]; unpublished: number; revision: string | null } | { unknown: string }

/** What removing the worktree at `path` would lose, or why that cannot be said. `own` is its branch. */
async function workOf(host: Host, git: string, path: string, own: string): Promise<Work> {
  const common = (await read(host, git, path, ["rev-parse", "--path-format=absolute", "--git-common-dir"]))?.trim() ?? ""
  const top = (await read(host, git, path, ["rev-parse", "--path-format=absolute", "--show-toplevel"]))?.trim() ?? ""
  if (!common.endsWith("/.git") || top === "") return { unknown: `${path} is not a git worktree that git can read` }
  const root = common.slice(0, -"/.git".length)
  const entry = (await listed(host, git, root)).find(one => one.path === top)
  if (entry === undefined) return { unknown: `${top} is not registered in ${root}` }
  if (entry.locked !== null) return { unknown: `it is locked${entry.locked === "" ? "" : `: ${entry.locked}`}` }
  const status = await read(host, git, path, ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignore-submodules=none"])
  if (status === null) return { unknown: "git status failed" }
  const ownTip = (await read(host, git, path, ["rev-parse", "--verify", "--quiet", `refs/heads/${own}`]))?.trim() || null
  // Commits that HEAD or its own branch hold and no other branch, tag or remote does: removing both loses them.
  const counted = await read(host, git, path, ["rev-list", "--count", "HEAD", ...(ownTip === null ? [] : [`refs/heads/${own}`]), "--not", `--exclude=${own}`, "--branches", "--tags", "--remotes"])
  const unpublished = counted === null ? NaN : Number.parseInt(counted.trim(), 10)
  if (!Number.isInteger(unpublished)) return { unknown: "git rev-list failed" }
  return { root, changes: parseStatus(status), unpublished, revision: entry.head }
}

/** vcs.status of one of these copies; null passes the question on (no name: the whole working copy is not ours). */
export async function status(host: Host, e: VcsStatusInput): Promise<VcsStatusResult | null> {
  if (e.name === undefined) return null
  const git = await host.which("git")
  if (git === null) return { unknown: "git was not found" }
  // Already gone: removing it loses nothing.
  if ((await host.stat(e.path)) === null) return { changes: [], unpublished: 0 }
  const work = await workOf(host, git, e.path, branchFor(e.name))
  if ("unknown" in work) return { unknown: work.unknown }
  return { changes: work.changes, unpublished: work.unpublished, ...(work.revision === null ? {} : { revision: work.revision }) }
}

/** vcs.release of one of these copies: removed only when it holds nothing, with its branch when that holds nothing. */
export async function release(host: Host, e: VcsReleaseInput): Promise<{ result: VcsReleaseResult; note: string }> {
  const kept = (why: string): { result: VcsReleaseResult; note: string } => ({ result: { kept: why }, note: `kept ${e.path}: ${why}` })
  const git = await host.which("git")
  if (git === null) return kept("git was not found")
  if ((await host.stat(e.path)) === null) return { result: { isReleased: true }, note: `${e.path} was already gone` }
  const own = branchFor(e.name)
  const work = await workOf(host, git, e.path, own)
  if ("unknown" in work) return kept(`the janitor could not tell whether it holds work (${work.unknown})`)
  if (work.changes.length > 0 || work.unpublished > 0) {
    const force = e.isDiscard ? "; the janitor never removes work by force, so remove it yourself if it is not wanted" : ""
    return kept(`it holds ${work.changes.length} changed or untracked file(s) and ${work.unpublished} commit(s) found on no other branch${force}`)
  }
  const twig = await host.which("git-twig")
  let removed: Ran
  try {
    // From the main checkout: the session may still stand in the worktree. No --force: git keeps its own refusals.
    removed = twig === null
      ? await run(host, git, work.root, ["-C", work.root, "worktree", "remove", e.path])
      : await run(host, git, work.root, ["-C", work.root, "twig", "remove", e.path], { env: { PATH: `${twig.slice(0, twig.lastIndexOf("/"))}:${(await host.variable("PATH")) ?? ""}` } })
  } catch (err) {
    return kept(`the removal could not run: ${err instanceof Error ? err.message : String(err)}`)
  }
  if (removed.exitCode !== 0) return kept(`git ${twig === null ? "worktree" : "twig"} remove refused: ${lastLine(removed.stderr) || `exit ${removed.exitCode}`}`)
  const branchNote = await dropOwnBranch(host, git, work.root, own)
  return { result: { isReleased: true }, note: `removed ${e.path} with git ${twig === null ? "worktree" : "twig"} remove${branchNote}` }
}

/** Deletes the worktree's own branch when it holds no commit of its own and no worktree has it checked out. */
async function dropOwnBranch(host: Host, git: string, root: string, own: string): Promise<string> {
  const tip = (await read(host, git, root, ["rev-parse", "--verify", "--quiet", `refs/heads/${own}`]))?.trim()
  if (!tip) return ""
  if ((await listed(host, git, root)).some(one => one.branch === `refs/heads/${own}`)) return `; its branch ${own} is checked out elsewhere and stays`
  const alone = (await read(host, git, root, ["rev-list", "--count", `refs/heads/${own}`, "--not", `--exclude=${own}`, "--branches", "--tags", "--remotes"]))?.trim()
  if (alone !== "0") return `; its branch ${own} holds commits of its own and stays`
  // Deleted only while it still points where it was read: a commit made meanwhile keeps it.
  return (await read(host, git, root, ["update-ref", "-d", `refs/heads/${own}`, tip])) === null ? `; its branch ${own} could not be deleted` : `; its branch ${own} was deleted`
}
