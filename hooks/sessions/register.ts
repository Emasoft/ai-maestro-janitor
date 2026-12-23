import type { EngineInterface, EventName, EventResult, Hook, PluginOptions, Register } from "claude-code"

import { activeCards, boardLines, HEAD_BYTES, isCardFile, lookupFailed, MAX_CARDS, SEARCH, searchedFields } from "./cards"
import { appendText, entries, kindOf, markdownBelow, memoryBelow, notesBelow, readBytes, readText, realPath, removeFile, removeOlder, replaceFile } from "./files"
import { CURSOR, LEDGER, surfaced, withFinding } from "./findings"
import { ARMED, ARMED_LINE, CRON_CHECK, generation, INSTALL_LINE, isFreshLoad, KILL_SWITCH, needsArming, provenance, RELOAD, serverGeneration, SKILLS_RELOAD, stopReminder } from "./heartbeat"
import { breadcrumb, overviewPage, overviewStub, withBridge, type Scope } from "./memory"
import { baseName, isInside, places, type Places } from "./paths"
import { withoutSession } from "./pauses"
import { cacheFolder, enabledPlugins, newestVersion, snapshot } from "./plugins"
import { localStamp, logLine, strip, utf8 } from "./python"
import { digest, driftLine, FINDING, SEEN, snapshotProblem } from "./selftest"
import { identity, IDENTITY, recordedArgs, startsClaude } from "./terminal"
import { DECLARED, declaration, OBSERVED, stampsForFile, stampsForSettings, watchedFiles } from "./watch"

// Session start, session end, settings change and watched file change (TRDD-B5EPNXD9), from the classic events: they
// fire again after /clear, a resume and a compaction, where session.start does not.
//
// Observe: classic.SessionStart, classic.SessionEnd, classic.ConfigChange, classic.FileChanged, and
// classic.UserPromptSubmit for the proof that this module runs (stampAlive). Do: $.fs (the janitor's state, memory and
// card files), $.vcs.detect (which repository a folder is in), $.settings.read (the enabled plugins), $.process.run
// (`ps`, once per claude process, see commandLine; `git grep`, once per card folder), $.ui.log (what the person has
// to see).
//
// A session waits only for the text it is given. Everything else a start does runs from a timer after the handler has
// answered. No part can take another one down: a part that fails is one line in session-start.log.

const LOG_LIMIT = 1_048_576
const CRON_STAMP = "cron-liveness-nudged.session"
const ALIVE = "mod-alive"
const ALIVE_KEPT_S = 7 * 86_400

type SharedEvent<N extends EventName> = Parameters<Hook<N>>[1]
type SharedResult<N extends EventName> = Promise<EventResult<N>>
type SharedNext<N extends EventName> = (e: SharedEvent<N>) => SharedResult<N>

type Facts = {
  at: Places
  sessionId: string
  nowS: number
  source: string
  /** Started by the janitor itself: nothing that arms, nudges or marks findings as read (TRDD-JM1U649N). */
  isBackground: boolean
  /** Inside an ai-maestro agent, whose server watches the harness itself. */
  isAgent: boolean
}

const errorText = (err: unknown): string => (err instanceof Error ? err.message : String(err))
const isOn = (value: unknown): boolean => value === undefined || value === "" || !["false", "0", "no", "off"].includes(strip(String(value)).toLowerCase())

/** Runs one part. What goes wrong in it becomes a log line and null. */
async function part<T>(notes: string[], what: string, run: () => Promise<T>): Promise<T | null> {
  try {
    return await run()
  } catch (err) {
    notes.push(`${what} skipped: ${errorText(err)}`)
    return null
  }
}

