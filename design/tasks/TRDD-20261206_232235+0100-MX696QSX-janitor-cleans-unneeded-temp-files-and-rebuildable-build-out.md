---
trdd-id: MX696QSX
title: Janitor cleans unneeded temp files and rebuildable build output automatically and warns when any disk runs low
column: todo
status: tasked
created: 2026-12-06T23:22:35+0100
updated: 2026-12-27T14:02:38+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: feature
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-12-06T23:22:35+0100
---

# Janitor cleans unneeded temp files and rebuildable build output automatically and warns when any disk runs low

Owner order, 2026-12-06, verbatim: "why the ssd disk is filled again? why the janitor did not cleanup the useless and temp files?" and, answering whether to clean automatically: "2 - yes do it automatically. the janitor must clean all useless files after a while. from the *_dev folders remove only the temp files or intermediate artifacts that were not needed anymore, not the normal files".

This relaxes, for temp files and unneeded intermediate artifacts only, the owner order of 2026-08-21 ("i am the only one authorized to delete things to free space") and the rule that reports_dev/ is never purged. Normal files in *_dev folders stay.

Evidence: the project SSD had 18-19 GB free of 3.8 TB on 2026-12-06. Four November test copies of scripts/ under reports_dev/ and docs_dev/ held about 116 GB, each including a copy of the memgrep target folder, against the 4 GB test-data cap. Current cleanup: trashcan-purge (90 days), screenshot-purge, plugin-cache pruning; reports-purge only trims seen-files; worktree-janitor only lists. The free-space checks in system-daemon-runaway.py and daemon.py read only / and never the project volume.

Scope: (1) remove rebuildable output and temp files after a safe idle period; (2) low-space alert for every mounted volume holding an armed project; (3) stop agents creating copies over the 4 GB cap.

## Approval log

- 2026-12-06T23:22:35+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-18T14:42:19+0100 — column → todo. not being worked while the release is in progress; returns to dev when picked up

## Progress

2026-12-06: the owner approved deleting the four target folders ("1 - yes, clean the targets"). Removing them returned only about 1.4 GB, so their 116 GB were most likely blocks shared with other copies (APFS clones): du overstates what a cleanup returns, so a cleanup must report free space measured before and after.
2026-12-07: owner (verbatim): "the janitor is supposed to clean all those temp files. why is not doing it? itermbug is been killed a long time ago. it does not exist aymore. clean up after it." Measured: /tmp reached 157 GB from per-build CARGO_TARGET_DIR=/tmp/<tag>-target dirs of the tldr-code session (about 72 GB) and gomodel-codex-replay Go caches of the dead itermbug session (about 20 GB); $TMPDIR held 16 more gomodel-* dirs of itermbug, deleted by the main agent. No janitor detector sweeps /tmp or $TMPDIR today: scope item (1) must cover both, keyed on idle age plus no open handle (lsof) plus no live owning session.
- 2026-12-10 step 2 done in 7c2628ad5: scripts/lib/temp_sweep.py plus 34 tests passing, ruff, mypy, pyright clean. apply() requires the keyword approved_b. UBS critical at tests/conftest.py:1132 is outside this change. Steps 0, 1 leftovers and 3-11 not done.
- 2026-12-10 main agent read temp_sweep.py: found classify() marks any dir with trim.txt as go-cache (auto-delete); fix in progress. Open: the plan's cwd/argv/env held checks are not implemented, only lsof; .git is detected to depth 3 only. Correction of the step 2 line above: mypy ran on temp_sweep.py only, pyright on the lib and its test; mutation checks are the worker's report.
- Correction: the held guard already covers process cwds (lsof); what is missing is the argv check and the environment check. Nothing may call apply() until both exist. Also before wiring: read the head of plan(), and make apply() recheck only the target path instead of replanning all roots per path.
- 2026-12-11: cache signature checks committed in 8255c877f (temp_sweep tests 43 passed, ruff, mypy on the lib, pyright on lib and test). Still loose before wiring: classify() accepts a debug/ or release/ folder with any .fingerprint entry (lexists); require a real directory.

## Owner orders 2026-12-09

verbatim: "then what are you waiting for? implement it. go in plan mode."
verbatim, plan feedback: "delete other useless stuff and make the background agents to ask the main claude agent via sendmessage if in doubt about being safe to delete" (picked: delete rules too risky, delete rules too timid, plan is too long)
verbatim: "you must also add to the rules to not create worktrees outside the project folder"
verbatim: "further improve the plan. be more specific. verify all assumptions. decide on proven facts. check the anthropic docs and adk the mods-expert-developer-agent to devise a mod to automate the procedure without external processes. (this should be done for all the janitor activities honestly). compare options and write step by step actionable instructions, with verification stepd in between. plan for skills to control the settings and options of the auto cleaning chores. plan for memory and performance efficiency, and for minimizing token usage with scripts. use llm-ext classifiers to decide on candidates files/folders."
verbatim: "you must coordinate with the secrets-shield-core claude instance via sendmessage. the secrets-shield-core must become a single library always updated and shared by all my projects as a dependency."
verbatim: "further improve the plan. verify all assumption. bbe more detailed in each step. verify the consustency and the source code." The final plan was then approved by the owner (ExitPlanMode accepted).

## Build plan 2026-12-09 (owner approved)

