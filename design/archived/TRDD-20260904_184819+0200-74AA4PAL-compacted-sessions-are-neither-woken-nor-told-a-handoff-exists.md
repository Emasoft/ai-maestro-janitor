---
trdd-id: 74AA4PAL
title: compacted sessions are neither woken nor told a handoff exists — two independent gaps
column: superseded
created: 2026-09-04T18:48:19+0200
updated: 2026-12-26T05:46:37+0100
current-owner: janitor-main-session
task-type: bugfix
priority: high
severity: high
scope: project
project-id: ai-maestro-janitor
min-approval-requirement: user
labels: [continuity, hooks, compaction, handoff, owner-reported]
relevant-rules: []
npt: []
eht: []
implementation-commits: [ff6a7810, 3deaf13c]
external-refs: [TRDD-PXP08ZQC, TRDD-1QJIZFFW, TRDD-2F3I2P18]
review-after: 2026-10-24
status: archived
unblock-when: [log:.janitor/logs/post-compact-resume.log matches deferred recheck child started]
pre-block-column: todo
blocked-by: []
blocker-probe: cat "$(git rev-parse --show-toplevel)/.janitor/logs/post-compact-resume.log" 2>/dev/null | grep -c "deferred recheck child started"
blocker-holds-if: not-match:^[1-9][0-9]*$
assignee: main-agent@ai-maestro-janitor
superseded-by: [5AFVXQKS]
---

# Compacted sessions are neither woken nor told a handoff exists

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-09-04

> **2026-09-05 13:28 — correction to ff6a7810's message, after reading `resume_trigger.py`
> myself:** its only pre-fire check is flag presence (`:81`, `any(Path(p).is_file() …)`) plus
> the pane `send_self_command` resolves; there is no session-identity check on EITHER path —
> confirmed, not inherited from the worker. The residual "orphaned pusher" risk (a pane whose
> session changed while its `resume-after-compact.flag` survives) is bounded by the NEXT
> HEARTBEAT that consumes the flag (`dispatch.py:1198`) or reports it orphaned — NOT "by the
> flag's lifetime" as the commit says: on an unarmed session no heartbeat fires and the flag
> survives indefinitely, which is exactly the case GAP 1 above documents. Same risk on both
> paths; unchanged by the deferred push.
>
> **OWNER REPORT (2026-09-04, verbatim intent):** *"all claude code sessions were idle after
> compaction, and I was forced to type the command to resume. and even so they were unaware of
> any handoff."* The owner also recalled asking for the handoff to be fully scripted via
> `llm-ext` from the session JSONL, costing zero tokens, and believed the post-compaction hook
> had been removed.
>
> **THE PREMISE IS WRONG AND THAT MATTERS: NOTHING WAS REMOVED.** `PreCompact` and
> `PostCompact` are wired in `hooks/hooks.json:231-252`, in the repo **and** in the installed
> 3.4.14 cache; `pre-compact-handoff.py`, `post-compact-resume.py` and `resume_trigger.py` all
> exist, and **both hooks demonstrably fire** — `pre-compact-handoff.log` records a handoff
> written on every compaction (22,702 bytes at 13:20 today), `post-compact-resume.log` records
> the resume flag written every time. The zero-token composition the owner asked for is also
> built (`agent-handoff-compose.log`; this session's SessionStart said *"auto-composed with no
> model turn"*; card TRDD-PXP08ZQC, `testing`).
>
> **⇒ THE FAILURE IS IN DELIVERY, AND IT IS TWO SEPARATE BUGS. Fixing one leaves the other.**

### GAP 1 — the wake: the push is suppressed on most auto-compactions

`post-compact-resume.py::_maybe_push_resume` (`:374`) skips the `/janitor-resume` push whenever
`_user_recently_active` (`:302`) is true: a keystroke within `_PUSH_GRACE_DEFAULT_S = 20`s
(`:258`) **or** a genuine prompt within `_PUSH_PROMPT_WINDOW_DEFAULT_S = 300`s (`:270`).

**MEASURED DIRECTLY — two greps, no join, no attribution: 63 of 115 push decisions were
SUPPRESSIONS** (52 fired + 63 suppressed, across 19 distinct sessions in
`post-compact-resume.log`). **That number alone motivates both cards** and depends on nothing
below.

**INDICATIVE ONLY — a trigger-attributed join** (each push line matched to the nearest
preceding `pre-compact-handoff.log` entry in the same session, ≤600 s):

| compaction trigger | push SUPPRESSED | push fired | suppression rate |
|---|---|---|---|
| **auto** | **45** | 23 | **66%** |
| manual | 18 | 29 | 38% |

**Why "indicative" and not "measured": the join's error may CORRELATE with the very variable it
attributes.** The two logs do not pair 1:1 — a PreCompact hook timeout, or a compaction whose
push line never landed, breaks the pairing and the join has no 1:1 check — and an
auto-compaction firing mid-turn under load is precisely when a hook is most likely to time out.
So both numerator and denominator can move, and not proportionally. An earlier version of this
card called the ratio "the finding" while disowning the counts it is computed from; that was
keeping a conclusion after discarding its inputs. **Neither fix depends on which trigger
dominates**, so nothing is lost by labelling it honestly.

**⚠ Numbers to trust, because the first committed version of this card got them wrong.**
115 is *push decisions*, not compactions — `pre-compact-handoff.log` records **207** actual
compactions (104 auto / 102 manual / 1 unknown), and the two logs do not pair 1:1: a PreCompact
timeout, or a compaction whose push line never landed, breaks the pairing, and the join has no
1:1 check. The first version said "113 compactions, 8 sessions" — both wrong (the tally sums to
115, and the log holds 19 distinct sessions). **The 66%-vs-38% ratio is the finding; the
absolute counts are a join over two logs that were never designed to be joined.**

The gate's own justification is *"an attended user is left alone (**the cron still resumes
them**)"*. **That fallback is unsound**, on one measured and one inherited ground:

