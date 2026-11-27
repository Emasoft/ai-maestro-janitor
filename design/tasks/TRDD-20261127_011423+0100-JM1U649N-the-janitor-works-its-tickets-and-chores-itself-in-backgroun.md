---
trdd-id: JM1U649N
title: The janitor works its tickets and chores itself in background Claude sessions in worktrees and never loads the main agent
column: design
status: tasked
created: 2026-11-27T01:14:23+0100
updated: 2026-11-27T03:35:22+0100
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
approval-datetime: 2026-11-27T01:14:23+0100
implementation-commits: [6cfef2f4, 55d239242, 5a4595f17, 3b0fea1dd, 20f195e8b]
---

# The janitor works its tickets and chores itself in background Claude sessions in worktrees and never loads the main agent

Owner orders 2026-11-27 (verbatim, in order):
1. "you must stop loading the instances of the other agents with the responsabilities of the janitor. they are distracted and they stop working on their tasks because of the janitor tickets or the janitor warning. from now on, the janitor will become an active actor in every repo, and it will launch sub-agents to fix the issues and work out the tickets in a independent way from the main agent. Use the --bg option with the appropriate --agent <agent-name> and never use -p."
2. "make the janitor run those background instances in worktrees so they will not interfere with the main agent."
3. "both the tickets and the maintainance chores must be executed by the janitor with background agents without any partecipation of the main agent."
4. "the janitor must solve all problems without ever notify or interfering with the main agent, except for those notifications that require the main agent to stop or to do urgent changes that the background subagents cannot do. Like stopping the commit until the the secrets-shield finished redacting all secrets, or alerting the main agent of a library potentially malicious, or a supply chain attack, or preventing the push until the janitor did not write more secure branch rules on github or add safe protocols to the github ci workflows, or preventing the main agent to use a plugin if it is currently being updated, or if the cpv security scan reported invalid plugins or malicious code or prompt injections."

Today: the heartbeat stub prints bare tokens ([janitor-ticket], [janitor-memory-<chore>], [janitor-resume] and drift lines) that the MAIN agent must act on by spawning Agent-tool subagents, which costs the main agent turns and attention.

Target:
- The dispatcher launches each ticket and each memory chore itself: claude --bg --agent ai-maestro-janitor:<agent> --worktree <name> -n janitor-<ticket-or-chore> "<prompt>" (claude 2.1.332 has --bg, --agent, -w/--worktree, -n). Never -p.
- The main agent's heartbeat output carries nothing for those: no [janitor-ticket] or memory tokens, no advisory drift lines.
- The main agent is told only of the urgent, blocking classes named in order 4: commit held until secrets-shield redaction finishes; a potentially malicious library or a supply-chain attack; push held until branch rules or CI hardening are written; a plugin being updated must not be used; a CPV security scan reporting invalid plugins, malicious code or prompt injection.

Design questions to settle in the design column:
1. How work done in a background worktree reaches main without touching the main agent's checkout (a branch plus a pull request, or a merge the janitor performs only when the main tree is clean).
2. A cap on concurrent background sessions and a per-day budget, since each session is a full model run.
3. LOCAL and USER memory chores edit stores outside the repo and need no worktree; PROJECT memory edits are in the repo and do.
4. Liveness and cleanup: claude agents lists sessions; stop and rm finished ones; remove merged worktrees.
5. The heartbeat protocol rule and the janitor skills that tell the main agent to spawn agents must change in the same release.

## Acceptance
- [ ] design decisions 1-5 recorded on this card
- [ ] dispatcher launches tickets and chores as claude --bg --agent ... --worktree sessions, never -p
- [ ] heartbeat output to the main agent carries only the urgent blocking classes of order 4
- [ ] heartbeat protocol rule and skills updated in the same release
- [ ] tests pin that a ticket fire launches a background session and prints no ticket token to the main agent

## Approval log

- 2026-11-27T01:14:23+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Owner orders

