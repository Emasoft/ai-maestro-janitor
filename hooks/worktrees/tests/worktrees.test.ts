import { expect, test } from "claude-code/testing"

import { branchFor, folderFor, isolate, isOn, MAX_INCLUDED, parseStatus, parseWorktrees, reached, release, status, VCS, type Host, type Ran, type Seen } from "../logic"
import { forgetNotice, register, worktreesIsolate, worktreesRelease, worktreesStatus } from "../register"

// The worktrees group (TRDD-WC4CCTLO). The decisions run over a fake host whose git answers by rule: each rule matches
// the words after `/usr/bin/env <git> -c core.hooksPath=/dev/null`. The same decisions ran against real git and
// git-twig 0.9.0 in throwaway repositories (tests_dev/twig-probe/real.ts, 31 checks), and with a real Claude Code
// session (the live check of the report). Run: scripts/run_secret_shield_tests.py --mod worktrees.

const GIT = "/usr/bin/git"
const TWIG = "/opt/homebrew/bin/git-twig"
const ROOT = "/r"
const ORIGIN = "a".repeat(40)
const LOCAL = "b".repeat(40)
const NOW = 1_800_000_000_000
const PATH1 = `${ROOT}/.claude/worktrees/agent-a1`
const ok = (stdout = "", stderr = ""): Ran => ({ exitCode: 0, stdout, stderr })
const no = (stderr = ""): Ran => ({ exitCode: 1, stdout: "", stderr })
type Rule = [RegExp, Ran | ((argv: string[], init: any) => Ran)]
type Row = { path: string; head: string; branch?: string; locked?: string }

function record(rows: readonly Row[]): string {
  return rows.map(r => [`worktree ${r.path}`, `HEAD ${r.head}`, r.branch === undefined ? "detached" : `branch refs/heads/${r.branch}`, ...(r.locked === undefined ? [] : [r.locked === "" ? "locked" : `locked ${r.locked}`])].join("\0") + "\0\0").join("")
}

