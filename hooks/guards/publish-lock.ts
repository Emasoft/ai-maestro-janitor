import { field, type Answer, type Call, type Io } from "./io"
import { int, path } from "./py"

// Denies an edit in a repository while its scripts/publish.py runs: publish checks at the end that the tree did not
// change, so one edit in the middle costs the whole release (10 minutes, twice in one session). publish.py keeps
// .janitor/state/publish-in-progress.json while it runs. Everything that cannot be read allows the edit.

const REASON = "[publish-lock] A `publish.py` release is running on this repo right now. Editing the working tree mid-run trips publish's own real-state write "
  + "guard and fails the release. Wait for the publish to finish (or fail), then edit."

const parent = (folder: string): string => folder.slice(0, Math.max(folder.lastIndexOf("/"), 1))

/** The nearest folder at or above `target` that holds a .git, links followed. */
async function repositoryOf(io: Io, target: string): Promise<string | null> {
  let folder = path(target)
  let stat = await io.stat(folder)
  // The file may not be there yet, and its folder neither: start at the first folder above that is.
  while (stat?.kind !== "dir") {
    const up = folder.includes("/") ? parent(folder) : "."
    if (up === folder) return null
    folder = up
    stat = await io.stat(folder)
  }
  folder = stat.real ?? folder
  for (;;) {
    if ((await io.stat(folder === "/" ? "/.git" : `${folder}/.git`)) !== null) return folder
    if (!folder.startsWith("/") || folder === "/") return null
    folder = parent(folder)
  }
}

/** Is the process there? One of another user counts: the signal is refused, not lost. */
async function isAlive(io: Io, pid: number): Promise<boolean> {
  const { exitCode, stderr } = await io.run(["/bin/kill", "-0", String(pid)], { timeoutMs: 5_000, env: { LC_ALL: "C" } })
  return exitCode === 0 || /not permitted/i.test(stderr)
}

export async function publishLock(io: Io, call: Call): Promise<Answer> {
  const target = field(call.input, "file_path") || field(call.input, "notebook_path")
  if (target === "") return {}
  const repository = await repositoryOf(io, target)
  if (repository === null) return {}
  const text = await io.read(`${repository}/.janitor/state/publish-in-progress.json`).catch(() => null)
  if (text === null) return {}
  let lock: { pid?: unknown; started?: unknown } | null = null
  try { lock = JSON.parse(text) } catch { return {} }
  if (typeof lock?.pid !== "number" || !Number.isInteger(lock.pid) || typeof lock.started !== "number") return {}
  const seconds = int((await io.option("PUBLISH_LOCK_MAX_AGE_S")) ?? "") ?? 3600
  if ((await io.now()) / 1000 - lock.started > seconds) return {}
  // The one program this guard starts, and only when a fresh lock file is there.
  return (await isAlive(io, lock.pid)) ? { decision: "deny", reason: REASON } : {}
}
