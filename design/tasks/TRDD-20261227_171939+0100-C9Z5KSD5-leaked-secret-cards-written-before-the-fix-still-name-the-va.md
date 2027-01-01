---
trdd-id: C9Z5KSD5
title: Leaked-secret cards written before the fix still name the variable in tracked folders
column: todo
status: tasked
created: 2026-12-27T17:19:39+0100
updated: 2026-12-27T17:19:39+0100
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
approval-datetime: 2026-12-27T17:19:39+0100
---

# Leaked-secret cards written before the fix still name the variable in tracked folders

Follow-up of janitor#389 (TRDD-HR92PIEG). The fix (bf3add2d0 and ca43f57a5, both released) changes only cards written from now on. Cards written before it still name the leaked variable, the line and a 12-character fingerprint, and some of them are in git.

## Facts, 2026-12-27

- A file-name search over this machine finds 21 such cards in the real design folders of other projects (copies in worktrees and scratch folders not counted).
- Under git: 9 different cards in 4 projects. Four are committed, five are only staged. Two of the committed ones are on the main branch of a public GitHub repository. Whether another branch on GitHub holds more was not checked.
- What they give away: the name of the variable, that its value was once written to a file on this machine, and the fingerprint. No card holds the value. The fingerprint is a hash with a secret salt that stays on this machine (fingerprint() in scripts/lib/env_secrets.py), so a stranger cannot test guesses against it. Low risk, but not what the owner of a repository expects to publish.
- The other 12 are not in git (ignored, or never added).

## Design

- The detector env-secret-on-disk repairs its own old cards. On a pass in a project it looks in the tracked design folder for cards that it wrote itself (code CRED-002, created by the janitor), and moves each one to the local design folder of that project, where the same card would land today. No agent edits another project by hand.
- A card that a person or an agent has worked on (a column other than proposal or refused, or text beyond what the detector wrote) is not moved. The detector then replaces only its own found and evidence lines with the present wording.
- The move is a plain file move. It is staged or committed by whoever commits in that project next; the detector never commits. The old text stays in the git history, and the card says so. Rewriting the history of another project is not part of this card.

## Acceptance

- [ ] A test with a tracked card written by the detector in the old wording: after one pass it is in the local folder, the tracked one is gone, and the finding is not raised a second time
- [ ] A test with a card in column planned: it stays, and it no longer holds the variable name or the fingerprint
- [ ] A test with a card of another code or another author: untouched
- [ ] Each test fails when its rule is taken out
- [ ] Seen live: a second search finds no tracked card with a variable name or a fingerprint, apart from git history

## Approval log

- 2026-12-27T17:19:39+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
