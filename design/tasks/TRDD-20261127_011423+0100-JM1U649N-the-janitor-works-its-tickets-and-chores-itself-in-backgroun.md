---
trdd-id: JM1U649N
title: The janitor works its tickets and chores itself in background Claude sessions in worktrees and never loads the main agent
column: design
status: tasked
created: 2026-11-27T01:14:23+0100
updated: 2026-11-27T01:17:26+0100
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