async function readPlaces($: EngineInterface): Promise<Places> {
  const [home, projectDir, controlDir, globalStateDir, xdgStateHome, autoCommitDir] = await Promise.all([
    $.env.get("HOME"),
    $.session.root(),
    $.env.get("JANITOR_CONTROL_DIR"),
    $.env.get("JANITOR_GLOBAL_STATE_DIR"),
    $.env.get("XDG_STATE_HOME"),
    $.env.get("JANITOR_AUTO_COMMIT_DIR"),
  ])
  return places(home ?? "", projectDir, { controlDir, globalStateDir, xdgStateHome, autoCommitDir })
}

async function seconds($: EngineInterface): Promise<number> {
  return Math.floor((await $.clock.now()) / 1000)
}

async function isAgentSession($: EngineInterface): Promise<boolean> {
  const flags = await Promise.all([$.env.get("AIMAESTRO_AGENT"), $.env.get("THIS_IS_AIMAESTRO")])
  if (flags.some(flag => ["1", "true", "yes", "on"].includes(strip(flag ?? "").toLowerCase()))) return true
  const ids = await Promise.all([$.env.get("AMP_AGENT_ID"), $.env.get("AID_AUTH")])
  return ids.some(id => strip(id ?? "") !== "")
}

/** The bodies of a machine-wide flag, newest place first. An unreadable flag is still set. */
async function flagBodies($: EngineInterface, at: Places, name: string): Promise<string[]> {
  const bodies: string[] = []
  for (const dir of at.flagDirs) {
    if ((await kindOf($, `${dir}/${name}`)) === "file") bodies.push((await readText($, `${dir}/${name}`)) ?? "")
  }
  return bodies
}

// ---------- The text of a session start ----------

async function cronCheck($: EngineInterface, facts: Facts): Promise<string | null> {
  if ((await kindOf($, `${facts.at.stateDir}/disarmed.flag`)) === "file") return null
  const last = strip((await readText($, `${facts.at.stateDir}/${CRON_STAMP}`)) ?? "")
  return facts.sessionId !== "" && facts.sessionId === last ? null : CRON_CHECK
}

/** Whether to arm the heartbeat, or that the whole machine is stopped. */
async function armingLine($: EngineInterface, facts: Facts, notes: string[]): Promise<{ text: string; forPerson: boolean } | null> {
  const [stop] = await flagBodies($, facts.at, KILL_SWITCH)
  if (stop !== undefined) {
    notes.push("global stop active (DISARMED) -> not nudging /janitor-arm")
    return { text: stopReminder(provenance(stop), facts.nowS), forPerson: true }
  }
  if ((await flagBodies($, facts.at, ARMED)).length === 0) return { text: INSTALL_LINE, forPerson: true }
  if (needsArming(facts.source)) return { text: ARMED_LINE, forPerson: false }
  notes.push(`armed; source=${facts.source} keeps the live cron -> no re-arm`)
  return null
}

/** The repository a folder is in. Asked once for the project folder, which the memory and the board both start from. */
type Lookup = ReturnType<EngineInterface["vcs"]["detect"]>

async function projectMemory($: EngineInterface, at: Places, project: Lookup, notes: string[]): Promise<string | null> {
  const copy = await project
  if (copy !== null) return `${copy.root}/.claude/project/memory`
  const below = await memoryBelow($, at.projectDir)
  if (below.note !== null) notes.push(below.note)
  return below.root
}

/** The memory roots that exist, each once. */
async function memoryScopes($: EngineInterface, at: Places, lookup: Lookup, notes: string[]): Promise<Scope[]> {
  const project = await part(notes, "PROJECT memory lookup", () => projectMemory($, at, lookup, notes))
  const scopes: Scope[] = []
  const seen = new Set<string>()
  for (const [name, root] of [["LOCAL", at.localMemory], ["PROJECT", project], ["USER", at.userMemory]] as const) {
    if (root === null || (await kindOf($, root)) !== "dir") continue
    const real = (await realPath($, root)) ?? root
    if (!seen.has(real)) scopes.push({ name, root })
    seen.add(real)
  }
  return scopes
}