- the cron can be **absent entirely** — **MEASURED**: this session ran **2h53m with no cron at
  all** (`CronList` → "No scheduled jobs"), because an arm was reported without being performed;
- an idle session's heartbeat demotes to the `*/30` **slow floor** — up to 30 min to the next
  wake. **INHERITED from the janitor-arm skill's prose, NOT measured this session.** Verify
  before relying on it.

### GAP 2 — the knowledge: the compact path NEVER injects the handoff

`on-session-start.py:304` defines `_inject_post_clear_handoff` (called at `:529`), gated on
`resume-after-clear.flag`. **There is no compact equivalent.** After a compaction the handoff
is written to disk and the agent is left only `resume-after-compact.flag` — it learns a handoff
exists ONLY if a nudge arrives telling it to read the file.

**How this was established — and it took THREE attempts, the first two of which tested the
wrong thing.**
- *Attempt 1 (unearned):* one `grep … | head -25` of a single file. An unbounded negative from a
  truncated search — `on-session-start.py` is **1035 lines**, so the truncation hid 97% of it.
- *Attempt 2 (still unearned):* `grep -rnE "def _?inject|_inject_post" scripts/`. **This tests a
  NAMING CONVENTION, not the mechanism.** A SessionStart hook injects context by writing to
  **stdout** (or `hookSpecificOutput.additionalContext`) — no function named `inject*` is
  required. Proof in this session: `on-session-start-trdd-state.py` injected the in-progress-TRDD
  banner with a bare `print(...)` at `:253`, and that file matches the pattern nowhere.
