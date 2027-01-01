---
trdd-id: F6LC853D
title: Sessions freeze for hours waiting on a model request and the idle nudge never fires for them
column: todo
status: tasked
created: 2026-12-22T18:13:21+0100
updated: 2026-12-27T15:19:37+0100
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
approval-datetime: 2026-12-22T18:13:21+0100
pre-block-column: dev
unblock-when: []
review-after: 2026-12-27
---

# Sessions freeze for hours waiting on a model request and the idle nudge never fires for them

OWNER 2026-12-22 (verbatim): i can't believe you still haven't implemented the mod to nudge the main claude! I have 16 instances of claude code idle because of that! the janitor is not doing its job of ensuring continuity! / it is not working at all. i had to wake up each of those sessions personally. The owner then sent 38 docs links to read in full; the 20 pages are saved in reports_dev/main-agent/cc-docs.

MEASURED from the transcripts of the 16 sessions, 2026-12-22: (1) FROZEN, not idle: ub-mode-gates and reminzer end at an api-request record of 12:36 and 12:37 after a human prompt and hold no reply hours later; tldr-code froze 168 min after a nudge at 12:35, 3-pillars 166 min after a human prompt. claude agents reports them busy, so the nudge skips them. pid 6846 (ub-mode-gates) still held an open connection to the API. (2) Ticket sessions show the same shape (TRDD-55NZ3T47); ticket GQ0CVYXQ logged api-request at 22:54, 05:00 and 11:05 UTC, six hours apart. (3) The nudge works when a session is idle: fastedit got 28 or more. (4) It goes silent by our own rules: no-progress backoff up to 60 min, board-error backoff up to 60 min, one refused nudge or a Stop until the person types, and a session with background work.

LIKELY CAUSE of the freeze, not proven: scripts/lib/settings_ensurer.py sets CLAUDE_CODE_RETRY_WATCHDOG=1. By the docs, a request that meets a usage limit then waits for the reset with no cap, and CLAUDE_CODE_RETRY_WATCHDOG_USAGE_LIMIT_RECHECK_MS is unset, so no check is made whether the limit was lifted, for example by an account switch. No 429 was seen in a log.

PLAN: a. settings_ensurer adds CLAUDE_CODE_RETRY_WATCHDOG_USAGE_LIMIT_RECHECK_MS=60000 (minimum 60000, claude 2.1.305 or later, read at start of a session). b. Cap the nudge backoffs at 10 min. c. Detect a busy session with no transcript growth for N minutes and recover or alert. d. Re-check the idle rules against the docs pages the owner sent.

## Approval log

