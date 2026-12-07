---
trdd-id: 3Q2S97DT
title: Safe worktree retirement and build-output reclaim under an owner-approved policy
column: todo
status: tasked
created: 2026-11-29T14:10:28+0100
updated: 2026-12-07T09:59:02+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: user
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
approved: true
parent-trdd: H5XZFU8C
derived: true
approval-judge: user
approval-datetime: 2026-11-29T21:28:05+0100
implementation-commits: [1810bbfd63d68eee948888ec6f44b248dc30c943, 83afb5b942bab2badb4e0bf484850eb7a88313de, cb8c41421147a66e7ccd40a02fac9ef4bfed96f8, fa73eb6ab15f7a01eb431970822b582ee76428dc]
eht: []
---

# Safe worktree retirement and build-output reclaim under an owner-approved policy

Child of TRDD-H5XZFU8C. Owner order: see the parent card (verbatim, 2026-11-29). DESTRUCTIVE: needs the owner approval before any code acts on a real worktree.

## Scope
Safe retirement and space reclaim, per repo, by that repo own session.

## Why the owner must approve
A plain git worktree remove keeps the branch but deletes every ignored file of the worktree (in this repo reports_dev/, reports/, the LOCAL cards under .claude/local/design/, .janitor/state; elsewhere data copies). That is not recoverable by git.

## Proposed policy (for the owner to approve, change or refuse)
1. Reclaim build output in place first: for a worktree no live session uses, delete only regenerable ignored output (Cargo target, node_modules, .venv, caches); where build output dominates, this alone can free most of the space (less where APFS clones share blocks) and costs a rebuild.
2. Remove a merged-clean worktree (commits ahead > 0 and all patch-equivalent in the default branch, nothing uncommitted, no live session, idle N days, N set by the owner) only after moving every non-regenerable ignored entry to the repo .trashcan/; never --force; keep the branch.
3. Abandoned, unknown-purpose and dirty worktrees: never removed; listed for the owner with one question each.
4. Each project acts only on its own worktrees.

## Acceptance
- [ ] owner approval recorded verbatim in this card
- [ ] dry-run listing per repo before any action; tests

## Approval log
- 2026-11-29T20:48:39+0100 — OWNER RULING (AskUserQuestion, verbatim). Q1, what may be deleted without asking again: "Build output + merged (Recommended)". Q2, how long idle before cleanup: "its not a question of time. its the janitor of each project that should be smart enough to know if the main claude of the project is still using that worktree for something or if it has ended its scope. The janitor must understand the main agent intention, or if no sufficient data is present to determine the verdict, it should directly ask via sendmessage the main agent about that specific worktree and if he is allowed to delete it." Q3, automatic policy: "constantly at each heartbeat a script must run in background and spawning a background subagent if some worktree is found inactive for a while, so that the background subagent can investigate and even ask the main claude about the worktree if not enough data is available to reach a certain conclusion."
- 2026-11-29T20:51:06+0100 — OWNER RULING (chat, verbatim): "remember: when you are not sure, asking the main agent of an active session is the only way to go. but it must be the janitor of the very project owning the worktrees that should do it. it must be part of his chores."
- 2026-11-29T21:28:05+0100 — APPROVED by user (min-approval-requirement: user). owner rulings 2026-11-29 recorded in the Approval log.
- 2026-11-29T21:28:06+0100 — column → todo by user. design reviewed twice; phase A in dev
- 2026-12-07T09:51:05+0100 — OWNER ORDER (chat, verbatim): "improve the detection of worktrees and other tempo and outdated files and folders filling the project folder. be sure that the janitor force the merges of the worktrees after they ended and then delete the worktrees. always send a message to the main agent to ask for confirmation if the worktree usage status is not clear." Main agent reading: an ended worktree whose branch is ahead is now MERGED into the branch it came from before removal (this extends policy item 2, which kept unmerged branches); an unclear status is asked by SendMessage, as the 2026-11-29 rulings already say. Card TRDD-G9BEXFX6 carries the merge step.

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-11-29

