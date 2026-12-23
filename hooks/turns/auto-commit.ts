// Pure logic of the turn-end commit gate (was scripts/hooks/on-stop.py and auto_commit.on_stop, TRDD-NK0MF1P1):
// whether this turn end may be followed by a checkpoint commit and whether there is anything to commit.
//
// WHY the commit itself is not made here:
//  - `git` started by $.process.run runs with every repository hook switched off (the engine passes
//    core.hooksPath=/dev/null, measured 2026-12-23), so a commit made here would skip the secret shield and ubs;
//  - the commit holds a file lock that the switch (/janitor-auto-commit-off) waits for, and a mod has no flock;
//  - its hooks may take 15 minutes, $.process.run ends a child after 10, and the session may end before.
// So the gates run here, and only when a change is there to commit the daemon is asked for it: one small file, no
// program. Where no daemon can be relied on, scripts/auto_commit_cli.py run is started as before. A turn end that
// changed nothing, or that a switch, a pause or a running agent holds back, does neither.
// Settings, store format and texts are those of scripts/lib/auto_commit.py, which the switch and the worker use.
import { AUTO_COMMIT } from "./data"
import { cleanLine, isRecord, localStamp, parseObject, pyStrip } from "./text"

type Settings = {
  enabled: boolean
  protected_branches: readonly string[]
  allow_new_globs: readonly string[]
  exclude_globs: readonly string[]
  max_files: number
  max_new_file_bytes: number
  pause_max_ttl_s: number
  agent_live_window_s: number
}

export type Store = { settings: Record<string, unknown>; projects: Record<string, Record<string, unknown>> }

/** The settings store, or why it cannot be trusted. An unreadable store skips the commit: an unknown pause
 *  must not read as no pause. The text never quotes the file. */
export function parseStore(content: string | null): Store | string {
  if (content === null) return { settings: {}, projects: {} }
  let data: unknown
  try {
    data = JSON.parse(content)
  } catch {
    return `${AUTO_COMMIT.store} is not valid JSON`
  }
  if (!isRecord(data)) return `${AUTO_COMMIT.store} does not hold a JSON object`
  const { settings = {}, projects = {} } = data
  if (!isRecord(settings) || !isRecord(projects)) return `${AUTO_COMMIT.store} has a malformed settings or projects section`
  const kept = Object.entries(projects).filter((entry): entry is [string, Record<string, unknown>] => isRecord(entry[1]))
  return { settings, projects: Object.fromEntries(kept) }
}

/** One stored value as its setting takes it, or undefined when it is not valid and the default stands. */
function coerce(key: string, raw: unknown): unknown {
  const fallback: unknown = (AUTO_COMMIT.defaults as Readonly<Record<string, unknown>>)[key]
  if (raw === null) return fallback
  if (typeof fallback === "boolean") {
    if (typeof raw === "boolean") return raw
    const word = pyStrip(String(raw)).toLowerCase()
    return ["1", "true", "on", "yes"].includes(word) ? true : ["0", "false", "off", "no"].includes(word) ? false : undefined
  }
  if (Array.isArray(fallback)) {
    const items: unknown[] = Array.isArray(raw) ? raw : String(raw).split(",")
    return items.every(item => typeof item === "string") ? items.map(item => pyStrip(item as string)).filter(item => item !== "") : undefined
  }
  const number = typeof raw === "number" ? Math.trunc(raw) : typeof raw === "string" && /^[+-]?\d+$/.test(pyStrip(raw)) ? Number(raw) : NaN
  const least = (AUTO_COMMIT.intMin as Readonly<Record<string, number>>)[key] ?? 0
  const isTtl = (AUTO_COMMIT.ttlKeys as readonly string[]).includes(key)
  return Number.isNaN(number) || number < least || (isTtl && number > AUTO_COMMIT.hardMaxTtlS) ? undefined : number
}

export function settingsOf(store: Store): Settings {
  const merged: Record<string, unknown> = { ...AUTO_COMMIT.defaults }
  for (const [key, value] of Object.entries(store.settings)) {
    const coerced = key in merged ? coerce(key, value) : undefined
    if (coerced !== undefined) merged[key] = coerced
  }
  return merged as Settings
}

const stampOf = (epoch: unknown): string => localStamp((typeof epoch === "number" ? epoch : 0) * 1000)

