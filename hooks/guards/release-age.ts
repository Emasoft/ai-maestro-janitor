import { field, type Answer, type Call, type Io } from "./io"
import { cut, int, isNotNo, normalise, round, rx, strip, words } from "./py"

// Warns when a command installs a release that is younger than the observation window (owner decision 2026-09-27,
// TRDD-BUR8AW77): a package taken over by an attacker spreads in its first days. It never denies, since an author
// installs their own fresh package; with release_age_hook_allow_user_override it asks. brew has no such registry.
// A lookup that fails for any reason says nothing.

const WINDOW_MIN = 7200
/** Lookups for one install command (scoped packages count apart), and for all of a line. They run at the same time, so a dead registry costs one timeout. */
const MAX_LOOKUPS = 3
const MAX_ALL = 24
const TIMEOUT_MS = 5_000
/**
 * The answers for popular packages are far over the 4 MiB the mods API reads (next: 31 MB), and the publish times stand
 * near the end of npm's and PyPI's, so the end is what is asked for. Uncompressed, because PyPI cuts the range out of
 * the compressed answer.
 */
const TAIL = { Range: "bytes=-1048576", "Accept-Encoding": "identity" }
const HEADERS = { "User-Agent": "ai-maestro-janitor-release-age-guard (+https://github.com/Emasoft/ai-maestro-janitor)", Accept: "application/json" }

type Json = Readonly<Record<string, any>>
type Wanted = { name: string; version: string | null }
/** Publish time of the release as the registry writes it; undefined when it cannot be told. Rejects when a request fails. */
type Lookup = (ask: Ask, name: string, version: string | null) => Promise<string | undefined>
/** The body, or null for an answer that is no 2xx. */
type Ask = (registry: Registry, path: string, headers?: Record<string, string>) => Promise<string | null>

const REGISTRIES = {
  pypi: "https://pypi.org/pypi",
  npm: "https://registry.npmjs.org",
  crates: "https://crates.io/api/v1/crates",
  rubygems: "https://rubygems.org/api/v2/rubygems",
  // The Python guard asked v2 for "latest" too, which is a 404: a gem without a version was never warned about.
  "gem-latest": "https://rubygems.org/api/v1/versions",
  go: "https://proxy.golang.org",
}
type Registry = keyof typeof REGISTRIES

function parsed(text: string | null): Json | null {
  try {
    const value: unknown = JSON.parse(text ?? "")
    return value !== null && typeof value === "object" && !Array.isArray(value) ? value as Json : null
  } catch {
    return null
  }
}
/** The object after the last `"key":` of a cut answer; its own strings hold that text only escaped. */
function objectAt(text: string, key: string): Json | null {
  const at = text.lastIndexOf(`"${key}":{`)
  return at === -1 ? null : parsed(/^\{[^{}]*\}/.exec(text.slice(at + key.length + 3))?.[0] ?? null)
}

/** The end of a large answer, or a small one whole: PyPI refuses a range longer than the answer itself. */
const endOf = async (ask: Ask, registry: Registry, path: string): Promise<string | null> => (await ask(registry, path, TAIL)) ?? ask(registry, path)

const pypi: Lookup = async (ask, name, version) => {
  const text = await endOf(ask, "pypi", `${quote(name)}/json`)
  const all = parsed(text)
  if (all !== null) return (version === null ? all.urls : all.releases?.[version])?.[0]?.upload_time_iso_8601
  if (text === null) return undefined
  if (version !== null) return parsed(await ask("pypi", `${quote(name)}/${quote(version)}/json`))?.urls?.[0]?.upload_time_iso_8601
  return /"upload_time_iso_8601":\s*"([^"]+)"/.exec(text.slice(text.lastIndexOf('"urls":')))?.[1]
}

const npm: Lookup = async (ask, name, version) => {
  const path = encodeURIComponent(name)
  const text = await endOf(ask, "npm", path)
  const all = parsed(text)
  const times: Json | null = all !== null ? all.time : objectAt(text ?? "", "time")
  if (!times) return undefined
  if (version && version in times) return times[version]
  // No version of this package: a tag, as "next", or "latest" where none is given. The tags stand at the start of the answer.
  const tags = all !== null ? all["dist-tags"] : objectAt((await ask("npm", path, { Range: "bytes=0-65535" })) ?? "", "dist-tags")
  return times[tags?.[version || "latest"]]
}

