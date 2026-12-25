import { agentWriterGuard } from "./agent-writer"
import { bashSafety } from "./bash-safety"
import { field, type Answer, type Call, type Io, type Note } from "./io"
import { registerThreads } from "./gh-register"
import { mcpSanitizer } from "./mcp-sanitizer"
import { pkgGuard } from "./pkg-guard"
import { editSafety, memoryCorrection, memoryLint } from "./post-edit"
import { publishLock } from "./publish-lock"
import { releaseAge } from "./release-age"
import { tokenBudget, type Meter } from "./token-budget"
import { wikimemPath } from "./wikimem-path"
import { worktreeTwig } from "./worktree-twig"

// The janitor's guards of a tool call, in order, and how their answers become one: a deny wins over an ask, an ask
// over nothing, and every note is kept. A deny ends the run, since nothing a later guard says could change it. A guard
// that throws is reported and passed over; the others still decide.

const EDITS = ["Edit", "Write", "MultiEdit", "NotebookEdit"]
type Guard = { name: string; tools: readonly string[] | null; ask: (io: Io, call: Call, meter: Meter) => Promise<Answer> }
/** In running order. The one that uses the network is last: a deny spares it. */
export const GUARDS: readonly Guard[] = [
  { name: "bash-safety", tools: ["Bash"], ask: bashSafety },
  { name: "wikimem-path", tools: [...EDITS, "Bash"], ask: wikimemPath },
  { name: "agent-writer", tools: ["Bash"], ask: agentWriterGuard },
  { name: "worktree-twig", tools: ["Bash"], ask: worktreeTwig },
  { name: "publish-lock", tools: EDITS, ask: publishLock },
  { name: "pkg-guard", tools: ["Bash", "Edit", "Write"], ask: pkgGuard },
  { name: "token-budget", tools: null, ask: tokenBudget },
  { name: "release-age", tools: ["Bash"], ask: releaseAge },
]

export type Verdict = { decision?: "ask" | "deny"; reason?: string; context: string[] }
/** Told the name of a guard that threw, and what it threw. */
export type OnBroken = (guard: string, err: unknown) => void

export async function judge(io: Io, call: Call, meter: Meter, onBroken: OnBroken, guards: readonly Guard[] = GUARDS): Promise<Verdict> {
  const context: string[] = []
  const asks: string[] = []
  for (const { name, tools, ask } of guards) {
    if (tools !== null && !tools.includes(call.tool)) continue
    try {
      const answer = await ask(io, call, meter)
      if (answer.context) context.push(answer.context)
      if (answer.decision === "deny") return { decision: "deny", reason: answer.reason ?? "", context }
      if (answer.decision === "ask") asks.push(answer.reason ?? "")
    } catch (err) {
      onBroken(name, err)
    }
  }
  return asks.length > 0 ? { decision: "ask", reason: asks.join("\n"), context } : { context }
}

export type Checked = { context: string[]; output?: string; logs: string[] }

/** What the checks of a call that has run have to say. `response` is the output as Claude would read it. */
export async function check(io: Io, call: Call, response: unknown, onBroken: OnBroken): Promise<Checked> {
  const out: Checked = { context: [], logs: [] }
  const run = async (name: string, ask: () => Promise<Note | void>): Promise<void> => {
    try {
      const note = await ask()
      if (!note) return
      if (note.context) out.context.push(note.context)
      if (note.output !== undefined) out.output = note.output
      if (note.log) out.logs.push(note.log)
    } catch (err) {
      onBroken(name, err)
    }
  }
  if (EDITS.includes(call.tool)) {
    await run("edit-safety", () => editSafety(io, call))
    if (call.tool !== "NotebookEdit") {
      await run("memory-correction", () => memoryCorrection(io, call))
      await run("memory-lint", () => memoryLint(io, call))
    }
  } else if (call.tool.startsWith("mcp__")) await run("mcp-sanitizer", () => mcpSanitizer(io, call.tool, response))
  else if (call.tool === "Bash" && field(call.input, "command").includes("gh")) await run("gh-register", () => registerThreads(io, call, response))
  return out
}