- *Attempt 3 — by mechanism, and this one holds:*
  1. **Flag reachability.** Every `resume-after-compact` reference in `scripts/` lives in
     `dispatch.py`, `resume_trigger.py`, `hooks/pre-tool-token-budget.py`,
     `hooks/post-compact-resume.py`, `hooks/on-session-end.py`, `lib/orphaned_resume.py`,
     `lib/orphaned_memory_maint.py`, `detectors/orphaned-resume-flag.py`. **None of the four
     `on-session-start*.py` files is in that list** — a SessionStart hook cannot gate on a flag
     it never reads.
  2. **Flag-free branch ruled out too** (the file already knows how to find a handoff without a
     flag — `_emit_manual_clear_pointer:258` uses `handoff_files.newest_group`): `grep -n
     "compact" scripts/hooks/on-session-start.py` over all 1035 lines returns **six hits, every
     one a comment** (`:142`, `:463`, `:478`, `:928`, `:998`, `:1005`). No compact branch exists.
  3. **All 12 `print()` sites in the file enumerated**; the only handoff one is the
     `_inject_post_clear_handoff(state)` call at `:529`, inside the clear-flag branch.
  The flag's other references **write** it (`post-compact-resume.py:238-239`), **consume** it
  into a heartbeat cue (`dispatch.py:1198`, surfaced `:3493`), or report it **orphaned**
  (`lib/orphaned_resume.py:129`).
**And the fix is cheap because the hook ALREADY RUNS after a compaction** — `:998-1005` states
it outright: *"`clear` and `compact` re-enter SessionStart inside the SAME process"*, measured
there on 2026-08-11. Nothing needs to be newly wired; a branch needs to be added.
*Precisely, then:* the compact path's ONLY delivery is the heartbeat **cue** — which does carry
a pointer to the handoff file (this session received exactly such a cue at 18:05) — and that cue
is gated behind GAP 1. Injection at SessionStart, which needs no nudge at all, exists only for
`/clear`.

**So the two gaps compound**: suppress the nudge (GAP 1, the majority case on auto-compaction)
and the agent gets neither the wake nor the knowledge. This is exactly the owner's second
sentence — *"even so they were unaware of any handoff"* — and no amount of fixing GAP 1 answers
it, because a woken agent with no handoff still does not know what it was doing.

### What is NOT established

- **That these specific suppressions are the panes the owner saw idle.** The 45 auto-suppressions
  span sessions `d30bf250`, `f30d785b`, `9cce454c`, `ee8f1ca7`, `71542cad`, `fdd47fb6`; nothing
  ties them to the owner's observation. **The dead cron above is a second, sufficient cause of
  the same symptom.** Both are real; which hit which pane is unknown.
- Two claims I published to the owner before measuring, **both wrong**, recorded so they are not
  re-derived: (a) *"the 5-minute window bites hardest on MANUAL compaction"* — inverted, auto is
  suppressed at 66% vs manual's 38%; (b) *"all pre-compact entries say `trigger=manual`"* — that
  was a 10-line tail; the real split is **104 auto / 102 manual**. A raw "63 suppressed" tally is
  also uninformative on its own: a suppression on a genuinely attended pane is the gate working.

**2026-09-08 — vs owner ruling TRDD-7MGJYLY5:** CONSISTENT WITH R2 — the remaining scope after the
split is the deferred continuity push alone. The pre-split acceptance bullet "A session that
AUTO-compacts has the handoff in its context without any nudge firing" is OES0NN3F's scope and
conflicts with R2 there; strike or cross-reference it, do not re-verify it here. R1/R3/R4:
outside this card's scope (silent, not deficient).
2026-10-05 — FIELD CHECK, from a worker's read of the logs, not re-read by the main agent: two auto-compactions after install (both on 2026-10-05): both pushes deferred (attended); first ended moot (flag already consumed), second shows no outcome line within 80 min; 0 'fired after deferral' lines. The card stays in testing; its event is still ahead. OPEN FINDING: a deferred push was logged on 2026-10-05 and no outcome line followed in about 80 minutes, although the code is said to log one every time; not investigated.

## Adversarial review resolution (2026-09-05) — recheck-guard question

**Deviation from the original plan, recorded verbatim:** the re-entry sentence in the
original plan was unsatisfiable; a bounded detached recheck child (60 s cadence, 15 min
cap — `_defer_push`/`_run_deferred_recheck`, `scripts/hooks/post-compact-resume.py:434-503`)
supersedes "no new timer" for this path.

**Review question:** does the recheck re-validate the SESSION (not just the flag and the
pane) — the same identity check `resume_trigger.py` applies on the direct path?

