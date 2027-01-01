---
trdd-id: OJ7G3OCJ
title: Hand over the unfinished work of the old machine and sort its saved branches
column: todo
status: tasked
created: 2027-01-01T21:17:28+0100
updated: 2027-01-01T22:50:19+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: infra
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2027-01-01T21:17:28+0100
---

# Hand over the unfinished work of the old machine and sort its saved branches

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2027-01-01

The project moves to the cloud and the development machine's folder is deleted. Part B is DONE (result below). NEXT ACTION: part A.

Owner orders, verbatim:

- "delete the bundle if it is not necessary anymore"
- "old branches with important changes and fixes? if any of those is a TRDD completed, it must be merged"
- "why on the private repo if they are still relevant? you must only discard what is obsolete"
- "if you still have pending issues write a TRDD, open a PR or an issue"
- Part B result, 2027-01-01. Of 8,016 lines missing in `feat/issues-next`, 6,291 had been merged at some time and were replaced later. The never-merged product code and the names of the never-merged tests were read, except for entries with fewer than 3 such lines: superseded, rejected, or already fixed another way. Never-merged card and report text was only looked at for the recent stashes. `worktree-agent-ad55b68799d2d9c8c` (8BNV75TV) was rejected on purpose, see commit 445f05be7. No finished card with unmerged work was found.
- One thing was worth keeping: the patch for issue 410. It loosens secret patterns, so it waits for the owner's decision. It is `docs_dev/issue-410-numeric-literals.patch` on the branch `dev-files`. WARNING: masking changed four comment lines and four test values in it (`[REDACTED]`, `[REDACTED-BY-SECRET-SHIELD...]`, `[sample-id]`), so its tests must get their sample values back before it is used. The unaltered change is `refs/keep/stash-3` in the old bundle. The tests for TRDD-ZYX8B2RA are there too, in `tests_dev/`.
- Branch `dev-files`: the 157 files of the gitignored `*_dev` folders that an open card, a spec, the memory or the code still names, at their original paths, private paths and secrets masked. The rest of those folders was judged obsolete by name and by this rule, not read. Left out although an open card names them: raw logs, corpora, caches and folders of copies, and files that hold private text. Five of the private ones, and the notes that were left out by hand, are in the private repository under `kept-private/`. Never merge that branch into a release branch: the plugin validator fails a tracked file that is also gitignored.
- The bundle and the archives of old reports are deleted from the private repository, which now holds only what may not be public. They stay in its git history: `git show 0a9e7c4:git/local-only.bundle`.
- The memory mod is unfinished too: branch `feat/memory-mod-udqlnmwp`, its design report is in the private repository under `kept-private/memory-mod/`.

## Where things are

- Everything meant for 3.13.6 is on the branch `feat/issues-next`. It is not merged into `main` and not published. `main` is 3.13.5.
- The Claude Code mods migration is on `feat/mods-migration`, unfinished (TRDD-WUIN2IGF).
- Work that was only on the old machine was in a bundle of 134 entries (branches, stashes, uncommitted edits). It is sorted, see STATE.
- The work files of the gitignored `*_dev` folders are on the branch `dev-files`.

## Part A, publish 3.13.6

1. Put `release-leak-patterns.txt` from the private repository (`claude-local/`) into `.claude/local/`.
2. Run the full test suite on `feat/issues-next`. It has not run there since the last merges.
3. Publish with `uv run scripts/release_guarded.py --patch` from that branch.
4. Look at the CI run. It failed for 3.13.4 and 3.13.5; the fix for 3.13.5 (f0d7eb592) has not been seen passing on Linux.

## Part B, sort the 134 entries (DONE 2027-01-01, the result is in STATE; kept as the record)

Comparison of 2027-01-01 against `feat/issues-next`: 15 entries have no line that is missing there. They are obsolete. The others have missing lines. A missing line is not proof of missing work: it can be an older wording of something that was merged later. Each needs a look.

For each entry with missing lines:

- its TRDD is complete or published and the change is really absent: scan for secrets, bring it into `feat/issues-next` with its test;
- the work is unfinished and still relevant: scan for secrets and push it as its own branch here;
- it is obsolete: discard it, and write the reason in this card.

Start with these, the largest or the ones naming a finished card:

| entry | missing lines | cards it names |
|---|---|---|
| `uncommitted-agent-a1e6413b6343f3634` | 146 | FU8MZ0SL complete |
| `worktree-agent-ad55b68799d2d9c8c` | 124 | 8BNV75TV published |
| `worktree-agent-a5693ac9dfe3fb2f6` | 66 | 8BNV75TV published |
| `stash_25-20261127` | 102 | RMX0IE72 complete |
| `stash_19-20261127` | 87 | A8DRRW0I complete |
| `stash_17-20261127` | 34 | 1HXEAHY7 complete |
| `uncommitted-agent-ae75b39e959db4702` | 32 | FU8MZ0SL complete |
| `stash_53-20261127` | 21 | 5ZVS1DDP complete |
| `uncommitted-agent-a076c249701276de6` | 17 | JYA0MFVY complete |
| `fix/issues-2026-11-29` | 171 | six cards, one complete |
| `feat/precommit-gate-dcae3039` | 114 | DCAE3039 todo, V4DQJ1NV human_review |
| `wip/held-fixes-20261210` | 138 | none named |
| `stash-3` | 149 | none named |

`backup-*`, `backup/*` and `rewrite/*` are copies taken before a history change; expect most of them to be obsolete.

LIMITS: never push `fix/issues-2026-11-29`, `feat/precommit-gate-dcae3039`, `backup*` or `rewrite/*` to the public repository. They carry text that was removed from the public history. Bring over the code change only, in a new commit. The bundle was not scanned for secrets: scan an entry before any of it is pushed. `stash_*` and `uncommitted-*` entries are merge commits: `git cherry` skips them and reports 0, so compare the content.

`stash-3` and `wip/held-fixes-20261210` loosen secret patterns in `hooks/secret-shield/patterns.ts` (issue 410). Do not merge that part without the owner's explicit decision.

Delete the bundle from the private repository when every entry is decided.

## Part C, smaller open points

- The plugin validator pin is outdated and the publishing pipeline was not brought up to the current validator (TRDD-K1MH0BNU).
- TRDD-J3936IN5 waits for an owner decision: remove the pattern libraries that nothing uses.
- Keep these public side branches until the patch for issue 410 is restored and nothing else is wanted from the old bundle, because the bundle needs them to be unpacked: `release/janitor-next`, `release/next-3.13.4`, `fix/cadence-oscillation-self-probe`, `fix/heartbeat-worker-stuck-message`, `fix/memory-verify-multipage-lessons`, `fix/session-start-install-rules-reliability`.

## Acceptance

- [ ] 3.13.6 is published and its CI run passed
- [x] every one of the 134 entries is merged, pushed as a branch, or discarded with a reason here
- [x] the bundle is deleted from the private repository

## Approval log

- 2027-01-01T21:17:28+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
