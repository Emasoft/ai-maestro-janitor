# Git pre-commit hook details (janitor-secrets-shield-scan)

## Table of contents

- [Hook behaviour](#hook-behaviour)

## Hook behaviour

- Target: the effective hooks folder (`git rev-parse --git-path hooks`, so `core.hooksPath` is honoured, and a linked worktree uses the shared one). If git tracks files in that folder (husky style), install writes nothing, exits 1 and prints manual-review guidance; it prints no line to paste, because a line added after the existing checks never runs when the hook exits 0 early (janitor#400). `status` reports `gate-state=managed|repo-owned|unverified`. Tell the user that outcome; it is not an error to retry.
- Chaining: an existing `pre-commit` is renamed to `pre-commit.pre-janitor` (byte for byte, same mode). The new hook runs it first and stops on its exit code, then scans. A `pre-commit` that is a symlink, or one next to an existing `pre-commit.pre-janitor`, is refused and left alone.
- Idempotent: a second install changes nothing. Uninstall renames the saved original back byte for byte; it refuses a `pre-commit` without the janitor marker line.
- The hook calls `shield-hook-stub.py` in the janitor DATA dir (`~/.claude/plugins/data/ai-maestro-janitor-ai-maestro-plugins/`), which picks the newest cached janitor on every commit, so a plugin update needs no reinstall. `--data-dir <dir>` overrides the DATA dir; `--plugin-root <dir>` on install pins the hook to that plugin folder.
- Fail closed: when bun, python3, the stub or the scanner is missing, the commit is refused. The message names the missing tool, the exact install command (`brew install oven-sh/bun/bun` for bun; `claude plugin update ai-maestro-janitor@ai-maestro-plugins --scope user` for the scanner) and the way on: run the same `git commit` again. Report that text to the user verbatim; never advise `--no-verify`.
- Integrity gate: an install without `--plugin-root` makes the hook run the newest cached janitor version that the checks of `dispatcher-stub.py` accept (quarantine list, integrity manifest, C3 anchor; loaded from the DATA dir, not copied). A version whose manifest is missing or unreadable, or that fails the manifest or the anchor, is skipped for an older one. If none is acceptable the commit is refused with the failure named (`no usable integrity manifest`, `integrity manifest check failed`, `pin-mismatch`) and the repair command `/janitor-repin-integrity` (or `claude plugin update ai-maestro-janitor@ai-maestro-plugins --scope user`). A missing key, a missing anchor or an anchor naming another version is accepted, so a stale anchor does not block every commit. Install copies `dispatcher-stub.py` into the DATA dir only when it is absent; it never overwrites the one the armed heartbeat fires.
