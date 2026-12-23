// Where the turns mod finds and leaves things. Pure.
import { DATA_DIR_NAME } from "./data"
import { baseName, dirName } from "./text"

/** The session an event belongs to and the folders derived from it. */
export type Place = {
  /** CLAUDE_PROJECT_DIR, as the Python hooks read it. */
  project: string
  home: string
  /** <project>/.janitor/state */
  state: string
  /** <project>/.janitor/logs */
  logs: string
  /** The janitor's own data folder under the home folder. */
  data: string
  session: string
  /** Epoch seconds. */
  now: number
}

export const placeOf = (project: string, home: string, session: string, nowMs: number): Place => ({
  project,
  home,
  state: `${project.replace(/\/+$/, "")}/.janitor/state`,
  logs: `${project.replace(/\/+$/, "")}/.janitor/logs`,
  data: `${home}/.claude/plugins/data/${DATA_DIR_NAME}`,
  session,
  now: Math.floor(nowMs / 1000),
})

export type StateEnv = { controlDir: string | undefined; globalStateDir: string | undefined; xdgStateHome: string | undefined }

const expand = (path: string, home: string): string => (path === "~" || path.startsWith("~/") ? home + path.slice(1) : path)

/** global_state.global_state_dir */
export function globalStateDir(env: StateEnv, { home, data }: Place): string {
  if (env.globalStateDir) return expand(env.globalStateDir, home)
  return env.xdgStateHome ? `${expand(env.xdgStateHome, home)}/janitor` : `${data}/global-state`
}

/** global_state.control_dir */
export const controlDir = (env: StateEnv, { home }: Place): string => (env.controlDir ? expand(env.controlDir, home) : `${home}/.claude/janitor-control`)

/** The two places the machine-wide stop can be set (global_state.kill_switch_present). */
export const killSwitches = (env: StateEnv, at: Place): string[] => [`${controlDir(env, at)}/kill-switch.flag`, `${globalStateDir(env, at)}/kill-switch.flag`]

/** The folder and every folder above it, nearest first. */
export function upwards(folder: string): string[] {
  const folders = [folder.replace(/\/+$/, "") || "/"]
  while (folders[folders.length - 1] !== "/" && baseName(folders[folders.length - 1] ?? "") !== "") folders.push(dirName(folders[folders.length - 1] ?? "/"))
  return folders
}

export const inFolder = (folder: string, name: string): string => (folder === "/" ? `/${name}` : `${folder}/${name}`)
