---
trdd-id: WC4CCTLO
title: Make every agent create worktrees with git twig
column: dev
status: tasked
created: 2026-12-25T00:36:20+0100
updated: 2026-12-25T01:33:34+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: user
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-25T00:36:20+0100
---

# Make every agent create worktrees with git twig

Owner order, 2026-12-25 (verbatim): "worktrees are using too much disk space. let's make the janitor force all agents to use twig."

## Facts checked 2026-12-25
- git-twig 0.9.0 (npm, prebuilt, no install scripts) is installed on the owner machine. A trial worktree of this repository shared all 3065 tracked files (APFS CoW), took 3.6 s, had a clean status, and was removed with git twig remove.
- Twig shares tracked files only, about 42 MB per worktree here. Rust build output and Python environments are not shared: they are the larger part of the big worktrees. TRDD-3Q2S97DT owns reclaiming build output.
- A WorktreeCreate hook covers --worktree, EnterWorktree, isolated subagents, workflows and background sessions. It does not run for git worktree add through Bash, nor for a plugin hook with --worktree plus --tmux.
- With a WorktreeCreate hook, Claude Code no longer handles .worktreeinclude, and no longer removes the clean worktree of a finished subagent. Without our own cleanup the hook would use more disk, not less.
- bg_launch.make_worktree calls git worktree add for janitor jobs.

## Decisions
1. Worktree creation by the harness goes through git twig new, at the same path, branch name and base as the default behaviour.
2. A Bash git worktree add by any agent is refused with the equivalent git twig new command. Other worktree subcommands stay allowed.
3. When twig is missing or fails before registering, stock git is used and the user is told once. Worktree creation must never break because of twig.
4. The janitor never installs twig by itself.
5. A finished subagent worktree is removed only when it has no changed or untracked files, no new commits and no lock.
6. A setting turns the feature off; the default is on.

## Acceptance
- [ ] Harness-created worktrees use copy-on-write, seen in a live session
- [ ] Base branch, branch name, path and .worktreeinclude match the default behaviour, each with a test
- [ ] Bash git worktree add is refused with the twig command; list, remove and prune pass
- [ ] Missing or failing twig falls back to stock git, with a test
- [ ] Clean finished subagent worktrees are removed; one with work is kept, with tests
- [ ] bg_launch.make_worktree uses twig with the same fallback
- [ ] README and settings text describe the feature and its limit (tracked files only)
- [ ] Two checkouts of one repository build in turn, each runs its own program, with old and new source dates, with a test
- [ ] The chosen disk is never the physical disk that holds `/`, and the choice stays the same between runs, with tests
- [ ] Missing, read-only or nearly full disk: cargo is refused with a clear message and nothing is written to the main disk, with a test
- [ ] A target folder setting of the user or project is respected, and git status stays clean, with tests
- [ ] Space used before and after, measured on this repository with two worktrees
- [ ] The adapted skill is shipped and passes the skill checks

## Approval log

- 2026-12-25T00:36:20+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Rust target folders on a disk that is not the main one

Owner order, 2026-12-25 (verbatim): "add to the TRDD card of the git-twig task the instructions to also optimize the space used by rust target folders (both in root project folders and in worktrees) by using a shared target folder on an external ssd removable disk (or any disk that is not the main physical disk), adapting this skill file: `design_dev/skills-drafts/rust-twig-worktree.md`." (absolute path in the order shortened to the project-relative one)
Measured 2026-12-25 on cargo 1.100 with two tiny checkouts: with ONE shared target-dir (or one shared build-dir) Cargo treated the worktree as already built and ran the MAIN checkout program, exit 0, no warning, because the worktree source was older than the last build. After a touch it built the worktree program, and then main ran the WORKTREE program. A single folder used by two checkouts therefore gives wrong programs and wrong test results.
Instruction 1, layout: one shared ROOT on the other disk, one subfolder per checkout: `<disk>/cargo-targets/<repo name>-<hash of the common git dir>/<checkout hash>/`. The repo hash prevents two projects with the same name from colliding. Measured: separate folders per checkout gave the right program in both, also with an old source date.
Instruction 2, sharing the space: seed the subfolder of a new worktree with an APFS clone (`/bin/cp -Rcp`; GNU cp has no -c) of the subfolder of the main checkout, then touch every tracked Rust source, build script and manifest of the worktree. Measured: a clone with old source dates ran the MAIN program again; after the touch it ran the right one. No clone support on that disk: no seed, a normal first build. Never clone while a build holds the lock.
Instruction 3, choosing the disk: resolve each writable mount to its PHYSICAL disk and leave out the one that holds `/`; a name list under /Volumes is not enough (/Volumes/Recovery is on the main disk here). Leave out read-only, network, Time Machine and disk-image mounts. Prefer APFS, then the most free space, with at least 5 GB free. Allow an override setting. Remember the choice per repository, because picking the freest disk every time would scatter copies over several disks.
Instruction 4, configuration: a worktree under `.claude/worktrees/` also reads the `.cargo/config.toml` of the main checkout (measured), so that file alone cannot give each checkout its own folder with target-dir. Set CARGO_TARGET_DIR per checkout for agent commands, or write an untracked config per checkout. Never edit a tracked `.cargo/config.toml`, never edit `~/.cargo/config.toml`, and never override a CARGO_TARGET_DIR that the user or project set. Keep git status clean through `.git/info/exclude`.
Instruction 5, disk missing or nearly full: when the remembered disk is not mounted, not writable or under 5 GB, do not build on the main disk instead. Refuse the cargo build with a message that names the disk. On a machine that never had another disk, leave Cargo as it is.
Instruction 6, existing target folders in main checkouts and worktrees: only list them with their sizes. Deleting them waits for the owner answer, and never happens while a build runs or a program inside is in use. Keep `scripts/memgrep/target/installed-memgrep-marker`.
Instruction 7, growth: remove the subfolder of a checkout when its worktree is gone, and report the size of the root. No `cargo clean` on the shared root. TRDD-3Q2S97DT owns the reclaim policy.
Instruction 8, callers of the old path in this repository: tests/conftest.py (1270, 1299), tests/test_autorecall_hook.py:64, tests/test_wikimem_fixture.py:48, scripts/memgrep/build.sh, stage.sh, scripts/lib/temp_sweep.py and scripts/lib/memory_content_precheck.py:1463.
Changed from the draft skill: worktrees stay inside the project (owner rule 2026-12-09), not beside it; repositories may themselves be on an external disk; the .env symlinks are left out, because `.worktreeinclude` already covers local files; one folder per checkout replaces one folder for all; the last rule of the draft is garbled and was rewritten.
Conflict to settle with the owner: the global rule `cargo-target-dir.md` (2026-12-07) says one target folder inside the project. This newer order replaces that part; the rule text must be updated when this ships.
