---
trdd-id: PDN00SEB
title: LOCAL scope of memgrep falls back to the raw cwd and silently mints a bogus slug root
column: proposal
status: proposed
created: 2026-11-29T06:15:18+0100
updated: 2026-11-29T06:15:18+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: bugfix
min-approval-requirement: user
scope: project
project-id: ai-maestro-janitor
approved: false
---

# LOCAL scope of memgrep falls back to the raw cwd and silently mints a bogus slug root

Origin: janitor ticket T-LK6T8FXZ (agent-reported-tool-fault, high), reported 2026-11-28 from another project session on memgrep 0.3.0 (e92f82c). Ticket code has no entry in docs/ISSUE-CODES.md (case-insensitive check, no hit).

REPRODUCTION (verified 2026-11-29 in a sandbox HOME with the real binary 0.3.0 e92f82c). A real LOCAL store exists for slug -sandbox-realproj. The shell cwd is set to that store's memory folder. CLAUDE_PROJECT_DIR and MEMGREP_PROJECT_DIR are unset (confirmed UNSET in the Bash tool shell of this session). Command: memgrep new-mem-topic --tier component --name repro-topic --description with 16 phrases separated by slash-space --type reference. Result: exit 0, the page is written under a NEW slug derived from the cwd, with a new index directory. The real store for -sandbox-realproj receives nothing. No warning is printed.

ROOT CAUSE.
- scripts/memgrep/src/memory.rs:6578 scope_project_dir() reads MEMGREP_PROJECT_DIR, then CLAUDE_PROJECT_DIR, then std::env::current_dir(). The raw cwd is accepted without checking that it is a project root.
- memory.rs:6595 scope_project_slug() slugs that value. resolve_scope_pattern() then yields a LOCAL root that exists only because the write creates it.
- scripts/lib/memory_scopes.py:304 _project_dir() is CLAUDE_PROJECT_DIR or os.getcwd(). resolve_local_dir() and resolve_local_dir_for() use it. Python has the same raw-cwd fallback, so a parity fix alone does not fix the defect.
- Write verbs create the scope root on demand: cmd_new_page_cli (memory.rs about 3251 to 3414) and cmd_new_page_content (about 3428 to 3516) call create_dir_all with no check that the slug directory already exists.
- PROJECT scope does not have this defect. memory_scopes.py resolve_project_dir() (about line 359) uses git rev-parse --show-toplevel plus a bounded downward search. LOCAL uses the raw cwd. The two scopes disagree on what a project root is.
- The janitor STATE_DIR convention (rule janitor-heartbeat-protocol, and state.py project_root) is CLAUDE_PROJECT_DIR, else git toplevel, else pwd.

GOVERNING RULES (PRRD read 2026-11-29). G18.1 (golden, owner words 2026-10-23) says memgrep refuses any local folder that is not inside the project or inside the project slug. The cwd fallback violates G18.1 today. G15.1 (golden) says local scope is linked to a project.

BLAST RADIUS (tldr impact, 2026-11-29). _project_dir in memory_scopes.py has 8 callers, reaching resolve_scope_dirs (9 callers) which feeds detectors, claudemd_slim cmd_plan, the memory breadcrumb library and hooks. scope_project_dir in memory.rs has 2 callers, feeding resolve_scope_pattern (5 callers) and resolve_project_mem_root (3 callers). Before any change, list which crate tests depend on the cwd fallback. MEMGREP_PROJECT_DIR is the test hook (comment at memory.rs:6580).

OPTIONS (owner decides).
A. Refuse, no semantics change: a LOCAL write whose resolved project dir sits inside the Claude projects store (compared canonically) exits non-zero and names the resolved root. Blocks the reported case. Does not cover a repo subfolder as cwd.
B. Refuse to create a LOCAL root whose slug dir is absent unless an explicit flag is given. Stronger, but breaks the first write in a fresh project and any test that uses a temp HOME.
C. Resolve the project root the way PROJECT scope does (CLAUDE_PROJECT_DIR, else git toplevel, else refuse), in BOTH memgrep and memory_scopes.py with one shared rule and a parity test. Also covers the repo-subfolder cwd case. Changes what LOCAL resolves to for any caller that relied on the cwd fallback.
D. Print the resolved root on every write verb. No behaviour change; combine with A, B or C.

CONSTRAINTS.
- Rust and Python must compute the same slug for the same input, or one LOCAL scope resolves to two directories.
- memory_scopes.py feeds fail-soft detectors (PRRD S6.1: a detector that raises degrades to zero findings). A raise inside _project_dir must become a logged refusal at the detector boundary, not a crash.
- A detector for slug directories that match no project is a SEPARATE card, not part of this one.

LEFTOVER. The bogus slug directory created by the original report still exists on the reporter machine, in another project, and holds a real page. Do not delete it. Relocate it through memgrep after the owner decides the fix.

STATUS. Proposal. The janitor repair run for T-LK6T8FXZ changed no code. Needs owner approval of option A, B, C or D before any implementation. min-approval user, because the fix changes scope resolution in two languages.

## Approval log
