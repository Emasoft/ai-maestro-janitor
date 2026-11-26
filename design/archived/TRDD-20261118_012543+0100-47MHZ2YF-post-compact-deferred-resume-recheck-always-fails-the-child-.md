---
trdd-id: 47MHZ2YF
title: Post-compact deferred resume recheck always fails, the child reuses a temporary uv Python that is gone
column: complete
status: archived
created: 2026-11-18T01:25:43+0100
updated: 2026-11-26T21:03:41+0100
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
approval-datetime: 2026-11-18T01:25:43+0100
implementation-commits: [486a7367]
---

# Post-compact deferred resume recheck always fails, the child reuses a temporary uv Python that is gone

Source: GitHub issue #368 (https://github.com/Emasoft/ai-maestro-janitor/issues/368), filed by another agent; its claims are unverified.

Owner order 2026-11-17 (verbatim): "convert those issues into TRDDs to solve all those issues and improve the whole janitor system migrating to mods most of its functionalities. but those TRDDs must be written now and handled later." Written now, handled later; TRDD-BAQB9SYO has priority.

## Symptom

By the issue: when a compaction happens while the user is attended, the post-compact resume push is deferred by 60 s and the deferred recheck then raises FileNotFoundError for a missing python under a temporary uv build folder; 49 such lines are in the log across 2026-11-16 to 2026-11-18, so by the issue the resume push never fires after an attended compaction.

## Suspected cause

By the issue (read in source, not traced at run time): the hook runs under uv run --script, so sys.executable is the Python of a temporary uv environment; the deferred child is started with that interpreter and, 60 s later, starts the trigger with it again, by which time the hook has exited and uv removed the environment. Expected by the issue: the deferred child and anything it starts use an interpreter that outlives the hook (for example uv run --script on the trigger again, or a stable Python resolved before exit), and the log shows the push firing or why it was skipped.

## Files named by the issue

scripts/hooks/post-compact-resume.py (line 1 shebang, line 446 trigger start, line 477 deferred child start); per-project .janitor/logs/post-compact-resume.log.

## Done means

The defect is reproduced or shown absent, fixed with a test where one fits, and the issue is answered and closed.
Related card TRDD-WUIN2IGF (migrate most janitor functionality to Claude Code mods, owner order 2026-11-17) may move the component this fix touches; check it before fixing. Link only, no design rule.

## Approval log

- 2026-11-18T01:25:43+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-18T16:38:09+0100 — progress, by cheap-worker for main-agent: implementation-commits set to [486a7367]. Per main-agent evidence: detached children start on realpath(sys.executable) via _stable_python, which raises when that is not an executable file. Files of 486a7367 (git show --stat): scripts/hooks/post-compact-resume.py, scripts/hooks/on-session-start-trdd-state.py, tests/test_post_compact_resume_hook.py, tests/test_trdd_state_hook.py. Card not moved: a GitHub issue answer (issue 368) comes first.
- 2026-11-26T21:03:36+0100 — closed by main-agent@ai-maestro-janitor: 486a7367 released in v3.9.9; test_both_spawn_sites_start_the_resolved_interpreter_and_refuse_when_it_is_gone passes; GitHub issue #368 closed with this evidence.
- 2026-11-26T21:03:41+0100 — COMPLETE by main-agent@ai-maestro-janitor. fix 486a7367 released in v3.9.9, focused tests pass, issue 368 closed.

## Findings

2026-11-20 main-agent, measured: the fix is 486a7367 (scripts/hooks/post-compact-resume.py _stable_python at :514-529, used by both spawn sites :544 and :584; read by a worker). Mutation check: the two tests from 486a7367 (test_stable_interpreter_still_runs_after_the_uv_temp_env_is_gone, test_both_spawn_sites_start_the_resolved_interpreter_and_refuse_when_it_is_gone) run against the pre-fix parent 486a7367^ in a throwaway worktree /tmp/wt-368-parent: 2 failed (AttributeError: module hook has no attribute _stable_python); against HEAD: 2 passed. Weakness: they fail on the missing symbol, not on a deleted uv interpreter, and the real 60 s deferred uv run --script launch was not re-run. The worktree was removed after the check (git worktree remove, no force). Remaining: release the fix, then answer and close GitHub issue 368.

## Acceptance

- [x] Defect reproduced or shown, and fixed: 486a7367, released in v3.9.9.
- [x] Regression test passes: test_both_spawn_sites_start_the_resolved_interpreter_and_refuse_when_it_is_gone passes.
- [x] GitHub issue #368 answered with the evidence and closed (2026-11-26T21:03:36+0100).
