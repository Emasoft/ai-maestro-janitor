import type { EngineInterface, EventName, EventResult, Hook, PluginOptions, Register } from "claude-code"

import {
  agentsReason, allowedNewFiles, blockedReason, committer, gitDirOf, parseStore, pausedReason, planCommit, REQUEST, requestText,
  settingsOf, shellNeedles, skipLine, writersReason, writerTasks,
} from "./auto-commit"
import { INVITE, invitesRecall, isExcludedDir, isNotePath, projectSlug } from "./autorecall"
import { AUTH_FAILED_NAME, AUTO_COMMIT, GATE, LEDGER, MACHINE_TYPED_DIR, METER, PENDING, RATE_LIMITED_FLAG, RATE_LIMITED_SINCE_FILE } from "./data"
import {
  appendLine, exists, fileMark, findProgram, gitRead, isFile, isRealFolder, kindOf, listDir, logTo, readTail, readText, realPath, removeFile,
  startDetached, update, writeWhole,
} from "./io"
import { controlDir, globalStateDir, inFolder, killSwitches, placeOf, upwards, type Place, type StateEnv } from "./paths"
import { parseManifest, startedAgent, withAgent, withoutAgent, type Agent } from "./pending-agents"
import {
  declaresRepoOwner, gateInstruction, hasIgnoreGap, isKnownLauncher, isManagedHook, isThrottled, probeInput, skipsGateCheck,
  STAMP_NAME, stampOf, watchedFiles, type GateStatus,
} from "./precommit-gate"
import {
  bornFromClear, freshHandoff, isMachinePrompt, judgeCrumbs, needsTitle, parseCrumb, presencePaneKey, presenceRecord, sessionName,
  spentLine, titleNeedsClearProof, TRANSCRIPT_HEAD_BYTES, transcriptPaneKey, verbsAskedFor, type Crumb, type PaneEnv,
} from "./presence"
import {
  authFailedMarker, billingFinding, capturedLine, eventLine, failureOf, harnessAgent, isLoginFailure, loginLine, rotatorRoots, snapshotLine,
} from "./stop-failure"
import { fireKind, holdsAnswer, kindLine, parseLog, rollingSum, tailEntries, turnUsage, usageLine } from "./token-meter"
import { parseObject, pyJson, pyStrip, sha256, truthy } from "./text"
import {
  COUNTER_NAME, frontmatterNumber, INTERNAL_ERROR, memoryBody, memoryFile, memoryFileName, nextNumber, notFound, NOTHING_TO_SAVE,
  parseCounter, parseHit, previousUserMessage, resultsText, SAVE_FAILED, saved, screenChunks, searchDone, SEARCH_UNAVAILABLE,
  SEARCH_USAGE, SHARE_USAGE, shared, userMemCommand, type Hit, type UserMemCommand,
} from "./user-mem"

// The prompt, turn-end and subagent group of the janitor mod (TRDD-HYHUEHDK). It replaces nine Python hooks; every
// rule is in the logic file named after its hook, the file calls are in io.ts, and this file joins them.
//
//   classic.UserPromptSubmit   the private user-memory commands, presence and consent, recall invite, pre-commit gate
//   classic.Stop               token meter, pane mapping, login marker cleared, turn-end commit gate
//   classic.StopFailure        the resume flag, the typed record, the hand-over to the daemon
//   classic.SubagentStart/Stop the manifest of background agents
//
// Every step is on its own: one that throws is reported in the debug log and the event goes on. The one exception
// is a user-memory command, which is blocked when its step fails: its text must not reach Claude.

type Event<N extends EventName> = Parameters<Hook<N>>[1]
type Result<N extends EventName> = Promise<EventResult<N>>
type Next<N extends EventName> = (e: Event<N>) => Result<N>

const errorText = (err: unknown): string => (err instanceof Error ? err.message : String(err))

function report($: EngineInterface, step: string, err: unknown): void {
  try {
    $.ui.log(`turns: ${step} failed, the event went on without it: ${errorText(err)}`, { to: "debug" })
  } catch {
    // A failed log line must not cost the event either.
  }
}

/** `work`, or `fallback` when it threw. */
async function guarded<T>(work: Promise<T>, fallback: T, onError: (err: unknown) => void): Promise<T> {
  try {
    return await work
  } catch (err) {
    onError(err)
    return fallback
  }
}

/** What Claude Code gives the command hooks of this plugin; empty where it cannot make the plugin data folder. */
async function hookEnv($: EngineInterface): Promise<Record<string, string>> {
  try {
    return await $.process.hookEnv()
  } catch {
    return {}
  }
}

async function placeFor($: EngineInterface, e: { cwd: string; session_id: string }): Promise<Place> {
  const project = pyStrip((await hookEnv($))["CLAUDE_PROJECT_DIR"] ?? "") || e.cwd
  const home = await $.env.get("HOME")
  if (home === undefined || home === "") throw new Error("HOME is not set")
  return placeOf(project, home, e.session_id, await $.clock.now())
}

async function log($: EngineInterface, at: Place, name: string, message: string): Promise<void> {
  await guarded(logTo($, `${at.logs}/${name}.log`, at.session, message), undefined, err => report($, `${name}.log`, err))
}

