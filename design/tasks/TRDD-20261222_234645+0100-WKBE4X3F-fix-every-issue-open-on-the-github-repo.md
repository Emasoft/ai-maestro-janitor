---
trdd-id: WKBE4X3F
title: Fix every issue open on the GitHub repo
column: dev
status: tasked
created: 2026-12-22T23:46:45+0100
updated: 2026-12-23T07:27:52+0100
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
approval-datetime: 2026-12-22T23:46:45+0100
---

# Fix every issue open on the GitHub repo

OWNER 2026-12-22 (verbatim): 'read the issues still open on the github repo. fix all of them.' 97 open issues saved on 2026-12-22, comments included. Step 1: four workers read all of them and check each against the current code (FIXED, DUPLICATE, REAL, NOT-CODE, UNCLEAR), then group the real ones into work packages that share no file. Step 2: fix by harm: leaked secrets and lost data first, then blocked work, then wasted tokens, then noise; one card per package. Step 3: each issue is closed only with a reply that names the commit and the release that holds it. Needs an owner decision before any change, because the fix would loosen the secret scan: issues 402, 410 and 443. Work happens on release/next-3.13.4 in .claude/worktrees/next-release while 3.13.3 is being released.

## Approval log

- 2026-12-22T23:46:45+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
2026-12-23 correction: issue 443 does not loosen the secret scan. It reports a miss (a secret passed as a call argument), so its fix tightens the scan and needs no owner decision. Only 402 and 410 wait for the owner.
2026-12-23 triage done by reading only, nothing reproduced (97 issues, reports *-issues-triage-A-precommit-shield, -B-tickets-findings, -C-memory, -D-rest in reports/sonnet-worker). Already fixed in v3.12.0 to v3.13.2 by that reading, to be closed after a check of each fix: 342 361 373 375 376 377 379 381 391 392 394 398 400 404 413 415 417 418 421 426 436 448; 393 is complete only from 3.13.3 on, 449 needs a check in real use. 398, 413 and 436 also need a new memgrep build on each machine. Duplicates: 359 360 369 401 425 440 of 456, 411 of 394, 434 of 421, 435 of 370, 437 of 400, 438 of 409, 439 and 441 of 405, 455 of 444. In work now on release/next-3.13.4, one worker per file set: A (commit hook) 395 399 405 412 432 458; S (secret shield) 443 457 453 383 454; B (tickets and detectors) 372 389 390 396 397 429 433 451; C (memory chores) 385 450 403 386 358 446. Next: Rust package (380 445 358 414 386 416 371 407 388 363 420, 422 write side), then 354 459 456 419 348. Owner decisions, asked one at a time: 444, 402, 408, 409, 410, 428, 430, 431, then 362 363 374 442 and the ledger carding of 370 422 423 424.
2026-12-23 correction of the lists above. Missing there: 387 (not code: close, and carry its dedupe requirement to MDAVP9AU), 406 (not code: adopt the library, RYFF7ZZR), 427 (reply with how the janitor uses the library), 447 (unclear: why ast-grep got EPERM), 452 (unclear: no path over 120 s found). 379 and 404 are fixed as reported, but both keep an owner question (one agent is still launched for a human-only finding; for 404 also the idle measure and whether ESC should be sent), so they are not closed before that answer. 383 453 and 457 are shared with the shield library. Package A (commit hook) is coded, not tested.
2026-12-23 facts for the owner question on 444, from a scratch file. The scanner's --baseline with --new-only cannot be used as it is: it ended with exit 2 (findings-merge: cannot apply baseline, its info count does not match its list) both with and without a new finding, and its help says the exit code reflects the current totals. Its fingerprints also changed when the same line moved. The JSON report does list every critical with rule, file and line, so the hook would do its own comparison: rule plus the text of the line, HEAD against the staged version. 444 says its request comes from the repo owner and that it is not established whether the auto-commit plugin of that project runs the hook. Package S (secret shield: 443 453 454 457 383) is coded and reviewed by the main agent, not tested; 454 still needs scan.ts to pass the cause on. In package A the main agent changed the kill order and the ps decoding after the review; also not tested.
- 2026-12-23T05:56:03+0100: STATE OF THE ISSUE WORK. All fixes are on release/next-3.13.4, none is in 3.13.3, and none is tested in full. Written: A 395 399 405 412 432 458; S 443 457, part of 453 383 454; B 372 389 390 396 397 429 433 451 456; C 385 450 403 446, part of 386 358; and 459, plus the cut-listing part of 354 (TRDD-GX6HUNGB). Edited and never compiled: Rust 445 380 358 414 386 416 371 407 388 420, part of 363. Next: merge release/janitor-next into this branch, then run reports_dev/main-agent/next-tests.sh (type checks, mod tests, 49 test files), then cargo tests. Still owed: proof that the new tests fail without their fix. After that 419 and 348. The Rust worker waits for a go-ahead.
- 2026-12-23T06:38:38+0100: CLOSED on GitHub with evidence, 15 issues: 361 373 375 376 377 379 381 391 392 394 400 413 417 418 448. 82 are open. Checked by reading the installed v3.13.2; commits, first releases and test names confirmed by script; the named tests passed in the release suite of 2026-12-23. PARTIAL, still open: 342 (worker liveness line, overlapping fires, hook times), 398 (recall rule text), 404 (what unattended means, ESC: owner), 415 (two sweeps 43 h apart), 421 (silent git timeout in _project_memdir), 436 (pair guard for reference, split, merge). 426 needs a run, and TRDD-UUAS4BOM blocks it. Report: reports/sonnet-worker/20261223_063159+0100-fixed-issues-check.md.
- 2026-12-23T06:55:38+01:00: CLOSED 4 more: 411 (same as 394) and 437 (same as 400), checked in the released v3.13.2 code and tests; 387 (no shipped code has the flaw, rule added to TRDD-MDAVP9AU); 427 (answered, adoption stays in 406 and TRDD-RYFF7ZZR). Correction: 379 was closed on 2026-12-23 although this card said it waits for an owner answer. The defect it reports is fixed; the open question stays here for the owner: should a human-only finding still launch one agent that checks once and closes the ticket?
- 2026-12-23T07:27:49+0100: 387 REOPENED. The closing reply was wrong: four places in the released code counted any .git entry as a repository (nested-git-safety.py, identify_environment.py, fleet_status.py, memory_scopes.py). Fixed on this branch with git_utils.is_repo_dir; 7 tests pass, 6 of them fail with the old rule. 427 got a correction (how the library is installed is open on TRDD-RYFF7ZZR) and 411 and 437 an addition (a hook fixed by hand still reads as unverified). Groups A, S, B and C are committed and the released 3.13.3 is merged in.
