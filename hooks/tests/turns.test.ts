import { expect, test } from "claude-code/testing"

import prompts from "../../tests/fixtures/mod-parity/turns/UserPromptSubmit"
import stops from "../../tests/fixtures/mod-parity/turns/Stop"
import failures from "../../tests/fixtures/mod-parity/turns/StopFailure"
import starts from "../../tests/fixtures/mod-parity/turns/SubagentStart"
import ends from "../../tests/fixtures/mod-parity/turns/SubagentStop"
import { World, type Case, type Run } from "./turns-world"

// Parity of hooks/turns with the nine Python hooks it replaces (TRDD-HYHUEHDK). Every case was played through the
// real Python hooks by scripts_dev/record-turns.py; here the same event goes through the mod, on the same files, and
// the answer and every file left behind must be the same. A difference that is meant stands in `expected`.

// ---------------------------------------------------------------- what may differ, and nothing else

type Expected = { answer: Run["answer"]; written: Record<string, string | null>; started: string[][] }

const FAILURE_LOG = "/.janitor/logs/stop-failure.log"

/** Turns the recording into what the mod must do. Each entry is a decision, listed in the report of the card. */
function expected(run: Run): Expected {
  const written = { ...run.written }
  let { started } = run
  // The mod starts no Python after a rate limit: the daemon reads the marker both sides write and switches the account.
  if (started.some(argv => argv.some(arg => arg.endsWith("rotator.py")))) {
    started = started.filter(argv => !argv.some(arg => arg.endsWith("rotator.py")))
    for (const [path, text] of Object.entries(written)) if (path.endsWith(FAILURE_LOG)) {
      written[path] = (text ?? "").replace("rate limit: fired detached rotator auto (rotate away only; cap learning is off, TRDD-AWIWXJIG)", "rate limit: account recovery handed to the daemon (recovery-requested.ts)")
    }
  }
  return { answer: run.answer, written, started }
}

// ---------------------------------------------------------------- comparing

const stampToEpoch = (stamp: string): string => String(Date.parse(stamp.replace(/([+-]\d\d)(\d\d)$/, "$1:$2")) / 1000)
const PLUGIN_ROOT_RE = /[^\s"',:]*(?=\/scripts\/(?:shield_hook|gitignore_guard|auto_commit_cli)\.py)/g

/** Texts that say the same: the time a log line was written, the plugin folder and the time zone are not compared. */
const plain = (text: string): string => text
  .replace(/^\[\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d{4}\]/gm, "[time]")
  .replace(/\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d{4}/g, stampToEpoch)
  .replace(PLUGIN_ROOT_RE, "<plugin>")
  .replace(/^Plugin root: \S+$/m, "Plugin root: <plugin>")

/**
 * A file as it is compared: letter by letter, with two exceptions that are compared field by field. Python writes
 * 1800000000.0 where JavaScript writes 1800000000 (rotator_alert reads both alike), and the gate stamp, which no
 * Python reads, holds its file times in another unit.
 */
function comparable(path: string, text: string | null): unknown {
  if (text === null) return null
  if (path.endsWith("/auth-failed.json")) return JSON.parse(text)
  if (!path.endsWith("/precommit-gate-check.json")) return plain(text)
  const stamp = JSON.parse(text)
  const mark = (sig: unknown): unknown => (typeof sig === "string" && sig.includes(":") ? `file of ${sig.split(":")[1]} bytes` : sig)
  return { ...stamp, sig: mark(stamp.sig), gitignore_sig: mark(stamp.gitignore_sig) }
}

const entries = (written: Record<string, string | null>): [string, unknown][] => Object.entries(written).sort(([a], [b]) => (a < b ? -1 : 1)).map(([path, text]) => [path, comparable(path, text)])

function changedTexts(before: Map<string, string>, after: Map<string, string>, touched: ReadonlySet<string>): Record<string, string | null> {
  const out: Record<string, string | null> = {}
  for (const [path, text] of after) if (before.get(path) !== text || touched.has(path)) out[path] = text
  for (const path of before.keys()) if (!after.has(path)) out[path] = null
  return out
}

const program = (argv: string[]): string[] => argv.map(plain)

function play(one: Case) {
  // The runs of one case share the module, its files and one clock.
  test(`${one.event}: ${one.name}`, { timeoutMs: 20_000 }, async ($, on) => {
    const world = new World()
    world.env = one.env
    world.project = one.project
    world.put(one.project, { dir: true })
    const clock = world.stub(on, (one.runs[0] as Run).now * 1000)
    on(`classic.${one.event}` as "classic.Stop", () => ({}))
    for (const run of one.runs) {
      await clock.set(run.now * 1000)
      world.apply(run.change)
      world.git = run.git
      world.memgrep = run.memgrep
      world.shown = []
      world.started = []
      const before = world.texts()
      const flag = [...world.files.keys()].filter(path => path.endsWith("/rate-limited.flag"))
      const marks = new Map(flag.map(path => [path, world.files.get(path)?.version]))
      const answer: any = await ($.classic as any)[one.event](run.payload)
      await clock.settle()
      const want = expected(run)

      expect(answer.block, "block").toBe(want.answer.block)
      expect(answer.suppressOriginalPrompt, "the prompt is kept out of the transcript").toBe(want.answer.block === undefined ? undefined : true)
      expect(answer.additionalContext?.map(plain), "added context").toEqual(want.answer.context?.map(plain))
      expect(answer.sessionTitle, "title").toBe(want.answer.title)
      expect(world.shown.join("\n"), "shown to the person only").toBe(want.answer.shown ?? "")
      const touched = new Set(flag.filter(path => world.files.get(path)?.version !== marks.get(path)))
      expect(entries(changedTexts(before, world.texts(), touched)), "files").toEqual(entries(want.written))
      expect(world.started.map(child => program(child.argv)), "programs started").toEqual(want.started.map(program))
      expect(world.surprises, "calls without a recorded answer").toEqual([])
      expect(world.direct, "files written in place").toEqual([])
      expect([...world.files.keys()].filter(path => /\.tmp\.|\.modlock$/.test(path)), "files left over").toEqual([])
      expect(world.debug.filter(line => line.includes("failed")), "steps that failed").toEqual([])
    }
  })
}

for (const one of [...prompts, ...stops, ...failures, ...starts, ...ends] as unknown as Case[]) play(one)
