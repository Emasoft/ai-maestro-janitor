---
trdd-id: 2V7OAUPE
title: Wire secret-shield into hooks.json and disable jr-redact
column: blocked
status: tasked
created: 2026-11-03T22:46:01+0100
updated: 2026-12-19T12:29:00+0100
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
approval-datetime: 2026-11-03T22:46:01+0100
blocked-by: [0Y3UW1NF, TEP6F3A3, 3GP0D06D, KADV0ZO6, D3R3DVFV, OT4NW627]
unblock-when: [trdd:0Y3UW1NF terminal, trdd:TEP6F3A3 terminal, trdd:3GP0D06D terminal, trdd:KADV0ZO6 terminal, trdd:D3R3DVFV terminal, trdd:OT4NW627 terminal]
pre-block-column: design
blocker-probe: for i in 0Y3UW1NF TEP6F3A3 3GP0D06D KADV0ZO6 D3R3DVFV OT4NW627; do trddgrep --porcelain show $i | cut -f3; done | grep -cE '^(complete|published|live)$'
blocker-holds-if: not-match:^6$
---

# Wire secret-shield into hooks.json and disable jr-redact

## Task
Add "modules": ["./secret-shield/register.ts"] to hooks/hooks.json (path to be confirmed against how hooks.json resolves module paths), disable the jr-redact plugin in the same step, remove "Not active yet." from the three secret_shield_* option descriptions, then run a live probe: a fake token built with printf in Bash output and in an MCP tool result must reach the transcript as a janitor marker, with byte counts of the session .jsonl.
Acceptance gate (must pass before complete): live probe, for both a normal and an error tool result containing a fake token, the model-facing transcript shows the marker and not the token (TRDD-337UVA3J).
Blocked by TRDD-3GP0D06D: the shield is not turned on while its tests run outside the release gate.

## Blocked by
TRDD-0Y3UW1NF (write-back guard) and TRDD-TEP6F3A3 (checks before wiring). TRDD-337UVA3J does not block it: upstream ships without error-result redaction.

Split out of TRDD-M1218EMH.
- Why the trdd:<id> terminal predicates cannot release this card on a failed, cancelled, superseded or refused blocker: trdd-drift _try_unblock (scripts/detectors/trdd-drift.py) restores a blocked card only when the predicate holds (TERMINAL_COLUMNS) and every blocked-by id is in DONE_COLUMNS, so only complete, published or live releases it, and blocker-probe counts those three. A blocker that ends at completed keeps this card blocked (see TRDD-OEEH2W28). Covered by test_try_unblock_holds_when_blocked_by_is_terminal_but_not_done in tests/test_trdd_drift_unblock_when.py. Superseded 2026-12-18, the predicate was removed (Approval log). Since 2026-11-04 the predicate decision:owner-answers-TEP6F3A3-wiring-gate never clears on its own, so the predicates alone cannot release this card until it is removed once the owner has answered TRDD-TEP6F3A3's wiring questions; the wiring gate test (tests/test_secret_shield_wiring_gate.py) reads only blocked-by and does not check that predicate.

## Approval log