async function stateEnv($: EngineInterface): Promise<StateEnv> {
  return {
    controlDir: await $.env.get("JANITOR_CONTROL_DIR"),
    globalStateDir: await $.env.get("JANITOR_GLOBAL_STATE_DIR"),
    xdgStateHome: await $.env.get("XDG_STATE_HOME"),
  }
}

async function paneEnv($: EngineInterface): Promise<PaneEnv> {
  return {
    TMUX_PANE: await $.env.get("TMUX_PANE"),
    ITERM_SESSION_ID: await $.env.get("ITERM_SESSION_ID"),
    KITTY_WINDOW_ID: await $.env.get("KITTY_WINDOW_ID"),
    WEZTERM_PANE: await $.env.get("WEZTERM_PANE"),
  }
}

// ================================================================ UserPromptSubmit

/** Names a session born from /clear, which Claude Code would call "/clear clear" (issue #357). */
async function sessionTitle($: EngineInterface, at: Place, title: string | undefined, transcript: string): Promise<string | null> {
  if (!needsTitle(title)) return null
  if (titleNeedsClearProof(title)) {
    // A new session names itself after its first prompt: only the one that began with /clear is ours to name.
    const start = transcript === "" ? null : await $.fs.read(transcript, { offset: 0, length: TRANSCRIPT_HEAD_BYTES }).catch(() => null)
    if (start === null || !bornFromClear(start)) return null
  }
  const handoff = freshHandoff(await listDir($, at.state), at.now * 1000)
  try {
    return sessionName(at.project, handoff === null ? null : await $.fs.read(`${at.state}/${handoff}`))
  } catch (err) {
    await log($, at, "prompt-submit", `session title failed: ${errorText(err)}`)
    return null
  }
}

/** True when the janitor typed this line itself: it spends the crumb the typer left (TRDD-9ORKPQCX). */
async function spendTypedCrumb($: EngineInterface, at: Place, prompt: string): Promise<boolean> {
  const folder = `${at.state}/${MACHINE_TYPED_DIR}`
  const crumbs: Crumb[] = []
  for (const { name } of await listDir($, folder)) {
    const content = name.endsWith(".json") ? await readText($, `${folder}/${name}`) : null
    const crumb = content === null ? null : parseCrumb(`${folder}/${name}`, content)
    if (crumb !== null) crumbs.push(crumb)
  }
  const verdict = judgeCrumbs(prompt, crumbs, at.now)
  for (const crumb of verdict.expired) await removeFile($, crumb.path)
  if (verdict.probe !== null) await log($, at, "prompt-submit", verdict.probe)
  if (verdict.spend === null || !(await removeFile($, verdict.spend.path))) return false
  await log($, at, "prompt-submit", spentLine(verdict.spend, at.now))
  return true
}

/** A prompt a person wrote: stamps that they are here, and the janitor verbs their own words ask for. */
async function presence($: EngineInterface, at: Place, prompt: string): Promise<void> {
  if (pyStrip(prompt) === "" || isMachinePrompt(prompt)) return
  if (await spendTypedCrumb($, at, prompt)) return
  const folder = `${at.home}/.aimaestro/state`
  const pane = presencePaneKey(await paneEnv($))
  const files = [`${folder}/user-presence.json`, ...(pane === null ? [] : [`${folder}/user-presence-panes/${pane}.json`])]
  for (const file of files) await guarded(writeWhole($, file, presenceRecord(at.now)), undefined, err => report($, "presence", err))
  for (const verb of verbsAskedFor(prompt)) await writeWhole($, `${at.state}/user-intent-${verb}.ts`, String(at.now))
}

/** Tells the fleet actuator which transcript belongs to this terminal pane (TRDD-ECHOKVZC). */
async function publishPane($: EngineInterface, at: Place, transcript: string): Promise<void> {
  const pane = transcript === "" ? null : transcriptPaneKey(await paneEnv($))
  if (pane === null) return
  const file = `${await realPath($, at.project)}/.janitor/state/pane-transcript.${pane}.txt`
  const content = await realPath($, transcript)
  // Written only when it changed: the state folder is watched.
  if (pyStrip((await readText($, file)) ?? "") !== content) await writeWhole($, file, `${content}\n`)
}

type MemoryAnswer = { block: string } | { context: string }

/** Saves a text under the next free number. */
async function saveMemory($: EngineInterface, folder: string, text: string): Promise<number> {
  const counter = `${folder}/${COUNTER_NAME}`
  for (let i = 0; i < 20; i++) {
    const version = await $.fs.stat(counter).then(stat => stat.version ?? 0, () => 0)
    const number = nextNumber(parseCounter(await readText($, counter)), (await listDir($, folder)).map(entry => entry.name))
    // Two sessions that save at once: one of them loses the counter and takes the next number.
    if (!(await $.fs.write(counter, String(number), { ifVersion: version })).isSet) continue
    // Created, never replaced: whatever happens to the counter, a memory is not overwritten.
    if ((await $.fs.write(`${folder}/${memoryFileName(number)}`, memoryFile(number, text), { ifVersion: 0 })).isSet) return number
  }
  throw new Error("no free number")
}

