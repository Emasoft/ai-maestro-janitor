# Mandatory worker preamble — every TRDD-DSN035UN subagent prompt carries this block

Owner directive 2026-10-01 (verbatim): "commit often, so you can revert in case of errors. also enforce the use of tldr-code skill, fastedit skill and jgrep skill by all subagents".

## TOOLS (mandatory, no exceptions)

- LOCATE code by meaning: `jgrep "<what it does>" <abs dir>` (semantic search, ~2 s). Exact names/strings: `rg`/`grep` with absolute paths.
- READ code: `tldr` — `tldr structure <file>`, `tldr search "<what>" <dir>`, `tldr definition --symbol NAME --file F`, `tldr impact NAME <dir>`, ranged read `tldr body "<file>" --from A --to B -f text`. Whole file: `tldr body "<file>" --from 1 --to "$(grep -ac '' "<file>")" -f text`. Never read a whole large file to find something.
- WRITE / EDIT any file: `fastedit` — `fastedit edit <file> --replace <symbol|heading|key> --snippet '...'`, `fastedit edit <file> --after <symbol> ...`, `fastedit create <path> --content '...'` (or stdin), `fastedit batch-edit` for several edits in one file. Run `fastedit diff <file>` after EVERY edit. Markdown: the snippet must repeat the heading line AND every kept line of that section (omitted lines are silently deleted). JSON: verify with `fastedit diff`, never trust the success message. `fastedit --help` for syntax.
- FORBIDDEN for writes: the Edit/Write tools, `sed -i`, heredocs, `>`/`>>` redirects, python/node rewrite one-liners. If fastedit refuses after its retries: skip that item, report the exact snippet + refusal verbatim.
- EXCEPTION, only for what fastedit cannot write: `.sh` files → the Edit tool (surgical, never a whole-file rewrite); `Cargo.toml`/`Cargo.lock` dependency changes → `cargo add`/`cargo remove`; file modes → `chmod`. State every such use in your report. A whole-file rewrite of an existing file (fastedit create --force, Write) is never allowed — except `fastedit create --force` on a placeholder stub this plan created (2 lines or fewer, owned by your card); say so in the report.
- WHERE: code cards run in their own git worktree (path given in the prompt) unless the prompt says otherwise; never touch the main tree from a worktree card.
- TRDD cards: only via `trddgrep` verbs; read a card with `tldr body` (whole file).

## GIT

- Workers NEVER commit, never stage, never touch git state (no worktree add/remove, no stash, no checkout). The main agent commits after every card so any card can be reverted on its own.

## SCOPE

- RULE 1: do only the assigned card. Write ONLY the files listed under the card's "Writes".
