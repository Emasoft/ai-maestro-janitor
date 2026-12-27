---
trdd-id: N954KWUC
title: one screen-state reader drives every keystroke the janitor types — read the pane, classify it, act on the transition, verify by re-reading
column: backburner
created: 2026-09-02T21:08:51+0200
updated: 2026-12-27T15:14:11+0100
current-owner: janitor-main-session
task-type: refactor
priority: critical
severity: critical
scope: project
project-id: ai-maestro-janitor
min-approval-requirement: user
labels: [continuity, architecture, session-liveness, fleet-inject, pane-state, esc, oauth-rotator]
relevant-rules: []
blocked-by: []
npt: []
eht: [8P4BNY5J]
implementation-commits: [afd3af70, 30508054, 8cb71c3b, 2a625380, e93a9203, 6197d7c2, 1a06ea49]
created-by: USER directive 2026-09-02 21:07
pre-block-column: testing
blocker-probe: [trddgrep, --porcelain, show, 8P4BNY5J]
blocker-holds-if: not-match:\t(complete|completed|cancelled|superseded|published|live|failed|live_auditing)\t
status: tasked
unblock-when: [date:>=2027-01-26]
review-after: 2027-01-26
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-26T07:33:00+0100
---

# One screen-state reader drives every keystroke the janitor types

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-09-03

- **P1 DONE** — commit `afd3af70`: `scripts/lib/pane_state.py`, 18 fixtures, 31 tests.
- **P2 DONE** — `scripts/lib/pane_policy.py` (new) + `tests/test_pane_policy.py` (new, 23 test
  functions / 33 collected cases, all pass). `Event`, `Expect` (+ `ANY` for unverifiable
  intermediate ESC-flush steps), `Step`, `plan()`, `satisfied()`, `execute()` (closed-loop,
  bounded retries, STOP on wrong post-state). Rows: `retry_wedge`+ROTATION_LANDED/NO_HEADROOM,
  `awaiting_user`/`working` never type (any event), `idle`+CRON_DEAD → `/janitor-arm`,
  `None`/`unknown` → `()`. `PLUGIN_STAGED`/`STOP_FLAG` intentionally left `()` — need external
  context (which flag/plugin) neither `PaneState` nor `Event` carries; documented in the
  module docstring, not guessed. No call-site edits (Phase 3 scope). Gates: ruff + mypy clean
  (502 files), pytest 64/64 (pane_policy + pane_state). Report:
  `reports/board-drain/20260903_105448+0200-N954KWUC-p2-pane-policy.md`.
- **P3 DONE** — commits `30508054` (actuator), `8cb71c3b` (daemon sites), `e93a9203` (test
  isolation). `fleet_inject.fire` is called from ONE place (`pane_actuate.py:188`). Full suite
  **16341 passed, 0 failed**; ruff + mypy clean (504 files). Acceptance boxes 1-3 ticked.
- **`Outcome.touched` is the load-bearing addition, and it is not cosmetic.** `status` cannot
  answer "did a keystroke reach the pane": FAILED covers BOTH a live pane that stayed wedged
  (attempt spent) and a channel that accepted nothing (attempt NOT spent). Two consumers keyed
  attempt bookkeeping on `status` and both were wrong — the rotation dedupe (burns the
  rotation's one ESC on an untouched pane) and the recovery ladder (charges an attempt and
  marches toward the killing rungs on a transient channel fault). **Any new caller that stamps
  "we already actuated this pane" MUST key on `touched`.**
- **NEXT ACTION** — acceptance box 4, the only one left: observe ONE live rotation and one
  no-headroom fallback end with the pane back at `idle`/`working` with no human keystroke.
  Read `.janitor/logs/pane-policy.log` for the step-by-step. Cannot be forced; it needs a real
  wall.
- **Follow-up filed, deliberately NOT fixed here** — the actuator's verify loop re-reads with a
  3.0 s settle before each read, on the SINGLE-THREADED daemon beat, so a wedged pane now costs
  real wall-clock where the pre-P3 detached `fire` cost none. Severity is unmeasured and the
  measurement is a read of data already on disk (beat-to-beat deltas in `daemon.log` during a
  rotation window) — do that BEFORE choosing a mechanism. See TRDD-8BXMNQ4T.
- **Gating** — EHTs `NACCL0CB` / `3T9HQEQ6` gate `complete`.
- **SUPERSEDED — do NOT carry forward** — the two STATE blocks below are P1/P2 history. Their
  "NEXT ACTION" lines are both done. Also dead: the earlier claim that `pane_actuate` preserves
  each site's channel selection "byte-for-byte" — it does not on the wedge+command path, where
  the post-flush `esc_first=False` makes `build_command_plan` pick the `aimaestro` channel; the
  module docstring now documents the split.