**Finding (verified from source, no gap):** `resume_trigger.py`'s direct (2 s) path carries
**no stronger session-identity check than flag presence** — it does not compare a stored
session id, pid, or transcript path anywhere. Pane targeting is `$TMUX_PANE` /
`$ITERM_SESSION_ID`, env vars set once by the terminal and inherited unchanged down every
child process (`scripts/lib/terminal_trigger.py:1478-1494`) — stable for the *pane*, blind to
which process currently occupies it, on BOTH paths equally. So "mirror the direct path's
session check" has nothing extra to mirror; what the direct path actually relies on is the
flag's existence, re-checked at multiple independent layers:
1. `_run_deferred_recheck` itself re-reads `resume-after-compact.flag` before calling
   `_fire_push` (`post-compact-resume.py:481-484`).
2. `resume_trigger.py:81` re-checks the same flags at its own fire time (called fresh by
   `_fire_push`, not cached from the deferred child).
3. `send_self_command`'s `abort_unless_any` is threaded into the DETACHED TYPER CHILD's own
   `--__send` payload (`terminal_trigger.py:1388,1601,1672`) and re-checked again at TYPE
   time, in a process separate from both (1) and (2).

So the deferred path performs a **strict superset** of the direct path's checks (three
re-checks of the same guard vs. the direct path's one), not a weaker one. Conclusion:
**no additional guard needed** — verdict is CONFIRM, not FIX. Gates re-run clean:
pytest 42/42, ruff clean, mypy clean, pyright 0/0. Full command output:
`reports/board-drain/20260905_131900+0200-74AA4PAL-recheck-guard.md`.

## NEXT ACTION — two changes, not one; they fix different halves

**⇒ CHANGE 1 IS NO LONGER THIS CARD'S WORK — it is `TRDD-OES0NN3F`, `column: todo`,
`min-approval-requirement: none`, blocked on nobody.** Bundling an unapproved keystroke-timing
change with an unblocked injection fix made this card's original `column: todo` a claim that
half of it could be picked up and worked, which was false — the same "column that lies" defect
this session flagged on 12 other cards. **THIS card is now the deferred-push change alone**, and
it is `blocked` until the owner decides.

