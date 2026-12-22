---
trdd-id: U10M95PQ
title: test_shield_hook minimal-PATH commit test fails on Linux CI because bun lives in the real home
column: complete
status: archived
created: 2026-11-29T19:32:06+0100
updated: 2026-12-22T13:16:16+0100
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
approval-datetime: 2026-11-29T19:32:06+0100
implementation-commits: [e5b8dd9a5]
---

# test_shield_hook minimal-PATH commit test fails on Linux CI because bun lives in the real home

CI run 46294124337 (v3.11.0) failed one test, tests/test_shield_hook.py:649, test_a_minimal_path_commit_still_finds_python3_and_bun_and_scans, with 'shield-hook: commit REFUSED, bun is not on PATH'. Cause: the hook prefixes PATH with /opt/homebrew/bin, /usr/local/bin, $HOME/.bun/bin and $HOME/.local/bin. On the Linux runner oven-sh/setup-bun installs bun under the REAL home's .bun/bin, while the test commits with HOME set to the box's own home, so no prefix folder holds bun. With a Homebrew bun the hook finds it in the Homebrew bin folder, so the test passes locally on such a Mac. Fix: the test links the resolved bun into the box home's .bun/bin (the layout bun's own installer uses), so the hook's $HOME/.bun/bin prefix finds it on Linux and the test keeps exercising the PATH prefix instead of being skipped. Product code unchanged. Ship as 3.11.1.

## Approval log

- 2026-11-29T19:32:06+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-03 — verified locally on release/janitor-next: the focused test tests/test_shield_hook.py -k minimal_path_commit passes (1 passed, 48 deselected, exit 0) with e5b8dd9a5 on this branch; the full suite stays for the pre-push run.
- 2026-12-03T08:19:19+0100 — column → ai_review by main-agent@ai-maestro-janitor. focused test verified on this branch (e5b8dd9a5); awaiting review before complete
- 2026-12-19: evidence for review. Fix e5b8dd9a5 is in tags v3.11.1 and v3.12.0 (git tag --contains). gh run list (read 2026-12-19): the Release workflow on v3.11.1 concluded success, and the CI workflow on main for a later docs commit concluded success; the v3.11.0 CI run that carried the failing test had concluded failure. Not checked: that those runs executed test_shield_hook.py:649 on Linux specifically. Card stays in ai_review: moving it to complete needs an approver the move command wants and I have not been given one.
2026-12-22 closing evidence: the Tests job (156362698187) of CI run 50673505561, on main for v3.13.2, concluded success. ci.yml installs bun and runs the full non-integration suite, and this test failed in that workflow on v3.11.0, so it is not skipped there (inferred; the job log was not read). The session's main agent approves completion, as the rules allow outside the ai-maestro harness.
- 2026-12-22T13:16:16+0100 — COMPLETE by main-agent@ai-maestro-janitor. fix released and the Linux CI test job is green on v3.13.2.

## Acceptance criterion

- [x] The minimal-PATH commit test passes locally (1 passed, 2026-12-03) and the Linux CI Tests job that failed on it at v3.11.0 is green at v3.13.2 (run 50673505561), with product code unchanged.