async function memoryLine($: EngineInterface, scopes: Promise<Scope[]>): Promise<string | null> {
  const roots = await scopes
  const counts = await Promise.all(roots.map(async scope => {
    const notes = await notesBelow($, scope.root)
    // The entry page that bridgeMemory is about to write counts too: it is there by the time Claude looks.
    const isSeeded = scope.name !== "PROJECT" && overviewPage(notes) === null
    return [scope.name, notes.length + (isSeeded ? 1 : 0)] as const
  }))
  return breadcrumb(new Map(counts), roots)
}

async function inbox($: EngineInterface, facts: Facts): Promise<Awaited<ReturnType<typeof surfaced>>> {
  const ledger = (await readBytes($, `${facts.at.stateDir}/${LEDGER}`)) ?? new Uint8Array()
  return surfaced(ledger, await readText($, `${facts.at.stateDir}/${CURSOR}`), facts.nowS)
}

/** A broken context snapshot, said once; `seen` is the new content of the stamp, null to remove it. */
async function selfTest($: EngineInterface, facts: Facts): Promise<{ problem: string | null; seen: string | null } | null> {
  const problem = snapshotProblem(await readText($, `${facts.at.projectDir}/.claude/janitor/context-usage.${facts.sessionId}.json`))
  const last = await readText($, `${facts.at.stateDir}/${SEEN}`)
  if (problem === null) return last === null ? null : { problem, seen: null }
  const seen = await digest(problem)
  return strip(last ?? "") === seen ? null : { problem, seen }
}

/** The folder of the project's cards, or null when the option leads outside the project, by its spelling or by a link. */
async function cardFolder($: EngineInterface, projectDir: string, option: unknown): Promise<string | null> {
  const set = typeof option === "string" && option !== "" ? option.replace(/\/+$/, "") : "design/tasks"
  const folder = set.startsWith("/") ? set : `${projectDir}/${set}`
  const [real, realProject] = [await realPath($, folder), await realPath($, projectDir)]
  return real !== null && realProject !== null && isInside(real, realProject) ? folder : null
}

/** A card file; `head` comes from the search alone until `isRead`. */
type Card = { path: string; head: string; isRead: boolean }

async function readHead($: EngineInterface, path: string): Promise<Card> {
  const head = await $.fs.read(path, { offset: 0, length: HEAD_BYTES }).catch(() => "")
  return { path, head, isRead: true }
}

/** The cards of a folder, by one search; without git each one is read. */
async function cardsIn($: EngineInterface, folder: string | null): Promise<Card[]> {
  if (folder === null || (await kindOf($, folder)) !== "dir") return []
  try {
    const { exitCode, stdout } = await $.process.run(SEARCH, { cwd: folder, timeoutMs: 5_000 })
    // 0 is found, 1 is none.
    if (exitCode <= 1) {
      const found = [...searchedFields(stdout)].filter(([name]) => isCardFile(name)).sort(([a], [b]) => (a < b ? -1 : 1))
      return found.map(([name, head]) => ({ path: `${folder}/${name}`, head, isRead: false }))
    }
  } catch {
    // No git, or too slow.
  }
  const files = (await entries($, folder)).filter(entry => !entry.isDir && isCardFile(entry.name))
  return Promise.all(files.map(entry => readHead($, entry.path)))
}

/** The newest cards in work. A card that only the search has seen is read before it is named. */
async function newestCards($: EngineInterface, cards: Card[]): Promise<string[]> {
  for (;;) {
    const top = activeCards(cards).slice(0, MAX_CARDS)
    const unread = cards.filter(card => !card.isRead && top.includes(card.path))
    if (unread.length === 0) return top
    await Promise.all(unread.map(async card => Object.assign(card, await readHead($, card.path))))
  }
}

