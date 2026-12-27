---
trdd-id: GOLIQHY3
title: Enforce the idle main agent nudge as a mod independent from the heartbeat
column: dev
status: tasked
created: 2026-12-19T13:13:07+0100
updated: 2026-12-27T10:39:04+0100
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
2026-12-20 owner, verbatim: "you decide yourself on everything, go on and stop procrastinating! i need the updated version that nudges the agents!" - covers: narrowing the wiring gate test to the nudge mod only, hooks.json modules key, publish.py mod test entry, release via scripts/publish.py, local plugin update.
2026-12-20 agent note (not the owner words): the fourth publish.py --minor run passed every gate (lint, mod suites incl. nudge 33, full tests, CPV strict 0/0/0/0, CI-parity preflight) and stopped at the push: tags v3.12.0 and ai-maestro-janitor--v3.12.0 already exist on origin (earlier 3.12.0 run, Release workflow failed) and point at an older commit, and the script refuses to move a published tag. A local bump commit 87e1ca9fd is unpushed. Open decision for the owner: delete both remote tags by hand and rerun --minor, or publish with --major. Not done: presence fix in scripts/hooks/on-prompt-submit.py (guard refused it), live probe of the mod, claude plugin validate after the modules key.
2026-12-20 agent note (not the owner words): released as v3.13.0 (GitHub release Latest; Release and memgrep binaries workflows succeeded). It carries the nudge mod wiring (hooks.json modules key, gate test narrowed to the nudge-only list), the CPV fixes, and a publish.py baseline fix (baseline = higher of origin plugin.json and highest vX.Y.Z tag; commit e299f34a8) because 3.12.0 was already published from a branch. Installed plugin NOT updated: the guard refused claude plugin update (p(allow) 0.00); the owner can run it with the ! prefix. Still open: presence fix in scripts/hooks/on-prompt-submit.py (guard refused it twice, text in reports_dev/mods-forge-agent/refused-edits-for-main-agent.md part C), live probe of the mod (never run live), claude plugin validate after the modules key (121 TS warnings measured on a stale register.ts), jev-auto-allow issues for the plugin update refusal and the worker rm refusal, worker scratch in reports_dev/sonnet-worker, cspell and changelog regenerated after preflight not pre-checked.
- 2026-12-23T08:51:57+0100: MEASURED IN REAL USE from the transcripts of the open sessions, 2026-12-22 12:30 to 2026-12-23 08:47: 256 nudges in 16 interactive sessions, median 47 s after the last turn ended, 90 percent within 66 s, and the agent answered each within a median of 11 s. Those sessions ran 3.13.2, which waits 45 s; 3.13.3 waits 20 s as the owner ordered and is loaded in a session only after a reload or a restart. At 08:45 HERDR_SUPERVISOR and expert-forger were idle without a nudge, correctly: their boards held no card an agent can work. Not measured yet: the 20 s wait in use.
- 2026-12-24T18:26:06+0100: OWNER RULE 2026-12-24 (verbatim): "if an agent is idle for more than 20 seconds, it must be nudged to resume work, no matter if the user is present or not (unless the user itself wrote a message in the last 20 seconds)." Built in f736cd8a7. Cause of the missing nudges: session.state is busy while any background agent runs, so the mod now follows the turns of the main loop. The heartbeat's 600 s presence mute is 20 s. Kept: Stop pauses the nudge until the next prompt; three nudges without board progress and without a turn of 60 s are followed by waits of 2, 5 and 10 min. Not proven live: that a line left in the prompt box survives the nudge.
- 2026-12-24T21:48:04+0100 — column → dev by main-agent@ai-maestro-janitor.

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
2026-12-19 MODS EXPERT ANSWER, report reports/mods-expert-developer-agent/20261219_133403+0100-nudge-mod-howto.md (I read it whole; V marks are the expert's own: it ran a live probe plugin in a throwaway session, I did not rerun it). Idle signal: the session.state event (status busy, waiting, idle), idle 14 to 407 ms after turn.complete in 4 probe turns. Injection: $.prompt.submit with text and asUser true, called from a $.clock.after timer, never awaited inside a hook; probe nudges started a turn about 20 ms later and the model answered them as user turns; the transcript row still names the plugin. NOT tested by the expert: submit over a non-empty draft, during waiting, during a busy turn, in --bg, in Remote Control, after a 429 stop. Board: one Python CLI scripts/nudge_snapshot.py printing a JSON line, reusing dispatch.py helpers _board_cards, _board_workable_ids, _board_nudge_lease_acquire; mod calls it with $.process.run. Open issues: the issues-watch snapshot is capped at 50 (github-issues-watch.py _LIMIT) while gh shows 92, so the stop condition needs a live gh count with a TTL. Board counts by the expert: backburner 166, design 20, todo 207, plan 1, testing 97, ai_review 4, human_review 17, blocked 46 (558 open) and 92 open issues. Guards: grace after idle then recheck status idle and empty draft; never when not interactive; Esc or Stop is a human veto until a composer or bridge prompt; progress backoff; rate cap; one drainer per project through the existing flock lease. Presence: a nudge text not starting with a janitor marker stamps user presence in on-prompt-submit.py, so the mod must tell the Python hook (ledger of the text hash, or the mod prompt.submit hook sees e.origin.kind). Gate: ship modules as the single entry ./nudge/register.ts, narrow tests/test_secret_shield_wiring_gate.py to allow exactly that entry while blockers are open and refuse any entry whose import closure reaches hooks/secret-shield; publish.py _MOD_TESTS and run_secret_shield_tests.py _MIN_PASSED get a nudge entry.
2026-12-19 DECISIONS TAKEN BY THE MAIN AGENT on the expert four owner questions (mine, not the owner, reversible, say so if you want otherwise): (1) stop rule: nudge while an AGENT-ACTIONABLE card exists (todo, design, plan, verify_assumptions, dev, testing, ai_review) or any open issue exists; backburner, blocked and human_review cards do not count as nudge reasons; with no progress for K nudges back off 2, 5, 15, 30, 60 min and notify; the literal rule over all 558 cards would never end. (2) grace after idle: 45 s. (3) the review mod cost per nudged turn is accepted; the owner ordered the nudge. (4) one drainer session per project root, by the existing flock lease. Build order: A the snapshot CLI with tests; B the mod hooks/nudge with engine tests; C the gate test narrowing, publish.py and runner wiring, and the presence fix in on-prompt-submit.py; D live probe and release.
OWNER DECISION NEEDED before step C: narrowing tests/test_secret_shield_wiring_gate.py. That test guards the secret-shield wiring (blockers 0Y3UW1NF, TEP6F3A3) and the narrowing is my proposal, not an owner decision; I will NOT edit it, nor hooks.json, until the owner says yes. Steps A (snapshot CLI) and B (mod source and tests under hooks/nudge) touch neither and are running on my unconfirmed decisions (stop rule, 45 s grace, review cost accepted, one drainer): if the owner changes any, the cost is a change in logic.ts and the CLI, not a rewrite. Workers were told not to touch git; earlier workers committed anyway (0d0e1bbe4, 412d56c3d, a5a9e3190), so check git log after each.

## Done when

A live idle session with an open board receives the nudge without a heartbeat fire; a peer message does not mute it; the mod has its own tests; the gate conflict is settled and recorded.

## Nudge mod build review

2026-12-19: mod committed b158fa4e0 (tsc 0, 33 tests via liveness assembly). Open nits from the harness review: mutants M28 and M34 survived and are judged equivalent by reading only, not proven; check() catch uses started=0 so a failed clock read gives a near-1970 retry time (fix: fall back to Date.now()); live probe of the final code never ran; validate --strict fails on 121 secret-shield TS warnings once a modules key exists. Gate narrowing needs owner yes.

## Open points

- 2026-12-24: after a refused nudge the wait of 5, then 10 minutes is not reliably ended by a turn of real work. The exemption in decide() (hooks/nudge/logic.ts) needs noNudgeFetchAt, and that is stored only when a board read ends without a nudge, and cleared after a nudge. Fix: keep the time of the refusal or error itself and let a turn of a minute or more after it end the wait. Test: refused nudge, no earlier skip, worked turn, next nudge after 20 s.
- 2026-12-24, done in 4a84d45c9: a turn of a minute or more ends the wait after a refused nudge or a failed ledger write (new field failedAt; the later of the two wait starts counts). nudge 49 pass, entry 28 pass, type check 0 errors; both guards seen red without their line. Not seen in a live session; no test of a failed ledger write; the fix is not in feat/mods-migration yet (second merge). Report: reports/sonnet-worker/20261224_223645+0100-nudge-refused-wait.md.
- 2026-12-24, from TRDD-ADIGRD0T: the nudge must also name uncommitted work. The owner's order of 2026-09-24 asks for 'telling him the pending TRDDs, the uncommitted work'. The heartbeat nudge had that clause (828c884f, seen in a session of 2026-11-04), but the nudge mod names only the card and the counts. To build: scripts/nudge_snapshot.py reports the number of git status entries (read-only, with a timeout), nudgeText adds one clause when it is not zero, one test each.

## Worker result 2026-12-25

The nudge now says how many uncommitted entries the working tree has (owner wish of 2026-09-24). Commits 79f5a3602, 8d73aebe6 and the timeout test after them; report reports/sonnet-worker/20261225_005853+0100-nudge-uncommitted.md. By the report: 16 Python tests, 51 nudge and 28 janitor-mods tests pass, linters clean, five removed guards each turned a test red. ubs lists 8 critical items, 7 of them old; the new one is a comparison of a board hash, not a secret.
Not checked: the nudge in a live session, and a git status that really hangs. Worst case under load is 25 of the 30 seconds the snapshot may take.

## Notes

2026-12-27, main-agent@ai-maestro-janitor: the denial at 2026-12-26 22:58:10 was first read as a stop by the owner that the nudge ignored. The transcript does not support that: the denial carries source user_abort, a third-party mod crashed the hooks worker in the same second, and the turn went on without an interrupt mark. Not proven. No code change. Two things to know: session.stop never fires for a denied permission (engine types), and the pause after a Stop lives in module state, so a replaced hooks worker would lose it (read in the code, not observed).
