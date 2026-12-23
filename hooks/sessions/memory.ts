import { baseName } from "./paths"

// The three-scope memory: which files are notes, the one line that tells a session the corpus exists, and the entry
// page with its link in MEMORY.md. Python: scripts/lib/memory_scopes.py, memory_breadcrumb.py, memory_bridge.py.

export type ScopeName = "LOCAL" | "PROJECT" | "USER"
export type Scope = { name: ScopeName; root: string }

const LABELS: Readonly<Record<ScopeName, string>> = { LOCAL: "local", PROJECT: "project", USER: "user-global" }

/** Folders inside a memory root that hold no notes: the private store, the index, staged edits, parked and deleted pages. */
export const NOT_NOTES: ReadonlySet<string> = new Set(["user-mem", ".memgrep", ".maint-staging", ".superseded", ".trashcan"])

/** Folders the search below a project folder never enters. */
export function isSkippedBelow(name: string): boolean {
  return ["node_modules", ".venv", ".git", "target"].includes(name) || name.endsWith("_dev")
}

export function isNote(path: string): boolean {
  const name = baseName(path)
  if (!name.endsWith(".md") || name === "MEMORY.md" || name === "memory-index.md" || name.endsWith("-proposed.md")) return false
  return !path.split("/").some(part => NOT_NOTES.has(part))
}

/** Counts only, never a title: a PROJECT page comes from git and may be written by anybody. */
export function breadcrumb(counts: ReadonlyMap<ScopeName, number>, roots: readonly Scope[]): string | null {
  const parts = (["LOCAL", "PROJECT", "USER"] as const).flatMap(name => {
    const count = counts.get(name) ?? 0
    return count > 0 ? [`${count} ${LABELS[name]}`] : []
  })
  const entry = (["PROJECT", "LOCAL", "USER"] as const).find(name => (counts.get(name) ?? 0) > 0)
  const root = roots.find(scope => scope.name === entry)?.root
  if (root === undefined) return null
  return `[janitor-memory] Memory corpus: ${parts.join(" + ")} notes. Entry point: ` +
    `\`memgrep overview ${root}\` — the same dir also serves ` +
    '`memgrep recall "<symptom>" <dir>`. Relevant notes auto-surface by symptom on ' +
    "each prompt; protocol: ~/.claude/rules/markdown-memory-recall.md."
}

/** The page `memgrep overview` opens: the `*-overview.md` nearest to the root, then the first by name. */
export function overviewPage(files: readonly string[]): string | null {
  const depth = (path: string): number => path.split("/").length
  const pages = files.filter(path => baseName(path).toLowerCase().endsWith("-overview.md"))
  return pages.sort((a, b) => depth(a) - depth(b) || (a < b ? -1 : a > b ? 1 : 0))[0] ?? null
}

/**
 * MEMORY.md with the link to the overview page, or null when it has one. MEMORY.md is the harness's file: one line
 * is added at its end and nothing else in it changes.
 */
export function withBridge(memoryMd: string, root: string, overview: string): string | null {
  if (memoryMd.includes(baseName(overview))) return null
  const gap = memoryMd === "" || memoryMd.endsWith("\n") ? "" : "\n"
  return `${memoryMd}${gap}- [wikimem — project overview](${overview.slice(root.length + 1)}) — the curated wiki that coexists with ` +
    'this file; recall by symptom: `memgrep recall "<symptom>" <memdir>`\n'
}

/**
 * The empty entry page of a LOCAL or USER scope that has none. The `/`-separated phrases of the description are
 * counted by `memgrep lint` (janitor#333) and name only what the page is, so the stub never outranks a real page.
 */
export function overviewStub(scope: Scope, projectName: string, now: string): { path: string; text: string } {
  const name = `${projectName}-${scope.name.toLowerCase()}-overview`
  const text = [
    "---",
    `name: ${name}`,
    `description: "${scope.name} memory scope entry point for ${projectName} / ` +
      `empty ${scope.name} overview stub of ${projectName} / ` +
      `${projectName} ${scope.name} memory index / ` +
      `${scope.name} memory overview page of ${projectName} / ` +
      `no ${scope.name} knowledge written yet for ${projectName}"`,
    `ocd: ${now}`,
    `lmd: ${now}`,
    "metadata: {node_type: memory, type: overview, tier: hub}",
    "---",
    "",
    `# ${projectName} — ${scope.name} memory overview`,
    "",
    `This is the entry point for the ${scope.name}-scope memory of ` +
      `**${projectName}**. It was seeded empty by SessionStart because no ` +
      "`*-overview.md` page existed yet in this scope (janitor#129) — replace " +
      `this stub the first time you write real ${scope.name}-scope knowledge here.`,
    "",
    `Recall by symptom: \`memgrep recall "<symptom>" ${scope.root}\`.`,
    "",
    "## Notes and lessons learned",
    "",
  ].join("\n")
  return { path: `${scope.root}/${name}.md`, text }
}
