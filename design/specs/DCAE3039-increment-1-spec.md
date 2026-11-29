# TRDD-DCAE3039 increment 1: the janitor installs and repairs the pre-commit gate by itself

Owner order 2026-11-29 (verbatim on the card): each project's janitor detects the state of the git hook after an update reloads it and repairs it through a background agent, without disturbing the main agent. The card's STATE block is authoritative; this spec splits the work into two parallel parts with a fixed interface. SUPERSEDED IN PART: the corrections dated 2026-11-29 in the card's STATE block (after this spec's commit) win where they differ: one allowlist, `.janitor-secret-allow` from scripts/lib/staged_secret_scan.py, no `.janitor-secrets-allow.tsv`, no `allow` subcommand, no HEAD triage by the repair agent.

## Measured facts this rests on
- When a global core.hooksPath is set, one install there covers every repo without its own; many repos set their own local hooksPath, most of them a git-tracked folder (git-hooks/, .githooks/).
- scripts/shield_hook.py install already chains an existing hook as pre-commit.pre-janitor, refuses a tracked folder (and prints the line to add), and refuses a symlink hook.
- The 3.9.9 scanner found 38 findings at HEAD of report-sanitizer (vendor/ 23, tests/ 13) and 23 in secrets-shield-core (core/): fixtures and detector tests. An allowlist is therefore required before the gate refuses there.
- bun and ubs are usually installed in a Homebrew or user bin folder (for example /opt/homebrew/bin); a minimal PATH has neither.
- /reload-plugins does not fire SessionStart, so detection runs on UserPromptSubmit.

## Interface (both parts code against it)
- Gate present in a repo iff the pre-commit file in the folder `git rev-parse --path-format=absolute --git-path hooks` names contains the text `shield-hook-stub.py`, and the stub file exists in the janitor DATA dir.
- `python3 <plugin root>/scripts/shield_hook.py ensure --repo DIR [--data-dir DIR] [--plugin-root DIR]`:
  - exit 0, stdout `ok: <hook path>` (already present, nothing changed) or `installed: <hook path>[; chained ...]`;
  - exit 3, stdout `tracked: <hooks folder>` then `add: <the exact line>`: the folder is git-tracked; the caller must add the line to that pre-commit after the existing checks (a source edit, committed by name);
  - exit 1, reason on stderr: any refusal or error. Never a silent success.
- `python3 <plugin root>/scripts/shield_hook.py allow --repo DIR --path P --kind K --line N`: appends one reviewed allowlist entry for the staged or HEAD content at that line.

## Part A (worker A owns scripts/shield_hook.py, scripts/shield-hook-stub.py, tests/test_shield_hook.py)
1. `ensure`: idempotent install under an exclusive flock on <DATA>/global-state/precommit-gate-install.lock (machine-wide: many repos share one hooks folder); reuses cmd_install; returns the exit codes above.
2. Hook text: export PATH with /opt/homebrew/bin, /usr/local/bin, $HOME/.bun/bin and $HOME/.local/bin in front, so a commit from a minimal-PATH process still finds python3, bun and ubs.
3. cmd_scan_staged runs, in order: the secret scan (unchanged semantics), then UBS on the staged code files (`ubs --files <comma list> --format=text`, bounded by timeout 300, UBS_NO_AUTO_UPDATE=1, and unset UBS_REPO_RAW_BASE, UBS_AST_GREP_BASE_URL, UBS_TOON_BASE_URL). UBS exit 1 (critical), 2 and 124 refuse; exit 3 (nothing analysable) passes; ubs missing refuses with the install hint. In a linked worktree UBS is skipped with a printed line (shared module cache, see the ultimate-bug-scanner skill); the secret scan still runs there. Both install paths (installed hook and the tracked-folder line) reach this code, so both get UBS.
4. Allowlist: file `.janitor-secrets-allow.tsv` at the repo top, tracked by the repo, one entry per line `path<TAB>kind<TAB>sha256 of the line text`, never the value; `#` comments allowed. A finding whose (path, kind, line-text hash) matches is reported as allowed and does not refuse. A malformed file refuses (fail closed). The `allow` command computes the hash from the file at that line.
5. Tests: real git repos in tmp_path, the real bun scanner and real ubs, no mocks: ensure is idempotent; tracked folder gives exit 3 and the line; chaining keeps the original bytes; a minimal-PATH commit (env -i HOME PATH=/usr/bin:/bin) still scans; an allowlisted fixture passes and an unlisted one refuses; a malformed allowlist refuses. Run only this test file.

## Part B (worker B owns scripts/hooks/on-prompt-submit-precommit-gate.py, hooks/hooks.json, tests/test_precommit_gate_check.py)
1. A new UserPromptSubmit hook script, independent of the arm state (armed or disarmed both run it); it honours only the machine-wide kill switch. It must finish in well under 100 ms on the common path and print nothing when the gate is present.
2. Repo = the git top of CLAUDE_PROJECT_DIR (skip silently when not a git repo). Throttle: re-check a repo at most every 10 minutes (stamp under the project .janitor/state); after it emits a repair instruction, it waits 30 minutes before emitting again for that repo, unless the hook file changed.
3. When the gate is absent, emit additionalContext with one instruction: spawn ONE background agent (run_in_background true), subagent_type ai-maestro-janitor:janitor-repair-agent, or general-purpose with the same prompt if that type is not listed; the prompt is embedded verbatim in the hook: run `ensure`; on exit 3 add the printed line to the tracked pre-commit after its existing checks and commit that file by name; then scan the repo HEAD (git archive into a temp dir, bun scan.ts --all) and, for each finding, add an allowlist entry only when it is clearly a test fixture, example or detector signature, and report every other finding as a possible real secret, never allowlisted; commit the allowlist by name; report one line plus a report path. The main agent does nothing else.
4. Register it in hooks/hooks.json under UserPromptSubmit with the same hook-run.sh wrapper and a short timeout.
5. Tests: real git repos in tmp_path: silent when present; one instruction when absent; throttle and backoff hold; a non-git dir is silent; the kill switch silences it. Run only this test file.

## Not in this increment
Self-installing UBS, bun and secrets-shield-core from pinned, hash-checked sources (increment 2); a pre-push range gate.