- 2026-12-22T18:13:21+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-22 done: settings_ensurer adds the usage-limit recheck at 60000 ms (20 tests pass); nudge backoffs capped at 10 min with a test (34 pass). Read by me: the mods API page whole and the session-state sections of agent-view; a worker reads the other pages. Docs facts: prompt.submit waits until the session is idle, so a nudge can never free a frozen session; mod timers keep running between turns; after a Stop every call that starts work is refused until the person types; claude agents status is only busy, waiting or idle, with no value for a stalled request. NOT done: detection and recovery of a frozen session (busy, no transcript growth), and the no-nudge windows after a refused nudge and during background work. The settings key reaches a session only at its next start. Publish run 12 failed on three timing tests of the secret shield under load, not on this work.
2026-12-22 cause, strong evidence: the frozen sessions sent their request at 12:35 to 12:37 local; at 12:43:50 Claude Code logged that the signed-in claude.ai account changed (tldr-code, 3-pillars, reminzer); the requests stayed unanswered until the owner typed into each session by hand from 15:21, after which tldr-code and 3-pillars logged that the earlier thinking came from another organization and then worked at once. So a request started under the old account is never re-sent under the new one. In ub-mode-gates and reminzer the owner's typed text is still queued behind it. No 429 is logged. NOT verified: that the recheck setting asks with the new account. Recovery idea to test: interrupt the turn, then send continue; after an interruption only the person's input lifts the refusal, so a mod cannot do it alone, but a typed Esc plus text can. Read whole by me: cross-session-messaging and goal. Useful: a peer message is read between tool calls or starts a turn when idle, so it cannot free a frozen session either; goal check-ins start a turn while idle with background work running, at most three.
2026-12-22 evidence: the reminzer screen read 'Weekly limit reached, retrying in 9s (5pm), attempt 1/100', so for that session the freeze is a usage-limit wait, PROVEN. For ub-mode-gates, tldr-code, 3-pillars and the ticket sessions (TRDD-55NZ3T47) the same cause is INFERRED from timing. ub-mode-gates resumed by itself about 6 h after its request (12:36 to 18:38). Correction: typing did not free tldr-code and 3-pillars, Esc did; both logged 'Request interrupted by user' and worked within 30 s, while text typed at 12:45 stayed queued until 15:23.
2026-12-22 next build: all owner sessions run in Herdr, which the janitor does not support. A daemon chore will use the hc command (ls, get, read, interrupt, send). First version: act only on a session whose screen shows the usage-limit wait after the account changed, never on a busy session without that text (a long build looks the same), never over a draft, never on a permission prompt, never with --force; start in report-only mode.
2026-12-22 recovery chore built, commit f2f5c2511 on feat/herdr-recovery, default report-only. Its three test files pass (55, 13, 43); 3 of 32 condition-removal checks confirmed, 29 still to run. The detector finds the wait on the real reminzer screen captured today. Not proven on a real frozen session: the account-change test, the stop key and the send. Before mode on: check in real logs whether a retry writes a new api-request record, because that would hide an earlier switch.
2026-12-22 owner (verbatim): 'the most important nudge is the one that happens as soon as the agent becomes idle.' Then: 'no, let's just wait some 20 seconds of time after it becomes idle, before nudging it. sometimes a main agent resume the work by itself.' And: 'of course if it has resumed working, the nudging will not necessary anymore.' Done in 4aa8f4152 and corrected in 7b97fd7da (work is the length of the turn, not the time since the last nudge); both are in the 3.13.3 release run. Two edge cases of missed or doubled idle events are fixed on release/next-3.13.4.
2026-12-23: the checks that remove one safety condition at a time from the Herdr recovery are PAUSED at 5 of 32 confirmed (agent and live tonight, 3 before). They were stopped by the main agent to leave the CPU to release 3.13.3 and nothing restarts them by itself. Restart after the release: python3 reports_dev/sonnet-worker/herdr_runs.py mutations, with no release running. The recovery stays in report mode until they are done.
- 2026-12-26T07:41:14+0100 — column → blocked by main-agent@ai-maestro-janitor. waits for a live event, see Parked 2026-12-26; re-check 2027-01-26
- 2026-12-27T15:17:41+0100 — column → todo by main-agent@ai-maestro-janitor. the awaited event happened on 2026-12-27; the remaining checks can be worked

## Parked 2026-12-26

No work is left here; one real event is missing: A real frozen session is logged by the chore as a usage-limit wait with 'would press the stop key and send continue'. Check: rg 'herdr-recovery: .*usage-limit wait' ~/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state/daemon.log. Read the whole card before acting on this verdict. Also look at the one screen rejected on 2026-12-25T06:11:52 as a possible detection miss. Look again on 2027-01-26, or earlier when the event is seen.

## Event seen 2026-12-27

The event this card waited for happened on 2026-12-27, in report mode. From 09:46 to 09:56 the chore logged a usage-limit wait on 16 Herdr terminals. At 10:06:31 it logged that the signed-in account had changed, and by 10:06:34 it had named 12 of the 16 with "would press the stop key and send continue". In mode `on` it would have started to free them then. In the janitor session a person interrupted by hand at 10:06:30 and typed resume at 10:16. So the detection, the account test and the choice of terminals work on real frozen sessions; the key press and the send have still never run on one.
To explain: at 10:04:15 one pass saw the retry text on 16 screens and accepted none, while the passes before and after it accepted them, so the status row must have read differently for a moment. Four of the 16 were not named after the change (t8, t3n, t2f, t2y); t3n is the session that a person had just interrupted. At 10:08 two terminals (t15, t52) were in a wait again with a request sent after the change.
NEXT ACTION: finish the 27 of 32 checks that remove one safety condition at a time (python3 reports_dev/sonnet-worker/herdr_runs.py mutations, through the CPU gate), then one real run in mode on, then make `on` the default. The mode is the setting CLAUDE_PLUGIN_OPTION_HERDR_RECOVERY_MODE; no key for it stands in plugin.json, so a user cannot find it. This is the work with the most value for the owner, who had to wake 16 sessions by hand on 2026-12-22.
