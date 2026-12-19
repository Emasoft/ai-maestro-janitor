---
trdd-id: GOLIQHY3
title: Enforce the idle main agent nudge as a mod independent from the heartbeat
column: todo
status: tasked
created: 2026-12-19T13:13:07+0100
updated: 2026-12-19T13:16:23+0100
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
approval-datetime: 2026-12-19T13:13:07+0100
---

# Enforce the idle main agent nudge as a mod independent from the heartbeat

## Approval log

- 2026-12-19T13:13:07+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Owner order

OWNER 2026-12-19, verbatim, typed to the ai-maestro-janitor main agent: you are slacking off? you are supposed to be make the janitor able to ensure continuity by continue nudging of the main agent to complete TRDD and open issues every time it gets idle. instead you yourself are idle and doing nothing?
OWNER 2026-12-19, verbatim, a second message right after: enforce the nudging chore in the janitor. make it run as a mod independent from the heartbeat.
OWNER 2026-12-19, verbatim, third message: until there are no more uncomplete TRDDs and no more open issues on github, the nudging must be triggered everytime the main agent gets idle. It must inject the message as if it was the user himself sending it.
OWNER 2026-12-19, verbatim, fourth message: Ask the mods-expert agent how to do such mod.

## Findings 2026-12-19

The nudge exists and is built (cards ADIGRD0T, W4IZA704, 93TKV769; _phase_keep_going_nudge in scripts/dispatch.py, read by me at lines 3925 to 3985). It runs ONLY inside the heartbeat dispatcher, one fire at a time, and is suppressed while the real-user presence breadcrumb says the user typed less than 600 s ago (_user_idle_seconds, default 600, env CLAUDE_PLUGIN_OPTION_KEEP_GOING_USER_IDLE_S). Measured in .janitor/logs/dispatch.log of this session: on 2026-12-19 every keep-going line from 12:36 to 13:06 reads suppressed (user active 1 to 336 s ago), and the last emitted nudge was 2026-12-18T19:35. Meanwhile this session answered heartbeats and peer messages and did not drain the board (501 ready cards, 40 open issues at 13:10).
INFERRED, NOT MEASURED: the presence hook scripts/hooks/on-prompt-submit.py (_is_cron_marker, read by me) skips only prompts whose first 5 lines start with [janitor-, <task-notification> or [SYSTEM NOTIFICATION. A cross-session peer message or a subagent hand-back is not in that list, so it may stamp user presence and re-arm the 600 s mute; this session received a peer message every few minutes. To prove it: compare the presence breadcrumb timestamps with the peer message times. Second structural gap: the nudge needs a heartbeat fire to run at all, so a session whose cron is not firing, or whose fires land while the user mute is open, gets no nudge; and a nudge is one line added to a heartbeat reply, which an agent can answer with a status line and no work, which is what this session did.

## Plan

GATE CONFLICT to settle first: tests/test_secret_shield_wiring_gate.py fails when hooks/hooks.json gets a modules key before cards 0Y3UW1NF and TEP6F3A3 are terminal (both in design today); a modules entry takes ONE path, so one hooks/index.ts importing every register.ts would also switch on the liveness mod and the secret-shield mod. The owner order of 2026-12-19 asks for a nudge mod. Options for the owner: (a) a nudge-only index.ts that imports only the nudge mod, with the gate test narrowed to the secret-shield mod; (b) wait for the two gate cards. Not decided; nothing proposed to the owner yet. STEPS (each with its check): 1 research, read-only, what a mod can observe and do for an idle session (idle or Stop events, clock, a way to type a prompt, a way to read the board), from the mods docs skills; 2 fix the presence filter so peer messages and hand-backs do not stamp user presence, with a test on the hook; 3 build the mod: on idle with open cards or issues, nudge by a named next card, independent of the heartbeat cron, with a cap so it cannot loop; 4 register it, publish.py _MOD_TESTS; 5 field check in a live session.

## Done when

A live idle session with an open board receives the nudge without a heartbeat fire; a peer message does not mute it; the mod has its own tests; the gate conflict is settled and recorded.