2026-10-05 — RESUME POINT. Column testing. NAMED LIVE EVENT: the model-fallback detector hits an all-accounts-spent wall in some project, and a NO_HEADROOM line appears in that project's pane-policy log ending 'observed idle' or 'observed working' with no human keystroke; the rotation half was already observed and fix 0e8b97c9 is in v3.7.0.

## Directive (USER, 2026-09-02 21:07, verbatim)

"Ideally the janitor script to give commands should be much smarter and should be able to
read and understand the status of the Claude Code prompt terminal and give the right command
at the right time. A janitor is supposed to control Claude Code to ensure continuity, but
without a smart script that understands the content of the screen there is no hope of a
clean and guaranteed janitor management of Claude Code."

## What the 2026-09-02 incident proved about the current shape

The daemon types into panes from **14 call sites** (`daemon.py` 11, `fleet_restart.py` 2,
`fleet_scan.py` 1), and each decides from a different PROXY for what the pane shows:

| actuator | what it reads | what it missed tonight |
|---|---|---|
| session-liveness rungs (`rearm`/`reload`/`relaunch`/ESC) | transcript staleness, `rate-limited.flag`, process table; pane text only under a stale transcript + attempt-advance | typed `/janitor-arm` behind a `Retrying in 5h` line (the queue the owner had to ESC through) |
| `_resume_wake_pass` | `rate-limited.flag` + `healthy` diagnosis | the retry wedge writes no flag, so it never saw the blocked panes |
| `_rotation_esc_pass` (new, NACCL0CB) | pane frame, anchored on the input-box chrome | — first actuator that reads the screen first |
| `model-fallback` detector | rotator verdict + one ESC + type + confirm | does not flush a queue (3T9HQEQ6) |
| stale-prompt ESC, fleet-stop | HID idle, transcript tail | — |

The transcript is a record of what the model did; the flag is a record of what a hook saw;
neither is what the human sees. The screen is. Every failure the owner reported this month
is the same shape: a proxy said one thing, the pane showed another, and the keystroke went
to the wrong state.

## Proposal

1. **`pane_state.py` — one parser, one structured state.** `read(terminal) -> PaneState | None`
   captures the frame and parses Claude Code's chrome into:
   `input_field` (empty / text / queued commands, with count), `status` ∈
   {`idle`, `working(spinner)`, `retry_wedge(attempt, total, retry_in, resets_at, scope)`,
   `awaiting_user(kind: permission | ask-user menu | model-confirm)`, `api_error`,
   `session_limit`, `compacting`, `reloading`, `unknown`}, `agents_running`, `model`,
   `context_pct`, `bypass_on`. Anchored on the chrome (input-box borders, column-0 status
   rows, the `◯`/`⏺` agent list) the way `retry_wedge_attempt_at_tail` already is. Pure,
   tested against a corpus of REAL frames captured on this host and anonymized (paths and
   account names scrubbed — PROJECT scope is pushed).
2. **One policy table, `(PaneState, event) → plan`.** Events: rotation landed, no-headroom
   verdict, cron dead, plugin staged, stop flag, stale prompt. The table is the only place
   that decides a keystroke; the 14 sites become callers of it. Rows the incident dictates:
   `retry_wedge` + rotation → ESC × (1 + queued), then resume; `retry_wedge` + no headroom →
   ESC × (1 + queued), `/model opus`, Enter, confirm; `awaiting_user` → never type;
   `working` → nothing; `idle` + cron dead → `/janitor-arm`.
3. **Closed loop: act on a transition, verify by re-reading.** After each keystroke re-read
   the pane and require the expected next state (wedge gone, field empty, menu shown) before
   the next keystroke; bounded retries; log the observed state at every step. "Fired" means
   "the screen changed the way we expected", never "osascript spawned".
4. **Presence gate moves into the policy.** Machine-wide HID idle defers only rows that
   type text into a pane whose state could be disturbed (`idle`, `working`); it never defers
   an ESC into `retry_wedge`, which has a blocked input line.
5. **Capture budget.** One osascript per pane per beat is affordable (5 panes read in ~3 s
   tonight); read every beat for panes with an open event, every N beats otherwise.

## Acceptance

- [x] `pane_state.read` classifies every frame in the fixture corpus (incl. the 5 captured
      2026-09-02 21:03) into the intended status, with the queued-command count. Proof:
      `scripts/lib/pane_state.py` (new) + 18-file fixture corpus (6 real + 12 synthetic) under
      `tests/fixtures/pane_frames/` + `tests/test_pane_state.py` (31 tests, all pass). Report:
      `reports/board-drain/20260903_092933+0200-N954KWUC-p1-pane-state.md`.