USER, 2026-11-27 (verbatim): "any issue with the wikimem or the 3-pillars tools must be solved by the janitor. the main agent must only open a ticket when he incurs into an issue or a problem. but the janitor must handle it in a invisible way behind the scenes."
USER, 2026-11-27 (verbatim): "from now on tickets are handled by the janitor background agents, and trdd are handled by the main agent. no overlapping."
USER, 2026-11-27 (verbatim): "I suspect that when the janitor launches background subagents with --bg , it forgets to use the --dangerously-skip-permissions option." and "make sure that the janitor always launches its background subagents using the --dangerously-skip-permission flag." Requirement for every launch path (bg_launch.launch and any later daemon wiring): the argv carries --dangerously-skip-permissions, pinned by a test on the exact argv. Measured cause: probes janitor-probe-jm2 and janitor-live1 ran in auto mode because the flag was missing.

## Design decisions 2026-11-27

1. Launcher. The daemon (scripts/daemon.py) launches every background session as a detached subprocess. It is not a child of any Claude session. The heartbeat stops emitting [janitor-ticket] and [janitor-memory-*] tokens, so the main model never acts on them. Measured: scripts/detectors/ticket-dispatch.py makes no subprocess call today; whether a session started from a cron turn would survive that turn ending is untested, and the daemon avoids the question.
2. Worktree base. `claude --bg --worktree` branches from origin/<default> (binary default `fresh`; worktree.baseRef unset in user and project settings). Local main is 18 commits ahead of origin/main, so a --worktree session would miss them. Decision: the janitor creates the worktree itself, with `git worktree add -b janitor/<id> <root>/.janitor/worktrees/<id> HEAD`, and launches `claude --bg` with that directory as cwd, without --worktree. It never changes the user setting.
3. Getting work back without touching the main checkout. A repo-code repair lands on branch janitor/<id>. The daemon integrates it only with `git merge --ff-only`, after rebasing the branch onto main inside the worktree. git refuses an ff merge that would overwrite uncommitted main-tree edits to the same files, so the main agent never loses work. If the rebase conflicts, the branch waits and its ticket says so. Memory chores on LOCAL or USER scope need no worktree: they run in a janitor scratch directory.
4. Recursion guard. Every background session runs with cwd under <root>/.janitor/worktrees/ or the janitor scratch directory. SessionStart skips arming the heartbeat, and the dispatcher skips its work, when cwd is under one of those roots. A cwd test is used instead of an env var because env propagation into a --bg session is unmeasured.
5. Caps. At most 2 janitor background sessions machine-wide, counted with an flock-held slot file in the janitor global-state directory, plus a daily cap. None exists today (searched daemon.py, global_state.py and the in-flight counters under scripts/; the per-project ticket caps in tickets.py are not machine-wide).
6. Still unmeasured, and the gate for writing any code: (a) the permission mode a --bg session runs in and whether a prompt stalls it; (b) whether SessionStart fires under --bg (session-start.log got no line from the 2026-11-27 01:20 session); (c) whether a plugin-qualified --agent name resolves. The 2026-11-27 probe died with SIGKILL 137, confounded by a missing bg daemon socket after an accidental `claude --bg --help` and `claude stop`. Next: one clean probe, launched from a janitor-made worktree at HEAD.
7. Ticket/TRDD boundary (owner orders above). The janitor stops minting TRDD cards from ledger findings (ledger-to-card writes tickets only). A main-agent problem becomes a ticket. The six ledger-made cards untracked in design/proposals/ become tickets, not TRDDs.
8. Ticket/TRDD boundary for the open verb, decided by the owner orders (tickets to janitor background agents, TRDDs to the main agent, no overlap; wikimem and 3-pillars tool faults are janitor work). `ticket_cli.py open` accepts only HARNESS-domain kinds: faults in the janitor own tooling (wikimem/memgrep, trddgrep/prrdgrep/specgrep, janitor hooks, detectors, daemon). A PROJECT-domain kind is refused with a message that repo-code issues are TRDDs for the main agent. So open_ticket keeps its gate unchanged, and the earlier note that the /reports/ gitignore conflict would be the first ticket is withdrawn: it is repo config, so it becomes a main-agent TRDD.
8a. Refinement of decision 8 (vetoable reading): `open` also refuses a HARNESS kind with dispatch=False, because a record-only ticket opened by an agent would never be worked. It accepts every dispatchable HARNESS kind, not only agent-reported-tool-fault, because faults a main agent meets in the janitor tooling map to those kinds (index-corruption for a broken memgrep index, state-corruption, daemon-crash-loop). Landed in 3b0fea1dd. Verified: the repair agent receives only the ticket id, and its agent file and the work-ticket skill treat ticket text as untrusted; _clean defangs [janitor-*] markers in title, detail and evidence.