async function findMemgrep($: EngineInterface, home: string): Promise<string | null> {
  const named = await $.env.get("MEMGREP_BIN")
  return named && (await exists($, named)) ? named : findProgram($, "memgrep", home)
}

async function searchMemories($: EngineInterface, memgrep: string, folder: string, query: string): Promise<Hit[]> {
  if ((await kindOf($, folder)) !== "dir") return []
  // The query goes in on stdin, never on the command line, which every process of the machine can list.
  const rows = await $.process.run([memgrep, "find", "-", folder, "--use-index", "--top", "50"], { stdin: query, timeoutMs: 5_000 })
    .then(result => result.stdout, () => "")
  const hits: Hit[] = []
  for (const row of rows.split("\n")) {
    const hit = parseHit(row)
    if (hit === null) continue
    // The locator of a memory is its bare number in today's memgrep, and its path in older ones.
    const number = frontmatterNumber((await readText($, hit.path)) ?? "") ?? Number(/(?:^|\/)(\d+)(?:\.[^./]*)?$/.exec(hit.path)?.[1] ?? NaN)
    if (!Number.isNaN(number)) hits.push({ number, summary: hit.summary })
  }
  return hits
}

async function userMemory($: EngineInterface, at: Place, { command, args }: UserMemCommand, transcript: string): Promise<MemoryAnswer> {
  const folder = `${at.home}/.claude/projects/${projectSlug(at.project)}/memory/user-mem`
  if (command === "add") {
    const tail = args !== "" || transcript === "" ? null : await readTail($, transcript, METER.tailBytes)
    const text = args !== "" ? args : tail === null ? null : previousUserMessage(tailEntries(tail.text, tail.cut))
    if (text === null) return { block: NOTHING_TO_SAVE }
    const number = await guarded<number | null>(saveMemory($, folder, text), null, err => report($, "user memory save", err))
    return { block: number === null ? SAVE_FAILED : saved(number, text) }
  }
  if (command === "search") {
    if (args === "") return { block: SEARCH_USAGE }
    const memgrep = await findMemgrep($, at.home)
    if (memgrep === null) return { block: SEARCH_UNAVAILABLE }
    const hits = await searchMemories($, memgrep, folder, args)
    // On the screen only. A block reason stays in the transcript file, which agents can read; this does not.
    for (const chunk of screenChunks(resultsText(hits, args))) $.ui.log(chunk)
    return { block: searchDone(hits.length) }
  }
  if (!/^\d+$/.test(args)) return { block: SHARE_USAGE }
  const number = args.replace(/^0+(?=\d)/, "")
  const file = await readText($, `${folder}/${number.padStart(6, "0")}.md`)
  return file === null ? { block: notFound(number) } : { context: shared(number, memoryBody(file)) }
}

/** True as soon as one note is found below the folder; the private store and links out of the folder do not count. */
async function hasNote($: EngineInterface, root: string, folder: string, isDeep: boolean): Promise<boolean> {
  const folders: string[] = []
  for (const entry of await listDir($, folder)) {
    const path = `${folder}/${entry.name}`
    if (entry.isLink) {
      const isOutside = isDeep && !`${await realPath($, path)}/`.startsWith(`${await realPath($, root)}/`)
      if (isNotePath(path) && !isOutside && (await isFile($, path))) return true
    } else if (entry.kind === "file" && isNotePath(path)) return true
    else if (entry.kind === "dir" && isDeep && !isExcludedDir(entry.name)) folders.push(path)
  }
  for (const inner of folders) if (await hasNote($, root, inner, true)) return true
  return false
}

/** The folder that holds `.git`, the folder itself first, or null outside a repository. */
async function repoRoot($: EngineInterface, folder: string): Promise<string | null> {
  for (const candidate of upwards(folder)) if (await exists($, inFolder(candidate, ".git"))) return candidate
  return null
}

async function recallInvite($: EngineInterface, at: Place, prompt: string, options: PluginOptions): Promise<string | null> {
  if (!invitesRecall(prompt)) return null
  // A switch is off when either place says so: the plugin option, or the variable the janitor writes into settings.
  const isOn = truthy(options["memory_autorecall"], true) && truthy(await $.env.get("CLAUDE_PLUGIN_OPTION_MEMORY_AUTORECALL"), true)
    && truthy(options["memory_recall_invite"], true) && truthy(await $.env.get("CLAUDE_PLUGIN_OPTION_MEMORY_RECALL_INVITE"), true)
  if (!isOn || (await findMemgrep($, at.home)) === null) return null
  const local = `${at.home}/.claude/projects/${projectSlug(at.project)}/memory`
  if (await hasNote($, local, local, false)) return INVITE
  if (await hasNote($, `${at.data}/memory`, `${at.data}/memory`, true)) return INVITE
  const repo = await repoRoot($, at.project)
  const team = repo === null ? null : inFolder(repo, ".claude/project/memory")
  return team !== null && (await hasNote($, team, team, true)) ? INVITE : null
}

