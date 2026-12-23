import { baseName } from "./paths"
import { dumps } from "./python"

// A changed settings or watched file makes the detectors that read it run at the next heartbeat: their last-run stamp
// goes, and dispatch.py takes a missing stamp as due. The detectors are not run here: their finding would be
// swallowed, and the heartbeat would then stay silent about it.

export const DECLARED = "watch-paths-declared.json"
export const OBSERVED = "watch-paths-observed.ts"

export function watchedFiles(projectDir: string): string[] {
  return [`${projectDir}/.gitignore`, `${projectDir}/.mcp.json`]
}

/** Proof that the watch was asked for; with OBSERVED the tracked-ignored detector tells a dead watch from a quiet file. */
export function declaration(paths: readonly string[], nowS: number): string {
  return dumps({ paths, ts: nowS }, { compact: true })
}

const stamps = (detectors: readonly string[]): string[] => detectors.map(name => `last-run-${name}.ts`)

/** Any settings file can hold servers and scopes, so every source marks both detectors. */
export function stampsForSettings(): string[] {
  return stamps(["settings-scope-drift", "mcp-config-drift"])
}

export function stampsForFile(path: string): string[] {
  const name = baseName(path)
  if (name === ".gitignore") return stamps(["tracked-ignored", "project-memory-tracked"])
  return name === ".mcp.json" ? stamps(["mcp-config-drift"]) : []
}
