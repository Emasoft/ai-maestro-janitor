import { isRecord, localMinute, parseJson, splitLines, strip } from "./python"

// What a session start says about the heartbeat, and the machine-wide flags it reads for that (written by
// scripts/lib/global_state.py: _write_flag_provenance, set_kill_switch, record_armed).

export const KILL_SWITCH = "kill-switch.flag"
export const ARMED = "armed.flag"
export const RELOAD = "reload-needed.flag"
export const SKILLS_RELOAD = "skills-reload-needed.flag"

export type Provenance = { setAt: number; reason: string }

const whole = (value: unknown): number => (typeof value === "number" && Number.isFinite(value) ? Math.trunc(value) : 0)

/** A flag file says when and why it was set. Any body, an empty or an old one too, still means the flag is set. */
export function provenance(body: string): Provenance {
  const text = strip(body)
  if (text === "") return { setAt: 0, reason: "" }
  const data = parseJson(text)
  if (isRecord(data)) {
    const reason = data["reason"]
    return { setAt: whole(data["set_at"]), reason: reason === undefined || reason === null ? "" : String(reason) }
  }
  // The form of older releases: `<epoch>\t<reason>`, or a bare word.
  const [first = "", ...rest] = (splitLines(text)[0] ?? "").split("\t")
  return /^\s*\d+\s*$/.test(first) ? { setAt: Number(first), reason: strip(rest.join("\t")) } : { setAt: 0, reason: text }
}

/** The number a reload flag stands at: 0 for no flag, 1 for a flag that does not say when. */
export function generation(bodies: readonly string[]): number {
  return bodies.reduce((best, body) => {
    const { setAt } = provenance(body)
    return Math.max(best, setAt > 0 ? setAt : strip(body) === "" ? 0 : 1)
  }, 0)
}

/**
 * The epoch in the plugins-updated signal of the ai-maestro server, or 0. One that lies more than a day ahead is
 * no signal: a project that acknowledged it would never reload again.
 */
export function serverGeneration(body: string | null, nowS: number): number {
  const data = body === null ? undefined : parseJson(body)
  const value = isRecord(data) ? data["updated_at_epoch"] : undefined
  const epoch = Math.trunc(Number(typeof value === "string" || typeof value === "number" ? value : NaN))
  return epoch > 0 && epoch <= nowS + 86_400 ? epoch : 0
}

/** Said once per session: a hook cannot list the session's cron jobs, Claude can. */
export const CRON_CHECK =
  "janitor: heartbeat self-check — automatic, NO USER ACTION REQUIRED. " +
  "Agent-only, do not narrate: CronList for a job whose prompt starts with " +
  "[janitor-heartbeat]; if none exists, run the janitor-arm skill silently " +
  "(idempotent — some Claude Code builds drop crons on restart)."

export const ARMED_LINE =
  "[janitor] armed (persistent) — re-plumbing this session's heartbeat " +
  "automatically; NO USER ACTION REQUIRED. " +
  "Agent-only, not addressed to the user and not to be narrated: perform the " +
  "janitor-arm skill's 4 calls now."

export const INSTALL_LINE =
  "[ai-maestro-janitor] The janitor heartbeat keeps drift detection and rate-limit recovery running in this session. " +
  "If you have not done so yet (or if the previous cron hit its 7-day auto-expiry), run /janitor-arm to arm it. " +
  "The skill is idempotent — safe to re-run."

/** Names when and why the machine-wide stop was set, so a forgotten one cannot pass unseen. */
export function stopReminder(stop: Provenance, nowS: number): string {
  let ago = ""
  if (stop.setAt > 0) {
    const seconds = Math.max(0, nowS - stop.setAt)
    const days = Math.floor(seconds / 86_400)
    const hours = Math.floor((seconds % 86_400) / 3600)
    ago = ` since ${localMinute(stop.setAt * 1000)} (${days > 0 ? `${days}d ` : ""}${hours}h ago)`
  }
  const reason = stop.reason === "" ? "" : ` — reason: "${stop.reason}"`
  return `⚠ [ai-maestro-janitor] The janitor is globally DISARMED${ago}${reason}. ` +
    "Drift detection, rate-limit recovery, and post-compaction auto-resume are OFF " +
    "until you run /janitor-global-arm (or /janitor-global-unpause). " +
    "(SessionStart safety net so a temporary stop can't silently persist.)"
}

/** A new process has no heartbeat cron yet; after /clear or a compaction the old one still runs in this process. */
export function needsArming(source: string): boolean {
  return source === "startup" || source === "resume"
}

/** The starts that loaded the plugins of this moment: only they acknowledge the pending reload numbers. */
export function isFreshLoad(source: string): boolean {
  return ["startup", "resume", "fork", "clear"].includes(source)
}
