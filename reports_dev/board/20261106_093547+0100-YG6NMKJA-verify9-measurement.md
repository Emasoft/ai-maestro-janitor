# VERIFY-9 measurement — does the write-path hook let Claude Code write its own notes into the flat memory folder? (TRDD-YG6NMKJA)

Measured 2026-11-06 by the main session, on the hook as installed (plugin 3.8.13 cache path, `CLAUDE_PLUGIN_OPTION_WIKIMEM_WRITE_PATH_ENFORCED` unset ⇒ enabled). Four live probes on a scratch path outside any real store (`/tmp/wikimem-verify9-probe/`), then cleaned up:

| # | Surface | Target | Result |
|---|---|---|---|
| 1 | Write tool | `.../memory/probe-note.md` | DENIED — PreToolUse hook error, the full memgrep-only reason, write never happened |
| 2 | Bash (`mkdir -p … && echo > …`) | same path | DENIED — the shell-branch reason, command never ran (dir does not exist after) |
| 3 | Write tool | `.../MEMORY.md` | PASSED — file created |
| 4 | Bash append (`>>`) | same MEMORY.md | PASSED — appended |

## Reading

- The hook classifies ONLY the path; it has no signal for who is writing. So the harness's own auto-memory notes (the `# Memory` directive tells the agent to write them with the Write tool) are blocked exactly like a hand edit, in every session where the hook is enabled. The measured answer to VERIFY-9 is NO — WL-20's premise "the write-path hook must let those writes through" is FALSE today.
- The exclusions behave as coded and are the only pass-throughs: `MEMORY.md`, `memory-index.md`, `user-mem/`, `.memgrep/`, `.maint-staging/`.
- The harness agent can still get a note into a real `memory/` folder only through a memgrep verb (or by disabling the hook env, an owner lever).
- Resolution choice (exemption for harness notes vs. memgrep-only vs. caller-identity keying) is design work for WL-20 / the harvest card, not this card's; the conflict is real: the same deny that protects the corpus from hand edits blocks the notes WL-20 says must land there.
- Not probed: NotebookEdit (same code path in the hook's Edit branch — reads `notebook_path`), MultiEdit (same pairs logic). The Bash ceilings documented in the hook (interpreter indirection, args-via-stdin) are unchanged.
