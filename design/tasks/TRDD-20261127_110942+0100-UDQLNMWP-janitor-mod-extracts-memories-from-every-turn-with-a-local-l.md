---
trdd-id: UDQLNMWP
title: Janitor mod extracts memories from every turn with a local llm-ext model and nudges recall at each turn start
column: backburner
status: tasked
created: 2026-11-27T11:09:42+0100
updated: 2026-11-29T12:03:07+0100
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
implementation-commits: [8942c48c1, 1908434d4, 57ffd6d8b, ecbaf9ae6, 066e6794a, 863bf06b7, 869e184d3, 51333929a, ac38494e2, 4124cdc60]
---

# Janitor mod extracts memories from every turn with a local llm-ext model and nudges recall at each turn start

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-11-29

Worktree: ai-maestro-janitor-wt-memory-mod, branch feat/memory-mod-udqlnmwp (from main 64dbde577). Build measured: Claude Code 2.1.332. Default: provisional default ON; the owner was asked and has not answered yet (section Owner input 2026-11-29). Blocker 5AFVXQKS (column design) did not stop the work: the coordinator started it in the worktree.

Design answers, each MEASURED (probe or file read on this machine), TYPES (generated declarations of 2.1.332) or DOC (mods chapters):
1. Events and turn text. turn.start and turn.complete fire for the main loop and for every subagent; a subagent's event carries agentId (MEASURED headless probe: agentId a1436dd352a87c380 = transcript file agent-a1436dd352a87c380.jsonl). turn.start e.text is the prompt (owner prompt, task-notification text, or the subagent spawn prompt); turn.complete carries only e.answer (the final visible text), reason, isAborted, turnId (TYPES, MEASURED). Neither event carries the tool calls or the intermediate text, so the turn is ALWAYS read from the transcript JSONL; the event text is used only for the cheap skip decisions in the mod (heartbeat fires, review and measure forks), which then write nothing; the worker repeats them and also skips system-opened turns, the janitor's own agents and trivial turns (under 200 characters of assistant text). A turn opened by a task notification is distilled: the work done after it belongs to the session. Inside a subagent event $.session.info().transcriptPath is the MAIN transcript (MEASURED); the subagent file is derived from it. No turn text enters the spool: a spool record holds ids, paths and byte offsets only. The worker redacts the rendered turn through the secret-shield bridge (op all = pipeline.ts redactAll, then op both for secrets behind JSON escapes) BEFORE any prompt exists, and drops the job when redaction cannot run (fail closed).
2. llm-ext profile. Local profiles here: locals-mlx (MLX) and local_llama (llama.cpp). MEASURED: llm-ext llm ask --profile locals-mlx waits for the calibration of an uncalibrated model of the profile (Nanbeige 4.2 3B) before it sends anything, and a calibration takes hours. So the worker runs a preflight: the profile must be of mode local (llm-ext settings profile --show) and every model of it calibrated (llm-ext models calibration-status); otherwise the job is skipped and the reason recorded once. llm-ext never switches profile (its help), so no remote fallback can happen; the worker also never passes a remote profile. Report output goes to a private temp dir (--output_dir), never to the tracked reports/ folder. Default profile locals-mlx, set by the option memory_distill_profile.
3. Scope and dedupe. The model proposes local, project or user; the worker downgrades to LOCAL when the atom holds a redaction marker, a home path, an email, the user or host name, when the PROJECT root is absent, when the session runs in a linked worktree (its PROJECT root dies with the branch), or when a live publish holds <repo>/.janitor/state/publish-in-progress.json. Every memgrep write gets the absolute scope root through WIKIMEM_<SCOPE>_SCOPE_PATH, never the cwd (ticket T-LK6T8FXZ). Before a write: memgrep recall of the atom description in that root; a row whose description shares 60 percent of its words is a duplicate and the atom is skipped (never an update of someone else's atom); the page of the best-overlapping row is the topic, else a new component page named from the model's topic. After a write: memgrep validate on the page.
4. Load. Capture and distilling are split: the mod only writes one small spool file per kept turn ($.fs.write, no process per turn). One machine-wide worker (flock) drains the spool oldest first, one llm-ext call at a time, and exits after 60 s idle; the mod starts it only when its heartbeat file is stale (MEASURED: a $.process.run launcher returns in 48-59 ms and its setsid child outlived the claude process). Spool cap 64 files (oldest dropped and counted), job age cap 6 h, per-job --command_timeout.
5. Nudge. The live classic hooks carry it, so no second injection is added: on-prompt-submit-autorecall.py (main loop, UserPromptSubmit) appends the current TRDD to its one-line invite, and on-subagent-start.py (SubagentStart additionalContext, DOC hooks reference) adds the same one line for subagents. Current TRDD: ids written in the prompt, else an id in the branch name, else the newest card in dev, testing or ai_review (the rule of on-session-start-trdd-state.py). One line, at most 2 ids, option memory_turn_nudge.
6. Transcript layout (MEASURED): main ~/.claude/projects/<slug>/<sessionId>.jsonl (440 MB for one long session); subagent ~/.claude/projects/<slug>/<sessionId>/subagents/agent-<agentId>.jsonl with agent-<agentId>.meta.json (agentType); workflow subagents one level deeper under subagents/workflows/wf_<runid>/ (on-subagent-start.py, measured 2026-08-04). A turn opens at the first user record with a new promptId; its tool_result records share that promptId; a main turn ends with system/turn_duration, a subagent run with an assistant record whose stop_reason is end_turn. The worker reads only the byte range between the sizes the mod recorded at turn.start and turn.complete, with a bounded look-back for the opening record, and drops a cut first line and a half-written last line (jsonl_walk.parse_jsonl_line).

Open owner decisions: (a) the mod cannot load yet: hooks/hooks.json has no modules key, the wiring gate (tests/test_secret_shield_wiring_gate.py) refuses one, and modules takes one path, so on by default has no effect until the combined module of TRDD-2V7OAUPE exists (the live Stop and SubagentStop hooks could call the same enqueue instead). (b) PROJECT writes from the background worker leave uncommitted page changes in the main checkout. (c) Acceptance box 2 needs a calibrated local profile and the end of the coordinator's hold on local-model runs.

IMPLEMENTATION 2026-11-29 (worktree branch, commits in implementation-commits): extractor and filter (scripts/lib/memory_distill_turn.py), prompt and atom gates (scripts/lib/memory_distill_atoms.py, transcript_redact.redact_texts_all), worker (scripts/memory_distill_worker.py), mod (hooks/memory-distill, 15 tests, one of them a spool write and a kick that fail after the turn, check-mod.sh PASS on an assembly with the generated 2.1.332 types), nudge (scripts/lib/memory_turn_nudge.py in the autorecall and SubagentStart hooks); options memory_distill_enabled, memory_distill_profile, memory_turn_nudge; the release gate runs the mod tests (floor 15). Every new guard was mutation-checked on a copy outside the project: each test goes red when its guard is broken. NOT RUN: no live turn has reached a local model (coordinator hold on local-model runs; locals-mlx has an uncalibrated model, so the worker preflight refuses it), and the mod does not load until decision (a). NEXT ACTION: when the hold ends and a local profile is fully calibrated, run one real turn through the worker and record the atom it writes (acceptance box 2); the owner decides (a) and (b).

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
- [x] design answers 1-5 recorded, each backed by docs or a probe
- [ ] mod implemented with tests; a probe shows a turn producing an atom in the right page
- [ ] no raw turn text leaves the machine; secrets redacted before the model sees the turn

## Approval log

- 2026-11-27T11:09:42+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Owner correction 2026-11-27

Owner (verbatim): "Correction: just using the llm-ext is not enough, because the content of the previous turn may not be available to the mod at all times. so in case the mod were not able to read the content of the last turn to distill into memories, you should add the automatic parsing of the last turn of the agent (or subagent) from the claude transcript files of the session (the jsonl files under ~/.claude/projects/<path-slug..>/<session hash>/etc...)". Requirement added: when the mod event does not carry the last turn text, the mod reads that turn from the session transcript JSONL under ~/.claude/projects/<project-slug>/ (the main session file, and the subagent transcript files for a subagent turn), from the last user prompt to the end of the turn. Design question 6 for the mods agent: the exact transcript paths for main and subagent turns on the current Claude Code build, how to find the turn boundary, and how to read a file still being written (read to the last complete line).
Owner (verbatim): "the last turn must be passed to the llm-ext as part of the prompt to a local model profile, with the instructions on how to distill the memories out of the transcript." Requirement: the mod builds one llm-ext request to a local model profile whose prompt holds the distillation instructions plus the last turn text (from the mod event, or parsed from the transcript JSONL when the event lacks it); the redaction of secrets (design question 1) applies to that text before it is put in the prompt, whichever source it came from. The subagent transcript layout is the owner requirement still to be measured (design question 6), not a known fact.
Owner (verbatim): "one smart thing would be to pass the last turn transcript through a filter that will remove useless or redundant parts, like a skill like quicksilver would do. You should examine how quicksilver works and apply the same techniques to the mod." Requirement: before the turn goes into the llm-ext prompt, a filter drops useless and redundant parts. The mods agent reads quicksilver (~/.claude/skills/quicksilver/scripts/qs.mjs and its SKILL.md) and reuses its techniques: collapsing repeated lines that differ only in numbers or ids into one pattern with its line numbers, splitting long items into overlapping chunks at line ends, skipping binary and secret-like content, and per-chunk keep-or-drop judgments. Constraint: quicksilver sends text to a remote decision model (Jev); this mod must keep the turn on the machine, so any model judgment in the filter uses the local profile, and the deterministic steps run first.
Precision on the filter requirement: the technique list is per the quicksilver SKILL.md, to be checked against qs.mjs by the mods agent. Quicksilver skips secret-like FILES by name and does not scan content, so removing secret values inside the turn text is the separate redaction requirement (design question 1), not a quicksilver technique.

## Owner input 2026-11-29

Owner (verbatim, 2026-11-29, relayed by the coordinator in answer to "Tell me if you want it on by default"): "yes. you can ask the advisor for possible improvements to the dedign of the mod (but carefully evaluate the advisor response, since the advisor is not the mods-expert-developer-agent, and does not have in depth knowledge of mods. ask the mods-expert to verify the advisor suggestion from a technical standpoint before implementing them)." Correction by the main agent, 2026-11-29: the owner has NOT answered yes or no on whether the mod is on by default, so this quote is not a decision on the default. Status: provisional default ON; the owner was asked and has not answered yet. The userConfig option stays so the owner can switch it off. Each advisor suggestion is verified against the mod docs, the generated types and probes before it is implemented.
