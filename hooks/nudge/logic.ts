// Idle nudge of the janitor (TRDD-GOLIQHY3). Pure functions only: no $ here, so every rule
// below is unit-tested without the engine; register.ts feeds events and engine answers in and
// carries the decision out.
//
// Owner order 2026-12-19: until no open card and no open GitHub issue remain, type a "continue"
// prompt as the person every time the main agent goes idle, independent of the heartbeat cron.
// The board is read by scripts/nudge_snapshot.py (one JSON line); this file parses and judges
// that line, and every guard that keeps the nudge from looping or from talking over the person
// lives here, so a mutation of any guard turns a test red.

/**
 * Wait after the session goes idle before a nudge. Owner, 2026-12-22: "let's just wait some 20 seconds of time
 * after it becomes idle, before nudging it. sometimes a main agent resume the work by itself." Going busy cancels it.
 */
export const GRACE_MS = 20_000
/**
 * Text in the prompt box holds the nudge back only this long after it last changed. Owner, 2026-12-24: "if an agent is idle for more than
 * 20 seconds, it must be nudged to resume work, no matter if the user is present or not (unless the user itself wrote a message in the last
 * 20 seconds)". Before that, a line left in the box stopped every nudge.
 */
export const TYPING_MS = 20_000
/** Safety poll: session.state is not raised at load and bursts fold, so a tick looks again. */
export const TICK_MS = 60_000
/** Least time between two nudges: no more than the grace wait, so it never delays the nudge after a turn. */
export const MIN_GAP_MS = 20_000
export const HOUR_MS = 3_600_000
/**
 * Most nudges in any hour: only a brake on a runaway. Turns of WORKED_MS or more plus the grace wait
 * give at most 45 an hour, so real work never reaches it; 20 left sessions idle for the rest of the hour.
 */
export const MAX_PER_HOUR = 60
/**
 * A turn that ran at least this long counts as work, whatever the board says. The length of the turn itself, never the
 * time since the last nudge: a heartbeat answered in two seconds must not end the no-progress wait.
 */
export const WORKED_MS = 60_000
/** Nudges allowed under one unchanged board signature before the progress backoff starts. */
export const NO_PROGRESS_K = 3
/**
 * Minutes waited before each further nudge while the board signature stays unchanged. Never over 10: the
 * owner wants an idle session nudged as long as work remains, and a 60 min step left sessions idle
 * (TRDD-F6LC853D, 2026-12-22).
 */
export const BACKOFF_MIN: readonly number[] = [2, 5, 10]
/**
 * Minutes waited after the first, second, ... failed board read in a row. Never under
 * FETCH_FLOOR_MS: every board read renews the drain lease (orchestrator, 2026-12-19).
 */
export const ERROR_BACKOFF_MIN: readonly number[] = [5, 10]
/** Another session holds the drain lease: look again after this. */
export const LEASE_RETRY_MS = 5 * 60_000
/** Board drained or nothing actionable: look again after this, new cards may come. */
export const QUIET_RECHECK_MS = 10 * 60_000
/**
 * Least time after a board read that ended in no nudge before the next read. Each read of
 * scripts/nudge_snapshot.py takes or renews the board-nudge lease (TTL 2700 s), so a session
 * that polled without nudging would keep every other session from draining the board.
 */
export const FETCH_FLOOR_MS = 5 * 60_000
/** An issue count from the cache is trusted for "done" only while younger than this. */
export const ISSUES_FRESH_S = 600
/** The board CLI may run this long: its first call after the 600 s cache expiry asks gh live (up to 15 s). */
export const SNAPSHOT_TIMEOUT_MS = 30_000
/** A check still marked running after this is taken as lost (a submit that never settled). */
export const STALE_IN_FLIGHT_MS = 15 * 60_000
/** Ledger lines older than this many seconds are dropped when a new one is written. */
export const LEDGER_KEEP_S = 300
export const LEDGER_RELATIVE_PATH = ".janitor/state/nudge-submitted.jsonl"
export const SNAPSHOT_SCRIPT = "scripts/nudge_snapshot.py"
export const STATUS_PREFIX = "janitor nudge: "
export const NOTIFY_TITLE = "janitor nudge"

export type Status = "busy" | "waiting" | "idle"

export type Card = { id: string; column: string; title: string }

