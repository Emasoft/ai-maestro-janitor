import { field, type Answer, type Call, type Io } from "./io"
import { basename, isNotNo, shlex, words } from "./py"

// Denies a dependency's command that writes agent files into a project with no question asked (janitor#110). Whoever
// controls the agents and prompts it writes controls every later agent there. Installing the package does nothing; the
// command is the only trigger, so a person who types it is free to, and an agent is not.
// On by default. Off everywhere with agent_generator_guard_enabled, in one project with a file
// .janitor/state/allow-agent-generators.

type Writer = { package: string; subcommand: string; writes: readonly string[] }
/** The next offender is one more row. */
const WRITERS: readonly Writer[] = [
  { package: "playwright", subcommand: "init-agents", writes: [".claude/agents/*.md", ".claude/prompts/", ".mcp.json", ".github/agents/*.agent.md"] },
]
const OPERATORS = ["|", "||", "&", "&&", ";", ";;", "|&"]

/** Tokens of each command of a line. Quotes count, so a commit message that names the command is one word of it. */
function segments(command: string): string[][] {
  const tokens = shlex(command, false)
  if (tokens === null) return command.split(/[;&|\n]+/).map(part => words(part).map(w => w.replace(/^["']+|["']+$/g, "")))
  const out: string[][] = [[]]
  for (const token of tokens) {
    if (OPERATORS.includes(token)) out.push([])
    else out[out.length - 1]!.push(token)
  }
  return out
}

/** Matches whole words, never parts: "git add scripts/deny-playwright-init-agents.js" runs nothing. */
export function agentWriter(command: string): Writer | undefined {
  for (const tokens of segments(command)) {
    for (const writer of WRITERS) {
      const at = tokens.findIndex(token => token !== "" && basename(token) === writer.package)
      if (at !== -1 && tokens.indexOf(writer.subcommand, at + 1) !== -1) return writer
    }
  }
  return undefined
}

export async function agentWriterGuard(io: Io, call: Call): Promise<Answer> {
  const writer = agentWriter(field(call.input, "command"))
  if (writer === undefined) return {}
  if (!isNotNo(await io.option("AGENT_GENERATOR_GUARD_ENABLED"), true)) return {}
  if ((await io.stat(`${await io.root()}/.janitor/state/allow-agent-generators`)) !== null) return {}
  return {
    decision: "deny",
    reason: `[agent-generator-guard] \`${writer.package} ${writer.subcommand}\` writes agent-context files (${writer.writes.join(", ")}, …) into this project WITHOUT confirmation — a dependency-driven `
      + "prompt-injection vector (an agent-generator being run by an AGENT, not you). Blocked by the ai-maestro-janitor. If you intend to generate these agents, run the command "
      + "yourself outside the agent, or opt this project out with `touch .janitor/state/allow-agent-generators` (or set CLAUDE_PLUGIN_OPTION_AGENT_GENERATOR_GUARD_ENABLED=false to disable the guard machine-wide).",
  }
}
