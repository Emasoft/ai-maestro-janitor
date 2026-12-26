---
trdd-id: XSO4N6AW
title: The CI Validate job may run the validator without its integrity check ever verifying anything
column: complete
status: archived
created: 2026-10-10T13:05:14+0200
updated: 2026-12-26T20:47:47+0100
current-owner: main-agent@ai-maestro-janitor
created-by: main-agent@ai-maestro-janitor
task-type: spike
min-approval-requirement: none
assignee: main-agent@ai-maestro-janitor
mandate: true
mandated-by: none
approved: true
approval-judge: main-agent@ai-maestro-janitor
approval-datetime: 2026-10-10T13:05:14+0200
unblock-when: []
blocked-by: []
review-after: 2026-11-18
pre-block-column: 
blocker-probe: gh issue view 243 --repo Emasoft/claude-plugins-validation --json state -q .state
blocker-holds-if: match:^OPEN$
blocker-probe-canary: match:^(OPEN|CLOSED)$
---

# The CI Validate job may run the validator without its integrity check ever verifying anything

## Approval log

- 2026-10-10T13:05:14+0200 — MANDATE issued by main-agent@ai-maestro-janitor (min-approval-requirement: none). Pre-approved: issuer authority >= required approver. No approval request was sent.
- 2026-10-18T03:31:05+0200 — column → blocked by main-agent@ai-maestro-janitor. verified; waits on upstream claude-plugins-validation issue 243 (unblock-when), re-check by 2026-11-18
- 2026-12-26T19:35:35+0100 — column → todo by main-agent@ai-maestro-janitor. validator issue 243 is closed Cleared blocked-by (--clear-blocker override).
- 2026-12-26T20:47:47+0100 — COMPLETE by main-agent@ai-maestro-janitor. the pinned validator refuses when it cannot check itself; no CI step is needed.

## Question

2026-10-10 13:05 Minted from TRDD-CWKM5218. Read from the validator's code (v5.16.2) and a local run, not observed in CI: under uvx the integrity check resolves no version, its fallback manifest URL returns 404, and with no cached manifest it returns True silently, so every janitor release's Validate job would have run a validator nobody verified. TO VERIFY FIRST: one CI run with a step that calls verify_self_integrity(fail_on_mismatch=False, quiet=False) from the same uvx build and prints the result, or read a CI log with the validator's own debug output. IF TRUE, decide: a CI step that fails when the check could not verify, or accept the skip until the upstream fix (Emasoft/claude-plugins-validation issue 243). No code before the verification.
2026-10-18 REPRODUCED LOCALLY under fresh-runner conditions, NOT observed in CI (main session). (1) CI log of run 37686495589 (2026-10-07, main, the v3.8.11 CI): the Validate job prints no integrity line at all (grep -i integrity over the whole log hits only Smoke's detector names and one skill WARNING). (2) Local reproduction matching a fresh runner: HOME and UV_CACHE_DIR set to empty temp dirs, the same uvx spec CI uses (claude-plugins-validation@v5.16.2 with pyyaml), calling scripts._plugin_verify_hashes.verify_self_integrity(fail_on_mismatch=False, quiet=False) printed '[CPV integrity] WARNING: Could not fetch the canonical hash manifest from GitHub (https://raw.githubusercontent.com/Emasoft/claude-plugins-validation/main/.plugin-self-hashes.json) and no cached copy is available ... Cannot verify validat[or]' and returned True. So on a fresh environment the check verifies nothing and passes; CI's quiet run hides even the warning. Not run inside CI itself (that needs a workflow change and a push).
PROPOSED, FOR THE OWNER (a supply-chain security call, which the drain mandate keeps with the owner): accept the skip until the upstream fix (Emasoft/claude-plugins-validation issue 243, OPEN on 2026-10-18). A CI step that fails when the check cannot verify would fail every janitor release IF CI also cannot fetch the manifest (only the local fetch was seen to fail; whether CI can fetch it, and whether the URL is a 404, is unknown), and the owner's release path runs through that CI. Re-open the decision when issue 243 closes: then add the failing step, or confirm the fixed validator fails closed by itself.

## Decision 2026-12-26 (board check)

The validator issue 243 is closed. What is left: CI and publish.py still pin validator 5.23.1; the corrected package install came later (5.33.1 by my notes, to be checked before the pin moves).

## CORRECTION 2026-12-26 19:43 to the decision of the same day

The card also asked the owner to accept or refuse that the integrity check is skipped in silence, which the release to todo overlooked. The skip is NOT accepted by this. What is left is the stricter way that the card itself named for the day issue 243 closes: confirm that the corrected validator refuses when it cannot check itself, then pin CI and publish.py to it; if it does not refuse, add a CI step that fails. Accepting the skip stays with the owner.

## Read 2026-12-26: the current validator refuses by itself

- Read in the source of validator v5.39.8 (scripts/_plugin_verify_hashes.py, validate_plugin.py), not run: the plugin check calls verify_self_integrity first. For an install through uvx, the way CI and publish.py use it, every file of the package is compared with the manifest of that exact release tag. No readable version, no manifest from the network or the cache, a changed, missing or added file: each one ends the run with exit 2, and no environment variable switches that off.
- So no extra CI step is needed. (A sentence here said that the pinned v5.23.1 passes in silence. That was wrong and written without reading that version; see the correction below.)
- Not covered by the self-check: the command ci-preflight (it does not call the check, by a comment on issue 243 of the validator, for v5.22.0). The manifest comes from the same repository as the code, so it proves that the package is what the tag holds, not that the tag is good.
- (A step here planned to move the pin for this reason. It is dropped; see the correction below.)

## CORRECTION 2026-12-26 20:47: the pinned version refuses too

- Read whole on 2026-12-26: the self-check of v5.23.1, pinned since 2026-11-18. For an install through uvx it is the same as in v5.39.8: no version, no manifest of the exact tag, or any changed, missing or added file ends the run with exit 2, and no environment variable switches that off. The silent pass that this card reproduced on 2026-10-18 belonged to v5.16.2.
- So the question is answered for every run since the pin moved: the Validate job cannot pass with an unchecked validator. A newer pin is not needed for this.
- ci-preflight does not call the self-check in either version (no call in cpv_ci_preflight.py or remote_validation.py). The two workflows and the push hook do not use that command. publish.py does, in step 4b: it comes after step 3, the plugin check of the same pinned version, which does check itself and stops the release when it cannot. So what is not covered is a change of the installed package between those two steps on the releasing machine.

## Acceptance

- [x] it is known whether the validator that CI runs can pass without having checked itself: it cannot, by the code of the pinned version
- [x] a CI step is added only if it can: none needed
