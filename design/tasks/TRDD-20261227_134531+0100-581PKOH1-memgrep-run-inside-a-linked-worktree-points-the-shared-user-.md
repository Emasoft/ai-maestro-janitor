---
trdd-id: 581PKOH1
title: memgrep run inside a linked worktree points the shared user memory links at that worktree
column: backburner
status: tasked
created: 2026-12-27T13:45:31+0100
updated: 2026-12-27T14:09:03+0100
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
approval-datetime: 2026-12-27T13:45:31+0100
---

# memgrep run inside a linked worktree points the shared user memory links at that worktree

Seen on 2026-12-27. Nine PROJECT pages with `publish-globally: true` are reachable from every project through links in the user memory folder. At 11:08 all nine links pointed into the linked worktree `issues-next` instead of the main folder. No page text was lost.

## Cause (source read, memory.rs on branch feat/issues-next)

`publish_globally_state` takes the real path of the page it is given and asks whether the user link resolves to exactly that path. For a page inside a linked worktree the answer is no, because the link names the main folder. `classify_publish_globally` then says `TrueNoSymlink`, and `create_user_symlink` removes the existing link and creates one to the worktree copy. A plain `memgrep lint` does this for every page it visits (it writes unless `--no-fix` is given), so one lint of a worktree moves all links at once. Which command ran at 11:08 was not established; all nine links have the same minute, which fits one lint of the folder.

## Harm

- A page changed on an unmerged branch is what every other project reads.
- When the worktree is removed the links are dead, and `reconcile_user_symlink_root` deletes them. The pages are then missing from every other project until somebody lints the main folder again.
- A lint of the main folder together with user memory counts every entry of these pages twice: 110 findings of severity ERROR in one run, 1 after the links were put back.

## Done on 2026-12-27

`memgrep lint` on the nine pages of the main folder put the links back: 20 links, none broken, none into a worktree.

## Fix

A page that lies in a linked worktree (`.git` is a file at its top folder) is judged by the same relative path in the main folder of that repository: a link to the main copy counts as correct, and no link is ever created to a worktree copy. If the main folder has no such page yet, no link is made and the lint says so in one line; the link is made by the first run in the main folder after the merge. The Python twin in scripts/lib/memory_scopes.py is checked for the same assumption.

Until then: in a worktree run `memgrep lint --no-fix`, and after a write to a page with `publish-globally: true` lint that page once in the main folder.

## Acceptance

- [ ] A test with a real linked worktree: `lint` there leaves the user link on the main copy
- [ ] A test: a gated write to the page in the worktree leaves the user link on the main copy
- [ ] A test: a published page that exists only in the worktree creates no link and is reported
- [ ] A test: in the main folder a missing link is still created, and a link into a worktree is moved back
- [ ] Each new test fails when the fix is put back to the old code

## Approval log

- 2026-12-27T13:45:31+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.

## Notes

2026-12-27, main-agent@ai-maestro-janitor: the reverse side of the same fault. With the links back on the main folder, a report-only lint of the memory folder inside the worktree shows nine findings of severity ERROR, `publish-globally-not-symlinked`, one for each of these pages, although every link is right. A gate that runs lint in a worktree would fail on them. The fix covers this too: a link to the main copy counts as correct for the worktree copy.
