import { field, type Call, type Io } from "./io"
import { path, rx, texts } from "./py"

// Notes the GitHub threads this project's Claude opens, so that scripts/gh_issues_monitor/gh_notify_poll.py can tell
// a reply to one of them from the rest of the account's mail. Only a command that MAKES a thread or a comment counts:
// `gh issue list` prints addresses too. The address comes from the output, since a command cannot know the number of
// the thread it is about to open.

const CREATES = rx(String.raw`\bgh\s+(?:(?:issue|pr)\s+(?:create|comment)|pr\s+review|(?:issue|pr)\s+(?:edit|reopen)|api\b(?=.*(?:-X\s*POST|--method\s+POST))(?=.*(?:/comments|/issues|/pulls)))`)
const THREAD = rx(String.raw`https?://github\.com/([A-Za-z0-9._-]+)/([A-Za-z0-9._-]+)/(issues|pull|discussions)/(\d+)`, "g")
const DATA = ".claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/gh-issues-monitor"

/** The addresses to register, each thread once: [owner, name, kind, number]. */
export function opened(command: string, response: unknown): [string, string, string, string][] {
  if (!CREATES.test(command)) return []
  return [...texts(response).join("\n").matchAll(THREAD)].map(m => [m[1]!, m[2]!, m[3]!, m[4]!])
}

/** The project's own folder; on first use the registry kept at one of its two older places is copied into it. */
async function folderOf(io: Io): Promise<string> {
  const own = await io.variable("GH_ISSUES_MONITOR_STATE_DIR")
  if (own) return own
  const root = await io.root()
  const folder = `${root}/.janitor/gh-issues-monitor`
  if ((await io.stat(folder)) !== null) return folder
  const slug = path(root).replace(/[^A-Za-z0-9]/gu, "-")
  const home = await io.variable("HOME")
  for (const older of [`${home}/${DATA}/${slug}`, `${home}/.claude/state/github-issues-monitor/${slug}`]) {
    if ((await io.stat(older))?.kind !== "dir") continue
    // Copied, never moved: the record of which threads a project opened cannot be made again.
    for (const name of await io.files(older)) await io.write(`${folder}/${name}`, await io.read(`${older}/${name}`))
    break
  }
  return folder
}

/** Best effort: a thread that is not noted must never look like a gh command that failed. */
export async function registerThreads(io: Io, call: Call, response: unknown): Promise<void> {
  const threads = opened(field(call.input, "command"), response)
  if (threads.length === 0) return
  const folder = await folderOf(io)
  const file = `${folder}/registry.json`
  let registry: Record<string, unknown> = {}
  try {
    const read: unknown = JSON.parse(await io.read(file))
    if (read !== null && typeof read === "object" && !Array.isArray(read)) registry = read as Record<string, unknown>
  } catch { /* none yet, or unreadable: start one */ }
  const now = await io.now()
  let added = false
  for (const [owner, name, kind, number] of threads) {
    const repo = `${owner}/${name}`
    const key = `${repo.toLowerCase()}#${Number(number)}`
    if (Object.hasOwn(registry, key)) continue
    registry[key] = { repo, number: Number(number), kind, note: "opened-here", at: new Date(now).toISOString().slice(0, 19) + "Z", url: `https://github.com/${repo}/${kind}/${Number(number)}` }
    added = true
  }
  if (!added) return
  // Written beside and moved over, so that the poller never reads half a file.
  const part = `${file}.tmp.${now}`
  await io.write(part, JSON.stringify(registry, null, 1))
  await io.rename(part, file)
}
