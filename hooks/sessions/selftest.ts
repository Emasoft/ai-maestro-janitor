import { isRecord, parseJson, sha256 } from "./python"

// Does the context snapshot of the status line still have the form the context guard reads? A wrong window there once
// made the guard compact a healthy session (scripts/lib/harness_selftest.py: probe_context_snapshot_schema).

export const SEEN = "harness-selftest-seen"
export const FINDING = { sev: "HIGH", code: "HARNESS-DRIFT", src: "harness-selftest" }

const isInt = (value: unknown): value is number => typeof value === "number" && Number.isInteger(value)

/** What is wrong with the snapshot, or null. No file and a half-written file are both fine: the guard skips them. */
export function snapshotProblem(text: string | null): string | null {
  const data = text === null ? undefined : parseJson(text)
  if (!isRecord(data)) return null
  const { pct, tokens, window } = data
  const problems: string[] = []
  if (!isInt(pct)) problems.push("pct missing/non-int")
  if ("tokens" in data && !(isInt(tokens) && tokens >= 0)) problems.push("tokens non-int/negative")
  if ("window" in data && !(isInt(window) && window > 0)) problems.push("window absurd (not a positive int)")
  if (isInt(tokens) && isInt(window) && tokens > window) problems.push("tokens > window (the 2.1.208 window-reset signature)")
  if (problems.length === 0) return null
  return `context snapshot schema broke: ${problems.join(", ")} — the CC 2.1.208-class ` +
    "anomaly that makes the context guard fire /compact on a bogus number"
}

/** Names the failure, so the same one is said once and a new one again. */
export function digest(message: string): Promise<string> {
  return sha256(`${FINDING.code}\0${message}\0`)
}

export function driftLine(message: string): string {
  return "⚠ [ai-maestro-janitor] harness self-test: 1 Claude Code " +
    `compatibility probe(s) FAILED — ${message}. The janitor may be silently degraded — ` +
    "run /janitor-findings, and check the CC changelog for a breaking release."
}