const crates: Lookup = async (ask, name, version) => {
  const all = parsed(await ask("crates", encodeURIComponent(name)))
  const wanted = version ?? (all?.crate?.max_stable_version || all?.crate?.max_version)
  return all?.versions?.find?.((entry: Json) => entry.num === wanted)?.created_at
}

const rubygems: Lookup = async (ask, name, version) => {
  const wanted = version ?? parsed(await ask("gem-latest", `${quote(name)}/latest.json`))?.version
  return wanted ? parsed(await ask("rubygems", `${quote(name)}/versions/${quote(String(wanted))}.json`))?.version_created_at : undefined
}

const go: Lookup = async (ask, name, version) => parsed(await ask("go", `${name}/${version === null || version === "latest" ? "@latest" : `@v/${version}.info`}`))?.Time

/** urllib.parse.quote: a slash stays. */
const quote = (s: string): string => encodeURIComponent(s).replaceAll("%2F", "/")

const NAME = rx(String.raw`^[A-Za-z0-9][A-Za-z0-9._-]*$`)
const SCOPED = rx(String.raw`^(?:[A-Za-z0-9][A-Za-z0-9._-]*/)?[A-Za-z0-9][A-Za-z0-9._-]*$`)
const OPERATOR = rx(String.raw`&&|\|\||;|\|`)
const isLocal = (word: string): boolean => /^(?:[./~]|git\+|https?:\/\/|svn\+|hg\+|file:|link:|workspace:)|(?:\.whl|\.tar\.gz|\.zip|\.tar\.bz2|\.gem)$/i.test(word)
/** The words after an install command that may name a package: no option, no path. */
const candidates = (tail: string): string[] => words(tail).filter(word => !word.startsWith("-") && !isLocal(word))
/** The last "@" parts a name from its version; without one the whole word is the name. */
function atVersion(word: string): Wanted {
  const at = word.lastIndexOf("@")
  return at === -1 ? { name: word, version: null } : { name: word.slice(0, at), version: word.slice(at + 1) }
}
const only = (wanted: Wanted): Wanted[] => NAME.test(wanted.name) ? [wanted] : []

function pythonPackages(tail: string): Wanted[] {
  return candidates(tail).flatMap(word => {
    const at = word.indexOf("==")
    if (at === -1) return only({ name: word, version: null }) // an "@" stands before an address, and is no name
    const version = word.slice(at + 2).split(/[;,]/)[0]!
    return version === "" ? [] : only({ name: word.slice(0, at).replace(/\[.*\]/, ""), version }) // foo[extra]==1.0
  })
}

function npmPackages(tail: string): Wanted[] {
  return candidates(tail).flatMap(word => {
    const scope = word.startsWith("@") ? "@" : ""
    const { name, version } = atVersion(word.slice(scope.length))
    if (/npm:|:\/\//.test(version ?? "") || !(scope ? SCOPED : NAME).test(name)) return [] // an alias or an address
    return [{ name: scope + name, version }]
  })
}

const pinned = (tail: string, option: RegExp): string | null => option.exec(tail)?.[1] ?? null
const CARGO_PIN = rx(String.raw`(?:--version|-V)\s+(\S+)`)
const GEM_PIN = rx(String.raw`(?:--version|-v)\s+(\S+)`)

function cargoPackages(tail: string): Wanted[] {
  const pin = pinned(tail, CARGO_PIN)
  return candidates(tail).flatMap(word => {
    if (!word.includes("@")) return only({ name: word, version: pin })
    const wanted = atVersion(word)
    return wanted.version === "" || wanted.version!.includes("://") ? [] : only(wanted)
  })
}
const gemPackages = (tail: string): Wanted[] => candidates(tail).flatMap(word => only({ name: word, version: pinned(tail, GEM_PIN) })).slice(0, 1)
function goPackages(tail: string): Wanted[] {
  return candidates(tail).flatMap(word => {
    if (["all", "std", "./..."].includes(word)) return []
    const wanted = atVersion(word)
    return word.includes("@") ? (wanted.name === "" ? [] : [wanted]) : word.includes("/") ? [wanted] : only(wanted)
  })
}

const FAMILIES: readonly (readonly [RegExp, (tail: string) => Wanted[], Lookup])[] = [
  [rx(String.raw`\b(?:pip3?|pipx)\s+install\b|\buv\s+(?:pip\s+)?(?:install|add|tool\s+install)\b`, "g"), pythonPackages, pypi],
  [rx(String.raw`\b(?:npm|pnpm|bun)\s+(?:install|add|i)\b|\byarn\s+(?:add|install)\b`, "g"), npmPackages, npm],
  [rx(String.raw`\bcargo\s+(?:install|add)\b`, "g"), cargoPackages, crates],
  [rx(String.raw`\bgem\s+install\b`, "g"), gemPackages, rubygems],
  [rx(String.raw`\bgo\s+(?:get|install)\b`, "g"), goPackages, go],
]

/** Milliseconds of an ISO 8601 time; one that names no zone is UTC. */
export function timeOf(iso: unknown): number | null {
  const m = typeof iso === "string" ? /^(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d)(?::(\d\d)(?:[.,]\d+)?)?(Z|[+-]\d\d:?\d\d)?)?$/.exec(strip(iso)) : null
  if (m === null) return null
  const [, year, month, day, hour = "0", minute = "0", second = "0", zone = "Z"] = m
  const offset = zone === "Z" ? 0 : (zone[0] === "-" ? -1 : 1) * (Number(zone.slice(1, 3)) * 60 + Number(zone.slice(-2)))
  return Date.UTC(Number(year), Number(month) - 1, Number(day), Number(hour), Number(minute) - offset, Number(second))
}

