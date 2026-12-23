import { dumps, isRecord } from "./python"

// The plugin versions a session starts with (scripts/lib/plugin_versions.py: write_snapshot). The dispatcher compares
// them with the cache later and asks for a reload only when a plugin of this session really changed.

/** The plugins the user's settings switch on: the value must be `true` itself. */
export function enabledPlugins(settings: unknown): string[] {
  const enabled = isRecord(settings) ? settings["enabledPlugins"] : undefined
  return isRecord(enabled) ? Object.keys(enabled).filter(key => key !== "" && enabled[key] === true) : []
}

/** `name@marketplace` as the cache folder `marketplace/name`, or null for a key without a marketplace. */
export function cacheFolder(key: string): string | null {
  const at = key.indexOf("@")
  return at < 0 ? null : `${key.slice(at + 1)}/${key.slice(0, at)}`
}

const numbers = (version: string): number[] => (/^\d+(\.\d+)*$/.test(version) ? version.split(".").map(Number) : [-1])

function compare(a: readonly number[], b: readonly number[]): number {
  for (let i = 0; i < Math.min(a.length, b.length); i += 1) {
    const difference = (a[i] ?? 0) - (b[i] ?? 0)
    if (difference !== 0) return difference
  }
  return a.length - b.length
}

export function newestVersion(folders: readonly string[]): string | null {
  return folders.reduce<string | null>((best, name) => (best === null || compare(numbers(name), numbers(best)) > 0 ? name : best), null)
}

export function snapshot(versions: Readonly<Record<string, string>>, nowS: number): string {
  return dumps({ epoch: nowS, versions }, { sort: true })
}
