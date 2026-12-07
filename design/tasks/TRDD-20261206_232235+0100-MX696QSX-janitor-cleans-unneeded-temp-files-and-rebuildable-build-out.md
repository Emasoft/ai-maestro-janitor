---
trdd-id: MX696QSX
title: Janitor cleans unneeded temp files and rebuildable build output automatically and warns when any disk runs low
column: todo
status: tasked
created: 2026-12-06T23:22:35+0100
updated: 2026-12-07T23:07:14+0100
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

## Progress

2026-12-06: the owner approved deleting the four target folders ("1 - yes, clean the targets"). Removing them returned only about 1.4 GB, so their 116 GB were most likely blocks shared with other copies (APFS clones): du overstates what a cleanup returns, so a cleanup must report free space measured before and after.
2026-12-07: owner (verbatim): "the janitor is supposed to clean all those temp files. why is not doing it? itermbug is been killed a long time ago. it does not exist aymore. clean up after it." Measured: /tmp reached 157 GB from per-build CARGO_TARGET_DIR=/tmp/<tag>-target dirs of the tldr-code session (about 72 GB) and gomodel-codex-replay Go caches of the dead itermbug session (about 20 GB); $TMPDIR held 16 more gomodel-* dirs of itermbug, deleted by the main agent. No janitor detector sweeps /tmp or $TMPDIR today: scope item (1) must cover both, keyed on idle age plus no open handle (lsof) plus no live owning session.