Executor: daemon chores temp-sweep (1800 s, background, not pressure-exempt) and disk-alert (600 s, statvfs only, pressure-exempt). Mod trigger is a later card, blocked by the wiring gate test (TRDD-0Y3UW1NF, TRDD-TEP6F3A3, TRDD-2V7OAUPE).
Names: scripts/lib/temp_sweep.py, scripts/temp_sweep_cli.py (never scripts/temp_sweep.py: staging copies scripts/ before lib/), scripts/lib/temp_sweep_settings.py, scripts/detectors/dev-build-purge.py, agents/janitor-clean-ask-agent.md (no "memory" in the name), skills janitor-auto-clean-on|off|status, findings HOST-003 (volume low) and HOST-004 (temp sweep wants a decision).
Tier A (auto delete): Cargo target dirs, Go build caches, pytest-of-user in /private/tmp and TMPDIR; in <project>/*_dev only target, node_modules, .venv, __pycache__ and tool caches. Idle 6 h (1 h under 50 GB free). Guards: uid, no symlink, never claude-uid/tmux/com.apple, not held open (own lsof wrapper, plus cwd/argv, plus ps eww), recheck before delete, any snapshot failure deletes nothing.
Tier B (in doubt): scratch idle 3+ days, leftovers, worktrees outside their project, dirs with .git, unknown dirs >= 1 GB. llm-ext classify label once a day (metadata only, redacted, max 50 items, max_budget 0.05). keep-likely >= 0.85 drops the item; junk >= 0.85 on plain /private/tmp scratch (no .git, < 1 GB, idle >= 6 days) becomes pending-delete with a 24 h notice; all else asks the main agent by one batched SendMessage a day from a Haiku bg agent. Authority is temp-sweep-pending.json; the CLI refuses ids not in it.
Rule: add to ~/.claude/rules/worktrees_do_not_switch_branchs.md that worktrees are created only inside the project folder. CONFLICT: bg_launch.worktree_root puts janitor job worktrees under the DATA dir (TRDD-JM1U649N); moving them is its own card; Tier B exempts launchd_keepalive.data_dir()/worktrees until then.
Steps: 0 measure bg-to-main SendMessage; 1 read stamps, sandbox_guard delete policy, data_dir, hooks.json; 2 lib + tests + conftest roots pin, mutate each guard; 3 CLI dry run; 4 redaction + classifier test; 5 settings store + 3 skills; 6 daemon tasks + GLOBAL_CHORES + blackout test set; 7 Tier B plumbing + HOST codes; 8 dev-build-purge detector; 9 rule bullet + worktree flag; 10 docs, lint trio, ubs, commits; 11 one live apply with free space before/after.
Full approved plan: ~/.claude/plans/adaptive-launching-ocean-of-0882d678-b549-4e9e-9b9a-3a1b83586447.md (copy lives only there; this section is the durable summary). Held uncommitted fixes stay held; scripts/daemon.py carries one of them, so step 6 stages only its own hunks (git apply --cached of a patch).

## Notes 2026-12-12

- classify() in scripts/lib/temp_sweep.py still had a loose branch after 8255c877f: a debug or release dir with any .fingerprint entry (symlink or file) passed as cargo-target; 8255c877f fixed _is_cargo_tagged and the go-cache checks only. A worker was asked (not yet done, diff unread) to fix it and to add argv and environment held checks; production code must keep ps output in memory only, never in OpenSnapshot, logs or exceptions (test required). Still open: apply() recheck only the target path; read head of plan(); no caller of apply() found by one search.
- Committed the argv/environment held guard and the classify() real-directory fix (50 tests passed, rerun by the main agent). Known gaps, not fixed: relative paths in argv or env; a process whose cwd is only an ancestor of a candidate; case-differing spellings (APFS is case-insensitive; casefolding would only over-hold); Apple platform binaries hide their environment under ps -E. Still open before anything calls apply(): apply() rechecks only the target path; read the head of plan(). The worker ran ps -E over all of the owner processes once (4.4 MB, written to a tool-results file, deleted); a harness copy cannot be excluded.
- Case-insensitive matching committed (51 passed, 1 xfailed, rerun by the main agent; the xfail is test_relative_target_dir_with_root_cwd_is_held, the known relative-path gap, strict, raises=AssertionError). Case is no longer an open gap. Still open: relative paths with cwd = the root; ancestor-only cwd; Apple platform binaries hide their environment; ps tokens run to the next whitespace so characters glued after the path (a PATH-style value) are kept in memory in held_in_commands, never logged (a test that no env text reaches OpenSnapshot, errors or logs was requested; not confirmed in the worker report). ruff format --check would reformat both files; not part of the project gate.
- Read by the main agent: test_ps_environment_text_is_never_kept exists and asserts a marker env value is absent from repr(snapshot), repr(plan), apply() failure text, stdout, stderr and caplog, also when ps fails; it passes. This replaces "not confirmed" above. apply() reads: a None snapshot appends "no open-file snapshot, nothing deleted" and skips the path, so a failed ps probe deletes nothing. apply() rebuilds a FULL plan per path (a complete walk each time): the planned change is to recheck only the target path.
apply() now re-plans only its target path (commit c18b658f, plan(only=...)); still run per path: temp-root listing, dev-root find, lsof/ps snapshot. UBS critical secret_eq at temp_sweep.py:240 is outside this diff (pre-existing, not looked at yet).

## Notes

2026-12-27, main-agent@ai-maestro-janitor: one more kind of useless file, measured today: the global-state folder of the janitor holds 2218 empty lock files named memory-maint-(16 hex digits).lock, 1109 of them from 2026-08, 741 from 2026-09, 38 from this month. They cost no space, but every listing of that folder reads them. A lock file may only be removed when no process holds it and the memory folder it stands for no longer exists; the file name is a hash, so the folder cannot be read from it.
