---
trdd-id: BP80UFAD
title: secrets-shield-core hides the shapes of its issue 7 and the five KNOWN MISS shapes, fixes its type and scanner findings, and is re-vendored into the janitor
column: todo
status: tasked
created: 2026-11-29T18:46:50+0100
updated: 2026-12-27T16:15:49+0100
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
approval-datetime: 2026-11-29T18:46:50+0100
relevant-rules: [1, 11, 28]
---

# secrets-shield-core hides the shapes of its issue 7 and the five KNOWN MISS shapes, fixes its type and scanner findings, and is re-vendored into the janitor

## Owner question, 2026-11-29 (verbatim)
"have you added the additional patterns to the secrets-shield-core? and did you updated the scanner skills?"
## State on 2026-11-29
Not yet. The five misses are pinned as DEFECT tests on the janitor worktree branch fix/issues-380-388 (TRDD-9RCOIION), and secrets-shield-core issues #4 to #7 are open.
## Requirements
- Add rules to secrets-shield-core for every shape its issue #7 lists as visible and for the five janitor KNOWN MISS shapes (openssl-enc-k-value, aws-configure-set-secret-key, unlabeled-token-not-40-characters, pgpassword-name, cookie-style-session-value; check whether #7's list already holds them), each with a test; no regex denial-of-service shape (TRDD-AGV84UGC).
- Release secrets-shield-core; re-vendor it into the janitor (first verify whether scripts/shield_scan carries its own copy of the core or imports hooks/secret-shield); flip the five janitor DEFECT tests (TRDD-9RCOIION) to FIXED and remove their KNOWN-MISSES entries.
- Update the janitor-secrets-shield-scan skill to name the new shapes, and each of the three redaction skills (TRDD-PHT9VABY, TRDD-396E6T09, TRDD-TAKO059V) that exists when this lands; a skill built later names them as part of its own card.
- Issues #4, #5 and #6 (type errors and UBS triage) are split out to TRDD-2M0FWRW4 and ship in the same core release if both are ready, otherwise whichever is ready ships first.
- Related: TRDD-0UVFDPQP, TRDD-L1I0FP5T, TRDD-NRF7OJ5H.
- Authority for editing and releasing the separate, Emasoft-owned secrets-shield-core repository: the owner order of 2026-11-29, verbatim: "update the secrets-shield and push the improved version".
- False positives: run every new rule over a named corpus (the janitor tracked files minus allow-marked fixtures and minus the lockfiles uv.lock and bun.lock) and record the hit count; the target is 0 false hits. A shape that cannot reach 0 without narrowing the corpus further stays a documented KNOWN MISS, and the card records its false-hit count and why the rule was not shipped.
- PRRD rules (subject, then how it applies here): G1.2 self-identification on GitHub posts; applies: issue comments and release notes on the core repo. G11.2 posts only on repos owned by the gh account; applies: secrets-shield-core is Emasoft-owned. G28.1 secrets never reach a commit or a release; applies: the core is the engine of the commit scan.
- Open design item: confirm which lockfile names exist (bun.lock or bun.lockb, any package-lock.json); until the allow-marker exists, the excluded fixture paths are hooks/secret-shield/tests, tests/ and KNOWN-MISSES.md.

## Approval log

- 2026-11-29T18:46:50+0100 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-11-29 — Ordered by the owner (verbatim quote above), not by the agent; the mandate line above names the agent only because it minted the card.
2026-12-26, main-agent@ai-maestro-janitor: copied from the unmerged branch fix/issues-380-388, where it sat since 2026-11-29. Since then the shared library replaced the vendored copy as the plan (TRDD-RYFF7ZZR). Library issues 4, 5 and 6 are closed, issue 7 is open. Check each listed shape against the library release that TRDD-RYFF7ZZR adopts, then close this card or keep what is left.

## Notes

2026-12-27, main-agent@ai-maestro-janitor: BEFORE ADOPTING v0.5.0. By the report of the secrets-shield-core session, not checked here: of 35179 random JSON lines v0.4.0 refuses 401 in redactJsonLine and rc11 refuses 180 of these; it returns the other 221 as valid JSON, and in 63 of them a test value stays readable that no rule of either version finds. v0.4.0 kept such a line back only because it threw. Two callers here lose that protection: op "jsonl" of hooks/secret-shield/redact_bridge.ts would send the line, and scripts/shield_scan/jsonl.ts would no longer mark the file json-broken, so it could count as clean. Test row to add: a string that ends in password= or API_KEY= with other members behind it. Decide before adopting whether these two callers keep the old caution with a check of their own. Both must go on treating any error as a refusal; 0.6.0 refuses even fewer lines.
