// The file and process calls of the turns mod. Every function here is a declaration because the engine
// follows `$` past an import into nothing else (hooks/janitor-mods.ts).
//
// WHY a file is written as `<name>.tmp.<id>` and then renamed: $.fs.write is not one step, so the daemon, the
// dispatcher or a detector could read half a file. $.fs.rename is one step, as os.replace was.
// WHY a change of an existing file goes through `update`: Claude Code sessions of one project share these files.
// Two sessions take turns through a lock file, and the file is compared once more right before the rename, so a
// line that Python appended meanwhile is not lost. What stays open is the moment between that look and the rename.
import type { EngineInterface } from "claude-code"

import { localStamp } from "./text"

const LOG_MAX_BYTES = 1_048_576
const LOCK_WAIT_MS = 25
const LOCK_TRIES = 40
const LOCK_STALE_MS = 10_000
const REWRITE_TRIES = 5

const instance = Math.random().toString(36).slice(2, 10)
let serial = 0
// Calls of this session: one change at a time, in the order they were asked for.
let queue: Promise<unknown> = Promise.resolve()

export type Mark = { mtimeMs: number; size: number }

export async function readText($: EngineInterface, path: string): Promise<string | null> {
  try {
    return await $.fs.read(path)
  } catch {
    return null
  }
}

export async function fileMark($: EngineInterface, path: string): Promise<Mark | null> {
  try {
    const { mtimeMs, size } = await $.fs.stat(path)
    return { mtimeMs, size }
  } catch {
    return null
  }
}

export async function kindOf($: EngineInterface, path: string): Promise<"file" | "dir" | "other" | null> {
  try {
    return (await $.fs.stat(path)).kind
  } catch {
    return null
  }
}

export async function isFile($: EngineInterface, path: string): Promise<boolean> {
  return (await kindOf($, path)) === "file"
}

/** A folder that is no link: Python code that writes below it accepts nothing else. */
export async function isRealFolder($: EngineInterface, path: string): Promise<boolean> {
  try {
    const { kind, isLink } = await $.fs.stat(path)
    return kind === "dir" && !isLink
  } catch {
    return false
  }
}

export async function exists($: EngineInterface, path: string): Promise<boolean> {
  try {
    return await $.fs.exists(path)
  } catch {
    return false
  }
}

export async function listDir($: EngineInterface, path: string) {
  try {
    return await $.fs.list(path)
  } catch {
    return []
  }
}

/** The path with every link followed; for a file that is not there yet, its folder followed and its name kept. */
export async function realPath($: EngineInterface, path: string): Promise<string> {
  try {
    return (await $.fs.stat(path, { resolve: true })).realPath ?? path
  } catch {
    const cut = path.lastIndexOf("/")
    return cut <= 0 ? path : `${await realPath($, path.slice(0, cut))}${path.slice(cut)}`
  }
}

/** The last `bytes` of a file, with the one byte before them when the file is longer (tailEntries needs it). */
export async function readTail($: EngineInterface, path: string, bytes: number): Promise<{ text: string; cut: boolean } | null> {
  const mark = await fileMark($, path)
  if (mark === null) return null
  const start = Math.max(0, mark.size - bytes)
  try {
    return { text: await $.fs.read(path, { offset: Math.max(0, start - 1), length: bytes + 1 }), cut: start > 0 }
  } catch {
    return null
  }
}

export async function removeFile($: EngineInterface, path: string): Promise<boolean> {
  try {
    await $.fs.remove(path)
    return true
  } catch {
    return false
  }
}

/** Replaces a whole file in one step. */
export async function writeWhole($: EngineInterface, path: string, text: string): Promise<void> {
  const temporary = `${path}.tmp.${instance}-${serial++}`
  await $.fs.write(temporary, text)
  try {
    await $.fs.rename(temporary, path)
  } catch (err) {
    await removeFile($, temporary)
    throw err
  }
}

async function versionOf($: EngineInterface, path: string): Promise<number> {
  try {
    return (await $.fs.stat(path)).version ?? -1
  } catch {
    return 0
  }
}

/** True once this session holds the lock; false when the wait ran out, and the change goes on without it. */
async function takeLock($: EngineInterface, lock: string): Promise<boolean> {
  for (let i = 0; i < LOCK_TRIES; i++) {
    try {
      if ((await $.fs.write(lock, instance, { ifVersion: 0 })).isSet) return true
    } catch (err) {
      // Busy: another session is at it. Anything else (a folder that takes no file) no wait can help.
      if (!/ELOCKED|EBUSY/.test(String(err))) return false
    }
    const held = await fileMark($, lock)
    if (held !== null && (await $.clock.now()) - held.mtimeMs > LOCK_STALE_MS) await removeFile($, lock)
    else await $.clock.sleep(LOCK_WAIT_MS)
  }
  return false
}