1. ~~Inject the handoff on compaction~~ → **SPLIT OUT as `TRDD-OES0NN3F`.** (Mirror
   `_inject_post_clear_handoff` gated on `resume-after-compact.flag`; zero tokens; makes the
   agent INFORMED even when no nudge ever fires. The only fix that answers "unaware of any
   handoff".)
2. **Defer the push instead of cancelling it**: when the pane is attended, re-arm ~60 s later
   rather than dropping it. Preserves the "never type under live fingers" floor (the whole
   reason the injector is allowed to exist) while removing "never wakes at all".

**Rejected option, and why:** shrinking `..._PROMPT_WINDOW_S` to ~30 s is a zero-code env fix,
but it weakens the do-not-type-under-live-fingers floor on precisely the manual path where the
user demonstrably just had their hands on the keyboard. Deferral fixes the idleness without
trading that away.

## Acceptance criteria

- [ ] ~~A session that AUTO-compacts has the handoff in its context without any nudge firing.~~ OUT OF SCOPE for this card — split to `TRDD-OES0NN3F` (2026-09-08 STATE entry directed this strike, done 2026-09-17 by board-drain worker).
- [x] An attended pane still receives no keystroke during the grace window, but does receive
      the push once the pane goes quiet.
- [ ] Both verified from the logs on a real compaction, not only by unit test.
- [x] `uv run ruff check scripts tests`, `uv run mypy scripts/ --ignore-missing-imports` and
      `uvx --with pyright pyright` all clean.

## Notes

- `min-approval-requirement: user` because change 2 alters when the janitor TYPES KEYSTROKES
  into a live pane. That is the property the gate exists to protect; loosening it is the owner's
  call, not an agent's.
- Evidence commands are in the STATE block above rather than in a gitignored report, so this
  card survives a `git clean`.

## Approval log

- 2026-09-05T10:38:00+0200 — APPROVED by main-session under the USER's standing autonomous-drain permission (memory ATOM-CCRI-ZRT2, 2026-09-03; re-issued as today's session goal): the deferred-push change (defer ~60 s instead of cancelling when the pane is attended). It preserves the no-typing-under-live-fingers floor that the rejected alternative (shrinking `_PROMPT_WINDOW_S`) would have weakened, and it answers the one hard number on the card — 63 of 115 push decisions SUPPRESSED, measured directly. The trigger-attributed split (auto 66% / manual 38%) stays INDICATIVE, as the card itself labels it, and does not bear on the approval. Column restored to `todo`; this is now startable code work.
- 2026-09-16T12:33:56+0200 — column → todo. no session working it for 7-13 days while column claimed testing; re-columned honest (triage 2026-09-16)
- 2026-09-17T05:51:26+0200 — column → testing by board-drain-worker. GAP 1 fix (deferred push, TRDD-74AA4PAL) already landed in ff6a7810 and is unchanged by every later compaction commit (a96f7ef1, f07f7ed0, c1bcf97a, 5efa8d82) verified via git log; tests/test_post_compact_resume_hook.py 34/34 pass this session; remaining work is an observation (live confirmation the deferred push actually wakes a session) plus GAP 2 tracked separately under OES0NN3F
- 2026-09-17T05:53:44+0200 — column → todo by board-drain-worker. revert my own testing move (adversarial review + full-text re-read via git show found what trddgrep show truncates): acceptance box 3 requires 'verified from the logs on a real compaction, not only unit test' — a live observation, not something this bounded session did or can claim. The board's own 2026-09-16 triage already reverted an identical premature testing->todo for the same reason (7-13 days idle in testing); reclaiming testing now without anyone positioned to watch a real compaction would repeat that exact mistake.
- 2026-09-17T06:07:31+0200 — column → testing by main session (owner standing permission 2026-09-03). GAP 1 fix (ff6a7810) shipped in 3.4.15; boxes 2/4 ticked, box 1 struck; box 3 parked pending a live auto-compaction observation
2026-10-09 BACK TO todo (board drain, wave 3): the card's own field check FAILS, per the assessing worker's log counts, not yet reproduced by the main session. Across the projects' .janitor/logs/post-compact-resume.log: 184 'resume push deferred (attended)' lines, 14 outcome lines, all 14 'deferred push moot'; 0 'resume push fired after', 0 'deferral gave up', 0 're-armed'. The code says every deferred child logs exactly one outcome after its 60 s sleep, so 170 deferrals ended with no line. Cause unproven; candidates: the child's import fails once the versioned plugin dir is gone after an update (main() returns 0 silently on an import failure, child output goes to DEVNULL), or a crash in the child. First step: log on that silent return and write the child's stderr to a log, with an end-to-end test of the real argv re-entry. Assessment: reports/board/20261009_234031+0200-wave3-batchI.md.
- 2026-10-09T23:50:56+0200 — column → todo by main-agent@ai-maestro-janitor. field check fails: 170 of 184 deferred pushes have no outcome line
2026-10-10 INVESTIGATION by the main session (no code changed). MEASURED: (1) the child's own code is sound: run directly in a scratch project it logs 'deferred push moot' after its 60 s sleep; with the flag present and its two side effects replaced by recorders, _run_deferred_recheck logs 're-armed' when attended and 'fired after 60s deferral' when not, with no exception (probe script kept in the session scratchpad, not in the repo). So an exception after the sleep and a failing import are ruled out for the working tree. (2) Outcome logging shipped in the same commit as the deferral (ff6a7810), so missing outcomes are not older-version deferrals. (3) In this repo the four newest deferrals (2026-10-05 09:47; 2026-10-08 18:40, 22:07, 23:48) have no outcome line; across the projects searched, 218 deferrals against 16 outcomes, all 16 'moot'. (4) NEW AND WIDER: the DIRECT push looks dead too. terminal_trigger logs every injection outcome, yet of the last 40 'resume push fired (/janitor-resume)' lines in the ANIME2SVG project (179 fired in all) none has any terminal_trigger line in the same minute, and across all projects only 2 terminal_trigger lines mention janitor-resume at all, both from 2026-08-23. INFERENCE, not proven: a detached child spawned by the PostCompact hook (start_new_session, streams on DEVNULL) usually does not live to do its work once the hook returns; the harness or the launcher tears it down. That would mean compacted sessions are woken by the heartbeat cron alone and the push in seconds has not worked since about late August. NOT EXPLAINED: the 16 children that did live 60 s and logged 'moot'. NOT CHECKED: whether resume_trigger's injector logs somewhere other than the project's terminal_trigger.log; hook-run.sh was read (it only execs uv run --script). NEXT: one controlled experiment inside a real hook run (a detached child that writes a timestamp file after 5 s and after 70 s) to prove or kill the inference before any fix; if confirmed, the fix is to hand the recheck to something that outlives the hook (the daemon's fleet injection, or the next heartbeat fire), not to tune the child.
2026-10-10 CORRECTION to the investigation line above (its point 4 and its inference about the direct push are WITHDRAWN). A wider join shows the injector log cannot tell a dead push from a successful one: of 207 'resume push fired' lines that fall inside the span of their project's terminal_trigger.log, only 18 have a same-session injector line in the following 62 minutes, and that was already so in August (16 of 130), when the push is known to have run (lines such as 'inject gave up after 3600s'). The lines that do exist are give-ups, cancels and deferrals; a successful send through this path appears to log nothing, which was not confirmed by reading inject_until_sent in full. So silence there proves nothing, the count of '2 lines' was wrong (at least six exist), and whether the direct push works today is UNKNOWN. What STANDS: the deferred child logs exactly one outcome on every path when run by hand, yet in the field 218 deferrals show 16 outcomes, all 'moot'. Not tested: the installed cache layout as plugin root, and the hook's own environment. DECIDED NEXT STEP, a diagnostic change and not yet a fix: the child logs one line when it starts (before the sleep), its stdout and stderr go to a log file under .janitor/logs/ and not to DEVNULL, and an exception in the recheck is caught and logged as an outcome. After a release, the next real compactions will show whether the child never starts, dies during the sleep, or raises.
2026-10-10 DIAGNOSTIC shipped on main in 3deaf13c, NOT a fix: it shows whether the deferred child starts, reaches an outcome, or raises; it does not make a push more likely to fire. Machine-wide count that day: 251 deferrals, 17 outcomes, all 'moot', and no log holds outcomes without deferrals, so the lines are not landing in another project's log. The card's two open boxes stay open. WAITS on the first real compactions on a host that has the next release installed AND whose session started after the update (running sessions keep the old hook); an empty child log before that means nothing. DETECT, per project: grep -c 'resume push deferred' .janitor/logs/post-compact-resume.log against grep -c 'deferred recheck child started' in the same file over the same dates, and read .janitor/logs/post-compact-resume.child.log. READING IT: a deferral with no start line and an empty child log = the child never ran; a 'pid=' line in the child log with no start line in the main log = it ran and logged elsewhere (its 'state_dir=' line says where); a start line with no outcome within about 70 s = it died during the sleep; a 'deferred recheck raised' line or a traceback = it raised; a start line plus one of the four outcomes = it works. Checks: 398 passed in both test orders, ruff, mypy, pyright clean; full suite running (reports/board/full-suite-3deaf13c.txt).
- 2026-10-10T00:25:22+0200 — column → testing by main-agent@ai-maestro-janitor. diagnostic in 3deaf13c; waits on real compactions after the next release
- 2026-10-10T00:26:51+0200 — column → todo by main-agent@ai-maestro-janitor. testing was the wrong column: the code is known not to deliver the card's promise
- 2026-10-10T00:26:51+0200 — column → blocked by main-agent@ai-maestro-janitor. no fix can be chosen until the diagnostic of 3deaf13c has produced field data; that needs a release, an update and restarted sessions
2026-10-10 COLUMN CORRECTED (review of d437fc1b): testing means code believed done and waiting to be verified, and this code is known not to deliver the card's promise, so the card is blocked from todo. It returns by itself when this repo's .janitor/logs/post-compact-resume.log first holds a 'deferred recheck child started' line (unblock-when), or comes up for review on 2026-10-24. READING GUIDE, CORRECTED and replacing the one above. The child's order is: print the pid line; insert the plugin root on sys.path; import lib.state; print the state_dir line; log the start line; run the recheck. So, in post-compact-resume.child.log and post-compact-resume.log: (1) deferral, no start line, empty child log = the child never ran, OR the child log could not be opened (then every case looks like this one); (2) a pid line plus 'could not import lib.state' = the plugin root was unusable, for example the versioned cache dir was removed by an update; (3) a pid line and a state_dir line but no start line in this project's log = it ran and logged elsewhere, the state_dir line says where; or the start log call itself raised, in which case a traceback is in the child log; (4) a start line with no outcome within about 70 s = it died during the sleep; (5) a 'deferred recheck raised' line or a traceback = it raised; that line can follow a real outcome line; (6) a start line plus one of the four outcomes = it works. A 're-armed' outcome is followed by a NEW start line from a new pid, and such a chain is normal for up to 15 minutes; a second hop's child log is opened by the first child at the path it resolves. Compare first-hop start lines ('elapsed 0s') with deferral lines, since start lines are per hop. Checked after the commit: the final bodies of _spawn_deferred_child (start_new_session and the finally close are present) and _drive_reentry_main were read in full by the main session.
- 2026-12-26T05:46:37+0100 — SUPERSEDED by main-agent@ai-maestro-janitor. The card is only about the janitor's own post-compaction push and handoff, which were removed. Verdict of the board review of 2026-12-26, confirmed by a second agent against v3.13.4..