/** The packages of each install command in a text, with how to look each one up. */
export function installs(command: string): (Wanted & { lookup: Lookup })[][] {
  const text = normalise(command)
  const kinds = FAMILIES.map(([matcher, packages, lookup]) =>
    [...text.matchAll(matcher)].map(m => packages(text.slice(m.index + m[0].length).split(OPERATOR)[0]!).map(wanted => ({ ...wanted, lookup }))))
  // The first command of each kind is all that the Python guard read. It stands before the others, for a limit cuts from the end.
  return [...kinds.flatMap(commands => commands.slice(0, 1)), ...kinds.flatMap(commands => commands.slice(1))]
}

export async function releaseAge(io: Io, call: Call): Promise<Answer> {
  const command = field(call.input, "command")
  // Counted apart, or three scoped packages would hide a plain one that the Python guard looked up.
  const pick = (packages: ReturnType<typeof installs>[number], scoped: boolean) => packages.filter(one => one.name.startsWith("@") === scoped).slice(0, MAX_LOOKUPS)
  const wanted = installs(command).flatMap(packages => [...pick(packages, false), ...pick(packages, true)]).slice(0, MAX_ALL)
  if (wanted.length === 0 || !isNotNo(await io.option("RELEASE_AGE_GUARD_ENABLED"), true)) return {}
  const window = Math.max(int((await io.option("RELEASE_AGE_OBSERVATION_MINUTES")) ?? "") ?? WINDOW_MIN, 0)
  // Only tests set it: one address in place of every registry.
  const base = strip((await io.option("RELEASE_AGE_REGISTRY_BASE")) ?? "").replace(/\/+$/, "")
  const ask: Ask = (registry, path, headers = {}) => io.fetch(`${base ? `${base}/${registry}` : REGISTRIES[registry]}/${path}`, { ...HEADERS, ...headers }, TIMEOUT_MS)
  const now = await io.now()
  const findings = await Promise.all(wanted.map(async ({ name, version, lookup }) => {
    const published = timeOf(await lookup(ask, name, version).catch(() => undefined))
    if (published === null) return []
    const age = Math.max((now - published) / 60_000, 0)
    return age < window ? [`${name} ${version ?? "(latest)"} was published ~${round(age)} min ago (observation window: ${window} min)`] : []
  }))
  const found = [...new Set(findings.flat())] // two commands of a line may name the same package
  if (found.length === 0) return {}
  const text = `[release-age-guard] EARLY-RELEASE WARNING for \`${cut(command, 200)}\`: ${found.join("; ")}. Freshly published releases have had no community scrutiny — 0-day `
    + "compromised packages propagate exactly this way. This is a WARNING, not a block: installing a package you author yourself (or have otherwise vetted) for deployment "
    + "testing is a legitimate exception — state the reason in one line and proceed. Disable: CLAUDE_PLUGIN_OPTION_RELEASE_AGE_GUARD_ENABLED=false."
  return isNotNo(await io.option("RELEASE_AGE_HOOK_ALLOW_USER_OVERRIDE"), false) ? { decision: "ask", reason: text } : { context: text }
}