/** A repository at /r with an origin whose default branch is main, fetched a moment ago. */
function fake(o: { option?: string; twig?: string | null; rules?: Rule[]; files?: Record<string, Seen>; texts?: Record<string, string>; rows?: Row[]; copyFails?: string[]; config?: string } = {}) {
  const rows: Row[] = o.rows ?? [{ path: ROOT, head: LOCAL, branch: "main" }]
  const calls: { argv: string[]; init: any }[] = []
  const copied: string[] = []
  const words = (argv: readonly string[]): string => (argv[0] === "/usr/bin/env" ? argv.slice(4) : argv).join(" ")
  const base: Rule[] = [
    [/^rev-parse --path-format=absolute --git-common-dir$/, ok(`${ROOT}/.git\n`)],
    [/^worktree list --porcelain -z$/, () => ok(record(rows))],
    [/^remote$/, ok("origin\n")],
    [/^symbolic-ref --quiet refs\/remotes\/origin\/HEAD$/, ok("refs/remotes/origin/main\n")],
    [/^rev-parse --verify --quiet refs\/remotes\/origin\/main\^\{commit\}$/, ok(`${ORIGIN}\n`)],
    [/^rev-parse --verify --quiet HEAD\^\{commit\}$/, ok(`${LOCAL}\n`)],
    [/^config --local --name-only --list$/, ok(o.config ?? "core.bare\ncore.filemode\n")],
    [/^config --get core\.sshCommand$/, no()],
    [/^show-ref --verify --quiet refs\/heads\//, no()],
    [/^\/bin\/mkdir -p /, ok()],
    [/^-C \/r twig new /, (argv: string[]) => {
      rows.push({ path: argv[argv.length - 2]!, head: argv[argv.length - 1]!, branch: argv[argv.length - 3]! })
      return ok("", "git-twig: APFS CoW: verified tracked files\nPreparing worktree\n")
    }],
    [/fetch /, ok()],
    [/^update-ref -d /, ok()],
  ]
  const host: Host = {
    option: async () => o.option,
    variable: async name => (name === "PATH" ? "/usr/bin:/bin" : undefined),
    which: async name => (name === "git" ? GIT : o.twig === undefined ? TWIG : o.twig),
    run: async (argv, init) => {
      calls.push({ argv: [...argv], init })
      const said = words(argv)
      for (const [pattern, answer] of [...(o.rules ?? []), ...base]) if (pattern.test(said)) return typeof answer === "function" ? answer([...argv], init) : answer
      return no(`no rule for ${said}`)
    },
    stat: async path => o.files?.[path] ?? (path === `${ROOT}/.git/FETCH_HEAD` ? { kind: "file", isLink: false, mtimeMs: NOW - 60_000 } : null),
    copy: async (from, to) => {
      if (o.copyFails?.includes(from)) throw new Error("EACCES")
      copied.push(`${from} -> ${to}`)
    },
    readText: async path => {
      const text = o.texts?.[path]
      if (text === undefined) throw new Error(`${path} failed: ENOENT`)
      return text
    },
    now: async () => NOW,
  }
  return { host, calls, copied, rows, said: () => calls.map(c => words(c.argv)) }
}

const ask = (name = "agent-a1", baseRef: "fresh" | "head" = "fresh") => ({ name, from: ROOT, for: "agent" as const, agentId: "a1", base: baseRef })
const dir: Seen = { kind: "dir", isLink: false, mtimeMs: 0 }
const file: Seen = { kind: "file", isLink: false, mtimeMs: 0 }

// ---------- isolate ----------

test("names: a slash of the name is a plus in the folder, and the branch is worktree- and the folder, as the engine names them", () => {
  expect([folderFor("agent-a2b576dcb87245fe7"), branchFor("agent-a2b576dcb87245fe7")]).toEqual(["agent-a2b576dcb87245fe7", "worktree-agent-a2b576dcb87245fe7"])
  expect([folderFor("a/b"), branchFor("a/b")]).toEqual(["a+b", "worktree-a+b"])
})

test("the setting: on unless it says no", () => {
  expect([undefined, "", "true", "1", "on", "yes"].map(isOn)).toEqual([true, true, true, true, true, true])
  expect(["false", "0", "off", "no", " FALSE "].map(isOn)).toEqual([false, false, false, false, false])
})

test("fresh: git twig makes it at .claude/worktrees/<name> on worktree-<name> from origin's default branch, with --no-track -b", async () => {
  const f = fake()
  const out: any = await isolate(f.host, ask())
  expect(out.kind).toBe("made")
  expect(out.result).toEqual({ path: PATH1, vcs: VCS, branch: "worktree-agent-a1", revision: ORIGIN })
  const make = f.calls.find(c => c.argv.includes("twig"))!
  expect(make.argv).toEqual(["/usr/bin/env", GIT, "-c", "core.hooksPath=/dev/null", "-C", ROOT, "twig", "new", "--no-track", "-b", "worktree-agent-a1", PATH1, ORIGIN])
  expect(make.init.env.PATH).toBe("/opt/homebrew/bin:/usr/bin:/bin")
  expect(make.init.env.TWIG_TRACE).toBe("1")
  // The folder above it is there first: twig uses stock git for a missing one.
  expect(f.said().indexOf(`/bin/mkdir -p ${ROOT}/.claude/worktrees`)).toBeLessThan(f.said().findIndex(s => s.includes("twig new")))
  expect(out.note).toContain("APFS CoW: verified tracked files")
  // Fetched a minute ago: no fetch.
  expect(f.said().some(s => s.includes("fetch"))).toBe(false)
})

test("fresh, not fetched for a day: one fetch of the default branch, five seconds at most, ssh in batch mode", async () => {
  const f = fake({ files: { [`${ROOT}/.git/FETCH_HEAD`]: { kind: "file", isLink: false, mtimeMs: NOW - 25 * 3_600_000 } } })
  await isolate(f.host, ask())
  const fetches = f.calls.filter(c => c.argv.includes("fetch"))
  expect(fetches.length).toBe(1)
  expect(fetches[0]!.argv.slice(4)).toEqual(["-c", "gc.auto=0", "-c", "maintenance.auto=false", "fetch", "--quiet", "--no-tags", "origin", "main"])
  expect(fetches[0]!.init.timeoutMs).toBe(5_000)
  expect(fetches[0]!.init.env.GIT_SSH_COMMAND).toBe("ssh -o BatchMode=yes")
  expect(fetches[0]!.init.env.GIT_TERMINAL_PROMPT).toBe("0")
})

test("fresh: a fetch that fails or never ends leaves the cached ref", async () => {
  const f = fake({ files: { [`${ROOT}/.git/FETCH_HEAD`]: { kind: "file", isLink: false, mtimeMs: 0 } }, rules: [[/fetch /, () => { throw new Error("timed out") }]] })
  expect(((await isolate(f.host, ask())) as any).result.revision).toBe(ORIGIN)
})

test("fresh with no origin, or no cached origin/HEAD: the local HEAD, as the engine falls back", async () => {
  for (const rules of [[[/^remote$/, ok("")]], [[/^symbolic-ref /, no()]]] as Rule[][]) {
    const out: any = await isolate(fake({ rules }).host, ask())
    expect(out.result.revision).toBe(LOCAL)
  }
})

test("head: what the asking folder has checked out now", async () => {
  const f = fake()
  const out: any = await isolate(f.host, { ...ask(), from: `${ROOT}/sub`, base: "head" })
  expect(out.result.revision).toBe(LOCAL)
  expect(f.calls.find(c => c.argv.join(" ").includes("HEAD^{commit}"))!.init.cwd).toBe(`${ROOT}/sub`)
  expect(f.said().some(s => s.includes("origin"))).toBe(false)
})

test("the same name again: the existing worktree as it is, never made again nor reset", async () => {
  const f = fake({ rows: [{ path: ROOT, head: LOCAL, branch: "main" }, { path: PATH1, head: "c".repeat(40), branch: "worktree-agent-a1" }], files: { [PATH1]: dir } })
  const out: any = await isolate(f.host, ask())
  expect(out).toMatchObject({ kind: "reused", result: { path: PATH1, vcs: VCS, branch: "worktree-agent-a1", revision: "c".repeat(40) } })
  expect(f.said().filter(s => /twig|reset|checkout|update-ref|mkdir/.test(s))).toEqual([])
})

test("left to the engine, which makes it with stock git: off, no git checkout, a link on the way, a folder there, a branch there", async () => {
  const cases: [string, ReturnType<typeof fake>][] = [
    ["off", fake({ option: "false" })],
    ["not git", fake({ rules: [[/--git-common-dir$/, no("not a git repository")]] })],
    ["bare", fake({ rules: [[/--git-common-dir$/, ok("/srv/r.git\n")]] })],
    ["link", fake({ files: { [`${ROOT}/.claude`]: { kind: "dir", isLink: true, mtimeMs: 0 } } })],
    ["folder", fake({ files: { [PATH1]: dir } })],
    ["branch", fake({ rules: [[/^show-ref --verify --quiet refs\/heads\/worktree-agent-a1$/, ok()]] })],
  ]
  for (const [label, f] of cases) {
    const out: any = await isolate(f.host, ask())
    expect([label, out.kind, out.tell]).toEqual([label, "pass", undefined])
    expect([label, f.said().filter(s => s.includes("twig new"))]).toEqual([label, []])
  }
})

test("git twig missing: left to the engine, with a notice that says how to get it", async () => {
  const f = fake({ twig: null })
  const out: any = await isolate(f.host, ask())
  expect(out.kind).toBe("pass")
  expect(out.tell).toContain("git twig is not installed")
  expect(out.tell).toContain("npm install -g git-twig")
  expect(f.said().some(s => s.includes("twig") || s.includes("mkdir"))).toBe(false)
})

test("the repository's own config sets a filter, an include or an LFS program: left to the engine, which neutralises them", async () => {
  for (const key of ["filter.lfs.clean", "includeif.gitdir:~/x.path", "include.path", "lfs.customtransfer.x.path", "core.fsmonitor", "extensions.partialclone"]) {
    const out: any = await isolate(fake({ config: `core.bare\n${key}\n` }).host, ask())
    expect([key, out.kind]).toEqual([key, "pass"])
    expect(out.tell).toContain(key)
  }
})

test("twig fails before it registers anything: the branch it made goes, the engine makes the worktree, the person is told why", async () => {
  const f = fake({ rules: [[/twig new/, no("git-twig: stock Git: x\nfatal: could not lock config file")]] })
  const out: any = await isolate(f.host, ask())
  expect(out.kind).toBe("pass")
  expect(out.tell).toContain("fatal: could not lock config file")
  // Only while it still stands at the start this attempt gave it.
  expect(f.said()).toContain(`update-ref -d refs/heads/worktree-agent-a1 ${ORIGIN}`)
})

test("twig stops after it registered the worktree: a clean one at its start is used, any other is left alone and refused", async () => {
  const half = (clean: boolean): ReturnType<typeof fake> => {
    const f = fake({ rules: [
      [/twig new/, (argv: string[]) => { f.rows.push({ path: PATH1, head: ORIGIN, branch: "worktree-agent-a1" }); return no("interrupted") }],
      [/^status /, ok(clean ? "" : "?? half\0")],
    ] })
    return f
  }
  const whole: any = await isolate(half(true).host, ask())
  expect(whole.kind).toBe("made")
  const broken = half(false)
  const refused: any = await isolate(broken.host, ask())
  expect(refused.kind).toBe("deny")
  expect(refused.result.deny).toContain("git twig list")
  expect(broken.said().some(s => s.startsWith("update-ref") || s.includes("remove"))).toBe(false)
})

test(".worktreeinclude: gitignored files it names are copied; not one that git does not ignore, nor a bare name inside a wholly ignored folder", async () => {
  const f = fake({
    files: { [`${ROOT}/.worktreeinclude`]: file },
    texts: { [`${ROOT}/.worktreeinclude`]: ".env\nvendor/**/config.json\n" },
    rules: [
      [/^ls-files -z --others --ignored --exclude-from=\/r\/\.worktreeinclude$/, ok(".env\0notes.env\0node_modules/p/.env\0vendor/a/config.json\0sub/\0")],
      [/^check-ignore -z --stdin$/, (_argv: string[], init: any) => ok(init.stdin.split("\0").filter((n: string) => n !== "" && n !== "notes.env").join("\0") + "\0")],
      [/^ls-files -z --others --ignored --exclude-standard --directory$/, ok(".env\0node_modules/\0vendor/\0")],
    ],
  })
  const out: any = await isolate(f.host, ask())
  expect(f.copied).toEqual([`${ROOT}/.env -> ${PATH1}/.env`, `${ROOT}/vendor/a/config.json -> ${PATH1}/vendor/a/config.json`])
  expect(out.note).toContain("copied 2 file(s) named by .worktreeinclude")
  expect(out.tell).toBeUndefined()
})

test(".worktreeinclude: a file that cannot be copied is told to the person, and the worktree still stands", async () => {
  const f = fake({
    files: { [`${ROOT}/.worktreeinclude`]: file }, texts: { [`${ROOT}/.worktreeinclude`]: ".env\n" }, copyFails: [`${ROOT}/.env`],
    rules: [[/^ls-files -z --others --ignored --exclude-from/, ok(".env\0")], [/^check-ignore/, ok(".env\0")], [/--directory$/, ok(".env\0")]],
  })
  const out: any = await isolate(f.host, ask())
  expect(out.kind).toBe("made")
  expect(out.tell).toContain("1 failed")
})

test("reached: the engine's rule for a folder git ignores as a whole", () => {
  const wholly = ["node_modules/", ".claude/", "vendor/"]
  expect(reached(".env", wholly, [".env"])).toBe(true)
  expect(reached("node_modules/p/.env", wholly, [".env", "**/.env"])).toBe(false)
  expect(reached(".claude/skills/a.md", wholly, ["**/.claude/skills/*.md"])).toBe(true)
  expect(reached("vendor/x/config.json", wholly, ["**/config.json"])).toBe(false)
  expect(reached("vendor/x/config.json", wholly, ["vendor/**/config.json"])).toBe(true)
  expect(reached("node_modules/p/.env", wholly, ["# node_modules", "!node_modules"])).toBe(false)
  expect(MAX_INCLUDED).toBeGreaterThan(0)
})

// ---------- status ----------

function workRules(o: { status?: string; count?: string; locked?: string } = {}): { rules: Rule[]; rows: Row[]; files: Record<string, Seen> } {
  const rows: Row[] = [{ path: ROOT, head: LOCAL, branch: "main" }, { path: PATH1, head: ORIGIN, branch: "worktree-agent-a1", ...(o.locked === undefined ? {} : { locked: o.locked }) }]
  return {
    rows,
    files: { [PATH1]: dir },
    rules: [
      [/^rev-parse --path-format=absolute --show-toplevel$/, ok(`${PATH1}\n`)],
      [/^status --porcelain=v1 -z --untracked-files=all --ignore-submodules=none$/, ok(o.status ?? "")],
      [/^rev-parse --verify --quiet refs\/heads\/worktree-agent-a1$/, ok(`${ORIGIN}\n`)],
      [/^rev-list --count /, ok(`${o.count ?? "0"}\n`)],
      // A removal takes the worktree off the list, as git does.
      [/^-C \/r (?:twig|worktree) remove /, () => { rows.splice(rows.findIndex(r => r.path === PATH1), 1); return ok() }],
    ],
  }
}
const statusAsk = { path: PATH1, name: "agent-a1", vcs: VCS, since: ORIGIN }
const releaseAsk = { path: PATH1, name: "agent-a1", vcs: VCS, isDiscard: false, reason: "the subagent ended" }

test("status: a clean worktree holds nothing, at the revision it began from", async () => {
  const f = fake(workRules())
  expect(await status(f.host, statusAsk)).toEqual({ changes: [], unpublished: 0, revision: ORIGIN })
  // Commits that only HEAD or its own branch hold: every other branch, tag and remote is left out.
  expect(f.said()).toContain("rev-list --count HEAD refs/heads/worktree-agent-a1 --not --exclude=worktree-agent-a1 --branches --tags --remotes")
})

test("status: changed, untracked, renamed and conflicting files, and commits found on no other branch", async () => {
  const f = fake(workRules({ status: " M a.txt\0?? new.txt\0R  b2.txt\0b.txt\0UU c.txt\0A  d.txt\0 D e.txt\0", count: "2" }))
  expect(await status(f.host, statusAsk)).toEqual({
    changes: [
      { path: "a.txt", state: "modified" }, { path: "new.txt", state: "untracked" }, { path: "b2.txt", state: "added" }, { path: "b.txt", state: "deleted" },
      { path: "c.txt", state: "conflict" }, { path: "d.txt", state: "added" }, { path: "e.txt", state: "deleted" },
    ],
    unpublished: 2, revision: ORIGIN,
  })
})

test("status: a lock, a folder git cannot read or a failed git leave it unknown, which keeps it; one already gone holds nothing", async () => {
  expect(await status(fake(workRules({ locked: "mine" })).host, statusAsk)).toEqual({ unknown: "it is locked: mine" })
  const unreadable = workRules()
  unreadable.rules.unshift([/--show-toplevel$/, no()])
  expect("unknown" in (await status(fake(unreadable).host, statusAsk) as any)).toBe(true)
  const failed = workRules()
  failed.rules.unshift([/^rev-list /, no()])
  expect("unknown" in (await status(fake(failed).host, statusAsk) as any)).toBe(true)
  expect(await status(fake().host, statusAsk)).toEqual({ changes: [], unpublished: 0 })
  expect(await status(fake().host, { path: PATH1 })).toBeNull()
})

test("parse: worktree records with a lock, a detached HEAD and a prunable one", () => {
  const text = `worktree /r\0HEAD ${LOCAL}\0branch refs/heads/main\0\0worktree /r/w\0HEAD ${ORIGIN}\0detached\0locked\0\0worktree /r/x\0HEAD ${ORIGIN}\0prunable gitdir file points to non-existent location\0\0`
  expect(parseWorktrees(text)).toEqual([
    { path: "/r", head: LOCAL, branch: "refs/heads/main", locked: null, prunable: false },
    { path: "/r/w", head: ORIGIN, branch: null, locked: "", prunable: false },
    { path: "/r/x", head: ORIGIN, branch: null, locked: null, prunable: true },
  ])
  expect(parseStatus("")).toEqual([])
})

// ---------- release ----------

test("release of a clean worktree: git twig remove without --force, from the main checkout, then its branch while it holds nothing", async () => {
  const f = fake(workRules())
  const out = await release(f.host, releaseAsk)
  expect(out.result).toEqual({ isReleased: true })
  const removal = f.calls.find(c => c.argv.includes("remove"))!
  expect(removal.argv.slice(4)).toEqual(["-C", ROOT, "twig", "remove", PATH1])
  expect(removal.init.cwd).toBe(ROOT)
  expect(f.said()).toContain(`update-ref -d refs/heads/worktree-agent-a1 ${ORIGIN}`)
  expect(f.calls.some(c => c.argv.some(word => word === "--force" || word === "-f" || word === "-D"))).toBe(false)
})

test("release keeps a worktree with work: a changed or untracked file, a commit of its own, a lock, a refusal; discarding changes nothing", async () => {
  const cases: [string, ReturnType<typeof workRules>, boolean][] = [
    ["untracked", workRules({ status: "?? new.txt\0" }), false],
    ["commit", workRules({ count: "1" }), false],
    ["locked", workRules({ locked: "" }), false],
    ["discard", workRules({ status: " M a.txt\0" }), true],
  ]
  for (const [label, rules, isDiscard] of cases) {
    const f = fake(rules)
    const out: any = await release(f.host, { ...releaseAsk, isDiscard })
    expect([label, typeof out.result.kept]).toEqual([label, "string"])
    expect([label, f.said().filter(s => s.includes("remove") || s.startsWith("update-ref"))]).toEqual([label, []])
    if (isDiscard) expect(out.result.kept).toContain("never removes work by force")
  }
  const refused = workRules()
  refused.rules.unshift([/twig remove/, no("fatal: cannot remove a locked working tree")])
  const f = fake(refused)
  const out: any = await release(f.host, releaseAsk)
  expect(out.result.kept).toContain("cannot remove a locked working tree")
  expect(f.said().some(s => s.startsWith("update-ref"))).toBe(false)
})

test("release: the branch stays when it holds commits of its own or another worktree has it; without twig, git worktree remove; gone is released", async () => {
  const own = workRules()
  own.rules.unshift([/^rev-list --count refs\/heads\/worktree-agent-a1 /, ok("3\n")])
  const kept = fake(own)
  expect((await release(kept.host, releaseAsk)).note).toContain("holds commits of its own and stays")
  expect(kept.said().some(s => s.startsWith("update-ref"))).toBe(false)
  const plain = fake({ ...workRules(), twig: null })
  await release(plain.host, releaseAsk)
  expect(plain.calls.find(c => c.argv.includes("remove"))!.argv.slice(4)).toEqual(["-C", ROOT, "worktree", "remove", PATH1])
  expect((await release(fake().host, releaseAsk)).result).toEqual({ isReleased: true })
})

// ---------- the handlers ----------

/** A `$` that answers as a machine with git and no git twig, where /r is a repository. */
function engine(o: { twig?: boolean } = {}) {
  const logs: { text: string; to: string | undefined }[] = []
  const f = fake()
  const $: any = {
    env: { get: async (name: string) => ({ PATH: "/usr/bin:/bin", HOME: "/h" } as Record<string, string>)[name] },
    fs: {
      exists: async (path: string) => path === GIT || (o.twig === true && path === TWIG),
      stat: async (path: string) => {
        const seen = await f.host.stat(path)
        if (seen === null) throw new Error(`fs.stat failed: ENOENT`)
        return { ...seen, size: 0 }
      },
      copy: async () => undefined,
      read: async () => "",
    },
    process: { run: (argv: string[], init: any) => f.host.run(argv, init) },
    clock: { now: async () => NOW },
    ui: { log: (text: string, options?: { to?: string }) => { logs.push({ text, to: options?.to }) } },
  }
  return { $, logs, f }
}

test("handler: twig missing hands the ask to the engine and tells the person once a session; the rest goes to the debug log", async () => {
  forgetNotice()
  const { $, logs } = engine()
  const below: unknown[] = []
  const next = async (e: any) => { below.push(e); return { path: "/engine", vcs: "git" } as any }
  for (const name of ["agent-a1", "agent-a2"]) expect(await worktreesIsolate($, ask(name), next, {})).toEqual({ path: "/engine", vcs: "git" })
  expect(below.length).toBe(2)
  expect(logs.filter(l => l.to === undefined).map(l => l.text)).toEqual([expect.stringContaining("git twig is not installed")])
  expect(logs.filter(l => l.to === "debug").length).toBe(2)
})

test("handler: the setting in the plugin configuration, and its variable over it", async () => {
  forgetNotice()
  const { $, logs } = engine({ twig: true })
  let below = 0
  const next = async () => { below++; return { path: "/engine", vcs: "git" } as any }
  expect(await worktreesIsolate($, ask(), next, { worktree_twig_enabled: false })).toEqual({ path: "/engine", vcs: "git" })
  expect([below, logs.filter(l => l.to === undefined)]).toEqual([1, []])
  const made: any = await worktreesIsolate($, ask(), next, { worktree_twig_enabled: true })
  expect([below, made.vcs, made.path]).toEqual([1, VCS, PATH1])
  $.env.get = async (name: string) => (name === "CLAUDE_PLUGIN_OPTION_WORKTREE_TWIG_ENABLED" ? "false" : ({ PATH: "/usr/bin:/bin", HOME: "/h" } as Record<string, string>)[name])
  await worktreesIsolate($, ask("agent-a3"), next, { worktree_twig_enabled: true })
  expect(below).toBe(2)
})

test("handler: status passes on what is not this mod's; release answers itself and never asks the engine to remove", async () => {
  const { $ } = engine()
  let below = 0
  expect(await worktreesStatus($, { path: PATH1 } as any, async () => { below++; return { unknown: "engine" } as any })).toEqual({ unknown: "engine" })
  expect(below).toBe(1)
  expect(await worktreesRelease($, releaseAsk as any, async () => { below++; return { isReleased: true } as any })).toEqual({ isReleased: true })
  expect(below).toBe(1)
})

test("register: one hook per event, status and release only for the copies labelled twig, and each lets its event go on after a failure", () => {
  const rows: { event: string; matcher: any; onError: any }[] = []
  const on = (event: string, ...rest: any[]) => {
    const row = { event, matcher: rest.length > 1 ? rest[0] : null, onError: null as any }
    rows.push(row)
    return { catch: (handler: any) => { row.onError = handler } }
  }
  register(on as any, {} as any)
  expect(rows.map(r => [r.event, r.matcher])).toEqual([["vcs.isolate", null], ["vcs.status", { vcs: "twig" }], ["vcs.release", { vcs: "twig" }]])
  expect(rows.every(r => typeof r.onError === "function")).toBe(true)
})