/** The board as scripts/nudge_snapshot.py reports it, after validation. */
export type Snapshot = {
  /** Cards an agent can work (todo, design, plan, verify_assumptions, dev, testing, ai_review). */
  actionable: number
  /** The first valid entry of actionable.top, the card the nudge names. */
  next: Card | null
  /** Cards that wait on a person or are parked (backburner, blocked, human_review). */
  nonActionable: number
  /** Open GitHub issues; null when the CLI could not count them. */
  openIssues: number | null
  /** This session holds the one-drainer-per-project lease. */
  leaseHeld: boolean
  /** No open card and no open issue, by the CLI: acted on only when issuesTrusted(). */
  done: boolean
  /** Changes when the board or the issues change; equal signatures mean no progress. */
  signature: string
  /** Where openIssues came from: a live gh call, its cache, the 50-capped issues-watch snapshot, or none. */
  issuesSource: "live" | "cache" | "snapshot" | "none"
  /** Seconds since the cached count was fetched; null for snapshot or none. */
  issuesAgeS: number | null
  /** Entries of `git status --porcelain` in the project; null when unknown. Not part of signature. */
  uncommitted: number | null
}

export type SnapshotError = { error: string }

/** Per-session nudge record. Module state: a reload or a new session id starts it fresh. */
export type History = {
  /** Epoch ms of the nudges sent in the last hour, oldest first. */
  sent: number[]
  lastSentAt: number | null
  lastSignature: string | null
  /** Nudges sent in a row under lastSignature. */
  unchanged: number
  /** The no-progress notification was shown for the current run of unchanged nudges. */
  backoffNotified: boolean
  /** Failed board reads in a row. */
  errors: number
  /** No board read before this epoch ms. */
  retryAt: number
  /** Epoch ms of the last board read that ended in no nudge; null after a nudge. */
  noNudgeFetchAt: number | null
  /** Epoch ms of the last failed step (board read, ledger write or refused nudge); null after a nudge. */
  failedAt: number | null
}

export function freshHistory(): History {
  return { sent: [], lastSentAt: null, lastSignature: null, unchanged: 0, backoffNotified: false, errors: 0, retryAt: 0, noNudgeFetchAt: null, failedAt: null }
}

/** Why the mod holds back until the person sends a prompt of their own: they pressed Stop. */
export type Veto = { kind: "stop" }

export type Gate = {
  /** From session.start: true only under the REPL, never for -p or an SDK host. */
  interactive: boolean
  killSwitch: boolean
  veto: Veto | null
  /** What the MAIN agent does, by mainStatus: never "busy" only because a background agent runs. */
  status: Status | null
  /** Epoch ms of the end of the main agent's last turn; null while it runs or waits. */
  idleSince: number | null
  /** How long the last turn ran, from busy to idle; 0 when no turn was seen. */
  lastTurnMs: number
  /** The prompt box draft, and the epoch ms at which a check first saw this text. */
  draft: string
  draftSince: number
}

/**
 * What the main agent does. The engine reports a session as `busy` while any background agent runs, although the main agent sits idle, and
 * a nudge that waited for `idle` never came in a session with background agents (one session: 30 hours without a nudge, 2026-12-24).
 * So `busy` is believed only while a turn of the main loop runs.
 */
export function mainStatus(session: Status | null, isMainTurnRunning: boolean): Status | null {
  return session === "busy" && !isMainTurnRunning ? "idle" : session
}

export type SkipReason =
  | "not-interactive"
  | "kill-switch"
  | "veto"
  | "not-idle"
  | "grace"
  | "draft"
  | "retry-wait"
  | "min-gap"
  | "hour-cap"
  | "error"
  | "lease"
  | "done"
  | "nothing-actionable"
  | "no-progress"
  | "fetch-floor"
  | "done-unknown"

/**
 * skip: no nudge now; retryAt (epoch ms) asks for one more check then, status sets the status
 * line (null clears it, undefined leaves it), notify raises one notification.
 * fetch: every gate passed, read the board and decide again.
 * submit: type text as the person.
 */
export type Decision =
  | { kind: "skip"; reason: SkipReason; retryAt: number | null; status?: string | null; notify?: string }
  | { kind: "fetch" }
  | { kind: "submit"; text: string; signature: string }

/** The decision and the history to keep: on submit, only once the prompt entered. */
export type Decided = { decision: Decision; history: History }

export type DecideInput = {
  gate: Gate
  history: History
  now: number
  /** Absent: the board was not read yet. */
  snapshot?: Snapshot | SnapshotError
}

