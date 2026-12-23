// Pure logic of a turn that an API error ended (was scripts/hooks/on-stop-failure.py): what the event says,
// and the lines and records the daemon, the dispatcher, the report and the rotator read afterwards.
import { DATA_DIR_NAME, HARNESS_FLAGS, LEDGER } from "./data"
import { head, isRecord, parseObject, pyJson, pyStrip } from "./text"

export type Failure = { type: string; message: string }

/** Both spellings of the fields: the live event has `error`, the documentation once said `error_type`. */
export function failureOf(event: Readonly<Record<string, unknown>>): Failure {
  const type = event.error || event.error_type || "unknown"
  const message = event.last_assistant_message || event.error_message || ""
  return { type: head(String(type), 64), message: head(String(message), 300) }
}

export const eventLine = (failure: Failure, epoch: number): string => pyJson({ ts: epoch, error: failure.type, msg: failure.message }, { compact: true })

export const capturedLine = (failure: Failure): string =>
  `turn-ending API error captured (type=${failure.type}); dispatch will emit resume cue on next heartbeat fire`

/** A dead login is no window that resets: the log names the real way out. */
export const isLoginFailure = (type: string): boolean => type === "authentication_failed" || type === "oauth_org_not_allowed"
export const loginLine = (type: string): string =>
  `${type}: credential rejected \u2014 rotation (daemon's next tick) is the fix, not a window reset`

/** The finding of a billing error, which only a person can clear, as findings_ledger.record writes it. */
export const billingFinding = (epoch: number): string => pyJson({
  ts: epoch,
  sev: "HIGH",
  code: "STOP-FAILURE-BILLING",
  src: "stop-failure",
  ref: "-",
  msg: head("turn ended with billing_error \u2014 no window reset or rotation can clear this; human action needed", LEDGER.maxMsgChars),
}, { compact: true })

export const snapshotLine = (epoch: number, sum5h: number, sum7d: number, count: number): string =>
  pyJson({ ts: epoch, roll_5h: sum5h, roll_7d: sum7d, n: count }, { compact: true })

/** The marker the daemon turns into a login alarm: the account it was raised under, never a token. */
export function authFailedMarker(type: string, epoch: number, rotatorState: string | null): string {
  const state = parseObject(rotatorState) ?? {}
  const live = typeof state.live_email === "string" ? state.live_email : null
  const slots = isRecord(state.slots) ? state.slots : {}
  const slot = live !== null && isRecord(slots[live]) ? slots[live] : {}
  return pyJson({ ts: epoch, kind: type, live_email: live, live_exp: epochOf(slot.expires_at) })
}

/** Seconds since the epoch, from seconds or milliseconds; null for anything else. */
const epochOf = (raw: unknown): number | null => (typeof raw !== "number" ? null : raw > 1e12 ? raw / 1000 : raw)

export type RotatorEnv = { home: string; pluginData: string | undefined }

/** The places the rotator keeps its state, in the order rotator._rotator_root tries them. */
export function rotatorRoots(env: RotatorEnv): { canonical: string; legacy: string } {
  const raw = pyStrip(env.pluginData ?? "")
  const data = raw.includes(DATA_DIR_NAME) ? raw : `${env.home}/.claude/plugins/data/${DATA_DIR_NAME}`
  return { canonical: `${data}/oauth-rotator`, legacy: `${env.home}/.claude/account-rotator` }
}

export type HarnessEnv = Readonly<Record<string, string | undefined>>

/** The agent id to resume through the ai-maestro CLI, or null outside such an agent. */
export function harnessAgent(env: HarnessEnv): string | null {
  const isOn = (value: string | undefined): boolean => ["1", "true", "yes", "on"].includes(pyStrip(value ?? "").toLowerCase())
  const id = pyStrip(env["AMP_AGENT_ID"] ?? "")
  const isAgent = HARNESS_FLAGS.some(flag => isOn(env[flag])) || id !== "" || pyStrip(env["AID_AUTH"] ?? "") !== ""
  return isAgent && id !== "" ? id : null
}
