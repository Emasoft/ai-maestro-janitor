import { expect, test } from "claude-code/testing"

import { GUARDS } from "../guards/logic"
import { guardsPreToolUse } from "../guards/register"
import { twigCommand, worktreeTwig } from "../guards/worktree-twig"
import { world } from "./guards-world"

// The guard that refuses a Bash `git worktree add` and names the `git twig new` in its place (TRDD-WC4CCTLO).

const bash = (command: string): any => ({ tool: "Bash", tool_use_id: "t1", command })
const TWIG = { "/usr/bin/git-twig": "" }

test("the twig command for a git worktree add: global options, variables, wrappers, shells, substitutions and redirections", () => {
  const cases: [string, string][] = [
    ["git worktree add -b feat ../feat HEAD", "git twig new -b feat ../feat HEAD"],
    ["git -C main worktree add -b feat/x ../feat-x origin/main", "git -C main twig new -b feat/x ../feat-x origin/main"],
    ["git -c core.hooksPath=/dev/null --git-dir=.git -C /a/b worktree add --detach ../e", "git -c core.hooksPath=/dev/null --git-dir=.git -C /a/b twig new --detach ../e"],
    ["git --no-pager -P worktree add ../x", "git --no-pager -P twig new ../x"],
    ["GIT_TRACE=1 /usr/bin/git worktree add ../x", "GIT_TRACE=1 /usr/bin/git twig new ../x"],
    ["env -i git worktree add ../x", "env -i git twig new ../x"],
    ["cd /repo && git worktree add '../my tree' -b t", "git twig new '../my tree' -b t"],
    ["ls\ngit worktree add ../x", "git twig new ../x"],
    ["bash -c 'git worktree add ../x'", "git twig new ../x"],
    ["echo $(git worktree add ../x)", "git twig new ../x"],
    ["git worktree add ../x 2>&1 | tail -1", "git twig new ../x"],
    ["git worktree add ../x > /tmp/log", "git twig new ../x"],
  ]
  for (const [command, twin] of cases) expect([command, twigCommand(command)]).toEqual([command, twin])
})

test("no twig command where nothing adds a worktree: other subcommands, quoted text, twig itself", () => {
  for (const command of [
    "git worktree list", "git worktree list --porcelain", "git worktree remove ../x", "git worktree prune --dry-run", "git -C a worktree lock ../x",
    "echo git worktree add ../x", "git commit -m 'git worktree add'", "grep -rn 'worktree add' /repo/docs", "git twig new -b x ../x HEAD", "ls",
  ]) expect([command, twigCommand(command)]).toEqual([command, null])
})

test("refused with the twig command in its place where git twig is installed", async () => {
  let below = 0
  const r: any = await guardsPreToolUse(world({ files: TWIG }).$, bash("git -C /repo worktree add -b feat ../feat HEAD"), async () => { below++; return {} }, {})
  expect(r.deny).toStartWith("[worktree-twig] ")
  expect(r.deny).toContain("\n  git -C /repo twig new -b feat ../feat HEAD\n")
  expect(below).toBe(0)
})

test("passes where git twig is not installed, where the setting is off, and for list, remove and prune", async () => {
  const passes = async (command: string, w: ReturnType<typeof world>, options: any = {}): Promise<boolean> => {
    let below = 0
    const r: any = await guardsPreToolUse(w.$, bash(command), async () => { below++; return {} }, options)
    return r.deny === undefined && below === 1
  }
  expect(await passes("git worktree add ../x", world({}))).toBe(true)
  expect(await passes("git worktree add ../x", world({ files: TWIG }), { worktree_twig_enabled: false })).toBe(true)
  expect(await passes("git worktree add ../x", world({ files: TWIG, env: { CLAUDE_PLUGIN_OPTION_WORKTREE_TWIG_ENABLED: "false" } }), { worktree_twig_enabled: true })).toBe(true)
  for (const command of ["git worktree list", "git worktree remove ../x", "git worktree prune"]) expect([command, await passes(command, world({ files: TWIG }))]).toEqual([command, true])
})

test("git twig found by its folder when PATH is short, and a harmless command looks at no file", async () => {
  const io: any = {
    option: async () => undefined,
    variable: async (name: string) => (name === "HOME" ? "/h" : "/usr/bin"),
    stat: async (path: string) => (path === "/opt/homebrew/bin/git-twig" ? { kind: "file", size: 1, real: path } : null),
  }
  expect((await worktreeTwig(io, { tool: "Bash", input: { command: "git worktree add ../x" } })).decision).toBe("deny")
  const looked: string[] = []
  const quiet: any = { ...io, stat: async (path: string) => { looked.push(path); return null } }
  expect(await worktreeTwig(quiet, { tool: "Bash", input: { command: "git status" } })).toEqual({})
  expect(looked).toEqual([])
  expect(GUARDS.find(g => g.name === "worktree-twig")?.tools).toEqual(["Bash"])
})
