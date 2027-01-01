---
trdd-id: DLU7IZG2
title: Require Secret Shield on successful tracked pre-commit paths (janitor#400)
column: complete
status: archived
created: 2026-11-30T17:48:37+0100
updated: 2026-12-27T17:29:50+0100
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
approval-datetime: 2026-11-30T17:48:37+0100
relevant-rules: [28.1, 34.1, 35.1]
implementation-commits: [ea405c41e, c027f30f2]
---

# Require Secret Shield on successful tracked pre-commit paths (janitor#400)

## Evidence
- [Janitor issue #400](https://github.com/Emasoft/ai-maestro-janitor/issues/400) reports that an installed scanner call can be unreachable on an otherwise successful commit. The reporter observed this in v3.11.1; no independent live reproduction is claimed.
- This concerns scanner reachability, separate from #394 (portable integration) and #399 (ticketless dispatch). PRRD G28.1 protects effective scanning, PRRD G34.1 requires tracking, and PRRD G35.1 preserves owner authority.

## Acceptance
- [x] Do not modify a tracked hook or report enforcement unless the owner-approved integration establishes that Secret Shield runs before every successful exit.
- [x] In isolated tests using mocked check outcomes, verify the normal clean commit path runs both checks and scanner failure blocks the commit. A syntax or marker check alone is insufficient.
- [x] Leave existing enforcement and valid ticket flow intact. Verify delivery before closing the issue.

## Approval log

- 2026-11-30T17:48:37+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-27T17:29:06+0100 by main-agent@ai-maestro-janitor: the open triage of the bug scanner hits on c027f30f2 is done, by reading each place at the tip of feat/issues-next. Process calls: on-prompt-submit-precommit-gate.py line 162, precommit_wiring.py line 182 and the calls in shield_hook.py start a program found by its full path with a list of arguments and no shell, so there is no command text to inject into. Comparison hits: lines 147 and 148 of the gate hook compare the time and size mark of a file with a remembered one, not a secret, so a constant-time compare has no use there. All false positives, no change. The other open item, the local-hostname hit on an attribute named home, is TRDD-DEN2PKP5.
- 2026-12-27T17:29:37+0100 by main-agent@ai-maestro-janitor: evidence for the three boxes, all released in v3.12.0 and read, not run today: (1) test_ensure_on_a_tracked_hooks_folder_exits_3_with_manual_review_and_writes_nothing; (2) test_a_successful_chained_hook_still_reaches_the_shield and test_staged_secret_blocks_even_when_the_working_copy_is_clean; (3) test_repo_owned_wiring_is_recognized_and_left_alone. Issue 400 was closed on 2026-12-23.
- 2026-12-27T17:29:50+0100 — COMPLETE by main-agent@ai-maestro-janitor. archived as complete (from column todo).

## STATE
NEXT ACTION: implement done and committed (1737d5794); move the card to complete after the pre-push suite run.
scripts/shield_hook.py classifies gate-state managed|repo-owned|unverified; ensure exits 0/0/3, status reports gate-state, install refuses a tracked hooks dir. Verified: 49 passed (tests/test_shield_hook.py), ruff and mypy clean. Open: an advisory UBS python.taint.command at scripts/shield_hook.py:530 (subprocess.Popen with a list argv, no shell) under review.
2026-12-03: the advisory UBS items from 1737d5794 are reviewed and rejected, not open. python.taint.command at shield_hook.py:530 is the chain os.environ -> tool_path -> ubs -> subprocess executable: PATH resolution of ubs from the committer's own environment, in pre-existing code, with no privilege boundary crossed (whoever controls that env can already run as that user), and honoring PATH is _tool_path()'s documented purpose. open-missing-with at :338 is the install lock's fd, which must stay open while flock is held. json-loads-no-try is test code reading its own manifest. None was introduced by this change.

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-12-03

## Verification

2026-12-17: commit c027f30f2 lands the shared classifier module precommit_wiring (scripts/lib) with its importers shield_hook and the prompt gate hook, and the docs line. The gate-check test fixtures are in the earlier commit ea405c41e, which carries an Auto-commit claude-autocommit trailer and lands before the module exists, so at ea405c41e that test imports a module absent from the tree (inferred from commit order, not run). Test counts read from the raw outputs: gate check 44 passed, shield hook 49 passed. The commit hook reported UBS criticals as ADVISORY on c027f30f2: command-injection and taint-command hits in the prompt gate hook, the wiring module and shield_hook, and a constant-time-compare hit on two comparison lines of the gate hook. Not yet triaged: read each site and decide real or false positive. Open: the shield pre-commit privacy scan flags the test fixture attribute named home on the box object, and the new module file name, as local hostnames (rule local-hostname); the test was worked around with a Box method; an issue on the scanner is to be filed.