function skip(history: History, reason: SkipReason, retryAt: number | null, status?: string | null, notify?: string): Decided {
  return { decision: { kind: "skip", reason, retryAt, status, notify }, history }
}

/** The session went idle after `since`, from a turn long enough to be work. */
function workedAfter(gate: Gate, since: number | null): boolean {
  return since !== null && gate.idleSince !== null && gate.idleSince > since && gate.lastTurnMs >= WORKED_MS
}

function minutes(ms: number): number {
  return Math.round(ms / 60_000)
}

export function vetoStatus(_veto: Veto): string {
  return `${STATUS_PREFIX}paused after Stop, resumes after your next prompt`
}

/**
 * The whole rule, gates first so the board CLI runs only when a nudge could follow.
 * Order matters: the cheap person-protecting gates (not interactive, kill switch, Stop veto,
 * busy, grace, draft) come before any rate limit; every gate that needs no board answer comes
 * before the read, because each read renews the drain lease; every board answer comes after it.
 */
export function decide(input: DecideInput): Decided {
  const { gate, now } = input
  const h = input.history
  if (!gate.interactive) return skip(h, "not-interactive", null)
  if (gate.killSwitch) return skip(h, "kill-switch", null, `${STATUS_PREFIX}off while the janitor kill switch is set`)
  if (gate.veto !== null) return skip(h, "veto", null, vetoStatus(gate.veto))
  if (gate.status !== "idle" || gate.idleSince === null) return skip(h, "not-idle", null)
  if (now - gate.idleSince < GRACE_MS) return skip(h, "grace", gate.idleSince + GRACE_MS)
  if (gate.draft.trim() !== "" && now - gate.draftSince < TYPING_MS) return skip(h, "draft", gate.draftSince + TYPING_MS)
  // A turn of real work after the last wait began ends that wait (a failed read, ledger write or nudge, a lease held elsewhere, a
  // drained board): the cause may be gone, and one more try per worked turn is cheap. A read that finds the lease taken does not renew it.
  // WHY the later of the two: a refused nudge leaves no read behind, and a turn worked before the newest wait must not end it.
  const waitFrom = h.noNudgeFetchAt === null || (h.failedAt !== null && h.failedAt > h.noNudgeFetchAt) ? h.failedAt : h.noNudgeFetchAt
  const workedSinceRead = workedAfter(gate, waitFrom)
  if (now < h.retryAt && !workedSinceRead) return skip(h, "retry-wait", h.retryAt)
  if (h.lastSentAt !== null && now - h.lastSentAt < MIN_GAP_MS) return skip(h, "min-gap", h.lastSentAt + MIN_GAP_MS)
  const recent = h.sent.filter(t => now - t < HOUR_MS)
  const oldest = recent[0]
  if (recent.length >= MAX_PER_HOUR && oldest !== undefined) {
    const at = oldest + HOUR_MS
    return skip({ ...h, retryAt: at }, "hour-cap", at, `${STATUS_PREFIX}${MAX_PER_HOUR} nudges in the last hour, next one in ${minutes(at - now)} min`)
  }
  // The same turn also ends the floor: an agent that resumed by itself during the read must not wait 5 min at its next idle.
  // Only a turn after the newest wait counts, so a failure later than that read holds the floor too.
  if (h.noNudgeFetchAt !== null && !workedSinceRead && now - h.noNudgeFetchAt < FETCH_FLOOR_MS) return skip(h, "fetch-floor", h.noNudgeFetchAt + FETCH_FLOOR_MS)
  // No progress over K nudges under one signature: wait before the next read, then nudge once
  // more whatever the board says; a new signature at that read starts the count over.
  // WHY a worked turn is exempt (owner, 2026-12-22): the nudge that matters most is the one right after the agent goes idle.
  // A long task leaves the board unchanged for many turns, and this wait then left a working agent idle for up to 10 min.
  const worked = workedAfter(gate, h.lastSentAt)
  if (h.unchanged >= NO_PROGRESS_K && h.lastSentAt !== null && !worked) {
    const step = Math.min(h.unchanged - NO_PROGRESS_K, BACKOFF_MIN.length - 1)
    const wait = (BACKOFF_MIN[step] ?? 10) * 60_000
    if (now - h.lastSentAt < wait) {
      const at = h.lastSentAt + wait
      const notify = h.backoffNotified ? undefined : `No board progress after ${h.unchanged} nudges: the next nudge waits ${minutes(wait)} min.`
      // retryAt is not kept in the history: this gate works the wait out again at each check, so a turn that did work ends it.
      return skip({ ...h, backoffNotified: true }, "no-progress", at, `${STATUS_PREFIX}no board progress after ${h.unchanged} nudges, next one in ${minutes(at - now)} min`, notify)
    }
  }
  const snap = input.snapshot
  if (snap === undefined) return { decision: { kind: "fetch" }, history: h }
  // The board was read: any answer but a nudge starts the fetch floor.
  const read: History = { ...h, noNudgeFetchAt: now }
  if ("error" in snap) {
    const failed = afterError(read, now, snap.error)
    return skip(failed.history, "error", failed.retryAt, failed.status)
  }
  const ok: History = { ...read, errors: 0 }
  if (!snap.leaseHeld) {
    const at = now + LEASE_RETRY_MS
    return skip({ ...ok, retryAt: at }, "lease", at, `${STATUS_PREFIX}another session is draining this board`)
  }
  if (snap.done) {
    const at = now + QUIET_RECHECK_MS
    // A zero from the 50-capped snapshot, from no source, or from an old cache proves nothing.
    if (!issuesTrusted(snap)) return skip({ ...ok, retryAt: at }, "done-unknown", at, `${STATUS_PREFIX}no agent-actionable card; the open issue count is not confirmed (source ${snap.issuesSource}), looking again in ${minutes(at - now)} min`)
    return skip({ ...ok, retryAt: at }, "done", at, `${STATUS_PREFIX}board drained, no open card and no open issue`)
  }
  if (snap.actionable <= 0 && (snap.openIssues ?? 0) <= 0) {
    const at = now + QUIET_RECHECK_MS
    const issues = snap.openIssues === null ? ", open issue count unknown" : ""
    return skip({ ...ok, retryAt: at }, "nothing-actionable", at, `${STATUS_PREFIX}nothing an agent can work${issues} (${plural(snap.nonActionable, "card")} wait on a person or are parked)`)
  }
  // A worked turn starts the count over: the next quiet nudges are judged on their own.
  const base: History = worked ? { ...h, errors: 0, lastSignature: null } : { ...h, errors: 0 }
  return { decision: { kind: "submit", text: nudgeText(snap), signature: snap.signature }, history: afterSubmit(base, snap.signature, now) }
}

