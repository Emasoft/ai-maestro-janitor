---
trdd-id: 396E6T09
title: janitor-redact-secrets-from-project-transcripts skill redacts every secret from the session files of the current project
column: todo
status: tasked
created: 2026-11-29T18:46:37+0100
updated: 2026-12-26T21:20:03+0100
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
approval-datetime: 2026-11-29T18:46:37+0100
relevant-rules: [27, 30, 31]
---

# janitor-redact-secrets-from-project-transcripts skill redacts every secret from the session files of the current project

## Owner order, 2026-11-29 (verbatim)
"also /janitor-redact-secrets-from-project-transcripts should redact all secrets from the claude code json files holding the sessions of the current project (those under ~/.claude/projects/<project path slug>/)."
## Requirements
- Scope: every .jsonl and .json file under the Claude Code projects folder of the CURRENT project only (the folder that holds the transcript of the running session; derive the slug only when that is unavailable), subagent transcripts included, plus the saved tool results (.txt files under tool-results/; the agent's scope decision from the owner's intent, listed separately in the report). Nothing outside that folder. The memory/ pages (.md) there are out of scope and no skill redacts them yet.
- Redact inside JSON string values only; every rewritten line must still parse as JSON with the same keys; write atomically (temp file plus rename) and keep the file mode.
- Live writers: temp-plus-rename swaps the inode, so a process still appending (this session, other sessions of the project, running subagents) would lose its appends. Detect writers per file (lsof, or mtime within the last minutes); never rewrite a file with a live writer; report every skipped file as NOT redacted and how to finish it (rerun after that session ends).
- No clear-text backup: a rollback copy, if any, is mode 0600 outside every repo and removed after verification.
- Report files, lines and kinds; a secret value is never printed.
- Vault: each redacted value is kept in the shield vault under its UUID, never lost (PRRD G27.1, quoted: "secrets are not lost, they are simply stored in an invisible way"); TRDD-QM8YRCZ5 tracks that the vault stores values in plain text today.
- Context field (PRRD G30.1): every value stored in the shield vault carries the full line where it was used, with the value already redacted. Values go through the jss CLI (PRRD G31.1) once it exists (TRDD-DSXC9MP9, not built yet); until then, through the existing redaction vault of scripts/shield_scan/scan.ts.
- The scan.ts redaction vault stores no context line today: it gains the G30.1 context field (the full line, value redacted) as part of this card, unless jss lands first.
- Optimistic check: record each file size and mtime when it is read and re-check both just before the rename; if either changed, skip the file and report it as NOT redacted. The transcript of the session running the skill is always skipped and named in the report: it has a live writer, and it is the likeliest place a secret was just pasted.
- Vault exposure: until TRDD-QM8YRCZ5 lands the vault stores values in plain text, so a redaction pass gathers every found secret in one file. The skill refuses to write when the vault file is not mode 0600, and its report says the values are stored unencrypted. This interim reading of PRRD G27.1 (secrets stored invisibly) is the agent choice, open for the owner to reverse.
- Rename window: keep the original file open across the rename and read its size from that handle afterwards; if it grew past the size read, copy the new tail (redacted) onto the new file, or roll back and report the file as NOT redacted. Size is the main signal (mtime resolution varies by file system); lsof stays the first filter for writers that hold the file open. Open design item: how the skill learns the transcript path of the running session (hook input carries it, a plain Bash step may not); if it cannot, slug derivation is the main path.
- Open design item: the tail copy after the rename is itself racy (a writer holding the old inode can append again, and macOS cannot re-link an unlinked inode). Treat a size increase after the rename as detected possible loss and report the file as NOT redacted with that risk named; do not promise recovery.
- Open design item: a vault-mode refusal stops the whole run, since each value must be stored before it is redacted (PRRD G27.1); the refusal message gives the fix (chmod 600 on the vault file).
## Done when
- Skill, script and tests on fixture transcripts (nested tool_use input, thinking blocks, very long lines, a file being appended); CPV clean; listed in the README skill list.

## Approval log

- 2026-11-29T18:46:37+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-29 — Ordered by the owner (verbatim quote above), not by the agent; the mandate line above names the agent only because it minted the card.
2026-12-26, main-agent@ai-maestro-janitor: this card sat only on the unmerged branch fix/issues-380-388 since 2026-11-29, so the owner's order was on no board and nobody worked on it. Found while auditing the leftover worktrees (TRDD-0GZ5383A) and copied here unchanged. Not started.
