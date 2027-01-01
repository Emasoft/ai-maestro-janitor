---
trdd-id: 2880UP74
title: Janitor background agents resume their own job after a crash instead of hanging idle
column: dev
status: tasked
created: 2026-12-26T17:35:46+0100
updated: 2026-12-26T18:24:37+0100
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
approval-datetime: 2026-12-26T17:35:46+0100
---

# Janitor background agents resume their own job after a crash instead of hanging idle

The owner request, the findings, the design and the acceptance list are in the sections below.

## Approval log

- 2026-12-26T17:35:46+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## CORRECTION 2026-12-26 18:05 (supersedes What was found)

None of the 13 idle janitor sessions was cut off by the shutdown of 2026-12-26 11:36: their last activity is from 2026-12-20 to 2026-12-25. 6 of the 13 stopped after a refused or interrupted first command; the others found their ticket parked or unknown, had finished, refused repeated prompts, or ended at a plugin reload.
What the shutdown did cut off, by the transcripts: 25 subagents inside normal sessions, 24 of them agents of a workflow and 1 a plain background agent, and none of the 25 transcripts was written to again. That is most likely what the owner saw. Not checked: whether a workflow was started again under new agent ids.

## Part B, the main one: agents inside a normal session

At the first turn after a session restart, tell its main agent exactly which of its agents were cut off, from the transcripts under <project>/<session>/subagents: for a plain agent the id to continue with SendMessage (it keeps its whole conversation, docs: sub-agents, Resume subagents); for a workflow the script path and run id for Workflow with resumeFromRunId. An agent that the user stopped is left out.
Cut off means: the last conversation record is not a final answer (a tool call without result, or a user record), and the last write is older than the start of the running claude process. Each agent is told once per restart. The existing manifest scripts/lib/pending_agents.py knows plain agents only, not the agents of workflows.
SUPERSEDES the line that begins with Cut off means: an agent has finished when the workflow journal holds a result line for it, when its StructuredOutput or SubagentHandback call was answered without an error, or when its last record is a final text answer. Every other agent whose last write is older than the running claude process was cut off. A workflow that was started again uses new agent ids, so the journal of its run must be checked before it is named.

## Owner request

Owner, 2026-12-26 (verbatim): "After the crash, lots of background subagents working on tickets were interrupted and even when resumed they are still hanging idle. Can you make the janitor background subagents smarter and capable of self resume their job, keeping their progress and continuining from where they were when a crash occurred?"

## What was found (2026-12-26)

- `claude agents --json` lists 13 janitor sessions in state `blocked`, none with a process. The transcripts of the last calls show why: 6 of them were refused or interrupted in one of their first commands (claiming the ticket or the memory chore) and then stopped, as the refusal text told them to. Two others were continued so late that the ticket was already parked.
- Nothing ever continues such a session. `reclaim_stale` waits for a fixed time, spends one of 3 attempts, and starts a NEW agent that knows nothing of the first one, in a new worktree from HEAD.
- After a shutdown Claude Code shows an interrupted session as `failed` (up to 48 h) or `stopped`, and it restarts from its saved conversation only when somebody sends it a message (docs, agent view, "Sessions show as failed or stopped after shutdown").
- `claude --bg --resume <session id> "<message>"` continues a session in the background under the same id, with its whole conversation (`claude --help`, 2.1.358).

## Design

1. Resume first, relaunch second. Each beat of the daemon chore `ticket-launch` looks at the sessions it launched itself. One that no longer works, while its job is unfinished, is resumed with a fixed message: you were interrupted, read your progress notes, look at the state of the worktree, go on with the first step that is not done, do not repeat a done one.
2. Unfinished means: the ticket is still `dispatched` or `in_progress` for this very launch, or the memory dispatch it claimed is still claimed. A closed, parked or re-dispatched ticket is never resumed.
3. Progress notes in the ticket: `ticket_cli.py progress <id> "<what is done; what is next>"` appends to a bounded list that `show` prints. The skill asks for one after each step. They serve a session whose context was compacted, and a new agent when the old conversation is gone.
4. A new agent for a ticket that already had one is told to read those notes, and its worktree starts from the branch of the earlier one when that branch holds commits.
5. Limits: at most 3 resumes per launch, 15 minutes apart, and at most 8 per day machine-wide; a resumed session holds the one slot like a new one. A resume spends no attempt of the ticket.
6. A session that a person stopped is left alone (a user interruption is the last thing in its transcript, or its state is `stopped` while the machine did not go down). Nothing is ever killed.

## Acceptance

- [ ] a session that ended in `failed` or `blocked` with its ticket still in flight is resumed under the same session id, in its own folder
- [ ] a session whose ticket is closed, parked, reopened or dispatched to a later launch is not resumed
- [ ] the third resume is the last one, the ticket then goes the old way (new agent, one attempt spent)
- [ ] a session that a person interrupted is not resumed
- [ ] progress notes survive in the ticket, are bounded, and reach a new agent only as data that it reads itself
- [ ] memory chores are resumed by the same rule
- [ ] seen working once for real: a background session killed in the middle of a ticket goes on by itself
- [ ] after a restart the main agent is told once, with ids, which agents and workflows were cut off, and continues them without being asked
- [ ] an agent that had finished, or that the user stopped, is not named

## CORRECTION 2026-12-26 18:20 (supersedes the count of 25)

Counted again with a rule that knows a finished workflow agent (its result in the workflow journal, or its result tool answered). Active within 10 minutes of the shutdown and unfinished: 12 agents, 10 of them in workflows, none continued, and 2 plain ones, both continued. 4 more workflow agents had been silent for longer (last record 11:03 to 11:26) and were not continued either; why they were silent is not known. 11 of the 25 had finished.

## CORRECTION 2026-12-26 18:35 (supersedes the rules and counts of cut-off agents above)

Claude Code records the end itself, so no transcript is guessed at: a workflow run has workflows/<run id>.json (completed, failed or killed) once it ended, a plain agent has finished or stoppedByUser in its .meta.json. Seven of the eight runs named earlier were cut off; wf_d04ae67e-256 had completed. A second group of runs was cut off on 2026-12-25 at 23:57. Built: scripts/lib/cut_off.py, called by the SessionStart hook on resume only; it leaves a notice that the next heartbeat of that session hands over with the janitor-resume marker (that last part, in heartbeat_front.py, is still to be written).
