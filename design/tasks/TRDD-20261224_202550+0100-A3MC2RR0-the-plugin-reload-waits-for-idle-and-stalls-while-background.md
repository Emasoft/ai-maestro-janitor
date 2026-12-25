---
trdd-id: A3MC2RR0
title: The plugin reload waits for idle and stalls while background agents run
column: todo
status: tasked
created: 2026-12-24T20:25:50+0100
updated: 2026-12-25T16:41:28+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: bugfix
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-24T20:25:50+0100
---

# The plugin reload waits for idle and stalls while background agents run

hooks/harness-command starts its automatic plugin reload when session.state says idle. The state stays busy as long as any background agent runs (type docs of Claude Code; the same fault was fixed for the nudge in commit f736cd8a7, TRDD-GOLIQHY3). So a session that always has agents running gets no automatic reload after an update. Read in the code, not seen live.

What to do: take the end of the main turn from turn.start and turn.complete without an agentId, as hooks/nudge does, and register both once in hooks/janitor-mods.ts, chained with the other groups. Start after the merge of the release branch into feat/mods-migration, because that merge touches the same registrations.

Decide first, with a live probe: does a reload end background agents that are running? If it does, the reload must keep waiting for them, and only the reason and a notice to the agent are missing.

## Approval log

- 2026-12-24T20:25:50+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Observed 2026-12-25

A background agent (the twig worker of TRDD-WC4CCTLO) was running when /reload-plugins --force ran at about 07:00. It was still listed as running afterwards, went on working, and finished two hours later. So this reload did not end a running agent. One case, one agent type, Claude Code 2.1.354.
Issue #461 reports the opposite: on 2026-12-24 a workflow agent's next call was skipped and the agent ended about 9 seconds after a reload (Claude Code 2.1.354). The reporter calls the cause read from the times, not reproduced. Agent types differ (workflow agent there, ordinary background agent here). Settle it with a live probe of both types before the reload is changed.