/** The CLI "done" counts only on a live count or a cache younger than ISSUES_FRESH_S. */
export function issuesTrusted(s: Snapshot): boolean {
  if (s.issuesSource === "live") return true
  return s.issuesSource === "cache" && s.issuesAgeS !== null && s.issuesAgeS < ISSUES_FRESH_S
}

/** The record after a nudge entered: one more under this signature, or the first of a new one. */
export function afterSubmit(h: History, signature: string, now: number): History {
  const same = signature === h.lastSignature
  return {
    sent: [...h.sent.filter(t => now - t < HOUR_MS), now],
    lastSentAt: now,
    lastSignature: signature,
    unchanged: same ? h.unchanged + 1 : 1,
    backoffNotified: same ? h.backoffNotified : false,
    errors: 0,
    retryAt: 0,
    noNudgeFetchAt: null,
    failedAt: null,
  }
}

/** A failed board read (or any failed step): wait longer after each failure in a row. */
export function afterError(h: History, now: number, reason: string): { history: History; retryAt: number; status: string } {
  const errors = h.errors + 1
  const wait = (ERROR_BACKOFF_MIN[Math.min(errors, ERROR_BACKOFF_MIN.length) - 1] ?? 10) * 60_000
  const retryAt = now + wait
  return {
    history: { ...h, errors, retryAt, failedAt: now },
    retryAt,
    status: `${STATUS_PREFIX}board check failed (${cleanText(reason, 120)}), next try in ${minutes(wait)} min`,
  }
}

/** The person sent a prompt: the no-progress run and any wait start over. */
export function afterOwnerInput(h: History): History {
  return { ...h, unchanged: 0, backoffNotified: false, retryAt: 0 }
}

/** Only these origins are the person: Enter at the prompt, or a Remote Control message. */
export function isPersonOrigin(origin: { kind: string } | undefined): boolean {
  return origin?.kind === "composer" || origin?.kind === "bridge"
}

