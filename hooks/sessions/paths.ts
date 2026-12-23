// Where the janitor keeps its files. Python resolves the same places in scripts/lib/state.py (state_dir),
// global_state.py (control_dir, global_state_dir) and memory_scopes.py (project_slug, the memory roots).

const DATA_DIR = ".claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins"

export type Places = {
  home: string
  projectDir: string
  stateDir: string
  logDir: string
  /** The machine-wide flags, newest place first; a flag counts wherever it stands. */
  flagDirs: readonly string[]
  localMemory: string
  userMemory: string
  autoCommitStore: string
}

export type PlaceOverrides = { controlDir?: string; globalStateDir?: string; xdgStateHome?: string; autoCommitDir?: string }

function expandHome(path: string, home: string): string {
  return path === "~" || path.startsWith("~/") ? home + path.slice(1) : path
}

/** The folder name the harness gives a project below ~/.claude/projects. */
export function projectSlug(projectDir: string): string {
  return projectDir.replace(/[^A-Za-z0-9]/gu, "-")
}

export function places(home: string, projectDir: string, set: PlaceOverrides): Places {
  const data = `${home}/${DATA_DIR}`
  const control = set.controlDir ? expandHome(set.controlDir, home) : `${home}/.claude/janitor-control`
  const older = set.globalStateDir
    ? expandHome(set.globalStateDir, home)
    : set.xdgStateHome ? `${expandHome(set.xdgStateHome, home)}/janitor` : `${data}/global-state`
  return {
    home,
    projectDir,
    stateDir: `${projectDir}/.janitor/state`,
    logDir: `${projectDir}/.janitor/logs`,
    flagDirs: [control, older],
    localMemory: `${home}/.claude/projects/${projectSlug(projectDir)}/memory`,
    userMemory: `${data}/memory`,
    autoCommitStore: `${set.autoCommitDir ? expandHome(set.autoCommitDir, home) : data}/auto-commit-settings.json`,
  }
}

export function baseName(path: string): string {
  return path.slice(path.lastIndexOf("/") + 1)
}

export function isInside(path: string, root: string): boolean {
  return path === root || path.startsWith(root === "/" ? "/" : `${root}/`)
}