/** The cards in work, of the working copy the session stands in and of the LOCAL board in its main checkout. */
async function board($: EngineInterface, facts: Facts, cwd: string, project: Lookup, option: unknown): Promise<string | null> {
  let projectDir = cwd === "" ? facts.at.projectDir : cwd
  let mainRoot: string | null = projectDir
  let notice: string | null = null
  try {
    const copy = await (projectDir === facts.at.projectDir ? project : $.vcs.detect({ path: projectDir }))
    if (copy !== null) {
      projectDir = copy.root
      mainRoot = copy.mainRoot ?? copy.root
    }
  } catch (err) {
    notice = lookupFailed(errorText(err))
    mainRoot = null
  }
  const folders = [mainRoot === null ? null : `${mainRoot}/.claude/local/design/tasks`, await cardFolder($, projectDir, option)]
  const chosen = await newestCards($, (await Promise.all(folders.map(folder => cardsIn($, folder)))).flat())
  const cards = await Promise.all(chosen.map(async path => ({ path, text: await readText($, path) })))
  const text = cards.length === 0 ? null : boardLines(cards, projectDir, facts.at.home)
  return [notice, text].filter(line => line !== null).join("\n") || null
}

// ---------- What a session start leaves on disk ----------

/**
 * Proof that this module runs in the session. The janitor's guards are in the module, and where Claude Code does not load
 * it nothing else would say so: the heartbeat looks for this file (scripts/dispatch.py, _phase_mod_missing).
 */
async function stampAlive($: EngineInterface, at: Places, sessionId: string, nowS: number): Promise<void> {
  if (/^[\w-]{1,80}$/.test(sessionId)) await replaceFile($, `${at.stateDir}/${ALIVE}/${sessionId}`, String(nowS), sessionId)
}

/** The reload numbers of this moment: a new process already runs what they announce. */
async function acknowledgeReloads($: EngineInterface, facts: Facts): Promise<void> {
  const signal = strip((await $.env.get("JANITOR_AIMAESTRO_PLUGINS_UPDATED_FILE")) ?? "") || `${facts.at.home}/.aimaestro/state/plugins-updated.json`
  const reload = Math.max(generation(await flagBodies($, facts.at, RELOAD)), serverGeneration(await readText($, signal), facts.nowS))
  await replaceFile($, `${facts.at.stateDir}/reload-acked.ts`, String(reload), facts.sessionId)
  await replaceFile($, `${facts.at.stateDir}/skills-reload-acked.ts`, String(generation(await flagBodies($, facts.at, SKILLS_RELOAD))), facts.sessionId)
}

async function snapshotPlugins($: EngineInterface, facts: Facts): Promise<void> {
  const versions: Record<string, string> = {}
  for (const key of enabledPlugins(await $.settings.read({ source: "user" }))) {
    const folder = cacheFolder(key)
    if (folder === null) continue
    const inside = await entries($, `${facts.at.home}/.claude/plugins/cache/${folder}`)
    const kinds = await Promise.all(inside.map(async entry => entry.isDir || (entry.isLink && (await kindOf($, entry.path)) === "dir")))
    const newest = newestVersion(inside.filter((_entry, i) => kinds[i]).map(entry => entry.name))
    if (newest !== null) versions[key] = newest
  }
  await replaceFile($, `${facts.at.stateDir}/plugins-at-start.json`, snapshot(versions, facts.nowS), facts.sessionId)
}

/**
 * How this claude process was started. Only `ps` knows it, and only while the process lives, so the daemon that brings a
 * dead session back cannot ask for it later.
 */
async function commandLine($: EngineInterface, pid: string): Promise<string | null> {
  for (const ps of ["/bin/ps", "/usr/bin/ps"]) {
    if ((await kindOf($, ps)) !== "file") continue
    const { exitCode, stdout } = await $.process.run([ps, "-p", pid, "-o", "args="], { timeoutMs: 5_000 })
    const args = strip(stdout)
    return exitCode === 0 && startsClaude(args) ? args : null
  }
  return null
}

