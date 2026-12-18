---
trdd-id: PMCQ2765
title: Janitor solves every ticket and proposal itself with background agents and nudges idle main agents
column: todo
status: tasked
created: 2026-12-17T19:57:04+0100
updated: 2026-12-18T11:13:43+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-17T19:57:04+0100
---

# Janitor solves every ticket and proposal itself with background agents and nudges idle main agents

## Owner order (2026-12-17, verbatim on card S6GX1DHN, Owner decisions)
Tickets are solved by background agents the janitor spawns, a main agent may only open one. No janitor operation needs a human or a main-agent decision. Decisions are taken by the janitor or its background agents, with classifiers through llm-ext when needed. The janitor nudges idle main agents about open GitHub issues and unfinished TRDDs.

## Scope of autonomous repair (written before any code, per the review)
- Bounded: one ticket or proposal per background agent, the existing launcher caps and flock apply, one worktree inside the project, never a push, never to a default branch, never another project's source.
- Tests-gated: a change counts as done only when single test files for the touched code pass and lint and type checks are clean. The full suite runs only inside the release pipeline.
- No secrets or credentials: the agent never reads, prints, rotates or edits credentials, never weakens the secret shield, never edits permission settings.
- Irreversible or outward-facing acts stay out of scope: history rewrites, remote deletes, posting outside Emasoft repositories.
- A proposal that needs one of those is closed with an explicit machine verdict (parked, with the reason), never as a request to a human.

## Steps
1. Daemon side, shippable now: drop the approval reminder in the ticket-dispatch detector, launch the repair agent on proposals without a human approval, retire the ticket and memory marker rows of the global heartbeat rule, change the repair agent text that waits for a human approval.
2. Idle nudge: a scanner of work-column TRDDs and open issues, sent to an idle main session with backoff and a daily cap.
3. Mod: a companion plugin with one module path and a timer that runs the tick script and absorbs the heartbeat cron fires. Design: reports_dev/mods-expert/janitor-mod-design.md. Narrowing the secret-shield wiring gate stays an owner decision. Seven probes are unrun, so no claim of zero main-agent turns is verified yet.

## Evidence
Audit report: reports_dev/autonomy-audit/report.md (pending). Mods-expert design: reports_dev/mods-expert/janitor-mod-design.md.

## Approval log

- 2026-12-17T19:57:04+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Scope addenda and open rows 2026-12-17

- Auto-approval kinds: only code-defect and dependency-advisory. Never auto-approved: leaked-credential, branch-protection, security-workflow, github-config, ledger-finding-project. Opt-in marker per project: .janitor/state/auto-approve.on, absent by default; it is created for this project once the release is installed.
- Open until built: the pre-commit gate hook still asks the main agent to spawn the repair agent (audit rows 6, 7); the security agent, gitignore-fix, github-config-fix and reload skills still ask the user (rows 16 to 19); the nudge covers only dev and todo cards and ignores open issues (audit section C); no merge consumer for janitor job branches and no consumer of NEEDS-TRDD lines was found in the repo (rows 21, 23); proposals of the excluded kinds have no machine verdict yet and need one (park with the reason); a daemon move of a tracked proposal card dirties the tree, so the move must be committed by a step the janitor controls.
- Evidence: reports_dev/autonomy-audit/report.md and reports_dev/mods-expert/janitor-mod-design.md.
- Open risk, provenance: the auto-approve loop filters only on the ticket kind, so any card in design/proposals/ of an allowlisted kind is approved in an opted-in project. Planned check: require the ticket-origin field that propose() writes. Not built.
- Open risk, worktree read: the ticket worktree is cut from HEAD, but approve() leaves the promoted card uncommitted in the main tree. The launch prompt names the project root, so the agent should read the card there. Untested.
- Open risk, silent proposals: proposals of the excluded kinds and proposals in projects without the marker print nothing now. Worker 2 also changed detector tests to assert empty output for branch protection, workflow security and GitHub config. Before shipping, check that the findings ledger still records those findings. Note: commit 6e77ada3a (auto-commit) changes the ticket-dispatch detector while the tests that assert it land in f9d8e55a5, so 6e77ada3a alone fails them on bisect.
- Open (2026-12-18): janitor lines that ask a person to approve are still to be removed. In this checkout scripts/lib/tickets.py open_ticket (about L679) still says to approve the proposal with /janitor-ticket-open --trdd. The reported 'approve the fix with' (GHCFG/ledger) and 'await YOUR approval' wording was not found in scripts/*.py by text search, so its source is unverified (it may come from the installed release or a split string).
