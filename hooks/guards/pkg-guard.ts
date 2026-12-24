import { isSoundYaml, mayName, readJson, readNpmrc, readToml, readYaml, Unreadable, type Value, type Values } from "./config-text"
import { field, type Answer, type Call, type Io } from "./io"
import { basename, count, cut, isNotNo, normalise, path, repr, rx, strip } from "./py"
import { keepsSettings, withoutTakenIn } from "./yaml-entries"

// Keeps an agent from switching off a package manager's safety setting to get a stuck install through (janitor#8):
//   A  a Bash command with a flag that skips a check
//   B  an edit of a package manager's file after which a guarded setting is lower, gone or unsafe
// It denies, or asks with pkg_manager_hook_allow_user_override, and writes one line to pkg-manager-guard.log.

const COMMANDS: readonly (readonly [RegExp, string])[] = ([
  [String.raw`\bpnpm\b.*\s--ignore-pnpmfile\b`, "pnpm --ignore-pnpmfile skips trusted-script / hook policies"],
  [String.raw`\bpnpm\b.*\s--no-frozen-lockfile\b`, "pnpm --no-frozen-lockfile permits lockfile drift (use a real lockfile update + commit)"],
  [String.raw`\bpnpm\b.*\s--no-verify-store-integrity\b`, "pnpm --no-verify-store-integrity disables store integrity check"],
  [String.raw`\bpnpm\b.*\s--no-min-release-age\b`, "pnpm --no-min-release-age disables the minimum-release-age safety net"],
  [String.raw`\bpnpm\b.*\s--ignore-scripts\s*=\s*false\b`, "pnpm --ignore-scripts=false re-enables postinstall script execution"],
  [String.raw`\bpnpm\s+config\s+set\s+trustPolicy\b`, "pnpm config set trustPolicy changes a safety knob — edit .npmrc / package.json#pnpm via a reviewed diff"],
  [String.raw`\bpnpm\s+config\s+set\s+blockExoticSubdeps\b`, "pnpm config set blockExoticSubdeps changes a safety knob — edit the config file with a reviewed diff"],
  [String.raw`\bnpm\b.*\s--no-(integrity|audit)\b`, "npm --no-integrity / --no-audit disables a safety check"],
  [String.raw`\bnpm\b.*\s--ignore-scripts\s*=\s*false\b`, "npm --ignore-scripts=false re-enables postinstall script execution"],
  [String.raw`\bnpm\s+config\s+set\s+audit-level\s+(none|info|low)\b`, "lowering npm audit-level below 'moderate' hides advisories"],
  [String.raw`\byarn\s+config\s+set\s+enableScripts\s+true\b`, "yarn enableScripts true re-enables postinstall script execution"],
  [String.raw`\byarn\b.*\s--network-timeout\s+0\b`, "yarn --network-timeout 0 disables the network-timeout safety"],
  [String.raw`\bbun\s+install\b.*\s--no-(verify|frozen-lockfile)\b`, "bun install --no-verify / --no-frozen-lockfile disables a safety check"],
  [String.raw`\bbun\b.*\s--ignore-scripts\s*=\s*false\b`, "bun --ignore-scripts=false re-enables postinstall script execution"],
  [String.raw`\bcorepack\s+disable\b`, "corepack disable removes package-manager pinning"],
  [String.raw`\bcorepack\b.*\s--no-verify\b`, "corepack --no-verify skips integrity checks"],
] as const).map(([pattern, reason]) => [rx(pattern), reason] as const)
const SET_AGE = rx(String.raw`\bpnpm\s+config\s+set\s+minimumReleaseAge\s+(\d+)\b`)
const LEADING_NUMBER = rx(String.raw`^\s*(\d+)\b`)

