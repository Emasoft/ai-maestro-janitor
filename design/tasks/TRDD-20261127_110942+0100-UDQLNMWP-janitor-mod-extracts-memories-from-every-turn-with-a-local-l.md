---
trdd-id: UDQLNMWP
title: Janitor mod extracts memories from every turn with a local llm-ext model and nudges recall at each turn start
column: backburner
status: tasked
created: 2026-11-27T11:09:42+0100
updated: 2026-11-29T03:53:47+0100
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
approval-datetime: 2026-11-27T11:09:42+0100
blocked-by: [5AFVXQKS]
---

# Janitor mod extracts memories from every turn with a local llm-ext model and nudges recall at each turn start

Owner order 2026-11-27 (verbatim): "after you remove the compaction machinery, you must ask the mods-expert-developer-agent to add to the janitor a mod that after every turn of every agent or subagent will launch a background process (asynch) that will run llm-ext witha local profile (it should automatically use a small llm model running locally) with as prompt the last turn and with the task to extract significant memories from it and save them, and then use the output with the significant memories to create new atom memories with memgrep in the right topic wikimem page (or create a new topic if necessary). Also the mod should nudge the agent at the beginning of each turn to check the wikimem for memories related to the task that he is going to do next and about the current TRDD the agent is working on or assigned to."

Starts after TRDD-5AFVXQKS (the compaction removal) lands; then it goes to the mods-expert-developer-agent.

Target:
- A janitor mod that, at the end of every turn of every agent and subagent, starts an async background process (never blocks the turn).
- The process runs llm-ext with a local profile (a small model on this machine, chosen automatically), with the last turn as input, asking for the significant memories in it.
- Its output becomes new atoms through memgrep verbs in the right topic page of the right scope (LOCAL, PROJECT or USER per the scope rules), or a new topic page when none fits.
- At the start of every turn the mod nudges the agent to recall wikimem memories for the task it is about to do and for the TRDD it is working on or assigned to.

Design questions for the mods agent:
1. Which mod events give "end of every turn" for the main agent and for subagents, and how the turn text reaches the background process without passing secrets to it (the turn may hold secret values: redact first with the secrets-shield core).
2. Which llm-ext local profile and model, and what happens when no local model is running (skip and record, never a remote fallback for raw turn text).
3. Scope routing and dedupe: how a new atom avoids duplicating an existing one, and how PROJECT writes stay free of machine-private data.
4. Load: one process per turn across many sessions; a cap and a queue.
5. The start-of-turn nudge: how it finds the current TRDD and keeps the cost to a short line.

## Acceptance
- [ ] design answers 1-5 recorded, each backed by docs or a probe
- [ ] mod implemented with tests; a probe shows a turn producing an atom in the right page
- [ ] no raw turn text leaves the machine; secrets redacted before the model sees the turn

## Approval log

- 2026-11-27T11:09:42+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Owner correction 2026-11-27

Owner (verbatim): "Correction: just using the llm-ext is not enough, because the content of the previous turn may not be available to the mod at all times. so in case the mod were not able to read the content of the last turn to distill into memories, you should add the automatic parsing of the last turn of the agent (or subagent) from the claude transcript files of the session (the jsonl files under ~/.claude/projects/<path-slug..>/<session hash>/etc...)". Requirement added: when the mod event does not carry the last turn text, the mod reads that turn from the session transcript JSONL under ~/.claude/projects/<project-slug>/ (the main session file, and the subagent transcript files for a subagent turn), from the last user prompt to the end of the turn. Design question 6 for the mods agent: the exact transcript paths for main and subagent turns on the current Claude Code build, how to find the turn boundary, and how to read a file still being written (read to the last complete line).
Owner (verbatim): "the last turn must be passed to the llm-ext as part of the prompt to a local model profile, with the instructions on how to distill the memories out of the transcript." Requirement: the mod builds one llm-ext request to a local model profile whose prompt holds the distillation instructions plus the last turn text (from the mod event, or parsed from the transcript JSONL when the event lacks it); the redaction of secrets (design question 1) applies to that text before it is put in the prompt, whichever source it came from. The subagent transcript layout is the owner requirement still to be measured (design question 6), not a known fact.
Owner (verbatim): "one smart thing would be to pass the last turn transcript through a filter that will remove useless or redundant parts, like a skill like quicksilver would do. You should examine how quicksilver works and apply the same techniques to the mod." Requirement: before the turn goes into the llm-ext prompt, a filter drops useless and redundant parts. The mods agent reads quicksilver (~/.claude/skills/quicksilver/scripts/qs.mjs and its SKILL.md) and reuses its techniques: collapsing repeated lines that differ only in numbers or ids into one pattern with its line numbers, splitting long items into overlapping chunks at line ends, skipping binary and secret-like content, and per-chunk keep-or-drop judgments. Constraint: quicksilver sends text to a remote decision model (Jev); this mod must keep the turn on the machine, so any model judgment in the filter uses the local profile, and the deterministic steps run first.
Precision on the filter requirement: the technique list is per the quicksilver SKILL.md, to be checked against qs.mjs by the mods agent. Quicksilver skips secret-like FILES by name and does not scan content, so removing secret values inside the turn text is the separate redaction requirement (design question 1), not a quicksilver technique.

## Owner decision 2026-11-29

Owner (verbatim, 2026-11-29, relayed by the coordinator in answer to "Tell me if you want it on by default"): "yes. you can ask the advisor for possible improvements to the dedign of the mod (but carefully evaluate the advisor response, since the advisor is not the mods-expert-developer-agent, and does not have in depth knowledge of mods. ask the mods-expert to verify the advisor suggestion from a technical standpoint before implementing them)." Requirement: the mod is ON by default; the userConfig option stays so the owner can switch it off. Each advisor suggestion is verified against the mod docs, the generated types and probes before it is implemented.