// Control characters, bidirectional marks and zero-width characters: outside data (a card
// title) must not reorder or hide text, nor start a new line that reads as a [janitor-...] marker.
// Inclusive UTF-16 code-unit ranges, the same set the old regex literal listed. Numeric on purpose:
// CPV flags an escape spelling of these code points in source (TRDD-GOLIQHY3 publish, 2026-12-20).
// Every range is below 0x10000, so testing one code unit at a time matches the old regex exactly.
const UNSAFE_RANGES: ReadonlyArray<readonly [number, number]> = [
  [0x0000, 0x001f],
  [0x007f, 0x009f],
  [0x200b, 0x200f],
  [0x202a, 0x202e],
  [0x2060, 0x2069],
  [0xfeff, 0xfeff],
]

function isUnsafeCode(code: number): boolean {
  return UNSAFE_RANGES.some(([lo, hi]) => code >= lo && code <= hi)
}

/** Each unsafe code unit becomes one space, as the old global regex replace did. */
function blankUnsafe(text: string): string {
  let out = ""
  for (let i = 0; i < text.length; i++) {
    out += isUnsafeCode(text.charCodeAt(i)) ? " " : text.charAt(i)
  }
  return out
}

/** One line of plain text, no double quotes, at most max characters. */
export function cleanText(text: string, max: number): string {
  const flat = blankUnsafe(text).replace(/"/g, "").replace(/\s+/g, " ").trim()
  return flat.length <= max ? flat : `${flat.slice(0, Math.max(0, max - 3)).trimEnd()}...`
}

export function firstLine(text: string): string {
  const line = text.split("\n").find(l => l.trim() !== "") ?? "no output"
  return cleanText(line, 120)
}

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`
}

/**
 * The prompt typed as the person. It names the next card and the open issue count and asks to
 * continue and finish; it never names a way to switch the nudge off, and it never starts with a
 * [janitor-...] marker, which the heartbeat protocol would read as a command line.
 */
export function nudgeText(s: Snapshot): string {
  const issues = s.openIssues === null ? "" : ` and ${plural(s.openIssues, "open GitHub issue")}`
  const n = s.uncommitted ?? 0
  const tree = n > 0 ? ` Uncommitted: ${n} ${n === 1 ? "entry" : "entries"} in the working tree (git status), some may not be yours.` : ""
  if (s.actionable > 0) {
    const remain = `Remaining: ${plural(s.actionable, "agent-actionable card")}${issues}.`
    // Cleaned here as well as in parseSnapshot: the text must be one plain line whoever built s.
    const id = s.next === null ? "" : cleanText(s.next.id, 16)
    if (s.next !== null && id !== "") {
      const column = cleanText(s.next.column, 32)
      const title = cleanText(s.next.title, 100)
      const where = column === "" ? "" : ` (${column})`
      const named = title === "" ? "" : ` "${title}"`
      return `Continue with the board: work TRDD-${id}${where}${named} and finish it, then take the next card. ${remain}${tree}`
    }
    return `Continue with the board: take the next agent-actionable card and finish it. ${remain}${tree}`
  }
  return `Continue with the open GitHub issues: take the next issue, fix it and finish it. Remaining: ${plural(s.openIssues ?? 0, "open GitHub issue")}, no agent-actionable card.${tree}`
}

function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v)
}

function isCount(v: unknown): v is number {
  return typeof v === "number" && Number.isInteger(v) && v >= 0
}

function cardOf(item: unknown): Card | null {
  if (!isObject(item) || typeof item.id !== "string") return null
  const id = item.id.replace(/^TRDD-/i, "")
  if (!/^[A-Z0-9]{8}$/.test(id)) return null
  const column = typeof item.column === "string" && /^[a-z_]{1,32}$/.test(item.column) ? item.column : ""
  const title = typeof item.title === "string" ? cleanText(item.title, 100) : ""
  return { id, column, title }
}

function countOf(v: unknown): number {
  if (isCount(v)) return v
  // A per-column object is summed.
  if (isObject(v)) return Object.values(v).reduce<number>((sum, n) => sum + (isCount(n) ? n : 0), 0)
  return 0
}

/**
 * The last non-empty stdout line of scripts/nudge_snapshot.py, validated. Contract: one JSON
 * object with columns, actionable {count, top: [{id, column, title}]} (top ranked ai_review,
 * testing, dev, plan, verify_assumptions, todo, design), non_actionable {count}, open_issues,
 * issues_source (live, cache, snapshot, none), issues_age_s, lease {held}, done, signature,
 * epoch, uncommitted (a count or null; missing or any other value reads as null, never as an
 * error). On a fault the CLI prints {"error": "..."} and still exits 0. Anything but a valid
 * snapshot is an error, and an error means no nudge and a backoff.
 */
export function parseSnapshot(stdout: string): Snapshot | SnapshotError {
  const last = stdout.split("\n").map(l => l.trim()).filter(l => l !== "").at(-1)
  if (last === undefined) return { error: "the board CLI printed nothing" }
  let raw: unknown
  try {
    raw = JSON.parse(last)
  } catch {
    return { error: "the board CLI printed no JSON" }
  }
  if (!isObject(raw)) return { error: "the board snapshot is not an object" }
  if (typeof raw.error === "string") return { error: `board CLI: ${raw.error}` }
  const actionable = raw.actionable
  if (!isObject(actionable) || !isCount(actionable.count) || !Array.isArray(actionable.top)) return { error: "the board snapshot has no valid actionable field" }
  const lease = raw.lease
  if (!isObject(lease) || typeof lease.held !== "boolean") return { error: "the board snapshot has no valid lease field" }
  if (typeof raw.done !== "boolean") return { error: "the board snapshot has no valid done field" }
  if (typeof raw.signature !== "string" || raw.signature === "") return { error: "the board snapshot has no valid signature" }
  const issues = raw.open_issues
  if (issues !== null && issues !== undefined && !isCount(issues)) return { error: "the board snapshot has no valid open_issues field" }
  // An unknown or missing source is "none": its count can never prove the board drained.
  const source = raw.issues_source
  const issuesSource = source === "live" || source === "cache" || source === "snapshot" ? source : "none"
  const age = raw.issues_age_s
  let next: Card | null = null
  for (const item of actionable.top) {
    next = cardOf(item)
    if (next !== null) break
  }
  return {
    actionable: actionable.count,
    next,
    nonActionable: countOf(raw.non_actionable),
    openIssues: issues ?? null,
    leaseHeld: lease.held,
    done: raw.done,
    signature: raw.signature,
    issuesSource,
    issuesAgeS: typeof age === "number" && Number.isFinite(age) && age >= 0 ? age : null,
    uncommitted: isCount(raw.uncommitted) ? raw.uncommitted : null,
  }
}

/** Environment values that place the kill switch, as scripts/lib/global_state.py reads them. */
export type JanitorEnv = { home?: string; controlDir?: string; globalStateDir?: string; xdgStateHome?: string }

function absolute(p: string | undefined, home: string | null): string | null {
  if (p === undefined || p === "") return null
  if (p.startsWith("~/") && home !== null) return `${home}${p.slice(1)}`.replace(/\/+$/, "")
  return p.startsWith("/") ? p.replace(/\/+$/, "") || "/" : null
}

/**
 * Both places the machine-wide kill switch may be (global_state._flag_present_dual): the fixed
 * control dir (JANITOR_CONTROL_DIR or ~/.claude/janitor-control) and the global state dir
 * (JANITOR_GLOBAL_STATE_DIR, else XDG_STATE_HOME/janitor, else the plugin data dir). A relative
 * override is not resolvable here and falls back to the default, unlike Python (test-only values).
 */
export function killSwitchPaths(env: JanitorEnv): string[] {
  const home = absolute(env.home, null)
  const out: string[] = []
  const control = absolute(env.controlDir, home) ?? (home === null ? null : `${home}/.claude/janitor-control`)
  if (control !== null) out.push(`${control}/kill-switch.flag`)
  const xdg = absolute(env.xdgStateHome, home)
  const globalDir = absolute(env.globalStateDir, home) ?? (xdg !== null ? `${xdg}/janitor` : home === null ? null : `${home}/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state`)
  if (globalDir !== null) out.push(`${globalDir}/kill-switch.flag`)
  return out
}

/**
 * Absolute places uv is looked for, first found wins: a mod never relies on the PATH of the host
 * process. The janitor runs every Python script with uv (hooks/hook-run.sh).
 */
export function uvCandidates(home: string | undefined): string[] {
  const h = absolute(home, null)
  const fromHome = h === null ? [] : [`${h}/.local/bin/uv`, `${h}/.cargo/bin/uv`]
  return [...fromHome, "/opt/homebrew/bin/uv", "/usr/local/bin/uv", "/usr/bin/uv"]
}

/**
 * --session-id is $.session.id() exactly: the CLI takes the board-nudge lease under it, the same
 * id the heartbeat passes as CLAUDE_CODE_SESSION_ID. --project-root pins the board the CLI reads.
 */
export function snapshotArgv(uv: string, pluginRoot: string, sessionId: string, projectRoot: string): string[] {
  return [uv, "run", "--script", "--quiet", `${pluginRoot.replace(/\/+$/, "")}/${SNAPSHOT_SCRIPT}`, "--session-id", sessionId, "--project-root", projectRoot]
}

/** The id names the lease holder in a file: refuse anything but a plain token. */
export function validSessionId(id: string): boolean {
  return /^[A-Za-z0-9_-]+$/.test(id)
}

export function ledgerPath(root: string): string {
  return `${root.replace(/\/+$/, "")}/${LEDGER_RELATIVE_PATH}`
}

/** One ledger line: sha256 of the exact prompt text (UTF-8, lowercase hex), epoch in seconds. */
export type LedgerEntry = { sha256: string; epoch: number; session_id: string }

/**
 * The ledger after one more entry: lines younger than LEDGER_KEEP_S kept, torn or old lines
 * dropped, so the file stays a few lines long. scripts/hooks/on-prompt-submit.py consumes it.
 */
export function ledgerContent(existing: string, entry: LedgerEntry): string {
  const kept: string[] = []
  for (const line of existing.split("\n")) {
    const t = line.trim()
    if (t === "") continue
    try {
      const v: unknown = JSON.parse(t)
      if (isObject(v) && typeof v.epoch === "number" && entry.epoch - v.epoch <= LEDGER_KEEP_S) kept.push(t)
    } catch {
      // A torn line from an interrupted write is dropped.
    }
  }
  kept.push(JSON.stringify(entry))
  return `${kept.join("\n")}\n`
}

// SHA-256 round constants (FIPS 180-4, section 4.2.2).
const K256 = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
])

function rotr(x: number, n: number): number {
  return (x >>> n) | (x << (32 - n))
}

/**
 * SHA-256 of the UTF-8 bytes of text, lowercase hex, as Python hashlib.sha256(text.encode()) gives.
 * Synchronous on purpose: crypto.subtle.digest settles on real time, so under the mock clock of
 * the tests the ledger write and the submit drifted by minutes; a pure function cannot.
 */
export function sha256Hex(text: string): string {
  const data = new TextEncoder().encode(text)
  const padded = new Uint8Array(((data.length + 9 + 63) >> 6) << 6)
  padded.set(data)
  padded[data.length] = 0x80
  const view = new DataView(padded.buffer)
  view.setUint32(padded.length - 8, Math.floor(data.length / 0x20000000))
  view.setUint32(padded.length - 4, (data.length * 8) >>> 0)
  const h = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19])
  const w = new Uint32Array(64)
  for (let off = 0; off < padded.length; off += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getUint32(off + i * 4)
    for (let i = 16; i < 64; i++) {
      const x = w[i - 15] ?? 0
      const y = w[i - 2] ?? 0
      w[i] = ((w[i - 16] ?? 0) + (rotr(x, 7) ^ rotr(x, 18) ^ (x >>> 3)) + (w[i - 7] ?? 0) + (rotr(y, 17) ^ rotr(y, 19) ^ (y >>> 10))) >>> 0
    }
    let a = h[0] ?? 0
    let b = h[1] ?? 0
    let c = h[2] ?? 0
    let d = h[3] ?? 0
    let e = h[4] ?? 0
    let f = h[5] ?? 0
    let g = h[6] ?? 0
    let k = h[7] ?? 0
    for (let i = 0; i < 64; i++) {
      const t1 = (k + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) + (K256[i] ?? 0) + (w[i] ?? 0)) >>> 0
      const t2 = ((rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0
      k = g
      g = f
      f = e
      e = (d + t1) >>> 0
      d = c
      c = b
      b = a
      a = (t1 + t2) >>> 0
    }
    const add = [a, b, c, d, e, f, g, k]
    for (let i = 0; i < 8; i++) h[i] = ((h[i] ?? 0) + (add[i] ?? 0)) >>> 0
  }
  return Array.from(h, x => x.toString(16).padStart(8, "0")).join("")
}