/** Why this repository must not be committed now: switched off, opted out or paused; null when it may be. */
export function blockedReason(store: Store, repoKey: string, hasOptOutFile: boolean, now: number): string | null {
  if (!settingsOf(store).enabled) return "disabled machine-wide (setting enabled = off)"
  if (hasOptOutFile) return `opted out by the ${AUTO_COMMIT.optOutFile} file at the repo root`
  const entry = store.projects[repoKey] ?? {}
  if (isRecord(entry.opt_out)) return `opted out by ${entry.opt_out.by ?? "?"} at ${stampOf(entry.opt_out.at)}: ${entry.opt_out.reason ?? ""}`
  const pause = entry.pause
  if (!isRecord(pause) || typeof pause.until !== "number" || now >= pause.until) return null
  const minutes = Math.max(0, Math.floor((pause.until - now + 59) / 60))
  const scope = pause.until_session_end ? " (or when its session ends)" : ""
  return `paused by ${pause.by ?? "?"} at ${stampOf(pause.at)} until ${stampOf(pause.until)}${scope}, ${minutes} min left: ${pause.reason ?? ""}`
}

// ---------------------------------------------------------------- agents that may still be writing

const GIT_SHELL_RE = new RegExp(AUTO_COMMIT.gitShellPattern)
const kindOf = (task: Record<string, unknown>): string => pyStrip(String(task.type ?? "")).toLowerCase()

/** The background tasks of the Stop event that may still write; null when the event lists none at all. */
export function writerTasks(tasks: unknown): string[] | null {
  if (!Array.isArray(tasks)) return null
  return tasks.filter(isRecord).flatMap(task => {
    const kind = kindOf(task)
    if ((AUTO_COMMIT.writerTypes as readonly string[]).includes(kind)) return [cleanLine(`${kind} ${task.agent_type || task.name || task.id || ""}`, 80)]
    return kind === "shell" && GIT_SHELL_RE.test(String(task.command ?? "")) ? ["shell task running git or publish.py"] : []
  })
}

/** What a subagent transcript holds when the subagent waits for one of these shells (janitor#459). */
export const shellNeedles = (tasks: unknown): string[] => (Array.isArray(tasks) ? tasks : [])
  .filter(isRecord)
  .filter(task => kindOf(task) === "shell" && typeof task.id === "string" && task.id !== "")
  .map(task => `"backgroundTaskId":${JSON.stringify(task.id)}`)

const listed = (names: readonly string[]): string => names.slice(0, 3).join(", ")
export const writersReason = (names: readonly string[]): string => `${names.length} background task(s) may still be writing: ${listed(names)}`
export const pausedReason = (names: readonly string[]): string =>
  `${names.length} subagent(s) waiting on their own shell may still be writing: ${listed(names)}`

// ---------------------------------------------------------------- what is there to commit

type Change = { xy: string; path: string; source: string | null }

/** `git status --porcelain=v1 -z --branch`: the branch line and the changes. */
export function parseStatus(raw: string): { branch: string; changes: Change[] } {
  const parts = raw.split("\0")
  const branch = parts[0]?.startsWith("## ") === true ? (parts.shift() ?? "").slice(3) : ""
  const changes: Change[] = []
  for (let i = 0; i < parts.length; i++) {
    const record = parts[i] ?? ""
    if (record.length < 4) continue
    const xy = record.slice(0, 2)
    // With -z the source of a rename follows as a field of its own.
    const source = /[RC]/.test(xy) ? (parts[++i] ?? null) : null
    changes.push({ xy, path: record.slice(3), source })
  }
  return { branch, changes }
}

/** fnmatch.fnmatchcase: `*` crosses a slash too. */
export function matchesGlob(path: string, glob: string): boolean {
  const pattern = glob.replace(/\[(!?)([^\]]+)\]|[*?]|[\\^$.|+(){}[\]/]/g, (token, not: string | undefined, set: string | undefined) =>
    token === "*" ? "[^]*" : token === "?" ? "[^]" : set === undefined ? `\\${token}` : `[${not === "!" ? "^" : ""}${set.replaceAll("\\", "\\\\")}]`)
  return new RegExp(`^${pattern}$`).test(path)
}

export type Plan =
  /** Something to commit, or nothing this step can rule out: the worker decides. */
  | { kind: "commit" }
  /** No worker: the outcome line for the log, in the words the worker used. */
  | { kind: "log"; line: string }

export const skipLine = (reason: string): string => `skipped: ${reason}`

export type RepoFacts = {
  /** The first marker of a merge, rebase, ... in the git folder, or null. */
  busyMarker: string | null
  hasIndexLock: boolean
  /** .git/HEAD */
  head: string
  /** An earlier run died between its commit and the index update: the worker finishes it. */
  hasJournal: boolean
  status: string
  /** Sizes of the new files a setting allows, by path. */
  newFileSizes: Readonly<Record<string, number>>
}

/** The new files the settings allow, whose size decides. */
export const allowedNewFiles = (status: string, settings: Settings): string[] => parseStatus(status).changes
  .filter(change => change.xy === "??" && settings.allow_new_globs.some(glob => matchesGlob(change.path, glob)))
  .map(change => change.path)

