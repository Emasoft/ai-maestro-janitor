---
trdd-id: 3T9HQEQ6
title: when no account has Fable headroom the fallback must ESC repeatedly until the pane queue is clean, then type /model opus and confirm with Enter
column: backburner
created: 2026-09-02T20:58:52+0200
updated: 2026-12-27T15:14:09+0100
review-after: 2027-01-26
current-owner: janitor-main-session
task-type: bugfix
priority: high
severity: major
scope: project
project-id: ai-maestro-janitor
min-approval-requirement: none
labels: [continuity, model-fallback, oauth-rotator, esc, retry-wedge]
relevant-rules: []
blocked-by: []
npt: []
eht: []
implementation-commits: []
created-by: USER directive 2026-09-02 21:05, filed during TRDD-NACCL0CB
blocker-probe: sh -c 'grep -q "queue clear after" $HOME/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state/daemon.log $HOME/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state/daemon.log.1 2>/dev/null'
blocker-holds-if: exit-nonzero
assignee: janitor-main-session
pre-block-column: backburner
unblock-when: [date:>=2027-01-26]
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-26T07:37:54+0100
status: tasked
---

# When no account has Fable headroom the fallback must ESC repeatedly until the pane queue is clean, then type /model opus and confirm with Enter

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-09-03T11:09:13+0200

**Board reconciliation (2026-09-03 11:09):** boxes 1-2 ticked — `97 passed, 1 skipped` re-run
just now, matches STATE. Box 3 stays open: zero `queue-flush ESC`/`queue clear after` lines in
`daemon.log`/`daemon.log.1`, and the review-fork follow-ups (`fb25366f`, `1533ccc9`) are still
UNPUBLISHED. `review-after: 2026-09-05` set.

## ⏵ PRIOR STATE — 2026-09-02 22:40