## Measurements and corrections 2026-11-27

Probe 2 (2026-11-27 01:34, launched from a janitor-made worktree at HEAD): `--agent ai-maestro-janitor:janitor-repair-agent` resolves; an env var set at launch (JANITOR_PROBE) reaches the session; the janitor SessionStart hook fires under --bg and writes session-start.log; no heartbeat cron id appeared (arming was not exercised); the session showed auto mode, source of the mode not checked; only read-only Bash ran, so whether a write tool prompts is unmeasured. The launch started the transient Claude background daemon itself.
Correction to decision 2: that `claude --bg --worktree` branches from origin/<default> is INFERRED from strings in the claude binary, not measured. The decision stands either way: the janitor makes the worktree itself at HEAD.
Correction to decision 3: an ff-only merge in the main checkout is a second git writer. It runs only under a repo-wide git lock shared with the janitor own git calls, only when `git status --porcelain` of the main tree is empty, and never while a main-agent git command is running. Until a test shows git refusing an ff merge over dirty files, the no-loss claim is unverified.
Change to decisions 2 and 4: worktrees live OUTSIDE the repo, under the janitor DATA dir (worktrees/<project-slug>/<id>), so tree-walking detectors and searches of the repo never see a second checkout. Recursion guard: the launch sets JANITOR_BG_SESSION=1 (env propagation is measured), and SessionStart and the dispatcher do nothing when it is set; the cwd test stays as a second check.
Observed 2026-11-27: repair agent for ticket T-A6K0ZP8Y wrote scripts/detectors/reports-purge.py and its test straight into the main checkout, the interference this card removes.
Increment 1 landed in 6cfef2f4 (bg-session guard). A background session skips the global-stop reminder, so the LAUNCHER must refuse to launch while the kill-switch or a global stop is active; that check belongs in increment 2.
Gap found 2026-11-27: the owner order says the main agent only opens a ticket, but scripts/ticket_cli.py has no verb for that (verbs: approve, list, show, start, cancel, retry, close, stats, proposals; approve only opens a janitor-written proposal). Required increment: a `ticket_cli.py open` verb that a main agent calls with a title and a description, creating a janitor-domain ticket the background launcher then works.
First ticket for that verb, once it exists: .gitignore:125 ignores /reports/, contradicting the user rule that reports/ is git-tracked (final reports, sanitized before commit), so worker reports written there are silently untracked.
Correction to the ticket-open gap: the library already has tickets.open_ticket() (scripts/lib/tickets.py:594), called by issue_catalog.py:351 for detector findings and by ticket_proposal.py:414 for approved proposals. Only a CLI entry point for a main agent is missing. The increment is a thin `ticket_cli.py open` over open_ticket, which keeps its domain rule (it refuses to move a PROJECT ticket into HARNESS).
Evidence note on 6cfef2f4: its "203 session-start tests in 17 files pass" comes from the worker report. The main agent ran only tests/test_bg_session_guard.py (7 passed), ruff, mypy and pyright on the four files (all clean).
Verified by reading tickets.py:594-660: open_ticket refuses a PROJECT-domain kind unless an approving trdd id is given, and opens a HARNESS kind freely; it dedupes on dedupe_key and honours prior refusals. Open design question this raises: under the owner order (tickets to the janitor, TRDDs to the main agent, no overlap), a main-agent ticket about repo code is PROJECT-domain and today needs a TRDD to open. The open verb must settle whether a main-agent report counts as the approval. Stale text found: the refusal message points to `/janitor-ticket-open --trdd`, a command that does not exist; the skill is janitor-support-open-ticket. No skill or command under skills/ or commands/ calls open_ticket.
Correction to the inc1 evidence note: mypy ran on the 3 source files; ruff and pyright on all 4 files.
Increment 2 landed in 55d239242 (scripts/lib/bg_launch.py). Unmeasured before daemon wiring: (1) the state value and scope of an ACTIVE background entry in `claude agents --json`; the cap counts any state outside {done, failed, stopped} as live, so it is enforced against an output shape never observed with a live session. (2) whether a non-zero `claude --bg` exit can still leave a registered session; the launcher force-removes the worktree on non-zero exit. Both must be measured by one supervised real launch through launch() before the daemon calls it.
Accepted risk, recorded: JANITOR_CLAUDE_BIN overrides the claude binary the launcher runs. It exists for tests. Whoever controls the daemon env already controls every process the daemon starts, so it widens nothing; it stays undocumented outside tests.
Supersedes the accepted-risk note above: in 5a4595f17 JANITOR_CLAUDE_BIN is honoured only while pytest runs (PYTEST_CURRENT_TEST set); outside pytest the launcher always runs `claude`. Every git call is bounded by a chosen 300 s limit and refuses on timeout. Known limit: a timeout inside failed-launch cleanup stops before `branch -D`.
Live launch through launch() (2026-11-27 02:18, scratch mode, session janitor-live1): returncode 0. `claude agents --json` (without --all) listed it as kind background with `state: "working"` (its `status` flipped between busy and idle) and live_sessions() counted it; about 70 s later it showed `state: "done"` and live_sessions() returned []. Finished sessions STAY in the default listing, so the finished-state denylist is required, not just defensive. Next code change: replace the "active state values were not observed" comment in bg_launch.py with the measured value, and make the cap test use "working". Leftovers: session record janitor-live1 (done) and DATA/bg-scratch/live1.
Qualifiers on the live-launch note: `done` appeared between samples 10 and 14, roughly a minute after launch (5 s sleeps plus the listing call per sample), not a measured 70 s. Finished entries stayed in the default listing for at least the 40 s observed after `done`; whether they age out later is unmeasured. The entry shape changes over the session life: the first sample had `state` without `status`, later ones carried both, and `startedAt` differed between samples 00 and 14 (1795742250624 vs 1795742251973). Daemon liveness and age logic must key on `state` and `sessionId`, not on `status` or `startedAt`. The cap test keeps "x-unobserved" (it proves the unknown-state rule); a separate case with "working" is to be added. Leftovers left in place on purpose: the done session record janitor-live1 and DATA/bg-scratch/live1, kept as evidence until daemon wiring.
Live-launch log, read by a worker (evidence secondhand: the log shows review text, not the tool calls themselves): the session ran only the probe Bash command, printed JANITOR_BG_SESSION=1 and the bg-scratch/live1 path, replied DONE, loaded no skill, and contains no ticket id and no claim. A hook in that session injected a request to run the janitor arm skill; the session did not act on it. Cause: a background session loads the INSTALLED janitor plugin (3.9.9), which predates the increment 1 guard (6cfef2f4, not yet released). GATE: the daemon must not launch real background sessions until a released and installed janitor carries the guard, or every launched session gets the arm nudge and may re-arm the heartbeat.
Verified 2026-11-27 from the probe session own log (bg-scratch/live1/.janitor/logs/session-start.log): `entered (plugin_root=.../cache/ai-maestro-plugins/ai-maestro-janitor/3.9.9)`, and its state dir holds cron-liveness-nudged.session, so the installed 3.9.9 SessionStart ran the arm nudge there. Its dispatch.log line comes from the SessionStart TRDD-state hook, not from a heartbeat fire. Wording correction: the probe left no evidence of touching a ticket (a zero-hit search of a garbled log); that is not proof it touched none.
Decision 8 is the main agent reading of the two owner orders, open to owner veto. Until the daemon wiring lands, a ticket of the new kind is still worked by a janitor-repair-agent spawned inside the main session through the heartbeat [janitor-ticket] token, the overlap the owner forbade; the wiring increment removes it.
Re-measured about 30 min after janitor-live1 finished: plain `claude agents --json` (no --all) still lists it. Finished background sessions stay in the default listing for at least 30 minutes, so the finished-state denylist in live_sessions() is required. Comment and value test landed in 20f195e8b; mypy, ruff and pyright clean on bg_launch.py.
Observed 2026-11-27 03:11: the T-A6K0ZP8Y repair agent, running inside the main session, ran git commit while the main agent had 3 secret-shield files staged; its card commit b589a65b1 swept them in under its own message. The main agent split it back (soft reset, recoverable from the reflog) into a9c6eea4f (card) and e3f0db83e (secret-shield). A second git writer in the main checkout is exactly what this card removes; until then, the main agent must not stage files while a ticket agent runs.