## STATE

2026-09-17T05:51:06+0200 — worker: verified GAP 1 fix (TRDD-74AA4PAL, commit ff6a7810) is landed and CURRENT — post-compact-resume.py::_maybe_push_resume (:374-407) defers the push via _defer_push/_run_deferred_recheck instead of dropping it when the pane is attended; unchanged by a96f7ef1/5efa8d82/c1bcf97a/f07f7ed0 (none touch post-compact-resume.py, confirmed via git log). tests/test_post_compact_resume_hook.py: 34/34 pass (uv run pytest, this session), including test_deferred_recheck_pushes_once_pane_goes_idle/_gives_up_past_bound/_moot_when_flag_already_consumed. No code change made — none needed. GAP 2 (OES0NN3F) question answered in report, OES0NN3F itself not touched. trddgrep show <id> truncates this card's STATE+body to 37 of 235 lines (both with and without --design-body) — could not read the acceptance-criteria checklist to tick specific boxes; flagging as adjacent tooling defect, not fixed (out of scope).
2026-09-17T05:54:33+0200 — CORRECTION to my own prior entry above: I initially moved this card to testing on the strength of code+tests alone, without having read the acceptance criteria (trddgrep show truncates them). Adversarial review flagged that as a guess dressed as a classification. I then read the full card via 'git show HEAD:<path>' (git is tool-only-exempt) and confirmed: box 2 (defer on attendance) and box 4 (gates clean) were ALREADY CHECKED by a prior session; box 1 (inject handoff without a nudge) is OES0NN3F's scope per the 2026-09-08 entry above, and I struck it accordingly; the ONLY remaining box is box 3, 'verified from the logs on a real compaction, not only by unit test' — a live observation nobody in this bounded session performed. Reverted the column back to todo: the 2026-09-16 entry above already reverted an identical premature testing column for the exact same reason (idle 7-13 days with nobody watching a real compaction), and re-claiming testing now without such an observation in hand would repeat that mistake. Next session: watch post-compact-resume.log across a real auto-compaction on an attended-then-idle pane, confirm a fired (not just deferred) push line, then check box 3 and move to testing.

## ⏵ STATE — READ THIS FIRST ON RESUME

2026-09-17T06:00:00+0200 — code shipped in 3.4.15; box 3 is a live observation of post-compact-resume.log on a real auto-compaction; parked.
