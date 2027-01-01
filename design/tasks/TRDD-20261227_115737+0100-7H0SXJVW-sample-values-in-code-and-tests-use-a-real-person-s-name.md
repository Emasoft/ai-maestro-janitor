---
trdd-id: 7H0SXJVW
title: Sample values in code and tests use a real person's name
column: backburner
status: tasked
created: 2026-12-27T11:57:37+0100
updated: 2026-12-27T12:40:30+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: docs
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-27T11:57:37+0100
---

# Sample values in code and tests use a real person's name

The owner asked on 2026-09-23 that their name is not used in the cards. TRDD-YONEH3XC did that for every open card. The same name still stands as a sample value in tests (test_memory_scope_leak, test_memory_scope_leak_issue_209, test_private_path_patterns, test_agentlens_probe, test_window_burn_rate, test_license_conflict_patterns) and in three comments of scripts/oauth_rotator/rotator.py with its test.

Work: use a made-up name in the tests. Where a test needs the name to trigger a pattern, any other name does the same job. The rotator files wait until the owner allows work on the rotator again (stopped on 2026-11-05). LICENSE keeps the name, it is the owner's legal notice. CHANGELOG.md is generated and archived cards are frozen; the spelling list keeps the words as long as those files hold them.

## Acceptance
- [ ] No test outside the rotator holds the name, and the changed tests pass and still fail when their pattern is taken out.
- [ ] The rotator files are done too, or this card says that they wait for the owner.

## Approval log

- 2026-12-27T11:57:37+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Notes

2026-12-27, main-agent@ai-maestro-janitor: what TRDD-YONEH3XC changed, because that card is frozen now. Labels: account A and account B stand for the two accounts named after the owner, account C for a third one; the owner asked for 'user' or 'Emasoft', but the text has to tell the accounts apart. Twelve cards: 32acd15f, dfc0959a, 6054NY8H, RSSN9A0P, QE390SJA, and seven that are finished, whose text is normally not touched: 5539cd6e, 7100178d, 924645bb, HJGR4I5W, 1IKF0A6D, 5EUYV08H, 5OJX3SCF. Labels inside quoted log lines were replaced too, so those lines differ from the real logs. The published branch still shows the name in all of them and in 18 archived cards until the next release, and its history always will.
2026-12-27, main-agent@ai-maestro-janitor: the label of the third account also stands in a comment of scripts/oauth_rotator/supervisor.py (line 56); it belongs to the rotator part.
