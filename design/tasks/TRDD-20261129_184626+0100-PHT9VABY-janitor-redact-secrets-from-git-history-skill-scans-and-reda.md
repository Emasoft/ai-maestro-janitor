---
trdd-id: PHT9VABY
title: janitor-redact-secrets-from-git-history skill scans and redacts every secret in the local and GitHub git history
column: todo
status: tasked
created: 2026-11-29T18:46:26+0100
updated: 2026-12-26T21:20:02+0100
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
approval-datetime: 2026-11-29T18:46:26+0100
relevant-rules: [1, 11, 27, 28, 30, 31]
---

# janitor-redact-secrets-from-git-history skill scans and redacts every secret in the local and GitHub git history

## Owner order, 2026-11-29 (verbatim)
"one skill to add must be /janitor-redact-secrets-from-git-history , and it should do what it says: full scan and redaction of all secrets from the git history (local git or on github)."
## Requirements
- Scan every commit reachable from every ref of the local repository (branches, tags, notes, stash) and, for a GitHub target given as owner/repo or URL, of a mirror clone (remote-only branches and tags too; refs/pull/* is scanned read-only and reported, since a push cannot rewrite it): commit messages and every blob, with the vendored secrets-shield-core rules. Findings file outside the repo; a secret value is never printed.
- Redact by rewriting history in a scratch clone outside the project tree (git filter-repo with replace-text and replace-message rules built from the findings; markers, never values), then verify on the rewritten history: zero findings, commit count and merge shape reported, HEAD tree equal except the redacted spans.
- Before any ref of the real repository moves, save the old history as a git bundle of every ref (mode 0600, outside every repo). Never keep it as a ref: git push --mirror pushes every ref under refs/, custom namespaces included, so a backup ref would send the unredacted history back to GitHub. Move refs by compare-and-swap. After verification, offer a confirmation-gated cleanup (delete the bundle, git reflog expire --expire=now --all, git gc --prune=now; see Stash safety below); until then the report says the values remain in local objects and in the bundle.
- Standing rule (not the owner's words): GitHub: the rewrite stays local until the owner confirms the force-push for that run (irreversible and outward-facing); the skill prints the exact push command and asks. It reports what a force-push cannot remove (forks, refs/pull/*, cached views) and says that a live leaked secret must be rotated: redaction is not revocation.
- Values redacted from history are stored in the shield vault under their UUID with their context line (PRRD G27.1, G30.1) BEFORE any plan file is deleted. Standing rule: plan files that hold values are mode 0600, outside every repo, and deleted after the run.
- Fixtures: the janitor repo tracks deliberate secret-shaped test data (hooks/secret-shield/tests, tests/, KNOWN-MISSES.md). The skill honours an allow-marker for intentional fixtures (or the fixtures are devitalized and built at runtime), and a test on a fixture repo proves allow-marked fixture files come out byte-identical; one manual pre-release run on a scratch clone of the janitor repo confirms its test suite stays green.
- Stash: verify whether git filter-repo rewrites stash entries beyond refs/stash; if not, report them as not redacted.
- GitHub targets: only repositories owned by the account authenticated in the gh CLI (PRRD G11.2); any post the skill makes on GitHub starts with the self-identification line (PRRD G1.2).
- Context field (PRRD G30.1): every value stored in the shield vault carries the full line where it was used, with the value already redacted. Values go through the jss CLI (PRRD G31.1) once it exists (TRDD-DSXC9MP9, not built yet); until then, through the existing redaction vault of scripts/shield_scan/scan.ts.
- The scan.ts redaction vault stores no context line today: it gains the G30.1 context field (the full line, value redacted) as part of this card, unless jss lands first.
- Reflog: also scan the commits reachable only from the reflog (git rev-list --reflog --all), which hold amended and dropped commits; the report names unreachable objects as covered only by the cleanup step.
- Vault exposure: until TRDD-QM8YRCZ5 lands the vault stores values in plain text, so a redaction pass gathers every found secret in one file. The skill refuses to write when the vault file is not mode 0600, and its report says the values are stored unencrypted. This interim reading of PRRD G27.1 (secrets stored invisibly) is the agent choice, open for the owner to reverse.
- Serves the goal of PRRD G28.1 (secrets never reach a commit or a release): this skill cleans the history that the commit scan did not or could not protect.
- Stash safety: git reflog expire --all deletes every stash entry but the newest (the stash list lives in the reflog of refs/stash). Before the cleanup, list the stash entries and either keep them (expire every reflog except refs/stash, or turn each stash into a temporary branch saved in the bundle) or name them as lost in the confirmation prompt.
- Run git filter-repo with --replace-refs delete-no-add (or verify after the rewrite that no refs/replace refs are left), so a mirror push cannot expose the old commit ids; the report says a restore from the bundle does not bring back commits that only the reflog held.
- Open design item: a stash kept by leaving refs/stash out of the reflog expiry stays unredacted (filter-repo does not rewrite the stash reflog); turn each stash into a temporary branch BEFORE the rewrite so it is redacted like any ref, otherwise the report names it as not redacted.
- Open design item: confirm --replace-refs delete-no-add against the installed git filter-repo version before relying on it.
- Open design item: a vault-mode refusal stops the whole run, since each value must be stored before it is redacted (PRRD G27.1); the refusal message gives the fix (chmod 600 on the vault file).
## Done when
- Skill, script and tests on a fixture repo with secrets in old commits, in messages, in a deleted file and under a tag; CPV clean; listed in the README skill list.
- Tests also cover the GitHub path (a mirror clone of a fixture remote, and no push without the confirmation) and the bundle backup and cleanup steps.

## Approval log

- 2026-11-29T18:46:26+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-29 — Ordered by the owner (verbatim quote above), not by the agent; the mandate line above names the agent only because it minted the card.
2026-12-26, main-agent@ai-maestro-janitor: this card sat only on the unmerged branch fix/issues-380-388 since 2026-11-29, so the owner's order was on no board and nobody worked on it. Found while auditing the leftover worktrees (TRDD-0GZ5383A) and copied here unchanged. Not started.
