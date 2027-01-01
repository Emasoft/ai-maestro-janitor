---
trdd-id: POA0157J
title: Read the harness's own prompt_cache status object as the primary cache-state signal
column: superseded
pre-block-column: 
created: 2026-09-01T19:26:25+0200
updated: 2026-12-26T19:43:19+0100
current-owner: janitor-main-session
task-type: feature
scope: project
project-id: ai-maestro-janitor
severity: high
min-approval-requirement: none
blocked-by: []
npt: []
eht: []
relevant-rules: []
external-refs: [TRDD-2F3I2P18, TRDD-1QJIZFFW]
unblock-when: [decision:owner-on-agentlenspro-integration]
blocker-probe: [trddgrep, show, POA0157J]
blocker-holds-if: match:DECIDED
blocker-probe-canary: match:POA0157J
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-26T19:36:14+0100
status: archived
superseded-by: [5AFVXQKS]
---

# The harness now publishes warm/cold directly — prefer it over inference

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-09-02

**Fork decided: (a), upstream.** Filed AgentlensPro#19 (own repo) asking the status-line
wrapper to persist the `prompt_cache` object per session and expose
`agentlenspro cache-state [--session] [--json]` (`warm|cold`, exit 2 + empty stdout for
cannot-answer, same contract as `cache-expired`). Checked first, 2026-09-02, on 2.33.2: nothing
under `~/.agentlens/` or `~/.claude/agentlens/` carries warm/cold or a hit ratio, `forensics.db`
has only `api_calls`/`call_content`/`call_injections`/`index_state`, and `--help` lists no
cache-state verb — the one `external_clear.py` calls "announced". Option (b) rejected: it
rewrites a user-owned status-line command from a plugin and leaves two tools parsing one payload.

**NEXT ACTION (when #19 ships):** pin the reader to the verb's `--json` output (field names
from the live object, box 1), then step 2 of the design below — prefer the fresh first-party
signal in `cache_certainly_expired`, tri-state preserved, fall through unchanged when stale
or absent.
2026-10-08 (probe caveat, review round on 3bc36585): this card's blocker-probe is a REASSESSMENT RECIPE, not an auto-clear — it probes this card's own show output for DECIDED, which appears only when the owner's decision is written into the card (the decision: unblock-when kind never auto-clears). 'Probe exists' does not mean 'probe decides'.
2026-11-15 (main agent): blocked-by gh:AgentlensPro#19 is CLOSED (gh issue view, checked 2026-11-15); the technical blocker is gone. What holds the card is only unblock-when decision:owner-on-agentlenspro-integration, and no owner decision is recorded here (the 'Fork decided: (a), upstream' line has no attribution). The closed ref stays in blocked-by because a decision-only blocker has no legal spelling (Emasoft/ai-maestro#177); the validator's BLOCKER-RELEASED on it is #188. Owner question: decide the AgentlensPro integration, then this card returns to todo.

## Why

Claude Code 2.1.251 added a per-session prompt-cache line to `/cost` and a matching
**`prompt_cache` object for status line scripts**: hit ratio, misses, tokens re-cached,
**warm/cold**. Everything `cache_certainly_expired` currently derives — via an agentlensPro
subprocess, TTL floors, and transcript-mtime arithmetic — the harness now states first-hand,
per session, on every status-line refresh. Also relevant: 2.1.243 added `promptCacheTtl` /
`subagentPromptCacheTtl` settings (API-key/cloud-provider users), and 2.1.248 fixed the
once-an-hour cache miss from tool re-render after OAuth refresh plus the ScheduleWakeup
definition flip on overage — two burn sources our heuristics may still be compensating for.

## The design

1. The janitor's status-line script (or a tiny dedicated one, if the user runs their own)
   persists the latest `prompt_cache` object + timestamp to
   `.janitor/state/prompt-cache-status.json` on each refresh — zero model cost.
2. `external_clear.cache_certainly_expired` prefers that file when FRESH (age under one
   status refresh interval + slack): `cold` ⇒ True, `warm` ⇒ False, stale/absent ⇒ fall
   through to the existing agentlens probe + age arithmetic unchanged. Same tri-state
   contract: an unreadable file is no signal, never `False`.
3. `/janitor-token-report` gains the real hit ratio / tokens-re-cached figures.

## Acceptance

- [ ] `prompt_cache` persisted from the status line on this machine (verify the field names
      against the live object, not the changelog prose)
- [ ] `cache_certainly_expired` prefers the fresh first-party signal; falls back cleanly
- [ ] tri-state preserved (unreadable ⇒ None) with tests
- [ ] pytest + ruff + mypy green

## Notes and lessons learned

- **Delivery channel verified 2026-09-01**: this machine's statusline is `agentlenspro
  statusline --inner '<venv python> ~/.claude/statusline.py'` (refresh 3s) — the
  `prompt_cache` object arrives in the OUTER wrapper's stdin JSON, and that wrapper is
  agentlensPro's code, a DIFFERENT project. So step 1 has a fork to decide at dev time:
  (a) propose the persist upstream to agentlensPro (its wrapper already parses the payload —
  cheapest, but cross-project per `how-to-fix-issues-of-other-projects`), or (b) a
  janitor-owned shim between wrapper and inner script — VIABLE, verified 2026-09-01: the
  wrapper forwards its stdin verbatim to `--inner` (probe JSON piped through
  `agentlenspro statusline --inner 'cat'` echoed byte-identical). Do not edit
  `~/.claude/statusline.py` from a janitor session — it is user-owned machine config.

## Decision 2026-12-26 (board check)

AgentlensPro issue 19, which this card waited for, was closed on 2026-09-25. Whether the plan still fits what was built there has not been looked at: do that first.

## Approval log

- 2026-12-26T19:36:14+0100 — column → todo by main-agent@ai-maestro-janitor. AgentlensPro issue 19 is closed Cleared blocked-by (--clear-blocker override).
- 2026-12-26T19:43:19+0100 — SUPERSEDED by main-agent@ai-maestro-janitor. the code it would improve was removed under TRDD-5AFVXQKS.

## CORRECTION 2026-12-26 19:43 to the decision of the same day

The card also waited for an owner decision on the AgentlensPro integration, which the release to todo overlooked. That question is moot: cache_certainly_expired and its module external_clear.py were deleted in a5bca9843 under the owner order of 2026-11-27 (TRDD-5AFVXQKS), so there is nothing left to improve with this signal.