- **Review-fork correction, 22:40.** The worker's loop treated an UNREADABLE pane (reader
  `None`, or a raising reader swallowed by `except Exception`) as "queue clear" after one
  ESC and typed `/model opus` blind — on exactly the pane the daemon logs every tick as
  `rotation-esc: cannot read the pane … — skipped`. That is the card's own bug re-created
  on the unobservable channel. Now unreadable ⇒ `return False, "pane not readable — typing
  nothing"` after the one mandatory ESC (same refusal as `wait_for_empty_prompt` and the
  daemon's rotation-esc pass); the `except Exception` is gone — `read_pane_text` already
  returns `None` for a channel without readback, and an injected reader that raises must
  raise. Test: `test_an_unreadable_pane_after_the_first_esc_types_nothing`. Also the failure
  string reads the cap from `_QUEUE_FLUSH_MAX_ESC` (was a literal 5). 97 passed, 1 skipped.
- **dev → testing, 22:34.** Stash popped, worker's partial edits verified and finished.
  `terminal_trigger.send_model_switch_true_error` now ESC-flushes the pane (re-reading after
  each ESC, ≤5 presses, via new `_QUEUE_FLUSH_MAX_ESC`) before typing `/model opus` — only a
  field that reads empty gets the command typed; a still-busy field after 5 ESC types nothing
  and reports `"queue not cleared after 5 ESC"`.
- Tests (all green): `test_two_queued_commands_need_three_escs_before_model_opus_is_typed`,
  `test_a_clean_field_gets_one_esc_then_the_command`,
  `test_a_field_still_busy_after_five_escs_types_nothing` (all in
  `tests/test_terminal_trigger.py`), plus the updated
  `test_true_error_switch_flushes_the_queue_then_submits_then_confirms_the_detected_menu` and
  `test_true_error_switch_sends_no_blind_enter_when_no_menu_appears` in
  `tests/test_terminal_trigger_readback.py`. Fixed one worker bug on the way: the readback
  test mixed a string char-index (`joined.index(...)`) with list indices (`enters[0]`) —
  replaced with all-list-index comparisons (`esc_at < cmd_at < enters[0] < enters[1]`).
  `uv run pytest tests/test_terminal_trigger.py tests/test_terminal_trigger_readback.py -q`:
  96 passed, 1 skipped. `ruff check` + `mypy --ignore-missing-imports` clean on both files.
- **NEXT ACTION:** the card's third acceptance box is a LIVE check — next real scoped-only
  wall with no headroom must end with `/model opus` confirmed and no human keystroke; watch
  the daemon log for `queue-flush ESC` / `queue clear after N ESC` lines when it next fires.
  Stash is fully consumed (dropped by the pop).

## Directive (USER, 2026-09-02 21:05, verbatim intent)

"If the rotation fails to find an account with headroom for Fable, and then it is forced to
switch model to Opus, the ESC must be multiple, until the queue is cleaned, and once it is
clear, it must run the `/model opus` command, followed by Enter (because it asks for
confirmation)."

## Why the ESC count is N+1 (USER, 2026-09-02 21:04, verbatim intent)

"Even after the red error message blocked the agents, the janitor scripts in background
still send the commands `/janitor-arm` or `/janitor-resume` or `/clear`, etc. The janitor
script seems blind and does not check what is in the terminal before giving the commands.
So pressing ESC is a remediation to clear the queue, since each ESC clears one command. If
there are 4 queued commands, you need 5 ESC (one for the red message, 4 for the queued
commands) before giving the `/model opus` command followed by the confirmation of the
AskUser prompt."

Observed live 21:04 on this host: one ESC into the wedged CLAUDE-PLUGIN-VALIDATION pane
broke the retry, and the queued `/ai-maestro-janitor:janitor-arm` then sat in the input
box — the next ESC would have been needed to clear it before any `/model` command.

So the ESC loop is: ESC → re-read the frame → while the input box still holds text, ESC
again → only on an empty field type `/model opus`, Enter, wait for the menu, Enter. The
blind-injection half (typed commands landing on a pane that shows the retry line) is fixed
at the source in the session-liveness loop under TRDD-NACCL0CB, so the queue stops growing;
this card still flushes whatever is already queued.

## Where this lands

- The scoped-only wall with no scoped-clear target is the case `rotator.cmd_auto` STAYS PUT on
  (`rotator.py:2207`, ATOM-PH7Z-4FY8 cause 1) and hands to the model-fallback detector.
- `scripts/detectors/model-fallback.py` already types the switch via
  `terminal_trigger.send_model_switch_true_error` (command+Enter → ESC → wait for the
  Ask-user menu → Enter, `model-fallback.py:132`) and confirms via
  `terminal_trigger.confirm_model_switch`. What it does NOT do: flush a pane whose input
  line holds queued, never-executed commands (the "janitor keeps printing commands" wedge,
  TRDD-8DR0X08A) — a single ESC leaves the queue, and `/model opus` lands behind it.
- The rotation-time ESC (TRDD-NACCL0CB, `daemon._rotation_esc_pass`) covers only the case
  where a rotation DID happen. This card covers the case where it could not.

## Required behaviour

1. Detect the no-headroom fallback decision (the rotator's "stays put — model-scoped wall
   only, no alternate has headroom" line at `rotator.py:2219`, or the detector's own gate).
2. For each pane showing the retry wedge (`session_liveness.retry_wedge_attempt_at_tail`):
   send ESC, re-read the pane, repeat while the input line still holds text
   (`fleet_inject.field_holds_our_queued_command` / `trailing_enqueues`), bounded (≤ 5).
3. Only when the field is empty: type `/model opus`, Enter, then wait for the confirmation
   menu and send Enter again. Verify the switch the way `confirm_model_switch` already does.
4. Log each step with the pane label; never type into a pane holding a human decision
   (`awaiting_user`), never touch `unarmed` / `server_owned`.

## Acceptance

- [x] Unit: a pane frame with two queued commands on the input line needs two ESC reads before
      `/model opus` is typed; a clean field gets it on the first pass.
      — proven by tests/test_terminal_trigger.py::test_two_queued_commands_need_three_escs_before_model_opus_is_typed
      + tests/test_terminal_trigger.py::test_a_clean_field_gets_one_esc_then_the_command (2026-09-03)
- [x] Unit: the confirmation Enter is sent only after the Ask-user menu is observed.
      — proven by tests/test_terminal_trigger_readback.py::test_true_error_switch_flushes_the_queue_then_submits_then_confirms_the_detected_menu
      + tests/test_terminal_trigger_readback.py::test_true_error_switch_sends_no_blind_enter_when_no_menu_appears (2026-09-03)
- [ ] Live: next scoped-only wall with no headroom ends with `/model opus` confirmed and no
      human keystroke. — NOT YET: `daemon.log`/`daemon.log.1` carry zero `queue-flush ESC`/
      `queue clear after` lines; the core fix `e0c328c4` is in installed 3.4.13, but the
      review-fork follow-ups `fb25366f`/`1533ccc9` are UNPUBLISHED — publish first, then wait
      for a genuine no-headroom Fable wall.
      **⚠ THE "UNPUBLISHED" HALF IS NOW FALSE — corrected 2026-09-05, and acting on it would
      have meant publishing for no reason.** All three commits predate the release:
      `e0c328c4` 2026-09-02 22:35:00, `fb25366f` 2026-09-02 22:36:56, `1533ccc9`
      2026-09-02 22:40:36, against `v3.4.14` tagged **2026-09-04 00:38:38**. The whole fix
      ships in the installed 3.4.14, so **this box is NOT release-gated** — it waits only on a
      genuine no-headroom Fable wall, a live event.
      *It was true when written (2026-09-03; `v3.4.13` is tagged **2026-09-02 22:16:50** and
      `v3.4.14` **2026-09-04 00:38:38**, so 3.4.13 was indeed newest that day — dated, not
      assumed). A release then landed under it and nothing re-checked.*
      **⚠ AND THE SAME LINE'S OTHER HALF IS ALSO FALSE:** it says *"the core fix `e0c328c4` is
      in installed 3.4.13"*. **Proved against the INSTALLED ARTIFACT, which is what the line
      actually claims** — `e0c328c4` touches `scripts/lib/terminal_trigger.py`, so compare that
      file's sha256 (first 12):
      | tree | sha |
      |---|---|
      | installed `3.4.13/scripts/lib/terminal_trigger.py` | `ca2999f0f1de` |
      | **`e0c328c4~1`** (the commit's PARENT) | **`ca2999f0f1de`** |
      | `e0c328c4` itself | `0adb87ffc4a4` |
      | installed `3.4.14/…` | `f92494d80373` |
      Installed 3.4.13 carries the **pre-fix file byte-for-byte**. (3.4.14 differs from
      `e0c328c4` because `fb25366f`/`1533ccc9` touched the file after it — consistent, not a
      discrepancy.)
      **One file is enough here, and that is checked rather than assumed:** `e0c328c4`'s only
      non-test, non-doc file IS `scripts/lib/terminal_trigger.py`
      (`git show --name-only e0c328c4` → that plus two `tests/` files and this TRDD), so the
      commit's entire runtime surface is the file compared. And since the installed plugin
      **does** ship `tests/`, those were checked too — all three shipped files match the
      PARENT: `terminal_trigger.py` `ca2999f0f1de`, `test_terminal_trigger.py` `9d97f0428e9b`,
      `test_terminal_trigger_readback.py` `f9d1ed60c033`. Nothing of `e0c328c4` is in installed
      3.4.13.
      Git agrees at the tag level:
      `git merge-base --is-ancestor e0c328c4 v3.4.13` → **false**, `git tag --contains
      e0c328c4` → **only `v3.4.14`**. So the fix was never in 3.4.13; all three commits shipped
      together in v3.4.14 — which is why "publish first" was right on 2026-09-03, wrong now.
      *(Two superseded arguments, both weaker than the table, kept as a warning: **dates** —
      `e0c328c4` 22:35:00 vs `v3.4.13` 22:16:50 — do not establish membership at all, since a
      cherry-pick, rebase or moved tag breaks the ordering; and **tag reachability** answers a
      question about the REPOSITORY when the line was about an INSTALLED TREE, which can be cut
      from a different ref. Prove the claim that was made, against the artifact it names.)*
      *(The date ordering — `e0c328c4` 22:35:00 vs `v3.4.13` 22:16:50 — agrees, but it is NOT
      what settles it and must not be cited as if it were: a commit date can precede a tag it
      is absent from, and follow one it is present in, after a cherry-pick, a rebase, or a
      moved tag. **Membership is a reachability question; ask git that question directly.**)*
      **The general lesson, and the reason the remedy is not a wash:** "record the SHAs and the
      version they need" still makes a reader resolve SHA→release, but that is a **decidable**
      lookup against git, available forever. "UNPUBLISHED" is an **undecidable** claim about a
      moment that no longer exists — nothing in the repo can confirm or refute it. Decidable in
      two steps beats undecidable in one.
      **Provenance of this card's `updated:`, so the bump does not erase a signal:** it was
      `2026-09-03T11:09:13+0200`, shared identically with **4** sibling cards (2F3I2P18,
      IEAZQ9MK, Q0Y4M1TF, X6I04SAO — counted with
      `grep -l "^updated: 2026-09-03T11:09:13+0200" design/tasks/*.md`) — a batch sweep
      timestamp meaning *"these were swept together, none individually examined."*
      *(A first version of this line said "10 sibling cards". Nobody counted; the number was
      carried over from a loose "11 other cards" said about a different set. Same defect as the
      rest of this session — a figure supplied in the register of a measurement.)* The bump to
      2026-09-05 reflects **this documentation correction, not progress on the work**, which is
      exactly as stale as it was. `trdd-drift` ages on this field, so read the bump as
      paperwork.

## Approval log
- 2026-09-16T12:33:54+0200 — column → todo. no session working it for 7-13 days while column claimed testing; re-columned honest (triage 2026-09-16)
- 2026-09-17T18:26:46+0200 — stays in todo; box 3 is a LIVE-event wait (no queue-flush ESC line in daemon.log/.1 as of today, fix shipped in v3.4.14 per git tag --contains fb25366f), review-after bumped to 2026-10-01 by janitor-main-session board drain
- 2026-09-17T18:28:11+0200 — column → backburner. waits only on a live no-headroom Fable wall; todo claimed an actionable card nobody can action (review finding); review-after 2026-10-01 kept
- 2026-09-17T18:43:26+0200 — blocker-probe verified by hand: sh -c expands $HOME, exit 1 today (needle absent, blocker holds). The probe greps daemon.log and daemon.log.1 only, so it is evidence-of-RECENT: a flush older than two rotations reads as never happened. (review finding, janitor-main-session)
- 2026-12-26T07:37:54+0100 — column → blocked by main-agent@ai-maestro-janitor. waits for a live event, see Parked 2026-12-26; re-check 2027-01-26
- 2026-12-27T15:14:09+0100 — column → backburner by main-agent@ai-maestro-janitor. waits for a date and a live event, not for a blocker; see Parked 2026-12-26, look again on 2027-01-26

## Notes and lessons learned

## Parked 2026-12-26

No work is left here; one real event is missing: The next model-scoped wall with no account headroom ends with /model opus confirmed and no keystroke from the user: grep -E 'queue-flush ESC|queue clear after' ~/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/global-state/daemon.log Look again on 2027-01-26, or earlier when the event is seen.
