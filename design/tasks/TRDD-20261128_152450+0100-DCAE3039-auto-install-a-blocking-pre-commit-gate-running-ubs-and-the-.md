---
trdd-id: DCAE3039
title: Auto-install a blocking pre-commit gate running UBS and the secret shield in every project repo
column: todo
status: tasked
created: 2026-11-28T15:24:50+0100
updated: 2026-11-29T03:04:58+0100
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
approval-datetime: 2026-11-28T15:24:50+0100
---

# Auto-install a blocking pre-commit gate running UBS and the secret shield in every project repo

OWNER, 2026-11-28 (verbatim): "make sure that the new janitor plugin will always automatically setup the pre-commit hook that will run both the universal bugs scanner and the secrets-shield scanner as gates. even if it has to install the ubs because is not installed."

Starting point: scripts/shield_hook.py already installs a chained pre-commit (secret shield on staged blobs, blocking) but only on demand via /janitor-secrets-shield-scan --install-hook; it has no UBS step.

To design: (1) where the auto-install runs (SessionStart per git repo, idempotent, chained with any existing hook); (2) the UBS step on staged files as a hard gate, run from the main checkout only (shared module cache, see the ultimate-bug-scanner skill); (3) installing UBS when missing — the official installer and its supply-chain risk; (4) how a false positive is handled (ubs:ignore on the line), since a hard gate blocks the commit; (5) opt-out and uninstall; (6) tests with real repos.

## ⏵ STATE — READ THIS FIRST ON RESUME (authoritative; supersedes the body) — 2026-11-29

NEXT ACTION: build increment 1 (the standalone hook script and its installer) after the 3.10.0 release lands.

OWNER, 2026-11-28 (verbatim, second message): "note that the armed or disarmed state of the janitor should not influence the pre-commit git hook. it must be installed independently, as an improvement to the project. the hook itself should install ubs or the secrets-shield core from github if the janitor plugin is not installed. complete autonomy. janitor plugin or not, once the hook is created it must stay and work by itself. if its dependencies are removed, it will reinstall it. if the user wants to remove the pre-commit hook, it should do it manually or asking claude to do it for him. this is also why the secrets-shield core is an independent library that any hook can install and import."

OWNER, 2026-11-28 (verbatim, third message): "go on. bun is good. fix all false-positives. for the rest, do as you think it is best. just base your decisions on verified facts."

Design (decided 2026-11-28, from verified facts):
- The hook is a standalone script in the repo's hooks folder; it does not import or need the janitor plugin, and the janitor's armed or disarmed state does not affect it. The janitor only installs it (SessionStart, idempotent) and never removes it.
- On every commit it repairs its own dependencies, then gates on the staged files with both scanners; a scanner that cannot be installed refuses the commit with the reason (no fail-open).
- UBS: pinned release v5.5.26. Verified: its SHA256SUMS lists the ubs script (sha256 db9ce866...), and the script fetches its language modules only from the same v5.5.26 tag, checked against a hash table inside the script; ast-grep is hash-checked the same way. Still to check before relying on it: the toon binary and helper downloads, and the UBS_REPO_RAW_BASE, UBS_AST_GREP_BASE_URL and UBS_TOON_BASE_URL overrides, which the hook must unset. Self-update is opt-in (UBS_ENABLE_AUTO_UPDATE); the hook sets UBS_NO_AUTO_UPDATE=1.
- bun (owner: "bun is good"): pinned release (bun-v1.4.5 seen) with its zip hashes embedded in the hook itself, not trusted from the release's own SHASUMS256.txt alone; its .asc signature is PGP and is not checked (would need gpg everywhere).
- secrets-shield-core: fetched from GitHub at a pinned tag (v0.1.2 published 2026-11-28) and checked against a hash, cached outside the repo.
- core.hooksPath: when set (husky, pre-commit, lefthook), the installer chains into the hooks folder git actually uses, never .git/hooks blindly.
- False positives: UBS uses a ubs:ignore comment on the line; the secret scanner has no per-line ignore today, so the hook gets a reviewed allowlist file holding only path, kind and a hash, never the value. Owner: "fix all false-positives" — every finding the gate would block on in this repo is fixed or marked before the gate is switched on.

## Acceptance
- [ ] A SessionStart in a git repo without the hook installs it; a second start changes nothing.
- [ ] The installed hook works with the janitor plugin uninstalled and with the janitor disarmed.
- [ ] With UBS, bun or the core deleted, the next commit reinstalls each from its pinned, hash-checked source.
- [ ] A staged file with a real secret, or a UBS critical finding, blocks the commit; marking it (ubs:ignore, allowlist entry) lets it through.
- [ ] A repo with core.hooksPath set gets the gate in that folder, chained with the existing hook.
- [ ] No network and no cached scanner: the commit is refused with a fixed message naming what is missing.
- [ ] Real-repo tests, no mocks, cover each box above.

## Approval log

- 2026-11-28T15:24:50+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