- [x] Every `fleet_inject.fire` call site in `daemon.py` / `fleet_restart.py` goes through the
      policy table; grep shows no direct actuator that does not first read `PaneState`. Proof:
      `grep -rn "fleet_inject.fire(" scripts/` returns exactly one call — `pane_actuate.py:188`
      — plus prose mentions in comments. Commits `30508054`, `8cb71c3b`, `e93a9203`.
- [x] Each policy row has a test that feeds a frame + event and asserts the exact keystroke
      sequence, and a test that a wrong post-state stops the sequence. Proof:
      `scripts/lib/pane_policy.py` (new) + `tests/test_pane_policy.py` (new, 33 cases, all
      pass). Report: `reports/board-drain/20260903_105448+0200-N954KWUC-p2-pane-policy.md`.
- [ ] Live: a rotation and a no-headroom fallback each end with the pane back at `idle` or
      `working` with no human keystroke, logged step by step.

## Approval log

- 2026-09-03T09:14:00+0200 — APPROVED design → todo by janitor-main-session acting for USER
  (USER delegation 2026-09-03 ~09:10: "you can replace me even in human review columns").
  Rationale: the proposal is the USER's own verbatim directive made concrete; the 14 proxy
  call sites are the measured cause of every mis-typed keystroke this month. Phased delivery:
  P1 `pane_state.py` + anonymized real-frame fixture corpus + tests (no call-site changes);
  P2 policy table + closed-loop verify; P3 migrate the 14 call sites. EHTs NACCL0CB /
  3T9HQEQ6 gate `complete`, not `dev`.
- 2026-09-03T09:36:00+0200 — CORRECTION (append-only): the line above originally read
  "USER delegation 2026-09-03 09:58" and was rewritten in place to "~09:10" in commit
  ada04daf; the delegation preceded the 09:14 approval, 09:58 was a clock error. Recorded
  here because an audit-trail entry must be corrected by appending, not by editing.
- 2026-09-16T12:33:53+0200 — column → todo. no session working it for 7-13 days while column claimed testing; re-columned honest (triage 2026-09-16)
- 2026-09-16T23:01:23+0200 — box 4, rotation half OBSERVED: a live rotation on this machine drove another project's pane through the same daemon/actuator and left it at working with no human keystroke (details, project, log path, timestamps: reports/board-drain/20260916_225815+0200-N954KWUC-live-evidence.md; the actuator code is machine-global — one daemon, one plugin cache — so the pane's project does not matter, but the episode must postdate the install of the P3 commits 30508054/8cb71c3b/e93a9203; earliest stamp in the report: 2026-09-04T13:12:05). No-headroom half: NOT observable — Event.NO_HEADROOM has zero production callers, so even a real all-accounts-spent wall would log nothing; this half is blocked on code, not on weather. 3T9HQEQ6's body does not name the NO_HEADROOM event or pane_policy, so it is NOT established that it will add the caller — no block set; the caller needs an owner (EHT candidate).
- 2026-09-16T23:06:21+0200 — correction to the 22:5x line: 'cannot occur' and the '3T9HQEQ6 does not name it' proxy are retired. Traced (reports/board-drain/20260916_230459+0200-N954KWUC-no-headroom-path.md): the no-headroom fallback lives in scripts/detectors/model-fallback.py and types through terminal_trigger.send_verified / send_model_switch_true_error, BYPASSING pane_actuate/pane_policy — Event.NO_HEADROOM has a policy row and no caller. Box 2 holds literally (no fleet_inject.fire bypass) but the card's own invariant (one reader drives every keystroke) does not. EHT TRDD-8P4BNY5J routes it; this card is blocked on it (pre-block column todo). 3T9HQEQ6's commits are in v3.5.5 and are not the missing piece.
- 2026-09-16T23:06:21+0200 — column → blocked. box 4's no-headroom half needs the model-fallback keystrokes routed through the actuator (EHT TRDD-8P4BNY5J)
- 2026-09-16T23:09:24+0200 — framing precision: 8P4BNY5J is a gap in THIS card's own P3 call-site inventory (box 2's wording covered fleet_inject.fire senders only; terminal_trigger senders were never inventoried), not downstream fallout; the eht link is the tool's relationship, the substance is a scope miss. The blocker-probe field clears the linter and describes a check; nothing runs it — the real unblock is blocked-by going terminal, after which drift restores this card to todo.
- 2026-09-17T19:42:20+0200 — MECHANICAL redaction (9745b4f6): absolute home paths in 3 body line(s) genericised to ~/ or repo-relative because CPV --strict refuses /Users/<name>/ in a pushed card; no fact changed, updated: not bumped (janitor-main-session)
- 2026-09-27T12:44:27+0200 — column → todo by user. blocker 8P4BNY5J closed complete 2026-09-27 (stale blocker cleared per batch6 verdict) Cleared blocked-by (--clear-blocker override).
- 2026-10-01T05:03:51+0200 — column → testing by main-agent@ai-maestro-janitor. no code left: boxes 1-3 done; box 4 rotation half observed 2026-09-16/17; no-headroom half waits only on a live all-accounts-spent episode — its fix 0e8b97c9 (8P4BNY5J) has shipped since v3.5.6, and no NO_HEADROOM line exists yet in this repo or ~/ai-maestro pane-policy.log (checked 2026-10-01); todo implied pullable work
2026-10-09 STAYS in testing (board drain, wave 3). Per the assessing worker, not re-checked by the main session: fix commits are ancestors of the v3.8.11 tag and the card's test files pass. Live box half-seen: the rotation half was observed in 2026-09; the no-headroom fallback half has not been. DETECT: grep -h no_headroom over every project's .janitor/logs/pane-policy.log; the line must end 'observed idle' or 'observed working'. Assessment: reports/board/20261009_234031+0200-wave3-batchI.md.
- 2026-12-26T07:33:00+0100 — column → blocked by main-agent@ai-maestro-janitor. waits for a live event, see Parked 2026-12-26; re-check 2027-01-26
- 2026-12-27T15:14:11+0100 — column → backburner by main-agent@ai-maestro-janitor. waits for a date and a live event, not for a blocker; see Parked 2026-12-26, look again on 2027-01-26

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-09-03T09:29:00+0200

