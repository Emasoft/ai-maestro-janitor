import type { EngineInterface, EventName, EventResult, Hook, Register } from "claude-code"

import {
  afterError,
  afterOwnerInput,
  decide,
  firstLine,
  freshHistory,
  GRACE_MS,
  isPersonOrigin,
  killSwitchPaths,
  ledgerContent,
  ledgerPath,
  mainStatus,
  NOTIFY_TITLE,
  parseSnapshot,
  sha256Hex,
  snapshotArgv,
  SNAPSHOT_TIMEOUT_MS,
  STALE_IN_FLIGHT_MS,
  TICK_MS,
  uvCandidates,
  validSessionId,
  vetoStatus,
  type Decided,
  type Gate,
  type History,
  type Snapshot,
  type SnapshotError,
  type Status,
  type Veto,
} from "./logic"

// Janitor idle nudge (TRDD-GOLIQHY3): when the main agent of an interactive session sits idle, whether or not
// the person is there or background agents run, and the board still holds agent-actionable cards or open issues, type a "continue" prompt
// as the person, from a timer, independent of the heartbeat cron. Every decision is in logic.ts.
//
// Observe: session.start (interactive or not, arm the timers), turn.start and
// turn.complete of the main loop (the end starts the grace wait, a start cancels it), session.state (waiting on the
// person cancels it, idle is the fallback for a missed end), session.stop (the veto), prompt.submit (a prompt from
// the person lifts the veto). Do: $.clock.after and $.clock.every (grace wait, safety tick),
// $.session.info and $.prompt.read (recheck idle, and that nobody typed in the last 20 s, right before acting),
// $.process.run (the board CLI), $.fs (kill switch flags, uv, the presence ledger),
// $.prompt.submit (the nudge), $.ui.status and $.ui.notify (what the person sees).
//
// The submit is never awaited inside a hook: it waits for idle and resolves as the turn starts,
// so a hook the turn waits on would hang. It runs from a timer callback only.

type Timer = ReturnType<EngineInterface["clock"]["after"]>

type ModState = {
  interactive: boolean
  sessionId: string | null
  history: History
  veto: Veto | null
  status: Status | null
  idleSince: number | null
  /** Epoch ms the running turn was first seen; null while idle. */
  busySince: number | null
  /** Length of the last turn that ended; it decides whether the agent did real work. */
  lastTurnMs: number
  /** The running turn of the main loop, from turn.start to turn.complete; null while none runs. */
  turnId: string | null
  /** The last text seen in the prompt box, and when a check first saw it (epoch ms). */
  draft: { text: string; since: number }
  /** The one pending check: a grace wait or a retry. */
  pending: Timer | null
  tick: Timer | null
  /** The running check, claimed before its first await; since is its start (epoch ms) once read. */
  inFlight: { since: number | null } | null
  shownStatus: string | null
  uv: string | null
}

// Module state: a reload reruns register, so it starts fresh and session.start arms it again.
const mod: ModState = {
  interactive: false,
  sessionId: null,
  history: freshHistory(),
  veto: null,
  status: null,
  idleSince: null,
  busySince: null,
  lastTurnMs: 0,
  turnId: null,
  draft: { text: "", since: 0 },
  pending: null,
  tick: null,
  inFlight: null,
  shownStatus: null,
  uv: null,
}

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

function setStatus($: EngineInterface, text: string | null | undefined): void {
  if (text === undefined || text === mod.shownStatus) return
  mod.shownStatus = text
  $.ui.status(text === null ? undefined : text)
}

// The two ends of a turn. A start the events missed is timed from when a check saw it, so the turn reads
// shorter than it was. An end the events missed has no known time: that turn counts as length 0, or a check
// that came late would make a short reply look like work.
function noteBusy(now: number): void {
  if (mod.busySince === null) mod.busySince = now
}

function noteIdle(now: number, endSeen: boolean): void {
  // Already idle: a second note of the same idle must not wipe the length of the turn that led to it.
  if (mod.busySince === null && mod.idleSince !== null) return
  mod.lastTurnMs = !endSeen || mod.busySince === null ? 0 : Math.max(now - mod.busySince, 0)
  mod.busySince = null
  mod.idleSince = now
}

function cancelPending(): void {
  mod.pending?.cancel()
  mod.pending = null
}

function scheduleAt($: EngineInterface, at: number, now: number): void {
  cancelPending()
  mod.pending = $.clock.after(Math.max(at - now, 1_000), () => {
    mod.pending = null
    check($).catch(() => undefined)
  })
}