/** Which of the files are executable; one small shell for all, because $.fs.stat does not say. */
async function executables($: EngineInterface, files: readonly string[]): Promise<Set<string>> {
  const script = 'for f in "$@"; do if [ -f "$f" ] && [ ! -L "$f" ] && [ -x "$f" ]; then echo 1; else echo 0; fi; done'
  const { stdout } = await $.process.run(["/bin/sh", "-c", script, "sh", ...files], { timeoutMs: 5_000 })
  const answers = stdout.split("\n")
  return new Set(files.filter((_, i) => answers[i] === "1"))
}

async function gateStatus($: EngineInterface, at: Place, git: string, repo: string, hooks: string): Promise<GateStatus> {
  const hook = `${hooks}/${GATE.hook}`
  const launcher = `${hooks}/${GATE.launcherName}`
  const text = (await isFile($, hook)) ? await readText($, hook) : null
  if (text !== null) {
    const pluginData = (await hookEnv($))["CLAUDE_PLUGIN_DATA"]
    const stub = [at.data, ...(pluginData === undefined ? [] : [pluginData])].map(folder => `${folder}/${GATE.stubName}`).find(path => isManagedHook(text, path))
    const isWired = declaresRepoOwner(text) && isKnownLauncher((await readText($, launcher)) ?? "") && (await isFile($, `${repo}/${GATE.engineRel}`))
    if (stub !== undefined || isWired) {
      const runnable = await executables($, [hook, launcher, ...(stub === undefined ? [] : [stub])])
      if (runnable.has(hook) && ((stub !== undefined && runnable.has(stub)) || (isWired && runnable.has(launcher)))) return "present"
    }
  }
  if ((await kindOf($, hooks)) !== "dir") return "missing"
  // Asked from inside the folder, and the work tree first: inside .git, `ls-files .` lists the whole index.
  const inside = await gitRead($, git, ["-C", hooks, "rev-parse", "--is-inside-work-tree"])
  if (inside === null || inside.trim() !== "true") return "missing"
  return ((await gitRead($, git, ["-C", hooks, "ls-files", "--", "."])) ?? "").trim() === "" ? "missing" : "tracked"
}