async function recordTerminal($: EngineInterface, facts: Facts, notes: string[]): Promise<void> {
  const pid = (await $.process.hookEnv())["CLAUDE_PID"] ?? ""
  if (!/^[1-9]\d*$/.test(pid)) return
  const path = `${facts.at.stateDir}/${IDENTITY}`
  const args = recordedArgs(await readText($, path), pid) ?? (await part(notes, "command line of claude", () => commandLine($, pid)))
  const panes = { iterm: await $.env.get("ITERM_SESSION_ID"), tmux: await $.env.get("TMUX_PANE"), program: await $.env.get("TERM_PROGRAM") }
  const record = identity(panes, args, pid, facts.nowS)
  if (record !== null) await replaceFile($, path, record, facts.sessionId)
}

/** The entry page of a scope and the link to it in the harness's MEMORY.md, which is never created here. */
async function bridgeMemory($: EngineInterface, facts: Facts, scope: Scope, notes: string[]): Promise<void> {
  let page = overviewPage((await markdownBelow($, scope.root, new Set())).map(entry => entry.path))
  if (page === null && scope.name !== "PROJECT") {
    const stub = overviewStub(scope, baseName(facts.at.projectDir) || "project", localStamp(facts.nowS * 1000))
    await replaceFile($, stub.path, stub.text, facts.sessionId)
    notes.push(`seeded a stub ${scope.name} overview page: ${stub.path}`)
    page = stub.path
  }
  const memoryMd = `${scope.root}/MEMORY.md`
  if (page === null || (await kindOf($, memoryMd)) !== "file") return
  const { version } = await $.fs.stat(memoryMd)
  // Text that is not UTF-8 would come back changed, so that file stays as it is.
  const bytes = await readBytes($, memoryMd)
  const text = bytes === null ? null : utf8(bytes)
  const added = text === null ? null : withBridge(text, scope.root, page)
  if (added !== null && (await replaceFile($, memoryMd, added, facts.sessionId, version))) {
    notes.push(`re-added the wikimem bridge line to ${scope.name} MEMORY.md`)
  }
}

async function log($: EngineInterface, facts: Facts, name: string, lines: readonly string[]): Promise<void> {
  if (lines.length === 0) return
  const text = lines.map(line => logLine(facts.nowS * 1000, facts.sessionId, line)).join("")
  await appendText($, `${facts.at.logDir}/${name}.log`, old => old + text, LOG_LIMIT)
}

type Said = {
  cron: string | null
  findings: Awaited<ReturnType<typeof surfaced>> | null
  selfTest: Awaited<ReturnType<typeof selfTest>>
  scopes: Promise<Scope[]>
}

async function afterStart($: EngineInterface, facts: Facts, said: Said, notes: string[]): Promise<void> {
  const { stateDir } = facts.at
  const put = (name: string, text: string): Promise<boolean> => replaceFile($, `${stateDir}/${name}`, text, facts.sessionId)
  const { findings, selfTest: test } = said
  await Promise.all([
    part(notes, "alive stamp", async () => {
      await stampAlive($, facts.at, facts.sessionId, facts.nowS)
      await removeOlder($, `${stateDir}/${ALIVE}`, (facts.nowS - ALIVE_KEPT_S) * 1000)
    }),
    part(notes, "watch declaration", () => put(DECLARED, declaration(watchedFiles(facts.at.projectDir), facts.nowS))),
    said.cron !== null && facts.sessionId !== "" && part(notes, "cron-liveness nudge", () => put(CRON_STAMP, facts.sessionId)),
    findings !== null && part(notes, "findings cursor", () => put(CURSOR, findings.cursor)),
    !facts.isBackground && isFreshLoad(facts.source) && part(notes, "reload-ack seeding", () => acknowledgeReloads($, facts)),
    !facts.isBackground && isFreshLoad(facts.source) && part(notes, "plugin-version snapshot", () => snapshotPlugins($, facts)),
    !facts.isBackground && part(notes, "terminal-identity capture", () => recordTerminal($, facts, notes)),
    test !== null && part(notes, "harness self-test", async () => {
      const { problem, seen } = test
      if (problem === null || seen === null) return removeFile($, `${stateDir}/${SEEN}`)
      if (isOn(await $.env.get("CLAUDE_PLUGIN_OPTION_FINDINGS_LEDGER_ENABLED"))) {
        await appendText($, `${stateDir}/${LEDGER}`, old => withFinding(old, { ...FINDING, msg: problem }, facts.nowS))
      }
      await put(SEEN, seen)
    }),
    part(notes, "memory bridge", async () => {
      for (const scope of await said.scopes) await part(notes, `${scope.name} memory bridge`, () => bridgeMemory($, facts, scope, notes))
    }),
  ])
  await log($, facts, "session-start", notes)
  if (findings !== null) await log($, facts, "findings-surface", [findings.counts])
}

