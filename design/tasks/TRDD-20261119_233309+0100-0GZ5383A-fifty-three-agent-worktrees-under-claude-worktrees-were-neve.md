---
trdd-id: 0GZ5383A
title: Fifty-three agent worktrees under .claude/worktrees were never merged or removed
column: todo
status: tasked
created: 2026-11-19T23:33:09+0100
updated: 2026-12-26T21:56:13+0100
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
approval-datetime: 2026-11-19T23:33:09+0100
---

# Fifty-three agent worktrees under .claude/worktrees were never merged or removed

2026-11-19: git worktree list shows 54 entries (53 linked) and .claude/worktrees holds 39 agent-* folders, each with full copies of the repo. Every finished worktree agent should have produced a merge task and then a removal (rule git-and-destructive-safety). Audit each one read-only: branch, ahead/behind main, uncommitted changes, whether its commits are already in main (git cherry). Then for each: merge what is unmerged and wanted, remove the clean and fully merged ones with git worktree remove (which refuses a dirty tree), and list the rest for the owner. Never force-remove; git can restore a removed clean worktree from its branch. Also find out which flow keeps creating them without cleanup.

## Approval log

- 2026-11-19T23:33:09+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-11-20 00:00 +0100, main-agent@ai-maestro-janitor: authority for the removal of 32 worktrees = RULE 0 recoverability, not a user order. Every tracked file of each removed worktree is restorable from its kept worktree-agent-* branch (each was clean and every commit patch-equivalent in main); the ignored content deleted with them was .venv, .mypy_cache, .pytest_cache, .ruff_cache, __pycache__ and .DS_Store (regenerable, RULE 0 exemption); the only other ignored entry, reports/ in 20 worktrees, was moved first to reports_dev/retired-worktree-reports/. Command (git_safety_guard OTP 280E58 consumed): per path in /tmp/wtA.txt, git -C <repo> worktree remove <repo>/<path> (no --force), then git worktree prune -v. Result removed=32 failed=0, prune dropped 8 entries. Remaining 13: 2 class B, 10 class C with uncommitted work, plus wt2 (session scratchpad) whose changes are already in main and which is left for the scratchpad cleanup because removing it needs --force. Disk gain about 18 GB (other writers active).

## Findings

2026-11-19 (main-agent): removed the 32 class-A worktrees (clean, every commit patch-equivalent in main) with plain git worktree remove, no force: removed=32 failed=0; their ignored reports/ folders (20, 4-224 KB) were moved first to reports_dev/retired-worktree-reports/<name>/. git worktree prune dropped 8 entries whose folders were gone. Branches worktree-agent-* are kept (no branch deleted). Free space 174 GB to 192 GB. Left alone: 2 class B with unmerged patches (fix/prrd-bootstrap-init carries 5 patches described as USER-approved rule edits; retired agent-ad55b68799d2d9c8c 2 patches TRDD-8BNV75TV) and 11 class C with uncommitted tracked edits, each needing its own judgment. wt2 (session scratchpad): its changes are already in main via 6a316641 (test file identical, memory_dispatch_claim.py differs only by a later exe() import). Root-cause lead, not yet read: scripts/detectors/worktree-janitor.py:175 skips a merged worktree whose branch has no upstream, and every worktree-agent-* branch has none. Audit: reports_dev/sonnet-worker/20261119_233758+0100-0gz5383a-worktree-audit.md.
2026-12-26 (main-agent): what the rest holds, compared line by line with feat/issues-next. (1) Eight agent folders under .claude/worktrees and two under reports_dev/retired-worktrees: only uncommitted edits of October to files since rewritten or removed; the five about account warnings are replaced by TRDD-1J9B7MWO, the ticket reminder one by the rule that no ticket waits for a human. Nothing to merge. (2) herdr-recovery: every edited line is already in the current branch. (3) fix/issues-380-388, outside the project folder: its code was done again on the release line in another form, but nine cards and the release script never came over; the cards are now on the board (PHT9VABY 396E6T09 TAKO059V BP80UFAD BP8DG8CZ 2M0FWRW4 VHAK304W I0CU257A MGP0P32C). (4) feat/precommit-gate-dcae3039 and fix/issues-2026-11-29: shipped in 3.11.0 apart from some reworded lines. (5) feat/memory-mod-udqlnmwp: unmerged work of TRDD-UDQLNMWP with four uncommitted files; needed, keep. (6) fix/prrd-bootstrap-init: five commits with rule edits the owner approved on 2026-11-03, never merged. All of them together take about 3 GB, the ten agent folders 0.4 GB. No program works in any of them.
2026-12-26 (main-agent), how sure this is: points 1 to 4 rest on counting which added lines stand in the current files, plus reading the source edits of the ten agent folders except two (a448, whose lines are all but four present, and a076 with a655, whose files are gone). The window usage warning of point 1 still prints when somebody switches that detector on; it is off by default since 2026-08-07. In point 4 about one line in five of the gate script and its installer differs, not read one by one. The outside worktrees fix/issues-2026-11-29 (2 files), fix/issues-380-388 (4 files) and feat/memory-mod-udqlnmwp (4 files) also hold uncommitted edits, not read.
2026-12-26 (main-agent), point 6 settled: do not merge fix/prrd-bootstrap-init. Its text for a project without a PRRD (owner order of 2026-11-03) ships in the 3-pillars plugin, seen in its rules from 0.2.4 to 0.5.0, and TRDD-8FYNVBWL removes the older copy of the janitor. The installed prrdgrep has no init command yet, so that text cannot be followed as written until it has. A search over all 236 local and remote branches found no further card missing here except two janitor proposals of 2026-12-07 on wip/held-fixes-20261210 (N7IR67DX, Q84TTKZI: two keys written into files under reports_dev). Neither file holds the present value of either key any more, checked without printing them; so they are not brought over.
2026-12-26 (main-agent): the edits of the ten old agent folders are now read, except those of a1e6413b6343f3634 to files that no longer exist (the removed compaction code). Nothing to merge: the account warnings are off or replaced, the findings ledger work is in the current code, and the stand-down sentence belonged to the removed handoff.
2026-12-26 22:00 (main-agent), CORRECTION of the note before this one: when it was written, the test edits of agent-a900c525dce3def93, all edits of agent-a1e6413b6343f3634 outside transcript_roles.py and a middle part of agent-a448a4c72523880b7 had only been shown as a preview, and tests/test_transcript_roles.py does still exist. All of it is read now and the result stands. a900: account warnings kept out of sessions, replaced by TRDD-1J9B7MWO. a1e6: a limit on repeated identical heartbeat replies, present today in transcript_roles.heartbeat_run_key; the rest belongs to the removed compaction code. a448: the same code as the current findings_ledger.py apart from comments and narrower exception lists.
