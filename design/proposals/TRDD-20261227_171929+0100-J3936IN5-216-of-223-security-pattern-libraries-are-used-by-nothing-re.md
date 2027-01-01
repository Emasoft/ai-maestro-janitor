---
trdd-id: J3936IN5
title: 216 of 223 security pattern libraries are used by nothing, remove them or wire them
column: proposal
status: proposed
created: 2026-12-27T17:19:29+0100
updated: 2026-12-27T17:19:29+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: refactor
min-approval-requirement: user
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
approved: false
---

# 216 of 223 security pattern libraries are used by nothing, remove them or wire them

Found on 2026-12-27 while closing TRDD-5Q24T9SO. Counted at the tip of feat/issues-next with a script over the import lines of every tracked Python file (reports_dev/main-agent/unused-pattern-libraries.txt, private).

## Facts

- scripts/lib holds 223 pattern libraries (files named `<domain>_patterns.py`). Programs outside that set reach 7 of them: agent_config, cicd_secret_leak, cloud_credential, privacy, private_path, provenance, zizmor. The other 216 are imported by nothing but their own tests.
- No loader finds them by file name: every dynamic import in scripts/ names another module, and no program lists the folder by that name pattern except a test that checks that the files run nothing. No skill, agent, command, rule or hook names one of the 216.
- They were never in use: at the commit that added all 216 (be57abd2c, 2026-06-04, v0.6.0) programs imported three pattern libraries (agent_config, provenance, zizmor), and at v1.0.0, v3.0.0 and v3.13.5 exactly the seven of today.
- Size: 141,664 of 287,185 lines under scripts/, 5.9 MB of 15.3 MB. Their tests: 217 of 720 test files, 106,196 lines, 9,034 of 18,411 test functions (counted by the text `def test_`).
- What they cost: every install carries them, every full test run before a release runs their tests (time share not measured), and the plugin validator and the bug scanner read them.
- What they protect today: nothing. A reader of the memory pages is told the opposite: janitor-architecture-detectors-and-resilience and janitor-detector-and-hook-roster-list say that the scanner detectors use them. Those two pages need a correction (memory edits in a linked worktree wait for TRDD-581PKOH1).

## Why this needs the owner

The decision of 2026-05-31 on TRDD-F892E109, taken with the owner, says that the about 222 pattern libraries and their detectors stay in the janitor, because the janitor scanners watch the environment all the time. That reason does not hold for 216 of them: no scanner runs them. Keeping, wiring or removing half of the plugin is the owner's choice.

## Options

1. Remove the 216 libraries and their tests (recommended). No protection is lost, because nothing runs them; git keeps every line, and a library can come back the day a detector needs it. First go through the list once and name the few worth wiring (option 2), so that a good rule is not lost by its bad neighbours.
2. Wire some of them into a detector. Each one needs a surface to read, a false positive count on real projects, and a time budget inside the heartbeat, which is already too slow (TRDD-W6519LJV). Candidates to look at first, because the janitor already reads their surface: prompt_injection, subagent_attack, mcp_security, unicode_smuggling (agent files and tool results), npm_lifecycle and gha_tokens_deeper (packages and workflows).
3. Change nothing. The cost above stays, and so does the wrong belief that they protect something.

## Also carried here from TRDD-5Q24T9SO

If prompt_injection is wired: a tool-poisoning tag with an invisible character inside it is not matched by the rule for such tags. The scanned text has to lose its invisible characters before that rule runs, and the finding has to say that they were there.

## Acceptance

- [ ] The owner has chosen an option, and the answer is written here word for word
- [ ] The list of the 216 has been read once, and each library to wire is named with the detector that will run it
- [ ] The chosen option is carried out in its own commits, and no program that runs today changes its findings (same findings before and after on the same tree)
- [ ] The two memory pages and the note on TRDD-F892E109's reason say what is true

## Approval log