// /clear, /resume and /branch give the session a new id without a new session.start, so the id
// is read again on every check and a new id starts a new record (as hooks/liveness does).
async function currentSession($: EngineInterface): Promise<string> {
  const id = await $.session.id()
  if (mod.sessionId !== id) {
    mod.sessionId = id
    mod.history = freshHistory()
    mod.lastTurnMs = 0
  }
  return id
}

async function killSwitchSet($: EngineInterface): Promise<boolean> {
  const paths = killSwitchPaths({
    home: await $.env.get("HOME"),
    controlDir: await $.env.get("JANITOR_CONTROL_DIR"),
    globalStateDir: await $.env.get("JANITOR_GLOBAL_STATE_DIR"),
    xdgStateHome: await $.env.get("XDG_STATE_HOME"),
  })
  for (const flag of paths) {
    try {
      if (await $.fs.exists(flag)) return true
    } catch {
      // Unreadable reads as absent, as global_state._flag_present_dual does.
    }
  }
  return false
}

// Read fresh right before each decision: the session may have gone busy, or the person may have
// started typing, while the board CLI ran.
async function readGate($: EngineInterface, now: number): Promise<Gate> {
  const info = await $.session.info()
  const session = info.state?.status ?? mod.status
  // The engine says idle: no turn runs, whatever the turn events said.
  if (session === "idle") mod.turnId = null
  const status = mainStatus(session, mod.turnId !== null)
  if (status !== "idle") {
    mod.idleSince = null
    noteBusy(now)
  } else if (mod.idleSince === null) noteIdle(now, false)
  mod.status = status
  const box = await $.prompt.read()
  if (box.text !== mod.draft.text) mod.draft = { text: box.text, since: now }
  return { interactive: mod.interactive, killSwitch: await killSwitchSet($), veto: mod.veto, status, idleSince: mod.idleSince, lastTurnMs: mod.lastTurnMs, draft: box.text, draftSince: mod.draft.since }
}

async function resolveUv($: EngineInterface): Promise<string | null> {
  if (mod.uv !== null) return mod.uv
  for (const candidate of uvCandidates(await $.env.get("HOME"))) {
    try {
      if (await $.fs.exists(candidate)) {
        mod.uv = candidate
        return candidate
      }
    } catch {
      // Not readable: try the next place.
    }
  }
  return null
}

// Never throws: every failure comes back as an error, which decide turns into a backoff. Runs
// only from a timer callback, never inside a hook: the first call after the CLI cache expiry
// asks gh live and can take up to 15 s.
async function fetchSnapshot($: EngineInterface, sessionId: string): Promise<Snapshot | SnapshotError> {
  if (!validSessionId(sessionId)) return { error: "unexpected session id" }
  const uv = await resolveUv($)
  if (uv === null) return { error: "uv not found" }
  try {
    // The environment a janitor command hook gets (CLAUDE_PROJECT_DIR, CLAUDE_PLUGIN_ROOT, ...),
    // so the CLI resolves its state dir as the Python hooks do.
    const env = await $.process.hookEnv()
    const root = await $.session.root()
    const result = await $.process.run(snapshotArgv(uv, $.plugin.root, sessionId, root), { cwd: root, env, timeoutMs: SNAPSHOT_TIMEOUT_MS })
    if (result.exitCode !== 0) return { error: `board CLI exit ${result.exitCode}: ${firstLine(result.stderr)}` }
    return parseSnapshot(result.stdout)
  } catch (err) {
    return { error: errorText(err) }
  }
}

// The presence ledger: scripts/hooks/on-prompt-submit.py skips the user-presence stamp for a
// prompt whose sha256 it finds here, so a nudge never reads as the owner typing (TRDD-GOLIQHY3:
// a presence stamp mutes the heartbeat nudge for 600 s). Written before the submit, never after.
async function writeLedger($: EngineInterface, text: string, sessionId: string, now: number): Promise<void> {
  const path = ledgerPath(await $.session.root())
  let existing = ""
  try {
    if (await $.fs.exists(path)) existing = await $.fs.read(path)
  } catch {
    existing = ""
  }
  await $.fs.write(path, ledgerContent(existing, { sha256: sha256Hex(text), epoch: Math.floor(now / 1000), session_id: sessionId }))
}

function applyError($: EngineInterface, failed: { history: History; retryAt: number; status: string }, now: number): void {
  mod.history = failed.history
  setStatus($, failed.status)
  scheduleAt($, failed.retryAt, now)
}