async function rewrite($: EngineInterface, path: string, edit: (current: string | null) => string | null): Promise<boolean> {
  const lock = `${path}.modlock`
  const isHeld = await takeLock($, lock)
  try {
    for (let i = 0; i < REWRITE_TRIES; i++) {
      const version = await versionOf($, path)
      // Not readText: a file that is there and cannot be read must stop the change, not start an empty one.
      const text = edit(version === 0 ? null : await $.fs.read(path))
      if (text === null) return false
      const temporary = `${path}.tmp.${instance}-${serial++}`
      await $.fs.write(temporary, text)
      if ((await versionOf($, path)) === version) {
        await $.fs.rename(temporary, path)
        return true
      }
      await removeFile($, temporary)
    }
    throw new Error(`${path} kept changing`)
  } finally {
    if (isHeld) await removeFile($, lock)
  }
}

/** Reads, changes and replaces a shared file; `edit` answers null to leave it as it is. */
export function update($: EngineInterface, path: string, edit: (current: string | null) => string | null): Promise<boolean> {
  const mine = queue.then(() => rewrite($, path, edit))
  queue = mine.catch(() => undefined)
  return mine
}

export type Trim = { keepLines: number; overBytes?: number }

/** Adds one line; with `trim`, keeps the last lines once the file is over the size (or the count) it may have. */
export async function appendLine($: EngineInterface, path: string, line: string, trim?: Trim): Promise<void> {
  await update($, path, current => {
    const text = `${current ?? ""}${line}\n`
    if (trim === undefined || text.length <= (trim.overBytes ?? 0)) return text
    const lines = text.split("\n").filter(one => one.trim() !== "")
    return lines.length <= trim.keepLines ? text : `${lines.slice(-trim.keepLines).join("\n")}\n`
  })
}

/** One line of a janitor log, `[local time] [s:<session>] text`; a log over 1 MiB becomes `<name>.log.1` first. */
export async function logTo($: EngineInterface, path: string, session: string, message: string): Promise<void> {
  const mark = await fileMark($, path)
  if (mark !== null && mark.size > LOG_MAX_BYTES) await $.fs.rename(path, `${path}.1`)
  const stamp = `[${localStamp(await $.clock.now())}]${session === "" ? "" : ` [s:${session.slice(0, 8)}]`}`
  await appendLine($, path, `${stamp} ${message}`)
}

// ---------------------------------------------------------------- programs

const found = new Map<string, string>()

/** The absolute path of a program: PATH first, then the usual places, because a session started from the Dock
 *  has a short PATH. Null when it is nowhere. */
export async function findProgram($: EngineInterface, name: string, home: string): Promise<string | null> {
  const known = found.get(name)
  if (known !== undefined && (await exists($, known))) return known
  const path = (await $.env.get("PATH")) ?? ""
  const folders = [...path.split(":").filter(folder => folder.startsWith("/")), `${home}/.local/bin`, `${home}/.cargo/bin`, "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]
  for (const folder of new Set(folders)) {
    const candidate = `${folder.replace(/\/+$/, "")}/${name}`
    if (await exists($, candidate)) {
      found.set(name, candidate)
      return candidate
    }
  }
  return null
}

const GIT_ENV = { GIT_OPTIONAL_LOCKS: "0", GIT_TERMINAL_PROMPT: "0" }
const GIT_TIMEOUT_MS = 5_000

/** The output of a read-only git command, or null when it failed. Never takes index.lock (janitor#245). */
export async function gitRead($: EngineInterface, git: string, args: readonly string[], options: { stdin?: string; okCodes?: readonly number[] } = {}): Promise<string | null> {
  try {
    // Through env: a git that $.process.run starts itself gets core.hooksPath=/dev/null from the engine, and the
    // gate check asks for exactly that path. Only commands that read, and start no hook, may come here.
    const result = await $.process.run(["/usr/bin/env", git, ...args], { env: GIT_ENV, timeoutMs: GIT_TIMEOUT_MS, ...(options.stdin === undefined ? {} : { stdin: options.stdin }) })
    return (options.okCodes ?? [0]).includes(result.exitCode) ? result.stdout : null
  } catch {
    return null
  }
}

/** Starts a program that lives on by itself: the session may end before it does. Its output goes to `log`. */
export async function startDetached($: EngineInterface, argv: readonly string[], log: string, env: Record<string, string>): Promise<void> {
  const script = 'case "$0" in /dev/*) ;; *) mkdir -p "${0%/*}" ;; esac; unset VIRTUAL_ENV; nohup "$@" >>"$0" 2>&1 </dev/null &'
  const result = await $.process.run(["/bin/sh", "-c", script, log, ...argv], { env })
  if (result.exitCode !== 0) throw new Error(`/bin/sh exit ${result.exitCode}`)
}