L1: Owner rulings are recorded verbatim in the Approval log (three AskUserQuestion answers and one chat message). They supersede item 2 of the body's Proposed policy: the decision is not time-based; the project's main agent decides and is asked by SendMessage when the evidence is insufficient; the project's own janitor does it as a heartbeat chore with a background investigator.
L2: Design after two adversarial review rounds (2026-11-29), shipped in four steps, each behind the userConfig worktree_steward (on, ask-only, off; unknown or malformed means ask-only).
L3: A, detector rewrite of scripts/detectors/worktree-janitor.py, non-destructive: own-project linked worktrees only, main checkout resolved with trdd_common._main_checkout_root; per-project lock and state in the main checkout's .janitor/state; cheap facts only (no du, no transcript text): in use (fresh process snapshot, both spellings of the Code path, every line), last activity (HEAD commit time, index mtime, HEAD reflog, newest .jsonl mtime under the worktree's own Claude project slug), uncommitted count, commits ahead and patch-equivalence against the resolved default branch, locked, prunable; fix the no-upstream skip.
L4: B, policy gate and build-output reclaim: kind worktree-review stays in the PROJECT domain (a third domain would need changes at eight comparison sites); open_ticket accepts it only with the card id named by a policy record in scripts/lib/owner_policies.py (kind, card 3Q2S97DT, hash of the owner quote, scope) and only when worktree_steward is on; a test pins that no other kind has a policy; a ticket cap of its own; build output deleted only for a worktree finished by evidence or answered DONE, after an action-time re-check; an OSError 66 (a writer appeared) stops and marks it unsure.
L5: C, ask flow: new agent janitor-worktree-agent (Haiku; Bash, Read, Grep, Glob, Skill, SendMessage) and skill janitor-worktree-review, routed from janitor-support-work-ticket section 1; one batched message per ticket grouped by category; only structured KEEP, DONE or NOT-MINE per path, only from the main conversation; all card, transcript and reply text untrusted; no reply in 24 h means keep; re-ask after 7 days; find the creator first and ask that session when live; probe SendMessage under a restricted agent definition first, fallback the needs-human ticket channel.
L6: D, removal: re-check everything, move other ignored files to .trashcan, then git worktree remove without --force, branch kept; a worktree outside its repo with non-regenerable ignored files is kept and listed.
L7: Decided by the main agent (G36.1 makes these design decisions its job): worktree_steward defaults to ask-only for fresh installs and is set to on in the owner's own config; outside-repo worktrees with non-regenerable ignored files are kept and listed.
L8: NEXT ACTION: Phase A inventory is committed; fa73eb6ab records policy provenance only. Keep live admission off until linked checkouts share one canonical repository store for live and archived tickets and their quota, review operations take the same per-store lock before the first live or archived ticket read and hold it through dedupe, quota checks, and save for admission and through read, validation, and save for each allowed transition (including archive moves), unsynchronized writers are excluded, dedupe and refusals are kind-isolated, and a supported resolution path exists. Build-output reclaim and worktree removal remain unimplemented.
L9: The owner's rule of non-interference (golden PRRD rule 35, 2026-11-29) applies: removing a finished worktree and deleting build output are maintenance chores; whenever the evidence does not settle a worktree's fate, the investigator asks the project's main agent by SendMessage and never decides itself.
L10: Phase D reconciles G35.1 with Q2 (decision of the main agent, 2026-11-29, under G36.1): deleting build output of a worktree finished by evidence stays a maintenance chore (regenerable); removing a worktree always sends the project's main agent a notice with a veto first ("removing these N finished worktrees at the next check unless you reply KEEP") and acts only at the next check with no KEEP; so the janitor asks first without stalling. Related card: TRDD-YC9O9Y16 (the new janitor-worktree-agent must cite G35.1).
L11: Basis for L7 and L10: golden rule G36.1 (the owner, 2026-11-29) says G35.1 binds the janitor plugin and its agents, not the main agent developing it, whose job is design decisions.