**P1 DONE.** `scripts/lib/pane_state.py` (new): `read(terminal) -> PaneState | None`,
`parse(frame: str) -> PaneState`; enums `StatusKind`/`InputFieldKind`; dataclasses
`PaneState`/`Status`/`InputField`. Reuses `session_liveness.status_row_text_at_tail`
(factored out of `retry_wedge_attempt_at_tail`, same file lines ~95-155 — a small refactor,
behavior-preserving, all 40 pre-existing rotation-ESC/session-liveness tests still pass).
Fixture corpus: `tests/fixtures/pane_frames/` (18 files, 6 real anonymized + 12 synthetic).
Tests: `tests/test_pane_state.py` (31, all pass). Gates: ruff + mypy clean on `scripts/` (501
files). No call site touched (`daemon.py`/`fleet_restart.py`/`fleet_scan.py` — Phase 3 scope).
Full detail: `reports/board-drain/20260903_092933+0200-N954KWUC-p1-pane-state.md`.

**NEXT ACTION (Phase 2):** author the `(PaneState, event) -> plan` policy table per Proposal
§2 — events: rotation landed, no-headroom verdict, cron dead, plugin staged, stop flag, stale
prompt. Rows the incident dictates are already listed in the Proposal. Build it as a pure
function `scripts/lib/pane_policy.py` (or similar), tested the same way (frame/event in,
exact keystroke sequence out), still with NO call-site migration (that's Phase 3). Then
Phase 3 migrates the 14 `fleet_inject.fire` call sites in `daemon.py`/`fleet_restart.py` to
go through the policy table, per acceptance box 2.

**Known Phase-1 limitations, carried forward, not blocking:** `context_pct` and
`agents_running` parsing are validated only against synthetic frames (no real capture on this
host shows either yet); `awaiting_user` kind detection is keyword-based, not anchored on a
real capture. Phase 2 should treat these as best-effort until validated live — see the
report's "Open items" section.

## Notes and lessons learned

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body)

2026-09-17T00:00:00+0200 — box 4, rotation half re-confirmed machine-wide: every rotation_landed line in every project's .janitor/logs/pane-policy.log ends 'observed working' or 'observed awaiting_user', never 'observed idle' — e.g. ~/ai-maestro/.janitor/logs/pane-policy.log:2 (observed working) and ~/Code/tldr-code/.janitor/logs/pane-policy.log:1 (observed awaiting_user). Box 4 asks for idle OR working with no human keystroke, so 'observed working' satisfies the rotation half. Box 4 stays UNTICKED (one box, two halves): the no-headroom half still waits on EHT TRDD-8P4BNY5J (model-fallback's NO_HEADROOM keystrokes routed through pane_actuate — a live spent-window episode after the next release, carrying commit 0e8b97c9). Column stays blocked on 8P4BNY5J.

## Parked 2026-12-26

No work is left here; one real event is missing: A NO_HEADROOM line in some project's pane-policy log ending 'observed idle' or 'observed working' with no human keystroke: `grep -h -i no_headroom <project>/.janitor/logs/pane-policy.log*` over every project. Look again on 2027-01-26, or earlier when the event is seen.
