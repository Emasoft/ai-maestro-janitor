import type { Answer, Call, Io } from "./io"
import { count, isNotNo, lines, round, strip } from "./py"

// Speaks up when the running turn costs far more than it should (TRDD-KI24GR5Z), before the cost grows further:
//   hard      output, or cache writes after a miss, over a fixed budget: stop now. With token_budget_enforce the start
//             of one more subagent, the largest multiplier, is refused.
//   advisory  output far above this project's own recent turns: be terse, wrap up. There is no fixed number for it.
// Claude Code takes an injected note out of the transcript later, which breaks the prompt cache, so a tier that stays
// the same says nothing again; only a hard one does, every token_budget_repeat_s seconds (janitor#79).

const OUTPUT_HARD = 40_000
const CACHE_HARD = 75_000
/** A turn under this is never worth advice, whatever the history says (janitor#342). */
const MIN_ADVISORY = 10_000
/** The advisory bar stays under this part of the hard limit, or a history with a few huge turns would hide the tier. */
const HARD_CEILING = 0.75
const MIN_HISTORY = 8
const MAX_HISTORY = 200
const REPEAT_S = 600
/** Most records of the meter log are heartbeats, which do not count: read more only when the first part has too few. */
const TAILS = [64 * 1024, 1024 * 1024]

export type Usage = { output: number; cacheWrite: number }
export type Tier = "ok" | "advisory" | "hard"
/** What the main conversation's turn has used, this project's earlier turns once they were read, and the tier last seen. */
export type Meter = { turn: Usage | null; past: number[] | null; tier: Tier | null; at: number }
export const newMeter = (): Meter => ({ turn: null, past: null, tier: null, at: 0 })
/** A new turn of the main conversation. */
export function startTurn(meter: Meter): void { meter.turn = { output: 0, cacheWrite: 0 }; meter.past = null }

function median(values: readonly number[]): number {
  const s = [...values].sort((a, b) => a - b)
  const mid = Math.floor(s.length / 2)
  return s.length % 2 === 1 ? s[mid]! : (s[mid - 1]! + s[mid]!) / 2
}

/** The output from which a turn stands out: the highest of the 95th percentile, three robust deviations, four medians. */
export function advisoryBar(history: readonly number[], hard: number): number {
  const s = [...history].sort((a, b) => a - b)
  const mid = median(s)
  const spread = median(s.map(v => Math.abs(v - mid)))
  const bar = Math.max(s[Math.min(s.length - 1, round(0.95 * (s.length - 1)))]!, mid + 3 * 1.4826 * spread, mid * 4)
  return hard > 0 ? Math.min(bar, hard * HARD_CEILING) : bar
}

/** The output of each interactive turn in a piece of the meter log, oldest first. */
function samples(text: string): number[] {
  const out: number[] = []
  for (const line of lines(text)) {
    if (strip(line) === "") continue
    let record: unknown
    try { record = JSON.parse(line) } catch { continue } // the cut first line
    if (record === null || typeof record !== "object" || Array.isArray(record)) continue
    const { heartbeat = true, output = 0 } = record as { heartbeat?: unknown; output?: unknown }
    if (heartbeat) continue
    const value = typeof output === "string" ? (/^\s*[+-]?\d+\s*$/.test(output) ? Number(output) : NaN) : Math.trunc(Number(output ?? 0))
    if (value >= 0) out.push(value)
  }
  return out
}

async function history(io: Io): Promise<number[]> {
  const file = `${await io.root()}/.janitor/state/token-meter.jsonl`
  const size = (await io.stat(file))?.size ?? 0
  let found: number[] = []
  for (const tail of TAILS) {
    if (size === 0) break
    found = samples(await io.read(file, Math.max(size - tail, 0), Math.min(tail, size)).catch(() => ""))
    if (found.length >= MAX_HISTORY || tail >= size) break
  }
  return found.slice(-MAX_HISTORY)
}

/** In steps of 10k, so that two turns of like size carry the same text and share the cache. */
function about(tokens: number): string {
  const n = Math.floor(tokens / 10_000) * 10_000
  return n >= 1_000_000 ? `~${(n / 1_000_000).toFixed(1)}M` : `~${n / 1_000}k`
}