/** The person sees no added context, and these lines are for the person too. */
function show($: EngineInterface, text: string): void {
  try {
    $.ui.log(text)
  } catch {
    // Claude still gets the line.
  }
}

function debug($: EngineInterface, what: string, err: unknown): void {
  try {
    $.ui.log(`sessions: ${what} failed: ${errorText(err)}`, { to: "debug" })
  } catch {
    // Nothing else to tell.
  }
}

async function start($: EngineInterface, options: PluginOptions, e: SharedEvent<"classic.SessionStart">): Promise<{ context: string[]; watchPaths: string[] }> {
  const [at, nowS, background, isAgent, selfTests] = await Promise.all([
    readPlaces($),
    seconds($),
    $.env.get("JANITOR_BG_SESSION"),
    isAgentSession($),
    $.env.get("CLAUDE_PLUGIN_OPTION_HARNESS_SELFTEST_ENABLED"),
  ])
  const facts: Facts = { at, sessionId: e.session_id, nowS, source: e.source, isBackground: background === "1", isAgent }
  const notes: string[] = []
  if (facts.isAgent) notes.push("harness thin mode (#J): outside-world writers skipped")
  if (facts.isBackground) notes.push("janitor background session: heartbeat/context steps skipped")
  notes.push(`source=${facts.source}`)
  const talks = !facts.isBackground
  const tests = talks && !facts.isAgent && isOn(selfTests)
  const project = $.vcs.detect({ path: at.projectDir })
  const scopes = memoryScopes($, at, project, notes)
  const [cron, memory, findings, test, arming, cards] = await Promise.all([
    talks ? part(notes, "cron-liveness nudge", () => cronCheck($, facts)) : null,
    talks && isOn(options["memory_breadcrumb"]) ? part(notes, "memory breadcrumb", () => memoryLine($, scopes)) : null,
    talks ? part(notes, "findings inbox", () => inbox($, facts)) : null,
    tests ? part(notes, "harness self-test", () => selfTest($, facts)) : null,
    talks ? part(notes, "arming line", () => armingLine($, facts, notes)) : null,
    part(notes, "card board", () => board($, facts, e.cwd, project, options["trdd_path"])),
  ])
  const drift = test === null || test.problem === null ? null : driftLine(test.problem)
  if (drift !== null) show($, drift)
  if (arming?.forPerson === true) show($, arming.text)
  $.clock.after(0, () =>
    afterStart($, facts, { cron, findings, selfTest: test, scopes }, notes).catch((err: unknown) => debug($, "session start", err)))
  const session = [cron, memory, findings?.text, drift, arming?.text].filter(line => typeof line === "string" && line !== "").join("\n")
  return { context: [session, cards ?? ""].filter(text => text !== ""), watchPaths: watchedFiles(facts.at.projectDir) }
}

// ---------- The other events ----------

async function endPauses($: EngineInterface, at: Places, sessionId: string, nowS: number): Promise<void> {
  const stat = await $.fs.stat(at.autoCommitStore).catch(() => null)
  const store = stat === null ? null : await readText($, at.autoCommitStore)
  const left = store === null ? null : withoutSession(store, sessionId, nowS)
  if (left === null || !(await replaceFile($, at.autoCommitStore, left.text, sessionId, stat?.version))) return
  for (const project of left.projects) {
    await appendText($, `${project}/.janitor/logs/auto-commit.log`, old => old + logLine(nowS * 1000, sessionId, "pause cleared: its session ended"), LOG_LIMIT)
  }
}