async function carryOut($: EngineInterface, decided: Decided, now: number, sessionId: string): Promise<void> {
  const d = decided.decision
  if (d.kind === "fetch") return
  if (d.kind === "skip") {
    mod.history = decided.history
    setStatus($, d.status)
    if (d.notify !== undefined) $.ui.notify(d.notify, { title: NOTIFY_TITLE }).catch(() => undefined)
    if (d.retryAt !== null) scheduleAt($, d.retryAt, now)
    return
  }
  try {
    await writeLedger($, d.text, sessionId, now)
  } catch (err) {
    // No ledger, no nudge: an unmarked nudge would stamp the owner as present.
    applyError($, afterError(mod.history, now, `ledger write failed: ${errorText(err)}`), now)
    return
  }
  setStatus($, null)
  const result = await $.prompt.submit({ text: d.text, asUser: true })
  if (typeof result.drop === "string") {
    // Refused by a hook or by a Stop. After a Stop the veto already holds; anything else is tried again later, because a refusal
    // that waited for the person left an unattended session without nudges for good.
    if (mod.veto === null) applyError($, afterError(mod.history, now, `nudge refused: ${result.drop}`), now)
    return
  }
  mod.history = decided.history
  await keepDraft($)
}

// The nudge must not cost the person the line they left in the prompt box.
async function keepDraft($: EngineInterface): Promise<void> {
  const { text } = mod.draft
  if (text === "" || (await $.prompt.read()).text !== "") return
  await $.prompt.fill({ text })
}

async function check($: EngineInterface): Promise<void> {
  if (!mod.interactive) return
  // One check at a time, claimed BEFORE the first await: two timers that fire in the same moment
  // must not both pass, or both read the board and both nudge. A check still running after
  // STALE_IN_FLIGHT_MS (a submit that never settled) is taken as lost, so the session is not
  // left without nudges for good.
  const prior = mod.inFlight
  if (prior !== null && (prior.since === null || (await $.clock.now()) - prior.since < STALE_IN_FLIGHT_MS)) return
  const mine: { since: number | null } = { since: null }
  mod.inFlight = mine
  let started = 0
  try {
    started = await $.clock.now()
    mine.since = started
    const sessionId = await currentSession($)
    let now = started
    let decided = decide({ gate: await readGate($, now), history: mod.history, now })
    if (decided.decision.kind === "fetch") {
      const snapshot = await fetchSnapshot($, sessionId)
      now = await $.clock.now()
      decided = decide({ gate: await readGate($, now), history: mod.history, now, snapshot })
      // The read renewed the drain lease: when a gate closed meanwhile (the person started
      // typing, a turn started), the 5 min floor starts all the same. Only the floor is set:
      // retryAt, and so any longer backoff, is left as decide put it.
      if (decided.decision.kind === "skip") decided = { ...decided, history: { ...decided.history, noNudgeFetchAt: now } }
    }
    await carryOut($, decided, now, sessionId)
  } catch (err) {
    // A $ call rejected: back off as after a failed read, never loop.
    // started stays 0 when the clock read itself failed: fall back to the wall clock, or the backoff would start in 1970 and be over at once.
    const failedAt = started > 0 ? started : Date.now()
    applyError($, afterError(mod.history, failedAt, errorText(err)), failedAt)
  } finally {
    if (mod.inFlight === mine) mod.inFlight = null
  }
}

async function onTick($: EngineInterface): Promise<void> {
  if (!mod.interactive || mod.pending !== null) return
  await check($)
}

// The six handlers are exported because hooks/janitor-mods.ts chains them with the ones of
// hooks/harness-command: hooks.json loads one module, and a second `on` for the same event and
// matcher stops a module from loading. They are function declarations because the engine follows `$`
// past an import into nothing else: a const bound to an arrow stops the module from loading too.
// `next` is typed as the bare call, since that is all the chain passes on: a handler that reads
// next.signal or next.budget does not type-check.
type SharedEvent<N extends EventName> = Parameters<Hook<N>>[1]
type SharedResult<N extends EventName> = Promise<EventResult<N>>
type SharedNext<N extends EventName> = (e: SharedEvent<N>) => SharedResult<N>

export async function nudgeSessionStart($: EngineInterface, e: SharedEvent<"session.start">, next: SharedNext<"session.start">): SharedResult<"session.start"> {
  const result = await next(e)
  // Only a session a person sits at is nudged: a -p run whose mod submits at each idle never
  // exits (mods api chapter), and an SDK host has no person to speak for. No timer there either.
  mod.interactive = e.isInteractive === true
  if (!mod.interactive) return result
  if (mod.tick === null) mod.tick = $.clock.every(TICK_MS, () => {
    onTick($).catch(() => undefined)
  })
  // A session, and each load of this plugin, starts idle, and that is not raised as
  // session.state; a load while busy raises busy again, which cancels this wait.
  const now = await $.clock.now()
  mod.status = "idle"
  mod.turnId = null
  mod.idleSince = now
  scheduleAt($, now + GRACE_MS, now)
  return result
}