const CACHE_NOTE = "A cache-miss write happens once when the prompt prefix changes (an idle gap >5 min, or a recent compaction) and is billed at a TTL-tiered rate — ~1.25x for "
  + "a 5-minute cache entry (subagents, usage-credit sessions), ~2x for a 1-hour entry (the default for a subscription's main-conversation turn) — a one-time WRITE "
  + "cost, not standing context size. That write already happened and cannot be undone; see /janitor-token-report --live or the context-window % shown by the "
  + "context watchdog if you suspect the context itself is bloated."

/** Notes the tier; true when it is news: another tier than before, or a hard one that lasts. */
function isNews(meter: Meter, tier: Tier, now: number, repeat: number): boolean {
  if (repeat <= 0) return tier !== "ok"
  const lasts = tier === "hard" && meter.tier === "hard" && now - meter.at >= repeat
  if (tier === meter.tier && !lasts) return false
  meter.tier = tier
  meter.at = now
  return tier !== "ok"
}

export async function tokenBudget(io: Io, call: Call, meter: Meter): Promise<Answer> {
  const turn = meter.turn
  if (turn === null) return {} // no turn seen from its start: say nothing rather than guess
  if (!isNotNo(await io.option("TOKEN_BUDGET_ENABLED"), true)) return {}
  const hard = count(await io.option("TOKEN_BUDGET_TURN_OUTPUT_HARD"), OUTPUT_HARD)
  const cacheHard = count(await io.option("TOKEN_BUDGET_TURN_CACHE_CREATION_HARD"), CACHE_HARD)
  const overOutput = hard > 0 && turn.output >= hard
  const overCache = cacheHard > 0 && turn.cacheWrite >= cacheHard
  const floor = hard > 0 ? Math.min(MIN_ADVISORY, Math.trunc(hard * HARD_CEILING)) : MIN_ADVISORY
  // The log is read once a turn, and only for a turn that could stand out.
  if (!overOutput && turn.output > 0 && (overCache || turn.output >= floor)) meter.past ??= await history(io)
  const past = meter.past ?? []
  const bar = past.length >= MIN_HISTORY ? advisoryBar(past, hard) : 0
  const outputStands = overOutput || (bar > 0 && turn.output >= bar && (overCache || turn.output >= floor))
  const tier: Tier = overOutput || overCache ? "hard" : outputStands ? "advisory" : "ok"
  // "ok" is noted too, or a later rise would not be news.
  const news = isNews(meter, tier, Math.floor((await io.now()) / 1000), count(await io.option("TOKEN_BUDGET_REPEAT_S"), REPEAT_S))
  if (tier === "ok") return {}

  const signals = [...(outputStands ? [`output ${about(turn.output)}`] : []), ...(overCache ? [`cache-miss write ${about(turn.cacheWrite)}`] : [])].join("; ")
  if (tier === "hard" && (call.tool === "Task" || call.tool === "Agent") && isNotNo(await io.option("TOKEN_BUDGET_ENFORCE"), false)) {
    return {
      decision: "deny",
      reason: `[token-guard] STOP — token runaway (${signals}). Do NOT spawn another subagent (the biggest token multiplier). End this step, TaskStop any background subagents, and /compact before continuing. (Disable: CLAUDE_PLUGIN_OPTION_TOKEN_BUDGET_ENFORCE=false.)`,
    }
  }
  if (!news) return {}
  if (tier === "advisory") {
    return { context: `⚠ Token spike: this turn ${signals}. Be terse, wrap up the step, or compact — long output is billed at full price. Consider delegating remaining bounded work to a lean-worker subagent.` }
  }
  // A cache write is no matter of context size, so on its own it never leads to the advice to compact.
  if (!outputStands) return { context: `⚠⚠ TOKEN RUNAWAY: this turn ${signals}. ${CACHE_NOTE}` }
  return {
    context: `⚠⚠ TOKEN RUNAWAY: this turn ${signals}. STOP NOW — finish the current step, stop background subagents with TaskStop, and consider /compact. Sustained output burns subscription usage fastest. If bounded work remains, delegate it to a lean-worker subagent instead of continuing in this expensive turn.`
      + (overCache ? ` ${CACHE_NOTE}` : ""),
  }
}