export function planCommit(facts: RepoFacts, settings: Settings): Plan {
  if (facts.hasJournal) return { kind: "commit" }
  const skip = (reason: string): Plan => ({ kind: "log", line: skipLine(reason) })
  if (facts.busyMarker !== null) return skip(`a git operation is in progress (${facts.busyMarker})`)
  if (facts.hasIndexLock) return skip("another git write holds index.lock")
  const { branch, changes } = parseStatus(facts.status)
  const name = /^ref: refs\/heads\/(.+)$/.exec(pyStrip(facts.head))?.[1]
  if (name === undefined) return skip("detached HEAD")
  if (branch.startsWith("No commits yet on ")) return skip("the branch has no commit yet")
  if (settings.protected_branches.includes(name)) return skip(`branch ${name} is protected (setting protected_branches)`)
  const unmerged = changes.filter(change => (AUTO_COMMIT.unmerged as readonly string[]).includes(change.xy)).length
  if (unmerged > 0) return skip(`${unmerged} unmerged path(s)`)

  const isExcluded = (path: string): boolean => settings.exclude_globs.some(glob => matchesGlob(path, glob))
  // Removed from the index by the person, or the old name of a staged rename: committed as removed.
  const gone = new Set(changes.flatMap(change => (change.xy[0] === "D" ? [change.path] : change.xy[0] === "R" && change.source !== null ? [change.source] : [])))
  const allowed = new Set(allowedNewFiles(facts.status, settings))
  const others = new Set(changes.filter(change => change.xy !== "!!" && (change.xy !== "??" || allowed.has(change.path)) && !gone.has(change.path)).map(change => change.path))
  const excluded = [...gone, ...others].filter(isExcluded).length
  const held = [...others].filter(path => !isExcluded(path) && allowed.has(path) && (facts.newFileSizes[path] ?? 0) > settings.max_new_file_bytes)
  const total = gone.size + others.size - excluded - held.length
  if (total > settings.max_files) return skip(`${total} changed files exceed max_files ${settings.max_files}`)
  if (total > 0) return { kind: "commit" }
  const notes = [
    ...(held.length > 0 ? [`held back ${held.length}: ${listed(held.map(path => `${path} (new file over ${settings.max_new_file_bytes} bytes)`))}`] : []),
    ...(excluded > 0 ? [`${excluded} path(s) excluded by exclude_globs`] : []),
  ].join("; ")
  return { kind: "log", line: `nothing to commit${notes === "" ? "" : `: ${notes}`}` }
}

/** The git folder named by a `.git` file (a worktree or a submodule), or null. */
export function gitDirOf(root: string, dotGitFile: string): string | null {
  const target = /^gitdir: (.+)$/m.exec(dotGitFile)?.[1]
  return target === undefined ? null : target.startsWith("/") ? target : `${root}/${target}`
}

export const agentsReason = (names: readonly string[]): string => `${names.length} agent(s) may still be writing: ${listed(names)}`

// ---------------------------------------------------------------- the request to the daemon

/** The names and limits of the contract in scripts/lib/commit_requests.py; tests/test_commit_requests.py compares them. */
export const REQUEST = {
  folder: "commit-requests", beat: "commit-requests.last-run.ts", version: 1, beatMaxS: 180, deniedS: 3600, waitMaxS: 600,
} as const

/** The time under `key` in a file of that contract: null without a file, NaN when the file does not say it. */
function timeIn(content: string | null, key: string): number | null {
  if (content === null) return null
  const time = parseObject(content)?.[key]
  return typeof time === "number" ? time : NaN
}

/**
 * Who commits, by the files the daemon and earlier turn ends left. `since` is the time of the first request that still
 * waits: a session that asks again every few minutes would otherwise never see that nobody takes them. A file that does
 * not say its time counts for the worker, because a commit must not wait for nobody.
 */
export function committer(files: { beat: string | null; denied: string | null; waiting: string | null }, now: number): { by: "daemon"; since: number } | { by: "worker"; dropRequest: boolean } {
  const beat = /^\s*\d+(?:\.\d+)?\s*$/.test(files.beat ?? "") ? Number(files.beat) : NaN
  const denied = timeIn(files.denied, "denied_at")
  const waiting = timeIn(files.waiting, "requested_at")
  const isStale = waiting !== null && !(now - waiting <= REQUEST.waitMaxS)
  const isDenied = denied !== null && !(now - denied >= REQUEST.deniedS)
  if (!(Math.abs(now - beat) < REQUEST.beatMaxS) || isDenied || isStale) return { by: "worker", dropRequest: isStale }
  return { by: "daemon", since: waiting ?? now }
}

export const requestText = (root: string, session: string, since: number): string =>
  JSON.stringify({ version: REQUEST.version, root, session, requested_at: since })