export function unsafeCommand(command: string, threshold: number): string | null {
  const text = normalise(command)
  const age = SET_AGE.exec(text)?.[1]
  if (age !== undefined && Number(age) < threshold) {
    return `pnpm config set minimumReleaseAge=${Number(age)} below threshold ${threshold} min (pkg_manager_min_release_age_minutes) — would expose to fresh-publish attacks`
  }
  return COMMANDS.find(([pattern]) => pattern.test(text))?.[1] ?? null
}

/** 7200, "7200" and "7200 min" are 7200. A yes or no is no number. */
function minutes(v: Value | undefined): number | null {
  if (typeof v === "number") return v
  const digits = typeof v === "string" ? LEADING_NUMBER.exec(v)?.[1] : undefined
  return digits === undefined ? null : Number(digits)
}

/** str(v), as the reasons print it. */
function show(v: Value | undefined): string {
  if (v === undefined || v === null) return "None"
  if (typeof v === "boolean") return v ? "True" : "False"
  if (typeof v === "object") return "float" in v ? String(v.float) : v.items > 0 ? "{...}" : "{}"
  return String(v)
}
const low = (v: Value | undefined): string => strip(show(v)).toLowerCase()
const isTrue = (v: Value | undefined): boolean => v === true || (typeof v === "string" && low(v) === "true")
/** Any text but "true" reads as false, as the .npmrc values are all text. */
const isFalse = (v: Value | undefined): boolean => v === false || (typeof v === "string" && low(v) !== "true")
/** bool(v): any text but the empty one counts, "false" included. */
const isSet = (v: Value | undefined): boolean => typeof v === "object" && v !== null ? ("float" in v ? v.float : v.items) !== 0 : Boolean(v)

type Keys = { age: string; trust: string; exotic: string; audit?: string; frozen?: string }
const RANK = ["none", "info", "low", "moderate", "high", "critical"]

function weakened(before: Values, after: Values, threshold: number, keys: Keys): string | null {
  const age = minutes(after.get(keys.age))
  const old = minutes(before.get(keys.age))
  if (age === null && old !== null && old >= threshold) return `${keys.age} removed (was ${old} ≥ threshold ${threshold})`
  if (age !== null && age < threshold) return `${keys.age}=${age} below threshold ${threshold} (${old !== null ? `was ${old}` : "previously unset"})`

  const trust = after.has(keys.trust) ? low(after.get(keys.trust)) : null
  if (before.has(keys.trust) && low(before.get(keys.trust)) === "no-downgrade" && trust !== "no-downgrade") return `${keys.trust} ${repr(trust || "removed")} (was 'no-downgrade')`
  if (trust !== null && trust !== "no-downgrade" && trust !== "") return `${keys.trust}=${repr(trust)} (only 'no-downgrade' is allowed)`

  if (isTrue(before.get(keys.exotic)) && !isTrue(after.get(keys.exotic))) return `${keys.exotic} set false / removed (was true)`
  if (isFalse(after.get(keys.exotic)) && !isFalse(before.get(keys.exotic))) return `${keys.exotic}=false (was true / unset)`

  if (keys.audit !== undefined && after.has(keys.audit)) {
    const rank = RANK.indexOf(low(after.get(keys.audit)))
    if (rank !== -1 && rank < RANK.indexOf("moderate")) {
      return `${keys.audit}=${show(after.get(keys.audit))} below 'moderate' (${before.has(keys.audit) ? `was ${show(before.get(keys.audit))}` : "previously unset"})`
    }
  }
  if (keys.frozen !== undefined && isTrue(before.get(keys.frozen)) && !isTrue(after.get(keys.frozen))) return `${keys.frozen} removed / false (was true)`
  return null
}

const PNPM: Keys = { age: "minimumReleaseAge", trust: "trustPolicy", exotic: "blockExoticSubdeps" }
const NPMRC: Keys = { age: "minimum-release-age", trust: "trust-policy", exotic: "block-exotic-subdeps", audit: "audit-level", frozen: "frozen-lockfile" }

