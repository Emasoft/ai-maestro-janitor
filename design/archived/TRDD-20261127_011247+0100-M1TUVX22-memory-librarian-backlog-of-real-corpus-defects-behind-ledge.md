---
trdd-id: M1TUVX22
title: memory-librarian backlog of real corpus defects behind LEDGER-001 recurrence after the symlink double-count fix
column: complete
status: archived
created: 2026-11-27T01:12:47+0100
updated: 2026-12-27T13:48:24+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: audit
min-approval-requirement: none
scope: project
project-id: ai-maestro-janitor
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-11-27T01:12:47+0100
---

# memory-librarian backlog of real corpus defects behind LEDGER-001 recurrence after the symlink double-count fix

Surfaced by janitor ticket T-WPSV73WR (LEDGER-001, producer memory-librarian). The producer false positives (symlinked PROJECT pages counted again under USER) were fixed in scripts/detectors/memory-librarian.py by _owned_note, with tests/test_memory_librarian_symlink_ownership.py. What remains is real content in the memory corpus: USER orphan pages (about 75 raw memgrep lines), one-sided links in USER and PROJECT, USER downward links to PROJECT pages that are not symlinks, and prose or code-span double-bracket examples such as wikilink, target, suppress and TRDD-id that memgrep parses as links. Repair is per-page judgment through memgrep verbs (update-mem-topic, reference-mem-topic) in the memory repair chore, not in the detector. A reciprocal link wired on a USER page that targets a PROJECT page manufactures a downward ERROR (memory ATOM-4H6Y-B9AI). Design question for memgrep: whether a code-spanned double-bracket is a hidden link (WMLINK-003 treats it as one today).

## Approval log

- 2026-11-27T01:12:47+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-12-27T13:48:24+0100 — COMPLETE by main-agent@ai-maestro-janitor. PROJECT memory links repaired; the rest has owner cards.

## Corrections

2026-11-27: the message of commit 47ec07c9 misstates the mechanism. The old code did not resolve symlinks. It used memory_scopes.is_note_file, a path-only test that accepted a symlink in the USER root whose target is a PROJECT page, so that page was parsed as a USER page. The fix (_owned_note) keeps a page only when memory_scopes.escapes_root says its real file is inside the root being scanned. UBS critical python.taint.command at memory-librarian.py:516 is a false positive that predates this commit: subprocess.run with an argv list, no shell.

## Notes

2026-12-27, main-agent@ai-maestro-janitor: 15 of the 28 link findings of the PROJECT memory are repaired; 13 are left. Most of them are links inside code marks. memgrep refuses to take the marks off, because the other page's link is in code marks too or missing, and its own command reference-mem-topic does not repair a page that already names the other one in code marks. Look at the pair where both ends are marked first; it may be a fault of memgrep. janitor-architecture-control-flow to janitor-beat-tasks-and-limitations waits for TRDD-GP0DBNDX (an entry sits below the footer). Still wrong: lesson ATOM-MG07-0006 on janitor-architecture speaks of a map in CLAUDE.md; supersede it with the reason.
2026-12-27, later the same day, main-agent@ai-maestro-janitor: SUPERSEDES the note above. 27 of the 28 link findings are repaired (commits 9d87d9b87 and ff154ed1b); the last one, janitor-architecture-control-flow to janitor-beat-tasks-and-limitations, waits for TRDD-GP0DBNDX. The reason memgrep refused: the write gate allows a link only when the other page links back, and reference-mem-topic counts a mention in code marks as a link, so it wrote one side or nothing. That is a fault of memgrep, now TRDD-EQHCG73T, which also describes the way around it. Lesson ATOM-MG07-0006 is corrected.
2026-12-27, main-agent@ai-maestro-janitor: owners of what is not repaired here, counted with memgrep lint --no-fix over the three stores. USER pages: 205 findings of WMLINK-003 (hidden links and text among the links) belong to TRDD-QAF3N673, its safe fixer and one owner; 6 one-sided links there and 3 in LOCAL belong to TRDD-TG3HS9US. The orphan-page finding named at the top no longer exists as a rule in memgrep. The question at the end of the first paragraph is answered: a double-bracket name in code marks that names a page of the same store is a hidden link and is reported; a name that is no page is plain text.

## Acceptance

- [x] Link findings of the PROJECT memory: 28 before, 1 after, and that one is on TRDD-GP0DBNDX
- [x] Every changed page passes memgrep validate, and the whole difference was read
- [x] Every finding left in the USER and LOCAL stores has an open card that owns it
