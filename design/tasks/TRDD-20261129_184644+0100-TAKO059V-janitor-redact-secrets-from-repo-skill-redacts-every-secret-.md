---
trdd-id: TAKO059V
title: janitor-redact-secrets-from-repo skill redacts every secret from all and only the git-tracked files of the project
column: todo
status: tasked
created: 2026-11-29T18:46:44+0100
updated: 2026-12-26T21:20:04+0100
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
approval-datetime: 2026-11-29T18:46:44+0100
relevant-rules: [27, 28, 30, 31]
---

# janitor-redact-secrets-from-repo skill redacts every secret from all and only the git-tracked files of the project

## Owner order, 2026-11-29 (verbatim)
"And of course /janitor-redact-secrets-from-repo will scan the whole project codebase and redact all secrets from tracked files (not just gitignored, but all and only the git tracked files)."
## Requirements
- File set = exactly the output of git ls-files (every tracked file, any type); no untracked and no ignored file.
- Reuse the redact path of scripts/shield_scan/scan.ts (TRDD-BAQB9SYO): this skill is a tracked-files wrapper over that scanner, not a second scanner.
- The skill does not commit: it shows a summary of the changes, and the user reviews and commits them. The old values stay in git history: the report points to /janitor-redact-secrets-from-git-history and to rotation.
- A secret value is never printed.
- Fixtures: intentional secret-shaped test data is protected by the same allow-marker or devitalization rule as TRDD-PHT9VABY; a test on a fixture repo proves allow-marked fixture files come out byte-identical, and one manual pre-release run on a scratch clone of the janitor repo confirms its test suite stays green.
- Gitlinks (submodules) and LFS pointer files listed by git ls-files are excluded and named in the report.
- Vault: as TRDD-396E6T09, each redacted value goes to the shield vault under its UUID (PRRD G27.1; TRDD-QM8YRCZ5 tracks its plain-text storage).
- Context field (PRRD G30.1): every value stored in the shield vault carries the full line where it was used, with the value already redacted. Values go through the jss CLI (PRRD G31.1) once it exists (TRDD-DSXC9MP9, not built yet); until then, through the existing redaction vault of scripts/shield_scan/scan.ts.
- The scan.ts redaction vault stores no context line today: it gains the G30.1 context field (the full line, value redacted) as part of this card, unless jss lands first.
- Binary files are scanned; a hit in a binary file is reported, not rewritten, unless the replacement keeps the byte length.
- Vault exposure: until TRDD-QM8YRCZ5 lands the vault stores values in plain text, so a redaction pass gathers every found secret in one file. The skill refuses to write when the vault file is not mode 0600, and its report says the values are stored unencrypted. This interim reading of PRRD G27.1 (secrets stored invisibly) is the agent choice, open for the owner to reverse.
- Serves the goal of PRRD G28.1 (secrets never reach a commit or a release): redacting the tracked files keeps the secrets out of the next commit and release.
- Open design item: a vault-mode refusal stops the whole run, since each value must be stored before it is redacted (PRRD G27.1); the refusal message gives the fix (chmod 600 on the vault file).
## Done when
- Skill, script and tests on a fixture repo with secrets in tracked, untracked and ignored files (only the tracked ones change); CPV clean; listed in the README skill list.

## Approval log

- 2026-11-29T18:46:44+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-29 — Ordered by the owner (verbatim quote above), not by the agent; the mandate line above names the agent only because it minted the card.
2026-12-26, main-agent@ai-maestro-janitor: this card sat only on the unmerged branch fix/issues-380-388 since 2026-11-29, so the owner's order was on no board and nobody worked on it. Found while auditing the leftover worktrees (TRDD-0GZ5383A) and copied here unchanged. Not started.
