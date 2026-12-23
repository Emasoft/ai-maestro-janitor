import type { EngineInterface } from "claude-code"

import { isNote, isSkippedBelow, NOT_NOTES } from "./memory"
import { isInside } from "./paths"

// The file work of this group. A missing or unreadable file is null here: every reader has an answer for that.

/** Folders the search below a project folder lists at most. The session waits for this search. */
const MAX_LISTED = 600

type Entry = { name: string; path: string; isDir: boolean; isLink: boolean }

export async function readText($: EngineInterface, path: string): Promise<string | null> {
  try {
    return await $.fs.read(path)
  } catch {
    return null
  }
}

export async function readBytes($: EngineInterface, path: string): Promise<Uint8Array | null> {
  try {
    const { base64 } = await $.fs.read(path, { as: "bytes" })
    return Uint8Array.from(atob(base64), c => c.charCodeAt(0))
  } catch {
    return null
  }
}

export async function kindOf($: EngineInterface, path: string): Promise<"file" | "dir" | null> {
  try {
    const { kind } = await $.fs.stat(path)
    return kind === "other" ? null : kind
  } catch {
    return null
  }
}

/** Where a path lands once its links are followed, or null when it leads nowhere. */
export async function realPath($: EngineInterface, path: string): Promise<string | null> {
  try {
    return (await $.fs.stat(path, { resolve: true })).realPath ?? null
  } catch {
    return null
  }
}

/** The entries of a folder by name; none for a folder that cannot be listed. */
export async function entries($: EngineInterface, dir: string): Promise<Entry[]> {
  try {
    const listed = await $.fs.list(dir)
    return listed
      .map(({ name, kind, isLink }) => ({ name, path: `${dir}/${name}`, isDir: kind === "dir", isLink }))
      .sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))
  } catch {
    return []
  }
}

let writes = 0

/**
 * Replaces a file in one step: Python programs read these files at any moment, and $.fs.write alone can be read
 * half done. `whileAt` is the version the new text was made from: false comes back when the file changed since.
 */
export async function replaceFile($: EngineInterface, path: string, text: string, tag: string, whileAt?: number): Promise<boolean> {
  writes += 1
  const draft = `${path}.tmp.${tag}-${writes}`
  await $.fs.write(draft, text)
  try {
    if (whileAt !== undefined && (await $.fs.stat(path)).version !== whileAt) {
      await $.fs.remove(draft)
      return false
    }
    await $.fs.rename(draft, path)
    return true
  } catch (err) {
    await $.fs.remove(draft).catch(() => undefined)
    throw err
  }
}

export async function removeFile($: EngineInterface, path: string): Promise<void> {
  try {
    await $.fs.remove(path)
  } catch (err) {
    if ((await kindOf($, path)) !== null) throw err
  }
}

/** Removes the files of a folder that were last written before that moment. */
export async function removeOlder($: EngineInterface, dir: string, beforeMs: number): Promise<void> {
  const listed = await $.fs.list(dir).catch(() => [])
  await Promise.all(listed.filter(({ kind, mtimeMs }) => kind === "file" && mtimeMs < beforeMs).map(({ name }) => removeFile($, `${dir}/${name}`)))
}

/**
 * Adds text at the end of a file that other programs append to as well. There is no append call, so the whole text is
 * written again, and only while the file is still the one that was read. Above `rotateAbove` bytes the file moves to
 * `<path>.1` first.
 */
export async function appendText($: EngineInterface, path: string, change: (old: string) => string, rotateAbove?: number): Promise<void> {
  for (let attempt = 0; attempt < 3; attempt += 1) {
    const stat = await $.fs.stat(path).catch(() => null)
    if (stat !== null && rotateAbove !== undefined && stat.size > rotateAbove) {
      await $.fs.rename(path, `${path}.1`)
      continue
    }
    const old = stat === null ? "" : await $.fs.read(path)
    if ((await $.fs.write(path, change(old), { ifVersion: stat?.version ?? 0 })).isSet) return
  }
  throw new Error(`${path} kept changing`)
}

/** Every `*.md` below a folder. Links to files are included, links to folders are not followed. */
export async function markdownBelow($: EngineInterface, root: string, skip: ReadonlySet<string>): Promise<Entry[]> {
  const found: Entry[] = []
  let level = [root]
  while (level.length > 0) {
    const listed = (await Promise.all(level.map(dir => entries($, dir)))).flat()
    found.push(...listed.filter(entry => !entry.isDir && entry.name.endsWith(".md")))
    level = listed.filter(entry => entry.isDir && !skip.has(entry.name)).map(entry => entry.path)
  }
  return found
}

/** The notes of a memory root. A link that leaves the root is a note of another scope. */
export async function notesBelow($: EngineInterface, root: string): Promise<string[]> {
  const notes = (await markdownBelow($, root, NOT_NOTES)).filter(entry => isNote(entry.path))
  if (!notes.some(entry => entry.isLink)) return notes.map(entry => entry.path)
  const realRoot = (await realPath($, root)) ?? root
  const targets = await Promise.all(notes.map(entry => (entry.isLink ? realPath($, entry.path) : realRoot)))
  return notes.filter((_entry, i) => isInside(targets[i] ?? "", realRoot)).map(entry => entry.path)
}

/** A real repository, not an empty or half-made `.git`: git passes those by (scripts/lib/git_utils.py: is_repo_dir). */
async function isRepository($: EngineInterface, dir: string): Promise<boolean> {
  const git = `${dir}/.git`
  if ((await kindOf($, git)) === "file") return ((await readText($, git)) ?? "").startsWith("gitdir:")
  if (!/^(?:ref:\s*refs\/|[0-9a-f]{40})/.test((await readText($, `${git}/HEAD`)) ?? "")) return false
  return (await kindOf($, `${git}/objects`)) === "dir" && (await kindOf($, `${git}/refs`)) === "dir"
}

/**
 * For a project folder that is in no repository but holds some (janitor#263): the one memory folder at most four levels
 * below it, else the one repository there. More than one is never guessed at; the second value says why not.
 */
export async function memoryBelow($: EngineInterface, start: string): Promise<{ root: string | null; note: string | null }> {
  const memories: string[] = []
  const repositories: string[] = []
  let level = [start]
  let listedCount = 0
  for (let depth = 0; depth <= 4 && level.length > 0; depth += 1) {
    listedCount += level.length
    if (listedCount > MAX_LISTED) return { root: null, note: `no PROJECT memory: the search below ${start} stopped after ${MAX_LISTED} folders` }
    const deeper: string[] = []
    const seen = await Promise.all(level.map(async dir => ({ dir, inside: await entries($, dir) })))
    for (const { dir, inside } of seen) {
      const names = new Set(inside.map(entry => entry.name))
      if (names.has(".claude") && (await kindOf($, `${dir}/.claude/project/memory`)) === "dir") memories.push(dir)
      if (names.has(".git") && (await isRepository($, dir))) repositories.push(dir)
      for (const entry of inside) {
        if (isSkippedBelow(entry.name)) continue
        if (entry.isDir || (entry.isLink && (await kindOf($, entry.path)) === "dir")) deeper.push(entry.path)
      }
    }
    level = deeper
  }
  const hits = memories.length > 0 ? memories : repositories
  const [only] = hits
  if (hits.length === 1 && only !== undefined) return { root: `${only}/.claude/project/memory`, note: null }
  const what = memories.length > 0 ? "memory folders" : "repositories"
  return { root: null, note: hits.length === 0 ? null : `no PROJECT memory: ${hits.length} ${what} below ${start}, refusing to guess` }
}
