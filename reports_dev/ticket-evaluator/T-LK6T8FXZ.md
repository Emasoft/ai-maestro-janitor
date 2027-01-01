# T-LK6T8FXZ evaluation (background evaluator, read-only)

Ticket: T-LK6T8FXZ, high, needs_human, agent-reported-tool-fault. memgrep LOCAL scope falls back to the raw cwd and mints a bogus slug root.

## Verdict
superseded. Covered by TRDD PDN00SEB (design/proposals/TRDD-20261129_061518+0100-PDN00SEB-...md, committed 6b8d02ee1, column proposal, min-approval user). The defect is still present, so this is not resolved and not invalid. No new TRDD is needed: the owner must pick option A, B, C or D on PDN00SEB.

NEEDS-TRDD: none new. The owner decision on PDN00SEB options A-D (card exists) is the next step. Remedy is a source change in memgrep (Rust) and scripts/lib/memory_scopes.py; not done here.

## What I checked (read-only)
1. ticket_cli show T-LK6T8FXZ. The resolution field is cut mid-sentence in the display; I read the report it names and the TRDD instead.
2. Repair report reports_dev/janitor-repair-agent/20261129_070048+0100-T-LK6T8FXZ-memgrep-local-scope-cwd-fallback.md: repro was verified in a sandbox HOME, no code changed, TRDD PDN00SEB created.
3. git log --grep PDN00SEB: commit 6b8d02ee1 exists.
4. Read PDN00SEB in full. Status proposed, approved false.
5. Committed HEAD (git show HEAD:... to scratch): scripts/memgrep/src/memory.rs line 6578 scope_project_dir() returns MEMGREP_PROJECT_DIR, else CLAUDE_PROJECT_DIR, else std::env::current_dir() with no project-root check. Line 6595 scope_project_slug() slugs it. scripts/lib/memory_scopes.py line 304 _project_dir() returns CLAUDE_PROJECT_DIR or os.getcwd(). Both fallbacks are present, so the condition still exists in code.
6. Working tree: git diff --stat shows uncommitted edits to memory.rs (169+/31-) and no change to memory_scopes.py. I read the full memory.rs diff (309 lines): it does not touch scope_project_dir or _project_dir. The fallback is present in the working tree too.
7. Leftover slug dirs under ~/.claude/projects: DRIVE-PROJECTS-apple-docs-mcp and -Users-USER--claude-projects-DRIVE-PROJECTS-apple-docs-mcp-memory (the bogus one from the report) both still exist. Not touched.

## Not done
- No memgrep write run: a reproduction would be a memgrep write verb, which the evaluator limits forbid. The conclusion rests on code reading at HEAD, not on a fresh repro.
- Not run: cargo test, pytest (no code touched).
- A background tldr search over the janitor scripts/ tree started by me timed out into background task bx986aya4. I could not stop it (no TaskStop tool here). It is read-only and should finish or time out by itself.

## Gap not covered by PDN00SEB
PDN00SEB (CONSTRAINTS) says a detector for slug directories that match no project is a SEPARATE card. The ticket's suggested fix list includes that detector, so part of the ticket is not covered by PDN00SEB. I did not search for a card for it. NEEDS-TRDD: a new TRDD for the orphan slug-dir detector, to be written by an agent with write rights. Not written here: the evaluator may only write the verdict and this report.

## Verdict read-back
`ticket_cli show T-LK6T8FXZ` after close shows status superseded (confirmed).

## Changes made
The only file this evaluator wrote is this report, plus the ticket verdict. Scratch files are in the bg-scratch eval directory. The background search (bx986aya4) completed.