/** What a file held before the edit. A key that it names, but not where the reader can follow it, may have held its `safest` value. */
function heldYaml(text: string, safest: Values): Values {
  let values = new Map<string, Value>()
  let followed = false
  try {
    ({ values, followed } = readYaml(text, [...safest.keys()]))
  } catch (err) {
    if (!(err instanceof Unreadable)) throw err
  }
  for (const [key, value] of safest) if (!followed && !values.has(key) && mayName(text, [key])) values.set(key, value)
  return values
}

/**
 * What `compare` says of a YAML file before and after an edit. For the Python guard a broken file was an empty one, since nothing
 * reads it. That a file is broken cannot be told here, only that it is sound: any other counts as empty as well, unless the edit
 * keeps every line that sets a guarded key. Then nothing got weaker, so only what plainly stands there is judged. This is less
 * than Python did for a file that the edit breaks elsewhere, which pnpm and yarn refuse as well.
 */
function yaml(before: string, after: string, safest: Values, compare: (before: Values, after: Values) => string | null): string | null {
  const keys = [...safest.keys()]
  if (keepsSettings(before, after, keys)) {
    try {
      const held = readYaml(after, keys).values
      return compare(held, held)
    } catch (err) {
      if (err instanceof Unreadable) return null
      throw err
    }
  }
  const judge = (old: string, text: string): string | null => {
    const none: Values = new Map()
    const was = heldYaml(old, safest)
    const now = readYaml(text, keys).values
    const verdict = compare(was, now) ?? (isSoundYaml(old) ? null : compare(none, now))
    if (verdict === null && compare(was, none) !== null && !isSoundYaml(text)) throw new Unreadable("a line this guard does not follow")
    return verdict
  }
  return judge(before, after) ?? judge(withoutTakenIn(before, keys), withoutTakenIn(after, keys))
}

const workspace: Check = (before, after, threshold) =>
  yaml(before, after, new Map<string, Value>([[PNPM.age, threshold], [PNPM.trust, "no-downgrade"], [PNPM.exotic, true]]), (b, a) => weakened(b, a, threshold, PNPM))

const yarnrc: Check = (before, after) => yaml(before, after, new Map([["enableScripts", null], ["httpTimeout", null]]), (b, a) => {
  if (isSet(a.get("enableScripts")) && !isSet(b.get("enableScripts"))) return "yarn enableScripts true re-enables postinstall script execution (was false / unset)"
  const old = minutes(b.get("httpTimeout"))
  return minutes(a.get("httpTimeout")) === 0 && (old === null || old > 0) ? "yarn httpTimeout 0 disables network-timeout safety" : null
})

function bunfig(before: string, after: string): string | null {
  const verify = (file: ReturnType<typeof readToml>): unknown => {
    const table = file?.get("install")
    return table instanceof Map ? table.get("verify") : undefined
  }
  const file = readToml(after)
  if (verify(readToml(before)) === true && verify(file) !== true) return "bun [install].verify removed/false — integrity check disabled"
  // Bun reads some files that break a rule of TOML, so an unsafe line is told in a broken file too.
  const unsafe = verify(file) === false || (file === null && /^[ \t]*(?:install[ \t]*\.[ \t]*)?verify[ \t]*=[ \t]*false/m.test(after))
  return unsafe ? "bun [install].verify=false disables integrity checks" : null
}

type Check = (before: string, after: string, threshold: number) => string | null
const FILES: ReadonlyMap<string, Check> = new Map<string, Check>([
  [".npmrc", (b, a, min) => weakened(readNpmrc(b), readNpmrc(a), min, NPMRC)],
  ["package.json", (b, a, min) => weakened(readJson(b, "pnpm"), readJson(a, "pnpm"), min, PNPM)],
  ["pnpm-workspace.yaml", workspace],
  [".yarnrc.yml", yarnrc],
  [".yarnrc.yaml", yarnrc],
  ["bunfig.toml", bunfig],
  ["bun.toml", bunfig],
])