/** A turn of the main loop starts: no nudge until it ends. A background agent's turn (agentId) says nothing about the main agent. */
export async function nudgeTurnStart($: EngineInterface, e: SharedEvent<"turn.start">, next: SharedNext<"turn.start">): SharedResult<"turn.start"> {
  if (!mod.interactive || e.agentId !== undefined) return next(e)
  mod.turnId = e.turnId
  mod.idleSince = null
  cancelPending()
  const result = await next(e)
  const now = await $.clock.now()
  if (mod.turnId === e.turnId) noteBusy(now)
  return result
}

/** The main agent's turn ended, however it ended: 20 s from here it is nudged, whether or not background agents still run. */
export async function nudgeTurnComplete($: EngineInterface, e: SharedEvent<"turn.complete">, next: SharedNext<"turn.complete">): SharedResult<"turn.complete"> {
  const result = await next(e)
  // A newer turn may have started while this one was awaited.
  if (!mod.interactive || e.agentId !== undefined || (mod.turnId !== null && mod.turnId !== e.turnId)) return result
  mod.turnId = null
  const now = await $.clock.now()
  if (mod.turnId !== null) return result
  noteIdle(now, true)
  scheduleAt($, now + GRACE_MS, now)
  return result
}

export async function nudgeSessionState($: EngineInterface, e: SharedEvent<"session.state">, next: SharedNext<"session.state">): SharedResult<"session.state"> {
  // Noted before any await, so a wait for the person that folds in behind cancels the wait at once.
  // `busy` alone changes nothing here: turn.start tells a turn of the main agent from a background agent.
  if (mod.interactive) {
    mod.status = e.status
    if (e.status === "waiting") {
      mod.idleSince = null
      cancelPending()
    }
  }
  const result = await next(e)
  if (!mod.interactive || e.status !== "idle" || mod.status !== "idle") return result
  const now = await $.clock.now()
  // mod.status is read again: a later move may have been noted while the clock was awaited.
  if (mod.status !== "idle") return result
  mod.turnId = null
  // Already idle since turn.complete: noteIdle keeps that time, so the wait still ends 20 s after the turn.
  noteIdle(now, true)
  scheduleAt($, (mod.idleSince ?? now) + GRACE_MS, now)
  return result
}

export function nudgeSessionStop($: EngineInterface, e: SharedEvent<"session.stop">, next: SharedNext<"session.stop">): SharedResult<"session.stop"> {
  // Stop is the human veto: no nudge until the person sends a prompt of their own. Noted before
  // any await, as the session.stop docs ask; the engine refuses queued input after a Stop too.
  if (mod.interactive) {
    mod.veto = { kind: "stop" }
    cancelPending()
    setStatus($, vetoStatus(mod.veto))
  }
  return next(e)
}

export async function nudgePromptSubmit($: EngineInterface, e: SharedEvent<"prompt.submit">, next: SharedNext<"prompt.submit">): SharedResult<"prompt.submit"> {
  // Observe only. A prompt starts a turn and turn.start then ends the wait; until it does, the wait starts over, so a prompt that a
  // hook refuses leaves the agent idle for 20 s more and not for good. Only the person (Enter at
  // the prompt, or Remote Control) lifts the veto, never a peer, a task notification or a plugin.
  if (mod.interactive) {
    cancelPending()
    if (isPersonOrigin(e.origin)) {
      if (mod.veto !== null) {
        mod.veto = null
        setStatus($, null)
      }
      mod.history = afterOwnerInput(mod.history)
    }
    if (mod.idleSince !== null) {
      const now = await $.clock.now()
      if (mod.idleSince !== null) {
        mod.idleSince = now
        scheduleAt($, now + GRACE_MS, now)
      }
    }
  }
  return next(e)
}

export const register: Register = on => {
  on("session.start", nudgeSessionStart)
  on("session.state", nudgeSessionState)
  on("session.stop", nudgeSessionStop)
  on("turn.start", nudgeTurnStart)
  on("turn.complete", nudgeTurnComplete)
  on("prompt.submit", nudgePromptSubmit).catch(($, e, next) => next(e))
}