- 2026-11-03T22:46:01+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-03T22:46:10+0100 — column → blocked. waits for the write-back guard and the pre-wiring checks
- 2026-11-13 — removed HF7GNHNF from blocked-by: it is complete (URL_PASSWORD step gone, OLD red 3/3 vs NEW linear 3/3). The other blockers and the owner-decision unblock-when still hold.
- 2026-11-13 — blocked-by gained U5O72MGA: the secret shield's JSON_ESCAPED pass may take over the hook's time limit on a long backslash run, and whether a timed-out hook passes text through unredacted is not known. Wiring waits until U5O72MGA's Done-when (1) answers that.
- 2026-11-14 — correction to the 2026-11-13 U5O72MGA entry: read 'may take over the hook's time limit' as 'may exceed the hook's time limit (not yet confirmed)'; the limit itself is an assumed 10 s, not confirmed (see U5O72MGA).
- 2026-11-14 — blocked-by lost J0TBHZ15 (complete: jr-redact measured against the shield). Its jr-only gaps are on TRDD-6A3XW3VO, which must be closed or recorded as KNOWN-MISSES before jr-redact is disabled.
- 2026-11-14 — blocked-by gained 6A3XW3VO, so the guard 'close or record the jr-only gaps before jr-redact is disabled' is a graph edge, not prose. Measured cost: the shield is about 7x slower than jr-redact on a 512 KB input (21.3 vs 3.0 ms median, function level).
- 2026-11-14 — owns gap (7) from 6A3XW3VO: while both mods run, jr-redact rewrites [JANITOR-REDACTED:<kind>] (kind url-password) into [REDACTED:password] (3 of 35 marked inputs, function level). Disabling jr-redact here closes it.
- 2026-11-14 — blocked-by gained A7RII4DN: the jwt rule is superlinear on a long eyJ run (about 600 ms at 64 KB, extrapolated near the hook limit at 256 KB).
- 2026-11-14 — Done-when gained the gap-7 check (from 6A3XW3VO, review 2026-11-14).
- 2026-11-14T02:38:41+0100 — A7RII4DN removed from blocked-by by main-agent@ai-maestro-janitor: archived complete in e8b82df3 (jwt rule made linear in 4970ff1f); removal committed in 831e6c4e.
- 2026-11-14T03:28:41+0100 — 6A3XW3VO removed from blocked-by by main-agent@ai-maestro-janitor: closed 2026-11-14, archived complete (closing commit SHA is in the commit message); removal committed with it.
- 2026-11-14 — 6A3XW3VO closing commit: 699bf917
- 2026-11-14T03:43:41+0100 — U5O72MGA removed from blocked-by: closed 2026-11-14, archived complete; JSON_ESCAPED linear in f38c30c8
- 2026-12-18T11:27:52+0100 — main-agent ruling under the owner delegation of 2026-12-12 ('decide yourself from now on') and the owner order of 2026-12-18 ('the janitor must redact all secrets before they enter the context and are read by the agents', full text on TRDD-RYFF7ZZR). Model copy: keep the withheld notice. Stored and shown copy: fail closed, so wiring includes a tool.call .catch that withholds (TRDD-D3R3DVFV). TRDD-TEP6F3A3 wiring-gate questions: wiring still waits for AGOEWF2E, and jr-redact was measured (J0TBHZ15, 6A3XW3VO complete). The three decision: predicates are removed; the owner can veto.
- 2026-12-18T11:36:07+0100 — correction to the ruling above. 'Fail closed' covers only a throw or overrun that a .catch receives. Still fail open: a hook that crashes or blocks the shared hooks worker unloads the mod (reports_dev/shield-unify/mechanism.md section 3); values nested deeper than 12 levels are not scanned (TRDD-UBWU9AQC); thinking and tool_use input are not scanned. The TRDD-D3R3DVFV catch is not built yet and must withhold in every branch, never call next(e). TRDD-TEP6F3A3 exit question (a slow step that is the engine's own): bound the input and withhold past the bound; a step that cannot be bounded keeps wiring waiting on TRDD-OD5Z90YL. TRDD-D3R3DVFV is added to blocked-by.
- 2026-12-18T11:36:07+0100 — AGOEWF2E removed from blocked-by: closed complete.
- 2026-12-18T12:59:08+0100 — inferred, from code, not observed: jev-auto-allow 0.3.3 (user scope, enabled) also redacts tool results (classic PostToolUse and tool.run errors, only while the mod is on, unredacted on failure) through secrets-shield-core, writing janitor-form marks. Wiring must settle its order with the shield, besides disabling jr-redact.
- 2026-12-18T15:01:17+0100 — owner, verbatim: 'once again the janitor failed to redact the tools output secrets to avoid the agent read them! fix this!' (with a jev-auto-allow warning line). Finding: that warning is jev-auto-allow's, caused by the library rewriting a home path without a mark (reproduced); the janitor itself still redacts no tool output, so this card is the fix and is the priority after release run 11.

## Notes

2026-11-04 — when jr-redact (from the claude-code-mods marketplace) is enabled alongside the janitor shield, both rewrite the same tool results; jr-redact marks them [REDACTED:<kind>] but passes error results unredacted (register.ts:11, found by a corpus miner), and its password rule can also replace the username (redact.ts:32). If jr-redact stays enabled, decide the two redactors' order and whether a value already marked by one is left alone by the other before this card turns the shield on; if this card disables it as planned, the ordering question is moot.
- 2026-11-05 — No automated gate runs the secret-shield TS suite: scripts/publish.py stage_tests runs pytest only, no .github workflow calls claude plugin test, and nothing type-checks hooks/. This covers every shield family so far (d711e5f8, dbd5aaf9, 28b42512). The tests run only when someone runs them by hand in a scratch plugin shell; the real hooks/hooks.json names no module yet.
- 2026-11-05 — The TS-suite publish gate is tracked in TRDD-T36Z4ACR.
- 2026-11-05 — Owner decision ("you must stop any work on the rotator code too. also never write or present anything in repos not belonging to Emasoft (me) unless i explicitly ask you to. measure and fix everything you said. you can file any bug you want in my Emasoft repos. but the trddgrep is now handled by the 3-pillars-task-system plugin. you can sendmessage to it, a claude instance updating the plugin it is running right now."). Read as: no upstream report of the URL-password slowdown; it is measured and fixed here (TRDD-OD5Z90YL diagnosis, TRDD-AGOEWF2E long-password miss), and jr-redact is measured before it is disabled. This card stays blocked until those land.
- 2026-11-05 — blocked-by now also names AGOEWF2E, HF7GNHNF and J0TBHZ15, the three items the owner-decision note above waits for. The 'Read as' reading in that note was put to the owner, whose next message ('decide yourself on anything else, but decide on verified facts') did not contest it. Correction to commit f0453a7d: its message says 'until both land'; the blockers are three.
- 2026-11-13 — TRDD-R9NLNV3W's liveness hooks module (hooks/liveness/, unwired) also needs the plugin's single modules slot; wiring must use one shared entry module registering both the shield and liveness.
2026-11-15 added by TRDD-M1218EMH item 5 (3907ae2c, 913f1db0): wiring must also update README.md: the heading 'Secret shield (vendored, not active yet)', its anchor #secret-shield-vendored-not-active-yet in the Configuration table row for secret_shield_enabled, and the 'Not active yet' paragraph; plus the 'Not active yet.' text in the plugin.json userConfig descriptions and the PROJECT memory page secret-shield (its not-loaded atom).
2026-11-15 blocker-probe fixed: it counted 3 ids (0Y3UW1NF, TEP6F3A3, 3GP0D06D) while blocked-by lists 5, so it read released with KADV0ZO6 and AGOEWF2E still open; it now counts all five (holds-if not-match:^5$). Also, from the advisor: the README and plugin.json say secrets are hidden before the session transcript sees them, but TRDD-5KLWOC0U leaves the stored structured toolUseResult record unverified and MCP error rows were never probed; the live probe of this card must settle both before that claim is made unconditionally.
Superseded 2026-12-18, decision predicates removed. 2026-11-15 scope of the blocker-probe: it counts the blocked-by ids only. The three decision: predicates in unblock-when hold the card on their own and never clear by themselves (see Owner decisions open), so a probe that reads 5 does not mean the card may move.
2026-11-15 for the wiring rewrite of the secret_shield_enabled description (harness review): its storage clause 'before they are stored in the transcript' rests on TRDD-337UVA3J's Bash probe of the stored tool_result row, like the error clause; when this card removes 'Not active yet', scope both clauses to the probes it runs (Bash and MCP, normal and error) instead of only the error clause.
OWNER 2026-12-19, verbatim, typed to the ai-maestro-janitor main agent: make sure that when the secrets-shield-core library implement those functions, the janitor scanner/redactor using the secrets-shield-core lib will make usemof them when opportune, bot for file scanning and tool output scanning or git history scanning. Context: the functions are the context-based judgement of a string (a git hash, a stored-vault hit treated as a hint and not a verdict) and the removal of a wrongly redacted value with restore by id; see RYFF7ZZR for the owner words in full. The janitor wiring is to be done after the library releases them, and is gated also by the wiring gate cards listed under Blocked by.

## Done when

- [ ] jr-redact is disabled, and a test or live check shows shield markers reach the transcript unrewritten (gap 7 from TRDD-6A3XW3VO).
- [ ] A token written after a colour code (ESC [ 31 m) is hidden by the shield, checked with a single coloured copy of a new value; fix this before wiring (TRDD-Q6LPJTPO).
- [ ] Before wiring, also hidden, made-up values, printed once each: a bearer value with the code between Bearer and the value, a token followed by an erase code (grep --color), and a token after a bare ESC.
- [ ] Before wiring, the whole token split by a BEL-ended terminal link code is hidden (made-up value; untested on the installed tools).

## Owner decisions open

Hook timeout, model copy (from TRDD-U5O72MGA's Done-when (1) answer, read from the mods docs and register.ts, not observed live): session.append withholds a row whose scan did not finish (fails closed): accept the withheld notice in place of the content?
Hook timeout, stored and displayed copy (same source): tool.call has no .catch, so a tool result whose scan outlasts the 10 s limit is expected to be stored and shown unhidden (fails open): accept, or make it fail closed? f38c30c8 removed one known cause (JSON_ESCAPED); TRDD-MEYVDFJ9 audits the others.
CLOSED 2026-12-18 by the Approval log ruling, this gate no longer applies. Was gated: unblock-when carries decision:hook-timeout-model-copy and decision:hook-timeout-stored-copy; a decision: predicate never clears on its own, so the card stays blocked until the owner answers both, even after its blocked-by cards close; the owner's answer clears a predicate: remove it with the answer quoted verbatim in the Approval log.