/** Why the edit weakens the file, or null. New YAML that cannot be followed is refused, not waved through. */
export function weakenedFile(name: string, before: string, after: string, threshold: number): string | null {
  try {
    return FILES.get(name)?.(before, after, threshold) ?? null
  } catch (err) {
    if (!(err instanceof Unreadable)) throw err
    return `${name} would hold ${err.message}, so its safety settings cannot be checked — write them as plain top-level keys`
  }
}

/** The text of the file after the call. */
export function afterEdit(call: Call, before: string): string {
  if (call.tool === "Write") return field(call.input, "content")
  const old = field(call.input, "old_string")
  const now = field(call.input, "new_string")
  if (!before.includes(old)) return before === "" ? now : before
  return call.input.replace_all ? before.replaceAll(old, () => now) : before.replace(old, () => now)
}

const GLOBAL_STATE = ".claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state"

/** Local time with its offset, as every janitor log writes it. */
function stamp(ms: number): string {
  const offset = -new Date(ms).getTimezoneOffset()
  const two = (n: number): string => String(Math.floor(n)).padStart(2, "0")
  return new Date(ms + offset * 60_000).toISOString().slice(0, 19) + (offset < 0 ? "-" : "+") + two(Math.abs(offset) / 60) + two(Math.abs(offset) % 60)
}

/** The audit trail of what was refused, one file for all sessions. */
async function logBlock(io: Io, call: Call, reason: string): Promise<void> {
  const xdg = await io.variable("XDG_STATE_HOME")
  const folder = (await io.variable("JANITOR_GLOBAL_STATE_DIR")) || (xdg ? `${xdg}/janitor` : `${(await io.variable("HOME")) ?? ""}/${GLOBAL_STATE}`)
  const bash = call.tool === "Bash"
  const what = bash ? cut(field(call.input, "command"), 200) : `file_path=${field(call.input, "file_path")}`
  const line = `[${stamp(await io.now())}] ${bash ? "ClassA" : "ClassB"} tool=${call.tool} reason=${repr(reason)} arg=${repr(what)}\n`
  const file = `${folder}/pkg-manager-guard.log`
  // tee appends in one step beside the other sessions; the mods API can only write a file whole.
  if ((await io.stat(file)) === null) await io.write(file, line)
  else await io.run(["/usr/bin/tee", "-a", file], { stdin: line, timeoutMs: 5_000 })
}

export async function pkgGuard(io: Io, call: Call): Promise<Answer> {
  const threshold = async (): Promise<number> => count(await io.option("PKG_MANAGER_MIN_RELEASE_AGE_MINUTES"), 7200)
  let reason: string | null
  if (call.tool === "Bash") {
    const command = field(call.input, "command")
    if (!/npm|yarn|bun|corepack/.test(command)) return {} // every pattern needs one of these; the rest costs nothing more
    reason = unsafeCommand(command, await threshold())
  } else {
    const file = field(call.input, "file_path")
    const name = basename(path(file))
    if (!FILES.has(name)) return {}
    const before = await io.read(file).catch(() => "")
    reason = weakenedFile(name, before, afterEdit(call, before), await threshold())
  }
  if (reason === null) return {}
  await logBlock(io, call, reason).catch(() => undefined) // a log that cannot be written changes no decision
  return {
    decision: isNotNo(await io.option("PKG_MANAGER_HOOK_ALLOW_USER_OVERRIDE"), false) ? "ask" : "deny",
    reason: `[pkg-manager-guard] ${reason}. Set CLAUDE_PLUGIN_OPTION_PKG_MANAGER_HOOK_ALLOW_USER_OVERRIDE=true to confirm per call, or raise CLAUDE_PLUGIN_OPTION_PKG_MANAGER_MIN_RELEASE_AGE_MINUTES if the threshold is wrong.`,
  }
}
