---
trdd-id: EMCR753E
title: Janitor refuses project-change tickets by a jev classification and only its background agents may write design files
column: todo
status: tasked
created: 2026-12-07T08:23:49+0100
updated: 2026-12-07T08:26:34+0100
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
approval-datetime: 2026-12-07T08:23:49+0100
eht: [9LZHQIJD, 9AW3L4QA]
---

# Janitor refuses project-change tickets by a jev classification and only its background agents may write design files

Owner order 2026-12-07 (verbatim, relayed from the 3-pillars session):
"subagents are never allowed to write in the design folder! only main agents and automated mods can do that. Janitor background agents must be considered as mods, since they do only maintainance jobs and tickets. The other explicitly invoked janitor subagents are not janitor background agents. those are invoked from skills or commands by the main agent or by the user, and must not be allowed to write to the design folder. the main ageny must do the changes by itself. no exceptions! the background agents of the janitor instead can write in the design folder since those are spawned by mods or chron for executing chores and maintainance, so they can just be spawned to fix an error in a TRDD file formatting reported by a linter, for example. Every issue found by linters of the 3-pillars must either be solved directly by tthe main agent or a janitor ticket must be opened by the main agent and a lazily a background agent will be spawned by the janitor mod to solve the ticket. just now i asked the janitor plugin claude to ensure all tickets are handled by background agents without any intervention or awareness of the main agent, that cannot be disturbed by background chores that are only handled by the janitor mod. the mod of the janitor must also use jev to determine if a ticket is asking a maintainance chore or a fix for a janitor or repo configuration issue (that is allowed as ticket) or if the requested ticket was asking to make changes and decisions influencing the project itself, or to fix a bug of the project code (that should be opened as TRDD instead by the main agent), and refuse to open tickets for the latter type."

Derived work (main agent reading, not the owner's words):
1. ticket_cli open and issue_catalog.raise_issue classify each ticket request with jev: maintenance chore or janitor/repo configuration fix is accepted; a change or decision about the project itself, or a project code bug, is refused with a message telling the main agent to write a TRDD.
2. Design-folder write guard: janitor background sessions (JANITOR_BG_SESSION set) may write design/; explicitly invoked janitor subagents (janitor-repair-agent, janitor-security-agent, janitor-memory-subconscious-agent when spawned by a main agent) may not.
3. HARNESS ticket agents may then fix TRDD lint findings directly instead of the NEEDS-TRDD line of TRDD-JM1U649N.
4. Fail closed: when jev is unavailable, refuse the ticket and tell the main agent why.
Parent context: TRDD-JM1U649N.

## Approval log

- 2026-12-07T08:23:49+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Scope and derived cards

- 2026-12-07T08:26:29+0100 main agent corrections after review. (a) The design-folder ban covers EVERY subagent, not only janitor agents: the owner wrote 'subagents are never allowed to write in the design folder' and 'no exceptions'. The only writers are main agents and janitor background sessions (mods, cron). The user rule delegation-and-orchestration.md already carries the ban (owner order 2026-12-07, written by another session); it does not yet name the janitor background exception. (b) jev classifies only free-text ticket requests opened through ticket_cli; tickets that janitor detectors raise have code-owned kinds and are not classified. (c) Refusing a ticket when jev is unavailable is the main agent's proposal, not the owner's words; the alternative is to queue it unclassified. (d) Only the request's title, kind and a redacted summary go to jev: no paths, ledger text or secret-like content. (e) JANITOR_BG_SESSION can be set by any Bash call, so it cannot prove a background session; the guard needs an origin signal a subagent cannot set, or this stays a known gap. (f) Item 3 (ticket agents fix TRDD lint directly) is part of the NEEDS-TRDD consumer work of TRDD-JM1U649N. (g) The uncommitted STATE block that ticket agent T-UN1P9JCD wrote into TRDD-IRAZ965A on 2026-12-05 is such a forbidden write: saved to reports_dev/main-agent/20261207-IRAZ965A-ticket-agent-state-block.diff and to be reverted once the git guard can checkpoint the untracked proposal cards.