/** All mods together have 1.5 seconds here. The stamp comes first: it tells a session that ended from one that died. */
async function end($: EngineInterface, sessionId: string): Promise<void> {
  const [at, nowS] = [await readPlaces($), await seconds($)]
  await Promise.all([
    replaceFile($, `${at.stateDir}/session-clean-exit.ts`, String(nowS), sessionId),
    endPauses($, at, sessionId, nowS).catch((err: unknown) => debug($, "pause cleanup", err)),
  ])
}

async function markDue($: EngineInterface, stamps: readonly string[]): Promise<void> {
  const { stateDir } = await readPlaces($)
  await Promise.all(stamps.map(name => removeFile($, `${stateDir}/${name}`)))
}

async function observe($: EngineInterface, path: string, sessionId: string): Promise<void> {
  const { stateDir } = await readPlaces($)
  // For every file: it proves that the watch delivers.
  await replaceFile($, `${stateDir}/${OBSERVED}`, String(await seconds($)), sessionId)
  await markDue($, stampsForFile(path))
}

// Exported for hooks/janitor-mods.ts, which chains them with the handlers of the other groups. Function declarations:
// the engine follows `$` past an import into nothing else. A handler that throws has not touched the result of `next`.

export async function sessionsSessionStart($: EngineInterface, options: PluginOptions, e: SharedEvent<"classic.SessionStart">, next: SharedNext<"classic.SessionStart">): SharedResult<"classic.SessionStart"> {
  const [below, ours] = await Promise.all([next(e), start($, options, e)])
  return {
    ...below,
    ...(ours.context.length > 0 ? { additionalContext: [...ours.context, ...(below.additionalContext ?? [])] } : {}),
    watchPaths: [...ours.watchPaths, ...(below.watchPaths ?? [])],
  }
}

/** After a reload of the plugins there is no session start, so a prompt leaves the stamp as well. */
export async function sessionsUserPromptSubmit($: EngineInterface, e: SharedEvent<"classic.UserPromptSubmit">, next: SharedNext<"classic.UserPromptSubmit">): SharedResult<"classic.UserPromptSubmit"> {
  const stamp = async (): Promise<void> => stampAlive($, await readPlaces($), e.session_id, await seconds($))
  const [below] = await Promise.all([next(e), stamp()])
  return below
}

export async function sessionsSessionEnd($: EngineInterface, e: SharedEvent<"classic.SessionEnd">, next: SharedNext<"classic.SessionEnd">): SharedResult<"classic.SessionEnd"> {
  const [below] = await Promise.all([next(e), end($, e.session_id)])
  return below
}

export async function sessionsConfigChange($: EngineInterface, e: SharedEvent<"classic.ConfigChange">, next: SharedNext<"classic.ConfigChange">): SharedResult<"classic.ConfigChange"> {
  const [below] = await Promise.all([next(e), markDue($, stampsForSettings())])
  return below
}

export async function sessionsFileChanged($: EngineInterface, e: SharedEvent<"classic.FileChanged">, next: SharedNext<"classic.FileChanged">): SharedResult<"classic.FileChanged"> {
  const [below] = await Promise.all([next(e), observe($, e.file_path, e.session_id)])
  return below
}

export const register: Register = (on, options) => {
  on("classic.SessionStart", ($, e, next) => sessionsSessionStart($, options, e, next))
  on("classic.UserPromptSubmit", sessionsUserPromptSubmit)
  on("classic.SessionEnd", sessionsSessionEnd)
  on("classic.ConfigChange", sessionsConfigChange)
  on("classic.FileChanged", sessionsFileChanged)
}