async function precommitGate($: EngineInterface, at: Place, prompt: string): Promise<string | null> {
  if (skipsGateCheck(prompt)) return null
  const stampFile = `${at.state}/${STAMP_NAME}`
  const stamp = parseObject(await readText($, stampFile)) ?? {}
  const watched = watchedFiles(stamp)
  const marks = watched === null ? null : { hook: await fileMark($, watched.hook), ignore: await fileMark($, watched.ignore) }
  if (isThrottled(stamp, at.now, marks)) return null
  // Once in ten minutes per project. A folder with no .git above it costs no process.
  if ((await repoRoot($, at.project)) === null) return null
  const git = await findProgram($, "git", at.home)
  if (git === null) return null
  const answer = await gitRead($, git, ["-C", at.project, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-path", "hooks"])
  const [repo, hooks, ...more] = (answer ?? "").replace(/\n$/, "").split("\n")
  if (repo === undefined || repo === "" || hooks === undefined || more.length > 0) return null
  for (const flag of killSwitches(await stateEnv($), at)) if (await isFile($, flag)) return null

  const status = await gateStatus($, at, git, repo, hooks)
  // An answer git did not give is unknown, and unknown orders nothing.
  const verdicts = await gitRead($, git, ["-C", repo, "check-ignore", "-v", "-n", "-z", "--no-index", "--stdin"], { stdin: probeInput(), okCodes: [0, 1] })
  const ignoreGap = verdicts !== null && hasIgnoreGap(verdicts)
  const hook = `${hooks}/${GATE.hook}`
  const ignore = `${repo}/.gitignore`
  const hookMark = await fileMark($, hook)
  // Stamped before the order goes out: without a stamp every prompt would repeat it, so a failed write says nothing.
  await writeWhole($, stampFile, pyJson(stampOf({ now: at.now, status, ignoreGap, hook, hookMark, ignore, ignoreMark: await fileMark($, ignore) })))
  if (status === "present" && !ignoreGap) return null
  return gateInstruction({ repo, root: $.plugin.root, status, ignoreGap, hook, hooksDir: hooks, hookExists: hookMark !== null })
}

/** The prompt text; empty for an event without one, which the types rule out and the Python hooks tolerated. */
const promptOf = (e: Event<"classic.UserPromptSubmit">): string => (typeof e.prompt === "string" ? e.prompt : "")

/**
 * classic.UserPromptSubmit. A private command is answered before anything below sees the prompt, and
 * suppressOriginalPrompt keeps its text off the screen and out of the transcript file: a plain block repeats the
 * prompt there as "Original prompt: ..." (measured 2026-12-23).
 */
export async function turnsUserPromptSubmit($: EngineInterface, e: Event<"classic.UserPromptSubmit">, next: Next<"classic.UserPromptSubmit">, options: PluginOptions): Result<"classic.UserPromptSubmit"> {
  const prompt = promptOf(e)
  const command = userMemCommand(prompt)
  const at = await guarded<Place | null>(placeFor($, e), null, err => report($, "UserPromptSubmit", err))
  if (at === null) return command === null ? next(e) : { block: INTERNAL_ERROR, suppressOriginalPrompt: true }

  const memory = command === null ? null : await guarded<MemoryAnswer>(userMemory($, at, command, e.transcript_path), { block: INTERNAL_ERROR }, err => report($, "user memory", err))
  const own = Promise.all([
    guarded(sessionTitle($, at, e.session_title, e.transcript_path), null, err => report($, "session title", err)),
    guarded(presence($, at, prompt), undefined, err => report($, "presence", err)),
    guarded(publishPane($, at, e.transcript_path), undefined, err => report($, "pane mapping", err)),
  ])
  if (memory !== null && "block" in memory) {
    const [title] = await own
    return { block: memory.block, suppressOriginalPrompt: true, ...(title === null ? {} : { sessionTitle: title }) }
  }
  const [below, [title], invite, gate] = await Promise.all([
    next(e),
    own,
    guarded(recallInvite($, at, prompt, options), null, err => report($, "recall invite", err)),
    guarded(precommitGate($, at, prompt), null, err => report($, "pre-commit gate", err)),
  ])
  const added = [memory?.context, invite, gate].filter(text => typeof text === "string")
  if (added.length === 0 && title === null) return below
  return {
    ...below,
    ...(added.length === 0 ? {} : { additionalContext: [...(below.additionalContext ?? []), ...added] }),
    ...(title === null ? {} : { sessionTitle: title }),
  }
}

/** For `.catch`: a private command stays blocked when the handler itself failed or ran out of time. */
export function turnsUserPromptSubmitFailed(e: Event<"classic.UserPromptSubmit">, next: Next<"classic.UserPromptSubmit">): Result<"classic.UserPromptSubmit"> {
  return userMemCommand(promptOf(e)) === null ? next(e) : Promise.resolve({ block: INTERNAL_ERROR, suppressOriginalPrompt: true })
}

// ================================================================ Stop

const ANSWER_TRIES = 10
const ANSWER_WAIT_MS = 100

/** Adds the tokens of the finished turn to token-meter.jsonl. */
async function meterTurn($: EngineInterface, at: Place, e: Event<"classic.Stop">): Promise<void> {
  if (e.transcript_path === "") return
  for (let i = 0; ; i++) {
    const tail = await readTail($, e.transcript_path, METER.tailBytes)
    if (tail === null) return
    const entries = tailEntries(tail.text, tail.cut)
    if (!holdsAnswer(entries, e.last_assistant_message) && i < ANSWER_TRIES) {
      await $.clock.sleep(ANSWER_WAIT_MS)
      continue
    }
    const usage = turnUsage(entries)
    if (usage === null) return
    await appendLine($, `${at.state}/token-meter.jsonl`, usageLine(usage, at.now), { keepLines: METER.keepLines, overBytes: METER.maxBytes })
    const kind = usage.heartbeat ? fireKind(entries) : null
    if (kind !== null) await appendLine($, `${at.state}/token-meter-kind.jsonl`, kindLine(at.now, kind))
    return
  }
}

async function rotatorRoot($: EngineInterface, at: Place): Promise<string> {
  const { canonical, legacy } = rotatorRoots({ home: at.home, pluginData: (await hookEnv($))["CLAUDE_PLUGIN_DATA"] })
  return !(await isFile($, `${canonical}/state.json`)) && (await isFile($, `${legacy}/state.json`)) ? legacy : canonical
}

/** A turn that ended well proves the login works: the marker of a dead one goes. */
async function clearLoginMarker($: EngineInterface, at: Place): Promise<void> {
  const marker = `${await rotatorRoot($, at)}/${AUTH_FAILED_NAME}`
  if ((await exists($, marker)) && !(await removeFile($, marker))) await log($, at, "token-meter", "auth-failed marker not cleared")
}

/** Every *.jsonl below the folder that changed since then, by path. */
async function transcriptsSince($: EngineInterface, folder: string, sinceMs: number): Promise<string[]> {
  const files: string[] = []
  for (const entry of await listDir($, folder)) {
    if (entry.kind === "dir") files.push(...(await transcriptsSince($, `${folder}/${entry.name}`, sinceMs)))
    else if (entry.kind === "file" && entry.name.endsWith(".jsonl") && entry.mtimeMs >= sinceMs) files.push(`${folder}/${entry.name}`)
  }
  return files.sort()
}

const READ_STEP = 2 * 1024 * 1024

/** True when one of the texts stands in the file, read piece by piece; the pieces overlap by the longest text. */
async function fileHolds($: EngineInterface, path: string, needles: readonly string[]): Promise<boolean> {
  const overlap = Math.max(...needles.map(needle => needle.length))
  const size = (await fileMark($, path))?.size ?? 0
  for (let offset = 0; offset < size; offset += READ_STEP - overlap) {
    const piece = await $.fs.read(path, { offset, length: READ_STEP }).catch(() => "")
    if (needles.some(needle => piece.includes(needle))) return true
  }
  return false
}

const stemOf = (path: string): string => (path.split("/").pop() ?? "").replace(/\.jsonl$/, "").slice(0, 80)

/** Subagents that wait for a shell of theirs: they go on editing when it ends (janitor#459). */
async function pausedSubagents($: EngineInterface, at: Place, e: Event<"classic.Stop">): Promise<string[]> {
  const needles = shellNeedles(e.background_tasks)
  if (needles.length === 0 || e.transcript_path === "") return []
  const files = await transcriptsSince($, `${e.transcript_path.replace(/\.[^./]*$/, "")}/subagents`, (at.now - AUTO_COMMIT.pausedSubagentMaxS) * 1000)
  const names: string[] = []
  for (const file of files) if (await fileHolds($, file, needles)) names.push(stemOf(file))
  return names
}

/** True while an agent of the manifest still writes its transcript, or waits for a tool (pending_agents.agent_is_live). */
async function isLiveAgent($: EngineInterface, at: Place, agent: Agent, windowS: number): Promise<boolean> {
  const path = agent.transcript !== "" && (await isFile($, agent.transcript)) ? agent.transcript
    : agent.agentDir === "" ? undefined : (await transcriptsSince($, agent.agentDir, 0)).find(file => file.endsWith(`/agent-${agent.agentId}.jsonl`))
  const mark = path === undefined ? null : await fileMark($, path)
  if (path === undefined || mark === null) return false
  const age = at.now - Math.floor(mark.mtimeMs / 1000)
  if (age < windowS) return true
  if (age >= (Number(await $.env.get("CLAUDE_PLUGIN_OPTION_KEEP_GOING_TOOL_WAIT_S")) || PENDING.toolWaitS)) return false
  const tail = await readTail($, path, PENDING.toolUseTailBytes)
  const last = tail === null ? undefined : tailEntries(tail.text, tail.cut).pop()
  const content = last?.type === "assistant" ? (last.message as { content?: unknown } | undefined)?.content : undefined
  return Array.isArray(content) && content.some(block => (block as { type?: unknown } | null)?.type === "tool_use")
}

/** Without a task list in the event (older builds), the manifest says who may still be writing. */
async function liveAgents($: EngineInterface, at: Place, windowS: number): Promise<string[]> {
  const names: string[] = []
  for (const agent of parseManifest(await readText($, `${at.state}/${PENDING.manifest}`), at.now)) {
    if (agent.stopped !== true && (await isLiveAgent($, at, agent, windowS))) names.push((agent.description || agent.agentId).slice(0, 80))
  }
  return names
}

async function firstBusyMarker($: EngineInterface, gitDir: string): Promise<string | null> {
  for (const marker of AUTO_COMMIT.busyMarkers) if (await exists($, `${gitDir}/${marker}`)) return marker
  return null
}

/** Leaves the commit to the daemon, by a request file. False when it cannot be relied on: the worker must be started. */
async function askDaemon($: EngineInterface, at: Place, root: string): Promise<boolean> {
  // The daemon refuses a root without a real .janitor folder, and says so in its own log only.
  if (!(await isRealFolder($, `${root}/.janitor`))) return false
  const env = await stateEnv($)
  const file = `${globalStateDir(env, at)}/${REQUEST.folder}/${(await sha256(root)).slice(0, 16)}`
  const request = `${file}.json`
  const answer = committer({
    beat: await readText($, `${controlDir(env, at)}/${REQUEST.beat}`),
    denied: await readText($, `${file}.denied`),
    waiting: await readText($, request),
  }, at.now)
  if (answer.by === "daemon") await writeWhole($, request, requestText(root, at.session, answer.since))
  else if (answer.dropRequest) await removeFile($, request)
  return answer.by === "daemon"
}

/** The outcome line of the turn-end commit gate, or null when the commit is asked for: who makes it writes its own. */
async function commitGate($: EngineInterface, at: Place, root: string, e: Event<"classic.Stop">): Promise<string | null> {
  const storeFile = `${(await $.env.get("JANITOR_AUTO_COMMIT_DIR")) || at.data}/${AUTO_COMMIT.store}`
  const store = parseStore((await exists($, storeFile)) ? ((await readText($, storeFile)) ?? "") : null)
  if (typeof store === "string") return skipLine(`settings store unreadable: ${store}`)
  const settings = settingsOf(store)
  const blocked = blockedReason(store, root, await exists($, `${root}/${AUTO_COMMIT.optOutFile}`), at.now)
  if (blocked !== null) return skipLine(blocked)
  const writers = writerTasks(e.background_tasks)
  if (writers !== null && writers.length > 0) return skipLine(writersReason(writers))
  const live = writers === null ? await liveAgents($, at, settings.agent_live_window_s) : []
  if (live.length > 0) return skipLine(agentsReason(live))
  const paused = await pausedSubagents($, at, e)
  if (paused.length > 0) return skipLine(pausedReason(paused))

  const dotGit = `${root}/.git`
  const gitDir = (await kindOf($, dotGit)) === "dir" ? dotGit : gitDirOf(root, (await readText($, dotGit)) ?? "")
  const git = await findProgram($, "git", at.home)
  const status = gitDir === null || git === null ? null : await gitRead($, git, ["--literal-pathspecs", "-C", root, "status", "--porcelain=v1", "-z", "--branch", "--untracked-files=all", "--ignore-submodules=all"])
  if (gitDir !== null && status !== null) {
    const newFileSizes: Record<string, number> = {}
    for (const path of allowedNewFiles(status, settings)) newFileSizes[path] = (await fileMark($, `${root}/${path}`))?.size ?? 0
    const plan = planCommit({
      busyMarker: await firstBusyMarker($, gitDir),
      hasIndexLock: await exists($, `${gitDir}/index.lock`),
      head: (await readText($, `${gitDir}/HEAD`)) ?? "",
      hasJournal: await exists($, `${gitDir}/${AUTO_COMMIT.journal}`),
      status,
      newFileSizes,
    }, settings)
    if (plan.kind === "log") return plan.line
  }
  // Also when git gave no answer in time: whoever commits looks again and logs what it found.
  if (await guarded(askDaemon($, at, root), false, err => report($, "commit request", err))) return null
  const uv = await findProgram($, "uv", at.home)
  if (uv === null) return skipLine("the worker could not start (uv not found)")
  const argv = [uv, "run", "--script", "--quiet", `${$.plugin.root}/scripts/auto_commit_cli.py`, "run", "--root", root, "--session", at.session]
  try {
    await startDetached($, argv, `${root}/.janitor/logs/${AUTO_COMMIT.workerLog}`, await hookEnv($))
    return null
  } catch (err) {
    return skipLine(`the worker could not start (${errorText(err)})`)
  }
}

/** The turn-end commit (TRDD-NK0MF1P1): every switch, then `git status`, then the daemon or the worker when there is work. */
async function turnEndCommit($: EngineInterface, at: Place, e: Event<"classic.Stop">): Promise<void> {
  // Inactive janitor: no data folder, or the machine-wide stop. Nothing is written then.
  if ((await kindOf($, at.data)) !== "dir") return
  for (const flag of [`${at.home}/.claude/janitor-control/kill-switch.flag`, `${at.data}/global-state/kill-switch.flag`]) if (await isFile($, flag)) return
  const found = await repoRoot($, at.project)
  const root = found === null ? null : await realPath($, found)
  // Only into a folder that is there: a stale one must not grow a .janitor tree.
  if (root === null && (await kindOf($, at.project)) !== "dir") return
  const line = root === null ? skipLine("not inside a git repository") : await commitGate($, at, root, e)
  if (line !== null) await logTo($, `${root ?? at.project}/.janitor/logs/${AUTO_COMMIT.log}`, at.session, line)
}

async function turnEnded($: EngineInterface, e: Event<"classic.Stop">): Promise<void> {
  const at = await placeFor($, e)
  await Promise.all([
    guarded(meterTurn($, at, e), undefined, err => report($, "token meter", err)),
    guarded(publishPane($, at, e.transcript_path), undefined, err => report($, "pane mapping", err)),
    guarded(clearLoginMarker($, at), undefined, err => report($, "login marker", err)),
    guarded(turnEndCommit($, at, e), undefined, err => report($, "turn-end commit", err)),
  ])
}

/** classic.Stop. Never blocks the stop and never waits for the commit. */
export async function turnsStop($: EngineInterface, e: Event<"classic.Stop">, next: Next<"classic.Stop">): Result<"classic.Stop"> {
  const [result] = await Promise.all([next(e), guarded(turnEnded($, e), undefined, err => report($, "Stop", err))])
  return result
}

// ================================================================ StopFailure

async function recordFailure($: EngineInterface, at: Place, e: Event<"classic.StopFailure">): Promise<void> {
  const failure = failureOf(e as unknown as Record<string, unknown>)
  await appendLine($, `${at.state}/stop-failure-events.jsonl`, eventLine(failure, at.now), { keepLines: METER.maxEvents })
  if (failure.type === "billing_error" && truthy(await $.env.get("CLAUDE_PLUGIN_OPTION_FINDINGS_LEDGER_ENABLED"), true)) {
    await appendLine($, `${at.state}/${LEDGER.name}`, billingFinding(at.now), { keepLines: LEDGER.keepLines, overBytes: LEDGER.maxBytes })
  }
  if (!isLoginFailure(failure.type)) return
  await log($, at, "stop-failure", loginLine(failure.type))
  try {
    const root = await rotatorRoot($, at)
    await writeWhole($, `${root}/${AUTH_FAILED_NAME}`, authFailedMarker(failure.type, at.now, await readText($, `${root}/state.json`)))
  } catch (err) {
    // Without the marker the login alarm never fires, and that must leave a trace.
    await log($, at, "stop-failure", `auth-failed marker not written: ${errorText(err)}`)
  }
}

/** The 5 h and 7 d token sums at this moment: their maximum over time shows the real limit of the window. */
async function snapshotWindows($: EngineInterface, at: Place): Promise<void> {
  const records = parseLog(await readText($, `${at.state}/token-meter.jsonl`))
  const line = snapshotLine(at.now, rollingSum(records, 5 * 3600, at.now), rollingSum(records, 7 * 86400, at.now), records.length)
  await appendLine($, `${at.state}/window-exhaustion.jsonl`, line, { keepLines: METER.maxEvents })
}

/** Asks the daemon to switch the account (daemon.task_oauth_recovery), when the owner switched the rotator on. */
async function askForRecovery($: EngineInterface, at: Place): Promise<void> {
  const folder = `${globalStateDir(await stateEnv($), at).replace(/\/[^/]+\/?$/, "")}/oauth-rotator`
  if (!(await exists($, `${folder}/opt-in.flag`))) return
  try {
    await writeWhole($, `${folder}/recovery-requested.ts`, String(at.now))
    await log($, at, "stop-failure", "rate limit: account recovery handed to the daemon (recovery-requested.ts)")
  } catch (err) {
    await log($, at, "stop-failure", `recovery marker not written (recovery-requested.ts): ${errorText(err)}`)
  }
}

/** Inside an ai-maestro agent the server resumes the session: it is told that this turn died (TRDD-PZLVT2RN). */
async function tellHarness($: EngineInterface, at: Place): Promise<void> {
  const agent = harnessAgent({
    AIMAESTRO_AGENT: await $.env.get("AIMAESTRO_AGENT"),
    THIS_IS_AIMAESTRO: await $.env.get("THIS_IS_AIMAESTRO"),
    AMP_AGENT_ID: await $.env.get("AMP_AGENT_ID"),
    AID_AUTH: await $.env.get("AID_AUTH"),
  })
  if (agent === null) return
  const named = await $.env.get("JANITOR_AIMAESTRO_CONTINUITY_CLI")
  const cli = named ? ((await isFile($, named)) ? named : null) : await findProgram($, "aimaestro-continuity.sh", at.home)
  if (cli === null) return
  await startDetached($, [cli, "ensure-resume", agent], "/dev/null", {})
  await log($, at, "stop-failure", `harness: fired detached ensure-resume for agent ${agent}`)
}

async function turnFailed($: EngineInterface, e: Event<"classic.StopFailure">): Promise<void> {
  const at = await placeFor($, e)
  // First and for every error: without this flag the session is not resumed when the limit is over.
  await writeWhole($, `${at.state}/${RATE_LIMITED_FLAG}`, "")
  await writeWhole($, `${at.state}/${RATE_LIMITED_SINCE_FILE}`, String(at.now))
  await log($, at, "stop-failure", capturedLine(failureOf(e as unknown as Record<string, unknown>)))
  await guarded(recordFailure($, at, e), undefined, err => report($, "failure record", err))
  await guarded(snapshotWindows($, at), undefined, err => report($, "window snapshot", err))
  await guarded(askForRecovery($, at), undefined, err => report($, "account recovery", err))
  await guarded(tellHarness($, at), undefined, err => report($, "harness resume", err))
}

/** classic.StopFailure. The account switch itself is the daemon's: it runs Python and must outlive the session. */
export async function turnsStopFailure($: EngineInterface, e: Event<"classic.StopFailure">, next: Next<"classic.StopFailure">): Result<"classic.StopFailure"> {
  const [result] = await Promise.all([next(e), guarded(turnFailed($, e), undefined, err => report($, "StopFailure", err))])
  return result
}

// ================================================================ subagents

async function changeManifest($: EngineInterface, e: { cwd: string; session_id: string }, edit: (current: string | null, now: number) => string | null): Promise<void> {
  const at = await placeFor($, e)
  await update($, `${at.state}/${PENDING.manifest}`, current => edit(current, at.now))
}

/** classic.SubagentStart: remembers the agent, so a session that a limit killed can resume it. */
export async function turnsSubagentStart($: EngineInterface, e: Event<"classic.SubagentStart">, next: Next<"classic.SubagentStart">): Result<"classic.SubagentStart"> {
  const agent = startedAgent(e)
  const work = agent === null ? Promise.resolve() : changeManifest($, e, (current, now) => withAgent(current, agent, now))
  const [result] = await Promise.all([next(e), guarded(work, undefined, err => report($, "SubagentStart", err))])
  return result
}

/** classic.SubagentStop: the agent is done and leaves the manifest. */
export async function turnsSubagentStop($: EngineInterface, e: Event<"classic.SubagentStop">, next: Next<"classic.SubagentStop">): Result<"classic.SubagentStop"> {
  const work = changeManifest($, e, (current, now) => withoutAgent(current, e.agent_id, now))
  const [result] = await Promise.all([next(e), guarded(work, undefined, err => report($, "SubagentStop", err))])
  return result
}

/** The group on its own, for its tests and a scratch plugin; hooks/janitor-mods.ts names the handlers itself. */
export const register: Register = (on, options) => {
  on("classic.UserPromptSubmit", ($, e, next) => turnsUserPromptSubmit($, e, next, options)).catch(($, e, next) => turnsUserPromptSubmitFailed(e, next))
  on("classic.Stop", turnsStop).catch(($, e, next) => next(e))
  on("classic.StopFailure", turnsStopFailure).catch(($, e, next) => next(e))
  on("classic.SubagentStart", turnsSubagentStart).catch(($, e, next) => next(e))
  on("classic.SubagentStop", turnsSubagentStop).catch(($, e, next) => next(e))
}
